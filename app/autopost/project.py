"""Dự án video: một ý tưởng chia thành nhân vật và nhiều cảnh ngắn.

Trạng thái: 'draft' sửa được; 'splitting' (AI đang chia cảnh) và 'speaking' (đang tạo giọng) thì khóa sửa.
"""
import json
import math

from . import ai, lipsync, muse, voices
from .core import ACTOR, ApiError, Rejected, now
from .explain import explain
from .take import MAX_TEXT

MAX_SCENES = 20
MAX_CAST = 6
MAX_TOTAL = 90      # giây; bước duyệt không nhận video dài hơn
MAX_SPLITS = 30     # số lần AI chia cảnh trong 24 giờ
MAX_NAME, MAX_IDEA, MAX_IMAGE, MAX_LOOK, MAX_CAST_NAME = 100, 2000, 1500, 500, 40
SPLIT = "Nhờ AI chia cảnh dự án"


class Projects:
    def __init__(self, service):
        self.service, self.cfg, self.db = service, service.cfg, service.db

    def get(self, project_id):
        row = self.db.one("select * from project where id=?", project_id)
        if not row:
            raise Rejected("không tìm thấy dự án")
        return row

    def cast(self, project_id):
        """Nhân vật theo thứ tự tạo; voice là giọng đã chọn hoặc None."""
        rows = self.db.all("select * from project_cast where project_id=? order by id", project_id)
        return [{**r, "voice": json.loads(r["voice"]) if r["voice"] else None} for r in rows]

    def scenes(self, project_id):
        """Cảnh theo thứ tự, kèm file giọng đang dùng (sound, spoken = số giây)."""
        return self.db.all("select s.*, t.file sound, t.seconds spoken from scene s left join take t on t.id=s.sound_id and t.status='done' "
                           "where s.project_id=? order by s.pos, s.id", project_id)

    def cost(self, scenes):
        """Phí ước tính theo giá trong mã, tính bằng USD."""
        shoot = sum(s["seconds"] for s in scenes) * muse.PRICE_PER_SECOND
        sync = sum(1 for s in scenes if s["line"] and s["lipsync"]) * lipsync.PRICE_PER_CLIP
        return {"muse": shoot, "lipsync": sync, "total": shoot + sync}

    def create(self, idea, owner):
        idea = idea.strip()
        if len(idea) > MAX_IDEA:
            raise Rejected(f"ý tưởng tối đa {MAX_IDEA} ký tự")
        return self.db.run("insert into project(idea,owner_id,created_at,updated_at) values(?,?,?,?)", idea, owner, now(), now())

    def delete(self, project_id):
        with self.db.tx() as c:
            self.hold(c, project_id)
            files = [r["file"] for r in c.execute("select file from take where file is not null and scene_id in (select id from scene where project_id=?)", (project_id,))]
            c.execute("update take set status='deleted' where scene_id in (select id from scene where project_id=?)", (project_id,))
            c.execute("delete from project where id=?", (project_id,))
        for name in files:
            self.service.drop_media(name)
        self.service.log(f"Xóa dự án video #{project_id}")

    def hold(self, c, project_id):
        """Giữ quyền ghi và chắc chắn không có việc nền nào đang sửa dự án."""
        c.execute("begin immediate")
        row = c.execute("select status from project where id=?", (project_id,)).fetchone()
        if not row:
            raise Rejected("không tìm thấy dự án")
        if row["status"] != "draft":
            raise Rejected("dự án đang được xử lý, đợi xong rồi sửa")

    # --- bước 1: kịch bản ---

    def save(self, project_id, form):
        """Lưu các ô có trong form. Đổi lời hoặc người nói thì file giọng cũ không còn đúng nên bỏ chọn."""
        def text(key, old, limit, label):
            value = form.get(key, old).replace("\r\n", "\n").strip()
            if len(value) > limit:
                raise Rejected(f"{label} tối đa {limit} ký tự")
            return value

        with self.db.tx() as c:
            self.hold(c, project_id)
            p = c.execute("select * from project where id=?", (project_id,)).fetchone()
            c.execute("update project set name=?, idea=?, updated_at=? where id=?",
                      (" ".join(text("name", p["name"], MAX_NAME, "tên dự án").split()), text("idea", p["idea"], MAX_IDEA, "ý tưởng"), now(), project_id))
            members = set()
            for r in c.execute("select * from project_cast where project_id=?", (project_id,)).fetchall():
                members.add(r["id"])
                c.execute("update project_cast set name=?, look=? where id=?",
                          (text(f"cast_{r['id']}_name", r["name"], MAX_CAST_NAME, "tên nhân vật"),
                           text(f"cast_{r['id']}_look", r["look"], MAX_LOOK, "ngoại hình"), r["id"]))
            for s in c.execute("select * from scene where project_id=?", (project_id,)).fetchall():
                key = f"scene_{s['id']}_"
                line = " ".join(text(key + "line", s["line"], MAX_TEXT, "lời thoại").split())
                speaker = int(form.get(key + "cast", s["cast_id"] or 0) or 0) or None
                if speaker and speaker not in members:
                    raise Rejected("không tìm thấy nhân vật này")
                seconds = int(form.get(key + "seconds", s["seconds"]))
                if not muse.MIN_SECONDS <= seconds <= muse.MAX_SECONDS:
                    raise Rejected(f"mỗi cảnh {muse.MIN_SECONDS}-{muse.MAX_SECONDS} giây")
                sound = s["sound_id"] if (line, speaker) == (s["line"], s["cast_id"]) else None
                c.execute("update scene set image=?, line=?, cast_id=?, seconds=?, sound_id=? where id=?",
                          (text(key + "image", s["image"], MAX_IMAGE, "mô tả hình ảnh"), line, speaker, seconds, sound, s["id"]))

    def add_scene(self, project_id):
        with self.db.tx() as c:
            self.hold(c, project_id)
            count, last = c.execute("select count(*), coalesce(max(pos),0) from scene where project_id=?", (project_id,)).fetchone()
            if count >= MAX_SCENES:
                raise Rejected(f"mỗi dự án tối đa {MAX_SCENES} cảnh")
            return c.execute("insert into scene(project_id,pos) values(?,?)", (project_id, last + 1)).lastrowid

    def add_cast(self, project_id):
        with self.db.tx() as c:
            self.hold(c, project_id)
            if c.execute("select count(*) from project_cast where project_id=?", (project_id,)).fetchone()[0] >= MAX_CAST:
                raise Rejected(f"mỗi dự án tối đa {MAX_CAST} nhân vật")
            return c.execute("insert into project_cast(project_id) values(?)", (project_id,)).lastrowid

    def drop_scene(self, project_id, scene_id):
        with self.db.tx() as c:
            self.hold(c, project_id)
            files = self.forget(c, "id=? and project_id=?", scene_id, project_id)
        for name in files:
            self.service.drop_media(name)

    def drop_cast(self, project_id, cast_id):
        """Cảnh của người này vẫn còn lời nhưng chưa có người nói."""
        with self.db.tx() as c:
            self.hold(c, project_id)
            c.execute("update scene set sound_id=null where cast_id=? and project_id=?", (cast_id, project_id))
            c.execute("delete from project_cast where id=? and project_id=?", (cast_id, project_id))

    def forget(self, c, where, *args):
        """Xóa cảnh, trả về file cần xóa. Giữ dòng take để hạn mức trong ngày vẫn đếm đúng."""
        ids = [r["id"] for r in c.execute(f"select id from scene where {where}", args)]
        files = []
        for scene_id in ids:
            files += [r["file"] for r in c.execute("select file from take where scene_id=? and file is not null", (scene_id,))]
            c.execute("update take set status='deleted' where scene_id=?", (scene_id,))
            c.execute("delete from scene where id=?", (scene_id,))
        return files

    def order_split(self, project_id):
        """Giữ chỗ một lần AI chia cảnh; gọi split ở luồng nền."""
        if not self.cfg.ai_key:
            raise Rejected("chưa nhập khóa Claude trong Cấu hình")
        with self.db.tx() as c:
            self.hold(c, project_id)
            if not c.execute("select idea from project where id=?", (project_id,)).fetchone()["idea"]:
                raise Rejected("nhập Ý tưởng trước")
            if c.execute("select count(*) from event where message=? and at>?", (SPLIT, now() - 86400)).fetchone()[0] >= MAX_SPLITS:
                raise Rejected(f"AI đã chia cảnh {MAX_SPLITS} lần trong 24 giờ")
            c.execute("insert into event(at,level,message,actor) values(?,'info',?,?)", (now(), SPLIT, ACTOR.get()))
            c.execute("update project set status='splitting', error=null where id=?", (project_id,))

    def split(self, project_id):
        """Chỉ thay các cảnh cũ khi AI đã trả lời đúng; lỗi thì giữ nguyên mọi thứ."""
        from .service import answer  # service cũng dùng file này
        error = None
        try:
            plan = self.read_plan(answer(ai.split_scenes(self.cfg, self.get(project_id)["idea"])))
            for name in self.replace(project_id, plan):
                self.service.drop_media(name)
        except ApiError as exc:
            error = explain(str(exc)).text
            self.service.log(f"AI chia cảnh lỗi: {exc}", level="error")
        except Exception as exc:  # luồng nền: mọi lỗi phải đến được người dùng
            error = str(exc) if isinstance(exc, Rejected) else "AI trả lời sai định dạng, hãy bấm lại"
            self.service.log(f"AI chia cảnh lỗi: {exc}", level="error")
        self.db.update("project", project_id, status="draft", error=error, updated_at=now())

    def read_plan(self, text):
        plan = json.loads(text)
        cast = {}
        for person in plan["characters"]:
            name = " ".join(person["name"].split())[:MAX_CAST_NAME]
            if name:
                cast.setdefault(name.casefold(), {"name": name, "look": person["look"].strip()[:MAX_LOOK]})
        scenes = []
        for s in plan["scenes"]:
            line, speaker = " ".join(s["line"].split())[:MAX_TEXT], " ".join(s["speaker"].split())[:MAX_CAST_NAME]
            if line and speaker:
                cast.setdefault(speaker.casefold(), {"name": speaker, "look": ""})
            scenes.append({"image": s["image"].strip()[:MAX_IMAGE], "line": line, "speaker": speaker.casefold() if line else "",
                           "seconds": max(muse.MIN_SECONDS, min(muse.MAX_SECONDS, int(s["seconds"]))), "lipsync": int(bool(s["face"]))})
        if not scenes or not all(s["image"] for s in scenes):
            raise Rejected("AI không chia được cảnh, hãy viết ý tưởng rõ hơn rồi bấm lại")
        if len(scenes) > MAX_SCENES or len(cast) > MAX_CAST:
            raise Rejected("AI chia quá nhiều cảnh hoặc nhân vật, hãy viết ý tưởng gọn hơn rồi bấm lại")
        return {"name": " ".join(plan["name"].split())[:MAX_NAME], "cast": cast, "scenes": scenes}

    def replace(self, project_id, plan):
        """Thay toàn bộ cảnh. Nhân vật trùng tên thì giữ giọng đã chọn."""
        with self.db.tx() as c:
            c.execute("begin immediate")
            files = self.forget(c, "project_id=?", project_id)
            known = {r["name"].casefold(): r["id"] for r in c.execute("select id,name from project_cast where project_id=?", (project_id,))}
            ids = {}
            for key, person in plan["cast"].items():
                if key in known:
                    ids[key] = known[key]
                    c.execute("update project_cast set look=case when ?='' then look else ? end where id=?", (person["look"], person["look"], ids[key]))
                else:
                    ids[key] = c.execute("insert into project_cast(project_id,name,look) values(?,?,?)", (project_id, person["name"], person["look"])).lastrowid
            for key, cast_id in known.items():
                if cast_id not in ids.values():
                    c.execute("delete from project_cast where id=?", (cast_id,))
            for pos, s in enumerate(plan["scenes"], 1):
                c.execute("insert into scene(project_id,pos,image,cast_id,line,seconds,lipsync) values(?,?,?,?,?,?,?)",
                          (project_id, pos, s["image"], ids.get(s["speaker"]), s["line"], s["seconds"], s["lipsync"]))
            c.execute("update project set name=case when name='' then ? else name end, step=1 where id=?", (plan["name"], project_id))
        return files

    def check_script(self, project_id):
        """Câu báo thiếu đầu tiên của bước 1, rỗng là đủ."""
        scenes, cast = self.scenes(project_id), self.cast(project_id)
        if not scenes:
            return "chưa có cảnh nào"
        if any(not p["name"] for p in cast):
            return "có nhân vật chưa đặt tên"
        for n, s in enumerate(scenes, 1):
            if not s["image"]:
                return f"cảnh {n} chưa có mô tả hình ảnh"
            if s["line"] and not s["cast_id"]:
                return f"cảnh {n} có lời thoại nhưng chưa chọn người nói"
        return ""

    def go(self, project_id, step):
        if step > 1 and (missing := self.check_script(project_id)):
            raise Rejected(missing)
        self.db.update("project", project_id, step=step, updated_at=now())

    # --- bước 2: giọng ---

    def choose(self, project_id, cast_id, voice_id, library_owner="", name="", preview=""):
        if not self.db.one("select 1 from project_cast where id=? and project_id=?", cast_id, project_id):
            raise Rejected("không tìm thấy nhân vật này")
        voice_id = self.service.own_voice(voice_id, library_owner, name)
        voice = {"id": voice_id, "name": name[:90], "preview": voices.safe_url(self.cfg, preview)}
        with self.db.tx() as c:
            self.hold(c, project_id)
            old = c.execute("select voice from project_cast where id=?", (cast_id,)).fetchone()
            if not old:
                raise Rejected("không tìm thấy nhân vật này")
            c.execute("update project_cast set voice=? where id=?", (json.dumps(voice, ensure_ascii=False), cast_id))
            if not old["voice"] or json.loads(old["voice"])["id"] != voice_id:
                c.execute("update scene set sound_id=null where cast_id=?", (cast_id,))
            c.execute("update project set updated_at=? where id=?", (now(), project_id))

    def unread(self, project_id):
        """Cảnh có lời, đã có người nói mà chưa có file giọng."""
        return [s for s in self.scenes(project_id) if s["line"] and s["cast_id"] and not s["sound"]]

    def order_voices(self, project_id):
        """Giữ chỗ việc tạo giọng cho các cảnh còn thiếu; gọi speak ở luồng nền."""
        if not self.cfg.tts_key:
            raise Rejected("chưa nhập ElevenLabs API key trong Cấu hình")
        if missing := self.check_script(project_id):
            raise Rejected(missing)
        todo, cast = self.unread(project_id), {p["id"]: p for p in self.cast(project_id)}
        if not todo:
            raise Rejected("mọi lời thoại đã có giọng")
        silent = next((cast[s["cast_id"]]["name"] for s in todo if not cast[s["cast_id"]]["voice"]), None)
        if silent:
            raise Rejected(f"chưa chọn giọng cho {silent}")
        with self.db.tx() as c:
            self.hold(c, project_id)
            c.execute("update project set status='speaking', error=null where id=?", (project_id,))

    def speak(self, project_id, owner):
        """Đọc lần lượt, hỏng cảnh nào thì dừng ở đó; cảnh đã đọc không đọc lại."""
        error = None
        try:
            cast = {p["id"]: p for p in self.cast(project_id)}
            for s in self.unread(project_id):
                made = self.service.takes.voice(s["line"], owner, cast[s["cast_id"]]["voice"], s["id"])
                self.db.update("scene", s["id"], sound_id=made["id"])
        except Exception as exc:  # luồng nền: mọi lỗi phải đến được người dùng
            error = str(exc) if isinstance(exc, Rejected) else "không tạo được giọng đọc, hãy thử lại"
            if not isinstance(exc, Rejected):
                self.service.log(f"Tạo giọng cho dự án lỗi: {exc}", level="error")
        self.db.update("project", project_id, status="draft", error=error, updated_at=now())

    def stretch(self, project_id, scene_id):
        """Tăng thời lượng cảnh cho vừa giọng đã tạo."""
        scene = next((s for s in self.scenes(project_id) if s["id"] == scene_id), None)
        if not scene or not scene["spoken"]:
            raise Rejected("cảnh này chưa có giọng")
        need = room(scene["spoken"])
        if not need:
            raise Rejected(f"giọng dài hơn {muse.MAX_SECONDS} giây, hãy rút ngắn lời thoại")
        with self.db.tx() as c:
            self.hold(c, project_id)
            c.execute("update scene set seconds=max(seconds,?) where id=?", (need, scene_id))

    def recover(self):
        """Ứng dụng tắt giữa chừng: mở khóa để người dùng bấm lại. Không tự gọi lại dịch vụ tính phí."""
        self.db.run("update project set status='draft', error='Máy chủ vừa khởi động lại giữa chừng, hãy bấm lại' where status!='draft'")


def room(spoken):
    """Số giây tròn nhỏ nhất chứa đủ giọng; 0 nếu quá dài cho một cảnh MUSE."""
    need = max(muse.MIN_SECONDS, math.ceil(spoken - 0.05))
    return need if need <= muse.MAX_SECONDS else 0
