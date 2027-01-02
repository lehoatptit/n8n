"""Trang Thử khớp miệng: chạy thật qua web và cơ sở dữ liệu, dịch vụ ngoài giả lập."""
import json
import re
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_lipsync import FakeFal  # noqa: E402
from autopost.explain import explain  # noqa: E402
from test_system import Base as SystemCase, now  # noqa: E402

KEY = "fal-secret-key-123"


class TrialTest(SystemCase):
    def setUp(self):
        super().setUp()
        self.fal = FakeFal()
        self.fal.video = (self.shared / "good.mp4").read_bytes()
        self.cfg.fal_base, self.cfg.fal_key, self.cfg.public_url = self.fal.url, KEY, "https://v.test"
        self.trial = self.svc.trial

    def tearDown(self):
        self.fal.server.shutdown()
        self.fal.server.server_close()
        super().tearDown()

    def clip(self, seconds=10):
        shutil.copy(self.shared / "good.mp4", self.dir / "media" / "goc.mp4") if (self.dir / "media").is_dir() else None
        script = json.dumps({"muse": {"seconds": seconds}, "captions": {}})
        return self.svc.db.run("insert into content(topic,script,video,status,created_at) values('Clip',?,'goc.mp4','review',?)", script, now())

    def row(self, trial_id):
        return self.svc.db.one("select * from trial where id=?", trial_id)

    def start(self, kind="latentsync", **kwargs):
        voice = self.trial.voice("Xin chào")
        if kind == "latentsync":
            kwargs.setdefault("clip_id", self.clip())
        else:
            kwargs.setdefault("prompt", "Cô gái")
        trial_id = self.trial.order(kind, voice, **kwargs)
        self.trial.submit(trial_id)
        return trial_id

    def settle(self, trial_id):
        """Chờ luồng nền gửi xong rồi cho n8n gọi."""
        for _ in range(100):
            if self.row(trial_id)["status"] != "sending":
                break
            __import__("time").sleep(0.05)
        for _ in range(3):
            self.assertEqual(self.http("POST", "/api/muse/tick", {})[0], 200)
        return self.row(trial_id)

    def test_whole_page_flow(self):
        page = self.view("/portal/lipsync")
        self.assertNotIn("/portal/lipsync/muse", page)
        self.assertEqual(self.post("/portal/lipsync/voice", {"text": "Xin chào các bạn"}), 303)
        clip, voice = self.clip(), self.row(1)
        page = self.view("/portal/lipsync")
        self.assertIn('data-confirm="Gửi lệnh MUSE tự khớp với file giọng Mã v? Phí khoảng 0,32 USD."', page)  # giọng 2 giây, tối thiểu 4 giây
        self.assertIn("Phí khoảng 0,20 USD.", page)
        self.post("/portal/lipsync/muse", {"voice": 1, "prompt": "Cô gái <b>nói</b>"})
        self.post("/portal/lipsync/latentsync", {"voice": 1, "clip": clip})
        rows = [self.settle(2), self.settle(3)]
        self.assertEqual([r["status"] for r in rows], ["done", "done"], rows)
        sound = f"https://v.test/media/{voice['file']}"
        self.assertEqual(self.fal.bodies, [{"video_url": "https://v.test/media/goc.mp4", "audio_url": sound}])
        self.assertEqual(self.fake.muse_request["reference_audios"], [{"audio_url": sound}])
        self.assertEqual(self.fake.muse_request["duration"], 4)
        self.assertIn('"Xin chào các bạn"', self.fake.muse_request["prompt"])
        page = self.view("/portal/lipsync")
        for row in rows:
            self.assertIn(row["file"], page)
            self.assertEqual(self.http("GET", "/media/" + row["file"], auth=None)[1], self.fal.video)
        self.assertNotIn("<b>nói</b>", page)
        for path in ("/portal/lipsync", "/portal/settings", "/portal/logs"):
            self.assertNotIn(KEY, self.view(path))
        # Bản thử không thành nội dung, không dùng hạn mức MUSE của video thật.
        self.assertEqual(self.svc.db.one("select count(*) n from content")["n"], 1)
        self.assertEqual(self.svc.db.one("select count(*) n from muse")["n"], 0)

    def test_pick_voice_only_for_trials(self):
        live = self.cfg.tts_voice
        page = self.view("/portal/voices?for=trial&gender=female")
        self.assertIn('action="/portal/lipsync/choose"', page)
        self.assertNotIn('action="/portal/voices/choose"', page)
        self.assertIn("for=trial", page.split("Giọng của tôi")[0])  # bộ lọc giữ nguyên mục đích
        pick = {"voice": "lib1", "owner": "own1", "name": "Bảo <b>Yến", "preview": "javascript:alert(1)"}
        self.assertEqual(self.post("/portal/lipsync/choose", pick), 303)
        self.assertEqual((self.cfg.tts_voice, self.fake.count("voice_add")), (live, 1))
        self.assertEqual(self.trial.chosen(), {"id": "added1", "name": "Bảo <b>Yến", "preview": ""})
        self.post("/portal/lipsync/voice", {"text": "Xin chào"})
        self.assertEqual(self.fake.tts_path, "/v1/text-to-speech/added1")
        page = self.view("/portal/lipsync")
        self.assertIn("Bảo &lt;b&gt;Yến", page)
        self.assertNotIn("<b>Yến", page)
        self.fake.faults["voice_add"] = 403
        self.post("/portal/lipsync/choose", {**pick, "voice": "lib9"})
        self.post("/portal/lipsync/choose", {"voice": "../x"})
        self.assertEqual(self.trial.chosen()["id"], "added1")
        self.assertIn('action="/portal/voices/choose"', self.view("/portal/voices"))

    def test_results_keep_their_voice_and_old_file_reusable(self):
        first = self.trial.voice("Câu một")
        self.trial.choose("mine1", name="Giọng tôi")
        second = self.trial.voice("Câu hai")
        self.assertIn(f'name="voice" value="{second}"', self.view("/portal/lipsync"))
        page = self.view(f"/portal/lipsync?voice={first}")
        self.assertIn(f'name="voice" value="{first}"', page)
        self.assertIn("Giọng tôi", page)
        self.view("/portal/lipsync?voice=abc")
        self.trial.order("muse", first, "x")
        self.assertIn("Giọng Mã v: Câu một", self.view("/portal/lipsync"))

    def test_no_charge_when_files_unreachable(self):
        voice = self.trial.voice("Xin chào")
        self.cfg.public_url = "http://127.0.0.1"
        self.post("/portal/lipsync/muse", {"voice": voice, "prompt": "x"})
        self.assertFalse(self.trial.rows())

    def test_voice_cap(self):
        self.trial.voice("Xin chào")
        with mock.patch("autopost.trial.MAX_VOICES", 1):
            self.post("/portal/lipsync/voice", {"text": "Lần hai"})
        self.assertEqual(self.fake.count("tts"), 1)

    def test_voice_file_is_public_mp3(self):
        name = self.row(self.trial.voice("Xin chào"))["file"]
        status, headers = self.raw_get("/media/" + name)
        self.assertEqual((status, headers["Content-Type"]), (200, "audio/mpeg"))
        self.assertRegex(name, r"^trial-[\w-]{22}\.mp3$")
        for bad in ("../autopost.db", "x.mp5", "a.mp3.db", "settings.json"):
            self.assertEqual(self.http("GET", "/media/" + bad, auth=None)[0], 404)

    def test_double_click_sends_once(self):
        voice, clip = self.trial.voice("Xin chào"), self.clip()
        self.trial.order("latentsync", voice, clip_id=clip)
        self.assertEqual(self.post("/portal/lipsync/latentsync", {"voice": voice, "clip": clip}), 303)
        self.assertEqual(self.svc.db.one("select count(*) n from trial where kind='latentsync'")["n"], 1)
        self.trial.order("muse", voice, "x")  # cách kia vẫn chạy song song được

    def test_rejected_and_unknown(self):
        self.fal.fault["submit"] = 401
        row = self.row(self.start())
        self.assertEqual(row["status"], "failed")
        self.assertNotIn("Không rõ", row["error"])
        self.assertIn("không nhận khóa đang dùng", self.view("/portal/lipsync"))
        fault = explain("POST queue.fal.run -> 401: {}")
        self.assertEqual((fault.section, "fal.ai không nhận khóa" in fault.text), ("fal", True))
        for fault in (500, "drop"):
            self.fal.fault["submit"] = fault
            self.assertIn("Không rõ", self.row(self.start())["error"])
        self.assertEqual(self.fal.calls, ["submit"] * 3)

    def test_restart_never_resends(self):
        voice = self.trial.voice("Xin chào")
        lost = self.trial.order("muse", voice, "x")
        running = self.start()
        self.svc.recover()
        self.assertEqual(self.row(lost)["status"], "failed")
        self.assertEqual(self.settle(running)["status"], "done")
        self.assertEqual((self.fal.calls.count("submit"), self.fake.count("muse_create")), (1, 0))

    def test_poll_errors_keep_waiting(self):
        for step, fault in (("status", 500), ("response", 401), ("file", 500)):
            self.fal.states, self.fal.fault = ["COMPLETED"], {step: fault}
            trial_id = self.start()
            self.assertEqual(self.settle(trial_id)["status"], "running", step)
            self.fal.fault = {}
            self.assertEqual(self.settle(trial_id)["status"], "done", step)
        self.assertEqual(self.fal.calls.count("submit"), 3)

    def test_failed_results(self):
        self.fal.error = "no face detected"
        self.assertIn("no face detected", self.settle(self.start())["error"])
        self.fal.error, self.fal.video = None, b"khong phai video"
        self.assertEqual(self.settle(self.start())["status"], "failed")
        self.fake.muse_state = "failed"
        self.assertIn("bị chặn", self.settle(self.start("muse"))["error"])
        self.assertFalse(list(self.dir.glob("*.part")))

    def test_gives_up_after_a_day(self):
        self.fal.states = ["IN_PROGRESS"]
        trial_id = self.start()
        self.svc.db.update("trial", trial_id, created_at=now() - 90000)
        self.assertEqual(self.settle(trial_id)["status"], "failed")

    def test_trial_error_does_not_stop_real_videos(self):
        self.fal.states = ["COMPLETED"]
        trial_id = self.start()
        self.svc.db.update("trial", trial_id, job="hỏng")
        real = self.svc.muse_create("cảnh", 5, "caption")
        self.svc.muse_submit(real)
        self.settle(trial_id)
        self.assertEqual(self.svc.get(real)["status"], "review")

    def test_limits_and_bad_input(self):
        voice, short = self.trial.voice("Xin chào"), self.clip(1)
        self.svc.db.run("update content set video='khong-con.mp4' where id=?", short)  # không đọc được file: theo số giây đã đặt
        count = lambda: self.svc.db.one("select count(*) n from trial where kind!='voice'")["n"]
        for path, form in (("voice", {"text": ""}), ("voice", {"text": "a" * 301}), ("muse", {"voice": voice, "prompt": ""}),
                           ("muse", {"voice": 99, "prompt": "x"}), ("latentsync", {"voice": voice, "clip": short}),
                           ("latentsync", {"voice": voice, "clip": 99}), ("latentsync", {"voice": "abc"})):
            self.post("/portal/lipsync/" + path, form)
        self.cfg.fal_key = ""
        self.post("/portal/lipsync/latentsync", {"voice": voice, "clip": self.clip()})
        self.assertIn("Chưa có khóa fal.ai", self.view("/portal/lipsync"))
        self.assertEqual(count(), 0)
        for _ in range(10):
            self.start("muse")
            self.svc.db.run("update trial set status='deleted' where kind='muse'")  # xóa không trả lại lượt
        self.post("/portal/lipsync/muse", {"voice": voice, "prompt": "x"})
        self.assertEqual(count(), 10)
        self.assertEqual(self.fal.calls, [])

    def test_voice_failure_leaves_nothing(self):
        self.fake.faults["tts"] = 500
        self.post("/portal/lipsync/voice", {"text": "Xin chào"})
        self.assertFalse(self.trial.sounds())
        self.assertFalse(list((self.dir / "media").glob("trial-*")))

    def test_delete(self):
        trial_id = self.start()
        self.post("/portal/lipsync/delete", {"id": trial_id})
        self.assertEqual(self.row(trial_id)["status"], "running")  # đang chạy thì không xóa
        name = self.settle(trial_id)["file"]
        self.post("/portal/lipsync/delete", {"id": trial_id})
        self.assertFalse((self.dir / "media" / name).exists())
        self.assertNotIn(name, self.view("/portal/lipsync"))

    def test_save_key_in_settings(self):
        self.cfg.fal_key = ""
        self.post("/portal/settings", {"FAL_KEY": KEY})
        self.assertEqual(self.cfg.fal_key, KEY)
        page = self.view("/portal/settings")
        self.assertNotIn(KEY, page)
        self.assertIn('data-test="fal"', page)
        self.assertTrue(re.search(r'name="FAL_KEY"', page))


if __name__ == "__main__":
    unittest.main()
