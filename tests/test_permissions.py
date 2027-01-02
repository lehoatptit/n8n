"""Kiểm thử tài khoản và phân quyền qua HTTP. Mã TC khớp docs/08-test-case-phan-quyen.md."""
import json
import re
import sqlite3
import threading
import time
import unittest
import urllib.parse

from test_system import Base, now, Config, Rejected, Service
from autopost import perms
from autopost.auth import Auth

TEMP, SECRET = "tam-thoi-123", "mat-khau-rieng-9"


class PermissionBase(Base):
    def setUp(self):
        super().setUp()
        self.cookies = {}

    def req(self, who, method, path, fields=None, origin=True, data=None):
        """Trả (status, headers, body) với phiên của who ('admin' hoặc tên tài khoản)."""
        import http.client
        conn = http.client.HTTPConnection(urllib.parse.urlsplit(self.url).netloc, timeout=30)
        headers = {"Cookie": self.cookies[who] if who in self.cookies else self.session()}
        if origin:
            headers["Origin"] = self.url
        body = data if data is not None else urllib.parse.urlencode(fields or {}, doseq=True)
        conn.request(method, path, body if method != "GET" else None, headers)
        res = conn.getresponse()
        out = res.status, dict(res.headers), res.read().decode()
        conn.close()
        return out

    def do(self, who, path, fields=None):
        return self.req(who, "POST", path, fields)[0]

    def see(self, who, path):
        status, _, body = self.req(who, "GET", path)
        self.assertEqual(status, 200, f"{who} {path}")
        return body

    def said(self, who):
        page = self.see(who, "/portal")
        return page.split('role="status">')[1].split("</div>")[0] if 'class="toast' in page else ""

    def account(self, username):
        return self.svc.db.one("select * from account where username=?", username)

    def enter(self, username, password):
        status, headers, body = self.login(username, password)
        self.assertEqual(status, 303, body[:200])
        self.cookies[username] = headers["Set-Cookie"].split(";")[0]

    def member(self, username="lan", role="user", fresh=False):
        """Tạo tài khoản qua giao diện và đăng nhập; fresh: giữ nguyên mật khẩu tạm."""
        self.do("admin", "/portal/users/add", {"username": username, "name": username.title(), "role": role, "password": TEMP})
        self.enter(username, TEMP)
        if not fresh:
            self.assertEqual(self.do(username, "/portal/account/password", {"old": TEMP, "new": SECRET, "again": SECRET}), 303)
        return self.account(username)["id"]

    def grant(self, *on):
        keep = [k for k, v in perms.PERMS.items() if v[3] and v[4]]
        self.assertEqual(self.do("admin", "/portal/permissions", {"perm": [*keep, *on]}), 303)

    def deny(self, *off):
        keep = [k for k, v in perms.PERMS.items() if v[3] and v[4] and k not in off]
        self.assertEqual(self.do("admin", "/portal/permissions", {"perm": keep}), 303)

    def review(self, who="lan", topic="Chủ đề"):
        """Video chờ duyệt do who tạo (tải lên qua HTTP)."""
        qs = urllib.parse.urlencode({"name": topic + ".mp4", "caption": "chú thích"})
        status, _, body = self.req(who, "PUT", "/portal/upload/video?" + qs, data=(self.shared / "good.mp4").read_bytes())
        self.assertEqual(status, 201, body)
        return int(json.loads(body)["next"].rsplit("/", 1)[1])

    def snapshot(self):
        db = self.svc.db
        return [db.all(f"select * from {t} order by 1") for t in ("content", "job", "muse")] + [
            db.all("select id,username,name,role,password,active,must_change from account"),
            db.all("select * from kv where key='perms_user'"), self.cfg.fb_page_id, self.cfg.tts_voice]


class BusinessFlowTest(PermissionBase):
    def test_tc01_full_flow_user_creates_admin_approves_and_publishes(self):
        self.member()
        self.do("lan", "/portal/ideas/add", {"topics": "Mẹo bếp", "material": "m"})
        self.do("lan", "/portal/video/1/write")
        self.wait(1, "review")
        page = self.see("lan", "/portal/video/1")
        self.assertIn("Đang chờ quản trị viên duyệt", page)
        for hidden in ("/approve", "/reject", "/portal/settings"):
            self.assertNotIn(hidden, page)
        page = self.see("admin", "/portal/video/1")
        self.assertIn("Người tạo: Lan", page)
        seen = re.search(r'name="video" value="([^"]+)"', page)[1]
        self.do("admin", "/portal/video/1/approve", {"platform": "facebook", "caption_facebook": "c", "video": seen})
        self.tick()
        self.assertEqual(self.jobs()["facebook"]["status"], "published")
        self.assertIn("Đã đăng", self.see("lan", "/portal/video/1"))
        self.assertIn("Mẹo bếp", self.see("lan", "/portal/schedule"))

    def test_tc02_reject_with_reason_then_fix_and_resubmit(self):
        self.member()
        self.do("lan", "/portal/ideas/add", {"topics": "Mẹo bếp"})
        self.do("lan", "/portal/video/1/write")
        old = self.wait(1, "review")["video"]
        self.do("admin", "/portal/video/1/reject", {"reason": "Sai <số liệu>"})
        self.assertIn("Xem lý do", self.see("lan", "/portal"))
        page = self.see("lan", "/portal/video/1")
        self.assertIn("Bị từ chối: Sai &lt;số liệu&gt;", page)
        self.assertNotIn("/restore", page)
        self.do("lan", "/portal/video/1/script", {"voiceover": "Lời đã sửa"})
        content = self.wait(1, "review")
        self.assertIsNone(content["error"])
        # Người duyệt còn mở trang cũ: không được duyệt bản chưa xem (BR33).
        self.do("admin", "/portal/video/1/approve", {"platform": "facebook", "caption_facebook": "c", "video": old})
        self.assertIn("xem bản mới", self.said("admin"))
        self.assertEqual((self.svc.get(1)["status"], self.jobs()), ("review", {}))
        self.do("admin", "/portal/video/1/approve", {"platform": "facebook", "caption_facebook": "c", "video": content["video"]})
        self.assertEqual(self.svc.get(1)["status"], "approved")

    def test_tc03_reject_reason_limit_and_restore(self):
        cid = self.svc.import_video("good.mp4", "c")
        self.do("admin", f"/portal/video/{cid}/reject", {"reason": "x" * 501})
        self.assertEqual(self.svc.get(cid)["status"], "review")
        self.do("admin", f"/portal/video/{cid}/reject", {"reason": "mờ"})
        self.do("admin", f"/portal/video/{cid}/restore")
        self.assertEqual((self.svc.get(cid)["status"], self.svc.get(cid)["error"]), ("review", None))

    def test_tc04_users_see_only_their_own(self):
        self.member("lan"), self.member("minh")
        mine, other = self.review("lan", "Của Lan"), self.review("minh", "Của Minh")
        orphan = self.svc.add_idea("Của hệ thống")
        self.svc.approve(other, {"facebook": "c"}, now() + 3600)
        for path in ("/portal", "/portal/videos", "/portal/ideas", "/portal/schedule", "/portal/videos?q=minh"):
            page = self.see("lan", path)
            self.assertNotIn("Của Minh", page, path)
            self.assertNotIn("Của hệ thống", page, path)
        self.assertIn("Của Lan", self.see("lan", "/portal/videos"))
        for cid in (other, orphan, 9999):
            status, headers, _ = self.req("lan", "GET", f"/portal/video/{cid}")
            self.assertEqual((status, headers["Location"]), (303, "/portal/videos"))
            self.assertIn("không tìm thấy nội dung", self.said("lan"))
        page = self.see("admin", "/portal/videos")
        self.assertIn("Của Minh", page)
        self.assertIn("Của Lan", page)
        self.assertTrue(mine)

    def test_tc05_cannot_act_on_others_content(self):
        self.member("lan"), self.member("minh")
        other = self.review("minh")
        idea = self.svc.add_idea("Ý của hệ thống")
        self.grant("content.approve", "schedule.manage", "muse.create")  # có quyền vẫn không với tới nội dung không xem được
        self.svc.approve(self.review("minh"), {"facebook": "c"}, now() + 3600)
        before = self.snapshot()
        for cid in (other, idea):
            for action in perms.VIDEO_PERMS:
                self.do("lan", f"/portal/video/{cid}/{action}", {"topic": "x", "voiceover": "x", "platform": "facebook",
                                                                  "caption_facebook": "x"})
                self.assertIn("không tìm thấy", self.said("lan"), action)
        for action in ("now", "reschedule", "cancel", "restore", "published", "retry", "caption", "confirm"):
            self.do("lan", f"/portal/job/1/{action}", {"caption": "x", "when": "2099-01-01T00:00", "content": "1"})
            self.assertIn("không tìm thấy", self.said("lan"), action)
        self.assertEqual(self.snapshot(), before)

    def test_tc06_view_all_is_read_only(self):
        self.member("lan"), self.member("minh")
        other = self.review("minh")
        self.grant("content.view_all")
        page = self.see("lan", f"/portal/video/{other}")
        self.assertIn("Người tạo: Minh", page)
        self.assertNotIn(f'action="/portal/video/{other}', page)
        before = self.snapshot()
        for action in perms.VIDEO_PERMS:
            self.assertEqual(self.do("lan", f"/portal/video/{other}/{action}", {"topic": "x", "voiceover": "x"}), 403, action)
        self.assertEqual(self.snapshot(), before)

    def test_lipsync_only_on_own_video(self):
        self.member("lan"), self.member("minh")
        mine, other = self.review("lan"), self.review("minh")
        self.assertNotIn("khop-mieng", self.see("lan", f"/portal/video/{mine}"))
        self.grant("content.view_all", "muse.create")
        self.assertIn('href="#khop-mieng"', self.see("lan", f"/portal/video/{mine}"))
        self.assertNotIn("khop-mieng", self.see("lan", f"/portal/video/{other}"))
        for action in ("lipsync", "version", "rename"):
            self.assertEqual(self.do("lan", f"/portal/video/{other}/{action}", {"title": "x", "sound": "1", "take": "1"}), 403, action)
        self.assertEqual(self.do("lan", "/portal/muse/voice", {"line": "x", "video": str(other)}), 403)
        self.assertEqual(self.do("lan", "/portal/muse/voice", {"line": "x", "video": str(mine)}), 200)
        self.see("lan", "/portal/muse/voices")  # người có quyền MUSE tự chọn giọng
        self.assertEqual(self.req("lan", "GET", "/portal/voices")[0], 403)
        self.assertEqual(self.do("lan", "/portal/voices/choose", {"voice": "mine1"}), 403)

    def test_tc07_view_all_plus_approve_makes_a_reviewer(self):
        self.member("lan"), self.member("minh")
        other = self.review("minh")
        self.grant("content.view_all", "content.approve", "schedule.manage")
        self.do("lan", f"/portal/video/{other}/approve", {"platform": "facebook", "caption_facebook": "c", "when": "2099-01-01T00:00"})
        self.assertEqual(self.svc.get(other)["status"], "approved")
        self.do("lan", "/portal/job/1/cancel")
        self.assertEqual(self.jobs()["facebook"]["status"], "cancelled")
        self.assertEqual(self.do("lan", f"/portal/video/{other}/delete"), 403)

    def test_tc08_matrix_change_applies_to_open_session(self):
        self.member()
        self.do("lan", "/portal/ideas/add", {"topics": "a"})
        self.deny("content.create", "content.produce", "content.delete", "assets.upload")
        for path, data in (("/portal/ideas/add", {"topics": "b"}), ("/portal/video/1/write", {}), ("/portal/video/1/delete", {}),
                           ("/portal/video/1/update", {"topic": "z"})):
            self.assertEqual(self.do("lan", path, data), 403, path)
        self.assertEqual(self.req("lan", "PUT", "/portal/upload/video?name=a.mp4&caption=c", data=b"x")[0], 403)
        self.assertEqual(self.req("lan", "PUT", "/portal/upload/asset?name=a.png", data=b"x")[0], 403)
        self.assertEqual(self.req("lan", "GET", "/portal/ideas")[0], 403)
        self.assertEqual([c["topic"] for c in self.svc.db.all("select * from content")], ["a"])
        page = self.see("lan", "/portal/videos")
        self.assertNotIn("data-upload=", page)
        self.assertNotIn("+ Ý tưởng mới", page)
        self.grant()
        self.assertEqual(self.do("lan", "/portal/ideas/add", {"topics": "b"}), 303)

    def test_tc09_muse_needs_own_permission_even_for_retry(self):
        self.member()
        data = {"prompt": "Bà nấu canh", "seconds": "8", "caption": "c"}
        self.assertEqual(self.do("lan", "/portal/muse/create", data), 403)
        self.assertEqual(self.fake.count("muse_create"), 0)
        self.fake.faults["muse_create"] = 400
        self.grant("muse.create")
        self.assertEqual(self.do("lan", "/portal/muse/create", data), 303)
        self.wait(1, "failed")
        self.assertEqual(self.svc.get(1)["owner_id"], self.account("lan")["id"])
        self.assertIn("Video đã đặt", self.see("lan", "/portal/muse"))
        self.grant()
        self.assertNotIn("/retry", self.see("lan", "/portal/video/1"))
        self.assertEqual(self.do("lan", "/portal/video/1/retry"), 403)
        self.assertEqual(self.fake.count("muse_create"), 1)

    def test_tc10_shared_daily_cap(self):
        self.member("lan"), self.member("minh")
        self.cfg.max_scripts = 1
        self.do("lan", "/portal/ideas/add", {"topics": "a"})
        self.do("minh", "/portal/ideas/add", {"topics": "b"})
        self.do("lan", "/portal/video/1/write")
        self.do("minh", "/portal/video/2/write")
        self.assertIn("24 giờ", self.said("minh"))
        self.wait(1, "review")

    def test_tc11_messages_do_not_leak_between_users(self):
        self.member("lan"), self.member("minh")
        self.said("lan"), self.said("minh")  # đọc hết thông báo cũ
        self.do("lan", "/portal/ideas/add", {"topics": "a"})
        self.assertEqual(self.said("minh"), "")
        self.assertEqual(self.said("admin"), "Đã tạo tài khoản, hãy gửi mật khẩu tạm cho người dùng")
        self.assertEqual(self.said("lan"), "Đã thêm ý tưởng")


class AccessControlTest(PermissionBase):
    POSTS = ["/portal/settings", "/portal/voices/choose", "/portal/muse/create", "/portal/muse/choose", "/portal/muse/voice", "/portal/assets/delete", "/portal/permissions",
             "/portal/users/add", "/portal/users/1/role", "/portal/users/2/role", "/portal/users/2/lock", "/portal/users/2/unlock",
             "/portal/users/2/password", "/portal/test/ai", "/portal/test/fal", "/portal/test/telegram", "/portal/chua-khai-bao"]

    def test_tc20_user_blocked_from_every_admin_action(self):
        self.member()
        cid = self.review()
        self.svc.approve(self.review(), {"facebook": "c"}, now() + 3600)
        before = self.snapshot()
        data = {"FB_PAGE_ID": "999999", "voice": "mine1", "role": "admin", "username": "hack", "name": "h", "password": "x" * 12,
                "perm": "users.manage", "platform": "facebook", "caption_facebook": "x", "caption": "x", "when": "2099-01-01T00:00"}
        paths = self.POSTS + [f"/portal/video/{cid}/{a}" for a in ("approve", "reject", "restore", "back", "platforms", "lipsync", "version")]
        paths += [f"/portal/job/1/{a}" for a in ("now", "reschedule", "cancel", "restore", "published", "retry", "caption", "confirm")]
        for path in paths:
            self.assertEqual(self.do("lan", path, data), 403, path)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual((self.fake.count("ai_model"), self.fake.count("voice_add")), (0, 0))

    def test_tc21_pages_and_menu_follow_the_matrix(self):
        self.member()
        pages = {k: "/portal" + ("/" + k if k else "") for k in perms.PAGE_PERMS}
        for key, path in pages.items():
            self.assertEqual(self.req("admin", "GET", path)[0], 200, path)
            allowed = key in ("", "videos", "clips", "schedule", "account", "ideas", "assets")
            status, _, body = self.req("lan", "GET", path)
            self.assertEqual(status, 200 if allowed else 403, path)
            self.assertNotIn("••••", body)
        menu = self.see("lan", "/portal").split('<nav aria-label="Menu chính">')[1].split("</nav>")[0]
        self.assertEqual(set(re.findall(r'href="(/portal[^"]*)"', menu)),
                         {pages[k] for k in ("", "videos", "clips", "schedule", "account", "ideas", "assets")})
        self.assertNotIn("Sẵn sàng vận hành", self.see("lan", "/portal"))

    def test_tc22_no_visible_button_or_link_is_forbidden(self):
        """Với mỗi cấu hình quyền, mọi nút và liên kết đang hiện đều dùng được."""
        self.member()
        review, approved = self.review(), self.review()
        self.svc.approve(approved, {"facebook": "c"}, now() + 3600)
        rejected, failed, idea = self.review(), self.review(), None
        self.svc.reject(rejected, "x")
        self.svc.db.update("content", failed, status="failed")
        self.do("lan", "/portal/ideas/add", {"topics": "a"})
        idea = self.svc.db.one("select max(id) n from content")["n"]
        editable = [k for k, v in perms.PERMS.items() if v[4]]
        pages = ["", "/ideas", "/videos", "/schedule", "/assets", "/muse", "/account", "/review"]
        pages += [f"/video/{i}" for i in (review, approved, rejected, failed, idea)]
        for on in [[], editable] + [[k] for k in editable]:
            perms.save_matrix(self.svc.db, set(on))
            access = perms.Access(self.svc.db, self.account("lan"))
            for page in pages:
                status, _, body = self.req("lan", "GET", "/portal" + page)
                if status == 403:
                    continue
                self.assertEqual(status, 200, page)
                for action in re.findall(r'(?:method="post" action|data-upload)="(/portal/[^"]+)"', body):
                    if action == "/portal/logout":
                        continue
                    need = perms.required(action)
                    self.assertTrue(need is None or access.can(need), f"{on} {page}: {action}")
                for href in re.findall(r'href="/portal/?([^"#?]*)', body):
                    if not href.startswith(("video/", "static/")):
                        self.assertTrue(access.page(href), f"{on} {page}: {href}")

    def test_tc23_locked_rows_of_the_matrix_cannot_be_granted(self):
        self.member()
        self.do("admin", "/portal/permissions", {"perm": ["settings.manage", "users.manage", "logs.view", "khong-co", "muse.create"]})
        now_on = perms.matrix(self.svc.db)
        self.assertEqual([k for k, v in now_on.items() if v], ["muse.create"])
        for path in ("/portal/settings", "/portal/users", "/portal/permissions", "/portal/logs"):
            self.assertEqual(self.req("lan", "GET", path)[0], 403)

    def test_tc24_not_logged_in(self):
        for path in ("/portal/users", "/portal/permissions", "/portal/account"):
            self.assertEqual(self.http("GET", path, auth=None)[0], 303)
        for path in self.POSTS + ["/portal/account/password"]:
            status = self.http("POST", path, b"", None, {"Origin": self.url})[0]
            self.assertIn(status, (303, 401), path)
        self.assertEqual(len(self.svc.db.all("select * from account")), 1)

    def test_tc25_csrf_on_new_forms(self):
        self.member()
        for path in ("/portal/users/add", "/portal/permissions", "/portal/users/2/lock", "/portal/account/password"):
            self.assertEqual(self.req("admin", "POST", path, {"username": "x"}, origin=False)[0], 403, path)
        self.assertEqual(self.account("lan")["active"], 1)

    def test_tc26_portal_session_is_not_an_api_token(self):
        self.member()
        for who in ("admin", "lan"):
            self.assertEqual(self.do(who, "/api/tick"), 401)


class AccountTest(PermissionBase):
    def test_tc40_temporary_password_must_be_changed_first(self):
        self.member(fresh=True)
        for path in ("/portal", "/portal/videos", "/portal/users"):
            self.assertEqual(self.req("lan", "GET", path)[1].get("Location"), "/portal/account", path)
        self.do("lan", "/portal/ideas/add", {"topics": "a"})
        self.assertEqual(self.req("lan", "PUT", "/portal/upload/video?name=a.mp4&caption=c", data=b"x")[0], 403)
        self.assertEqual(self.svc.db.all("select * from content"), [])
        page = self.see("lan", "/portal/account")
        self.assertIn("mật khẩu tạm", page)
        self.assertEqual(set(re.findall(r'href="(/portal/(?!static/)[^"]+)"', page)), {"/portal/account"})
        for old, new, again in (("sai", SECRET, SECRET), (TEMP, "ngan", "ngan"), (TEMP, SECRET, SECRET + "x"), (TEMP, TEMP, TEMP),
                                (TEMP, "x" * 129, "x" * 129)):
            self.do("lan", "/portal/account/password", {"old": old, "new": new, "again": again})
            self.assertEqual(self.account("lan")["must_change"], 1)
        self.do("lan", "/portal/account/password", {"old": TEMP, "new": SECRET, "again": SECRET})
        self.see("lan", "/portal")
        self.assertEqual(self.login("lan", TEMP)[0], 401)
        self.assertEqual(self.login("LAN ", SECRET)[0], 303)

    def test_tc41_create_validation(self):
        self.member()
        good = {"username": "hoa", "name": "Hoa", "role": "user", "password": TEMP}
        for bad in ({"username": "ab"}, {"username": "lê hoa"}, {"username": "a" * 33}, {"username": "../x"}, {"username": "LAN"},
                    {"username": "admin"}, {"username": "Admin"}, {"name": " "}, {"name": "x" * 81}, {"role": "root"}, {"role": ""},
                    {"password": "ngan"}, {"password": "x" * 129}):
            self.do("admin", "/portal/users/add", {**good, **bad})
            self.assertIn('toast error', self.see("admin", "/portal"), bad)
        self.assertEqual(len(self.svc.db.all("select * from account")), 2)
        self.do("admin", "/portal/users/add", {**good, "name": "<b>Hoa</b>"})
        self.assertNotIn("<b>Hoa</b>", self.see("admin", "/portal/users"))
        self.assertIn("&lt;b&gt;Hoa", self.see("admin", "/portal/users"))

    def test_tc42_lock_ends_sessions_and_blocks_login(self):
        uid = self.member()
        self.do("admin", f"/portal/users/{uid}/lock")
        self.assertEqual(self.req("lan", "GET", "/portal")[0], 303)
        status, headers, body = self.login("lan", SECRET)
        self.assertEqual((status, "Set-Cookie" in headers), (403, False))
        self.assertIn("đã bị khóa", body)
        self.assertEqual(self.login("lan", "sai")[0], 401, "sai mật khẩu thì không lộ tài khoản bị khóa")
        self.do("admin", f"/portal/users/{uid}/unlock")
        self.enter("lan", SECRET)
        self.see("lan", "/portal")

    def test_tc43_reset_password_ends_sessions(self):
        uid = self.member()
        self.do("admin", f"/portal/users/{uid}/password", {"password": "ngan"})
        self.see("lan", "/portal")
        self.do("admin", f"/portal/users/{uid}/password", {"password": "tam-moi-4567"})
        self.assertEqual(self.req("lan", "GET", "/portal")[0], 303)
        self.assertEqual(self.login("lan", SECRET)[0], 401)
        self.enter("lan", "tam-moi-4567")
        self.assertEqual(self.req("lan", "GET", "/portal")[1]["Location"], "/portal/account")

    def test_tc44_role_change_applies_without_new_login(self):
        uid = self.member()
        self.assertEqual(self.req("lan", "GET", "/portal/users")[0], 403)
        self.do("admin", f"/portal/users/{uid}/role", {"role": "admin"})
        self.see("lan", "/portal/users")
        self.do("admin", f"/portal/users/{uid}/role", {"role": "trùm"})
        self.assertEqual(self.account("lan")["role"], "admin")
        self.do("admin", f"/portal/users/{uid}/role", {"role": "user"})
        self.assertEqual(self.req("lan", "GET", "/portal/users")[0], 403)

    def test_tc45_root_and_self_are_protected(self):
        uid = self.member(role="admin")
        before = self.snapshot()
        for target in (1, uid, 999):
            for action, data in (("role", {"role": "user"}), ("lock", {}), ("password", {"password": "x" * 12})):
                self.do("lan", f"/portal/users/{target}/{action}", data)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.login()[0], 303)

    def test_tc50_root_changes_password_on_the_web(self):
        for old, new, again in (("sai", SECRET, SECRET), ("p" * 12, "ngan", "ngan"), ("p" * 12, SECRET, "khac-nhau-123")):
            self.do("admin", "/portal/account/password", {"old": old, "new": new, "again": again})
            self.assertEqual(self.account("admin")["password"], "")
        other = self.login()[1]["Set-Cookie"].split(";")[0]
        self.do("admin", "/portal/account/password", {"old": "p" * 12, "new": SECRET, "again": SECRET})
        self.assertEqual(self.said("admin"), "Đã đổi mật khẩu")
        self.cookies["thiet-bi-khac"] = other
        self.assertEqual(self.req("thiet-bi-khac", "GET", "/portal")[0], 303)
        self.assertEqual(self.login()[0], 401)
        self.assertEqual(self.login(password=SECRET)[0], 303)
        again = Auth(Service(self.cfg).db, self.cfg)  # khởi động lại, .env không đổi
        self.assertIsNone(again.login("admin", "p" * 12))
        self.assertTrue(again.login("admin", SECRET))
        # Đổi lần nữa, lần này mật khẩu cũ là mật khẩu trên web.
        self.do("admin", "/portal/account/password", {"old": SECRET, "new": TEMP, "again": TEMP})
        self.assertEqual(self.login(password=TEMP)[0], 303)

    def test_tc51_forgotten_root_password_recovers_from_env(self):
        self.do("admin", "/portal/account/password", {"old": "p" * 12, "new": SECRET, "again": SECRET})
        for env in ("gia-tri-moi-1", "p" * 12):  # lần hai: đặt lại giá trị cũ, mật khẩu web không được sống lại
            self.cfg.review_password = env
            auth = Auth(Service(self.cfg).db, self.cfg)
            self.assertIsNone(auth.login("admin", SECRET))
            self.assertTrue(auth.login("admin", env))

    def test_tc52_menu_entry_is_for_admins(self):
        self.member()
        menu = lambda who: self.see(who, "/portal").split("<nav")[1].split("</nav>")[0]
        self.assertIn("Đổi mật khẩu", menu("admin"))
        self.assertNotIn("Đổi mật khẩu", menu("lan"))
        self.assertIn('href="/portal/account"', menu("lan"))

    def test_tc46_own_password_change_keeps_this_session_only(self):
        self.member()
        first = self.cookies["lan"]
        self.enter("lan", SECRET)
        self.do("lan", "/portal/account/password", {"old": SECRET, "new": "mat-khau-thu-hai", "again": "mat-khau-thu-hai"})
        self.see("lan", "/portal")
        self.cookies["lan"] = first
        self.assertEqual(self.req("lan", "GET", "/portal")[0], 303)

    def test_tc47_lockout_is_per_account(self):
        self.member()
        for _ in range(10):
            self.assertEqual(self.login("lan", "sai")[0], 401)
        self.assertEqual(self.login("lan", SECRET)[0], 429)
        self.assertEqual(self.login()[0], 303, "người khác không bị ảnh hưởng")
        for _ in range(10):
            self.assertEqual(self.login("khong-co", "sai")[0], 401)
        self.assertEqual(self.login("khong-co", "sai")[0], 429, "không phân biệt được tên có thật hay không")
        self.do("admin", f"/portal/users/{self.account('lan')['id']}/password", {"password": TEMP})
        self.enter("lan", TEMP)

    def test_tc48_lockout_covers_change_password_and_parallel_guesses(self):
        self.member()
        codes = []
        threads = [threading.Thread(target=lambda: codes.append(self.login("lan", "sai")[0])) for _ in range(16)]
        [t.start() for t in threads], [t.join() for t in threads]
        self.assertEqual((codes.count(401), codes.count(429)), (10, 6))
        self.do("lan", "/portal/account/password", {"old": SECRET, "new": "mat-khau-thu-hai", "again": "mat-khau-thu-hai"})
        self.assertIn("sai quá nhiều lần", self.said("lan"))

    def test_tc49_passwords_are_hashed_and_never_shown(self):
        self.member()
        raw = b"".join(p.read_bytes() for p in self.dir.glob("autopost.db*"))
        for secret in (TEMP, SECRET):
            self.assertNotIn(secret.encode(), raw)
        for path in ("/portal/users", "/portal/logs"):
            page = self.see("admin", path)
            self.assertNotIn(SECRET, page)
            self.assertNotIn(self.account("lan")["password"], page)


class SystemTest(PermissionBase):
    def test_tc60_upgrade_keeps_old_data_and_login(self):
        folder = self.dir / "old"
        folder.mkdir()
        conn = sqlite3.connect(folder / "autopost.db")
        conn.executescript("""
            create table content(id integer primary key autoincrement, topic text not null, material text not null default '',
              script text, video text, ai_generated integer not null default 1, status text not null default 'idea',
              scripted_at real, error text, created_at real not null);
            create table session(id text primary key, expires real not null);
            create table event(id integer primary key autoincrement, at real not null, level text not null,
              content_id integer, message text not null);
            insert into content(topic,created_at) values('Ý tưởng cũ',1);
            insert into event(at,level,message) values(1,'info','việc cũ');""")
        from autopost.auth import Auth
        cfg = Config({"DATA_DIR": str(folder), "REVIEW_PASSWORD": "p" * 12})
        key = Auth(None, cfg)._key("phien-cu")
        conn.execute("insert into session values(?,?)", (key, time.time() + 1000))
        conn.commit(), conn.close()
        for _ in range(2):  # khởi động hai lần vẫn ổn
            svc = Service(cfg)
        self.assertEqual(Auth(svc.db, cfg).user({"Cookie": "op_session=phien-cu"})["username"], "admin")
        row = svc.db.one("select * from content")
        self.assertEqual((row["topic"], row["owner_id"]), ("Ý tưởng cũ", None))
        self.assertEqual(svc.db.one("select * from event")["actor"], "")
        self.assertFalse(perms.Access(svc.db, {"id": 2, "role": "user"}).sees(row))

    def test_tc61_audit_names_the_person(self):
        uid = self.member()
        cid = self.review()
        self.do("admin", f"/portal/video/{cid}/approve", {"platform": "facebook", "caption_facebook": "c"})
        self.http("POST", "/api/tick", {})
        self.do("admin", f"/portal/users/{uid}/lock")
        self.grant("muse.create")
        log = {e["message"].strip(): e["actor"] for e in self.svc.db.all("select * from event")}
        self.assertEqual(log["Video chờ duyệt"], "lan")
        self.assertEqual(log["Duyệt: facebook"], "admin")
        self.assertEqual(log["facebook: published"], "", "n8n là hệ thống")
        self.assertEqual(log["Khóa tài khoản lan"], "admin")
        self.assertEqual(log["Đổi quyền người dùng: bật Tạo video MUSE"], "admin")

    def test_tc62_matrix_survives_restart(self):
        self.grant("muse.create")
        again = Service(Config({"DATA_DIR": str(self.dir)}))
        self.assertTrue(perms.matrix(again.db)["muse.create"])

    def test_tc63_concurrent_users_keep_their_identity(self):
        self.member("lan"), self.member("minh")

        def work(who):
            for i in range(8):
                self.do(who, "/portal/ideas/add", {"topics": f"{who}-{i}"})

        threads = [threading.Thread(target=work, args=(w,)) for w in ("lan", "minh", "admin")]
        [t.start() for t in threads], [t.join() for t in threads]
        rows = self.svc.db.all("select c.topic, a.username from content c join account a on a.id=c.owner_id")
        self.assertEqual(len(rows), 24)
        for r in rows:
            self.assertTrue(r["topic"].startswith(r["username"]), r)

    def test_tc64_api_content_has_no_owner(self):
        self.http("POST", "/api/ideas", {"topic": "từ n8n"})
        self.assertIsNone(self.svc.get(1)["owner_id"])
        self.assertIn("Người tạo: Hệ thống", self.view("/portal/video/1"))


if __name__ == "__main__":
    unittest.main()
