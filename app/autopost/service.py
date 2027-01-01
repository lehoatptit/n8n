"""Quy tắc nghiệp vụ: ý tưởng, kịch bản, duyệt, đăng."""
import json
import re
import threading

from . import settings, video
from .core import ApiError, Config, DB, notify, now
from .platforms import ADAPTERS

MAX_CAPTION = 2200
MAX_TAGS = 30
MAX_ATTEMPTS = 5
MAX_WORKING_SECONDS = 3600
DAY = 86400


class Rejected(Exception):
    """Yêu cầu vi phạm quy tắc nghiệp vụ."""


def caption_errors(text):
    if not text.strip():
        return "caption trống"
    if len(text) > MAX_CAPTION:
        return f"caption dài quá {MAX_CAPTION} ký tự"
    if len(re.findall(r"#\w+", text)) > MAX_TAGS:
        return f"quá {MAX_TAGS} hashtag"
    return None


def parse_llm(response):
    """Đọc phản hồi Messages API của Claude."""
    stop = response.get("stop_reason")
    if stop != "end_turn":
        raise Rejected(f"AI dừng bất thường: {stop}")
    text = next((b["text"] for b in response.get("content", []) if b.get("type") == "text"), None)
    try:
        script = json.loads(text)
        scenes = script["scenes"]
        assert scenes and all(isinstance(s["voiceover"], str) and s["voiceover"].strip() for s in scenes)
        assert all(isinstance(script["captions"][p], str) for p in ADAPTERS)
        assert isinstance(script.get("fact_flags", []), list)
    except (TypeError, KeyError, ValueError, AssertionError):
        raise Rejected("kịch bản AI sai định dạng") from None
    if len(scenes) > 20 or sum(len(s["voiceover"]) for s in scenes) > 1800:
        raise Rejected("kịch bản quá dài")
    return script


class Service:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.db = DB(cfg)
        settings.apply(cfg, settings.load(cfg))  # cấu hình lưu từ web ghi đè .env
        self.render_lock = threading.Lock()
        self.tick_lock = threading.Lock()

    # --- ý tưởng và kịch bản ---

    def add_idea(self, topic, material=""):
        if not topic.strip():
            raise Rejected("thiếu chủ đề")
        return self.db.run("insert into content(topic,material,created_at) values(?,?,?)",
                           topic.strip(), material.strip(), now())

    def next_idea(self):
        """Lấy một ý tưởng và giữ chỗ nó, trong trần chi phí ngày."""
        with self.db.tx() as c:
            c.execute("begin immediate")
            # W1 hỏng giữa chừng: trả ý tưởng về hàng chờ sau 1 giờ.
            c.execute("update content set status='idea' where status='scripting' and scripted_at<?",
                      (now() - 3600,))
            used = c.execute("select count(*) from content where scripted_at>?", (now() - DAY,)).fetchone()[0]
            if used >= self.cfg.max_scripts:
                return {}
            row = c.execute("select id,topic,material from content where status='idea' order by id limit 1").fetchone()
            if not row:
                return {}
            c.execute("update content set status='scripting', scripted_at=? where id=?", (now(), row["id"]))
            return dict(row)

    def save_script(self, content_id, response):
        content = self.get(content_id)
        if content["status"] != "scripting":
            raise Rejected(f"nội dung đang ở trạng thái {content['status']}")
        try:
            script = parse_llm(response)
        except Rejected as exc:
            self.fail_content(content_id, str(exc))
            raise
        self.db.update("content", content_id, script=json.dumps(script, ensure_ascii=False), status="rendering")

    def render(self, content_id):
        with self.render_lock:
            content = self.get(content_id)
            if content["status"] != "rendering":
                return
            try:
                name = video.render(self.cfg, content_id, json.loads(content["script"])["scenes"])
            except Exception as exc:  # mọi lỗi dựng video phải đến được người dùng
                self.fail_content(content_id, str(exc))
                return
            self.db.update("content", content_id, video=name, status="review", error=None)
            notify(self.cfg, f"Video #{content_id} chờ duyệt: {self.cfg.public_url}/review/{content_id}")

    def pending_renders(self):
        return [r["id"] for r in self.db.all("select id from content where status='rendering'")]

    def import_video(self, filename, caption, ai_generated=False):
        """Đưa video đã dựng sẵn (trong DATA_DIR/inbox) vào hàng chờ duyệt."""
        inbox = (self.cfg.data / "inbox").resolve()
        source = (inbox / filename).resolve()
        if source.parent != inbox or not source.is_file():
            raise Rejected("không tìm thấy file trong thư mục inbox")
        if error := caption_errors(caption):
            raise Rejected(error)
        content_id = self.db.run(
            "insert into content(topic,status,ai_generated,script,created_at) values(?,?,?,?,?)",
            filename, "rendering_import", int(bool(ai_generated)),
            json.dumps({"captions": {p: caption for p in ADAPTERS}}, ensure_ascii=False), now())
        try:
            name = video.publish_file(self.cfg, source, content_id)
        except Exception as exc:
            self.fail_content(content_id, str(exc))
            raise Rejected(str(exc)) from None
        self.db.update("content", content_id, video=name, status="review")
        notify(self.cfg, f"Video #{content_id} chờ duyệt: {self.cfg.public_url}/review/{content_id}")
        return content_id

    def get(self, content_id):
        row = self.db.one("select * from content where id=?", content_id)
        if not row:
            raise Rejected("không tìm thấy nội dung")
        return row

    def fail_content(self, content_id, error):
        self.db.update("content", content_id, status="failed", error=error[:1000])
        notify(self.cfg, f"Nội dung #{content_id} lỗi: {error[:500]}")

    # --- duyệt ---

    def approve(self, content_id, captions, scheduled_at):
        """captions: {nền tảng: caption} cho các nền tảng được chọn."""
        if not captions:
            raise Rejected("chưa chọn nền tảng")
        enabled = self.cfg.enabled_platforms()
        for platform, caption in captions.items():
            if platform not in enabled:
                raise Rejected(f"{platform} chưa cấu hình")
            if error := caption_errors(caption):
                raise Rejected(f"{platform}: {error}")
        with self.db.tx() as c:
            changed = c.execute("update content set status='approved' where id=? and status='review'",
                                (content_id,)).rowcount
            if not changed:
                raise Rejected("nội dung không ở trạng thái chờ duyệt")
            c.executemany(
                "insert into job(content_id,platform,caption,scheduled_at) values(?,?,?,?)",
                [(content_id, p, text, scheduled_at) for p, text in captions.items()])

    def reject(self, content_id):
        if not self.db.run("update content set status='rejected' where id=? and status='review'", content_id):
            raise Rejected("nội dung không ở trạng thái chờ duyệt")

    def resolve(self, job_id, action):
        """Người quyết định cho job needs_check hoặc failed."""
        job = self.db.one("select * from job where id=?", job_id)
        if not job or job["status"] not in ("needs_check", "failed"):
            raise Rejected("job không cần xử lý")
        if action == "published":
            self.db.update("job", job_id, status="published", done_at=now(), error=None)
        elif action == "retry":
            self.db.update("job", job_id, status="queued", platform_ref=None, publish_sent=0,
                           attempts=0, next_at=0, started_at=None, error=None)
        else:
            raise Rejected("thao tác không hợp lệ")

    # --- đăng ---

    def tick(self):
        """Đẩy mọi job đến hạn đi một bước."""
        if not self.tick_lock.acquire(blocking=False):
            return {"busy": True}
        try:
            t = now()
            # Trang tổng quan dùng mốc này để biết n8n còn gọi đều.
            self.db.run("insert or replace into kv(key,value) values('last_tick',?)", str(t))
            due = self.db.all(
                "select id from job where status in ('queued','working') and scheduled_at<=? "
                "and next_at<=? and locked_until<=? order by scheduled_at, id limit 10", t, t, t)
            return {"jobs": [self.step(row["id"]) for row in due]}
        finally:
            self.tick_lock.release()

    def step(self, job_id):
        t = now()
        if not self.db.run("update job set locked_until=? where id=? and locked_until<=? "
                           "and status in ('queued','working')", t + 600, job_id, t):
            return {"id": job_id, "status": "busy"}
        job = self.db.one("select * from job where id=?", job_id)
        content = self.get(job["content_id"])
        changes = self.advance(job, content)
        changes["locked_until"] = 0
        if changes.get("status") in ("published", "inbox"):
            changes.setdefault("done_at", now())
            changes["error"] = None
        self.db.update("job", job_id, **changes)
        self.report(job, changes)
        return {"id": job_id, "status": changes.get("status", job["status"])}

    def advance(self, job, content):
        if content["status"] != "approved":
            return {"status": "failed", "error": "nội dung chưa được duyệt"}
        platform = job["platform"]
        if not job["started_at"]:
            # Job đang chạy cũng chiếm hạn mức để không vượt khi có nhiều job cùng lúc.
            used = self.db.one(
                "select count(*) n from job where platform=? and id<>? and "
                "(done_at>? or (started_at>? and status in ('working','needs_check')))",
                platform, job["id"], now() - DAY, now() - DAY)["n"]
            if used >= self.cfg.caps[platform]:
                return {"next_at": now() + 3600, "error": "đã đạt hạn mức 24 giờ, dời lại"}
            job["started_at"] = now()
            self.db.update("job", job["id"], started_at=job["started_at"])
        try:
            changes = ADAPTERS[platform](self, job, content)
        except ApiError as exc:
            return self.on_error(job, str(exc), exc.transient)
        except Exception as exc:  # ví dụ mất file video, phản hồi thiếu trường
            return self.on_error(job, f"{type(exc).__name__}: {exc}", False)
        if changes.get("status") == "working":
            if now() - job["started_at"] > MAX_WORKING_SECONDS:
                return {"status": "needs_check", "error": "nền tảng xử lý quá 1 giờ"}
            changes["next_at"] = now() + 60
        return changes

    def on_error(self, job, message, transient):
        message = message[:1000]
        attempts = job["attempts"] + 1
        if job["publish_sent"]:
            if not transient:
                # Bước đăng bị từ chối thì send() đã hạ cờ trong DB; lỗi khi đối soát thì cờ còn.
                fresh = self.db.one("select publish_sent from job where id=?", job["id"])
                status = "needs_check" if fresh["publish_sent"] else "failed"
                return {"status": status, "attempts": attempts, "error": message}
            if attempts >= MAX_ATTEMPTS:
                return {"status": "needs_check", "attempts": attempts, "error": message}
            return {"status": "working", "attempts": attempts, "next_at": now() + 60 * attempts, "error": message}
        if not transient or attempts >= MAX_ATTEMPTS:
            return {"status": "failed", "attempts": attempts, "error": message}
        return {"attempts": attempts, "next_at": now() + 60 * 2 ** (attempts - 1), "error": message}

    def report(self, job, changes):
        status = changes.get("status")
        head = f"Video #{job['content_id']} · {job['platform']}"
        if status == "published":
            notify(self.cfg, f"{head}: đã đăng")
        elif status == "inbox":
            content = self.get(job["content_id"])
            label = "Bật nhãn nội dung AI. " if content["ai_generated"] else ""
            notify(self.cfg, f"{head}: đã vào hộp thư TikTok. Mở app, {label}dán caption dưới đây rồi đăng:\n\n"
                             f"{job['caption']}")
        elif status in ("failed", "needs_check"):
            notify(self.cfg, f"{head}: {status} - {changes.get('error', '')[:500]}\n"
                             f"{self.cfg.public_url}/review/{job['content_id']}")
