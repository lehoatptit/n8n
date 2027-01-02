"""Quy tắc nghiệp vụ: ý tưởng, kịch bản, duyệt, đăng."""
import json
import os
import re
import secrets
import threading
import time

from . import ai, muse, settings, trial, video, voices
from .core import ACTOR, ApiError, Config, DB, Rejected, notify, now
from .explain import explain
from .platforms import ADAPTERS
from .project import Projects
from .take import Takes
from .trial import Trial

MAX_CAPTION = 2200
MAX_TAGS = 30
MAX_ATTEMPTS = 5
MAX_SUGGESTIONS = 50  # số lần nhờ AI gợi ý caption trong 24 giờ
SUGGESTED = "Nhờ AI gợi ý caption"
MAX_WORKING_SECONDS = 3600
DAY = 86400
MAX_TITLE = 100


def caption_errors(text):
    if not text.strip():
        return "caption trống"
    if len(text) > MAX_CAPTION:
        return f"caption dài quá {MAX_CAPTION} ký tự"
    if len(re.findall(r"#\w+", text)) > MAX_TAGS:
        return f"quá {MAX_TAGS} hashtag"
    return None


def job_state(job):
    """Trạng thái để hiện: bài đang được gửi vẫn là 'queued' trong database, chỉ khác ở khóa."""
    return "working" if job["status"] == "queued" and job["locked_until"] > now() else job["status"]


def stage(content, jobs):
    """Trạng thái thực của nội dung: sau khi duyệt thì suy ra từ các bài đăng."""
    if content["status"] != "approved":
        return content["status"]
    states = {job_state(j) for j in jobs}
    for name, found in (("problem", {"failed", "needs_check"}), ("working", {"working"}),
                        ("scheduled", {"queued"}), ("inbox", {"inbox"}), ("done", {"published"})):
        if states & found:
            return name
    return "cancelled"


def answer(response):
    """Phần chữ trong phản hồi Messages API của Claude."""
    stop = response.get("stop_reason")
    if stop != "end_turn":
        raise Rejected(f"AI dừng bất thường: {stop}")
    return next((b["text"] for b in response.get("content", []) if b.get("type") == "text"), None)


def parse_llm(response):
    """Đọc kịch bản từ phản hồi của Claude."""
    text = answer(response)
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
        self.muse_lock = threading.Lock()
        self.trial, self.takes, self.projects = Trial(self), Takes(self), Projects(self)
        self.lengths = {}  # file video -> số giây thật
        self.wake = threading.Event()  # có bài vừa được lệnh đăng ngay

    # --- ý tưởng và kịch bản ---

    def add_idea(self, topic, material="", owner=None):
        if not topic.strip():
            raise Rejected("thiếu chủ đề")
        return self.db.run("insert into content(topic,material,owner_id,created_at) values(?,?,?,?)",
                           topic.strip(), material.strip(), owner, now())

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

    def log(self, message, content_id=None, level="info"):
        self.db.run("insert into event(at,level,content_id,message,actor) values(?,?,?,?,?)",
                    now(), level, content_id, message[:600], ACTOR.get())
        self.db.run("delete from event where id <= (select max(id) from event) - 2000")

    def add_ideas(self, text, material="", owner=None):
        """Mỗi dòng là một ý tưởng."""
        topics = [line.strip() for line in text.splitlines() if line.strip()]
        if not topics:
            raise Rejected("thiếu chủ đề")
        if len(topics) > 100 or any(len(t) > 300 for t in topics) or len(material) > 20000:
            raise Rejected("tối đa 100 ý tưởng, mỗi dòng 300 ký tự, tư liệu 20000 ký tự")
        return [self.add_idea(t, material, owner) for t in topics]

    def update_idea(self, content_id, topic, material):
        if not topic.strip() or len(topic) > 300 or len(material) > 20000:
            raise Rejected("chủ đề trống hoặc nội dung quá dài")
        if not self.db.run("update content set topic=?, material=? where id=? and status in ('idea','failed')",
                           topic.strip(), material.strip(), content_id):
            raise Rejected("chỉ sửa được ý tưởng chưa viết hoặc đang lỗi")

    def delete_content(self, content_id):
        content = self.get(content_id)
        with self.db.tx() as c:
            c.execute("begin immediate")
            if c.execute("select 1 from take where content_id=? and status in ('sending','running')", (content_id,)).fetchone():
                raise Rejected("video đang được khớp miệng, đợi xong rồi xóa")
            if c.execute("select 1 from job where content_id=?", (content_id,)).fetchone():
                raise Rejected("nội dung đã có bài đăng, không xóa được")
            if not c.execute("delete from content where id=? and status in ('idea','review','rejected','failed')",
                             (content_id,)).rowcount:
                raise Rejected("nội dung đang được xử lý, thử lại sau")
        if content["video"]:
            self.drop_media(content["video"])
        self.takes.purge(content_id)
        self.log(f"Xóa nội dung #{content_id}: {content['topic']}")

    def drop_media(self, name):
        (self.cfg.data / "media" / name).unlink(missing_ok=True)
        video.thumb_path(self.cfg, name).unlink(missing_ok=True)

    def rename(self, content_id, title):
        title = " ".join(title.split())
        if len(title) > MAX_TITLE:
            raise Rejected(f"tên video tối đa {MAX_TITLE} ký tự")
        self.db.update("content", content_id, title=title or None)

    def clip_seconds(self, name):
        """Độ dài thật của một file video; 0 nếu không đọc được. File không bao giờ bị ghi đè nên nhớ được."""
        if name not in self.lengths:
            try:
                self.lengths[name] = float(video.probe(self.cfg, self.cfg.data / "media" / name)["format"]["duration"])
            except (RuntimeError, OSError, KeyError, ValueError):
                return 0
        return self.lengths[name]

    def read_aloud(self, text, voice_id, prefix):
        """Đọc thành MP3 trong thư mục media. Trả về (tên file, số giây)."""
        name = f"{prefix}-{secrets.token_urlsafe(16)}.mp3"
        target = self.cfg.data / "media" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            video.tts(self.cfg, text, target, voice_id)
            return name, float(video.probe(self.cfg, target)["format"]["duration"])
        except (ApiError, RuntimeError, KeyError, ValueError) as exc:
            target.unlink(missing_ok=True)
            self.log(f"Không tạo được giọng đọc: {exc}", level="error")
            raise Rejected("không tạo được giọng đọc, xem chi tiết ở Nhật ký") from None

    def claim_many(self, ids):
        """Giữ chỗ nhiều ý tưởng cho đến khi hết hạn mức ngày. Trả về (các mã đã giữ, lý do dừng)."""
        claimed, reason = [], ""
        for content_id in ids:
            try:
                self.claim_for_writing(content_id)
            except Rejected as exc:
                reason = str(exc)
                if self.get(content_id)["status"] == "idea":  # hết hạn mức hoặc thiếu khóa: dừng hẳn
                    break
                continue
            claimed.append(content_id)
        if not claimed:
            raise Rejected(reason or "không có ý tưởng nào đang chờ viết")
        return claimed, reason

    def write_many(self, ids):
        """Viết lần lượt. AI lỗi (sai khóa, hết tiền, quá tải) thì dừng và trả các ý tưởng còn lại về hàng chờ."""
        for done, content_id in enumerate(ids):
            rest = ids[done:]
            marks = ",".join("?" * len(rest))
            # Gia hạn chỗ đã giữ, để lượt chạy định kỳ không lấy lại và viết trùng.
            self.db.run(f"update content set scripted_at=? where status='scripting' and id in ({marks})", now(), *rest)
            if self.write(content_id) is False:
                self.db.run(f"update content set status='idea', scripted_at=null where status='scripting' and id in ({marks})", *rest)
                return

    def claim_for_writing(self, content_id):
        """Giữ chỗ một ý tưởng cụ thể (bấm tay), vẫn trong trần chi phí ngày."""
        if not self.cfg.ai_key:
            raise Rejected("chưa nhập khóa Claude API trong Cấu hình")
        if not settings.ready(self.cfg, "tts"):
            raise Rejected("chưa chọn giọng đọc: vào Cấu hình, mục Giọng đọc")
        with self.db.tx() as c:
            c.execute("begin immediate")
            used = c.execute("select count(*) from content where scripted_at>?", (now() - DAY,)).fetchone()[0]
            if used >= self.cfg.max_scripts:
                raise Rejected(f"đã đạt {self.cfg.max_scripts} kịch bản trong 24 giờ (đổi trong Cấu hình)")
            if not c.execute("update content set status='scripting', scripted_at=?, error=null "
                             "where id=? and status='idea'", (now(), content_id)).rowcount:
                raise Rejected("ý tưởng này đang được xử lý hoặc đã viết")

    def auto_claim(self):
        """n8n gọi định kỳ. Trả về id đã giữ chỗ hoặc None."""
        if self.cfg.auto_generate != "on" or not self.cfg.ai_key or not settings.ready(self.cfg, "tts"):
            return None
        return self.next_idea().get("id")

    def write(self, content_id):
        """Gọi AI rồi dựng video. Chạy trong luồng nền. Trả về False nếu gọi AI lỗi."""
        content = self.get(content_id)
        if content["status"] != "scripting":
            return
        try:
            response = ai.write_script(self.cfg, content["topic"], content["material"])
            self.save_script(content_id, response)
        except ApiError as exc:
            if exc.transient:  # giữ lại ý tưởng để lần sau viết
                self.db.update("content", content_id, status="idea", scripted_at=None, error=str(exc)[:1000])
                self.log(f"AI lỗi tạm thời: {exc}", content_id, "error")
            else:
                self.fail_content(content_id, str(exc))
            return False
        except Rejected as exc:
            if self.get(content_id)["status"] == "scripting":
                self.fail_content(content_id, str(exc))
            return
        self.render(content_id)

    def retry_content(self, content_id):
        """failed -> dựng lại nếu đã có kịch bản, ngược lại quay về ý tưởng."""
        content = self.get(content_id)
        if content["script"] and "muse" in json.loads(content["script"]):
            return self.muse_retry(content_id)
        has_scenes = bool(content["script"]) and "scenes" in json.loads(content["script"])
        if content["script"] and not has_scenes:
            raise Rejected("video nhập sẵn bị lỗi: hãy tải file lên lại")
        status = "rendering" if has_scenes else "idea"
        if not self.db.run("update content set status=?, error=null where id=? and status='failed'",
                           status, content_id):
            raise Rejected("chỉ thử lại được nội dung đang lỗi")
        return status

    def edit_script(self, content_id, voiceovers):
        content = self.get(content_id)
        script = json.loads(content["script"]) if content["script"] else {}
        if "scenes" not in script:
            raise Rejected("nội dung này không có lời đọc để sửa")
        lines = [v.strip() for v in voiceovers if v.strip()]
        if not lines or len(lines) > 20 or sum(map(len, lines)) > 1800:
            raise Rejected("cần 1-20 cảnh, tổng lời đọc tối đa 1800 ký tự")
        script["scenes"] = [{"voiceover": v} for v in lines]
        if not self.db.run("update content set script=?, status='rendering', error=null "
                           "where id=? and status in ('review','failed','rejected')",
                           json.dumps(script, ensure_ascii=False), content_id):
            raise Rejected("chỉ sửa được khi đang chờ duyệt, bị từ chối hoặc lỗi")
        self.log("Sửa lời đọc, dựng lại", content_id)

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
            if content["video"]:
                self.drop_media(content["video"])
            self.announce(content_id)

    def announce(self, content_id):
        self.log("Video chờ duyệt", content_id)
        notify(self.cfg, f"Video #{content_id} chờ duyệt: {self.cfg.public_url}/portal/video/{content_id}")

    def recover(self):
        """Gọi lúc khởi động: việc viết kịch bản dở quay về hàng chờ."""
        self.db.run("update content set status='idea', scripted_at=null where status='scripting'")
        self.db.run("delete from content where status='rendering_import'")
        # Dừng đúng lúc đang gửi lệnh tính tiền: không biết MUSE đã nhận chưa, không được gửi lại.
        self.db.run("update content set status='failed', error=? where status='muse_sending'",
                    "Dừng giữa chừng khi gửi lệnh MUSE. Kiểm tra dev.meta.ai trước khi tạo lại")
        self.trial.recover()
        self.takes.recover()
        self.projects.recover()

    def pending_renders(self):
        return [r["id"] for r in self.db.all("select id from content where status='rendering'")]

    def import_video(self, filename, caption, ai_generated=False, owner=None):
        """Đưa video đã dựng sẵn (trong DATA_DIR/inbox) vào hàng chờ duyệt."""
        inbox = (self.cfg.data / "inbox").resolve()
        source = (inbox / filename).resolve()
        if source.parent != inbox or not source.is_file():
            raise Rejected("không tìm thấy file trong thư mục inbox")
        if error := caption_errors(caption):
            raise Rejected(error)
        content_id = self.db.run(
            "insert into content(topic,status,ai_generated,script,owner_id,created_at) values(?,?,?,?,?,?)",
            filename, "rendering_import", int(bool(ai_generated)),
            json.dumps({"captions": {p: caption for p in ADAPTERS}}, ensure_ascii=False), owner, now())
        try:
            name = video.publish_file(self.cfg, source, content_id)
        except Exception as exc:
            self.db.run("delete from content where id=?", content_id)
            self.log(f"Từ chối file {filename}: {exc}", level="error")
            raise Rejected(str(exc)) from None
        self.db.update("content", content_id, video=name, status="review")
        self.announce(content_id)
        return content_id

    # --- video MUSE (tính tiền theo giây) ---

    def muse_create(self, prompt, seconds, caption, owner=None, title="", sound=0):
        """sound: mã file giọng ElevenLabs để nhân vật nói theo; 0 là tiếng gốc của MUSE."""
        prompt, caption = prompt.strip(), caption.strip()
        if not prompt or len(prompt) > 4000:
            raise Rejected("mô tả video cần 1-4000 ký tự")
        if not str(seconds).isdigit() or not muse.MIN_SECONDS <= int(seconds) <= muse.MAX_SECONDS:
            raise Rejected(f"độ dài từ {muse.MIN_SECONDS} đến {muse.MAX_SECONDS} giây")
        if caption and (error := caption_errors(caption)):  # để trống được, khi duyệt mới bắt buộc
            raise Rejected(error)
        title = " ".join(title.split())
        if len(title) > MAX_TITLE:
            raise Rejected(f"tên video tối đa {MAX_TITLE} ký tự")
        made = {"seconds": int(seconds)}
        if sound:
            voice = self.takes.sound(sound, owner)
            need = trial.muse_seconds(voice["seconds"])
            if need > muse.MAX_SECONDS:
                raise Rejected(f"giọng dài {voice['seconds']:.0f} giây, cần dưới 29 giây: rút ngắn lời thoại")
            if int(seconds) < need:
                raise Rejected(f"giọng dài {voice['seconds']:.1f} giây, video cần ít nhất {need} giây")
            made |= {"sound": voice["id"], "line": voice["text"], "voice": voice["voice"]}
        script = {"muse": made, "captions": {p: caption for p in ADAPTERS}}
        with self.db.tx() as c:
            c.execute("begin immediate")
            self.muse_quota(c)
            content_id = c.execute(
                "insert into content(title,topic,material,script,status,owner_id,created_at) values(?,?,?,?,'muse_wait',?,?)",
                (title or None, prompt.splitlines()[0][:200], prompt, json.dumps(script, ensure_ascii=False), owner, now())).lastrowid
            c.execute("insert into muse(content_id,sent_at) values(?,?)", (content_id, now()))
            if sound:
                c.execute("update take set content_id=? where id=? and content_id is null", (content_id, sound))
        self.log(f"Đặt video MUSE {seconds}s", content_id)
        return content_id

    def suggest_caption(self, prompt):
        """Nhờ Claude viết caption từ mô tả cảnh quay. Chỉ trả chữ về cho người dùng sửa, không lưu và không đăng."""
        prompt = prompt.strip()
        if not prompt or len(prompt) > 4000:
            raise Rejected("nhập Mô tả cảnh quay trước, tối đa 4000 ký tự")
        if not self.cfg.ai_key:
            raise Rejected("chưa nhập khóa Claude trong Cấu hình")
        with self.db.tx() as c:
            c.execute("begin immediate")
            used = c.execute("select count(*) from event where message=? and at>?", (SUGGESTED, now() - DAY)).fetchone()[0]
            if used >= MAX_SUGGESTIONS:
                raise Rejected(f"đã gợi ý {MAX_SUGGESTIONS} caption trong 24 giờ")
            c.execute("insert into event(at,level,message,actor) values(?,'info',?,?)", (now(), SUGGESTED, ACTOR.get()))
        try:
            caption = json.loads(answer(ai.write_caption(self.cfg, prompt)))["caption"].strip()
        except ApiError as exc:
            self.log(f"AI gợi ý caption lỗi: {exc}", level="error")
            raise Rejected(explain(str(exc)).text) from None
        except (TypeError, KeyError, ValueError, AttributeError):
            raise Rejected("AI trả lời sai định dạng, hãy bấm lại") from None
        if error := caption_errors(caption):
            raise Rejected(f"gợi ý của AI không dùng được ({error}), hãy bấm lại")
        return caption

    def muse_quota(self, c):
        if not self.cfg.muse_key:
            raise Rejected("chưa nhập khóa MUSE trong Cấu hình")
        used = c.execute("select count(*) from muse where sent_at>?", (now() - DAY,)).fetchone()[0]
        if used >= self.cfg.muse_max:
            raise Rejected(f"đã đạt {self.cfg.muse_max} video MUSE trong 24 giờ (đổi trong Cấu hình)")

    def muse_retry(self, content_id):
        """Đã có mã video còn dùng được thì chỉ hỏi lại (miễn phí), không thì đặt mới (tính phí)."""
        with self.db.tx() as c:
            c.execute("begin immediate")
            if not c.execute("select 1 from content where id=? and status='failed'", (content_id,)).fetchone():
                raise Rejected("chỉ thử lại được nội dung đang lỗi")
            row = c.execute("select * from muse where content_id=? order by id desc limit 1", (content_id,)).fetchone()
            if row and row["video_id"] and not row["dead"]:
                status = "muse_running"
                c.execute("update muse set watch_at=? where id=?", (now(), row["id"]))
            else:
                status = "muse_wait"
                self.muse_quota(c)
                c.execute("insert into muse(content_id,sent_at) values(?,?)", (content_id, now()))
            c.execute("update content set status=?, error=null where id=?", (status, content_id))
        return status

    def muse_submit(self, content_id):
        """Gửi lệnh tạo đúng một lần."""
        if not self.db.run("update content set status='muse_sending' where id=? and status='muse_wait'", content_id):
            return
        content = self.get(content_id)
        row = self.db.one("select * from muse where content_id=? order by id desc limit 1", content_id)
        order, prompt, sound = json.loads(content["script"])["muse"], content["material"], ""
        if order.get("sound"):
            try:
                sound = self.takes.url(self.takes.sound(order["sound"], content["owner_id"])["file"])
            except Rejected as exc:  # chưa gửi gì nên chưa mất tiền
                self.db.run("delete from muse where id=?", row["id"])
                return self.fail_content(content_id, str(exc))
            prompt = muse.speaking(prompt, order["line"])
        try:
            video_id = muse.create(self.cfg, prompt, order["seconds"], sound)
        except Exception as exc:
            if re.search(r"-> 4\d\d", str(exc)):  # bị từ chối rõ ràng: không mất tiền, không tính hạn mức
                self.db.run("delete from muse where id=?", row["id"])
                self.fail_content(content_id, f"MUSE từ chối: {exc}")
            else:
                self.fail_content(content_id, "Không rõ MUSE đã nhận lệnh chưa. Kiểm tra dev.meta.ai "
                                  f"trước khi tạo lại, kẻo tính tiền hai lần. ({exc})")
            return
        self.db.update("muse", row["id"], video_id=video_id, watch_at=now())
        self.db.update("content", content_id, status="muse_running", error=None)

    def muse_tick(self):
        """n8n gọi định kỳ: gửi lệnh còn chờ, lấy video đã xong."""
        if not self.muse_lock.acquire(blocking=False):
            return {"busy": True}
        try:
            self.db.run("insert or replace into kv(key,value) values('last_muse_tick',?)", str(now()))
            for row in self.db.all("select id from content where status='muse_wait' order by id"):
                self.muse_submit(row["id"])
            running = [r["id"] for r in self.db.all("select id from content where status='muse_running' order by id")]
            jobs = [{"id": i, "status": self.muse_check(i)} for i in running]
            self.trial.tick()
            self.takes.tick()
            return {"jobs": jobs}
        finally:
            self.muse_lock.release()

    def muse_check(self, content_id):
        row = self.db.one("select * from muse where content_id=? order by id desc limit 1", content_id)
        late = now() - row["watch_at"]

        def dead(message):
            self.db.update("muse", row["id"], dead=1)
            self.fail_content(content_id, message)
            return "failed"

        def wait(message, limit):
            if late > limit:
                self.fail_content(content_id, f"Quá thời gian chờ MUSE. Bấm Kiểm tra lại. {message}")
                return "failed"
            self.db.update("content", content_id, error=message[:1000] or None)
            return "running"

        try:
            res = muse.status(self.cfg, row["video_id"])
            state = res.get("status")
            if state == "failed":
                error = res.get("error") or {}
                return dead(f"MUSE tạo video lỗi: {error.get('code')} {error.get('message', '')}")
            if state != "completed":
                return wait("", 3600)
            inbox = self.cfg.data / "inbox"
            inbox.mkdir(parents=True, exist_ok=True)
            temp = inbox / f"muse-{content_id}.mp4"
            try:
                muse.download(self.cfg, row["video_id"], temp)
                try:
                    name = video.publish_file(self.cfg, temp, content_id)
                except RuntimeError as exc:
                    return dead(str(exc))
            finally:
                temp.unlink(missing_ok=True)
        except ApiError as exc:
            if "-> 404" in str(exc):
                return dead("MUSE không còn video này (chỉ giữ 30 ngày)")
            return wait(str(exc), 86400)
        self.db.update("content", content_id, video=name, status="review", error=None)
        self.announce(content_id)
        return "review"

    def get(self, content_id):
        row = self.db.one("select * from content where id=?", content_id)
        if not row:
            raise Rejected("không tìm thấy nội dung")
        return row

    def fail_content(self, content_id, error):
        self.db.update("content", content_id, status="failed", error=error[:1000])
        self.log(f"Lỗi: {error}", content_id, "error")
        notify(self.cfg, f"Nội dung #{content_id} lỗi: {error[:500]}")

    # --- duyệt ---

    def approve(self, content_id, captions, scheduled_at, seen=None):
        """captions: {nền tảng: caption} cho các nền tảng được chọn. seen: file video người duyệt đã xem."""
        self.check_captions(captions)
        with self.db.tx() as c:
            c.execute("begin immediate")
            current = c.execute("select video from content where id=?", (content_id,)).fetchone()
            if seen and current and current["video"] != seen:
                raise Rejected("video vừa được dựng lại, hãy xem bản mới rồi duyệt")
            changed = c.execute("update content set status='approved' where id=? and status='review'",
                                (content_id,)).rowcount
            if not changed:
                raise Rejected("nội dung không ở trạng thái chờ duyệt")
            c.executemany(
                "insert into job(content_id,platform,caption,scheduled_at) values(?,?,?,?)",
                [(content_id, p, text, scheduled_at) for p, text in captions.items()])
        self.wake.set()
        self.log("Duyệt: " + ", ".join(captions), content_id)

    def reject(self, content_id, reason=""):
        reason = reason.strip()
        if len(reason) > 500:
            raise Rejected("lý do từ chối tối đa 500 ký tự")
        if not self.db.run("update content set status='rejected', error=? where id=? and status='review'",
                           f"Bị từ chối: {reason}" if reason else None, content_id):
            raise Rejected("nội dung không ở trạng thái chờ duyệt")
        self.log("Từ chối" + (f": {reason}" if reason else ""), content_id)

    def restore_rejected(self, content_id):
        if not self.db.run("update content set status='review', error=null where id=? and status='rejected' "
                           "and video is not null", content_id):
            raise Rejected("chỉ khôi phục được video đã từ chối")
        self.log("Khôi phục video đã từ chối", content_id)

    def add_platforms(self, content_id, captions, scheduled_at):
        """Đăng thêm nền tảng cho nội dung đã duyệt."""
        self.check_captions(captions)
        with self.db.tx() as c:
            c.execute("begin immediate")
            if not c.execute("select 1 from content where id=? and status='approved'", (content_id,)).fetchone():
                raise Rejected("nội dung không ở trạng thái đã duyệt")
            used = {r[0] for r in c.execute("select platform from job where content_id=?", (content_id,))}
            if used & set(captions):
                raise Rejected("nền tảng này đã có bài đăng")
            c.executemany("insert into job(content_id,platform,caption,scheduled_at) values(?,?,?,?)",
                          [(content_id, p, text, scheduled_at) for p, text in captions.items()])
        self.wake.set()
        self.log("Đăng thêm: " + ", ".join(captions), content_id)

    def check_captions(self, captions):
        if not captions:
            raise Rejected("chưa chọn nền tảng")
        enabled = self.cfg.enabled_platforms()
        for platform, caption in captions.items():
            if platform not in enabled:
                raise Rejected(f"{platform} chưa cấu hình")
            if error := caption_errors(caption):
                raise Rejected(f"{platform}: {error}")

    # --- quản lý bài đăng ---

    def set_caption(self, job_id, caption):
        if error := caption_errors(caption):
            raise Rejected(error)
        # Bài lỗi cũng sửa được: Đăng lại sẽ tải lên từ đầu với caption mới.
        if not self.db.run("update job set caption=? where id=? and locked_until<=? and (status='failed' "
                           "or status='queued' and publish_sent=0 and platform_ref is null)", caption, job_id, now()):
            raise Rejected("bài đã gửi lên nền tảng, không sửa caption được")

    def confirm_inbox(self, job_id):
        job = self.db.one("select * from job where id=?", job_id)
        if not job or not self.db.run("update job set status='published' where id=? and status='inbox'", job_id):
            raise Rejected("bài này không nằm trong hộp nháp")
        self.log(f"{job['platform']}: người dùng xác nhận đã đăng", job["content_id"])

    def job_action(self, job_id, action, when=None):
        job = self.db.one("select * from job where id=?", job_id)
        if not job:
            raise Rejected("không tìm thấy bài đăng")
        idle = "publish_sent=0 and locked_until<=?"
        if action == "cancel":
            done = self.db.run(f"update job set status='cancelled' where id=? and status='queued' and {idle}",
                               job_id, now())
        elif action in ("reschedule", "now"):
            when = now() if action == "now" else when
            if when is None:
                raise Rejected("chưa chọn giờ")
            done = self.db.run("update job set scheduled_at=?, next_at=0, error=null where id=? "
                               f"and status='queued' and {idle}", when, job_id, now())
        elif action == "restore":
            when = job["scheduled_at"] if when is None else when
            if job["status"] == "cancelled" and when < now() - 60:  # không để khôi phục biến thành đăng ngay
                raise Rejected("giờ đăng cũ đã qua, hãy chọn giờ mới")
            done = self.db.run("update job set status='queued', scheduled_at=?, next_at=0, attempts=0, error=null "
                               "where id=? and status='cancelled'", when, job_id)
        else:
            raise Rejected("thao tác không hợp lệ")
        if not done:
            raise Rejected("bài đang được xử lý hoặc đã đăng, không thao tác được")
        self.wake.set()
        self.log(f"{job['platform']}: {action}", job["content_id"])

    def back_to_review(self, content_id):
        with self.db.tx() as c:
            c.execute("begin immediate")
            blocked = c.execute("select 1 from job where content_id=? and (status not in ('cancelled','failed') "
                                "or publish_sent=1)", (content_id,)).fetchone()
            if blocked:
                raise Rejected("còn bài đang chờ hoặc đã đăng; hủy các bài đang chờ trước")
            if not c.execute("update content set status='review' where id=? and status='approved'",
                             (content_id,)).rowcount:
                raise Rejected("nội dung không ở trạng thái đã duyệt")
            c.execute("delete from job where content_id=?", (content_id,))
        self.log("Đưa về chờ duyệt", content_id)

    # --- file tải lên ---

    def add_asset(self, name, source):
        """source: file tạm đã nhận đủ. Chỉ giữ ảnh/video mà FFmpeg đọc được."""
        clean = re.sub(r"[^\w.-]+", "-", name).strip(".-")[-60:]
        suffix = ("." + clean.rsplit(".", 1)[-1].lower()) if "." in clean else ""
        if suffix not in video.IMAGES | video.CLIPS:
            raise Rejected("chỉ nhận jpg, png, webp, mp4, mov, webm")
        try:
            info = video.probe(self.cfg, source)
            assert any(s.get("codec_type") == "video" and s.get("width", 0) > 0 for s in info["streams"])
            # ffprobe đoán theo đuôi file: phải giải mã được thật một khung hình.
            video.run([self.cfg.ffmpeg, "-v", "error", "-xerror", "-i", str(source), "-frames:v", "1",
                       "-f", "null", "-"])
        except (RuntimeError, AssertionError, KeyError, ValueError):
            raise Rejected("file không phải ảnh hoặc video hợp lệ") from None
        folder = self.cfg.data / "assets"
        folder.mkdir(parents=True, exist_ok=True)
        if (folder / clean).exists():
            clean = f"{int(now() * 1000)}-{clean}"
        os.replace(source, folder / clean)
        self.log(f"Tải ảnh nền: {clean}")
        return clean

    def delete_asset(self, name):
        target = next((p for p in video.assets(self.cfg) if p.name == name), None)
        if not target:
            raise Rejected("không tìm thấy file")
        target.unlink()
        video.thumb_path(self.cfg, "a-" + name).unlink(missing_ok=True)
        self.log(f"Xóa ảnh nền: {name}")

    def own_voice(self, voice_id, owner="", name=""):
        """Mã giọng dùng được để đọc; giọng thư viện được thêm vào tài khoản trước."""
        if not self.cfg.tts_key:
            raise Rejected("chưa nhập ElevenLabs API key")
        if not voices.ID.fullmatch(voice_id) or (owner and not voices.ID.fullmatch(owner)):
            raise Rejected("giọng không hợp lệ")
        if voice_id in voices.PAID and voices.plan(self.cfg) == "free":
            raise Rejected("giọng này cần gói ElevenLabs trả phí, tài khoản đang dùng gói miễn phí")
        if owner:
            try:
                voice_id = voices.add(self.cfg, owner, voice_id, name)
            except (ApiError, KeyError) as exc:
                self.log(f"Không thêm được giọng: {exc}", level="error")
                raise Rejected("ElevenLabs không cho thêm giọng này (giọng thư viện thường cần gói trả phí). "
                               f"Chi tiết ở Nhật ký") from None
        return voice_id

    def choose_voice(self, voice_id, owner="", name="", preview=""):
        """Chọn giọng đọc cho video mới."""
        voice_id = self.own_voice(voice_id, owner, name)
        if settings.save(self, {"TTS_VOICE_ID": voice_id}):
            raise Rejected("mã giọng không đúng định dạng")
        if name:
            voices.remember(self.db, voice_id, name[:90], voices.safe_url(self.cfg, preview))
        self.log(f"Chọn giọng đọc: {name or voice_id}")

    def resolve(self, job_id, action, when=None):
        """Người quyết định cho job needs_check hoặc failed. when: giờ đăng lại, None là ngay."""
        job = self.db.one("select * from job where id=?", job_id)
        open_job = "where id=? and status in ('needs_check','failed')"  # bấm hai lần thì lần sau không có tác dụng
        if action == "published":
            done = self.db.run(f"update job set status='published', done_at=?, error=null {open_job}", now(), job_id)
        elif action == "retry":
            done = self.db.run("update job set status='queued', platform_ref=null, publish_sent=0, scheduled_at=?, attempts=0, "
                               f"next_at=0, started_at=null, error=null {open_job}", when or now(), job_id)
        else:
            raise Rejected("thao tác không hợp lệ")
        if not job or not done:
            raise Rejected("job không cần xử lý")
        if action == "retry":
            self.wake.set()
        self.log(f"{job['platform']}: người dùng chọn {action}", job["content_id"])

    def retry_failed(self, job_ids):
        """Đăng lại nhiều bài một lúc. Chỉ nhận bài lỗi rõ ràng; bài cần kiểm tra phải xem từng bài."""
        done = 0
        for job_id in job_ids:
            if self.db.one("select 1 from job where id=? and status='failed'", job_id):
                try:
                    self.resolve(job_id, "retry")
                    done += 1
                except Rejected:  # người khác vừa xử lý
                    pass
        if not done:
            raise Rejected("không còn bài nào cần đăng lại")
        return done

    # --- đăng ---

    def clock(self, every=10, stop=None):
        """Bộ hẹn giờ trong ứng dụng: bài đến giờ hoặc được lệnh đăng ngay là đăng, không đợi n8n."""
        while not (stop and stop.is_set()):
            self.wake.wait(every)
            self.wake.clear()
            try:
                self.tick(n8n=False)
            except Exception as exc:  # bộ hẹn giờ không được chết
                print("Bộ hẹn giờ lỗi:", type(exc).__name__, exc, flush=True)
                time.sleep(1)

    def tick(self, n8n=True):
        """Đẩy mọi job đến hạn đi một bước."""
        if n8n:  # Trang tổng quan dùng mốc này để biết n8n còn gọi đều.
            self.db.run("insert or replace into kv(key,value) values('last_tick',?)", str(now()))
        if not self.tick_lock.acquire(blocking=False):
            return {"busy": True}
        try:
            t = now()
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
        if platform not in self.cfg.enabled_platforms() and not job["publish_sent"]:
            # Giữ bài lại thay vì để lỗi; có cấu hình lại là tự đăng tiếp.
            return {"next_at": now() + 600, "error": f"{platform} chưa cấu hình, bài đang được giữ"}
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
        if status in ("published", "inbox", "failed", "needs_check"):
            self.log(f"{job['platform']}: {status} {changes.get('error') or ''}", job["content_id"],
                     "error" if status in ("failed", "needs_check") else "info")
        if status == "published":
            notify(self.cfg, f"{head}: đã đăng")
        elif status == "inbox":
            content = self.get(job["content_id"])
            label = "Bật nhãn nội dung AI. " if content["ai_generated"] else ""
            notify(self.cfg, f"{head}: đã vào hộp thư TikTok. Mở app, {label}dán caption dưới đây rồi đăng:\n\n"
                             f"{job['caption']}")
        elif status in ("failed", "needs_check"):
            notify(self.cfg, f"{head}: {status} - {changes.get('error', '')[:500]}\n"
                             f"{self.cfg.public_url}/portal/video/{job['content_id']}")
