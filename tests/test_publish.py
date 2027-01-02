"""Đăng ngay và đăng theo lịch. Mỗi test_tcNN ứng với mã trong docs/10-test-case-dang-bai.md."""
import re
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone

from test_system import Base, now

VN = timezone(timedelta(hours=7))


def local(seconds):
    """Giờ Việt Nam cách hiện tại chừng này giây, đúng định dạng ô chọn giờ."""
    return (datetime.now(VN) + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M")


class PublishTest(Base):
    def setUp(self):
        super().setUp()
        self.stop = threading.Event()
        self.thread = None

    def tearDown(self):
        self.stop.set()
        self.svc.wake.set()
        if self.thread:
            self.thread.join(20)
        super().tearDown()

    def clock(self, every=0.1):
        self.thread = threading.Thread(target=self.svc.clock, args=(every, self.stop), daemon=True)
        self.thread.start()

    def review(self):
        return self.svc.import_video("good.mp4", "caption")

    def approve(self, cid, platforms=("facebook",), action="approve", **fields):
        self.post(f"/portal/video/{cid}/{action}", [("platform", p) for p in platforms]
                  + [(f"caption_{p}", f"cap {p}") for p in platforms] + list(fields.items()))

    def toast(self, path="/portal"):
        found = re.search(r'role="status">(.*?)</div>', self.view(path))
        return found[1] if found else ""

    def until(self, platform, status, seconds=15):
        end = now() + seconds
        while now() < end:
            job = self.jobs()[platform]
            if job["status"] == status:
                return job
            time.sleep(0.05)
        self.fail(f"{platform}: {job['status']} {job['error']}")

    # --- duyệt và đăng ngay ---

    def test_tc60_approve_now_publishes_without_n8n(self):
        self.clock(every=3600)  # chỉ chạy khi được đánh thức
        cid = self.review()
        self.approve(cid, mode="now", when="")
        self.assertIn("Đang đăng ngay", self.toast(f"/portal/video/{cid}"))
        self.until("facebook", "published")
        self.assertEqual(self.fake.count("fb_finish"), 1)
        self.assertIsNone(self.svc.db.one("select * from kv where key='last_tick'"), "không tính là n8n gọi")

    def test_tc61_now_ignores_time_field(self):
        cid = self.review()
        self.approve(cid, mode="now", when=local(86400))
        self.assertLess(abs(self.jobs()["facebook"]["scheduled_at"] - now()), 10)

    def test_tc62_multi_step_platforms_finish_by_clock(self):
        self.clock()
        self.approve(self.review(), ("facebook", "instagram", "tiktok"), mode="now")
        self.until("facebook", "published")
        end = now() + 15
        while now() < end and {self.jobs()[p]["status"] for p in ("instagram", "tiktok")} != {"published", "inbox"}:
            self.svc.db.run("update job set next_at=0 where status='working'")  # bỏ qua 60 giây giãn cách
            time.sleep(0.05)
        self.assertEqual([self.jobs()[p]["status"] for p in ("instagram", "tiktok")], ["published", "inbox"])
        self.assertEqual((self.fake.count("ig_publish"), self.fake.count("tt_upload")), (1, 1))

    # --- đăng theo lịch ---

    def test_tc63_schedule_waits_then_publishes(self):
        self.clock()
        cid = self.review()
        when = local(7200)
        self.approve(cid, mode="schedule", when=when)
        shown = datetime.fromisoformat(when).strftime("%d/%m %H:%M")
        self.assertIn(f"Đã lên lịch đăng lúc {shown}", self.toast(f"/portal/video/{cid}"))
        job = self.jobs()["facebook"]
        self.assertEqual(datetime.fromtimestamp(job["scheduled_at"], VN).strftime("%Y-%m-%dT%H:%M"), when)
        time.sleep(0.6)
        self.assertEqual((self.jobs()["facebook"]["status"], self.fake.count("fb_start")), ("queued", 0))
        self.svc.db.run("update job set scheduled_at=?", now() - 1)  # đến giờ
        self.until("facebook", "published")

    def test_tc64_schedule_needs_future_time(self):
        cid = self.review()
        for when, message in (("", "chưa chọn giờ"), (local(-3600), "đã qua"), ("2020-01-01T00:00", "đã qua")):
            self.approve(cid, mode="schedule", when=when)
            self.assertIn(message, self.toast())
            self.assertEqual((self.svc.get(cid)["status"], self.jobs()), ("review", {}), when)
        self.approve(cid, mode="schedule", when="rác")
        self.assertEqual(self.jobs(), {})
        self.approve(cid, mode="schedule", when=local(0))  # đúng phút này thì nhận
        self.assertIn("facebook", self.jobs())

    def test_tc65_old_open_page_still_works(self):
        cid = self.review()
        self.approve(cid, when=local(3600))
        self.assertGreater(self.jobs()["facebook"]["scheduled_at"], now() + 3000)

    def test_tc66_add_platform_now_or_scheduled(self):
        cid = self.approved(["facebook"], at=now() + 9000)
        self.approve(cid, ("instagram",), "platforms", mode="schedule", when=local(-3600))
        self.assertNotIn("instagram", self.jobs())
        self.approve(cid, ("instagram",), "platforms", mode="schedule", when=local(3600))
        self.approve(cid, ("tiktok",), "platforms", mode="now")
        jobs = self.jobs()
        self.assertGreater(jobs["instagram"]["scheduled_at"], now() + 3000)
        self.assertLess(jobs["tiktok"]["scheduled_at"], now() + 1)

    # --- thao tác trên bài đang chờ ---

    def test_tc67_scheduled_job_now_and_new_time(self):
        cid = self.approved(["facebook"], at=now() + 9000)
        self.post("/portal/job/1/reschedule", {"when": local(-3600), "content": cid})
        self.assertIn("đã qua", self.toast())
        self.assertGreater(self.jobs()["facebook"]["scheduled_at"], now() + 8000, "giữ giờ cũ")
        self.post("/portal/job/1/reschedule", {"when": local(3600), "content": cid})
        self.assertIn("Đã lên lịch đăng lúc", self.toast())
        self.clock(every=3600)
        self.post("/portal/job/1/now", {"content": cid})
        self.until("facebook", "published")
        self.post("/portal/job/1/now", {"content": cid})
        self.assertIn("đã đăng", self.toast())
        self.assertEqual(self.fake.count("fb_finish"), 1)

    def test_tc68_restore_after_time_passed_never_publishes_by_surprise(self):
        cid = self.approved(["facebook"], at=now() + 9000)
        self.post("/portal/job/1/cancel", {"content": cid})
        self.assertIn(">Khôi phục<", self.view(f"/portal/video/{cid}"))
        self.svc.db.run("update job set scheduled_at=?", now() - 3600)
        page = self.view(f"/portal/video/{cid}")
        self.assertIn("Khôi phục theo giờ mới", page)
        self.post("/portal/job/1/restore", {"content": cid})
        self.assertIn("giờ đăng cũ đã qua", self.toast())
        self.assertEqual(self.jobs()["facebook"]["status"], "cancelled")
        self.post("/portal/job/1/restore", {"content": cid, "when": local(3600)})
        job = self.jobs()["facebook"]
        self.assertEqual(job["status"], "queued")
        self.assertGreater(job["scheduled_at"], now() + 3000)

    def test_tc69_failed_job_is_republished_at_once(self):
        self.clock(every=3600)
        cid = self.review()
        self.fake.faults["fb_upload"] = 400
        self.approve(cid, mode="now")
        self.until("facebook", "failed")
        self.assertIn("Đăng lại", self.view(f"/portal/video/{cid}"))
        self.fake.faults.clear()
        self.post("/portal/job/1/retry", {"content": cid})
        self.assertIn("Đang đăng ngay", self.toast())
        self.until("facebook", "published")
        self.assertEqual(self.fake.count("fb_finish"), 1)

    def test_tc70_lost_response_is_not_resent(self):
        self.clock()
        self.fake.faults["fb_finish"] = "drop"
        self.approve(self.review(), mode="now")
        self.until("facebook", "working")
        self.fake.faults.clear()
        self.svc.db.run("update job set next_at=0")
        self.until("facebook", "published")
        self.assertEqual(self.fake.count("fb_finish"), 1)

    def test_tc71_daily_cap_defers_publish_now(self):
        self.cfg.caps["facebook"] = 0
        cid = self.review()
        self.approve(cid, mode="now")
        self.svc.tick()
        self.assertEqual((self.jobs()["facebook"]["status"], self.fake.count("fb_start")), ("queued", 0))
        self.assertIn("hạn mức 24 giờ", self.view(f"/portal/video/{cid}"))

    # --- chống đăng trùng, giao diện, hệ thống ---

    def test_tc72_clock_and_n8n_and_clicks_publish_once(self):
        cid = self.approved(["facebook"], at=now() + 9000)
        self.clock(every=0.01)
        threads = [threading.Thread(target=self.post, args=("/portal/job/1/now", {"content": cid})) for _ in range(5)]
        threads += [threading.Thread(target=self.http, args=("POST", "/api/tick", {})) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.until("facebook", "published")
        time.sleep(0.3)
        self.assertEqual((self.fake.count("fb_start"), self.fake.count("fb_finish")), (1, 1))

    def test_tc73_page_while_publishing(self):
        cid = self.approved(["facebook"], at=now() + 9000)
        page = self.view(f"/portal/video/{cid}")
        self.assertIn(">Đăng ngay<", page)
        self.assertIn(">Đăng theo lịch<", page)
        self.assertNotIn('<body data-refresh', page)
        self.svc.db.run("update job set locked_until=?", now() + 600)  # đang tải video lên
        for path in (f"/portal/video/{cid}", "/portal/schedule"):
            page = self.view(path)
            self.assertIn('<body data-refresh', page)
            self.assertIn("Đang đăng", page)
            for action in ("now", "reschedule", "cancel", "caption"):
                self.assertNotIn(f"/portal/job/1/{action}", page, path)
        self.post("/portal/job/1/cancel", {"content": cid})
        self.assertEqual(self.jobs()["facebook"]["status"], "queued", "đang gửi thì không hủy được")

    def test_tc74_review_form_buttons(self):
        page = self.view(f"/portal/video/{self.review()}")
        schedule, publish = page.index('name="mode" value="schedule"'), page.index('name="mode" value="now"')
        self.assertLess(schedule, publish, "phím Enter phải rơi vào nút lên lịch")
        self.assertIn("Duyệt và đăng ngay", page)
        self.assertIn("Duyệt và đăng theo lịch", page)

    def test_tc75_clock_survives_errors(self):
        real, calls = self.svc.tick, []

        def broken(**kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("database khóa")
            return real(**kwargs)

        self.svc.tick = broken
        self.approved(["facebook"])
        self.clock()
        self.until("facebook", "published")

    def test_tc76_overdue_posts_publish_after_restart(self):
        self.approved(["facebook"], at=now() - 7200)  # ứng dụng tắt lúc đến giờ
        self.svc.recover()
        self.clock()
        self.until("facebook", "published")


if __name__ == "__main__":
    unittest.main()
