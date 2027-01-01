"""Kiểm thử các luồng nghiệp vụ trên /portal qua HTTP."""
import json
import shutil
import unittest
import urllib.parse

from test_system import Base, now, video, Rejected, Service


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


del Base  # lớp nền không có test

if __name__ == "__main__":
    unittest.main()
