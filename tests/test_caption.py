"""Nút AI gợi ý caption ở trang Video MUSE. Claude được giả lập."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_system  # noqa: E402
from test_permissions import PermissionBase  # noqa: E402

PATH = "/portal/muse/caption"
GOOD = "Bát canh chua của ngoại\n\nAi còn nhớ vị này?\n\n#bepque #canhchua #ngoai"
CLAUDE = test_system.llm


class CaptionTest(PermissionBase):
    def ask(self, who="admin", prompt="Bà ngoại nấu canh chua", reply=None, stop="end_turn", **kwargs):
        answer = CLAUDE(stop, {"caption": GOOD} if reply is None else reply)
        with mock.patch.object(test_system, "llm", lambda: answer):
            code, _, body = self.req(who, "POST", PATH, {"prompt": prompt}, **kwargs)
        return code, json.loads(body)

    def setUp(self):
        super().setUp()
        self.cfg.muse_key = self.cfg.muse_key or "k"

    def test_suggests_from_description_only(self):
        self.cfg.script_style = "vui, gần gũi"
        self.assertEqual(self.ask(prompt="  Bà ngoại nấu canh chua \n"), (200, {"caption": GOOD}))
        sent = self.fake.ai_request
        self.assertEqual(sent["messages"][0]["content"], "<mo_ta>\nBà ngoại nấu canh chua\n</mo_ta>")
        self.assertIn("vui, gần gũi", sent["system"])
        self.assertEqual(sent["output_config"]["format"]["schema"]["required"], ["caption"])
        self.assertIsNone(self.svc.db.one("select * from content"))  # không tạo video, không đăng
        self.assertEqual(self.fake.count("muse_create"), 0)

    def test_bad_input_never_calls_claude(self):
        for prompt in ("", "   ", "x" * 4001):
            code, data = self.ask(prompt=prompt)
            self.assertEqual(code, 400)
            self.assertIn("Mô tả cảnh quay", data["error"])
        self.cfg.ai_key = ""
        self.assertIn("khóa Claude", self.ask()[1]["error"])
        self.assertEqual(self.fake.count("ai"), 0)

    def test_claude_errors_are_readable(self):
        secret = self.cfg.ai_key
        for fault, words in ((401, "không nhận khóa"), (429, "giới hạn"), (500, "sự cố"), ("drop", "Không kết nối")):
            self.fake.faults = {"ai": fault}
            code, data = self.ask()
            self.assertEqual(code, 400, fault)
            self.assertIn(words, data["error"])
            self.assertNotIn(secret, json.dumps(data))
        self.fake.faults = {}

    def test_unusable_answers_are_refused(self):
        for reply, stop in (({"caption": GOOD}, "refusal"), ({"caption": GOOD}, "max_tokens"), ({"caption": GOOD}, "schema_enforcement_failed"),
                            ({"khac": 1}, "end_turn"), ({"caption": None}, "end_turn"), ({"caption": " "}, "end_turn"),
                            ({"caption": "x" * 2201}, "end_turn"), ({"caption": "#a " * 31}, "end_turn")):
            code, data = self.ask(reply=reply, stop=stop)
            self.assertEqual((code, list(data)), (400, ["error"]), (reply, stop))

    def test_daily_cap(self):
        with mock.patch("autopost.service.MAX_SUGGESTIONS", 2):
            self.assertEqual([self.ask()[0] for _ in range(3)], [200, 200, 400])
        self.assertEqual(self.fake.count("ai"), 2)

    def test_who_may_use_it(self):
        self.member()
        self.member("moi", fresh=True)
        self.cookies["khach"] = "a=b"
        for who, code, words in (("lan", 403, "quyền"), ("moi", 403, "mật khẩu"), ("khach", 401, "phiên")):
            got, data = self.ask(who)
            self.assertEqual(got, code, who)
            self.assertIn(words, data["error"])
        self.assertEqual(self.ask(origin=False)[0], 403)
        self.assertEqual(self.fake.count("ai"), 0)

        self.grant("muse.create")
        self.assertEqual(self.ask("lan")[0], 200)

    def test_button_shown_when_key_exists(self):
        self.assertIn("data-suggest", self.see("admin", "/portal/muse"))
        self.cfg.ai_key = ""
        page = self.see("admin", "/portal/muse")
        self.assertNotIn("data-suggest", page)
        self.assertIn("/portal/settings#ai", page)


if __name__ == "__main__":
    unittest.main()
