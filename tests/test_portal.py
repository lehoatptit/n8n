"""Kiểm thử các luồng nghiệp vụ trên /portal qua HTTP."""
import json
import shutil
import unittest
import urllib.parse

from test_system import Base, now, video, Rejected, Service
from autopost import auth
from autopost.portal import Portal


class PortalTest(Base):
    def only(self):
        return self.svc.db.one("select * from content order by id desc limit 1")

    def toast(self, path="/portal"):
        page = self.view(path)
        return page.split('role="status">')[1].split("</div>")[0] if 'class="toast' in page else ""

    def put(self, kind, name, data, **query):
        qs = urllib.parse.urlencode({"name": name, **query})
        status, body = self.http("PUT", f"/portal/upload/{kind}?{qs}", data, "user", {"Origin": self.url})
        return status, json.loads(body)

    def written(self):
        self.svc.add_idea("Chủ đề thử")
        cid = self.only()["id"]
        self.post(f"/portal/video/{cid}/write", {})
        self.wait(cid, "review")
        return cid

    def test_http_warning_is_removed_by_browser_on_https(self):
        page = auth.login_page(insecure=True)
        self.assertIn('class="warn"', page)
        self.assertIn("if(location.protocol==='https:')document.querySelector('.warn')?.remove();", page)
        self.assertNotIn('class="warn"', auth.login_page())

    def test_login_page_and_session(self):
        status, body = self.http("GET", "/portal/login", auth=None)
        self.assertEqual(status, 200)
        self.assertIn("All in one solution !", body.decode())
        status, headers, _ = self.login(next_url="/portal/schedule")
        self.assertEqual((status, headers["Location"]), (303, "/portal/schedule"))
        cookie = headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertNotIn("Secure", cookie)
        secure = self.login(extra={"Origin": self.url.replace("http:", "https:")})[1]["Set-Cookie"]
        self.assertIn("Secure", secure)
        auth = {"Cookie": cookie.split(";")[0]}
        self.assertEqual(self.http("GET", "/portal", auth=None, headers=auth)[0], 200)
        self.assertEqual(self.http("GET", "/portal/login", auth=None, headers=auth)[0], 303)

    def test_login_rejects_wrong_input(self):
        for user, password in (("admin", "sai"), ("root", "p" * 12), ("admin", ""), ("quản trị", "mật khẩu")):
            status, headers, body = self.login(user, password)
            self.assertEqual((status, "Set-Cookie" in headers), (401, False), user)
            self.assertIn("Sai tên đăng nhập", body)
        self.assertEqual(self.login(origin=False)[0], 403)
        self.assertEqual(self.login(extra={"Origin": "https://evil.example"})[0], 403)

    def test_login_never_redirects_outside(self):
        for target in ("https://evil.example", "//evil.example", "/portal/../..", "/portal\r\nX: 1", "/api/tick"):
            self.assertEqual(self.login(next_url=target)[1]["Location"], "/portal", target)
        page = self.http("GET", "/portal/login?next=%22%3E%3Cscript%3E", auth=None)[1].decode()
        self.assertNotIn('"><script>', page)

    def test_login_lockout(self):
        for _ in range(10):
            self.assertEqual(self.login(password="sai")[0], 401)
        self.assertEqual(self.login()[0], 429, "đúng mật khẩu cũng phải chờ")

    def test_logout_expiry_and_password_change(self):
        cookie = {"Cookie": self.session()}
        get = lambda: self.http("GET", "/portal", auth=None, headers=cookie)[0]
        self.assertEqual(self.http("POST", "/portal/logout", b"", None, cookie)[0], 403, "CSRF")
        self.assertEqual(get(), 200)
        self.assertEqual(self.http("POST", "/portal/logout", b"", None, {**cookie, "Origin": self.url})[0], 303)
        self.assertEqual(get(), 303, "đã đăng xuất")
        cookie = {"Cookie": self.login()[1]["Set-Cookie"].split(";")[0]}
        self.svc.db.run("update session set expires=1")
        self.assertEqual(get(), 303, "hết hạn")
        cookie = {"Cookie": self.login()[1]["Set-Cookie"].split(";")[0]}
        self.cfg.review_password = "mật khẩu mới"
        self.assertEqual(get(), 303, "đổi mật khẩu")
        self.assertEqual(self.http("POST", "/portal/test/ai", b"", None, {"Origin": self.url})[0], 401)

    def test_forged_cookie(self):
        for value in ("op_session=abc", "op_session=", "rác;;=", "Basic"):
            status = self.http("GET", "/portal", auth=None, headers={"Cookie": value.encode().decode("latin-1")})[0]
            self.assertEqual(status, 303, value)

    def test_every_page_renders_empty_and_with_data(self):
        pages = ("", "/ideas", "/videos", "/schedule", "/assets", "/settings", "/logs")
        for route in pages:
            self.view("/portal" + route)
        self.approved()
        self.svc.add_idea("ý tưởng")
        self.tick(3)
        for route in pages + ("/video/1", "/video/2", "/videos?status=review", "/videos?status=%27%20or%201=1"):
            self.view("/portal" + route)

    def test_old_addresses_redirect_and_unknown_are_safe(self):
        for old, new in (("/review", "/portal"), ("/setup", "/portal/settings"),
                         ("/review/7", "/portal/video/7"), ("/", "/portal")):
            status, headers = self.raw_get(old)
            self.assertEqual((status, headers["Location"]), (302, new), old)
        self.assertEqual(self.http("GET", "/portal/nothing", auth="user")[0], 404)
        self.assertEqual(self.raw_get("/portal/video/999")[0], 303)
        self.assertIn("không tìm thấy", self.toast("/portal/videos"))
        for path in ("/portal/video/999/delete", "/portal/video/999/approve", "/portal/job/999/now"):
            self.assertEqual(self.post(path, {}), 303, path)
        self.assertEqual(self.post("/portal/video/1/format", {}), 404)
        self.assertEqual(self.post("/portal/job/1/reschedule", {"when": "không phải giờ"}), 303)

    def test_ideas_add_many_edit_delete(self):
        self.post("/portal/ideas/add", {"topics": "Một\r\n\r\n<b>Hai</b>\r\n", "material": "m"})
        self.assertEqual(len(self.svc.db.all("select * from content")), 2)
        self.assertNotIn("<b>Hai</b>", self.view("/portal/ideas"))
        self.post("/portal/video/1/update", {"topic": "Đã sửa", "material": "mới"})
        self.assertEqual(self.svc.get(1)["topic"], "Đã sửa")
        self.post("/portal/video/1/delete", {})
        self.assertEqual(len(self.svc.db.all("select * from content")), 1)
        self.post("/portal/ideas/add", {"topics": "x" * 301})
        self.assertIn("300", self.toast("/portal/ideas"))

    def test_br14_br15_protected_content(self):
        cid = self.approved(["facebook"])
        for action, data in (("update", {"topic": "x"}), ("delete", {}), ("reject", {}), ("script", {"voiceover": "x"})):
            self.post(f"/portal/video/{cid}/{action}", data)
            self.assertEqual(self.svc.get(cid)["status"], "approved", action)
        self.assertNotEqual(self.svc.get(cid)["topic"], "x")

    def test_write_now_guards(self):
        self.svc.add_idea("a")
        self.cfg.ai_key = ""
        self.post("/portal/video/1/write", {})
        self.assertIn("khóa Claude", self.toast())
        self.cfg.ai_key = "sk-test-key"
        self.cfg.max_scripts = 0
        self.post("/portal/video/1/write", {})
        self.assertIn("24 giờ", self.toast())
        self.cfg.max_scripts = 3
        self.svc.claim_for_writing(1)
        with self.assertRaises(Rejected):
            self.svc.claim_for_writing(1)  # bấm hai lần
        self.svc.recover()
        self.assertEqual(self.svc.get(1)["status"], "idea")
        self.assertEqual(self.fake.count("ai"), 0)

    def test_br19_br20_ai_errors_and_auto_switch(self):
        self.svc.add_idea("a")
        self.cfg.auto_generate = "off"
        self.assertIsNone(json.loads(self.http("POST", "/api/generate", {})[1])["id"])
        self.cfg.auto_generate = "on"
        self.cfg.max_scripts = 1
        self.fake.faults["ai"] = 429
        self.svc.claim_for_writing(1)
        self.svc.write(1)
        self.assertEqual(self.svc.get(1)["status"], "idea")
        self.fake.faults["ai"] = 401
        self.svc.claim_for_writing(1)  # lỗi tạm thời không ăn vào trần
        self.svc.write(1)
        self.assertEqual(self.svc.get(1)["status"], "failed")
        self.assertIn("401", self.view("/portal/logs"))
        self.post("/portal/video/1/retry", {})
        self.assertEqual(self.svc.get(1)["status"], "idea")

    def test_br16_edit_script_renders_again(self):
        cid = self.written()
        old = self.svc.get(cid)["video"]
        self.post(f"/portal/video/{cid}/script", [("voiceover", "Lời mới"), ("voiceover", "")])
        content = self.wait(cid, "review")
        self.assertNotEqual(content["video"], old)
        self.assertFalse((self.dir / "media" / old).exists())
        self.assertEqual(json.loads(content["script"])["scenes"], [{"voiceover": "Lời mới"}])
        self.post(f"/portal/video/{cid}/script", {"voiceover": "  "})
        self.assertEqual(self.svc.get(cid)["status"], "review")

    def test_render_failure_then_retry(self):
        self.svc.add_idea("a")
        self.fake.faults["tts"] = 401
        self.post("/portal/video/1/write", {})
        self.wait(1, "failed")
        self.fake.faults.clear()
        self.post("/portal/video/1/retry", {})
        self.wait(1, "review")
        self.assertEqual(self.fake.count("ai"), 1, "không gọi AI lại")

    def test_br17_schedule_actions(self):
        cid = self.approved(["facebook"], at=now() + 3600)
        job = lambda: self.jobs()["facebook"]
        self.post("/portal/job/1/reschedule", {"when": "2099-05-01T08:30", "content": str(cid)})
        self.assertIn("01/05 08:30", self.view("/portal/schedule"))
        self.post("/portal/job/1/cancel", {})
        self.assertEqual(job()["status"], "cancelled")
        self.post("/portal/job/1/now", {})
        self.assertEqual(job()["status"], "cancelled", "đã hủy thì không đăng ngay được")
        self.post("/portal/job/1/restore", {})
        self.post("/portal/job/1/now", {})
        self.tick()
        self.assertEqual(job()["status"], "published")
        for action in ("cancel", "now", "restore", "retry"):
            self.post(f"/portal/job/1/{action}", {})
        self.assertEqual(job()["status"], "published")
        self.assertEqual(self.fake.count("fb_finish"), 1)

    def test_cannot_cancel_while_in_flight(self):
        self.approved(["instagram"])
        self.tick()
        self.post("/portal/job/1/cancel", {})
        self.assertEqual(self.jobs()["instagram"]["status"], "working")

    def test_br18_back_to_review(self):
        cid = self.approved(["facebook", "instagram"], at=now() + 3600)
        self.post(f"/portal/video/{cid}/back", {})
        self.assertEqual(self.svc.get(cid)["status"], "approved")
        for job_id in (1, 2):
            self.post(f"/portal/job/{job_id}/cancel", {})
        self.post(f"/portal/video/{cid}/back", {})
        self.assertEqual(self.svc.get(cid)["status"], "review")
        self.assertEqual(self.svc.db.all("select * from job"), [])
        self.svc.approve(cid, {"facebook": "lại"}, now())
        self.tick()
        self.assertEqual(self.jobs()["facebook"]["status"], "published")

    def test_upload_video(self):
        good = (self.shared / "good.mp4").read_bytes()
        status, body = self.put("video", "Video của tôi.mp4", good, caption="chú thích", ai="1")
        self.assertEqual(status, 201, body)
        content = self.only()
        self.assertEqual((content["status"], content["topic"], content["ai_generated"]),
                         ("review", "Video của tôi.mp4", 1))
        for name, data, caption in (("x.mp4", b"rac", "c"), ("x.mp4", (self.shared / "bad.mp4").read_bytes(), "c"),
                                    ("x.mp4", good, "")):
            self.assertEqual(self.put("video", name, data, caption=caption)[0], 400)
        self.assertEqual(len(self.svc.db.all("select * from content")), 1, "không để lại bản ghi rác")
        self.assertEqual([p.name for p in (self.dir / "inbox").iterdir() if p.name.startswith("tmp")], [])

    def test_br21_assets(self):
        png = (self.shared / "bg.png").read_bytes()
        for name in ("ảnh đẹp.png", "ảnh đẹp.png", "../../etc/evil.png"):
            self.assertEqual(self.put("asset", name, png)[0], 201, name)
        names = sorted(p.name for p in video.assets(self.cfg))
        self.assertEqual(len(names), 3, "không ghi đè file cùng tên")
        self.assertIn("ảnh-đẹp.png", names)
        self.assertIn("evil.png", names)
        self.assertEqual(self.put("asset", "a.exe", png)[0], 400)
        self.assertEqual(self.put("asset", "a.png", b"khong phai anh")[0], 400)
        self.assertEqual(self.put("asset", "a.png", b"")[0], 413)
        self.assertEqual(list((self.dir / "tmp").iterdir()), [])
        self.post("/portal/assets/delete", {"name": "../autopost.db"})
        self.assertTrue((self.dir / "autopost.db").exists())
        self.post("/portal/assets/delete", {"name": "evil.png"})
        self.assertEqual(len(video.assets(self.cfg)), 2)
        self.written()  # dựng được với file tên tiếng Việt

    def test_settings_on_portal(self):
        secret = "EAAsecretTOKEN1234567890"
        self.post("/portal/settings", {"FB_PAGE_TOKEN": secret, "FB_DAILY_CAP": "7", "AI_MODEL": "claude-haiku-5-5",
                                       "SCRIPT_STYLE": "vui\r\nngắn", "AUTO_GENERATE": "off", "VIDEO_SECONDS": "30"})
        self.assertEqual((self.cfg.fb_token, self.cfg.caps["facebook"], self.cfg.script_style, self.cfg.video_seconds),
                         (secret, 7, "vui\nngắn", 30))
        page = self.view("/portal/settings")
        self.assertNotIn(secret, page)
        self.assertNotIn("sk-test-key", page)
        self.assertIn("••••7890", page)
        again = Service(type(self.cfg)({"DATA_DIR": str(self.dir)}))
        self.assertEqual((again.cfg.fb_token, again.cfg.ai_model), (secret, "claude-haiku-5-5"))
        self.post("/portal/settings", {"SCRIPT_STYLE": "", "clear_FB_PAGE_TOKEN": "on"})
        self.assertEqual((self.cfg.script_style, self.cfg.fb_token), ("", ""))

    def test_settings_reject_bad_and_protected(self):
        self.post("/portal/settings", {"FB_PAGE_ID": "../me", "IG_USER_ID": "123456"})
        self.assertIn("sai định dạng", self.toast("/portal/settings"))
        self.assertEqual(self.cfg.ig_user_id, "ig")
        for bad in ({"TIKTOK_DAILY_CAP": "99"}, {"AI_MODEL": "gpt"}, {"VIDEO_SECONDS": "500"}):
            self.post("/portal/settings", bad)
            self.assertIn("sai định dạng", self.toast(), bad)
        self.post("/portal/settings", {"GRAPH_BASE": "https://evil.example", "REVIEW_PASSWORD": "x" * 20})
        self.assertEqual((self.cfg.graph, self.cfg.review_password), (self.fake.url, "p" * 12))

    def test_connection_buttons(self):
        def test(name):
            return json.loads(self.http("POST", f"/portal/test/{name}", b"", "user", {"Origin": self.url})[1])

        for name in ("ai", "telegram", "tiktok"):
            self.assertTrue(test(name)["ok"], name)
        self.fake.faults["/v1/voices/v"] = 401
        self.assertIn("401", test("tts")["message"])
        self.assertFalse(test("facebook")["ok"])

    def test_request_to_claude_depends_on_settings(self):
        self.written()
        self.assertEqual(self.fake.ai_request["fallbacks"], "default")
        self.cfg.ai_model, self.cfg.script_style = "claude-haiku-5-5", "hài hước"
        self.written()
        self.assertNotIn("fallbacks", self.fake.ai_request)
        self.assertIn("hài hước", self.fake.ai_request["system"])

    def test_concurrent_clicks_publish_once(self):
        self.approved(["facebook"], at=now() + 3600)
        import threading
        threads = [threading.Thread(target=self.post, args=("/portal/job/1/now", {})) for _ in range(5)]
        threads += [threading.Thread(target=self.svc.tick) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.tick(2)
        self.assertEqual(self.fake.count("fb_finish"), 1)

    # --- liên kết giữa các luồng ---

    def stage_of(self, cid):
        return next(state for c, _, state in Portal(self.svc).contents() if c["id"] == cid)

    def test_stage_follows_jobs_to_done(self):
        cid = self.approved(["facebook", "tiktok"], at=now() + 3600)
        self.assertEqual(self.stage_of(cid), "scheduled")
        for job_id in (1, 2):
            self.post(f"/portal/job/{job_id}/now", {})
        self.tick(3)
        self.assertEqual(self.stage_of(cid), "inbox")
        self.assertIn("Xác nhận", self.view("/portal"))
        self.post("/portal/job/2/confirm", {})
        self.assertEqual(self.stage_of(cid), "done")
        self.assertIn(f"/portal/video/{cid}", self.view("/portal/videos?status=done"))
        self.post("/portal/job/2/confirm", {})
        self.assertIn("không nằm trong hộp nháp", self.toast())

    def test_stage_problem_shows_everywhere(self):
        self.fake.faults["fb_start"] = 400
        cid = self.approved(["facebook"])
        self.tick()
        self.assertEqual(self.stage_of(cid), "problem")
        for path in ("/portal", "/portal/schedule", "/portal/videos?status=problem", f"/portal/video/{cid}"):
            self.assertIn("Đã thấy trên trang" if "video/" in path or "schedule" in path else f"video/{cid}",
                          self.view(path), path)

    def test_add_platform_after_approval(self):
        cid = self.approved(["facebook"])
        self.tick()
        self.assertIn("Đăng thêm nền tảng", self.view(f"/portal/video/{cid}"))
        self.post(f"/portal/video/{cid}/platforms", {"platform": "instagram", "caption_instagram": "IG"})
        self.tick(3)
        self.assertEqual({p: j["status"] for p, j in self.jobs().items()},
                         {"facebook": "published", "instagram": "published"})
        self.post(f"/portal/video/{cid}/platforms", {"platform": "facebook", "caption_facebook": "lần nữa"})
        self.assertIn("đã có bài đăng", self.toast())
        self.assertEqual(self.fake.count("fb_finish"), 1)

    def test_add_platform_needs_approved_content(self):
        cid = self.written()
        self.post(f"/portal/video/{cid}/platforms", {"platform": "facebook", "caption_facebook": "x"})
        self.assertEqual(self.svc.db.all("select * from job"), [])

    def test_restore_rejected(self):
        cid = self.written()
        self.post(f"/portal/video/{cid}/reject", {})
        self.post(f"/portal/video/{cid}/restore", {})
        self.assertEqual(self.svc.get(cid)["status"], "review")
        self.post(f"/portal/video/{cid}/restore", {})
        self.assertEqual(self.svc.get(cid)["status"], "review")

    def test_edit_caption_before_publish_only(self):
        cid = self.approved(["facebook"], at=now() + 3600)
        self.post("/portal/job/1/caption", {"caption": "Caption mới", "content": str(cid)})
        self.assertEqual(self.jobs()["facebook"]["caption"], "Caption mới")
        self.post("/portal/job/1/caption", {"caption": "x" * 2201})
        self.assertEqual(self.jobs()["facebook"]["caption"], "Caption mới")
        self.post("/portal/job/1/now", {})
        self.tick()
        self.post("/portal/job/1/caption", {"caption": "muộn rồi"})
        self.assertEqual(self.jobs()["facebook"]["caption"], "Caption mới")

    def test_unconfigured_platform_holds_then_resumes(self):
        self.approved(["facebook"])
        token, self.cfg.fb_token = self.cfg.fb_token, ""
        self.tick()
        job = self.jobs()["facebook"]
        self.assertEqual((job["status"], job["attempts"]), ("queued", 0))
        self.assertIn("chưa cấu hình", job["error"])
        self.cfg.fb_token = token
        self.svc.db.run("update job set next_at=0")
        self.tick()
        self.assertEqual(self.jobs()["facebook"]["status"], "published")

    def test_restart_cleans_half_imported(self):
        self.svc.db.run("insert into content(topic,status,created_at) values('x','rendering_import',1)")
        self.svc.recover()
        self.assertEqual(self.svc.db.all("select * from content"), [])

    def test_search_and_filters(self):
        cid = self.written()
        self.assertIn(f"video/{cid}", self.view("/portal/videos?q=" + urllib.parse.quote("chủ đề")))
        self.assertNotIn(f'href="/portal/video/{cid}"', self.view("/portal/videos?q=khongco"))
        self.assertNotIn(f'href="/portal/video/{cid}"', self.view("/portal/videos?status=done"))
        page = self.view("/portal/videos?q=%22%3E%3Cscript%3Ealert(1)%3C/script%3E")
        self.assertNotIn("<script>alert", page)

    def test_badges_and_brand(self):
        self.written()
        page = self.view("/portal")
        self.assertIn("Oneplatform", page)
        self.assertIn("All in one solution !", page)
        self.assertRegex(page, r"<span>Video</span><em>1</em>")

    def test_every_link_and_form_target_exists(self):
        """Không có liên kết hay nút bấm nào trỏ tới đường dẫn không tồn tại."""
        import re
        self.approved(["facebook"], at=now() + 3600)
        self.svc.add_idea("ý")
        project = self.svc.projects.create("ý", 1)
        self.svc.projects.add_scene(project)
        self.svc.projects.add_cast(project)
        pages = ["/portal/projects", "/portal/project/1", "/portal/project/1?step=2", "/portal/project/1/voices?cast=1", "/portal", "/portal/ideas", "/portal/videos", "/portal/clips", "/portal/schedule", "/portal/assets", "/portal/voices", "/portal/muse", "/portal/muse/voices",
                 "/portal/lipsync", "/portal/settings", "/portal/logs", "/portal/users", "/portal/permissions", "/portal/account", "/portal/video/1", "/portal/video/2", "/portal/review"]
        routes = re.compile(r"/portal(/(static/[a-z]+\.css|review|ideas|projects|project/\d+(/voices)?|muse(/voices)?|lipsync|videos|clips|schedule|assets|voices|settings|logs|users|permissions|account|video/\d+))?")
        posts = re.compile(r"/portal/(settings(/auto)?|logout|projects/add|project/\d+/(save|voice|speak|stretch|delete)|permissions|users/add|ideas/(add|write-all)|jobs/retry|assets/delete|voices/choose|muse/(create|choose)|lipsync/(voice|muse|latentsync|delete|choose)|video/\d+/(write|delete|update|retry|"
                           r"script|approve|reject|back|restore|platforms|rename|lipsync|version|drop)|job/\d+/(now|reschedule|cancel|restore|"
                           r"published|retry|caption|confirm))")
        for path in pages:
            page = self.view(path)
            for href in re.findall(r'href="(/portal[^"#?]*)', page):
                self.assertTrue(routes.fullmatch(href), f"{path}: {href}")
            for action in re.findall(r'method="post" action="([^"]+)"', page):
                self.assertTrue(posts.fullmatch(action), f"{path}: {action}")
    # --- chọn giọng đọc ---

    def test_voice_library_lists_vietnamese_with_preview(self):
        self.fake.faults["plan"] = 401  # không biết gói thì vẫn nhắc
        page = self.view("/portal/voices?gender=female&q=Yen&page=1")
        self.assertEqual({k: self.fake.voice_query[k] for k in ("language", "gender", "search", "page")},
                         {"language": "vi", "gender": "female", "search": "Yen", "page": "1"})
        self.assertIn("https://cdn.example/vi.mp3", page)
        self.assertNotIn("Bao Yen <b>", page)
        self.assertNotIn("javascript:", page)
        self.assertIn("cần gói trả phí", page)
        self.assertIn("page=2", page)
        self.assertIn("Giọng tôi", self.view("/portal/voices?tab=mine"))
        self.view("/portal/voices?page=abc&gender=x")

    def test_choose_voice_from_library_and_own(self):
        self.post("/portal/voices/choose", {"voice": "lib1", "owner": "own1", "name": "Bao Yen"})
        self.assertEqual((self.cfg.tts_voice, self.fake.count("voice_add")), ("added1", 1))
        self.post("/portal/voices/choose", {"voice": "mine1", "owner": "", "name": "Giọng tôi"})
        self.assertEqual((self.cfg.tts_voice, self.fake.count("voice_add")), ("mine1", 1))
        self.assertIn("Đang dùng", self.view("/portal/voices?tab=mine"))
        self.assertEqual(Service(type(self.cfg)({"DATA_DIR": str(self.dir)})).cfg.tts_voice, "mine1")

    def test_choose_voice_failures_keep_old_voice(self):
        old = self.cfg.tts_voice
        self.fake.faults["voice_add"] = 401
        self.post("/portal/voices/choose", {"voice": "lib1", "owner": "own1", "name": "x"})
        self.assertIn("gói trả phí", self.toast())
        for bad in ({"voice": "../../v1/x"}, {"voice": "a", "owner": "b/c"}, {"voice": ""}):
            self.post("/portal/voices/choose", bad)
        self.assertEqual(self.cfg.tts_voice, old)

    def test_picker_lives_in_settings_and_returns_there(self):
        self.assertIn("data-picker", self.view("/portal/settings"))
        self.assertIn('id="voice-picker"', self.view("/portal/voices"))
        data = urllib.parse.urlencode({"voice": "mine1", "back": "settings"}).encode()
        conn = __import__("http.client").client.HTTPConnection(urllib.parse.urlsplit(self.url).netloc, timeout=10)
        conn.request("POST", "/portal/voices/choose", data, {"Cookie": self.session(), "Origin": self.url})
        self.assertEqual(conn.getresponse().getheader("Location"), "/portal/settings")
        conn.close()
        self.cfg.tts_key = ""
        self.assertNotIn('href="/portal/voices" data-picker', self.view("/portal/settings"))

    def test_no_voice_means_no_paid_ai_call(self):
        self.cfg.tts_voice = ""
        self.svc.add_idea("a")
        self.post("/portal/video/1/write", {})
        self.assertIn("chưa chọn giọng", self.toast())
        self.assertIsNone(json.loads(self.http("POST", "/api/generate", {})[1])["id"])
        self.assertEqual((self.svc.get(1)["status"], self.fake.count("ai")), ("idea", 0))
        self.assertIn('href="/portal/voices"', self.view("/portal"))

    def test_voice_page_errors(self):
        self.fake.faults["voice_library"] = 401
        self.assertIn("quyền đọc Voices", self.view("/portal/voices"))
        self.fake.faults["voice_library"] = 500
        self.assertIn("Không lấy được", self.view("/portal/voices"))
        self.cfg.tts_key = ""
        self.assertIn("API key", self.view("/portal/voices"))

    # --- video MUSE ---

    def order(self, seconds="10", prompt="Bà nấu canh\nlời thoại", caption="Tiêu đề <hay>\n#bep"):
        """Đặt video và gửi ngay trong luồng này để kết quả ổn định."""
        cid = self.svc.muse_create(prompt, seconds, caption)
        self.svc.muse_submit(cid)
        return cid

    def state(self, cid):
        return self.svc.get(cid)["status"]

    def test_muse_from_portal_to_review_and_four_platforms(self):
        self.cfg.youtube_id = self.cfg.youtube_secret = self.cfg.youtube_refresh = "y" * 12
        self.post("/portal/muse/create", {"prompt": "Bà nấu canh", "seconds": "8", "caption": "Canh chua"})
        cid = self.only()["id"]
        self.wait(cid, "muse_running")
        self.assertEqual(self.fake.muse_request, {"model": "muse-video-2.0", "prompt": "Bà nấu canh",
                                                  "duration": 8, "ratio": "9:16", "resolution": "720p"})
        status, body = self.http("POST", "/api/muse/tick", {})
        self.assertEqual((status, json.loads(body)["jobs"]), (200, [{"id": cid, "status": "review"}]))
        page = self.view(f"/portal/video/{cid}")
        for name in ("facebook", "instagram", "tiktok", "youtube"):
            self.assertIn(f"caption_{name}", page)
        self.assertNotIn("Sửa ý tưởng", page)
        self.assertEqual(list((self.dir / "inbox").glob("muse-*")), [])
        self.post(f"/portal/video/{cid}/approve", {"platform": "youtube", "caption_youtube": "Canh chua\nngon"})
        self.svc.tick()
        self.assertEqual(self.svc.db.one("select status from job")["status"], "published")
        self.assertTrue(self.fake.yt_meta["status"]["containsSyntheticMedia"])

    def test_muse_input_limits_and_daily_cap(self):
        for seconds, prompt, caption in (("3", "a", "c"), ("31", "a", "c"), ("x", "a", "c"), ("10", " ", "c"),
                                         ("10", "a", "#a " * 31)):
            with self.assertRaises(Rejected):
                self.svc.muse_create(prompt, seconds, caption)
        self.cfg.muse_max = 2
        self.order(), self.order()
        with self.assertRaisesRegex(Rejected, "đã đạt 2"):
            self.svc.muse_create("a", "10", "c")
        self.cfg.muse_key = ""
        with self.assertRaisesRegex(Rejected, "khóa MUSE"):
            self.svc.muse_create("a", "10", "c")
        self.assertEqual(self.fake.count("muse_create"), 2)
        self.assertIn("Nhập Meta Model API key", self.view("/portal/muse"))

    def test_muse_rejected_order_is_free(self):
        self.fake.faults["muse_create"] = 400
        cid = self.order()
        self.assertEqual(self.state(cid), "failed")
        self.assertEqual(self.svc.db.one("select count(*) n from muse")["n"], 0)

    def test_muse_unknown_outcome_never_resends_by_itself(self):
        for fault in ("drop", 500):
            self.fake.faults["muse_create"] = fault
            cid = self.order()
            self.assertIn("tính tiền hai lần", self.svc.get(cid)["error"])
            self.svc.muse_tick(), self.svc.muse_tick(), self.svc.muse_submit(cid)
        self.assertEqual(self.fake.count("muse_create"), 2)
        self.assertIn("Tạo lại (tính phí)", self.view(f"/portal/video/{cid}"))
        del self.fake.faults["muse_create"]
        self.assertEqual(self.svc.retry_content(cid), "muse_wait")
        self.svc.muse_tick()
        self.assertEqual((self.state(cid), self.fake.count("muse_create")), ("review", 3))

    def test_muse_restart_while_sending(self):
        cid = self.svc.muse_create("a", "10", "c")
        self.svc.db.run("update content set status='muse_sending'")
        self.svc.recover()
        self.assertEqual(self.state(cid), "failed")
        self.svc.muse_tick()
        self.assertEqual(self.fake.count("muse_create"), 0)

    def test_muse_slow_render_rechecks_for_free(self):
        self.fake.muse_state = "in_progress"
        cid = self.order()
        self.svc.muse_tick()
        self.assertEqual(self.state(cid), "muse_running")
        self.svc.db.run("update muse set watch_at=watch_at-4000")
        self.svc.muse_tick()
        self.assertEqual(self.state(cid), "failed")
        self.assertIn("miễn phí", self.view(f"/portal/video/{cid}"))
        self.cfg.muse_max = 1  # kiểm tra lại không tính vào hạn mức
        self.assertEqual(self.svc.retry_content(cid), "muse_running")
        self.fake.muse_state = "completed"
        self.svc.muse_tick()
        self.assertEqual((self.state(cid), self.fake.count("muse_create")), ("review", 1))

    def test_muse_failure_then_paid_retry(self):
        self.fake.muse_state = "failed"
        cid = self.order()
        self.svc.muse_tick()
        self.assertIn("content_policy_violation", self.svc.get(cid)["error"])
        self.assertEqual(self.svc.retry_content(cid), "muse_wait")

    def test_muse_download_problems(self):
        self.fake.faults["muse_content"] = 500
        cid = self.order()
        self.svc.muse_tick()
        self.assertEqual(self.state(cid), "muse_running")
        del self.fake.faults["muse_content"]
        self.fake.muse_redirect = True
        self.svc.muse_tick()
        self.assertEqual((self.state(cid), self.fake.leaked), ("review", None), "không mang key sang máy chủ khác")
        self.fake.muse_redirect = False
        self.fake.muse_video = (self.shared / "bad.mp4").read_bytes()
        bad = self.order()
        self.svc.muse_tick()
        self.assertEqual(self.state(bad), "failed")
        self.assertEqual(list((self.dir / "inbox").glob("muse-*")), [])

    # --- YouTube ---

    def youtube_job(self):
        self.cfg.youtube_id = self.cfg.youtube_secret = self.cfg.youtube_refresh = "y" * 12
        cid = self.order()
        self.svc.muse_tick()
        self.svc.approve(cid, {"youtube": "Tiêu đề <hay>\nmô tả #bep"}, now())
        return self.svc.db.one("select id from job")["id"]

    def run_due(self):
        self.svc.db.run("update job set next_at=0")
        self.svc.tick()
        return self.svc.db.one("select * from job")

    def test_youtube_publish_sends_metadata_once(self):
        self.youtube_job()
        job = self.run_due()
        self.assertEqual((job["status"], job["post_id"]), ("published", "yt-video"))
        self.assertEqual(self.fake.yt_meta["snippet"]["title"], "Tiêu đề ‹hay›")
        self.assertEqual(self.fake.yt_meta["status"]["privacyStatus"], "public")
        self.assertFalse(self.fake.yt_meta["status"]["selfDeclaredMadeForKids"])
        self.assertEqual(self.fake.yt_bytes, self.fake.muse_video)
        self.run_due()
        self.assertEqual(self.fake.yt_posts, 1)

    def test_youtube_interrupted_upload_resumes(self):
        self.youtube_job()
        self.fake.yt_fault = "half"
        self.assertEqual(self.run_due()["status"], "working")
        self.assertEqual(self.run_due()["status"], "published")
        self.assertEqual((self.fake.yt_posts, self.fake.yt_bytes), (1, self.fake.muse_video))

    def test_youtube_lost_response_does_not_duplicate(self):
        self.youtube_job()
        self.fake.yt_fault = "lost"
        self.run_due()
        self.assertEqual(self.run_due()["status"], "published")
        self.assertEqual((self.fake.yt_posts, self.fake.count("yt_put")), (1, 1))

    def test_youtube_expired_session_after_send_needs_human(self):
        self.youtube_job()
        self.fake.yt_fault = "lost"
        self.run_due()
        self.fake.yt_fault = "gone"
        self.assertEqual(self.run_due()["status"], "needs_check")
        self.assertEqual(self.fake.yt_posts, 1)

    def test_youtube_private_lock_and_rejection_are_not_reported_as_published(self):
        self.youtube_job()
        self.fake.yt_status = {"privacyStatus": "private"}
        job = self.run_due()
        self.assertEqual(job["status"], "needs_check")
        self.assertIn("riêng tư", job["error"])
        self.svc.resolve(job["id"], "retry")
        self.fake.yt_status = {"uploadStatus": "rejected", "rejectionReason": "duplicate"}
        self.assertEqual(self.run_due()["status"], "failed")

    def test_youtube_refused_init_fails_cleanly(self):
        self.youtube_job()
        self.fake.faults["yt_init"] = 403
        job = self.run_due()
        self.assertEqual((job["status"], job["publish_sent"]), ("failed", 0))

    def test_youtube_and_muse_settings(self):
        self.post("/portal/settings", {"YOUTUBE_CLIENT_ID": "c" * 12, "YOUTUBE_CLIENT_SECRET": "s" * 12,
                                       "YOUTUBE_REFRESH_TOKEN": "r" * 12, "MUSE_MAX_PER_DAY": "5"})
        self.assertIn("youtube", self.cfg.enabled_platforms())
        self.assertEqual(self.cfg.muse_max, 5)
        for name in ("youtube", "muse"):
            body = self.http("POST", f"/portal/test/{name}", b"", "user", {"Origin": self.url})[1]
            self.assertTrue(json.loads(body)["ok"], name)

del Base  # lớp nền không có test

if __name__ == "__main__":
    unittest.main()
