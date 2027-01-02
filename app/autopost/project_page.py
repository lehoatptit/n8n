"""Trang Dự án video: danh sách và các bước của một dự án."""
from . import muse
from .core import Rejected
from .portal import avatar, button, dot, empty, esc, icon, menu, usd
from .project import MAX_CAST, MAX_CAST_NAME, MAX_IDEA, MAX_IMAGE, MAX_LOOK, MAX_NAME, MAX_SCENES, MAX_TOTAL, room
from .take import MAX_TEXT, secs

STEPS = [("Kịch bản", "Chia cảnh, viết thoại"), ("Giọng", "Giọng ElevenLabs"), ("Quay cảnh", "Sắp có"),
         ("Khớp miệng", "Sắp có"), ("Ghép và xuất", "Sắp có")]
READY = 2  # số bước đã làm xong trong mã
WORK = {"splitting": "AI đang chia cảnh. Bạn có thể rời trang, kết quả sẽ tự hiện ở đây.",
        "speaking": "Đang tạo giọng cho từng cảnh. Bạn có thể rời trang, kết quả sẽ tự hiện ở đây."}


def title_of(project):
    idea = " ".join(project["idea"].split())
    return project["name"] or (idea if len(idea) <= 60 else idea[:60].rsplit(" ", 1)[0] + "…") or f"Dự án #{project['id']}"


class ProjectPage:
    def __init__(self, portal):
        self.portal, self.projects, self.cfg = portal, portal.service.projects, portal.cfg

    def summary(self, project_id):
        """Các con số ở đầu trang và thanh phí, script thay tại chỗ sau mỗi lần tự lưu."""
        scenes = self.projects.scenes(project_id)
        cost, total = self.projects.cost(scenes), sum(s["seconds"] for s in scenes)
        return {"size": f"{len(scenes)} cảnh · {total} giây · dọc 9:16", "total": usd(cost["total"]), "muse": usd(cost["muse"]),
                "lipsync": usd(cost["lipsync"]),
                "long": f"Tổng {total} giây, dài hơn mức {MAX_TOTAL} giây một video được đăng." if total > MAX_TOTAL else ""}

    # --- danh sách ---

    def listing(self):
        self.portal.sub = "Từ một ý tưởng thành video nhiều cảnh, mỗi nhân vật một giọng"
        access, rows, busy = self.portal.access, "", False
        for p in self.portal.db.all("select p.*, a.name owner from project p left join account a on a.id=p.owner_id order by p.updated_at desc"):
            if not access.owns(p):
                continue
            busy |= p["status"] != "draft"
            state = dot("Đang xử lý", "busy") if p["status"] != "draft" else dot("Có lỗi", "bad") if p["error"] else dot(f"Bước {p['step']}: {STEPS[p['step'] - 1][0]}")
            remove = "" if p["status"] != "draft" else menu(icon("dots"), button(
                f"/portal/project/{p['id']}/delete", "Xóa dự án", "danger", "Xóa dự án này cùng mọi cảnh và file giọng?"), "dots", "Thao tác")
            who = f" · {esc(p['owner'] or 'Hệ thống')}" if access.full else ""
            rows += (f'<li class="card project"><div class="grow"><a class="title" href="/portal/project/{p["id"]}">{esc(title_of(p))}</a>'
                     f'<small>{self.summary(p["id"])["size"]} · sửa {self.portal.friendly(p["updated_at"])}{who}</small></div>{state}{remove}</li>')
        new = ('<form method="post" action="/portal/projects/add" class="card roomy story"><label>Ý tưởng'
               f'<textarea name="idea" rows="4" maxlength="{MAX_IDEA}" placeholder="Hai vợ chồng trò chuyện buổi sáng, động viên nhau trước giờ đi làm"></textarea></label>'
               '<p class="muted" style="margin:10px 0 16px">AI viết nhân vật, hình ảnh và lời thoại cho từng cảnh. Bạn sửa lại được trước khi quay.</p>'
               f'<div class="row"><button class="btn primary" name="do" value="split">{icon("spark")}AI chia cảnh</button>'
               '<button class="btn" name="do" value="blank">Tự viết từng cảnh</button></div></form>')
        body = (f'<div class="cols even"><section><header class="bare-head"><h2>Dự án mới</h2></header>{new}</section>'
                f'<section><header class="bare-head"><h2>Dự án đang làm</h2></header>'
                + (f'<ul class="projects">{rows}</ul>' if rows else empty("Chưa có dự án nào.")) + '</section></div>')
        return "Dự án video", body, busy

    # --- một dự án ---

    def detail(self, project, step="", cast=""):
        step = int(step) if step in ("1", "2") else min(project["step"], READY)
        busy, sums = project["status"] != "draft", self.summary(project["id"])
        self.portal.heading = title_of(project)
        self.portal.sub = '<a class="crumb" href="/portal/projects">Dự án video</a>'
        self.portal.tools = f'<span class="muted" data-sum="size">{sums["size"]}</span>'
        tabs = ""
        for n, (name, about) in enumerate(STEPS, 1):
            inner = f"<b>{n}. {name}</b><small>{about}</small>"
            here = ' aria-current="step"' if n == step else ""
            tabs += (f'<li class="{"now" if n == step else "done" if n < step else ""}"><a href="/portal/project/{project["id"]}?step={n}"{here}>{inner}</a></li>'
                     if n <= READY else f'<li class="later"><span>{inner}</span></li>')
        head = f'<ol class="steps" aria-label="Các bước">{tabs}</ol>'
        if busy:
            head += f'<section class="note" role="status">{icon("clock")}<p>{WORK[project["status"]]}</p></section>'
        elif project["error"]:
            head += f'<section class="banner" role="alert">{icon("alert")}<div class="grow">{esc(project["error"])}</div></section>'
        body, buttons = self.script(project, busy) if step == 1 else self.sounds(project, busy, cast)
        bar = (f'<div class="paybar"><div><small>Tổng phí ước tính</small><b><span data-sum="total">{sums["total"]}</span> USD</b></div>'
               f'<small>MUSE <span data-sum="muse">{sums["muse"]}</span> · Khớp miệng <span data-sum="lipsync">{sums["lipsync"]}</span><br>Giọng trừ vào gói ElevenLabs</small>'
               f'{buttons}</div>')
        return title_of(project), f'{head}<p class="late" data-sum="long">{sums["long"]}</p>{body}{bar}', busy

    def script(self, project, busy):
        pid, scenes, cast = project["id"], self.projects.scenes(project["id"]), self.projects.cast(project["id"])
        order = {p["id"]: n for n, p in enumerate(cast)}
        people = "".join(
            f'<li id="cast-{p["id"]}"><label>Tên<input name="cast_{p["id"]}_name" value="{esc(p["name"])}" maxlength="{MAX_CAST_NAME}" placeholder="Vợ"></label>'
            f'<label>Ngoại hình<input name="cast_{p["id"]}_look" value="{esc(p["look"])}" maxlength="{MAX_LOOK}" '
            'placeholder="Khoảng 30 tuổi, tóc đen dài ngang vai, áo len màu kem"></label>'
            f'<button class="btn danger" name="do" value="dropcast:{p["id"]}" data-confirm="Xóa nhân vật này? Các cảnh vẫn giữ lời thoại nhưng phải chọn lại người nói.">Xóa</button></li>'
            for p in cast)
        rows = ""
        for n, s in enumerate(scenes, 1):
            key, chosen = f"scene_{s['id']}_", order.get(s["cast_id"])
            speakers = '<option value="0">Chọn người nói</option>' + "".join(
                f'<option value="{p["id"]}"{" selected" if p["id"] == s["cast_id"] else ""}>{esc(p["name"] or "Chưa đặt tên")}</option>' for p in cast)
            seconds = "".join(f'<option value="{i}"{" selected" if i == s["seconds"] else ""}>{i} giây</option>' for i in range(muse.MIN_SECONDS, muse.MAX_SECONDS + 1))
            rows += (f'<section class="card scene" id="scene-{s["id"]}" aria-label="Cảnh {n}"><div class="head"><b>Cảnh {n}</b>'
                     f'<select class="secs" name="{key}seconds" aria-label="Thời lượng cảnh {n}">{seconds}</select>'
                     f'<button class="link" name="do" value="drop:{s["id"]}" data-confirm="Xóa cảnh {n}?" aria-label="Xóa cảnh {n}">Xóa cảnh</button></div>'
                     f'<label>Hình ảnh<textarea name="{key}image" rows="3" maxlength="{MAX_IMAGE}" placeholder="Bếp nhỏ buổi sáng, người vợ rót cà phê, máy quay đẩy chậm lại gần">{esc(s["image"])}</textarea></label>'
                     f'<div><div class="say"><label for="line-{s["id"]}">Lời thoại ·</label><select class="speaker{"" if chosen is None else f" k{chosen}"}" name="{key}cast" aria-label="Người nói cảnh {n}">{speakers}</select></div>'
                     f'<textarea id="line-{s["id"]}" name="{key}line" rows="3" maxlength="{MAX_TEXT}" placeholder="Để trống nếu cảnh không có lời">{esc(s["line"])}</textarea></div></section>')
        again = f' data-confirm="AI sẽ viết lại toàn bộ và thay {len(scenes)} cảnh hiện có, kể cả phần bạn đã sửa và giọng đã tạo. Tiếp tục?"' if scenes else ""
        cast_open = " open" if any(not p["name"] for p in cast) else ""
        # Nút ẩn đứng đầu để phím Enter trong ô nhập chỉ lưu, không bấm nhầm nút AI.
        body = (f'<form method="post" action="/portal/project/{pid}/save" id="story" class="story" data-save="/portal/project/{pid}/autosave">'
                f'<button name="do" value="save" hidden></button><fieldset{" disabled" if busy else ""}>'
                f'<section class="card"><div class="idea"><label>Ý tưởng<textarea name="idea" rows="2" maxlength="{MAX_IDEA}">{esc(project["idea"])}</textarea></label>'
                f'<button class="btn" name="do" value="split"{again}>{"AI chia lại cảnh" if scenes else "AI chia cảnh"}</button></div>'
                f'<label style="margin-top:14px">Tên dự án<input name="name" value="{esc(project["name"])}" maxlength="{MAX_NAME}" placeholder="{esc(title_of(project))}"></label></section>'
                f'<details class="card fold" id="cast"{cast_open}><summary><h2>Nhân vật <small>{len(cast)}</small></h2></summary>'
                '<p class="muted" style="margin-bottom:14px">Ngoại hình được nhắc lại ở mỗi cảnh để MUSE quay ra cùng một người.</p>'
                f'<ul class="cast-rows">{people}</ul>'
                + ('<button class="btn" name="do" value="cast">Thêm nhân vật</button>' if len(cast) < MAX_CAST else "") + f'</details>{rows}'
                + ('<button class="dashed" name="do" value="add">Thêm cảnh</button>' if len(scenes) < MAX_SCENES else "") + '</fieldset></form>')
        return body, (f'<div class="row"><small data-state role="status"></small><button class="btn primary" form="story" name="do" value="next"'
                      f'{" disabled" if busy or not scenes else ""}>Tiếp: chọn giọng</button></div>')

    def sounds(self, project, busy, chosen):
        pid, scenes, cast = project["id"], self.projects.scenes(project["id"]), self.projects.cast(project["id"])
        order = {p["id"]: n for n, p in enumerate(cast)}
        current = next((p for p in cast if str(p["id"]) == chosen), None) or next((p for p in cast if not p["voice"]), cast[0] if cast else None)
        people = ""
        for p in cast:
            lines = sum(1 for s in scenes if s["cast_id"] == p["id"] and s["line"])
            voice = f'Giọng: {esc(p["voice"]["name"] or p["voice"]["id"])}' if p["voice"] else '<span class="late">Chưa chọn giọng</span>'
            here = ' class="here" aria-current="true"' if p is current else ""
            people += (f'<a{here} href="/portal/project/{pid}?step=2&amp;cast={p["id"]}"><span class="avatar k{order[p["id"]]}" aria-hidden="true">{esc(p["name"][:1].upper())}</span>'
                       f'<span class="grow"><b>{esc(p["name"] or "Chưa đặt tên")}</b><small>{voice}</small></span><small>{lines} cảnh</small></a>')
        rows, todo = "", self.projects.unread(pid)
        for n, s in enumerate(scenes, 1):
            tone = f' class="k{order[s["cast_id"]]}"' if s["cast_id"] in order else ""
            if not s["line"]:
                rows += f'<li><b>Cảnh {n}</b><span class="muted">Không có lời thoại</span><span class="len">{s["seconds"]} giây</span></li>'
            elif not s["sound"]:
                rows += f'<li><b>Cảnh {n}</b><span class="muted">Chưa có giọng</span><span class="len">{s["seconds"]} giây</span></li>'
            else:
                rows += (f'<li{tone}><b>Cảnh {n}</b><i class="bar"><u style="width:{min(100, round(s["spoken"] * 100 / s["seconds"]))}%"></u></i>'
                         f'<span class="len">{secs(s["spoken"])} / {s["seconds"]} giây</span>{self.portal.play("/media/" + s["sound"], f"cảnh {n}")}{self.too_long(pid, s, busy)}</li>')
        letters = sum(len(s["line"]) for s in todo)
        speak = (f'<form method="post" action="/portal/project/{pid}/speak" class="row" style="margin-top:12px"><button class="btn primary"{" disabled" if busy else ""}>{icon("sound")}Tạo giọng cho {len(todo)} cảnh</button>'
                 f'<small>{letters} ký tự, trừ vào gói ElevenLabs</small></form>') if todo else ""
        left = (f'<h2 style="margin-bottom:10px">Nhân vật</h2><nav class="cast-list" aria-label="Nhân vật">{people}</nav>' if cast else "") + (
            f'<h2 style="margin-bottom:10px">Độ dài giọng so với cảnh</h2><section class="card"><ul class="sound-list">{rows}</ul>{speak}</section>' if scenes
            else empty("Dự án chưa có cảnh nào.", f"/portal/project/{pid}?step=1", "Viết kịch bản"))
        link = f"/portal/project/{pid}/voices?cast={current['id']}" if current else ""
        right = ("" if not current or busy else
                 f'<section class="card"><h2 style="margin-bottom:12px">Chọn giọng cho {esc(current["name"] or "nhân vật")}</h2>'
                 f'<div class="pick" data-voices="{link}"><a class="btn" href="{link}">Mở danh sách giọng</a></div></section>')
        return (f'<div class="cols even"><div>{left}</div>{right}</div>',
                f'<div class="row"><a class="btn" href="/portal/project/{pid}?step=1">Quay lại</a><button type="button" class="btn primary" disabled '
                'title="Bước quay cảnh sẽ có ở bản cập nhật sau">Tiếp: quay cảnh (sắp có)</button></div>')

    def too_long(self, pid, scene, busy):
        """Giọng dài hơn cảnh: gợi ý tăng thời lượng hoặc rút ngắn lời."""
        if scene["spoken"] <= scene["seconds"] + 0.05:
            return ""
        need = room(scene["spoken"])
        grow = button(f"/portal/project/{pid}/stretch", f"Tăng cảnh lên {need} giây", "", "", f'<input type="hidden" name="scene" value="{scene["id"]}">') if need and not busy else ""
        return (f'<div class="over-note"><span class="grow">Giọng dài hơn cảnh {secs(scene["spoken"] - scene["seconds"])} giây.</span>{grow}'
                f'<a class="btn" href="/portal/project/{pid}?step=1#scene-{scene["id"]}">Rút ngắn lời</a></div>')

    def voices(self, project, cast, *filters):
        """Danh sách giọng cho một nhân vật; script nhúng vào bước 2, tắt script thì mở thành trang riêng."""
        person = next((p for p in self.projects.cast(project["id"]) if str(p["id"]) == cast), None)
        if not person:
            raise Rejected("không tìm thấy nhân vật này")
        title, body, _ = self.portal.voice_list(*filters, cast=person)
        return title, body if 'id="voice-picker"' in body else f'<div id="voice-picker">{body}</div>', False
