"""Tên video, giọng ElevenLabs cho MUSE, khớp miệng trên video chờ duyệt, kiểm tra khóa. Dịch vụ ngoài giả lập."""
import json
import shutil
import sys
import time
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_lipsync import FakeFal  # noqa: E402
from test_system import Base, now  # noqa: E402
from autopost import settings, take, voices  # noqa: E402
from autopost.core import Rejected  # noqa: E402

KEY = "fal-secret-key-123"
LONG = "Bà ngoại nấu canh chua trong bếp quê lúc nắng chiều hắt qua cửa sổ, máy quay đẩy chậm lại gần nồi canh đang sôi"


class TakeTest(Base):
    def setUp(self):
        super().setUp()
        voices.PAID.clear()
        voices._plan.clear()
        self.fal = FakeFal()
        self.fal.states, self.fal.video = ["COMPLETED"], (self.shared / "good.mp4").read_bytes()
        self.cfg.fal_base, self.cfg.fal_key, self.cfg.public_url = self.fal.url, KEY, "https://v.test"
        self.takes = self.svc.takes

    def tearDown(self):
        self.fal.server.shutdown()
        self.fal.server.server_close()
        super().tearDown()

    def ask(self, **fields):
        """Nút Tạo giọng để nghe."""
        code, body = self.http("POST", "/portal/muse/voice", urllib.parse.urlencode(fields).encode(), "user", {"Origin": self.url})[:2]
        return code, json.loads(body)

    def row(self, take_id):
        return self.svc.db.one("select * from take where id=?", take_id)

    def waiting(self, name="goc.mp4", script=None):
        """Một video MUSE đang chờ duyệt, dài 4 giây."""
        (self.dir / "media").mkdir(exist_ok=True)
        shutil.copy(self.shared / "good.mp4", self.dir / "media" / name)
        return self.svc.db.run("insert into content(topic,material,script,video,status,owner_id,created_at) values('Clip','Clip',?,?,'review',1,?)",
                               json.dumps(script or {"muse": {"seconds": 4}, "captions": {}}), name, now())

    def synced(self, cid):
        """Chạy trọn một lần khớp miệng, trả về dòng kết quả."""
        sound = self.ask(line="Xin chào", video=cid)[1]["id"]
        self.assertEqual(self.post(f"/portal/video/{cid}/lipsync", {"sound": sound}), 303)
        return self.finish(cid)

    def finish(self, cid):
        for _ in range(100):
            last = self.takes.versions(cid)[-1]
            if last["status"] != "sending":
                break
            time.sleep(0.05)
        self.http("POST", "/api/muse/tick", {})
        return self.row(last["id"])

    # --- tên video và caption ---

    def test_title_and_short_prompt(self):
        cid = self.svc.muse_create(LONG, 5, "", 1)
        page = self.view(f"/portal/video/{cid}")
        self.assertIn("…</h1>", page)
        self.assertIn(LONG, page)  # mô tả đầy đủ vẫn đọc được
        self.assertEqual(self.post(f"/portal/video/{cid}/rename", {"title": "  Canh chua <b>  của ngoại "}), 303)
        self.assertEqual(self.svc.get(cid)["title"], "Canh chua <b> của ngoại")
        page = self.view("/portal/videos?q=" + urllib.parse.quote("của ngoại"))
        self.assertIn("Canh chua &lt;b&gt; của ngoại", page)
        self.assertNotIn("Canh chua <b>", page)
        self.assertIn(f"/portal/video/{cid}", self.view("/portal/videos?q=" + urllib.parse.quote("bà ngoại")))  # vẫn tìm được theo mô tả
        self.post(f"/portal/video/{cid}/rename", {"title": "x" * 101})
        self.assertEqual(self.svc.get(cid)["title"], "Canh chua <b> của ngoại")
        self.post(f"/portal/video/{cid}/rename", {"title": " "})
        self.assertIsNone(self.svc.get(cid)["title"])
        idea = self.svc.add_idea("y " * 100)
        self.assertNotIn("…</h1>", self.view(f"/portal/video/{idea}"))  # chủ đề ý tưởng giữ nguyên

    def test_caption_only_required_to_approve(self):
        self.post("/portal/muse/create", {"prompt": "Cảnh", "seconds": 5, "caption": "", "title": "Tên riêng"})
        cid = self.svc.db.one("select max(id) i from content")["i"]
        for _ in range(100):
            if self.svc.get(cid)["status"] == "muse_running":
                break
            time.sleep(0.05)
        self.http("POST", "/api/muse/tick", {})
        content = self.svc.get(cid)
        self.assertEqual((content["status"], content["title"]), ("review", "Tên riêng"))
        self.assertIn("Cần có caption trước khi duyệt", self.view(f"/portal/video/{cid}"))
        send = {"platform": "facebook", "mode": "now", "video": content["video"]}
        self.post(f"/portal/video/{cid}/approve", {**send, "caption_facebook": " "})
        self.assertEqual(self.svc.get(cid)["status"], "review")
        self.post(f"/portal/video/{cid}/approve", {**send, "caption_facebook": "Có caption"})
        self.assertEqual(self.svc.get(cid)["status"], "approved")
        with self.assertRaises(Rejected):
            self.svc.muse_create("Cảnh", 5, "#a " * 31, 1)

    # --- MUSE nói bằng giọng ElevenLabs ---

    def test_muse_with_elevenlabs_voice(self):
        code, made = self.ask(line="Canh chua nhé")
        self.assertEqual((code, made["need"]), (200, 4))
        self.assertEqual(self.http("GET", made["url"], auth=None)[0], 200)
        cid = self.svc.muse_create("Bà ngoại", 5, "", 1, sound=made["id"])
        self.svc.muse_submit(cid)
        sent = self.fake.muse_request
        self.assertEqual(sent["reference_audios"], [{"audio_url": "https://v.test" + made["url"]}])
        self.assertIn('"Canh chua nhé"', sent["prompt"])
        self.assertEqual(self.svc.get(cid)["material"], "Bà ngoại")
        self.assertIn("Lời thoại, giọng Mã v", self.view(f"/portal/video/{cid}"))
        native = self.svc.muse_create("Bà ngoại", 5, "", 1)
        self.svc.muse_submit(native)
        self.assertEqual(self.fake.muse_request["prompt"], "Bà ngoại")  # tiếng gốc: không đổi so với trước
        self.assertNotIn("reference_audios", self.fake.muse_request)

    def test_bad_sound_never_orders(self):
        made = self.ask(line="Xin chào")[1]
        cases = [dict(seconds=5, sound=made["id"], owner=2), dict(seconds=5, sound=999, owner=1)]
        self.svc.db.update("take", made["id"], seconds=7.0)
        cases.append(dict(seconds=7, sound=made["id"], owner=1))  # giọng 7 giây cần video 8 giây
        for case in cases:
            with self.assertRaises(Rejected):
                self.svc.muse_create("x", caption="", **case)
        self.cfg.public_url = "http://v.test"
        with self.assertRaises(Rejected):
            self.svc.muse_create("x", 9, "", 1, sound=made["id"])
        self.post("/portal/muse/create", {"prompt": "x", "seconds": 9, "audio": "voice", "sound": ""})
        self.assertFalse(self.svc.db.one("select 1 from content"))
        self.assertEqual(self.fake.count("muse_create"), 0)

    def test_lost_voice_file_costs_nothing(self):
        made = self.ask(line="Xin chào")[1]
        cid = self.svc.muse_create("x", 5, "", 1, sound=made["id"])
        (self.dir / "media" / self.row(made["id"])["file"]).unlink()
        self.svc.muse_submit(cid)
        self.assertEqual((self.svc.get(cid)["status"], self.fake.count("muse_create")), ("failed", 0))
        self.assertFalse(self.svc.db.one("select 1 from muse"))

    def test_voice_requests(self):
        self.assertEqual(self.ask(line=" ")[0], 400)
        self.assertEqual(self.ask(line="x" * 501)[0], 400)
        self.assertEqual(self.ask(line="x", video="abc")[0], 400)
        self.fake.faults["tts"] = 500
        self.assertEqual(self.ask(line="x")[0], 400)
        self.fake.faults.clear()
        with mock.patch("autopost.take.MAX_VOICES", 0):
            self.assertEqual(self.ask(line="x")[0], 400)
        self.assertFalse(self.svc.db.one("select 1 from take"))

    def test_voice_choice_is_separate(self):
        live = self.cfg.tts_voice
        page = self.view("/portal/muse/voices?gender=female")
        self.assertIn('action="/portal/muse/choose"', page)
        self.assertIn('href="/portal/muse/voices?tab=mine', page)
        self.assertNotIn('"/portal/voices?', page)
        self.post("/portal/muse/choose", {"voice": "mine1", "name": "Giọng <b>tôi"})
        self.assertEqual(self.cfg.tts_voice, live)
        self.ask(line="Xin chào")
        self.assertEqual(self.fake.tts_path, "/v1/text-to-speech/mine1")
        self.assertIn("Giọng &lt;b&gt;tôi", self.view("/portal/muse"))
        self.assertEqual(self.takes.chosen(2)["id"], live)  # người khác không bị đổi theo

    # --- khớp miệng trên video chờ duyệt ---

    def test_lipsync_makes_new_version(self):
        cid = self.waiting()
        self.assertIn('href="#khop-mieng"', self.view(f"/portal/video/{cid}"))
        made = self.ask(line="Xin chào", video=cid)[1]
        self.assertTrue(made["fits"])
        self.assertIn("Clip dài hơn giọng", made["note"])
        self.post(f"/portal/video/{cid}/lipsync", {"sound": made["id"]})
        self.post(f"/portal/video/{cid}/lipsync", {"sound": made["id"]})  # bấm hai lần
        done = self.finish(cid)
        self.assertEqual((done["status"], done["cost"]), ("done", 0.2), done["error"])
        self.assertEqual(len(self.fal.bodies), 1)
        self.assertEqual(self.fal.bodies[0]["video_url"], "https://v.test/media/goc.mp4")
        self.assertEqual(self.svc.get(cid)["video"], "goc.mp4")  # chưa chọn thì bản duyệt không đổi
        self.assertIn("Dùng bản này", self.view(f"/portal/video/{cid}"))
        self.post(f"/portal/video/{cid}/version", {"take": done["id"]})
        self.assertEqual(self.svc.get(cid)["video"], done["file"])
        with self.assertRaises(Rejected):  # người duyệt đang xem bản cũ
            self.svc.approve(cid, {"facebook": "c"}, now(), "goc.mp4")
        again = self.synced(cid)  # lần sau vẫn sửa từ bản gốc
        self.assertEqual(self.fal.bodies[-1]["video_url"], "https://v.test/media/goc.mp4")
        original = self.takes.versions(cid)[0]
        self.post(f"/portal/video/{cid}/version", {"take": original["id"]})
        self.assertEqual(self.svc.get(cid)["video"], "goc.mp4")
        files = ["goc.mp4", done["file"], again["file"]]
        self.assertTrue(all((self.dir / "media" / f).is_file() for f in files))
        self.assertNotIn(KEY, self.view(f"/portal/video/{cid}") + self.view("/portal/logs"))
        self.post(f"/portal/video/{cid}/delete", {})
        self.assertFalse(any((self.dir / "media" / f).exists() for f in files))
        self.assertEqual(self.svc.db.one("select count(*) n from take where kind='lipsync'")["n"], 2)  # vẫn tính hạn mức

    def test_clip_library(self):
        self.assertIn("Chưa có clip nào", self.view("/portal/clips"))
        cid = self.waiting()
        self.svc.db.update("content", cid, title="Canh <b>chua")
        slides = self.waiting("anh.mp4", {"scenes": [{"voiceover": "a"}], "captions": {}})
        self.svc.db.update("content", slides, title="Không phải MUSE")
        page = self.view("/portal/clips")
        self.assertIn("1 clip.", page)
        self.assertIn("Canh &lt;b&gt;chua", page)
        self.assertNotIn("Không phải MUSE", page)
        done = self.synced(cid)
        page = self.view("/portal/clips")
        self.assertIn("2 clip.", page)
        self.assertEqual(page.count(f'action="/portal/video/{cid}/drop"'), 1)
        self.assertIn("Không có clip nào khớp", self.view("/portal/clips?q=xyz"))
        original = self.takes.versions(cid)[0]
        self.takes.use(cid, done["id"])
        for bad in ((cid, done["id"]), (cid, original["id"]), (slides, done["id"])):  # đang dùng, bản gốc, của video khác
            with self.assertRaises(Rejected):
                self.takes.drop(*bad)
        self.takes.use(cid, original["id"])
        self.post(f"/portal/video/{cid}/drop", {"take": done["id"]})
        self.assertFalse((self.dir / "media" / done["file"]).exists())
        self.assertTrue((self.dir / "media" / "goc.mp4").exists())
        with self.assertRaises(Rejected):
            self.takes.use(cid, done["id"])
        self.assertIn("1 clip.", self.view("/portal/clips"))

    def test_menu_groups(self):
        menu = self.view("/portal").split('<nav aria-label="Menu chính">')[1].split("</nav>")[0]
        import re
        self.assertEqual(re.findall(r"<h3>(.*?)</h3>", menu), ["Sáng tạo", "Thư viện", "Xuất bản", "Quản trị"])
        self.assertEqual(re.findall(r'href="(/portal[^"]*)"', menu)[:-1],
                         ["/portal/muse", "/portal"] + [f"/portal/{x}" for x in (
                             "projects", "muse", "ideas", "videos", "clips", "assets", "voices", "schedule", "settings", "lipsync", "logs", "users")])

    def test_lipsync_guards(self):
        cid = self.waiting()
        sound = self.ask(line="Xin chào")[1]["id"]
        other = self.waiting("khac.mp4")
        slides = self.waiting("anh.mp4", {"scenes": [{"voiceover": "a"}], "captions": {}})
        self.assertNotIn("khop-mieng", self.view(f"/portal/video/{slides}"))
        done = self.synced(other)
        with self.assertRaises(Rejected):
            self.takes.use(cid, done["id"])  # bản của video khác
        for target, change in ((slides, {}), (cid, {"seconds": 5.0}), (cid, {"owner_id": 2})):
            self.svc.db.update("take", sound, **{"seconds": 2.0, "owner_id": 1, **change})
            with self.assertRaises(Rejected):
                self.takes.order(target, sound, 1)
        self.svc.db.update("take", sound, owner_id=1)
        with mock.patch("autopost.take.MAX_PER_DAY", 1), self.assertRaises(Rejected):
            self.takes.order(cid, sound, 1)
        with mock.patch("autopost.take.MAX_CLIP", 3), self.assertRaises(Rejected):
            self.takes.order(cid, sound, 1)
        self.svc.approve(cid, {"facebook": "c"}, now() + 3600)
        with self.assertRaises(Rejected):
            self.takes.order(cid, sound, 1)
        self.assertEqual(len(self.fal.bodies), 1)

    def test_lipsync_errors_never_resend(self):
        cid = self.waiting()
        for fault, unclear in ((401, False), ("drop", True)):
            self.fal.fault["submit"] = fault
            failed = self.synced(cid)
            self.assertEqual((failed["status"], "Không rõ" in failed["error"]), ("failed", unclear))
        count = self.fal.calls.count("submit")
        self.http("POST", "/api/muse/tick", {})
        self.assertEqual(self.fal.calls.count("submit"), count)
        self.assertEqual(self.svc.get(cid)["status"], "review")  # video gốc vẫn duyệt được
        sound = self.ask(line="Xin chào")[1]["id"]
        cut = self.takes.order(cid, sound, 1)  # tắt máy lúc đang gửi
        with self.assertRaises(Rejected):
            self.svc.delete_content(cid)
        self.svc.recover()
        self.assertEqual(self.row(cut)["status"], "failed")

    def test_result_in_wrong_format_is_repaired(self):
        cid = self.waiting()
        import subprocess
        subprocess.run([self.cfg.ffmpeg, "-y", "-v", "error", "-i", "good.mp4", "-c:v", "copy", "-c:a", "libmp3lame", "mp3.mp4"],
                       cwd=self.shared, check=True)
        self.fal.video = (self.shared / "mp3.mp4").read_bytes()
        done = self.synced(cid)
        self.assertEqual(done["status"], "done", done["error"])
        self.fal.video = b"khong phai video"
        self.assertEqual(self.synced(cid)["status"], "failed")
        self.assertFalse(list(self.dir.glob("*take-*")))

    def test_length_notes(self):
        self.assertIn("Giọng dài hơn clip 2,0 giây", take.gap_note(4, 6))
        self.assertEqual(take.gap_note(4.2, 4), "")
        self.assertIn("7,7 giây", take.gap_note(10, 2.3))
        self.assertIn("2,0 giây", take.muse_note(4, 2))
        self.assertEqual(take.muse_note(5, 4.3), "")

    # --- khóa ---

    def test_fal_check_is_free(self):
        self.cfg.fal_base = "http://127.0.0.1:1"
        self.assertIn('data-test="fal"', self.view("/portal/settings"))
        ok = json.loads(self.http("POST", "/portal/test/fal", b"", "user", {"Origin": self.url})[1])
        self.assertTrue(ok["ok"], ok)
        self.assertEqual((self.fake.fal_auth, self.fal.calls), (f"Key {KEY}", []))
        self.fake.faults["fal_check"] = 401
        bad = json.loads(self.http("POST", "/portal/test/fal", b"", "user", {"Origin": self.url})[1])
        self.assertFalse(bad["ok"])
        self.assertNotIn(KEY, json.dumps(bad) + self.view("/portal/settings"))

    def test_same_key_warning(self):
        self.assertNotIn("Cùng một khóa", self.view("/portal/settings"))
        self.post("/portal/settings", {"FAL_KEY": "sk-dung-chung-123456", "ANTHROPIC_API_KEY": "sk-dung-chung-123456"})
        page = self.view("/portal/settings")
        self.assertIn('Cùng một khóa đang lưu ở: <a href="#ai">AI viết kịch bản</a>, <a href="#fal">Khớp miệng</a>.', page)
        self.assertNotIn("sk-dung-chung", page)
        self.post("/portal/settings", {"FAL_KEY": "sk-khac-nhau-1123456"})  # cùng đuôi nhưng khác khóa
        self.assertEqual(settings.same_keys(self.cfg), [])

    # --- giọng cần gói trả phí ---

    def test_paid_voice_locked_on_free_plan(self):
        pick = {"voice": "lib1", "owner": "own1", "name": "x"}
        self.fake.plan = "free"
        page = self.view("/portal/voices")
        self.assertIn('disabled title="Gói ElevenLabs hiện tại', page)
        self.assertEqual(page.count('action="/portal/voices/choose"'), 1)  # giọng kia vẫn chọn được
        for path in ("/portal/voices/choose", "/portal/lipsync/choose", "/portal/muse/choose"):
            self.post(path, pick)
        self.assertEqual(self.fake.count("voice_add"), 0)
        voices._plan.clear()
        self.fake.plan = "creator"
        self.assertNotIn("cần gói trả phí</span>", self.view("/portal/voices"))
        voices._plan.clear()
        self.fake.faults["plan"] = 401  # khóa không được xem gói: chỉ nhắc, không khóa
        page = self.view("/portal/voices")
        self.assertIn("cần gói trả phí", page)
        self.assertNotIn("disabled title", page)
        self.post("/portal/voices/choose", pick)
        self.assertEqual(self.fake.count("voice_add"), 1)

    def test_voice_page_says_where_it_applies(self):
        page = self.view("/portal/voices")
        self.assertIn("Đang dùng cho video tạo từ Ý tưởng", page)
        self.assertIn("Chỉ áp dụng cho video viết từ Ý tưởng", page)


if __name__ == "__main__":
    unittest.main()
