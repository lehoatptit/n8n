"""Kiểm thử hệ thống và nghiệp vụ. Nền tảng ngoài được giả lập; FFmpeg là thật.

Chạy: python -m unittest discover -s tests -v   (cần ffmpeg, ffprobe trong PATH
hoặc biến FFMPEG, FFPROBE)
"""
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from autopost import video, voices  # noqa: E402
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
        self.muse_state, self.muse_video, self.muse_request, self.muse_redirect = "completed", b"", None, False
        self.leaked, self.plan, self.fal_auth = None, "creator", None
        self.yt_bytes, self.yt_posts, self.yt_meta, self.yt_status = b"", 0, None, {}
        self.yt_fault = None  # 'half' | 'lost' | 'gone'
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def handle_any(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                fake.handle(self, body)

            do_GET = do_POST = do_PUT = handle_any

        self.server, self.url = serve(Handler)

    def send(self, h, code, payload=b"", headers=()):
        h.send_response(code)
        for name, value in headers:
            h.send_header(name, value)
        h.send_header("Content-Length", str(len(payload)))
        h.end_headers()
        h.wfile.write(payload)

    def muse(self, h, path, body):
        if path == "/cdn":
            self.leaked = h.headers.get("Authorization")
            return self.send(h, 200, self.muse_video)
        key = ("muse_create" if h.command == "POST" else "muse_content" if path.endswith("/content")
               else "muse_list" if path == "/v1/videos" else "muse_status")
        self.calls.append(key)
        fault = self.faults.get(key)
        if key == "muse_create":
            self.muse_request = json.loads(body)
        if fault == "drop":
            h.close_connection = True
        elif fault:
            self.send(h, fault, b"{}")
        elif key == "muse_content" and self.muse_redirect:
            self.send(h, 302, headers=[("Location", self.url.replace("127.0.0.1", "localhost") + "/cdn")])
        elif key == "muse_content":
            self.send(h, 200, self.muse_video)
        else:
            error = {"code": "content_policy_violation", "message": "bị chặn"} if self.muse_state == "failed" else None
            self.send(h, 200, json.dumps({"id": "video_1", "status": self.muse_state, "error": error}).encode())

    def youtube(self, h, path, body):
        if path == "/google/token":
            self.calls.append("yt_token")
            return self.send(h, self.faults.get("yt_token") or 200, b'{"access_token":"y","expires_in":3600}')
        if path == "/upload/youtube/v3/videos":
            self.calls.append("yt_init")
            if self.faults.get("yt_init"):
                return self.send(h, self.faults["yt_init"], b"{}")
            self.yt_posts += 1
            self.yt_bytes, self.yt_meta = b"", json.loads(body)
            return self.send(h, 200, headers=[("Location", self.url + "/yt-session")])
        size = int((h.headers.get("Content-Range") or f"/{len(body)}").rsplit("/", 1)[1])
        done = json.dumps({"id": "yt-video", "status": {"uploadStatus": "uploaded", "privacyStatus": "public",
                                                        **self.yt_status}}).encode()
        if self.yt_fault == "gone":
            return self.send(h, 404, b"{}")
        if body:
            self.calls.append("yt_put")
            fault, self.yt_fault = self.yt_fault, None
            if fault == "half":  # đứt giữa chừng: chỉ nhận được một nửa
                self.yt_bytes += body[:len(body) // 2]
                h.close_connection = True
                return
            self.yt_bytes += body
            if fault == "lost":  # nhận đủ nhưng mất phản hồi
                h.close_connection = True
                return
        else:
            self.calls.append("yt_query")
        if len(self.yt_bytes) >= size:
            return self.send(h, 201, done)
        received = [("Range", f"bytes=0-{len(self.yt_bytes) - 1}")] if self.yt_bytes else []
        return self.send(h, 308, headers=received)

    def count(self, key):
        return self.calls.count(key)

    def handle(self, h, body):
        path = urllib.parse.urlsplit(h.path).path
        form = dict(urllib.parse.parse_qsl(body.decode("latin1"))) if h.command == "POST" else {}
        key, data = path, {}
        if path.startswith("/v1/videos") or path == "/cdn":
            return self.muse(h, path, body)
        if path in ("/google/token", "/upload/youtube/v3/videos", "/yt-session"):
            return self.youtube(h, path, body)
        if path == "/v1/messages":
            key, data = "ai", llm()
            self.ai_request = json.loads(body)
        elif path == "/v1/shared-voices":
            self.voice_query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(h.path).query))
            key, data = "voice_library", {"has_more": True, "voices": [
                {"voice_id": "lib1", "public_owner_id": "own1", "name": "Bao Yen <b>", "gender": "female",
                 "accent": "northern", "free_users_allowed": False, "preview_url": "https://cdn.example/en.mp3",
                 "verified_languages": [{"language": "vi", "model_id": "eleven_flash_v2_5",
                                         "preview_url": "https://cdn.example/vi.mp3"}]},
                {"voice_id": "lib2", "public_owner_id": "own2", "name": "Xấu", "preview_url": "javascript:alert(1)"}]}
        elif path == "/v1/user/subscription":
            key, data = "plan", {"tier": self.plan, "status": "free" if self.plan == "free" else "active"}
        elif path == "/v1/models/pricing":
            self.fal_auth = h.headers.get("Authorization")
            key, data = "fal_check", {"prices": []}
        elif path == "/v2/voices":
            key, data = "voice_mine", {"has_more": False, "voices": [
                {"voice_id": "mine1", "name": "Giọng tôi", "labels": {"gender": "male"},
                 "preview_url": "https://cdn.example/me.mp3"}]}
        elif path.startswith("/v1/voices/add/"):
            key, data = "voice_add", {"voice_id": "added1"}
        elif path.startswith("/v1/models/"):
            key, data = "ai_model", {"id": path.rsplit("/", 1)[1]}
        elif "text-to-speech" in path:
            key, self.tts_path = "tts", path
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
            self.uploaded, self.fb_headers = body, dict(h.headers)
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
        "captions": {"facebook": "Bài FB #thu", "instagram": "Bài IG #thu", "tiktok": "Bài TT #thu", "youtube": "Bài YT #thu"},
        "fact_flags": ["<script>alert(1)</script>"]}
    return {"stop_reason": stop, "content": [{"type": "thinking", "thinking": ""},
                                             {"type": "text", "text": json.dumps(script)}]}


@unittest.skipUnless(FFMPEG and FFPROBE, "thiếu ffmpeg/ffprobe")
class Base(unittest.TestCase):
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
               "ANTHROPIC_BASE": self.fake.url, "MUSE_BASE": self.fake.url, "FAL_BASE": self.fake.url, "FAL_API_BASE": self.fake.url, "YOUTUBE_BASE": self.fake.url,
               "GOOGLE_TOKEN_URL": self.fake.url + "/google/token", "MUSE_API_KEY": "muse-test-key", "ANTHROPIC_API_KEY": "sk-test-key",
               "FFMPEG": FFMPEG, "FFPROBE": FFPROBE}
        voices._plan.clear()
        voices.PAID.clear()
        self.cfg = Config(env)
        self.svc = Service(self.cfg)
        self.app, self.url = serve(make_handler(self.svc))
        self.cfg.public_url = self.url
        (self.dir / "inbox").mkdir()
        shutil.copy(self.shared / "good.mp4", self.dir / "inbox")
        shutil.copy(self.shared / "bad.mp4", self.dir / "inbox")
        self.fake.muse_video = (self.shared / "good.mp4").read_bytes()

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
            headers["Cookie"] = self.session()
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

    def login(self, user="admin", password="p" * 12, next_url="", origin=True, extra=None):
        """Trả (status, headers, body) của lần gửi form đăng nhập."""
        conn = http.client.HTTPConnection(urllib.parse.urlsplit(self.url).netloc, timeout=10)
        headers = {"Content-Type": "application/x-www-form-urlencoded", **(extra or {})}
        if origin:
            headers.setdefault("Origin", self.url)
        body = urllib.parse.urlencode({"user": user, "password": password, "next": next_url})
        conn.request("POST", "/portal/login", body, headers)
        res = conn.getresponse()
        result = res.status, dict(res.headers), res.read().decode()
        conn.close()
        return result

    def session(self):
        if not getattr(self, "_cookie", None):
            self._cookie = self.login()[1]["Set-Cookie"].split(";")[0]
        return self._cookie

    def post(self, path, fields):
        data = urllib.parse.urlencode(fields).encode()
        return self.http("POST", path, data, "user", {"Origin": self.url})[0]

    def view(self, path):
        status, body = self.http("GET", path, auth="user")
        if status == 303:  # http() không tự đi theo chuyển hướng
            self.fail(f"{path} chuyển hướng")
        self.assertEqual(status, 200, path)
        return body.decode()

    def raw_get(self, path):
        conn = http.client.HTTPConnection(urllib.parse.urlsplit(self.url).netloc, timeout=10)
        conn.request("GET", path, headers={"Cookie": self.session()})
        response = conn.getresponse()
        headers = dict(response.headers)
        response.read()
        conn.close()
        return response.status, headers

    def wait(self, content_id, status, seconds=90):
        end = now() + seconds
        while now() < end:
            content = self.svc.get(content_id)
            if content["status"] == status:
                return content
            time.sleep(0.2)
        self.fail(f"#{content_id} không đạt {status}: {content['status']} {content['error']}")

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



@unittest.skipUnless(FFMPEG and FFPROBE, "thiếu ffmpeg/ffprobe")
class SystemTest(Base):
    # --- AC01-AC03: luồng chính qua HTTP ---

    def test_ac01_ac02_full_flow_from_idea_to_all_platforms(self):
        (self.dir / "assets").mkdir()
        shutil.copy(self.shared / "bg.png", self.dir / "assets")
        self.post("/portal/ideas/add", {"topics": "Chủ đề", "material": "Tư liệu"})
        status, body = self.http("POST", "/api/generate", {})
        cid = json.loads(body)["id"]
        self.assertEqual((status, cid), (202, 1))
        content = self.wait(cid, "review")
        self.assertIsNone(json.loads(self.http("POST", "/api/generate", {})[1])["id"], "hết ý tưởng")
        self.assertIn("Tư liệu", self.fake.ai_request["messages"][0]["content"])
        info = video.probe(self.cfg, self.dir / "media" / content["video"])
        self.assertEqual(video.check(info), [])
        self.assertAlmostEqual(float(info["format"]["duration"]), 4.5, delta=0.6)
        self.assertIn(f"/portal/video/{cid}", self.fake.messages[-1])

        page = self.view(f"/portal/video/{cid}")
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<script>alert", page)
        self.post(f"/portal/video/{cid}/approve", [
            ("platform", "facebook"), ("platform", "instagram"), ("platform", "tiktok"),
            ("caption_facebook", "FB"), ("caption_instagram", "IG"), ("caption_tiktok", "TT"), ("when", "")])
        self.tick(3)
        self.assertEqual({p: j["status"] for p, j in self.jobs().items()},
                         {"facebook": "published", "instagram": "published", "tiktok": "inbox"},
                         [j["error"] for j in self.jobs().values()])
        for key in ("ai", "fb_finish", "ig_publish", "tt_upload"):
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

    def test_facebook_sends_file_bytes_without_public_url(self):
        self.cfg.public_url = "https://khong-ton-tai.invalid"
        cid = self.approved(["facebook"])
        self.tick()
        self.assertEqual(self.jobs()["facebook"]["status"], "published")
        data = (self.dir / "media" / self.svc.get(cid)["video"]).read_bytes()
        self.assertEqual(self.fake.uploaded, data)
        headers = {k.lower(): v for k, v in self.fake.fb_headers.items()}
        self.assertNotIn("file_url", headers)
        self.assertEqual((headers["offset"], headers["file_size"], headers["authorization"]),
                         ("0", str(len(data)), "OAuth tok"))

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
        self.assertEqual(self.http("POST", "/api/tick", {}, auth=None)[0], 401)
        self.assertEqual(self.http("POST", "/api/tick", {}, auth="user")[0], 401)
        for path in ("/portal", "/portal/settings", "/portal/video/1", "/portal/logs"):
            self.assertEqual(self.http("GET", path, auth=None)[0], 303, path)
            self.assertEqual(self.http("GET", path, auth="api")[0], 303, path)
        for origin in (None, "https://evil.example"):
            headers = {"Origin": origin} if origin else {}
            self.assertEqual(self.http("POST", "/portal/ideas/add", b"topics=x", "user", headers)[0], 403)
            self.assertEqual(self.http("PUT", "/portal/upload/asset?name=a.png", b"x", "user", headers)[0], 403)
        self.assertEqual(self.http("PUT", "/portal/upload/asset?name=a.png", b"x", None)[0], 401)
        self.assertEqual(self.svc.db.all("select * from content"), [])
        for path in ("/media/../autopost.db", "/media/%2e%2e%2fautopost.db", "/media/..%5cautopost.db"):
            self.assertEqual(self.http("GET", path, auth=None)[0], 404, path)
        self.assertEqual(self.http("POST", "/api/ideas", b"not json")[0], 400)
        self.assertEqual(self.http("POST", "/api/ideas", [1])[0], 400)

    def test_media_supports_range(self):
        cid = self.svc.import_video("good.mp4", "c")
        path = "/media/" + self.svc.get(cid)["video"]
        status, body = self.http("GET", path, auth=None, headers={"Range": "bytes=0-9"})
        self.assertEqual((status, len(body)), (206, 10))
        self.assertEqual(self.http("GET", path, auth=None, headers={"Range": "bytes=999999999-"})[0], 416)


class WorkflowFilesTest(unittest.TestCase):
    """Kiểm tra cấu trúc file workflow. Không thay cho việc import thử vào n8n."""

    def test_connections_and_routes(self):
        root = Path(__file__).parents[1]
        files = sorted((root / "n8n").glob("*.json"))
        self.assertEqual([f.name for f in files], ["autopost.json"])
        flow = json.loads(files[0].read_text(encoding="utf-8"))
        names = {n["name"] for n in flow["nodes"]}
        self.assertEqual(len(names), len(flow["nodes"]))
        for source, out in flow["connections"].items():
            self.assertIn(source, names)
            self.assertTrue(all(link["node"] in names for link in out["main"][0]))
        web = (root / "app/autopost/web.py").read_text(encoding="utf-8")
        setup = (root / "deploy/n8n-setup.sh").read_text(encoding="utf-8")
        for node in flow["nodes"]:
            if node["type"].endswith("httpRequest"):
                self.assertIn('"' + urllib.parse.urlsplit(node["parameters"]["url"]).path + '"', web)
                self.assertIn(node["credentials"]["httpHeaderAuth"]["id"], setup)
        self.assertIn(flow["id"], "autopostAll")


if __name__ == "__main__":
    unittest.main()
