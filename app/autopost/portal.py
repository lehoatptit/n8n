"""Giao diện quản trị /portal. Trả HTML; mọi thay đổi đi qua Service."""
import html
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from . import muse, perms, settings, video, voices
from .core import ROOT_ID, ApiError, now
from .service import Rejected, job_state, stage
from .theme import ICONS, SHELL

STATUS = {"idea": "Ý tưởng", "scripting": "AI đang viết", "rendering": "Đang dựng", "rendering_import": "Đang nhập",
          "review": "Chờ duyệt", "approved": "Đã duyệt", "rejected": "Từ chối", "failed": "Lỗi",
          "scheduled": "Chờ đăng", "problem": "Đăng lỗi", "done": "Đã đăng", "cancelled": "Đã hủy",
          "queued": "Chờ đăng", "working": "Đang đăng", "published": "Đã đăng", "inbox": "Nháp TikTok",
          "needs_check": "Cần kiểm tra",
          "muse_wait": "Chờ gửi MUSE", "muse_sending": "Đang gửi MUSE", "muse_running": "MUSE đang tạo"}
TONE = {"review": "warn", "needs_check": "warn", "inbox": "warn", "failed": "bad", "problem": "bad",
        "published": "ok", "done": "ok", "scheduled": "info", "queued": "info", "approved": "ok",
        "scripting": "busy", "rendering": "busy", "working": "busy",
        "muse_wait": "busy", "muse_sending": "busy", "muse_running": "busy"}
MAKING = ("muse_wait", "muse_sending", "muse_running")
BUSY = ("scripting", "rendering", "working", *MAKING)
NAV = [("", "Tổng quan", "home"), ("ideas", "Ý tưởng", "bulb"), ("muse", "Video MUSE", "spark"), ("videos", "Video", "film"),
       ("schedule", "Lịch đăng", "calendar"), ("assets", "Ảnh nền", "image"), ("voices", "Giọng đọc", "mic"),
       ("settings", "Cấu hình", "gear"),
       ("logs", "Nhật ký", "list"), ("users", "Người dùng", "users"), ("permissions", "Phân quyền", "shield"),
       ("account", "Tài khoản", "user")]
PLATFORMS = ("facebook", "instagram", "tiktok", "youtube")
NAMES = {"facebook": "Facebook", "instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube"}
FILTERS = ["", "review", "scheduled", "inbox", "done", "problem", "failed", "rejected"]
STEPS = ["Ý tưởng", "AI viết", "Dựng video", "Duyệt", "Lên lịch", "Đã đăng"]
STEP_OF = {"idea": 0, "muse_wait": 2, "muse_sending": 2, "muse_running": 2, "scripting": 1, "rendering": 2, "rendering_import": 2, "review": 3, "rejected": 3,
           "scheduled": 4, "working": 4, "problem": 4, "cancelled": 4, "inbox": 5, "done": 6}


def esc(value):
    return html.escape(str("" if value is None else value), quote=True)


def icon(name):
    return f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="{ICONS[name]}"/></svg>'


def badge(status):
    return f'<span class="badge {TONE.get(status, "")}">{STATUS.get(status, esc(status))}</span>'


def chip(platform):
    return f'<span class="pf {esc(platform)}">{NAMES.get(platform, esc(platform))}</span>'


def moving(job):
    """Bài đang đăng hoặc sắp đến giờ: trang phải tự cập nhật."""
    soon = now() + 120
    return job_state(job) == "working" or (job["status"] == "queued" and max(job["scheduled_at"], job["next_at"]) <= soon)


def button(action, label, cls="", confirm="", extra=""):
    ask = f' data-confirm="{esc(confirm)}"' if confirm else ""
    return (f'<form method="post" action="{action}" class="inline"{ask}>{extra}'
            f'<button class="btn {cls}">{label}</button></form>')


def empty(text, href="", label=""):
    link = f'<a class="btn primary" href="{href}">{label}</a>' if href else ""
    return f'<div class="empty">{icon("inbox")}<p>{text}</p>{link}</div>'


def card(title, body, cls="", aside=""):
    return f'<section class="card {cls}"><header><h2>{title}</h2>{aside}</header>{body}</section>'


def stepper(state, has_script):
    position = STEP_OF.get(state, 2 if has_script else 1)
    items = ""
    for i, label in enumerate(STEPS):
        cls = "done" if i < position else "now" if i == position else ""
        if i == position and state in ("failed", "problem", "rejected", "cancelled"):
            cls, label = "now bad", STATUS[state]
        items += f'<li class="{cls}"><i>{"✓" if cls == "done" else i + 1}</i><span>{label}</span></li>'
    return f'<ol class="stepper">{items}</ol>'


class Portal:
    NOW_NOTE = "Đang đăng ngay, kết quả sẽ hiện trên trang này"

    def __init__(self, service, access=None):
        self.access = access or perms.Access(service.db)
        self.service, self.db, self.cfg = service, service.db, service.cfg
        self.tz = timezone(timedelta(hours=self.cfg.tz_offset))

    def when(self, ts):
        return datetime.fromtimestamp(ts, self.tz).strftime("%d/%m %H:%M") if ts else ""

    def parse_when(self, text):
        return datetime.fromisoformat(text).replace(tzinfo=self.tz).timestamp() if text else None

    def pick_time(self, form):
        """(giờ đăng, câu thông báo) theo nút người dùng bấm: mode=now hoặc mode=schedule."""
        mode = form.get("mode") or ("schedule" if form.get("when") else "now")  # trang mở từ bản cũ không có mode
        if mode == "now":
            return now(), self.NOW_NOTE
        when = self.parse_when(form.get("when", ""))
        if when is None:
            raise Rejected("chưa chọn giờ đăng")
        if when < now() - 60:  # ô chọn giờ chỉ chính xác đến phút
            raise Rejected("giờ đăng đã qua, hãy chọn giờ khác hoặc bấm Đăng ngay")
        return when, f"Đã lên lịch đăng lúc {self.when(when)}"

    def time_input(self, value=None):
        stamp = lambda ts: datetime.fromtimestamp(ts, self.tz).strftime("%Y-%m-%dT%H:%M")
        chosen = f' value="{stamp(value)}"' if value and value > now() else ""
        return (f'<input type="datetime-local" name="when" required min="{stamp(now())}"{chosen} '
                f'aria-label="Giờ đăng (UTC{self.cfg.tz_offset:+g})">')

    def link(self, content_id, text):
        return f'<a class="title" href="/portal/video/{content_id}">#{content_id} {esc(text)}</a>'

    def contents(self):
        """Mọi nội dung người này được xem, kèm bài đăng và trạng thái thực."""
        jobs = {}
        for job in self.db.all("select * from job order by id"):
            jobs.setdefault(job["content_id"], []).append(job)
        rows = [c for c in self.db.all("select c.*, a.name owner from content c left join account a on a.id=c.owner_id "
                                       "order by c.id desc") if self.access.sees(c)]
        return [(c, jobs.get(c["id"], []), stage(c, jobs.get(c["id"], []))) for c in rows]

    def by(self, content):
        """Tên người tạo, chỉ hiện cho ai xem được nội dung của người khác."""
        return f'<small>Người tạo: {esc(content["owner"] or "Hệ thống")}</small>' if self.access.can("content.view_all") else ""

    def forbidden(self):
        return empty("Tài khoản của bạn không có quyền dùng chức năng này. Cần dùng thì nhờ quản trị viên bật quyền.",
                     "/portal", "Về Tổng quan")

    def page(self, active, title, body, flash=None, refresh=False):
        counts = {}
        for _, _, state in self.contents():
            counts[state] = counts.get(state, 0) + 1
        marks = {"ideas": counts.get("idea", 0), "videos": counts.get("review", 0),
                 "schedule": counts.get("problem", 0) + counts.get("inbox", 0)}
        nav = ""
        user, can = self.access.user, self.access.can
        locked = bool(user and user["must_change"])  # còn mật khẩu tạm thì chưa dùng được trang nào khác
        for key, name, symbol in NAV:
            if not self.access.page(key) or locked and key != "account":
                continue
            mark = f"<em>{marks[key]}</em>" if marks.get(key) else ""
            nav += (f'<a class="{"here" if key == active else ""}" href="/portal{"/" + key if key else ""}">'
                    f"{icon(symbol)}<span>{name}</span>{mark}</a>")
        toast = f'<div class="toast {flash[0]}" role="status">{esc(flash[1])}</div>' if flash else ""
        working = '<div class="loading"></div>' if refresh else ""
        who = (f'<p class="who"><b>{esc(user["name"])}</b><small>{perms.ROLES[user["role"]]}</small></p>' if user else "")
        top = ""
        if can("content.create") and not locked:
            top = ('<a class="btn" href="/portal/videos#upload">Tải video</a>'
                   '<a class="btn primary" href="/portal/ideas">+ Ý tưởng mới</a>')
        return (SHELL.replace("__NAV__", nav).replace("__WHO__", who).replace("__TOP__", top).replace("__TITLE__", esc(title))
                .replace("__REFRESH__", ' data-refresh="1"' if refresh else "").replace("__LOADING__", working)
                .replace("__TOAST__", toast).replace("__BODY__", body))

    # --- Tổng quan ---

    def dashboard(self):
        db, cfg, t, can = self.db, self.cfg, now(), self.access.can
        items = self.contents()

        def count(*states):
            return sum(state in states for _, _, state in items)

        making = "/portal/ideas" if self.access.page("ideas") else "/portal/videos"
        flow = [("Ý tưởng", count("idea"), making, "bulb"),
                ("Đang sản xuất", count("scripting", "rendering", "rendering_import", *MAKING), making, "gear"),
                ("Chờ duyệt", count("review"), "/portal/videos?status=review", "eye"),
                ("Chờ đăng", count("scheduled", "working"), "/portal/videos?status=scheduled", "calendar"),
                ("Đã đăng", count("done"), "/portal/videos?status=done", "check")]
        pipeline = "".join(f'<a class="node{" hot" if n else ""}" href="{href}">{icon(symbol)}<b>{n}</b>'
                           f"<span>{label}</span></a>" for label, n, href, symbol in flow)
        last = db.one("select value from kv where key='last_tick'")
        alive = bool(last) and t - float(last["value"]) < 600
        checks = [
            (settings.ready(cfg, "ai"), "Khóa Claude API", "/portal/settings#ai"),
            (settings.ready(cfg, "tts"), "Giọng đọc ElevenLabs",
             "/portal/voices" if cfg.tts_key else "/portal/settings#tts"),
            (bool(cfg.enabled_platforms()), "Ít nhất một nền tảng đăng bài", "/portal/settings#facebook"),
            (settings.ready(cfg, "telegram"), "Thông báo Telegram", "/portal/settings#telegram"),
            (bool(video.assets(cfg)), "Ảnh hoặc clip nền", "/portal/assets"),
            (alive, "n8n đang chạy (tự viết kịch bản, lấy video MUSE)", "/portal/logs"),
        ]
        done = sum(ok for ok, _, _ in checks)
        setup = "".join(f'<li class="{"done" if ok else ""}"><a href="{href}">{label}</a></li>'
                        for ok, label, href in checks)
        setup = (f'<div class="bar"><u style="width:{done * 100 // len(checks)}%"></u></div>'
                 f'<ul class="checks">{setup}</ul>')
        labels = {"review": "Xem và duyệt", "failed": "Xem lỗi", "problem": "Xử lý", "inbox": "Xác nhận"}
        if not can("content.approve"):
            labels.pop("review")
        if not can("schedule.manage"):
            labels.pop("problem"), labels.pop("inbox")
            labels["rejected"] = "Xem lý do"
        todo = ""
        for c, jobs, state in items:
            if state not in labels:
                continue
            note = c["error"] or next((j["error"] for j in jobs if j["status"] in ("failed", "needs_check")), "")
            if state == "inbox":
                note = "Mở app TikTok bấm đăng, rồi xác nhận"
            todo += (f'<li><div>{self.link(c["id"], c["topic"])}<small>{esc(note)[:160]}</small></div>'
                     f'{badge(state)}<a class="btn" href="/portal/video/{c["id"]}">{labels[state]}</a></li>')
        todo = f'<ul class="todo">{todo}</ul>' if todo else empty("Không có việc tồn. Mọi thứ đang ổn.")
        upcoming = db.all("select j.*,c.topic from job j join content c on c.id=j.content_id "
                          "where j.status in ('queued','working') order by j.scheduled_at")
        mine = {c["id"] for c, _, _ in items}
        upcoming = [j for j in upcoming if j["content_id"] in mine][:8]
        timeline = "".join(f'<li><time>{self.when(j["scheduled_at"])}</time>{chip(j["platform"])}'
                           f'{self.link(j["content_id"], j["topic"])}{badge(job_state(j))}</li>' for j in upcoming)
        timeline = (f'<ul class="timeline">{timeline}</ul>' if timeline else
                    empty("Chưa có bài nào chờ đăng.", "/portal/ideas", "Tạo nội dung")
                    if can("content.create") else empty("Chưa có bài nào chờ đăng."))
        meters = ""
        for p in PLATFORMS:
            used = db.one("select count(*) n from job where platform=? and done_at>?", p, t - 86400)["n"]
            width = min(100, used * 100 // cfg.caps[p]) if cfg.caps[p] else 100
            state = "" if p in cfg.enabled_platforms() else ' <small class="muted">chưa cấu hình</small>'
            meters += (f'<div class="meter"><span>{chip(p)}{state}</span><b>{used}/{cfg.caps[p]}</b>'
                       f'<div class="bar"><u style="width:{width}%"></u></div></div>')
        ready = card("Sẵn sàng vận hành", setup, aside=f'<span class="badge">{done}/{len(checks)}</span>')
        body = (f'<div class="pipeline">{pipeline}</div><div class="cols"><div>'
                + f'<div id="todo">{card("Cần bạn xử lý", todo)}</div>' + card("Sắp đăng", timeline) + "</div><div>"
                + (ready if can("settings.manage") else "") + card("Hạn mức 24 giờ", meters) + "</div></div>")
        return "Tổng quan", body, bool(count(*BUSY))

    # --- Ý tưởng ---

    def ideas(self):
        items = [x for x in self.contents() if x[2] in ("idea", "scripting", "rendering")][::-1]
        rows = ""
        for c, _, state in items:
            actions = '<div class="spinner"></div>'
            if state == "idea":
                actions = ((button(f"/portal/video/{c['id']}/write", "Viết & dựng ngay", "primary")
                            if self.access.on("content.produce", c) else "")
                           + (button(f"/portal/video/{c['id']}/delete", "Xóa", "danger", "Xóa ý tưởng này?")
                              if self.access.on("content.delete", c) else ""))
            note = f'<small class="bad">{esc(c["error"])[:160]}</small>' if c["error"] else ""
            rows += (f'<li><div>{self.link(c["id"], c["topic"])}<small>{esc(c["material"][:120])}</small>{self.by(c)}{note}</div>'
                     f'{badge(state)}<div class="actions">{actions}</div></li>')
        add = ('<form method="post" action="/portal/ideas/add"><label>Chủ đề (mỗi dòng một ý tưởng)'
               '<textarea name="topics" required rows="4" placeholder="5 mẹo tiết kiệm điện mùa hè"></textarea></label>'
               '<label>Tư liệu nguồn (AI chỉ dùng dữ kiện ở đây)<textarea name="material" rows="5"></textarea></label>'
               '<button class="btn primary">Thêm ý tưởng</button></form>')
        queue = f'<ul class="todo">{rows}</ul>' if rows else empty("Chưa có ý tưởng nào.")
        queue = card("Hàng chờ", queue, aside=f"<span class=badge>{len(items)}</span>")
        body = (f'<div class="cols even"><div>{card("Thêm ý tưởng", add)}</div><div>{queue}</div></div>'
                if self.access.can("content.create") else queue)
        return "Ý tưởng", body, any(state in BUSY for _, _, state in items)

    # --- Video ---

    def videos(self, status="", q=""):
        chosen = status if status in FILTERS else ""
        items = [x for x in self.contents() if x[2] != "idea"]
        totals = {s: sum(s in ("", x[2]) for x in items) for s in FILTERS}
        tabs = "".join(f'<a class="tab {"here" if s == chosen else ""}" href="/portal/videos{"?status=" + s if s else ""}">'
                       f'{STATUS.get(s, "Tất cả")} <em>{totals[s]}</em></a>' for s in FILTERS)
        needle = q.strip().lower()
        shown = [x for x in items if chosen in ("", x[2]) and needle in x[0]["topic"].lower()][:48]
        tiles = ""
        for c, jobs, state in shown:
            media = (f'<video muted preload="metadata" src="/media/{esc(c["video"])}#t=0.5"></video>'
                     if c["video"] else icon("film"))
            tiles += (f'<a class="tile" href="/portal/video/{c["id"]}"><div class="thumb">{media}</div>'
                      f'<strong>#{c["id"]} {esc(c["topic"])}</strong><div>{badge(state)}'
                      f'{"".join(chip(j["platform"]) for j in jobs)}</div><small>{self.when(c["created_at"])}</small>{self.by(c)}</a>')
        grid = f'<div class="tiles">{tiles}</div>' if tiles else empty("Không có video nào ở mục này.")
        search = (f'<form method="get" action="/portal/videos" class="search"><input type="hidden" name="status" value="{chosen}">'
                  f'<input type="search" name="q" value="{esc(q)}" placeholder="Tìm theo chủ đề…"></form>')
        upload = ('<form data-upload="/portal/upload/video"><label>File MP4 dọc 9:16, 3-90 giây'
                  '<input type="file" name="file" accept="video/mp4" required></label>'
                  '<label>Caption<textarea name="caption" rows="3" required></textarea></label>'
                  '<label class="row"><input type="checkbox" name="ai"> Video do AI tạo (gắn nhãn AI)</label>'
                  '<progress max="100" value="0" hidden></progress>'
                  '<button class="btn primary">Tải lên</button></form>')
        body = (f'<div class="toolbar"><nav class="tabs">{tabs}</nav>{search}</div>{grid}'
                + (f'<div id="upload">{card("Tải video dựng sẵn", upload)}</div>' if self.access.can("content.create") else ""))
        return "Video", body, any(state in BUSY for _, _, state in shown)

    def detail(self, content_id):
        c = self.service.get(content_id)
        owner = self.db.one("select name from account where id=?", c["owner_id"])
        c["owner"], on = owner and owner["name"], self.access.on
        cid, status = c["id"], c["status"]
        script = json.loads(c["script"]) if c["script"] else {}
        jobs = self.db.all("select * from job where content_id=? order by id", cid)
        state = stage(c, jobs)
        base = f"/portal/video/{cid}"
        head = (stepper(state, "scenes" in script)
                + (f'<p class="alert bad">{esc(c["error"])}</p>' if c["error"] else "")
                + f'<div class="actions">{self.content_actions(c, jobs)}</div>')
        top = card(f"#{cid} {esc(c['topic'])}", head, aside=badge(state) + self.by(c))
        left, right = "", ""
        if c["video"]:
            left = card("Xem trước", f'<video controls preload="metadata" src="/media/{esc(c["video"])}"></video>')
        elif status in BUSY:
            left = card("Đang sản xuất", '<div class="making"><div class="spinner big"></div>'
                        "<p>Video sẽ hiện ở đây. Trang tự cập nhật.</p></div>")
        flags = "".join(f"<li>{esc(f)}</li>" for f in script.get("fact_flags", []))
        if flags and status == "review":  # chỉ cần trước khi duyệt
            right += card("⚠ Cần kiểm chứng trước khi duyệt", f"<ul>{flags}</ul>", "warn")
        if status == "review" and not on("content.approve", c):
            captions = "".join(f'<li class="job">{chip(p)}<p class="caption">{esc(text)}</p></li>'
                               for p, text in script.get("captions", {}).items())
            right += card("Đang chờ quản trị viên duyệt", f'<p class="muted">Caption dự kiến:</p><ul class="jobs">{captions}</ul>')
        elif status == "review":
            right += card("Duyệt và đăng", self.publish_form(base + "/approve", self.cfg.enabled_platforms(),
                                                             script, "Duyệt và ", c["video"]))
        if jobs:
            rows = "".join(
                f'<li class="job"><div class="jobhead">{chip(j["platform"])}<time>{self.when(j["scheduled_at"])}</time>'
                f'{badge(job_state(j))}</div>' + (f'<small>{esc(j["error"])[:200]}</small>' if j["error"] else "")
                + self.caption_box(j, cid, on("schedule.manage", c))
                + f'<div class="actions">{self.job_actions(j, cid) if on("schedule.manage", c) else ""}</div></li>'
                for j in jobs)
            right += card("Bài đăng", f'<ul class="jobs">{rows}</ul>')
        if status == "approved" and on("content.approve", c):
            rest = [p for p in self.cfg.enabled_platforms() if p not in {j["platform"] for j in jobs}]
            if rest:
                right += card("Đăng thêm nền tảng", self.publish_form(base + "/platforms", rest, script))
        if status in ("review", "failed", "rejected") and "scenes" in script and on("content.produce", c):
            scenes = "".join(f'<label>Cảnh {i + 1}<textarea name="voiceover" rows="2">{esc(s["voiceover"])}</textarea></label>'
                             for i, s in enumerate(script["scenes"]))
            right += card("Lời đọc", f'<form method="post" action="{base}/script">{scenes}'
                          '<label>Thêm cảnh (để trống nếu không cần)<textarea name="voiceover" rows="2"></textarea></label>'
                          '<button class="btn">Lưu và dựng lại video</button></form>')
        if status in ("idea", "failed") and "muse" not in script and on("content.create", c):
            right += card("Sửa ý tưởng", f'<form method="post" action="{base}/update"><label>Chủ đề'
                          f'<input type="text" name="topic" required value="{esc(c["topic"])}"></label><label>Tư liệu'
                          f'<textarea name="material" rows="5">{esc(c["material"])}</textarea></label>'
                          '<button class="btn">Lưu</button></form>')
        body = top + (f'<div class="cols detail"><div class="sticky">{left}</div><div>{right}</div></div>'
                      if left else right)
        busy = status in BUSY or any(map(moving, jobs))
        return f"Video #{cid}", body, busy

    def publish_form(self, action, platforms, script, prefix="", seen=""):
        if not platforms:
            if not self.access.can("settings.manage"):
                return empty("Chưa cấu hình nền tảng nào. Nhờ quản trị viên cấu hình.")
            return empty("Chưa cấu hình nền tảng nào.", "/portal/settings#facebook", "Mở Cấu hình")
        fields = f'<input type="hidden" name="video" value="{esc(seen)}">' if seen else ""
        for p in platforms:
            note = " <small class=muted>chỉ vào hộp nháp</small>" if p == "tiktok" else ""
            fields += (f'<fieldset><label class="row"><input type="checkbox" name="platform" value="{p}" checked> '
                       f'{chip(p)}{note}</label><textarea name="caption_{p}" rows="4" maxlength="2200">'
                       f'{esc(script.get("captions", {}).get(p) or script.get("captions", {}).get("facebook"))}</textarea></fieldset>')
        # Nút lên lịch đứng trước để phím Enter không bao giờ thành đăng ngay.
        name = lambda text: (prefix + text).capitalize()
        return (f'<form method="post" action="{action}">{fields}'
                f'<div class="when"><label>Giờ đăng (UTC{self.cfg.tz_offset:+g}){self.time_input()}</label>'
                f'<button class="btn" name="mode" value="schedule">{name("đăng theo lịch")}</button></div>'
                '<p class="or">hoặc</p>'
                '<button class="btn primary" name="mode" value="now" formnovalidate '
                f'data-confirm="Đăng ngay lên các nền tảng đã chọn?">{name("đăng ngay")}</button></form>')

    def caption_box(self, j, content_id, allowed=True):
        editable = allowed and job_state(j) == "queued" and not j["publish_sent"] and not j["platform_ref"]
        if not editable:
            return f'<details><summary>Caption</summary><p class="caption">{esc(j["caption"])}</p></details>'
        return (f'<details><summary>Sửa caption</summary><form method="post" action="/portal/job/{j["id"]}/caption">'
                f'<input type="hidden" name="content" value="{content_id}">'
                f'<textarea name="caption" rows="4" maxlength="2200" required>{esc(j["caption"])}</textarea>'
                '<button class="btn">Lưu caption</button></form></details>')

    def content_actions(self, c, jobs):
        base, status, out = f"/portal/video/{c['id']}", c["status"], ""
        on = self.access.on
        if status == "idea" and on("content.produce", c):
            out += button(base + "/write", "Viết & dựng ngay", "primary")
        paid = self.muse_retry_cost(c)
        if status == "failed" and on("content.produce", c) and (paid is None or self.access.can("muse.create")):
            if paid is None:
                out += button(base + "/retry", "Thử lại", "primary")
            elif paid:
                out += button(base + "/retry", "Tạo lại (tính phí)", "primary",
                              f"Gửi lệnh mới cho MUSE, phí khoảng {paid:.2f} USD. Đã kiểm tra dev.meta.ai chưa?")
            else:
                out += button(base + "/retry", "Kiểm tra lại (miễn phí)", "primary")
        if status == "review" and on("content.approve", c):
            out += button(base + "/reject", "Từ chối", "danger", "Từ chối video này?",
                          '<input type="text" name="reason" maxlength="500" placeholder="Lý do, cần sửa gì" aria-label="Lý do từ chối">')
        if status == "rejected" and c["video"] and on("content.approve", c):
            out += button(base + "/restore", "Khôi phục để duyệt lại", "primary")
        if status == "approved" and on("content.approve", c) and all(j["status"] in ("cancelled", "failed") and not j["publish_sent"] for j in jobs):
            out += button(base + "/back", "Đưa về chờ duyệt")
        if status in ("idea", "review", "rejected", "failed") and not jobs and on("content.delete", c):
            out += button(base + "/delete", "Xóa", "danger", "Xóa hẳn nội dung này?")
        return out

    def muse_retry_cost(self, c):
        """None: không phải video MUSE. 0: chỉ hỏi lại. Số khác: phí đặt mới."""
        data = json.loads(c["script"]) if c["script"] else {}
        if "muse" not in data:
            return None
        row = self.db.one("select * from muse where content_id=? order by id desc limit 1", c["id"])
        if row and row["video_id"] and not row["dead"]:
            return 0
        return data["muse"]["seconds"] * muse.PRICE_PER_SECOND

    def muse_page(self):
        cfg = self.cfg
        items = [x for x in self.contents() if x[0]["script"] and "muse" in json.loads(x[0]["script"])]
        used = self.db.one("select count(*) n from muse where sent_at>?", now() - 86400)["n"]
        last = self.db.one("select value from kv where key='last_muse_tick'")
        warn, admin = "", self.access.can("settings.manage")
        if admin and (not last or now() - float(last["value"]) > 600):
            warn = ('<p class="alert bad">n8n chưa gọi bước lấy video MUSE. Nhập lại workflow và bật Publish, '
                    'nếu không video sẽ không về.</p>')
        if not cfg.muse_key:
            form = (empty("Nhập Meta Model API key trong Cấu hình trước.", "/portal/settings#muse", "Mở Cấu hình")
                    if admin else empty("Chưa có khóa MUSE. Nhờ quản trị viên cấu hình."))
        else:
            form = ('<form method="post" action="/portal/muse/create" data-confirm="Gửi cho MUSE? Phí khoảng 0.80 USD."><label>Mô tả video (cảnh, nhân vật, lời thoại đặt trong ngoặc kép)'
                    '<textarea name="prompt" rows="6" maxlength="4000" required placeholder="Bà ngoại nấu canh chua '
                    'trong bếp quê, nắng chiều, máy quay đẩy chậm"></textarea></label>'
                    f'<label>Độ dài (giây)<input type="number" name="seconds" value="10" min="{muse.MIN_SECONDS}" '
                    f'max="{muse.MAX_SECONDS}" data-price="{muse.PRICE_PER_SECOND}" required>'
                    '<small>Phí ước tính: <b class="cost">0.80</b> USD</small></label>'
                    '<label>Caption đăng bài (dòng đầu là tiêu đề YouTube)<textarea name="caption" rows="3" '
                    'maxlength="2200" required></textarea></label><button class="btn primary">Tạo video</button></form>'
                    '<p><small>Khung dọc 9:16, 720p, có âm thanh. Meta không công bố hỗ trợ tiếng Việt, hãy nghe kỹ '
                    'lời thoại trước khi duyệt. Người nổi tiếng và nhân vật hãng phim bị chặn.</small></p>')
        rows = "".join(
            f'<li><div>{self.link(c["id"], c["topic"])}<small>{esc(c["error"])[:200]}</small></div>{badge(state)}'
            f'<a class="btn" href="/portal/video/{c["id"]}">Mở</a></li>' for c, _, state in items[:30])
        listing = f'<ul class="todo">{rows}</ul>' if rows else empty("Chưa có video MUSE nào.")
        body = (warn + f'<div class="cols even"><div>{card("Tạo video bằng MUSE", form)}</div><div>'
                + card("Video đã đặt", listing, aside=f'<span class="badge">{used}/{cfg.muse_max} trong 24 giờ</span>')
                + "</div></div>")
        return "Video MUSE", body, any(state in MAKING for _, _, state in items)

    def job_actions(self, j, content_id):
        base, extra = f"/portal/job/{j['id']}", f'<input type="hidden" name="content" value="{content_id}">'
        if job_state(j) == "queued" and not j["publish_sent"]:
            picker = extra + self.time_input(j["scheduled_at"])
            return (button(base + "/now", "Đăng ngay", "primary", "Đăng ngay bây giờ?", extra)
                    + button(base + "/reschedule", "Đăng theo lịch", "", "", picker)
                    + button(base + "/cancel", "Hủy", "danger", "Hủy bài đăng này?", extra))
        if j["status"] == "cancelled":
            if j["scheduled_at"] > now():
                return button(base + "/restore", "Khôi phục", "", "", extra)
            return button(base + "/restore", "Khôi phục theo giờ mới", "", "", extra + self.time_input())
        if j["status"] == "inbox":
            return button(base + "/confirm", "Tôi đã đăng trên TikTok", "primary", "", extra)
        if j["status"] in ("failed", "needs_check"):
            return (button(base + "/published", "Đã thấy trên trang", "", "Xác nhận bài đã đăng?", extra)
                    + button(base + "/retry", "Đăng lại", "danger",
                             "Chỉ đăng lại khi đã kiểm tra bài CHƯA có trên trang. Tiếp tục?", extra))
        return ""

    # --- Lịch, ảnh nền, cấu hình, nhật ký ---

    def schedule(self):
        items = self.db.all("select j.*,c.topic from job j join content c on c.id=j.content_id "
                            "order by case when j.status in ('queued','working') then 0 else 1 end, "
                            "case when j.status in ('queued','working') then j.scheduled_at else -j.scheduled_at end "
                            "limit 1000")
        contents = {c["id"]: c for c, _, _ in self.contents()}
        items = [j for j in items if j["content_id"] in contents][:100]
        manage = self.access.can("schedule.manage")
        groups = {}
        for j in items:
            if j["status"] in ("failed", "needs_check", "inbox"):
                key = "Cần bạn xử lý" if manage else "Chờ quản trị viên xử lý"
            elif j["status"] in ("queued", "working"):
                key = "Sắp đăng"
            else:
                key = "Lịch sử"
            groups.setdefault(key, []).append(
                f'<li class="job"><div class="jobhead"><time>{self.when(j["scheduled_at"])}</time>{chip(j["platform"])}'
                f'{self.link(j["content_id"], j["topic"])}{badge(job_state(j))}</div>'
                + (f'<small>{esc(j["error"])[:200]}</small>' if j["error"] else "")
                + f'<div class="actions">{self.job_actions(j, 0) if manage else ""}</div></li>')
        body = "".join(card(key, f'<ul class="jobs">{"".join(groups[key])}</ul>')
                       for key in ("Cần bạn xử lý", "Chờ quản trị viên xử lý", "Sắp đăng", "Lịch sử") if key in groups)
        body = body or empty("Chưa có lịch đăng nào.", "/portal/videos?status=review", "Xem video chờ duyệt")
        return "Lịch đăng", body, any(map(moving, items))

    def assets(self):
        tiles = ""
        for p in video.assets(self.cfg):
            kind = "Ảnh" if p.suffix.lower() in video.IMAGES else "Clip"
            tiles += (f'<div class="tile"><div class="thumb short">{icon("image")}</div><strong>{esc(p.name)}</strong>'
                      f'<small>{kind} · {p.stat().st_size / 1e6:.1f} MB</small>'
                      + (button("/portal/assets/delete", "Xóa", "danger", "Xóa file này?",
                               f'<input type="hidden" name="name" value="{esc(p.name)}">')
                         if self.access.can("assets.delete") else "") + "</div>")
        upload = ('<form data-upload="/portal/upload/asset"><label class="drop">Kéo thả hoặc chọn ảnh, clip '
                  '(jpg, png, webp, mp4, mov, webm)'
                  '<input type="file" name="file" required accept=".jpg,.jpeg,.png,.webp,.mp4,.mov,.webm"></label>'
                  '<progress max="100" value="0" hidden></progress><button class="btn primary">Tải lên</button></form>'
                  '<p><small>Chỉ dùng hình bạn có quyền sử dụng. Tối đa 200 MB.</small></p>')
        library = f'<div class="tiles">{tiles}</div>' if tiles else empty("Chưa có file. Video sẽ dùng nền một màu.")
        return "Ảnh nền", (card("Tải lên", upload) if self.access.can("assets.upload") else "") + card("Thư viện", library), False

    def voice_list(self, tab="", page="", gender="", q=""):
        cfg = self.cfg
        if not cfg.tts_key:
            return "Giọng đọc", empty("Nhập ElevenLabs API key trong Cấu hình trước.",
                                      "/portal/settings#tts", "Mở Cấu hình"), False
        tab = "mine" if tab == "mine" else ""
        page = int(page) if page.isdigit() and len(page) < 4 else 0
        gender = gender if gender in ("male", "female") else ""
        tabs = "".join(f'<a class="tab {"here" if k == tab else ""}" href="/portal/voices{"?tab=" + k if k else ""}">{n}</a>'
                       for k, n in (("", "Thư viện tiếng Việt"), ("mine", "Giọng của tôi")))
        search = ""
        if not tab:
            options = "".join(f'<option value="{v}"{" selected" if v == gender else ""}>{n}</option>'
                              for v, n in (("", "Mọi giới tính"), ("female", "Nữ"), ("male", "Nam")))
            search = (f'<form method="get" action="/portal/voices" class="search inline"><select name="gender">{options}</select>'
                      f'<input type="search" name="q" value="{esc(q)}" placeholder="Tìm tên giọng…">'
                      '<button class="btn">Lọc</button></form>')
        head = f'<div class="toolbar"><nav class="tabs">{tabs}</nav>{search}</div>'
        try:
            items, more = voices.mine(cfg) if tab else voices.library(cfg, page, gender, q.strip())
        except ApiError as exc:
            message = ("API key chưa có quyền đọc Voices. Vào ElevenLabs, sửa quyền của key rồi thử lại."
                       if "-> 401" in str(exc) or "-> 403" in str(exc) else "Không lấy được danh sách giọng.")
            return "Giọng đọc", head + f'<p class="alert bad">{message}<br><small>{esc(exc)[:300]}</small></p>', False
        tiles = ""
        names = {"male": "Nam", "female": "Nữ"}
        for v in items:
            using = v["id"] == cfg.tts_voice
            tags = " · ".join(esc(x) for x in (names.get(v["gender"], v["gender"]), v["accent"], v["use"]) if x)
            paid = ' <span class="badge warn">cần gói trả phí</span>' if v["free"] is False else ""
            player = (f'<audio controls preload="none" src="{esc(v["preview"])}"></audio>' if v["preview"]
                      else '<small>Không có đoạn nghe thử</small>')
            owner = "" if v["added"] else v["owner"]
            choose = ('<span class="badge ok">✓ Đang dùng</span>' if using else button(
                "/portal/voices/choose", "Chọn giọng này", "primary", "",
                f'<input type="hidden" name="voice" value="{esc(v["id"])}">'
                f'<input type="hidden" name="owner" value="{esc(owner)}">'
                f'<input type="hidden" name="name" value="{esc(v["name"])}">'))
            tiles += (f'<div class="tile voice{" using" if using else ""}"><strong>{esc(v["name"])}</strong>'
                      f"<small>{tags}{paid}</small><small>{esc(v['description'])[:160]}</small>{player}{choose}</div>")
        grid = f'<div class="tiles wide">{tiles}</div>' if tiles else empty("Không tìm thấy giọng nào.")
        pages = ""
        if not tab and (page or more):
            base = {"gender": gender, "q": q}
            if page:
                pages += f'<a class="btn" href="/portal/voices?{esc(urlencode({**base, "page": page - 1}))}">‹ Trước</a>'
            pages += f'<span class="muted">Trang {page + 1}</span>'
            if more:
                pages += f'<a class="btn" href="/portal/voices?{esc(urlencode({**base, "page": page + 1}))}">Sau ›</a>'
        note = f'<p class="muted">Giọng đang dùng: <b>{esc(cfg.tts_voice) or "chưa chọn"}</b></p>'
        body = head + note + grid + f'<div class="actions">{pages}</div>'
        return "Giọng đọc", f'<div id="voice-picker">{body}</div>', False

    def settings_form(self):
        cfg, cards, anchors = self.cfg, "", ""
        for name, title, color, keys in settings.GROUPS:
            ok = settings.ready(cfg, name)
            state = "" if name == "limits" else (
                f'<span class="badge {"ok" if ok else ""}">{"Đã cấu hình" if ok else "Chưa cấu hình"}</span>')
            test = "" if name == "limits" else (
                f'<div class="test"><button type="button" class="btn" data-test="{name}">Kiểm tra kết nối</button>'
                '<span class="result" role="status"></span></div>')
            fields = "".join(self.setting_field(k) for k in keys)
            anchors += f'<a class="tab" href="#{name}">{title}{" ✓" if ok and name != "limits" else ""}</a>'
            if name == "tts":
                fields += ('<p><a class="btn primary" href="/portal/voices" data-picker>🎧 Nghe thử và chọn giọng</a></p>'
                           if cfg.tts_key else '<p class="muted">Lưu API key để chọn giọng từ danh sách.</p>')
            cards += (f'<section class="card" id="{name}" style="border-top:3px solid {color}"><header><h2>{title}</h2>'
                      f"{state}</header>{fields}{test}</section>")
        body = (f'<div class="toolbar"><nav class="tabs">{anchors}</nav></div>'
                '<p class="muted">Khóa bí mật chỉ nhập được, không hiển thị lại. Ô để trống thì giữ nguyên. '
                'Lưu trước khi kiểm tra kết nối.</p>'
                f'<form method="post" action="/portal/settings"><div class="masonry">{cards}</div>'
                '<div class="savebar"><button class="btn primary">Lưu thay đổi</button></div></form>')
        return "Cấu hình", body, False

    def setting_field(self, key):
        _, label, kind, _, hint = settings.FIELDS[key]
        value = settings.value_of(self.cfg, key)
        if kind == "secret":
            saved = f"Đã lưu ••••{esc(value[-4:])}" if value else "Chưa có"
            control = (f'<span class="secret"><input type="password" name="{key}" autocomplete="new-password" '
                       f'placeholder="{saved}"><button type="button" class="btn eye">Hiện</button></span>')
        elif kind == "select":
            names = {"on": "Bật", "off": "Tắt"}
            options = "".join(f'<option value="{o}"{" selected" if o == value else ""}>{names.get(o, o)}</option>'
                              for o in settings.CHOICES[key])
            control = f'<select name="{key}">{options}</select>'
        elif kind == "textarea":
            control = f'<textarea name="{key}" rows="3" maxlength="1000">{esc(value)}</textarea>'
        else:
            control = (f'<input type="{"number" if kind == "number" else "text"}" name="{key}" value="{esc(value)}" '
                       'autocomplete="off">')
        clear = (f'<label class="row clear"><input type="checkbox" name="clear_{key}"> Xóa giá trị</label>'
                 if value and kind in ("secret", "text", "textarea") else "")
        return f'<label>{label}{control}<small>{esc(hint)}</small></label>{clear}'

    def logs(self):
        rows = "".join(
            f'<li class="{"err" if e["level"] == "error" else ""}"><time>{self.when(e["at"])}</time>'
            f'<span>{esc(e["message"])}</span><small>{esc(e["actor"] or "hệ thống")}</small>'
            + (f'<a href="/portal/video/{e["content_id"]}">#{e["content_id"]}</a>' if e["content_id"] else "") + "</li>"
            for e in self.db.all("select * from event order by id desc limit 200"))
        last = self.db.one("select value from kv where key='last_tick'")
        seen = self.when(float(last["value"])) if last else "chưa lần nào"
        feed = f'<ul class="timeline logs">{rows}</ul>' if rows else empty("Chưa có hoạt động nào.")
        return "Nhật ký", card("Hoạt động gần đây", f"<p>n8n gọi ứng dụng lần cuối: <b>{seen}</b></p>" + feed), False

    # --- tài khoản và phân quyền ---

    def account(self):
        user = self.access.user
        info = (f'<p>Tên đăng nhập: <b>{esc(user["username"])}</b></p><p>Họ tên: <b>{esc(user["name"])}</b></p>'
                f'<p>Vai trò: <b>{perms.ROLES[user["role"]]}</b></p>')
        if user["id"] == ROOT_ID:
            form = '<p class="muted">Mật khẩu của quản trị viên gốc là REVIEW_PASSWORD trong file .env trên máy chủ.</p>'
        else:
            form = ('<p class="alert">Bạn đang dùng mật khẩu tạm. Hãy đổi mật khẩu để bắt đầu.</p>' if user["must_change"] else "")
            form += ('<form method="post" action="/portal/account/password">'
                     '<label>Mật khẩu hiện tại<input type="password" name="old" autocomplete="current-password" required></label>'
                     '<label>Mật khẩu mới (ít nhất 10 ký tự)<input type="password" name="new" minlength="10" maxlength="128" '
                     'autocomplete="new-password" required></label>'
                     '<label>Nhập lại mật khẩu mới<input type="password" name="again" minlength="10" maxlength="128" '
                     'autocomplete="new-password" required></label><button class="btn primary">Đổi mật khẩu</button></form>')
        return "Tài khoản", (f'<div class="cols even"><div>{card("Đổi mật khẩu", form)}</div>'
                             f'<div>{card("Thông tin", info)}</div></div>'), False

    def users(self):
        rows = ""
        accounts = self.db.all("select a.*, (select count(*) from content where owner_id=a.id) made from account a order by id")
        for a in accounts:
            base = f"/portal/users/{a['id']}"
            state = ('<span class="badge bad">Đã khóa</span>' if not a["active"] else
                     '<span class="badge warn">Chưa đổi mật khẩu tạm</span>' if a["must_change"] else
                     '<span class="badge ok">Hoạt động</span>')
            if a["id"] == ROOT_ID:
                actions = '<small>Quản lý bằng file .env</small>'
            elif a["id"] == self.access.user["id"]:
                actions = '<small>Tài khoản của bạn</small>'
            else:
                other = "user" if a["role"] == "admin" else "admin"
                actions = (button(base + "/role", f"Chuyển thành {perms.ROLES[other]}", "",
                                  f"Chuyển {a['username']} thành {perms.ROLES[other]}?",
                                  f'<input type="hidden" name="role" value="{other}">')
                           + (button(base + "/lock", "Khóa", "danger", f"Khóa {a['username']}? Người này bị đăng xuất ngay.")
                              if a["active"] else button(base + "/unlock", "Mở khóa", "primary"))
                           + '<details><summary>Đặt lại mật khẩu</summary>'
                           + button(base + "/password", "Đặt lại", "", f"Đặt lại mật khẩu của {a['username']}?",
                                    '<input type="text" name="password" minlength="10" maxlength="128" required '
                                    'autocomplete="off" placeholder="Mật khẩu tạm" aria-label="Mật khẩu tạm">') + "</details>")
            rows += (f'<li class="job"><div class="jobhead"><b>{esc(a["name"])}</b><span class="muted">{esc(a["username"])}</span>'
                     f'<span class="badge info">{perms.ROLES[a["role"]]}</span>{state}</div>'
                     f'<small>{a["made"]} nội dung · đăng nhập lần cuối: {self.when(a["last_login"]) or "chưa lần nào"}</small>'
                     f'<div class="actions">{actions}</div></li>')
        roles = "".join(f'<option value="{k}">{v}</option>' for k, v in reversed(perms.ROLES.items()))
        add = ('<form method="post" action="/portal/users/add">'
               '<label>Tên đăng nhập<input type="text" name="username" required minlength="3" maxlength="32" autocomplete="off" '
               'autocapitalize="none" placeholder="lan.nguyen"></label>'
               '<label>Họ tên<input type="text" name="name" required maxlength="80" autocomplete="off"></label>'
               f'<label>Vai trò<select name="role">{roles}</select></label>'
               '<label>Mật khẩu tạm (ít nhất 10 ký tự)<input type="text" name="password" required minlength="10" maxlength="128" '
               'autocomplete="off"><small>Người dùng phải tự đổi ở lần đăng nhập đầu.</small></label>'
               '<button class="btn primary">Tạo tài khoản</button></form>')
        listing = card("Danh sách", f'<ul class="jobs">{rows}</ul>', aside=f'<span class="badge">{len(accounts)}</span>')
        return "Người dùng", f'<div class="cols"><div>{listing}</div><div>{card("Thêm tài khoản", add)}</div></div>', False

    def permissions(self):
        now_on, rows, last = perms.matrix(self.db), "", ""
        for key, (group, label, note, _, editable) in perms.PERMS.items():
            if group != last:
                rows, last = rows + f'<tr class="group"><th colspan="3">{group}</th></tr>', group
            box = (f'<input type="checkbox" name="perm" value="{key}" aria-label="Người dùng: {label}"'
                   f'{" checked" if now_on[key] else ""}>' if editable else '<span class="muted">Không bao giờ</span>')
            rows += f'<tr><td>{label}<small>{note}</small></td><td>✓</td><td>{box}</td></tr>'
        table = (f'<table class="matrix"><thead><tr><th>Chức năng</th><th>{perms.ROLES["admin"]}</th>'
                 f'<th>{perms.ROLES["user"]}</th></tr></thead><tbody>{rows}</tbody></table>')
        body = ('<p class="muted">Tích để bật quyền cho mọi tài khoản vai trò Người dùng. Có hiệu lực ngay. Ai cũng xem được '
                'tổng quan, video và lịch đăng của chính mình.</p>'
                f'<form method="post" action="/portal/permissions">{table}'
                '<div class="savebar"><button class="btn primary">Lưu ma trận</button></div></form>')
        return "Phân quyền", card("Ma trận phân quyền", body), False
