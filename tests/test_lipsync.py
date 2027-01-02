"""Module khớp miệng và script thử, với fal.ai và MUSE giả lập. Không cần FFmpeg, không dùng khóa thật."""
import base64
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "tools")]

import thu_khop_mieng as tool  # noqa: E402
from test_system import serve  # noqa: E402
from autopost import lipsync, muse  # noqa: E402
from autopost.core import ApiError, Config  # noqa: E402

KEY = "fal-secret-key-123"
CLIP, VOICE = "https://x.test/a.mp4", "https://x.test/a.mp3"


class FakeFal:
    def __init__(self):
        self.calls, self.auth, self.bodies = [], {}, []
        self.fault = {}     # bước -> mã HTTP hoặc 'drop'
        self.states = ["IN_QUEUE", "IN_PROGRESS", "COMPLETED"]
        self.error = None
        self.result = None  # None: trả link video bình thường
        self.status_url, self.video = None, b"VIDEO"
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                step = {"/fal-ai/latentsync": "submit", "/r/status": "status", "/r": "response",
                        "/file.mp4": "file", "/v1/videos": "muse_create", "/v1/videos/vid_1": "muse_status",
                        "/v1/videos/vid_1/content": "muse_file"}.get(self.path, "other")
                fake.calls.append(step)
                fake.auth[step] = self.headers.get("Authorization")
                if body:
                    fake.bodies.append(json.loads(body))
                fault = fake.fault.get(step)
                if fault == "drop":
                    self.close_connection = True
                    return
                data = {"submit": {"request_id": "r1", "status_url": fake.status_url or fake.url + "/r/status",
                                   "response_url": fake.url + "/r"},
                        "response": {"video": {"url": fake.other + "/file.mp4"}} if fake.result is None else fake.result,
                        "muse_create": {"id": "vid_1"}, "muse_status": {"status": "completed"}}.get(step, {})
                if step == "status":
                    data = {"status": fake.states.pop(0) if len(fake.states) > 1 else fake.states[0]}
                    if fake.error and data["status"] == "COMPLETED":
                        data["error"] = fake.error
                payload = fake.video if step in ("file", "muse_file") else json.dumps(data).encode()
                self.send_response(fault or 200)
                if fault == 302:
                    self.send_header("Location", fake.other + "/stolen")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            do_POST = do_GET

        self.server, self.url = serve(Handler)
        self.other = self.url.replace("127.0.0.1", "localhost")  # cùng máy nhưng khác tên máy chủ


class LipsyncCase(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.fal = FakeFal()
        self.cfg = Config({"FAL_BASE": self.fal.url, "FAL_KEY": KEY, "MUSE_BASE": self.fal.url, "MUSE_API_KEY": "muse-key"})

    def tearDown(self):
        self.fal.server.shutdown()
        self.fal.server.server_close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def job(self):
        return lipsync.submit(self.cfg, CLIP, VOICE)

    def finish(self):
        self.fal.states = ["COMPLETED"]
        return lipsync.check(self.cfg, self.job())

    def run_tool(self, *args, answer="co"):
        """Trả (đường dẫn kết quả hoặc None, mọi thứ đã in ra)."""
        out, target = io.StringIO(), None
        with contextlib.redirect_stdout(out):
            try:
                target = tool.main(["--thumuc", str(self.dir), *map(str, args)], self.cfg, lambda q: answer, 0, 5)
            except SystemExit as exc:
                print(exc)
        self.assertNotIn(KEY, out.getvalue())
        return target, out.getvalue()

    # --- module ---

    def test_flow(self):
        job = self.job()
        self.assertEqual(self.fal.bodies, [{"video_url": CLIP, "audio_url": VOICE}])
        self.assertEqual(self.fal.auth["submit"], "Key " + KEY)
        self.assertEqual([lipsync.check(self.cfg, job)[0] for _ in range(3)], ["running", "running", "done"])

    def test_download_without_key(self):
        state, url = self.finish()
        lipsync.download(url, self.dir / "x.mp4")
        self.assertEqual((self.dir / "x.mp4").read_bytes(), b"VIDEO")
        self.assertIsNone(self.fal.auth["file"])

    def test_completed_with_error(self):
        self.fal.error = "face not found"
        state, why = self.finish()
        self.assertEqual(state, "failed")
        self.assertIn("face not found", why)
        self.assertNotIn("response", self.fal.calls)

    def test_completed_without_video(self):
        for result in ({}, {"video": None}, {"video": {"url": ""}}, {"video": {"url": "file:///etc/passwd"}}):
            self.fal.result = result
            self.assertEqual(self.finish()[0], "failed", result)

    def test_result_rejected_or_unreachable(self):
        self.fal.fault["response"] = 422
        self.assertEqual(self.finish()[0], "failed")
        for code in (401, 403, 429, 500, "drop"):  # chưa biết kết quả: không được coi là hỏng
            self.fal.fault["response"] = code
            with self.assertRaises(ApiError):
                self.finish()

    def test_submit_errors_sent_once(self):
        for fault, text in ((401, "-> 401"), (429, "-> 429"), (500, "-> 500"), ("drop", "->")):
            self.fal.calls.clear()
            self.fal.fault["submit"] = fault
            with self.assertRaises(ApiError) as caught:
                self.job()
            self.assertIn(text, str(caught.exception))
            self.assertNotIn(KEY, str(caught.exception))
            self.assertEqual(self.fal.calls, ["submit"])

    def test_key_stays_on_fal(self):
        self.fal.status_url = self.fal.other + "/r/status"  # fal trả về máy chủ lạ
        with self.assertRaises(ApiError):
            self.job()
        with self.assertRaises(ApiError):
            lipsync.check(self.cfg, {"status_url": self.fal.other + "/r/status", "response_url": ""})
        self.assertEqual(self.fal.calls, ["submit"])
        self.fal.status_url, self.fal.fault["status"] = None, 302  # chuyển hướng: không đi theo
        with self.assertRaises(ApiError):
            self.finish()
        self.assertNotIn("other", self.fal.calls)

    # --- script ---

    def test_tool_latentsync(self):
        target, out = self.run_tool("latentsync", "--clip", CLIP, "--tieng", VOICE)
        self.assertEqual(target.read_bytes(), b"VIDEO")
        self.assertEqual(self.fal.calls.count("submit"), 1)
        self.assertFalse([p for p in self.dir.iterdir() if KEY in p.read_text()])

    def test_tool_muse_with_local_voice(self):
        voice = self.dir / "giong.mp3"
        voice.write_bytes(b"MP3")
        target, _ = self.run_tool("muse", "--tieng", voice, "--giay", 5, "--mota", "Cô gái nói")
        body = self.fal.bodies[0]
        self.assertEqual(target.read_bytes(), b"VIDEO")
        self.assertEqual(body["reference_audios"], [{"audio_url": "data:audio/mpeg;base64," + base64.b64encode(b"MP3").decode()}])
        self.assertTrue(body["prompt"].startswith("Cô gái nói") and body["prompt"].endswith(muse.COPY_AUDIO))
        self.assertEqual(body["duration"], 5)

    def test_tool_sends_nothing_when_refused_or_invalid(self):
        self.run_tool("latentsync", "--clip", CLIP, "--tieng", VOICE, answer="")
        self.run_tool("latentsync", "--clip", "a.mp4", "--tieng", VOICE)
        self.run_tool("latentsync", "--clip", CLIP, "--tieng", "khong-co.mp3")
        self.run_tool("muse", "--tieng", VOICE, "--giay", 31, "--mota", "x")
        self.assertEqual(self.fal.calls, [])

    def test_tool_lost_response_never_resends(self):
        self.fal.fault["submit"] = "drop"
        _, out = self.run_tool("latentsync", "--clip", CLIP, "--tieng", VOICE)
        self.assertIn("KHÔNG RÕ", out)
        _, out = self.run_tool("tiep", next(self.dir.glob("*.json")))
        self.assertIn("không gửi lại", out)
        self.assertEqual(self.fal.calls, ["submit"])

    def test_tool_resume_is_free(self):
        self.fal.fault["status"] = 401
        _, out = self.run_tool("latentsync", "--clip", CLIP, "--tieng", VOICE)
        self.assertIn("tiep", out)
        self.fal.fault.clear()
        target, _ = self.run_tool("tiep", next(self.dir.glob("*.json")))
        self.assertEqual(target.read_bytes(), b"VIDEO")
        self.assertEqual(self.fal.calls.count("submit"), 1)


if __name__ == "__main__":
    unittest.main()
