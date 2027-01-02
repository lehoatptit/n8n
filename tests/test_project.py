"""Dự án video, bước 1 và 2: chia cảnh, tự lưu, nhân vật, giọng. Dịch vụ ngoài giả lập."""
import json
import sys
import time
import unittest
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_system  # noqa: E402
from test_system import Base, llm  # noqa: E402
from autopost.core import Rejected  # noqa: E402
from autopost.project import room  # noqa: E402

PLAN = {"name": "Bữa sáng của hai vợ chồng",
        "characters": [{"name": "Vợ", "look": "30 tuổi, tóc dài"}, {"name": "Chồng", "look": "35 tuổi, áo sơ mi"}],
        "scenes": [{"image": "Bếp nhỏ buổi sáng <b>", "speaker": "Vợ", "line": "Hôm nay anh về sớm nhé?", "seconds": 8, "face": True},
                   {"image": "Cận mặt người chồng", "speaker": "chồng", "line": "Ừ, anh cố xong việc.", "seconds": 6, "face": True},
                   {"image": "Cận bàn tay gói bánh", "speaker": "Vợ", "line": "Đừng cố quá.", "seconds": 8, "face": False},
                   {"image": "Cửa nhà", "speaker": "", "line": "", "seconds": 50, "face": False}]}


class ProjectTest(Base):
    def setUp(self):
        super().setUp()
        self.p, self.plan, self.stop = self.svc.projects, PLAN, "end_turn"
        keep = test_system.llm
        test_system.llm = lambda *a, **k: llm(self.stop, self.plan)
        self.addCleanup(setattr, test_system, "llm", keep)

    def settle(self, pid):
        for _ in range(200):
            row = self.p.get(pid)
            if row["status"] == "draft":
                return row
            time.sleep(0.02)
        self.fail("dự án kẹt")

    def made(self):
        """Dự án đã được AI chia thành 4 cảnh."""
        self.assertEqual(self.post("/portal/projects/add", {"idea": "Hai vợ chồng buổi sáng", "do": "split"}), 303)
        pid = self.svc.db.one("select max(id) n from project")["n"]
        self.assertIsNone(self.settle(pid)["error"])
        return pid

    def autosave(self, pid, auth="user", **fields):
        code, body = self.http("POST", f"/portal/project/{pid}/autosave", urllib.parse.urlencode(fields).encode(), auth, {"Origin": self.url})
        return code, json.loads(body)

    def voiced(self):
        """Dự án đã chọn giọng cho hai nhân vật và tạo xong giọng."""
        pid = self.made()
        for person in self.p.cast(pid):
            self.post(f"/portal/project/{pid}/voice", {"cast": person["id"], "voice": "mine1", "name": "Giọng tôi", "preview": "https://cdn.example/me.mp3"})
        self.post(f"/portal/project/{pid}/speak", {})
        self.assertIsNone(self.settle(pid)["error"])
        return pid

    # --- bước 1 ---

    def test_ai_splits_idea_into_cast_and_scenes(self):
        pid = self.made()
        scenes, cast = self.p.scenes(pid), self.p.cast(pid)
        self.assertEqual([p["name"] for p in cast], ["Vợ", "Chồng"])
        self.assertEqual([s["cast_id"] for s in scenes], [cast[0]["id"], cast[1]["id"], cast[0]["id"], None])
        self.assertEqual([s["seconds"] for s in scenes], [8, 6, 8, 30])  # 50 giây bị đưa về mức MUSE cho phép
        self.assertEqual([s["lipsync"] for s in scenes], [1, 1, 0, 0])
        self.assertIn("Hai vợ chồng buổi sáng", self.fake.ai_request["messages"][0]["content"])
        page = self.view(f"/portal/project/{pid}")
        self.assertIn("Bữa sáng của hai vợ chồng</h1>", page)
        self.assertIn("4 cảnh · 52 giây · dọc 9:16", page)
        self.assertIn("Bếp nhỏ buổi sáng &lt;b&gt;", page)
        self.assertIn('data-sum="muse">4,16<', page)     # 52 x 0,08
        self.assertIn('data-sum="lipsync">0,40<', page)  # hai cảnh thấy mặt
        self.assertIn('data-sum="total">4,56<', page)
        self.assertIn("thay 4 cảnh hiện có", page)       # chia lại phải hỏi trước
        self.assertIn("Bữa sáng của hai vợ chồng", self.view("/portal/projects"))
        self.assertEqual(self.fake.count("muse_create"), 0)

    def test_bad_ai_answers_keep_old_scenes(self):
        pid = self.made()
        before = self.p.scenes(pid)
        for stop, plan in (("max_tokens", PLAN), ("end_turn", {"name": "x"}), ("end_turn", {**PLAN, "scenes": []}),
                           ("end_turn", {**PLAN, "scenes": PLAN["scenes"] * 6})):
            self.stop, self.plan = stop, plan
            self.post(f"/portal/project/{pid}/save", {"do": "split"})
            self.assertTrue(self.settle(pid)["error"])
            self.assertEqual(self.p.scenes(pid), before)
        self.fake.faults["ai"] = 401
        self.post(f"/portal/project/{pid}/save", {"do": "split"})
        self.assertTrue(self.settle(pid)["error"])
        self.assertIn('role="alert"', self.view(f"/portal/project/{pid}"))
        self.assertEqual(self.p.scenes(pid), before)

    def test_split_again_keeps_voice_of_same_character(self):
        pid = self.voiced()
        files = [s["sound"] for s in self.p.scenes(pid) if s["sound"]]
        self.assertEqual(len(files), 3)
        self.plan = {**PLAN, "characters": [PLAN["characters"][0]], "scenes": PLAN["scenes"][:1]}
        self.post(f"/portal/project/{pid}/save", {"do": "split"})
        self.settle(pid)
        cast = self.p.cast(pid)
        self.assertEqual([(p["name"], p["voice"]["id"]) for p in cast], [("Vợ", "mine1")])
        self.assertEqual([s["sound"] for s in self.p.scenes(pid)], [None])
        self.assertFalse(any((self.dir / "media" / f).exists() for f in files))

    def test_autosave_survives_reload_and_updates_cost(self):
        pid = self.made()
        first = self.p.scenes(pid)[0]
        code, sums = self.autosave(pid, **{f"scene_{first['id']}_image": "Sân nhà", f"scene_{first['id']}_seconds": 10, "name": "Tên mới"})
        self.assertEqual((code, sums["muse"], sums["size"]), (200, "4,32", "4 cảnh · 54 giây · dọc 9:16"))
        page = self.view(f"/portal/project/{pid}")
        self.assertIn("Sân nhà", page)
        self.assertIn("Tên mới</h1>", page)
        for bad in ({f"scene_{first['id']}_seconds": 3}, {f"scene_{first['id']}_seconds": "x"}, {f"scene_{first['id']}_cast": 999},
                    {f"scene_{first['id']}_line": "a" * 501}, {"idea": "a" * 2001}):
            self.assertEqual(self.autosave(pid, **{"name": "Hỏng", **bad})[0], 400, bad)
        self.assertEqual(self.p.get(pid)["name"], "Tên mới")
        self.assertIn("error", self.autosave(pid, auth="", name="x")[1])

    def test_add_edit_and_remove_by_hand(self):
        self.post("/portal/projects/add", {"idea": " ", "do": "split"})
        self.assertIsNone(self.svc.db.one("select 1 from project"))
        self.post("/portal/projects/add", {"idea": "", "do": "blank"})
        pid = self.svc.db.one("select max(id) n from project")["n"]
        self.assertEqual((len(self.p.scenes(pid)), self.fake.count("ai")), (1, 0))
        self.post(f"/portal/project/{pid}/save", {"do": "split"})
        self.assertIn("nhập Ý tưởng", self.view(f"/portal/project/{pid}"))
        scene = self.p.scenes(pid)[0]["id"]
        self.post(f"/portal/project/{pid}/save", {"do": "next"})
        self.assertIn("cảnh 1 chưa có mô tả", self.view(f"/portal/project/{pid}"))
        self.post(f"/portal/project/{pid}/save", {"do": "next", f"scene_{scene}_image": "Bếp", f"scene_{scene}_line": "Chào em"})
        self.assertIn("chưa chọn người nói", self.view(f"/portal/project/{pid}"))
        self.assertEqual(self.p.scenes(pid)[0]["image"], "Bếp")  # thiếu thì vẫn lưu phần đã gõ
        self.post(f"/portal/project/{pid}/save", {"do": "cast"})
        who = self.p.cast(pid)[0]["id"]
        self.post(f"/portal/project/{pid}/save", {"do": "next", f"cast_{who}_name": "Anh", f"scene_{scene}_cast": who})
        self.assertEqual(self.p.get(pid)["step"], 2)
        self.post(f"/portal/project/{pid}/save", {"do": "add"})
        self.post(f"/portal/project/{pid}/save", {"do": f"drop:{scene}"})
        self.assertEqual(len(self.p.scenes(pid)), 1)
        self.post(f"/portal/project/{pid}/save", {"do": f"dropcast:{who}"})
        self.assertEqual(self.p.cast(pid), [])

    def test_busy_project_is_locked_and_restart_unlocks(self):
        pid = self.made()
        self.p.order_split(pid)
        for action in (lambda: self.p.save(pid, {"name": "x"}), lambda: self.p.order_split(pid), lambda: self.p.add_scene(pid), lambda: self.p.delete(pid)):
            self.assertRaises(Rejected, action)
        self.assertIn("data-refresh", self.view(f"/portal/project/{pid}"))
        calls = self.fake.count("ai")
        self.svc.recover()
        self.assertIn("bấm lại", self.p.get(pid)["error"])
        self.assertEqual(self.fake.count("ai"), calls)  # không tự gọi lại

    # --- bước 2 ---

    def test_each_character_gets_own_voice(self):
        pid = self.made()
        wife, husband = self.p.cast(pid)
        self.post(f"/portal/project/{pid}/speak", {})
        self.assertIn("chưa chọn giọng cho Vợ", self.view(f"/portal/project/{pid}?step=2"))
        self.assertIn("Dùng giọng này", self.view(f"/portal/project/{pid}/voices?cast={wife['id']}"))
        self.post(f"/portal/project/{pid}/voice", {"cast": wife["id"], "voice": "mine1", "name": "Giọng tôi"})
        self.assertIn("Đang dùng", self.view(f"/portal/project/{pid}/voices?cast={wife['id']}&tab=mine"))
        self.post(f"/portal/project/{pid}/voice", {"cast": husband["id"], "voice": "lib1", "owner": "own1", "name": "Bao Yen"})
        self.assertEqual([p["voice"]["id"] for p in self.p.cast(pid)], ["mine1", "added1"])
        self.assertEqual(self.cfg.tts_voice, "v")  # không đổi giọng của luồng Ý tưởng
        self.post(f"/portal/project/{pid}/speak", {})
        self.settle(pid)
        self.assertEqual(self.fake.count("tts"), 3)
        page = self.view(f"/portal/project/{pid}?step=2")
        self.assertIn("2,0 / 8 giây", page)
        self.assertIn("Không có lời thoại", page)
        self.assertNotIn("Tạo giọng cho", page)
        self.post(f"/portal/project/{pid}/speak", {})  # bấm lại không tốn thêm
        self.assertEqual(self.fake.count("tts"), 3)

    def test_changed_line_or_voice_needs_new_sound(self):
        pid = self.voiced()
        first, second, third, _ = self.p.scenes(pid)
        self.autosave(pid, **{f"scene_{first['id']}_line": first["line"], f"scene_{first['id']}_seconds": 9})
        self.assertEqual(len(self.p.unread(pid)), 0)  # chỉ đổi thời lượng thì giọng vẫn đúng
        self.autosave(pid, **{f"scene_{first['id']}_line": "Câu khác"})
        self.assertEqual([s["id"] for s in self.p.unread(pid)], [first["id"]])
        self.post(f"/portal/project/{pid}/voice", {"cast": second["cast_id"], "voice": "mine2", "name": "Khác"})
        self.assertEqual([s["id"] for s in self.p.unread(pid)], [first["id"], second["id"]])
        self.post(f"/portal/project/{pid}/speak", {})
        self.settle(pid)
        self.assertEqual(self.fake.count("tts"), 5)

    def test_voice_longer_than_scene(self):
        pid = self.voiced()
        scene = self.p.scenes(pid)[1]
        self.assertNotIn("Giọng dài hơn cảnh", self.view(f"/portal/project/{pid}?step=2"))
        self.svc.db.update("take", scene["sound_id"], seconds=9.2)
        page = self.view(f"/portal/project/{pid}?step=2")
        self.assertIn("Giọng dài hơn cảnh 3,2 giây", page)
        self.assertIn("Tăng cảnh lên 10 giây", page)
        self.post(f"/portal/project/{pid}/stretch", {"scene": scene["id"]})
        self.assertEqual(self.p.scenes(pid)[1]["seconds"], 10)
        self.svc.db.update("take", scene["sound_id"], seconds=31)
        page = self.view(f"/portal/project/{pid}?step=2")
        self.assertNotIn("Tăng cảnh lên", page)
        self.assertIn("Rút ngắn lời", page)
        self.assertEqual([room(x) for x in (1, 4.01, 4.2, 30, 30.2)], [4, 4, 5, 30, 0])

    def test_voice_failure_stops_and_resumes(self):
        pid = self.made()
        for person in self.p.cast(pid):
            self.post(f"/portal/project/{pid}/voice", {"cast": person["id"], "voice": "mine1", "name": "Giọng tôi"})
        self.fake.faults["tts"] = 401
        self.post(f"/portal/project/{pid}/speak", {})
        self.assertIn("không tạo được giọng", self.settle(pid)["error"])
        self.assertEqual(len(self.p.unread(pid)), 3)
        self.fake.faults.clear()
        self.post(f"/portal/project/{pid}/speak", {})
        self.assertIsNone(self.settle(pid)["error"])
        self.assertEqual(self.p.unread(pid), [])

    def test_delete_removes_files_but_keeps_quota(self):
        pid = self.voiced()
        files = [s["sound"] for s in self.p.scenes(pid) if s["sound"]]
        self.assertEqual(self.post(f"/portal/project/{pid}/delete", {}), 303)
        self.assertRaises(Rejected, self.p.get, pid)
        self.assertFalse(any((self.dir / "media" / f).exists() for f in files))
        self.assertEqual(self.svc.db.one("select count(*) n from take where kind='voice'")["n"], 3)
        self.assertEqual(self.svc.db.one("select (select count(*) from scene)+(select count(*) from project_cast) n")["n"], 0)


if __name__ == "__main__":
    unittest.main()
