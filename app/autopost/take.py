"""Giọng ElevenLabs và các bản khớp miệng của video thật.

Một dòng trong bảng take là một file giọng ('voice'), bản gốc của video ('original') hoặc một bản khớp miệng ('lipsync').
Chỉ thêm dòng, không ghi đè: bản gốc luôn còn để quay lại.
"""
import json
import re

from . import lipsync, muse, trial, video, voices
from .core import ApiError, Rejected, now

MAX_PER_DAY = 10     # số lệnh khớp miệng tính phí trong 24 giờ
MAX_VOICES = 30      # số lần đọc trong 24 giờ, mỗi lần tốn credit ElevenLabs
MAX_TEXT = 500
MAX_CLIP = 40        # giá 0,20 USD chỉ áp dụng đến 40 giây
NAME = "khớp miệng LatentSync"


class Takes:
    def __init__(self, service):
        self.service, self.cfg, self.db = service, service.cfg, service.db

    def get(self, take_id, *kinds):
        row = self.db.one("select * from take where id=? and status!='deleted'", take_id)
        if not row or kinds and row["kind"] not in kinds:
            raise Rejected("không tìm thấy bản này")
        return row

    # --- giọng đọc ---

    def chosen(self, owner):
        """Giọng người này chọn lần trước, chưa chọn thì theo Cấu hình."""
        row = self.db.one("select value from kv where key=?", f"take_voice_{owner}")
        return json.loads(row["value"]) if row else voices.current(self.cfg, self.db, fetch=False)

    def choose(self, owner, voice_id, library_owner="", name="", preview=""):
        voice_id = self.service.own_voice(voice_id, library_owner, name)
        self.db.run("insert or replace into kv(key,value) values(?,?)", f"take_voice_{owner}", json.dumps(
            {"id": voice_id, "name": name[:90], "preview": voices.safe_url(self.cfg, preview)}, ensure_ascii=False))

    def voice(self, text, owner, chosen=None, scene=None):
        """Đọc lời thoại thành MP3 để nghe trước khi gửi lệnh tính phí. chosen, scene: giọng nhân vật và cảnh trong dự án."""
        text = " ".join(text.split())
        if not text or len(text) > MAX_TEXT:
            raise Rejected(f"lời thoại cần 1-{MAX_TEXT} ký tự")
        if not self.cfg.tts_key:
            raise Rejected("chưa nhập ElevenLabs API key trong Cấu hình")
        chosen = chosen or self.chosen(owner)
        if not chosen:
            raise Rejected("chưa chọn giọng đọc")
        if self.db.one("select count(*) n from take where kind='voice' and created_at>?", now() - 86400)["n"] >= MAX_VOICES:
            raise Rejected(f"đã tạo {MAX_VOICES} file giọng trong 24 giờ")
        name, seconds = self.service.read_aloud(text, chosen["id"], "voice")
        return self.get(self.db.run(
            "insert into take(kind,owner_id,text,voice,file,seconds,scene_id,status,created_at) values('voice',?,?,?,?,?,?,'done',?)",
            owner, text, chosen["name"] or f"Mã {chosen['id']}", name, seconds, scene, now()))

    def sound(self, take_id, owner):
        """File giọng của chính người này, còn trên máy chủ và dịch vụ ngoài tải được."""
        row = self.get(take_id, "voice")
        if row["owner_id"] != owner or not (self.cfg.data / "media" / row["file"]).is_file():
            raise Rejected("không tìm thấy file giọng, hãy tạo lại")
        if not self.cfg.public_url.startswith("https://"):  # dịch vụ không tải được file thì vẫn có thể tính phí
            raise Rejected("PUBLIC_URL chưa phải địa chỉ https, dịch vụ ngoài không tải được file giọng")
        return row

    def url(self, file):
        return f"{self.cfg.public_url}/media/{file}"

    # --- khớp miệng ---

    def versions(self, content_id):
        return self.db.all("select t.*, v.voice voice_name, v.text line from take t left join take v on v.id=t.sound_id "
                           "where t.content_id=? and t.kind!='voice' and t.status!='deleted' order by t.id", content_id)

    def source(self, content):
        """Luôn sửa từ bản gốc, không sửa chồng lên bản đã khớp."""
        row = self.db.one("select file from take where content_id=? and kind='original' and status='done'", content["id"])
        return row["file"] if row else content["video"]

    def order(self, content_id, sound_id, owner):
        """Giữ chỗ một bản khớp miệng, chưa gọi dịch vụ. Trả về mã; gọi submit ở luồng nền."""
        content = self.service.get(content_id)
        if not self.cfg.fal_key:
            raise Rejected("chưa nhập khóa fal.ai trong Cấu hình")
        if "scenes" in json.loads(content["script"] or "{}"):
            raise Rejected("video dựng từ ý tưởng không có nhân vật để khớp miệng")
        sound = self.sound(sound_id, owner)
        clip = self.source(content)
        length = self.service.clip_seconds(clip) if clip else 0
        if not length:
            raise Rejected("không đọc được video gốc")
        if length > MAX_CLIP:
            raise Rejected(f"video dài {length:.0f} giây, chỉ khớp miệng được video đến {MAX_CLIP} giây")
        if sound["seconds"] > length:
            raise Rejected("giọng dài hơn video, hãy rút ngắn lời thoại")
        with self.db.tx() as c:
            c.execute("begin immediate")
            if not c.execute("select 1 from content where id=? and status='review'", (content_id,)).fetchone():
                raise Rejected("chỉ khớp miệng được video đang chờ duyệt")
            if c.execute("select 1 from take where content_id=? and status in ('sending','running')", (content_id,)).fetchone():
                raise Rejected("video này đang được khớp miệng, đợi xong đã")
            used = c.execute("select count(*) from take where kind='lipsync' and created_at>?", (now() - 86400,)).fetchone()[0]
            if used >= MAX_PER_DAY:
                raise Rejected(f"đã khớp miệng {MAX_PER_DAY} lần trong 24 giờ")
            if not c.execute("select 1 from take where content_id=? and kind='original'", (content_id,)).fetchone():
                c.execute("insert into take(content_id,kind,file,seconds,status,created_at) values(?,'original',?,?,'done',?)",
                          (content_id, clip, length, now()))
            c.execute("update take set content_id=? where id=? and content_id is null", (content_id, sound_id))
            take_id = c.execute(
                "insert into take(content_id,kind,owner_id,sound_id,clip,seconds,cost,status,created_at) values(?,'lipsync',?,?,?,?,?,'sending',?)",
                (content_id, owner, sound_id, clip, length, lipsync.PRICE_PER_CLIP, now())).lastrowid
        self.service.log(f"Khớp miệng, khoảng {lipsync.PRICE_PER_CLIP:.2f} USD", content_id)
        return take_id

    def submit(self, take_id):
        """Gửi lệnh đúng một lần. Dòng đã mang dấu 'sending' từ trước khi gọi."""
        row = self.get(take_id, "lipsync")
        try:
            job = lipsync.submit(self.cfg, self.url(row["clip"]), self.url(self.get(row["sound_id"], "voice")["file"]))
        except Exception as exc:  # luồng nền: mọi lỗi phải đến được người dùng
            clear = re.search(r"-> 4\d\d", str(exc))
            self.fail(row, str(exc) if clear else f"{trial.UNKNOWN.format(NAME)} ({exc})")
            return
        self.db.update("take", take_id, job=json.dumps(job), status="running")

    def fail(self, row, error):
        self.db.update("take", row["id"], status="failed", error=error[:1000])
        self.service.log(f"Khớp miệng lỗi: {error}", row["content_id"], "error")

    def recover(self):
        """Ứng dụng tắt đúng lúc đang gửi: không biết đã nhận chưa, không gửi lại."""
        for row in self.db.all("select * from take where status='sending'"):
            self.fail(row, trial.UNKNOWN.format(NAME))

    def tick(self):
        for row in self.db.all("select * from take where status='running'"):
            late = now() - row["created_at"] > trial.GIVE_UP
            try:
                if self.check(row) == "running" and late:
                    self.fail(row, "Chờ quá một ngày mà chưa có kết quả")
            except Exception as exc:  # không được lan sang video khác
                if late:
                    self.fail(row, f"Chờ quá một ngày. {exc}")
                else:
                    self.db.update("take", row["id"], error=str(exc)[:1000])

    def check(self, row):
        state, link = lipsync.check(self.cfg, json.loads(row["job"]))
        if state == "failed":
            return self.fail(row, f"{NAME} báo lỗi: {link}")
        if state == "running":
            self.db.update("take", row["id"], error=None)
            return state
        temp = self.cfg.data / f"take-{row['id']}.part.mp4"
        try:
            lipsync.download(link, temp)
            try:
                name = video.publish_file(self.cfg, temp, row["content_id"], repair=True)
            except RuntimeError as exc:
                return self.fail(row, str(exc))
        finally:
            temp.unlink(missing_ok=True)
        self.db.update("take", row["id"], status="done", file=name, error=None)
        self.service.log("Có bản khớp miệng mới", row["content_id"])
        return "done"

    def use(self, content_id, take_id):
        """Đổi video chờ duyệt sang một bản khác. Không xóa bản nào."""
        row = self.get(take_id, "original", "lipsync")
        if row["content_id"] != content_id or row["status"] != "done":
            raise Rejected("không tìm thấy bản này")
        if not self.db.run("update content set video=? where id=? and status='review' and exists "
                           "(select 1 from take where id=? and status='done')", row["file"], content_id, take_id):
            raise Rejected("chỉ đổi được bản khi video đang chờ duyệt")
        self.service.log("Dùng " + ("bản gốc" if row["kind"] == "original" else "bản khớp miệng"), content_id)

    def drop(self, content_id, take_id):
        """Xóa file một bản khớp miệng không dùng; bản gốc và bản đang dùng thì không. Giữ dòng để hạn mức vẫn đếm đúng."""
        row = self.get(take_id, "lipsync")
        if row["content_id"] != content_id:
            raise Rejected("không tìm thấy bản này")
        if not self.db.run("update take set status='deleted' where id=? and status='done' and not exists "
                           "(select 1 from content where id=? and video=take.file)", take_id, content_id):
            raise Rejected("bản này đang được dùng, không xóa được")
        self.service.drop_media(row["file"])
        self.service.log("Xóa một bản khớp miệng", content_id)

    def purge(self, content_id):
        """Nội dung đã xóa: xóa file, giữ dòng để hạn mức ngày vẫn đếm đúng."""
        for row in self.db.all("select id,file from take where content_id=?", content_id):
            if row["file"]:
                self.service.drop_media(row["file"])
        self.db.run("update take set status='deleted' where content_id=?", content_id)


def gap_note(clip, voice):
    """Cảnh báo khi clip và giọng lệch nhau khi đưa cho LatentSync."""
    gap = clip - voice
    if gap < -0.05:
        return f"Giọng dài hơn clip {secs(-gap)} giây. Hãy rút ngắn lời thoại hoặc chọn clip dài hơn."
    if gap < 0.5:
        return ""
    return (f"Clip dài hơn giọng {secs(gap)} giây. LatentSync không công bố cách xử lý phần dư: đoạn cuối có thể bị cắt "
            "hoặc còn hình mà không có lời. Xem kỹ đoạn cuối của kết quả.")


def muse_note(seconds, voice):
    """MUSE quay theo giây tròn nên luôn dài hơn giọng một chút."""
    gap = seconds - voice
    return f"Video dài hơn giọng {secs(gap)} giây. MUSE vẫn quay phần dư nhưng không có lời thoại." if gap >= 1 else ""


def secs(value):
    return f"{value:.1f}".replace(".", ",")
