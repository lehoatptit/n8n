"""Thử khớp miệng tiếng Việt trước khi làm nhánh video nhân vật nói.

Một dòng trong bảng trial là một file giọng (kind='voice', cột prompt giữ tên giọng) hoặc một lần thử (kind='muse', 'latentsync').
Tách khỏi content: bản thử không đi vào Chờ duyệt, không dùng hạn mức của video thật.
"""
import json
import math
import re
import secrets
import shutil

from . import lipsync, muse, video, voices
from .core import ApiError, Rejected, now

MAX_PER_DAY = 10      # số lệnh tính phí trong 24 giờ
MAX_VOICES = 30       # số lần đọc thử trong 24 giờ, mỗi lần tốn credit ElevenLabs
MAX_TEXT = 300
GIVE_UP = 86400       # hỏi kết quả tối đa một ngày
NAMES = {"muse": "MUSE tự khớp", "latentsync": "LatentSync"}
UNKNOWN = "Không rõ {} đã nhận lệnh chưa. Kiểm tra trang quản lý của dịch vụ trước khi thử lại, kẻo mất tiền hai lần."


def muse_seconds(voice_seconds):
    """Clip dài hơn giọng ít nhất 0,5 giây."""
    return max(muse.MIN_SECONDS, math.ceil(round(voice_seconds + 0.5, 3)))


def price(kind, voice):
    return lipsync.PRICE_PER_CLIP if kind == "latentsync" else muse_seconds(voice["seconds"]) * muse.PRICE_PER_SECOND


class Trial:
    def __init__(self, service):
        self.service, self.cfg, self.db = service, service.cfg, service.db

    def get(self, trial_id, *kinds):
        row = self.db.one("select * from trial where id=? and status!='deleted'", trial_id)
        if not row or kinds and row["kind"] not in kinds:
            raise Rejected("không tìm thấy bản thử")
        return row

    def rows(self):
        """Bản thử mới nhất trước, kèm tên giọng và file giọng đã dùng."""
        return self.db.all("select t.*, v.prompt voice_name from trial t left join trial v on v.id=t.voice_id "
                           "where t.status!='deleted' and t.kind!='voice' order by t.id desc limit 40")

    def sounds(self):
        return self.db.all("select * from trial where status!='deleted' and kind='voice' order by id desc limit 6")

    def chosen(self):
        """Giọng để đọc thử: giọng chọn riêng ở trang này, chưa chọn thì theo Cấu hình."""
        row = self.db.one("select value from kv where key='trial_voice'")
        return json.loads(row["value"]) if row else voices.current(self.cfg, self.db, fetch=False)

    def choose(self, voice_id, owner="", name="", preview=""):
        """Chỉ đổi giọng đọc thử, không đụng giọng của video đang chạy hằng ngày."""
        voice_id = self.service.own_voice(voice_id, owner, name)
        self.db.run("insert or replace into kv(key,value) values('trial_voice',?)", json.dumps(
            {"id": voice_id, "name": name[:90], "preview": voices.safe_url(self.cfg, preview)}, ensure_ascii=False))

    def voice(self, text):
        """Đọc thử một câu thành MP3."""
        text = " ".join(text.split())
        if not text or len(text) > MAX_TEXT:
            raise Rejected(f"câu đọc thử cần 1-{MAX_TEXT} ký tự")
        if not self.cfg.tts_key:
            raise Rejected("chưa nhập ElevenLabs API key trong Cấu hình")
        chosen = self.chosen()
        if not chosen:
            raise Rejected("chưa chọn giọng đọc")
        if self.db.one("select count(*) n from trial where kind='voice' and created_at>?", now() - 86400)["n"] >= MAX_VOICES:
            raise Rejected(f"đã đọc thử {MAX_VOICES} lần trong 24 giờ")
        name = f"trial-{secrets.token_urlsafe(16)}.mp3"
        target = self.cfg.data / "media" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            video.tts(self.cfg, text, target, chosen["id"])
            seconds = float(video.probe(self.cfg, target)["format"]["duration"])
            if muse_seconds(seconds) > muse.MAX_SECONDS:
                raise Rejected(f"giọng dài {seconds:.0f} giây, cần dưới 29 giây: rút ngắn câu đọc")
            return self.db.run("insert into trial(kind,text,prompt,file,seconds,status,created_at) values('voice',?,?,?,?,'done',?)",
                               text, chosen["name"] or f"Mã {chosen['id']}", name, seconds, now())
        except (ApiError, RuntimeError, KeyError, ValueError) as exc:
            target.unlink(missing_ok=True)
            self.service.log(f"Không tạo được giọng thử: {exc}", level="error")
            raise Rejected("không tạo được giọng đọc, xem chi tiết ở Nhật ký") from None
        except Rejected:
            target.unlink(missing_ok=True)
            raise

    def clips(self):
        """Video MUSE có sẵn để đưa cho LatentSync."""
        found = self.db.all("select id,topic,video,script from content where video is not null order by id desc")
        return [{**c, "seconds": data["muse"]["seconds"]} for c in found if "muse" in (data := json.loads(c["script"] or "{}"))]

    def order(self, kind, voice_id, prompt="", clip_id=0):
        """Giữ chỗ một lần thử, chưa gọi dịch vụ. Trả về mã; gọi submit ở luồng nền."""
        voice, clip = self.get(voice_id, "voice"), None
        if not self.cfg.public_url.startswith("https://"):  # dịch vụ không tải được file thì vẫn có thể tính phí
            raise Rejected("PUBLIC_URL chưa phải địa chỉ https, dịch vụ ngoài không tải được file giọng")
        if kind == "muse":
            prompt = prompt.strip()
            if not self.cfg.muse_key:
                raise Rejected("chưa nhập khóa MUSE trong Cấu hình")
            if not prompt or len(prompt) > 2000:
                raise Rejected("mô tả nhân vật cần 1-2000 ký tự")
        else:
            if not self.cfg.fal_key:
                raise Rejected("chưa nhập khóa fal.ai trong Cấu hình")
            chosen = next((c for c in self.clips() if c["id"] == clip_id), None)
            if not chosen:
                raise Rejected("chưa chọn clip")
            if chosen["seconds"] < voice["seconds"]:
                raise Rejected("clip ngắn hơn file giọng, hãy chọn clip khác")
            clip, prompt = chosen["video"], f"Clip gốc: video #{clip_id}"
        with self.db.tx() as c:
            c.execute("begin immediate")
            if c.execute("select 1 from trial where kind=? and status in ('sending','running')", (kind,)).fetchone():
                raise Rejected(f"{NAMES[kind]} đang chạy một bản thử, đợi xong đã")
            used = c.execute("select count(*) from trial where kind!='voice' and created_at>?", (now() - 86400,)).fetchone()[0]
            if used >= MAX_PER_DAY:
                raise Rejected(f"đã thử {MAX_PER_DAY} lần trong 24 giờ")
            trial_id = c.execute(
                "insert into trial(kind,voice_id,text,clip,prompt,seconds,status,created_at) values(?,?,?,?,?,?,'sending',?)",
                (kind, voice_id, voice["text"], clip, prompt, voice["seconds"], now())).lastrowid
        self.service.log(f"Thử khớp miệng bằng {NAMES[kind]}, khoảng {price(kind, voice):.2f} USD")
        return trial_id

    def submit(self, trial_id):
        """Gửi lệnh đúng một lần. Dòng đã mang dấu 'sending' từ trước khi gọi."""
        row = self.get(trial_id)
        sound = f"{self.cfg.public_url}/media/{self.get(row['voice_id'], 'voice')['file']}"
        try:
            if row["kind"] == "latentsync":
                job = lipsync.submit(self.cfg, f"{self.cfg.public_url}/media/{row['clip']}", sound)
            else:
                prompt = f'{row["prompt"]}\nThe character says in Vietnamese: "{row["text"]}"\n{muse.COPY_AUDIO}'
                job = {"video_id": muse.create(self.cfg, prompt, muse_seconds(row["seconds"]), sound)}
        except Exception as exc:  # luồng nền: mọi lỗi phải đến được người dùng
            clear = re.search(r"-> 4\d\d", str(exc))
            self.fail(row, str(exc) if clear else UNKNOWN.format(NAMES[row["kind"]]) + f" ({exc})")
            return
        self.db.update("trial", trial_id, job=json.dumps(job), status="running")

    def fail(self, row, error):
        self.db.update("trial", row["id"], status="failed", error=error[:1000])
        self.service.log(f"Thử khớp miệng lỗi: {error}", level="error")

    def recover(self):
        """Ứng dụng tắt đúng lúc đang gửi: không biết đã nhận chưa, không gửi lại."""
        for row in self.db.all("select * from trial where status='sending'"):
            self.fail(row, UNKNOWN.format(NAMES[row["kind"]]))

    def tick(self):
        """Hỏi các bản thử đang chạy. Lỗi của bản thử không được lan sang video thật."""
        for row in self.db.all("select * from trial where status='running'"):
            try:
                self.check(row)
            except Exception as exc:
                if now() - row["created_at"] > GIVE_UP:
                    self.fail(row, f"Chờ quá một ngày. {exc}")
                else:
                    self.db.update("trial", row["id"], error=str(exc)[:1000])

    def check(self, row):
        job, link = json.loads(row["job"]), ""
        if row["kind"] == "latentsync":
            state, link = lipsync.check(self.cfg, job)
            reason = link
        else:
            res = muse.status(self.cfg, job["video_id"])
            state = {"completed": "done", "failed": "failed"}.get(res.get("status"), "running")
            reason = str((res.get("error") or {}).get("message", ""))
        if state == "failed":
            return self.fail(row, f"{NAMES[row['kind']]} báo lỗi: {reason}")
        if state == "running":
            if now() - row["created_at"] > GIVE_UP:
                return self.fail(row, "Chờ quá một ngày mà chưa có kết quả")
            return self.db.update("trial", row["id"], error=None)
        name = f"trial-{secrets.token_urlsafe(16)}.mp4"
        temp = self.cfg.data / f"{name}.part"
        try:
            if link:
                lipsync.download(link, temp)
            else:
                muse.download(self.cfg, job["video_id"], temp)
            try:
                found = video.probe(self.cfg, temp)["streams"]
            except (RuntimeError, KeyError, ValueError):
                found = []
            if not any(s.get("codec_type") == "video" for s in found):
                return self.fail(row, "File kết quả không phải video")
            shutil.copyfile(temp, self.cfg.data / "media" / name)
        finally:
            temp.unlink(missing_ok=True)
        # Người dùng có thể đã xóa bản thử trong lúc tải.
        if not self.db.run("update trial set status='done', file=?, error=null where id=? and status='running'", name, row["id"]):
            (self.cfg.data / "media" / name).unlink(missing_ok=True)

    def delete(self, trial_id):
        """Giữ lại dòng để hạn mức ngày vẫn đếm đúng, chỉ xóa file."""
        row = self.get(trial_id)
        if self.db.one("select 1 from trial where (id=? or voice_id=?) and status in ('sending','running')", trial_id, trial_id):
            raise Rejected("bản thử đang chạy, đợi xong rồi xóa")
        self.db.update("trial", trial_id, status="deleted")
        if row["file"]:
            (self.cfg.data / "media" / row["file"]).unlink(missing_ok=True)
