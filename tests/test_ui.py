"""Giao diện mới và các thao tác đi kèm. Mỗi test_tcNNN ứng với mã trong docs/11-test-case-giao-dien.md."""
import json
import re
import threading
import unittest
import urllib.parse
from datetime import datetime, timedelta, timezone

from test_permissions import PermissionBase
from test_system import now
from autopost import settings, video, voices
from autopost.explain import explain

VN = timezone(timedelta(hours=7))
ROBOTS = ('POST rupload.facebook.com/video -> 400: {"debug_info":{"retriable":false,"type":"FileUrlProcessingError",'
          '"message":"HTTP error code 403: robots.txt"}}')


def local(seconds):
    return (datetime.now(VN) + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M")


class UiBase(PermissionBase):
    def broken(self, n=1, platforms=("facebook",), error=ROBOTS, status="failed"):
        """n video đã duyệt nhưng đăng lỗi; trả về mã các bài đăng."""
        made = []
        for _ in range(n):
            cid = self.svc.import_video("good.mp4", "caption")
            self.svc.approve(cid, {p: "caption" for p in platforms}, now() - 60)
            made += [j["id"] for j in self.svc.db.all("select id from job where content_id=? order by id", cid)]
        for i in made:
            self.svc.db.update("job", i, status=status, error=error)
        return made

    def job(self, i):
        return self.svc.db.one("select * from job where id=?", i)

    def head(self, who, path, **headers):
        import http.client
        conn = http.client.HTTPConnection(urllib.parse.urlsplit(self.url).netloc, timeout=30)
        cookie = {"Cookie": self.cookies[who] if who in self.cookies else self.session()} if who else {}
        conn.request("GET", path, headers={**cookie, **headers})
        res = conn.getresponse()
        out = res.status, dict(res.headers), res.read()
        conn.close()
        return out


class FilesTest(UiBase):
    def test_tc100_static_files_are_public_but_contained(self):
        for name, kind in (("portal.css", "text/css"), ("portal.js", "text/javascript"), ("bvp-vietnamese-400.woff2", "font/woff2")):
            status, headers, body = self.head(None, "/portal/static/" + name)
            self.assertEqual((status, headers["Content-Type"].split(";")[0]), (200, kind))
            self.assertIn("immutable", headers["Cache-Control"])
            self.assertTrue(body)
        for bad in ("", "../web.py", "..%2fweb.py", "%2e%2e/web.py", "khong-co.css", "/etc/passwd", "portal.css/"):
            self.assertEqual(self.head(None, "/portal/static/" + bad)[0], 404, bad)

    def test_tc101_pages_load_nothing_from_outside(self):
        self.review("admin")
        for page in ("", "/ideas", "/videos", "/video/1", "/schedule", "/assets", "/settings", "/logs", "/users", "/review"):
            body = self.see("admin", "/portal" + page)
            self.assertEqual(re.findall(r'(?:src|srcset|poster)="(https?:[^"]*)"', body), [], page)
            self.assertEqual(re.findall(r'<link[^>]+href="(https?:[^"]*)"', body), [], page)
        css = self.head(None, "/portal/static/portal.css")[2].decode() + self.head(None, "/portal/static/fonts.css")[2].decode()
        for url in re.findall(r"url\(([^)]+)\)", css):
            self.assertTrue(url.strip("\"'").startswith("data:") or self.head(None, "/portal/static/" + url.strip("\"'"))[0] == 200, url)

    def test_tc102_thumbnails_follow_permissions_and_deletion(self):
        self.member()
        self.member("hoa")
        cid = self.review("lan")
        name = self.svc.get(cid)["video"]
        status, headers, body = self.head("lan", f"/portal/thumb/{cid}")
        self.assertEqual((status, headers["Content-Type"], body[:2]), (200, "image/jpeg", b"\xff\xd8"))
        self.assertIn("private", headers["Cache-Control"])
        self.assertEqual(self.head("admin", f"/portal/thumb/{cid}")[0], 200)
        self.assertEqual(self.head("hoa", f"/portal/thumb/{cid}")[0], 404, "video của người khác")
        self.assertNotEqual(self.head(None, f"/portal/thumb/{cid}")[0], 200)
        self.assertEqual(self.head("admin", "/portal/thumb/999")[0], 404)
        self.assertTrue(video.thumb_path(self.cfg, name).is_file())
        self.do("lan", f"/portal/video/{cid}/delete")
        self.assertFalse(video.thumb_path(self.cfg, name).exists())

    def test_tc103_broken_video_still_shows_the_page(self):
        cid = self.review("admin")
        (self.cfg.data / "media" / self.svc.get(cid)["video"]).write_bytes(b"hong")
        self.assertEqual(self.head("admin", f"/portal/thumb/{cid}")[0], 404)
        self.see("admin", "/portal/videos")
        (self.cfg.data / "media" / self.svc.get(cid)["video"]).unlink()
        self.see("admin", f"/portal/video/{cid}")
        self.assertEqual(list((self.cfg.data / "thumbs").glob("*.tmp.jpg")), [])

    def test_tc104_assets_preview_and_permissions(self):
        self.member()
        data = (self.shared / "bg.png").read_bytes()
        name = urllib.parse.quote("nền bếp.png")
        self.assertEqual(self.req("lan", "PUT", f"/portal/upload/asset?name={name}", data=data)[0], 201)
        saved = video.assets(self.cfg)[0].name
        url = "/portal/asset/" + urllib.parse.quote(saved)
        self.assertIn(url, self.see("lan", "/portal/assets"))
        self.assertEqual(self.head("lan", url)[1]["Content-Type"], "image/jpeg")
        self.assertEqual(self.head("lan", url + "?full=1")[2], data)
        for bad in ("khong-co.png", "..%2Fportal.db", "../portal.db", "%2e%2e%2f%2e%2e%2fetc%2fpasswd"):
            self.assertEqual(self.head("lan", "/portal/asset/" + bad)[0], 404, bad)
        self.deny("assets.upload")
        self.assertNotEqual(self.head("lan", url)[0], 200)

    def test_tc105_video_seek_ranges(self):
        cid = self.review("admin")
        path = "/media/" + self.svc.get(cid)["video"]
        full = self.head("admin", path)[2]
        status, headers, part = self.head("admin", path, Range="bytes=100-199")
        self.assertEqual((status, part, headers["Content-Range"]), (206, full[100:200], f"bytes 100-199/{len(full)}"))
        self.assertEqual(self.head("admin", path, Range="bytes=100-")[2], full[100:])
        self.assertEqual(self.head("admin", path, Range=f"bytes={len(full)}-")[0], 416)


class RetryTest(UiBase):
    def test_tc110_banner_groups_same_cause_in_vietnamese(self):
        self.broken(2)
        page = self.see("admin", "/portal")
        self.assertIn("2 video chưa đăng được lên Facebook", page)
        self.assertIn("Đăng lại cả 2", page)
        self.assertNotIn("debug_info", page)

    def test_tc111_bulk_retry_publishes_each_once(self):
        ids = self.broken(2)
        self.assertEqual(self.do("admin", "/portal/jobs/retry", {"job": ids, "back": "/portal"}), 303)
        self.assertIn("Đang đăng lại 2 bài", self.said("admin"))
        self.do("admin", "/portal/jobs/retry", {"job": ids, "back": "/portal"})  # bấm lần hai
        self.assertIn("không còn bài nào", self.said("admin"))
        self.tick(2)
        self.assertEqual([self.job(i)["status"] for i in ids], ["published"] * 2)
        self.assertEqual(self.fake.count("fb_finish"), 2)

    def test_tc112_bulk_retry_skips_unclear_results(self):
        clear, unclear = self.broken(1)[0], self.broken(1, status="needs_check")[0]
        self.do("admin", "/portal/jobs/retry", {"job": [clear, unclear]})
        self.assertEqual((self.job(clear)["status"], self.job(unclear)["status"]), ("queued", "needs_check"))
        done = self.broken(1, status="published")[0]
        self.do("admin", "/portal/jobs/retry", {"job": [done]})
        self.assertEqual(self.job(done)["status"], "published")

    def test_tc113_bulk_retry_permissions(self):
        self.member()
        i = self.broken(1)[0]
        self.assertEqual(self.do("lan", "/portal/jobs/retry", {"job": [i]}), 403)
        self.grant("schedule.manage")  # có quyền nhưng nội dung không phải của mình
        self.do("lan", "/portal/jobs/retry", {"job": [i]})
        self.assertEqual(self.job(i)["status"], "failed")
        self.assertEqual(self.req("admin", "POST", "/portal/jobs/retry", {"job": [i]}, origin=False)[0], 403, "CSRF")

    def test_tc114_bulk_retry_bad_input(self):
        for bad in ({}, {"job": ["abc"]}, {"job": ["9" * 30]}, {"job": ["-1"]}):
            status, headers, _ = self.req("admin", "POST", "/portal/jobs/retry", bad)
            self.assertLess(status, 500, bad)
        i = self.broken(1)[0]
        headers = self.req("admin", "POST", "/portal/jobs/retry", {"job": [i], "back": "https://evil.example"})[1]
        self.assertEqual(headers["Location"], "/portal/schedule")

    def test_tc115_retry_at_a_chosen_time(self):
        i = self.broken(1)[0]
        self.do("admin", f"/portal/job/{i}/retry", {"mode": "schedule", "when": local(-3600)})
        self.assertEqual(self.job(i)["status"], "failed", "giờ đã qua")
        self.do("admin", f"/portal/job/{i}/retry", {"mode": "schedule", "when": ""})
        self.assertEqual(self.job(i)["status"], "failed", "chưa chọn giờ")
        self.do("admin", f"/portal/job/{i}/retry", {"mode": "schedule", "when": local(7200)})
        self.assertEqual(self.job(i)["status"], "queued")
        self.assertAlmostEqual(self.job(i)["scheduled_at"], now() + 7200, delta=61)
        self.tick(2)
        self.assertEqual((self.job(i)["status"], self.fake.count("fb_start")), ("queued", 0))

    def test_tc116_double_click_retry_resolves_once(self):
        i, errors = self.broken(1)[0], []

        def press():
            try:
                self.svc.resolve(i, "retry")
            except Exception as exc:
                errors.append(exc)
        threads = [threading.Thread(target=press) for _ in range(6)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(errors), 5)

    def test_tc117_card_button_matches_state(self):
        self.broken(1)
        self.assertIn("Đăng lại", self.see("admin", "/portal/videos"))
        self.member()
        self.grant("content.view_all")
        page = self.see("lan", "/portal/videos")
        self.assertNotIn("/retry", page)


class CaptionTest(UiBase):
    def test_tc120_one_caption_for_every_channel(self):
        ids = self.broken(1, ("facebook", "instagram"))
        self.do("admin", f"/portal/job/{ids[0]}/caption", {"caption": "Mới\r\nDòng hai", "also": ids[1]})
        self.assertEqual([self.job(i)["caption"] for i in ids], ["Mới\nDòng hai"] * 2)

    def test_tc121_shared_caption_cannot_reach_other_videos(self):
        mine, other = self.broken(1)[0], self.broken(1)[0]
        self.do("admin", f"/portal/job/{mine}/caption", {"caption": "chen vào", "also": other})
        self.assertEqual(self.job(other)["caption"], "caption")
        for bad in ("abc", "9" * 30):
            self.assertLess(self.do("admin", f"/portal/job/{mine}/caption", {"caption": "x", "also": bad}), 500)

    def test_tc122_failed_job_takes_new_caption_then_retries(self):
        i = self.broken(1)[0]
        self.do("admin", f"/portal/job/{i}/caption", {"caption": "Đã sửa"})
        self.do("admin", f"/portal/job/{i}/retry")
        self.tick(2)
        self.assertEqual((self.job(i)["status"], self.job(i)["caption"]), ("published", "Đã sửa"))
        self.do("admin", f"/portal/job/{i}/caption", {"caption": "muộn"})
        self.assertEqual(self.job(i)["caption"], "Đã sửa")

    def test_tc123_unclear_job_keeps_caption(self):
        i = self.broken(1, status="needs_check")[0]
        self.do("admin", f"/portal/job/{i}/caption", {"caption": "khác"})
        self.assertEqual(self.job(i)["caption"], "caption")


class IdeaTest(UiBase):
    def test_tc130_write_all_stops_at_daily_limit(self):
        self.cfg.max_scripts = 2
        self.do("admin", "/portal/ideas/add", {"topics": "a\nb\nc"})
        self.assertIn("Đã thêm 3 ý tưởng", self.said("admin"))
        self.do("admin", "/portal/ideas/write-all")
        said = self.said("admin")
        self.assertIn("đang viết 2 ý tưởng", said)
        self.assertIn("24 giờ", said)
        self.wait(1, "review")
        self.wait(2, "review")
        self.assertEqual((self.svc.get(3)["status"], self.fake.count("ai")), ("idea", 2))

    def test_tc131_write_all_with_bad_key_spares_the_rest(self):
        self.fake.faults["ai"] = 401
        self.do("admin", "/portal/ideas/add", {"topics": "a\nb\nc"})
        self.do("admin", "/portal/ideas/write-all")
        self.wait(1, "failed")
        self.wait(3, "idea")
        self.assertEqual((self.svc.get(2)["status"], self.svc.get(2)["scripted_at"], self.fake.count("ai")), ("idea", None, 1))

    def test_tc132_write_all_guards(self):
        self.do("admin", "/portal/ideas/write-all")
        self.assertIn("không có ý tưởng nào", self.said("admin"))
        self.do("admin", "/portal/ideas/add", {"topics": "của admin"})
        self.cfg.ai_key = ""
        self.do("admin", "/portal/ideas/write-all")
        self.assertIn("khóa Claude", self.said("admin"))
        self.cfg.ai_key = "sk-test-key"
        self.member()
        self.do("lan", "/portal/ideas/write-all")  # chỉ viết ý tưởng của mình
        self.assertEqual((self.svc.get(1)["status"], self.fake.count("ai")), ("idea", 0))
        self.deny("content.produce")
        self.assertEqual(self.do("lan", "/portal/ideas/write-all"), 403)

    def test_tc133_auto_switch(self):
        self.do("admin", "/portal/settings/auto", {})
        self.assertEqual(self.cfg.auto_generate, "off")
        self.do("admin", "/portal/settings/auto", {"auto": "on"})
        self.assertEqual(self.cfg.auto_generate, "on")
        self.assertEqual(self.cfg.tts_voice, "v", "không đụng cấu hình khác")
        self.member()
        self.assertNotIn("/portal/settings/auto", self.see("lan", "/portal/ideas"))
        self.assertEqual(self.do("lan", "/portal/settings/auto", {}), 403)
        self.assertEqual(self.cfg.auto_generate, "on")


class ScheduleTest(UiBase):
    def test_tc140_week_shows_posts_on_their_day(self):
        cid = self.review("admin")
        at = now() + 3 * 86400
        self.svc.approve(cid, {"facebook": "c"}, at)
        day = datetime.fromtimestamp(at, VN).date()
        column = self.see("admin", "/portal/schedule").split(f'id="d{day}"')[1].split("</section>")[0]
        self.assertIn(f"/portal/video/{cid}", column)
        later = self.see("admin", f"/portal/schedule?from={day + timedelta(days=1)}")
        self.assertIn("Ngoài 7 ngày này", later)
        for bad in ("abc", "2026-13-45", "0001-01-01", "9999-12-31", "%22%3E%3Cscript%3E"):
            self.assertNotIn('"><script>', self.see("admin", "/portal/schedule?from=" + bad))

    def test_tc141_drag_target_reschedules(self):
        cid = self.review("admin")
        self.svc.approve(cid, {"facebook": "c"}, now() + 3600)
        self.do("admin", "/portal/job/1/reschedule", {"when": local(2 * 86400), "content": "0"})
        self.assertAlmostEqual(self.job(1)["scheduled_at"], now() + 2 * 86400, delta=61)

    def test_tc142_day_from_calendar_prefills_the_approval(self):
        cid = self.review("admin")
        day = (datetime.now(VN) + timedelta(days=4)).strftime("%Y-%m-%d")
        self.assertIn(f'value="{day}T', self.see("admin", f"/portal/video/{cid}?when={day}"))
        for bad in ("2020-01-01", "x", "9999-99-99"):
            self.see("admin", f"/portal/video/{cid}?when={bad}")

    def test_tc143_viewer_sees_no_controls(self):
        self.member()
        cid = self.review("lan")
        self.svc.approve(cid, {"facebook": "c"}, now() + 3600)
        page = self.see("lan", "/portal/schedule")
        self.assertIn(f"/portal/video/{cid}", page)
        self.assertNotIn("/portal/job/", page)
        self.assertNotIn("draggable", page)


class ReviewTest(UiBase):
    def test_tc150_review_one_after_another(self):
        first, second = self.review("admin"), self.review("admin", "Hai")
        self.assertIn("Duyệt 1 trên 2", self.see("admin", "/portal/review"))
        _, headers, _ = self.req("admin", "POST", f"/portal/video/{first}/approve",
                                 {"platform": "facebook", "caption_facebook": "c", "mode": "schedule", "when": local(7200), "back": "review"})
        self.assertEqual((self.svc.get(first)["status"], headers["Location"]), ("approved", "/portal/review"))
        _, headers, _ = self.req("admin", "POST", f"/portal/video/{second}/reject", {"reason": "mờ", "back": "review"})
        self.assertEqual((self.svc.get(second)["status"], headers["Location"]), ("rejected", "/portal/videos"))
        self.assertIn("Không còn video nào chờ duyệt", self.see("admin", "/portal/review"))

    def test_tc151_review_needs_permission(self):
        self.member()
        self.review("lan")
        self.assertEqual(self.req("lan", "GET", "/portal/review")[0], 403)
        self.grant("content.approve")
        other = self.review("admin", "Của admin")
        page = self.see("lan", f"/portal/review?id={other}")
        self.assertNotIn("Của admin", page)
        self.assertIn("Duyệt 1 trên 1", page)


class ExplainTest(unittest.TestCase):
    def test_tc160_known_errors_read_as_plain_vietnamese(self):
        cases = [(ROBOTS, "facebook", "không tải được file", "Lỗi 403", ""),
                 ('POST graph.facebook.com/x -> 400: {"error":{"code":190,"type":"OAuthException","message":"expired"}}', "facebook", "hết hạn", "Lỗi 400", "facebook"),
                 ('POST api.anthropic.com/v1/messages -> 401: {"error":{"message":"invalid x-api-key"}}', "", "Claude không nhận khóa", "Lỗi 401", "ai"),
                 ("POST api.elevenlabs.io/v1/x -> 429: ", "", "giới hạn số lần", "Lỗi 429", ""),
                 ("POST open.tiktokapis.com/v2 -> 503: <html>", "tiktok", "sự cố", "Lỗi 503", "")]
        for error, platform, text, code, section in cases:
            fault = explain(error, platform)
            self.assertIn(text, fault.text, error)
            self.assertEqual((fault.code, fault.section), (code, section), error)
            self.assertTrue(fault.raw)

    def test_tc161_odd_errors_never_crash(self):
        for error in (None, "", "x", "-> 400:", 'POST a -> 400: [1]', 'POST a -> 400: {"error":null}', 'POST a -> 400: {"error":[]}',
                      'POST a -> 400: 5', 'POST a -> 400: {"error":{"code":{"a":1}}}', "KeyError: 'id'", "ngoài ý muốn <script>"):
            fault = explain(error, "facebook")
            self.assertTrue(fault.title and isinstance(fault.text, str), error)

    def test_tc162_unclear_result_warns_about_duplicates(self):
        fault = explain("không xác định được kết quả đăng", "facebook")
        self.assertIn("thành hai bài", fault.text)


class LogTest(UiBase):
    def test_tc170_repeated_errors_are_one_line(self):
        cid = self.review("admin")
        for _ in range(3):
            self.svc.log("facebook: failed " + ROBOTS, cid, "error")
        page = self.see("admin", "/portal/logs")
        self.assertEqual(page.count("Lặp lại 3 lần"), 1)
        self.assertIn("Phản hồi gốc", page)

    def test_tc171_filters(self):
        cid = self.review("admin")
        self.svc.log("facebook: failed " + ROBOTS, cid, "error")
        self.svc.log("Đổi cấu hình")
        self.svc.db.run("insert into event(at,level,message) values(?,?,?)", now() - 20 * 86400, "info", "Chuyện cũ zz")
        see = lambda q: self.see("admin", "/portal/logs?" + q).split('class="card log"')[-1]
        self.assertNotIn("Đổi cấu hình", see("kind=error"))
        self.assertIn("Đổi cấu hình", see("kind="))
        self.assertNotIn("Chuyện cũ zz", see("days=7"))
        self.assertIn("Chuyện cũ zz", see("days=30"))
        self.assertIn("Không có hoạt động nào", see("q=khongcogi"))
        page = self.see("admin", "/portal/logs?kind=x&days=-5&who=%22%3E%3Cscript%3E&q=%22%3E%3Cscript%3E")
        self.assertNotIn('"><script>', page)

    def test_tc172_messages_are_escaped(self):
        self.svc.log("<img src=x onerror=alert(1)>", None, "error")
        self.svc.log('facebook: failed POST a -> 400: {"error":{"message":"<script>x</script>"}}', None, "error")
        page = self.see("admin", "/portal/logs")
        self.assertNotIn("<img src=x", page)
        self.assertNotIn("<script>x", page)


class SettingsTest(UiBase):
    def test_tc180_connection_result_is_kept_until_the_key_changes(self):
        self.assertIn("Đã lưu, chưa kiểm tra", self.see("admin", "/portal/settings"))
        self.assertTrue(json.loads(self.req("admin", "POST", "/portal/test/ai")[2])["ok"])
        self.assertTrue(settings.last_check(self.svc.db, "ai")["ok"])
        self.assertIn("Đã kết nối", self.see("admin", "/portal/settings"))
        self.do("admin", "/portal/settings", {"CHANNEL_STYLE": "vui"})
        self.assertTrue(settings.last_check(self.svc.db, "ai"))
        self.do("admin", "/portal/settings", {"ANTHROPIC_API_KEY": "sk-ant-moi-123456"})
        self.assertIsNone(settings.last_check(self.svc.db, "ai"))

    def test_tc181_page_never_prints_keys(self):
        page = self.see("admin", "/portal/settings")
        for secret in ("sk-test-key", "muse-test-key"):
            self.assertNotIn(secret, page)

    def test_tc182_region_filter(self):
        cards, _ = voices.library(self.cfg, region="north")
        self.assertEqual([c["id"] for c in cards], ["lib1"])
        self.assertEqual(voices.library(self.cfg, region="south")[0], [])
        self.assertNotIn("Xấu", self.see("admin", "/portal/voices?region=north"))
        self.see("admin", "/portal/voices?region=%3Cx%3E")

    def test_tc183_chosen_voice_shows_its_name(self):
        self.do("admin", "/portal/voices/choose", {"voice": "mine1", "name": "Giọng tôi", "preview": "javascript:alert(1)"})
        page = self.see("admin", "/portal/voices")
        self.assertIn("Giọng tôi", page)
        self.assertNotIn("javascript:", page)


class MembersTest(UiBase):
    def test_tc190_members_and_permissions_share_a_page(self):
        self.member()
        for path in ("/portal/users", "/portal/permissions"):
            page = self.see("admin", path)
            self.assertIn("lan", page)
            self.assertIn('value="muse.create"', page)
        self.assertEqual(self.req("lan", "GET", "/portal/users")[0], 403)
        self.assertEqual(self.req("admin", "POST", "/portal/permissions", {"perm": ["muse.create"]})[1]["Location"], "/portal/users")


if __name__ == "__main__":
    unittest.main()
