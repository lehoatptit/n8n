"""Kiểm thử hệ thống và nghiệp vụ. Nền tảng ngoài được giả lập; FFmpeg là thật.

Chạy: python -m unittest discover -s tests -v   (cần ffmpeg, ffprobe trong PATH
hoặc biến FFMPEG, FFPROBE)
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from autopost import video  # noqa: E402
from autopost.core import Config, now  # noqa: E402
from autopost.service import Rejected, Service, parse_llm  # noqa: E402
from autopost.web import make_handler  # noqa: E402

FFMPEG = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
FFPROBE = os.environ.get("FFPROBE") or shutil.which("ffprobe")


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"


class Fake:
    """Giả lập mọi dịch vụ ngoài. faults[khóa] = mã HTTP hoặc 'drop' (nhận rồi mất phản hồi)."""

    def __init__(self, voice):
        self.voice = voice
        self.calls, self.faults, self.messages = [], {}, []
        self.ig_status = "FINISHED"
        self.fb_published = self.fb_uploaded = False
        self.uploaded = b""
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def handle_any(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                fake.handle(self, body)

            do_GET = do_POST = do_PUT = handle_any

        self.server, self.url = serve(Handler)

    def count(self, key):
        return self.calls.count(key)

    def handle(self, h, body):
        path = urllib.parse.urlsplit(h.path).path
        form = dict(urllib.parse.parse_qsl(body.decode("latin1"))) if h.command == "POST" else {}
        key, data = path, {}
        if "text-to-speech" in path:
            key = "tts"
        elif path.endswith("/sendMessage"):
            key = "telegram"
            self.messages.append(json.loads(body)["text"])
        elif path.endswith("/media"):
            key, data = "ig_create", {"id": "ig-container"}
        elif path.endswith("/media_publish"):
            key, data = "ig_publish", {"id": "ig-post"}
        elif path.endswith("/ig-container"):
            key, data = "ig_status", {"status_code": self.ig_status}
        elif path.endswith("/video_reels"):
            if form.get("upload_phase") == "start":
                key, data = "fb_start", {"video_id": "fb-video", "upload_url": self.url + "/rupload"}
            else:
                key, data = "fb_finish", {"success": True}
        elif path == "/rupload":
            key, data = "fb_upload", {"success": True}
            with urllib.request.urlopen(h.headers["file_url"]) as res:  # Meta tải file từ máy chủ mình
                self.uploaded = res.read()
        elif path.endswith("/fb-video"):
            done = lambda flag: {"status": "complete" if flag else "not_started"}
            key, data = "fb_status", {"status": {"publishing_phase": done(self.fb_published),
                                                  "uploading_phase": done(self.fb_uploaded)}}
        elif path.endswith("/oauth/token/"):
            key, data = "tt_token", {"access_token": "a", "refresh_token": "r2", "expires_in": 7200}
        elif path.endswith("/inbox/video/init/"):
            key, data = "tt_init", {"data": {"publish_id": "tt-1", "upload_url": self.url + "/tt-upload"},
                                    "error": {"code": "ok"}}
        elif path == "/tt-upload":
            key = "tt_upload"
            self.range = h.headers["Content-Range"]
        elif path.endswith("/status/fetch/"):
            key, data = "tt_status", {"data": {"status": "SEND_TO_USER_INBOX"}, "error": {"code": "ok"}}
        self.calls.append(key)
        fault = self.faults.get(key)
        if fault == "drop":
            if key == "fb_finish":
                self.fb_published = True
            h.close_connection = True
            return
        payload = self.voice if key == "tts" and not fault else json.dumps(data).encode()
        h.send_response(fault or (201 if key == "tt_upload" else 200))
        h.send_header("Content-Length", str(len(payload)))
        h.end_headers()
        h.wfile.write(payload)


def llm(stop="end_turn", script=None):
    script = script or {
        "scenes": [{"voiceover": "Xin chào, đây là video thử nghiệm: 100% tiếng Việt, có dấu 'nháy' và \\ gạch."},
                   {"voiceover": "Cảnh thứ hai kết thúc tại đây, cảm ơn bạn đã xem."}],
        "captions": {"facebook": "Bài FB #thu", "instagram": "Bài IG #thu", "tiktok": "Bài TT #thu"},
        "fact_flags": ["<script>alert(1)</script>"]}
    return {"stop_reason": stop, "content": [{"type": "thinking", "thinking": ""},
                                             {"type": "text", "text": json.dumps(script)}]}


@unittest.skipUnless(FFMPEG and FFPROBE, "thiếu ffmpeg/ffprobe")
class SystemTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())

        def make(*args):
            subprocess.run([FFMPEG, "-y", "-v", "error", *args], check=True, cwd=cls.shared)

        make("-f", "lavfi", "-i", "sine=frequency=300:duration=2", "voice.mp3")
        make("-f", "lavfi", "-i", "color=c=green:s=640x480", "-frames:v", "1", "bg.png")
        make("-f", "lavfi", "-i", "testsrc=s=1080x1920:r=30:d=4", "-f", "lavfi", "-i", "sine=d=4",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "good.mp4")
        make("-f", "lavfi", "-i", "testsrc=s=1920x1080:r=30:d=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "bad.mp4")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, ignore_errors=True)

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.fake = Fake((self.shared / "voice.mp3").read_bytes())
        env = {"DATA_DIR": str(self.dir), "APP_API_TOKEN": "t" * 32, "REVIEW_PASSWORD": "p" * 12,
               "GRAPH_BASE": self.fake.url, "TIKTOK_BASE": self.fake.url, "TTS_BASE": self.fake.url,
               "TELEGRAM_BASE": self.fake.url, "TELEGRAM_BOT_TOKEN": "x", "TELEGRAM_CHAT_ID": "1",
               "FB_PAGE_ID": "page", "FB_PAGE_TOKEN": "tok", "IG_USER_ID": "ig", "TIKTOK_CLIENT_KEY": "k",
               "TIKTOK_CLIENT_SECRET": "s", "TIKTOK_REFRESH_TOKEN": "r1", "TTS_VOICE_ID": "v", "ELEVENLABS_API_KEY": "k",
               "FFMPEG": FFMPEG, "FFPROBE": FFPROBE}
        self.cfg = Config(env)
        self.svc = Service(self.cfg)
        self.app, self.url = serve(make_handler(self.svc))
        self.cfg.public_url = self.url
        (self.dir / "inbox").mkdir()
        shutil.copy(self.shared / "good.mp4", self.dir / "inbox")
        shutil.copy(self.shared / "bad.mp4", self.dir / "inbox")

    def tearDown(self):
        for server in (self.app, self.fake.server):
            server.shutdown()
            server.server_close()
        shutil.rmtree(self.dir, ignore_errors=True)

    # --- tiện ích ---

    def http(self, method, path, body=None, auth="api", headers=None):
        headers = dict(headers or {})
        if auth == "api":
            headers["Authorization"] = "Bearer " + "t" * 32
        elif auth == "user":
            headers["Authorization"] = "Basic " + base64.b64encode(b"admin:" + b"p" * 12).decode()
        data = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.url + path, data=data, headers=headers, method=method)

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args):
                return None

        try:
            with urllib.request.build_opener(NoRedirect).open(req) as res:
                return res.status, res.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def approved(self, platforms=("facebook", "instagram", "tiktok"), at=None):
        cid = self.svc.import_video("good.mp4", "caption #a")
        self.svc.approve(cid, {p: f"caption {p}" for p in platforms}, at or now() - 1)
        return cid

    def jobs(self):
        return {j["platform"]: j for j in self.svc.db.all("select * from job order by id")}

    def tick(self, times=1):
        for _ in range(times):
            self.svc.db.run("update job set next_at=0")
            self.svc.tick()

    # --- AC01-AC03: luồng chính qua HTTP ---

    def test_ac01_ac02_full_flow_from_idea_to_all_platforms(self):
        (self.dir / "assets").mkdir()
        shutil.copy(self.shared / "bg.png", self.dir / "assets")
        self.assertEqual(self.http("POST", "/api/ideas", {"topic": "Chủ đề", "material": "Tư liệu"})[0], 201)
        idea = json.loads(self.http("GET", "/api/ideas/next")[1])
        self.assertEqual(idea["topic"], "Chủ đề")
        self.assertEqual(json.loads(self.http("GET", "/api/ideas/next")[1]), {}, "ý tưởng đã giữ chỗ")
        self.svc.save_script(idea["id"], llm())
        self.svc.render(idea["id"])
        content = self.svc.get(idea["id"])
        self.assertEqual(content["status"], "review", content["error"])
        info = video.probe(self.cfg, self.dir / "media" / content["video"])
        self.assertEqual(video.check(info), [])
        self.assertAlmostEqual(float(info["format"]["duration"]), 4.5, delta=0.6)
        self.assertIn("chờ duyệt", self.fake.messages[-1])

        status, page = self.http("GET", f"/review/{idea['id']}", auth="user")
        self.assertEqual(status, 200)
        self.assertIn(b"&lt;script&gt;", page)
        self.assertNotIn(b"<script>alert", page)
        form = urllib.parse.urlencode([("platform", "facebook"), ("platform", "instagram"), ("platform", "tiktok"),
                                       ("caption_facebook", "FB"), ("caption_instagram", "IG"),
                                       ("caption_tiktok", "TT"), ("when", "")]).encode()
        status, body = self.http("POST", f"/review/{idea['id']}/approve", form, auth="user",
                                 headers={"Origin": self.url})
        self.assertEqual(status, 303, body)
        self.tick(3)
        self.assertEqual({p: j["status"] for p, j in self.jobs().items()},
                         {"facebook": "published", "instagram": "published", "tiktok": "inbox"},
                         [j["error"] for j in self.jobs().values()])
        for key in ("fb_finish", "ig_publish", "tt_upload"):
            self.assertEqual(self.fake.count(key), 1, key)
        self.assertEqual(self.fake.uploaded, (self.dir / "media" / content["video"]).read_bytes())
        self.assertTrue(any("TT" in m and "nhãn nội dung AI" in m for m in self.fake.messages), "AC09")
        self.tick(3)
        self.assertEqual(self.fake.count("fb_finish"), 1, "BR02")

    def test_ac03_cannot_approve_twice(self):
        cid = self.approved()
        with self.assertRaises(Rejected):
            self.svc.approve(cid, {"facebook": "x"}, now())
        self.assertEqual(len(self.svc.db.all("select * from job")), 3)

    def test_ac04_future_job_is_not_published(self):
        self.approved(at=now() + 3600)
        self.tick(2)
        self.assertEqual(self.fake.calls.count("fb_start") + self.fake.calls.count("ig_create"), 0)

    # --- AC05: mất phản hồi ---

    def test_ac05_facebook_lost_response_is_reconciled_not_resent(self):
        self.approved(["facebook"])
        self.fake.faults["fb_finish"] = "drop"
        self.tick()
        self.assertEqual(self.jobs()["facebook"]["status"], "working")
        self.fake.faults.clear()
        self.tick(2)
        self.assertEqual(self.jobs()["facebook"]["status"], "published")
        self.assertEqual(self.fake.count("fb_finish"), 1)

    def test_ac05_instagram_lost_response_goes_to_needs_check(self):
        self.approved(["instagram"])
        self.fake.faults["ig_publish"] = "drop"
        self.tick(2)
        self.fake.faults.clear()
        self.tick(3)
        self.assertEqual(self.jobs()["instagram"]["status"], "needs_check")
        self.assertEqual(self.fake.count("ig_publish"), 1)

    def test_ac05_crash_after_publish_sent_never_resends(self):
        self.approved(["instagram"])
        self.tick()
        self.svc.db.run("update job set publish_sent=1")  # tiến trình chết ngay sau khi gửi
        self.tick(3)
        self.assertEqual(self.fake.count("ig_publish"), 0)
        self.assertEqual(self.jobs()["instagram"]["status"], "needs_check")

    def test_locked_job_is_skipped_until_lock_expires(self):
        self.approved(["facebook"])
        self.svc.db.run("update job set locked_until=?", now() + 600)
        self.tick()
        self.assertEqual(self.fake.count("fb_start"), 0)
        self.svc.db.run("update job set locked_until=?", now() - 1)
        self.tick()
        self.assertEqual(self.jobs()["facebook"]["status"], "published")

    def test_concurrent_ticks_publish_once(self):
        self.approved(["facebook"])
        other = Service(self.cfg)  # như hai tiến trình dùng chung database
        threads = [threading.Thread(target=s.tick) for s in (self.svc, other, self.svc, other)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(self.fake.count("fb_finish"), 1)

    # --- AC06-AC08: lỗi và hạn mức ---

    def test_ac06_transient_errors_stop_after_five_attempts(self):
        self.approved(["instagram"])
        self.fake.faults["ig_create"] = 503
        self.tick(8)
        job = self.jobs()["instagram"]
        self.assertEqual((job["status"], job["attempts"]), ("failed", 5))
        self.assertEqual(self.fake.count("ig_create"), 5)

    def test_ac06_recovers_after_rate_limit(self):
        self.approved(["instagram"])
        self.fake.faults["ig_create"] = 429
        self.tick()
        self.fake.faults.clear()
        self.tick(2)
        self.assertEqual(self.jobs()["instagram"]["status"], "published")

    def test_ac07_rejection_fails_one_platform_only(self):
        self.approved()
        self.fake.faults["ig_create"] = 400
        self.tick(3)
        jobs = self.jobs()
        self.assertEqual(jobs["instagram"]["status"], "failed")
        self.assertEqual(jobs["facebook"]["status"], "published")
        self.assertEqual(jobs["tiktok"]["status"], "inbox")
        self.assertTrue(any("instagram: failed" in m for m in self.fake.messages))

    def test_facebook_broken_upload_starts_a_new_session(self):
        self.approved(["facebook"])
        self.fake.faults["fb_upload"] = 500
        self.tick()
        self.fake.faults.clear()
        self.tick(3)
        self.assertEqual(self.jobs()["facebook"]["status"], "published")
        self.assertEqual((self.fake.count("fb_start"), self.fake.count("fb_finish")), (2, 1))

    def test_rejected_publish_call_is_failed_and_can_be_retried(self):
        self.approved(["facebook"])
        self.fake.faults["fb_finish"] = 400
        self.tick()
        job = self.jobs()["facebook"]
        self.assertEqual((job["status"], job["publish_sent"]), ("failed", 0))
        self.fake.faults.clear()
        self.svc.resolve(job["id"], "retry")
        self.tick()
        self.assertEqual(self.jobs()["facebook"]["status"], "published")

    def test_ac08_daily_cap_postpones_without_counting_an_attempt(self):
        self.cfg.caps["facebook"] = 1
        self.approved(["facebook"])
        self.approved(["facebook"])
        self.tick(3)
        first, second = self.svc.db.all("select * from job order by id")
        self.assertEqual(first["status"], "published")
        self.assertEqual((second["status"], second["attempts"]), ("queued", 0))
        self.assertIn("hạn mức", second["error"])

    def test_tiktok_chunk_range_and_token_rotation(self):
        self.approved(["tiktok"])
        self.tick(2)
        size = (self.shared / "good.mp4").stat().st_size
        self.assertEqual(self.fake.range, f"bytes 0-{size - 1}/{size}")
        self.assertEqual(self.svc.db.one("select value from kv where key='tiktok_refresh'")["value"], "r2")

    def test_missing_video_file_fails_cleanly(self):
        self.approved(["tiktok"])
        for f in (self.dir / "media").iterdir():
            f.unlink()
        self.tick()
        self.assertEqual(self.jobs()["tiktok"]["status"], "failed")

    # --- quy tắc nghiệp vụ ---

    def test_br01_br12_unreviewed_or_rejected_cannot_be_scheduled(self):
        cid = self.svc.import_video("good.mp4", "c")
        self.tick()
        self.assertEqual(self.fake.count("fb_start"), 0)
        self.svc.reject(cid)
        with self.assertRaises(Rejected):
            self.svc.approve(cid, {"facebook": "x"}, now())

    def test_br04_wrong_video_is_refused(self):
        with self.assertRaises(Rejected) as ctx:
            self.svc.import_video("bad.mp4", "c")
        self.assertIn("9:16", str(ctx.exception))
        with self.assertRaises(Rejected):
            self.svc.import_video("../autopost.db", "c")

    def test_br05_caption_limits_leave_content_in_review(self):
        cid = self.svc.import_video("good.mp4", "c")
        for caption in ("", "a" * 2201, " ".join(f"#t{i}" for i in range(31))):
            with self.assertRaises(Rejected):
                self.svc.approve(cid, {"facebook": caption}, now())
        with self.assertRaises(Rejected):
            self.svc.approve(cid, {"youtube": "x"}, now())
        self.assertEqual(self.svc.get(cid)["status"], "review")

    def test_br11_daily_script_limit_and_stale_claim(self):
        self.cfg.max_scripts = 2
        for i in range(3):
            self.svc.add_idea(f"y{i}")
        self.assertEqual([bool(self.svc.next_idea()) for _ in range(3)], [True, True, False])
        self.svc.db.run("update content set scripted_at=? where status='scripting'", now() - 90000)
        self.assertEqual(self.svc.next_idea()["topic"], "y0", "ý tưởng kẹt được lấy lại")

    def test_bad_ai_responses_fail_the_content(self):
        for response in (llm("refusal"), llm("max_tokens"), llm(script={"scenes": []}), {"stop_reason": "end_turn"}):
            with self.assertRaises(Rejected):
                parse_llm(response)

    def test_tts_failure_marks_content_failed(self):
        self.svc.add_idea("y")
        idea = self.svc.next_idea()
        self.svc.save_script(idea["id"], llm())
        self.fake.faults["tts"] = 401
        self.svc.render(idea["id"])
        self.assertEqual(self.svc.get(idea["id"])["status"], "failed")
        self.assertIn("lỗi", self.fake.messages[-1])

    # --- bảo mật ---

    def test_security(self):
        self.assertEqual(self.http("GET", "/api/ideas/next", auth=None)[0], 401)
        self.assertEqual(self.http("GET", "/api/ideas/next", auth="user")[0], 401)
        self.assertEqual(self.http("POST", "/api/tick", {}, auth=None)[0], 401)
        self.assertEqual(self.http("GET", "/review", auth=None)[0], 401)
        self.assertEqual(self.http("GET", "/review", auth="api")[0], 401)
        form = b"topic=x"
        self.assertEqual(self.http("POST", "/review/idea", form, auth="user")[0], 403)
        self.assertEqual(self.http("POST", "/review/idea", form, auth="user",
                                   headers={"Origin": "https://evil.example"})[0], 403)
        for path in ("/media/../autopost.db", "/media/%2e%2e%2fautopost.db", "/media/..%5cautopost.db"):
            self.assertEqual(self.http("GET", path, auth=None)[0], 404, path)
        self.assertEqual(self.http("POST", "/api/ideas", b"not json")[0], 400)
        self.assertEqual(self.http("POST", "/api/ideas", [1])[0], 400)

    def test_overview_shows_work_and_health(self):
        self.assertEqual(self.http("GET", "/review/overview", auth=None)[0], 401)
        page = self.http("GET", "/review/overview", auth="user")[1].decode()
        self.assertIn("chưa thấy chạy", page)
        self.svc.add_idea("<b>x</b>")
        self.approved(["facebook"], at=now() + 3600)
        self.svc.import_video("good.mp4", "c")
        self.tick()
        status, body = self.http("GET", "/review/overview", auth="user")
        page = body.decode()
        self.assertEqual(status, 200)
        for text in ("đang chạy", "chờ duyệt", "queued", "ý tưởng: <b>1</b>"):
            self.assertIn(text, page)
        self.assertNotIn("<b>x</b>", page)

    def test_settings_page_saves_without_leaking_secrets(self):
        self.assertEqual(self.http("GET", "/setup", auth=None)[0], 401)
        secret = "EAAsecretTOKEN1234567890"

        def post(fields, origin=self.url):
            return self.http("POST", "/setup", urllib.parse.urlencode(fields).encode(),
                             auth="user", headers={"Origin": origin})

        self.assertEqual(post({"FB_PAGE_TOKEN": secret}, "https://evil.example")[0], 403)
        self.assertEqual(self.cfg.fb_token, "tok")
        self.assertEqual(post({"FB_PAGE_TOKEN": secret, "FB_DAILY_CAP": "7", "FB_PAGE_ID": ""})[0], 303)
        self.assertEqual((self.cfg.fb_token, self.cfg.caps["facebook"], self.cfg.fb_page_id), (secret, 7, "page"))
        page = self.http("GET", "/setup", auth="user")[1].decode()
        self.assertNotIn(secret, page)
        self.assertIn("••••7890", page)
        again = Service(Config({"DATA_DIR": str(self.dir)}))
        self.assertEqual((again.cfg.fb_token, again.cfg.caps["facebook"]), (secret, 7), "giữ sau khi khởi động lại")
        post({"clear_FB_PAGE_TOKEN": "on"})
        self.assertNotIn("facebook", self.cfg.enabled_platforms())

    def test_settings_rejects_bad_values_and_protected_keys(self):
        def post(fields):
            return self.http("POST", "/setup", urllib.parse.urlencode(fields).encode(),
                             auth="user", headers={"Origin": self.url})

        status, body = post({"FB_PAGE_ID": "../me", "IG_USER_ID": "123456"})
        self.assertEqual(status, 200)
        self.assertIn("Sai định dạng", body.decode())
        self.assertEqual(self.cfg.ig_user_id, "ig", "sai một ô thì không lưu gì")
        self.assertEqual(post({"TIKTOK_DAILY_CAP": "99"})[0], 200)
        post({"GRAPH_BASE": "https://evil.example", "REVIEW_PASSWORD": "x" * 20, "APP_API_TOKEN": "y" * 20})
        self.assertEqual((self.cfg.graph, self.cfg.review_password), (self.fake.url, "p" * 12))

    def test_settings_connection_test(self):
        def test(name):
            return json.loads(self.http("POST", f"/setup/test/{name}", b"", auth="user",
                                        headers={"Origin": self.url})[1])

        self.assertTrue(test("telegram")["ok"])
        self.assertTrue(test("tiktok")["ok"])
        self.fake.faults["/v1/voices/v"] = 401
        result = test("tts")
        self.assertFalse(result["ok"])
        self.assertIn("401", result["message"])
        self.assertFalse(test("facebook")["ok"], "phản hồi thiếu dữ liệu")

    def test_media_supports_range(self):
        cid = self.svc.import_video("good.mp4", "c")
        path = "/media/" + self.svc.get(cid)["video"]
        status, body = self.http("GET", path, auth=None, headers={"Range": "bytes=0-9"})
        self.assertEqual((status, len(body)), (206, 10))
        self.assertEqual(self.http("GET", path, auth=None, headers={"Range": "bytes=999999999-"})[0], 416)


class WorkflowFilesTest(unittest.TestCase):
    """Kiểm tra cấu trúc file workflow. Không thay cho việc import thử vào n8n."""

    def test_connections_and_routes(self):
        files = sorted((Path(__file__).parents[1] / "n8n").glob("*.json"))
        self.assertEqual(len(files), 3)
        for file in files:
            flow = json.loads(file.read_text(encoding="utf-8"))
            names = {n["name"] for n in flow["nodes"]}
            for source, out in flow["connections"].items():
                self.assertIn(source, names)
                self.assertTrue(all(link["node"] in names for link in out["main"][0]))
            self.assertNotIn("$env", file.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
