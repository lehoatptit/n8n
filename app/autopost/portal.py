"""Giao diện quản trị /portal. Trả HTML; mọi thay đổi đi qua Service."""
import hashlib
import html
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode

from . import lipsync, muse, perms, settings, take, trial, video, voices
from .core import ROOT_ID, ApiError, now
from .explain import explain
from .service import Rejected, job_state, stage
from .theme import SHELL, icon

STATUS = {"idea": "Ý tưởng", "scripting": "AI đang viết", "rendering": "Đang dựng", "rendering_import": "Đang nhập",
          "review": "Chờ duyệt", "approved": "Đã duyệt", "rejected": "Từ chối", "failed": "Lỗi",
          "scheduled": "Chờ đăng", "problem": "Đăng lỗi", "done": "Đã đăng", "cancelled": "Đã hủy",
          "queued": "Chờ đăng", "working": "Đang đăng", "published": "Đã đăng", "inbox": "Nháp TikTok",
          "needs_check": "Cần kiểm tra", "making": "Đang dựng",
          "muse_wait": "Chờ gửi MUSE", "muse_sending": "Đang gửi MUSE", "muse_running": "MUSE đang tạo"}
TONE = {"review": "warn", "needs_check": "warn", "inbox": "warn", "failed": "bad", "problem": "bad",
        "published": "ok", "done": "ok", "scheduled": "info", "queued": "info", "approved": "ok",
        "scripting": "busy", "rendering": "busy", "rendering_import": "busy", "working": "busy",
        "muse_wait": "busy", "muse_sending": "busy", "muse_running": "busy"}
MAKING = ("muse_wait", "muse_sending", "muse_running")
PRODUCING = ("scripting", "rendering", "rendering_import", *MAKING)
BUSY = ("scripting", "rendering", "working", *MAKING)
# Phần việc đã xong khi đang sản xuất, theo bước (không phải thời gian còn lại).
PROGRESS = {"scripting": 30, "rendering": 65, "rendering_import": 50, "muse_wait": 10, "muse_sending": 20, "muse_running": 60}
CREATE = ("muse", "Tạo video", "plus")  # nút chính; đến giai đoạn 3 sẽ mở dự án mới
NAV = [("", [("", "Tổng quan", "home")]),
       ("Sáng tạo", [("projects", "Dự án video", "film"), ("muse", "Video MUSE", "spark"), ("ideas", "Ý tưởng", "bulb")]),
       ("Thư viện", [("videos", "Video", "stack"), ("clips", "Cảnh quay", "camera"), ("assets", "Ảnh nền", "image"), ("voices", "Giọng đọc", "mic")]),
       ("Xuất bản", [("schedule", "Lịch đăng", "calendar")]),
       ("Quản trị", [("settings", "Cấu hình", "gear"), ("lipsync", "Thử khớp miệng", "mic"), ("logs", "Nhật ký", "list"), ("users", "Thành viên", "users")])]
TABBAR = [("", "Tổng quan", "home"), ("videos", "Video", "stack"), CREATE, ("schedule", "Lịch đăng", "calendar")]
PLATFORMS = ("facebook", "instagram", "tiktok", "youtube")
NAMES = {"facebook": "Facebook", "instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube"}
MARKS = {"facebook": "f", "instagram": "Ig", "tiktok": "Tk", "youtube": "Yt"}
FILTERS = ["", "review", "problem", "scheduled", "making", "done", "rejected", "inbox", "failed"]
DAYS = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]
LONG_DAYS = ["Thứ hai", "Thứ ba", "Thứ tư", "Thứ năm", "Thứ sáu", "Thứ bảy", "Chủ nhật"]
SECTIONS = {  # thứ tự và lời giới thiệu các mục trong Cấu hình
    "ai": "Claude viết lời đọc và caption từ ý tưởng của bạn.", "tts": "ElevenLabs đọc kịch bản thành tiếng.",
    "muse": "Meta MUSE quay video từ mô tả, tính phí theo giây.", "fal": "LatentSync trên fal.ai sửa miệng nhân vật theo giọng đọc.",
    "facebook": "Đăng Reels lên Facebook Page.",
    "instagram": "Đăng Reels lên tài khoản Instagram gắn với Page.", "tiktok": "Gửi video vào hộp nháp TikTok.",
    "youtube": "Đăng YouTube Shorts.", "telegram": "Nhận tin khi có video chờ duyệt hoặc bài lỗi.",
    "limits": "Giới hạn số bài và kịch bản trong 24 giờ."}
MODELS = {"claude-haiku-5-5": ("Haiku", "Rẻ nhất"), "claude-sonnet-5-6": ("Sonnet", "Cân bằng"),
          "claude-opus-5-6": ("Opus", "Viết tốt nhất")}
USING = {"": "Đang dùng cho video tạo từ Ý tưởng", "trial": "Đang dùng để đọc thử", "take": "Đang dùng cho video nhân vật"}
CHOOSE = {"": "/portal/voices/choose", "trial": "/portal/lipsync/choose", "take": "/portal/muse/choose"}
SHORT = 60  # số chữ của mô tả dùng tạm làm tên video
RETRY_ASK = "Chỉ đăng lại khi đã kiểm tra bài CHƯA có trên trang. Tiếp tục?"
LOG_KINDS = {"": "Tất cả", "error": "Chỉ lỗi", "post": "Đăng bài", "make": "Dựng video", "config": "Cấu hình"}
LOG_DAYS = {"1": "Hôm nay", "7": "7 ngày qua", "30": "30 ngày qua"}
JOB_WORDS = {"now": "đăng ngay {v} lên {p}", "reschedule": "Đổi giờ đăng {v} lên {p}", "cancel": "Hủy đăng {v} lên {p}",
             "restore": "Khôi phục lịch đăng {v} lên {p}", "người dùng chọn retry": "Yêu cầu đăng lại {v} lên {p}",
             "người dùng chọn published": "Xác nhận {v} đã có trên {p}", "người dùng xác nhận đã đăng": "Xác nhận {v} đã đăng trên {p}",
             "published": "Đã đăng {v} lên {p}", "inbox": "Đã gửi {v} vào hộp nháp {p}"}


def esc(value):
    return html.escape(str("" if value is None else value), quote=True)


def dot(text, tone=""):
    return f'<span class="st {tone}">{text}</span>'


def badge(status):
    return dot(STATUS.get(status, esc(status)), TONE.get(status, ""))


def chip(platform):
    """Biểu tượng vuông của nền tảng."""
    name = NAMES.get(platform, esc(platform))
    return f'<span class="pf {esc(platform)}" role="img" aria-label="{name}" title="{name}">{MARKS.get(platform, "?")}</span>'


def moving(job):
    """Bài đang đăng hoặc sắp đến giờ: trang phải tự cập nhật."""
    soon = now() + 120
    return job_state(job) == "working" or (job["status"] == "queued" and max(job["scheduled_at"], job["next_at"]) <= soon)


def button(action, label, cls="", confirm="", extra="", symbol=""):
    ask = f' data-confirm="{esc(confirm)}"' if confirm else ""
    return (f'<form method="post" action="{action}" class="inline"{ask}>{extra}'
            f'<button class="btn {cls}">{icon(symbol) if symbol else ""}{label}</button></form>')


def menu(label, body, cls="btn", name=""):
    """Hộp nhỏ bung ra khi bấm, không cần script."""
    title = f' aria-label="{name}" title="{name}"' if name else ""
    return f'<details class="menu"><summary class="{cls}"{title}>{label}</summary><div class="pop">{body}</div></details>'


def empty(text, href="", label=""):
    link = f'<a class="btn primary" href="{href}">{label}</a>' if href else ""
    return f'<div class="empty">{icon("inbox")}<p>{text}</p>{link}</div>'


def card(title, body, cls="", aside="", tag="section"):
    return f'<{tag} class="card {cls}"><header><h2>{title}</h2>{aside}</header>{body}</{tag}>'


def switch(name, on, label, value="on", extra=""):
    return (f'<input type="checkbox" class="switch" role="switch" name="{name}" value="{value}" aria-label="{esc(label)}"'
            f'{" checked" if on else ""}{extra}>')


def raw_box(raw, source="Phản hồi gốc"):
    return (f'<div class="raw"><header><b>{source}</b><button type="button" class="link" data-copy>{icon("copy")}Sao chép</button></header>'
            f'<code>{esc(raw)}</code></div>') if raw else ""


def initials(name):
    words = name.split()
    return esc("".join(w[0] for w in (words if len(words) < 2 else (words[0], words[1] if len(words) > 2 else words[-1]))).upper())


def avatar(name, seed):
    return f'<span class="avatar c{seed % 6}" aria-hidden="true">{initials(name)}</span>'


def script_of(content):
    return json.loads(content["script"]) if content["script"] else {}


def megabytes(size):
    return f"{size / 1e6:.1f} MB".replace(".", ",")


def title_of(c):
    """Tên riêng của video; video MUSE chưa đặt tên thì là mô tả rút gọn có dấu …"""
    if c["title"] or "muse" not in script_of(c):
        return c["title"] or c["topic"]
    text = " ".join((c["material"] or c["topic"]).split())
    return text if len(text) <= SHORT else text[:SHORT].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"


def usd(value):
    return f"{value:.2f}".replace(".", ",")


class Portal:
    NOW_NOTE = "Đang đăng ngay, kết quả sẽ hiện trên trang này"

    def __init__(self, service, access=None):
        self.access = access or perms.Access(service.db)
        self.service, self.db, self.cfg = service, service.db, service.cfg
        self.tz = timezone(timedelta(hours=self.cfg.tz_offset))
        self.heading = self.sub = self.tools = ""  # từng trang đặt tiêu đề, dòng phụ và nút ở góc phải
        self.bare = False  # trang toàn màn hình, không có menu

    # --- thời gian ---

    def local(self, ts):
        return datetime.fromtimestamp(ts, self.tz)

    def when(self, ts):
        return self.local(ts).strftime("%d/%m %H:%M") if ts else ""

    def clock(self, ts):
        """Giờ nếu là hôm nay, không thì kèm ngày."""
        return "" if not ts else self.local(ts).strftime("%H:%M" if self.day_gap(ts) == 0 else "%d/%m %H:%M")

    def day_gap(self, ts):
        return (self.local(ts).date() - self.local(now()).date()).days

    def friendly(self, ts):
        near = {0: "Hôm nay", 1: "Ngày mai", -1: "Hôm qua"}.get(self.day_gap(ts))
        return f"{near}, {self.local(ts):%H:%M}" if near else self.when(ts)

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

    def suggest_slot(self):
        """18:00 của ngày gần nhất chưa có bài nào vào giờ đó."""
        taken = {self.local(j["scheduled_at"]).strftime("%Y%m%d%H")
                 for j in self.db.all("select scheduled_at from job where status in ('queued','working')")}
        slot = self.local(now()).replace(hour=18, minute=0, second=0, microsecond=0)
        for _ in range(60):
            if slot.timestamp() > now() + 900 and slot.strftime("%Y%m%d%H") not in taken:
                break
            slot += timedelta(days=1)
        return slot.timestamp()

    def stamp(self, ts):
        return self.local(ts).strftime("%Y-%m-%dT%H:%M")

    def time_input(self, value=None):
        chosen = f' value="{self.stamp(value)}"' if value and value > now() else ""
        return (f'<input type="datetime-local" name="when" required min="{self.stamp(now())}"{chosen} '
                f'aria-label="Giờ đăng (UTC{self.cfg.tz_offset:+g})">')

    # --- mảnh dùng chung ---

    def link(self, content_id, text):
        return f'<a class="title" href="/portal/video/{content_id}">{esc(text)}</a>'

    def thumb(self, c, cls="", inner=""):
        """Hình dọc của nội dung; chưa có video thì là ô màu ghi chủ đề."""
        picture = f'<b>{esc(title_of(c)[:60])}</b>'
        if c["video"]:
            version = hashlib.sha256(c["video"].encode()).hexdigest()[:8]
            picture += f'<img loading="lazy" alt="" src="/portal/thumb/{c["id"]}?v={version}">'
        return f'<span class="thumb c{c["id"] % 6} {cls}">{picture}{inner}</span>'

    def contents(self):
        """Mọi nội dung người này được xem, kèm bài đăng và trạng thái thực."""
        jobs = {}
        for job in self.db.all("select * from job order by id"):
            jobs.setdefault(job["content_id"], []).append(job)
        rows = [c for c in self.db.all("select c.*, a.name owner from content c left join account a on a.id=c.owner_id "
                                       "order by c.id desc") if self.access.sees(c)]
        return [(c, jobs.get(c["id"], []), stage(c, jobs.get(c["id"], []))) for c in rows]

    def pending(self):
        """Video chờ duyệt mà người này duyệt được, cũ nhất trước."""
        return [c for c, _, state in reversed(self.contents()) if state == "review" and self.access.on("content.approve", c)]

    def error_times(self):
        return {r["content_id"]: r["at"] for r in self.db.all(
            "select content_id, max(at) at from event where level='error' and content_id is not null group by content_id")}

    def by(self, content):
        """Tên người tạo, chỉ hiện cho ai xem được nội dung của người khác."""
        return f'<small>Người tạo: {esc(content["owner"] or "Hệ thống")}</small>' if self.access.can("content.view_all") else ""

    def forbidden(self):
        return empty("Tài khoản của bạn không có quyền dùng chức năng này. Cần dùng thì nhờ quản trị viên bật quyền.",
                     "/portal", "Về Tổng quan")

    def fix_link(self, fault):
        if fault.section and self.access.can("settings.manage"):
            return f'<a class="btn" href="/portal/settings#{fault.section}">Mở Cấu hình</a>'
        return ""

    def upload_button(self, cls="", label="Tải video lên"):
        return (f'<a class="btn {cls}" href="/portal/videos#upload">{icon("upload")}{label}</a>'
                if self.access.can("content.create") else "")

    def page(self, active, title, body, flash=None, refresh=False):
        counts = {}
        for _, _, state in self.contents():
            counts[state] = counts.get(state, 0) + 1
        marks = {"videos": counts.get("review", 0), "schedule": counts.get("problem", 0) + counts.get("inbox", 0)}
        user = self.access.user
        locked = bool(user and user["must_change"])  # còn mật khẩu tạm thì chưa dùng được trang nào khác
        shown = lambda key: self.access.page(key) and not locked

        def item(key, name, symbol, tag="span"):
            mark = f"<em>{marks[key]}</em>" if marks.get(key) else ""
            here = ' class="here" aria-current="page"' if key == active else ""
            return f'<a{here} href="/portal{"/" + key if key else ""}">{icon(symbol)}<{tag}>{name}</{tag}>{mark}</a>'

        create = shown(CREATE[0])
        nav = f'<a class="create" href="/portal/{CREATE[0]}">{icon(CREATE[2])}<span>{CREATE[1]}</span></a>' if create else ""
        # Thanh dưới luôn có lối tạo nội dung: người không có quyền MUSE thấy Ý tưởng ở chỗ đó.
        tabbar = TABBAR if create else [("ideas", "Ý tưởng", "bulb") if entry == CREATE else entry for entry in TABBAR]
        for group, entries in NAV:
            links = "".join(item(*entry) for entry in entries if shown(entry[0]))
            nav += (f"<h3>{group}</h3>" if group and links else "") + links
        if user:
            nav += (f'<details class="me menu"><summary>{avatar(user["name"], 0)}<span><b>{esc(user["name"])}</b>'
                    f'<small>{perms.ROLES[user["role"]]}</small></span>{icon("down")}</summary><div class="pop">'
                    f'{item("account", "Tài khoản", "user")}<form method="post" action="/portal/logout"><button>{icon("exit")}Đăng xuất</button></form>'
                    '</div></details>')
        tabs = "" if locked or self.bare else (
            '<div class="tabbar">' + "".join(item(*entry) for entry in tabbar if shown(entry[0]))
            + f'<a href="#menu" data-menu>{icon("menu")}<span>Thêm</span></a></div>')
        face = f'<a class="face" href="/portal/account" aria-label="Tài khoản">{avatar(user["name"], 0)}</a>' if user else ""
        head = "" if self.bare else (
            f'<div class="top"><div><h1>{esc(self.heading or title)}</h1>{f"<p>{self.sub}</p>" if self.sub else ""}</div>'
            f'<div class="tools">{self.tools}</div>{face}</div>')
        parts = {"NAV": nav, "HEAD": head, "TABBAR": tabs, "TITLE": esc(title), "BODY": body,
                 "REFRESH": ' data-refresh="1"' if refresh else "", "CLASS": ' class="bare"' if self.bare else "",
                 "TOAST": f'<div class="toast {flash[0]}" role="status">{esc(flash[1])}</div>' if flash else ""}
        return re.sub(r"__([A-Z]+)__", lambda m: parts[m[1]], SHELL)

    def problems(self, items, back, seen_at="/portal/videos?status=problem"):
        """Các khung đỏ: bài đăng lỗi, gộp theo nền tảng và nguyên nhân."""
        if not self.access.can("schedule.manage"):
            return ""
        groups = {}
        for c, jobs, _ in items:
            for j in jobs:
                if j["status"] in ("failed", "needs_check"):
                    fault = explain(j["error"], j["platform"])
                    groups.setdefault((j["platform"], j["status"], fault.text), []).append((c, j, fault))
        out = ""
        for (platform, status, _), found in list(groups.items())[:3]:
            fault, name, n = found[0][2], NAMES[platform], len(found)
            title = (f"{n} video chưa đăng được lên {name}" if status == "failed" else f"{n} bài chưa rõ {name} đã đăng chưa")
            pictures = "".join(f'<a href="/portal/video/{c["id"]}" aria-label="{esc(title_of(c))}">{self.thumb(c)}</a>' for c, _, _ in found[:3])
            look = f"/portal/video/{found[0][0]['id']}" if n == 1 else seen_at
            actions = f'<a class="btn" href="{look}">{"Xem lỗi" if status == "failed" else "Kiểm tra"}</a>'
            if status == "failed":
                ids = "".join(f'<input type="hidden" name="job" value="{j["id"]}">' for _, j, _ in found[:100])
                actions += button("/portal/jobs/retry", f"Đăng lại cả {n}" if n > 1 else "Đăng lại", "primary", RETRY_ASK,
                                  ids + f'<input type="hidden" name="back" value="{back}">', "retry")
            out += (f'<section class="banner {"" if status == "failed" else "warn"}"><div class="pics">{pictures}</div><div class="grow"><h2>{title}</h2>'
                    f'<p>{esc(fault.text)}</p></div><div class="row">{self.fix_link(fault)}{actions}</div></section>')
        return out

    # --- Tổng quan ---

    def dashboard(self):
        db, cfg, t, can = self.db, self.cfg, now(), self.access.can
        items = self.contents()
        today = self.local(t)
        self.sub = f"{LONG_DAYS[today.weekday()]}, {today.day} tháng {today.month}"
        if can("content.create"):
            self.tools = self.upload_button() + f'<a class="btn primary" href="/portal/ideas">{icon("plus")}Thêm ý tưởng</a>'
        pick = lambda *states: [x for x in items if x[2] in states]
        ideas, making, review = pick("idea")[::-1], pick(*PRODUCING), pick("review")
        waiting = sorted(pick("scheduled", "working"), key=lambda x: min(
            [j["scheduled_at"] for j in x[1] if j["status"] in ("queued", "working")] or [0]))
        done = [x for x in pick("done") if max([j["done_at"] or 0 for j in x[1]] or [0]) > t - 7 * 86400]

        def column(name, rows, href, note, tone):
            if rows and rows[0][2] == "idea":
                inner = "<ul>" + "".join(f'<li>{self.link(c["id"], title_of(c))}</li>' for c, _, _ in rows[:3]) + "</ul>"
            else:
                inner = '<div class="pair">' + "".join(
                    f'<a href="/portal/video/{c["id"]}" aria-label="{esc(title_of(c))}">'
                    + self.thumb(c, "", f'<i class="bar"><u style="width:{PROGRESS[state]}%"></u></i>' if state in PROGRESS else "")
                    + "</a>" for c, _, state in rows[:2]) + "</div>"
            return (f'<section class="stage{"" if rows else " none"}"><a class="num" href="{href}"><b>{len(rows)}</b> {name}</a>'
                    f'{inner}{dot(note, tone if rows else "")}</section>')

        idea_page = "/portal/ideas" if self.access.page("ideas") else "/portal/videos"
        nearest = min((j["scheduled_at"] for x in waiting for j in x[1] if j["status"] == "queued"), default=0)
        flow = (column("Ý tưởng", ideas, idea_page, "Chờ AI viết kịch bản" if ideas else "Chưa có ý tưởng", "")
                + column("Đang dựng", making, "/portal/videos?status=making", STATUS[making[0][2]] if making else "Không có", "busy")
                + column("Chờ duyệt", review, "/portal/videos?status=review", ("Cần bạn xem" if can("content.approve") else "Chờ quản trị viên")
                         if review else "Đã duyệt hết", "warn")
                + column("Chờ đăng", waiting, "/portal/videos?status=scheduled",
                         ("Đang đăng" if any(x[2] == "working" for x in waiting) else f"Gần nhất: {self.clock(nearest)}") if waiting else "Lịch trống", "info")
                + column("Đã đăng", done, "/portal/videos?status=done", "Trong 7 ngày qua", "ok"))

        upcoming = [(c, j) for c, jobs, _ in waiting for j in jobs if j["status"] in ("queued", "working")]
        upcoming.sort(key=lambda x: x[1]["scheduled_at"])
        rows = ""
        for c, j in upcoming[:6]:
            action = ""
            if can("schedule.manage") and job_state(j) == "queued" and not j["publish_sent"]:
                action = self.move_menu(j, 0)
            rows += (f'<li>{self.thumb(c, "s")}<div class="grow">{self.link(c["id"], title_of(c))}<span class="on">{chip(j["platform"])} {NAMES[j["platform"]]}</span></div>'
                     f'<b class="at">{badge("working") if job_state(j) == "working" else self.friendly(j["scheduled_at"])}</b>{action}</li>')
        busy_days = {self.local(j["scheduled_at"]).date() for _, j in upcoming}
        gap = next((today.date() + timedelta(days=i) for i in range(1, 8) if today.date() + timedelta(days=i) not in busy_days), None)
        hint = ""
        if gap:
            n = len(review)
            tail = f" Duyệt {n} video đang chờ để lấp lịch." if n and can("content.approve") else ""
            hint = f'<p class="hint">{icon("calendar")}{LONG_DAYS[gap.weekday()]} {gap.day}/{gap.month} chưa có bài nào.{tail}</p>'
        soon = card("Sắp đăng", (f'<ul class="lines">{rows}</ul>' if rows else "") + hint, aside='<a class="link" href="/portal/schedule">Mở lịch đăng</a>')

        channels = ""
        for p in PLATFORMS:
            if p in cfg.enabled_platforms():
                used = db.one("select count(*) n from job where platform=? and done_at>?", p, t - 86400)["n"]
                width = min(100, used * 100 // cfg.caps[p]) if cfg.caps[p] else 100
                state = f'<i class="bar"><u style="width:{width}%"></u></i><small>{used}/{cfg.caps[p]} bài trong 24 giờ</small>'
            else:
                state = '<small class="grow">Chưa kết nối</small>' + (f'<a class="link" href="/portal/settings#{p}">Kết nối</a>' if can("settings.manage") else "")
            channels += f"<li>{chip(p)}<b>{NAMES[p]}</b>{state}</li>"
        body = self.problems(items, "/portal") + self.todo(items) + f'<div class="stages">{flow}</div>'
        # Trên điện thoại, video chờ duyệt đứng trước và to hơn.
        if review and can("content.approve"):
            cards = "".join(f'<a href="/portal/review?id={c["id"]}">{self.thumb(c)}<b>{esc(title_of(c))}</b></a>' for c, _, _ in review[::-1][:6])
            body += f'<section class="phone-only first"><header class="bare-head"><h2>Chờ bạn duyệt</h2><span class="muted">{len(review)}</span></header><div class="swipe">{cards}</div></section>'
        body += (f'<div class="cols wide">{soon}' + card("Kênh đăng", f'<ul class="channels">{channels}</ul>' + self.missing()) + "</div>")
        return "Tổng quan", body, any(x[2] in BUSY for x in items)

    def missing(self):
        """Những thứ còn thiếu để hệ thống chạy, kèm nút xử lý."""
        cfg = self.cfg
        if not self.access.can("settings.manage"):
            return ""
        last = self.db.one("select value from kv where key='last_tick'")
        alive = bool(last) and now() - float(last["value"]) < 600
        checks = [
            (settings.ready(cfg, "ai"), "Còn thiếu khóa Claude", "/portal/settings#ai", "Nhập khóa"),
            (settings.ready(cfg, "tts"), "Chưa chọn giọng đọc", "/portal/voices" if cfg.tts_key else "/portal/settings#tts", "Chọn giọng"),
            (settings.ready(cfg, "telegram"), "Chưa nhận tin Telegram", "/portal/settings#telegram", "Kết nối"),
            (bool(video.assets(cfg)), "Còn thiếu ảnh nền", "/portal/assets", "Tải ảnh lên"),
            (alive, "n8n không chạy: không tự viết kịch bản", "/portal/logs", "Xem nhật ký")]
        rows = "".join(f'<li>{dot(text, "warn")}<a class="btn sm" href="{href}">{label}</a></li>' for ok, text, href, label in checks if not ok)
        return f'<ul class="missing">{rows}</ul>' if rows else ""

    def todo(self, items):
        """Việc cần người xử lý mà khung đỏ chưa nói tới."""
        can, rows = self.access.can, ""
        for c, jobs, state in items:
            if state == "failed":
                note, label = explain(c["error"]).text, "Xem lỗi"
            elif state == "inbox" and can("schedule.manage"):
                note, label = "Mở app TikTok bấm đăng, rồi xác nhận", "Xác nhận"
            elif state == "rejected" and not can("content.approve"):
                note, label = c["error"] or "Quản trị viên đã từ chối", "Xem lý do"
            else:
                continue
            rows += (f'<li>{self.thumb(c, "s")}<div class="grow">{self.link(c["id"], title_of(c))}<small>{esc(note)[:200]}</small></div>'
                     f'{badge(state)}<a class="btn sm" href="/portal/video/{c["id"]}">{label}</a></li>')
        return card("Cần bạn xử lý", f'<ul class="lines">{rows}</ul>') if rows else ""

    # --- Ý tưởng ---

    def ideas(self):
        self.sub, can = "Viết chủ đề, AI lo phần kịch bản và dựng video", self.access.can
        everything = self.contents()
        items = [x for x in everything if x[2] in ("scripting", "rendering") and "muse" not in script_of(x[0])][::-1]
        ideas = [x for x in everything if x[2] == "idea"][::-1]
        auto = self.cfg.auto_generate == "on"
        following = self.db.one("select min(id) n from content where status='idea'")["n"] if auto else None
        rows = ""
        for c, _, state in items + ideas:
            actions, progress = "", ""
            if state == "idea":
                status = dot("Lượt kế tiếp") if c["id"] == following else dot("Chờ viết")
                if self.access.on("content.produce", c):
                    actions += button(f"/portal/video/{c['id']}/write", "Viết và dựng ngay")
                if self.access.on("content.create", c):
                    actions += f'<a href="/portal/video/{c["id"]}">Sửa ý tưởng</a>'
                if self.access.on("content.delete", c):
                    actions += button(f"/portal/video/{c['id']}/delete", "Xóa", "danger", "Xóa ý tưởng này?")
            else:
                status = badge(state)
                actions = f'<a href="/portal/video/{c["id"]}">Mở</a>'
                progress = f'<i class="bar"><u style="width:{PROGRESS[state]}%"></u></i>'
            fault = f'<small class="bad">{esc(explain(c["error"]).text)}</small>' if c["error"] else ""
            rows += (f'<li class="card"><div class="grow">{self.link(c["id"], title_of(c))}'
                     f'<small>{"Có tư liệu nguồn" if c["material"] else "Không có tư liệu"}</small>{self.by(c)}{fault}{progress}</div>'
                     f'{status}{menu(icon("dots"), actions, "dots", "Thao tác") if actions else ""}</li>')
        mine = [c for c, _, _ in ideas if self.access.on("content.produce", c)]
        write_all = (button("/portal/ideas/write-all", "Viết tất cả", "sm", f"Viết và dựng {len(mine)} ý tưởng? Tốn phí AI, "
                            f"tối đa {self.cfg.max_scripts} kịch bản trong 24 giờ.", symbol="spark") if len(mine) > 1 else "")
        queue = (f'<header class="bare-head"><h2>Hàng chờ <small>{len(items) + len(ideas)} ý tưởng</small></h2>{write_all}</header>'
                 + (f'<ul class="stack">{rows}</ul>' if rows else empty("Chưa có ý tưởng nào.")))
        ready = [x for x in everything if x[2] == "review" and "scenes" in script_of(x[0])][:4]
        if ready:
            done = "".join(
                f'<li class="card">{self.thumb(c, "m")}<div class="grow">{self.link(c["id"], title_of(c))}'
                f'<small>Đã dựng thành video, {len(script_of(c)["scenes"])} cảnh</small></div>'
                f'<a class="btn sm" href="/portal/video/{c["id"]}">{"Xem và duyệt" if can("content.approve") else "Xem"}</a></li>' for c, _, _ in ready)
            queue += f'<header class="bare-head"><h2>Vừa viết xong</h2></header><ul class="stack">{done}</ul>'
        if not can("content.create"):
            return "Ý tưởng", queue, any(x[2] in BUSY for x in items)
        text = "Ý tưởng mới sẽ được viết ở lượt chạy kế tiếp" if auto else "Đang tắt. Ý tưởng chỉ được viết khi bạn bấm"
        toggle = (f'<form method="post" action="/portal/settings/auto" class="strip" data-auto><div class="grow"><b>Tự viết kịch bản theo lịch</b><small>{text}</small></div>'
                  f'{switch("auto", auto, "Tự viết kịch bản theo lịch")}<noscript><button class="btn sm">Lưu</button></noscript></form>'
                  if can("settings.manage") else f'<div class="strip"><div class="grow"><b>Tự viết kịch bản theo lịch</b><small>{text}</small></div></div>')
        add = ('<form method="post" action="/portal/ideas/add" id="add-ideas"><label>Chủ đề<small class="side">Mỗi dòng một ý tưởng</small>'
               '<textarea name="topics" required rows="6" data-count="Thêm {n} ý tưởng" placeholder="5 mẹo tiết kiệm điện mùa hè"></textarea></label>'
               '<label>Tư liệu nguồn<small class="side">Không bắt buộc</small>'
               '<textarea name="material" rows="10" placeholder="Dán bài viết, số liệu hoặc ghi chú. AI chỉ dùng dữ kiện có ở đây."></textarea></label></form>'
               f'{toggle}<button class="btn primary big" form="add-ideas">Thêm ý tưởng</button>')
        body = f'<div class="cols even"><section class="card roomy">{add}</section><div>{queue}</div></div>'
        return "Ý tưởng", body, any(x[2] in BUSY for x in items)

    # --- Video ---

    def videos(self, status="", q=""):
        chosen = status if status in FILTERS else ""
        group = lambda state: "making" if state in PRODUCING else "scheduled" if state == "working" else state
        items = [x for x in self.contents() if x[2] != "idea"]
        totals = {s: sum(s in ("", group(x[2])) for x in items) for s in FILTERS}
        tabs = "".join(f'<a class="{"here" if s == chosen else ""}" href="/portal/videos{"?status=" + s if s else ""}">'
                       f'{"Dựng lỗi" if s == "failed" else STATUS.get(s, "Tất cả")} <em>{totals[s]}</em></a>'
                       for s in FILTERS if s != "failed" or totals[s] or chosen == s)
        needle = q.strip().lower()
        found = [x for x in items if chosen in ("", group(x[2])) and needle in f"{x[0]['title'] or ''} {x[0]['topic']}".lower()]
        errors = self.error_times()
        tiles = "".join(self.tile(c, jobs, state, errors.get(c["id"])) for c, jobs, state in found[:48])
        grid = f'<div class="tiles">{tiles}</div>' if tiles else empty("Không có video nào ở mục này.")
        if len(found) > 48:
            grid += f'<p class="muted">Đang hiện 48 trên {len(found)} video. Dùng ô tìm kiếm để thấy video cũ hơn.</p>'
        self.tools = (f'<form method="get" action="/portal/videos" class="search"><input type="hidden" name="status" value="{chosen}">'
                      f'{icon("search")}<input type="search" name="q" value="{esc(q)}" placeholder="Tìm theo chủ đề" aria-label="Tìm theo chủ đề"></form>'
                      + self.upload_button("primary"))
        upload = ""
        if self.access.can("content.create"):
            upload = ('<dialog id="upload"><h2>Tải video dựng sẵn</h2><form data-upload="/portal/upload/video">'
                      f'<label class="drop">{icon("cloud")}<b>Kéo thả hoặc chọn file MP4</b><small>Dọc 9:16, 3-90 giây, tối đa 200 MB</small>'
                      '<input type="file" name="file" accept="video/mp4" required></label>'
                      '<label>Caption<textarea name="caption" rows="4" maxlength="2200" required></textarea></label>'
                      '<label class="row"><input type="checkbox" name="ai"> Video do AI tạo (gắn nhãn AI)</label>'
                      '<progress max="100" value="0" hidden></progress><p class="alert bad" role="alert" hidden></p>'
                      '<div class="row end"><button type="button" class="btn" data-close>Đóng</button>'
                      '<button class="btn primary">Tải lên</button></div></form></dialog>')
        return "Video", f'<nav class="tabs">{tabs}</nav>{grid}{upload}', any(state in BUSY for _, _, state in found[:48])

    def clips(self, q=""):
        """Mọi clip MUSE đã quay: bản gốc và các bản khớp miệng, kèm dung lượng."""
        self.heading, self.sub = "Cảnh quay", "Clip MUSE đã quay và các bản khớp miệng"
        versions, needle, found, total = {}, q.strip().lower(), [], 0
        for v in self.db.all("select t.*, s.voice voice_name from take t left join take s on s.id=t.sound_id "
                             "where t.kind!='voice' and t.status='done' order by t.id"):
            versions.setdefault(v["content_id"], []).append(v)
        for c, _, _ in self.contents():
            if c["video"] and "muse" in script_of(c):
                for v in versions.get(c["id"]) or [{"id": 0, "kind": "original", "file": c["video"]}]:
                    path = self.cfg.data / "media" / v["file"]
                    size = path.stat().st_size if path.is_file() else 0
                    total += size
                    if size and needle in f"{title_of(c)} {c['material']}".lower():
                        found.append((c, v, size))
        self.tools = (f'<form method="get" action="/portal/clips" class="search">{icon("search")}<input type="search" name="q" value="{esc(q)}" '
                      'placeholder="Tìm theo tên, mô tả" aria-label="Tìm theo tên hoặc mô tả"></form>')
        if not found:
            if needle:
                return "Cảnh quay", empty("Không có clip nào khớp."), False
            make = ("/portal/muse", "Tạo video") if self.access.page("muse") else ()
            return "Cảnh quay", empty("Chưa có clip nào. Video MUSE quay xong sẽ hiện ở đây.", *make), False
        tiles = "".join(self.clip_tile(*x) for x in found[:48])
        note = f"{len(found)} clip" + (f", đang hiện 48. Tìm theo tên để thấy clip cũ hơn" if len(found) > 48 else "")
        return "Cảnh quay", (f'<p class="muted count">{note}. Tổng dung lượng {megabytes(total)}.</p><div class="tiles clips">{tiles}</div>'
                             '<dialog id="view"><div></div><div class="row end"><button type="button" class="btn" data-close>Đóng</button></div></dialog>'), False

    def clip_tile(self, c, v, size):
        original, src = v["kind"] == "original", f"/media/{esc(v['file'])}"
        name = "Bản gốc" if original else f"Khớp miệng, giọng {esc(v['voice_name'])}"
        used = dot("Đang dùng", "ok") if v["file"] == c["video"] else ""
        remove = ""
        if not original and not used and self.access.on("content.delete", c):
            remove = button(f"/portal/video/{c['id']}/drop", "Xóa", "danger", "Xóa hẳn bản khớp miệng này? Đã trả phí, muốn có lại phải làm lại.",
                            f'<input type="hidden" name="take" value="{v["id"]}">')
        seconds = take.secs(self.service.clip_seconds(v["file"]))
        return (f'<article class="tile"><button type="button" class="clip" data-view="{src}" data-kind="clip" data-sound aria-label="Xem {esc(title_of(c))}, {name}">'
                f'{self.thumb(c, "", icon("play"))}</button>{self.link(c["id"], title_of(c))}<small>{name}</small>'
                f'<small>{seconds} giây · {megabytes(size)}</small><div class="row">{used or dot("Không dùng")}</div>'
                f'<div class="row"><a class="btn" href="{src}" download="canh-{c["id"]}.mp4">{icon("download")}Tải về</a>{remove}</div></article>')

    def tile(self, c, jobs, state, failed_at):
        href, action, note = f"/portal/video/{c['id']}", "", f"Tạo {self.when(c['created_at'])}"
        broken = [j for j in jobs if j["status"] in ("failed", "needs_check")]
        if state == "review" and self.access.on("content.approve", c):
            action = f'<a class="btn primary" href="{href}">Xem và duyệt</a>'
        elif state == "problem":
            note = f'{explain(broken[0]["error"], broken[0]["platform"]).code}' + (f", lúc {self.clock(failed_at)}" if failed_at else "")
            if self.access.on("schedule.manage", c):
                failed = [j for j in broken if j["status"] == "failed"]
                ids = "".join(f'<input type="hidden" name="job" value="{j["id"]}">' for j in failed)
                action = (button("/portal/jobs/retry", "Đăng lại", "", RETRY_ASK, ids + '<input type="hidden" name="back" value="/portal/videos">', "retry")
                          if failed else f'<a class="btn" href="{href}">Kiểm tra</a>')
        elif state in PROGRESS:
            action, note = f'<i class="bar"><u style="width:{PROGRESS[state]}%"></u></i>', "Trang tự cập nhật"
        elif state == "scheduled":
            note = self.friendly(min(j["scheduled_at"] for j in jobs if j["status"] == "queued"))
        elif state == "done":
            note = self.when(max(j["done_at"] or j["scheduled_at"] for j in jobs if j["status"] == "published"))
        elif state == "failed":
            note = explain(c["error"]).code or "Lỗi"
        marks = "".join(chip(j["platform"]) for j in jobs)
        return (f'<article class="tile"><a href="{href}" tabindex="-1" aria-hidden="true">{self.thumb(c)}</a>'
                f'<div class="over">{action}</div>{self.link(c["id"], title_of(c))}<div class="row">{badge(state)}{marks}</div>'
                f'<small>{esc(note)}</small>{self.by(c)}</article>')

    def steps(self, c, jobs, state, script):
        """Các bước của nội dung kèm giờ. Video MUSE và video tải lên có ít bước hơn."""
        events = self.db.all("select at,message from event where content_id=? order by id", c["id"])
        last = lambda *starts: max((e["at"] for e in events if e["message"].startswith(starts)), default=0)
        built, approved = last("Video chờ duyệt"), last("Duyệt")
        finished = max([j["done_at"] or 0 for j in jobs] or [0])
        if "muse" in script:
            steps = [("Mô tả", c["created_at"]), ("MUSE quay", built)]
        elif c["status"] not in ("idea", "scripting") and script and "scenes" not in script:
            steps = [("Tải lên", built or c["created_at"])]
        else:
            steps = [("Ý tưởng", c["created_at"]), ("AI viết", c["scripted_at"] or 0), ("Dựng video", built)]
        make = len(steps)
        steps += [("Duyệt", approved), ("Đăng bài", finished), ("Hoàn tất", finished)]
        position = {"idea": 1, "scripting": 1, "rendering": make - 1, "rendering_import": 0, "review": make, "rejected": make,
                    "scheduled": make + 1, "working": make + 1, "problem": make + 1, "cancelled": make + 1,
                    "inbox": make + 1, "done": len(steps)}.get(state, make - 1)
        if state == "failed" and "scenes" not in script and "muse" not in script:
            position = min(1, make - 1)
        out = ""
        for i, (label, at) in enumerate(steps):
            tone, note = ("done" if i < position else ""), (self.clock(at) if i < position else "")
            if i == position:
                tone = "now"
                if state in ("failed", "problem", "rejected", "cancelled"):
                    tone = "now bad"
                    note = STATUS[state] + (f" lúc {self.clock(last('Lỗi', 'AI lỗi', *[j['platform'] + ': failed' for j in jobs], *[j['platform'] + ': needs' for j in jobs]))}"
                                            if state in ("failed", "problem") else "")
                elif state != "idea":
                    note = STATUS[state]
                    if state == "scheduled":
                        note = self.friendly(min(j["scheduled_at"] for j in jobs if j["status"] == "queued"))
            out += f'<li class="{tone}"><b>{label}</b><small>{note}</small></li>'
        return f'<ol class="steps">{out}</ol>'

    def detail(self, content_id, when=""):
        c = self.service.get(content_id)
        owner = self.db.one("select name from account where id=?", c["owner_id"])
        c["owner"], on = owner and owner["name"], self.access.on
        cid, status, script = c["id"], c["status"], script_of(c)
        jobs = self.db.all("select * from job where content_id=? order by id", cid)
        state, base, manage = stage(c, jobs), f"/portal/video/{cid}", on("schedule.manage", c)
        self.heading = title_of(c)
        self.sub = f"Video #{cid} · " + (f'Người tạo: {esc(c["owner"] or "Hệ thống")} · ' if self.access.can("content.view_all") else "") + self.when(c["created_at"])
        if c["video"]:
            self.tools = f'<a class="btn" href="/media/{esc(c["video"])}" download="video-{cid}.mp4">{icon("download")}Tải file về</a>'
        self.tools += self.content_actions(c, jobs)
        left = right = ""
        if c["video"]:
            left = f'<video class="player" controls playsinline preload="metadata" poster="/portal/thumb/{cid}" src="/media/{esc(c["video"])}"></video>'
        elif status in PRODUCING:
            left = self.thumb(c, "player", f'<i class="bar"><u style="width:{PROGRESS[status]}%"></u></i>') + '<p class="muted">Video sẽ hiện ở đây. Trang tự cập nhật.</p>'
        versions = self.service.takes.versions(cid)
        right += self.versions(c, versions)
        if c["error"]:
            right += self.fault_panel(explain(c["error"]), "warn" if status != "failed" else "", self.retry_button(c))
        for j in jobs:
            if j["status"] in ("failed", "needs_check"):
                fault = explain(j["error"], j["platform"])
                actions = ""
                if manage:
                    extra = f'<input type="hidden" name="content" value="{cid}">'
                    actions = (button(f"/portal/job/{j['id']}/retry", f"Đăng lại lên {NAMES[j['platform']]}", "primary", RETRY_ASK, extra, "retry")
                               + button(f"/portal/job/{j['id']}/published", "Đã thấy trên trang", "", "Xác nhận bài đã đăng?", extra))
                right += self.fault_panel(fault, "" if j["status"] == "failed" else "warn", actions, f"Phản hồi gốc từ {NAMES[j['platform']]}")
        flags = "".join(f"<li>{esc(f)}</li>" for f in script.get("fact_flags", []))
        if flags and status == "review":  # chỉ cần trước khi duyệt
            right += f'<section class="note">{icon("alert")}<div><b>Cần kiểm chứng trước khi duyệt</b><ul>{flags}</ul></div></section>'
        if status == "review" and not on("content.approve", c):
            captions = "".join(f'<li>{chip(p)}<p class="caption">{esc(text)}</p></li>' for p, text in script.get("captions", {}).items() if text)
            right += card("Đang chờ quản trị viên duyệt", f'<p class="muted">Caption dự kiến</p><ul class="lines top-line">{captions}</ul>'
                          if captions else '<p class="muted">Chưa có caption. Người duyệt cần viết trước khi đăng.</p>')
        elif status == "review":
            right += card("Duyệt và đăng", self.publish_form(base + "/approve", self.cfg.enabled_platforms(), script, "Duyệt và ", c["video"], when))
        if jobs:
            right += self.captions(jobs, cid, manage) + self.channels(c, jobs, manage)
        if status == "approved" and on("content.approve", c):
            rest = [p for p in self.cfg.enabled_platforms() if p not in {j["platform"] for j in jobs}]
            if rest:
                right += (f'<details class="card fold"><summary><h2>Đăng thêm nền tảng</h2>{"".join(map(chip, rest))}</summary>'
                          f'{self.publish_form(base + "/platforms", rest, script)}</details>')
        if status in ("review", "failed", "rejected") and "scenes" in script and on("content.produce", c):
            scenes = "".join(f'<label>Cảnh {i + 1}<textarea name="voiceover" rows="2">{esc(s["voiceover"])}</textarea></label>'
                             for i, s in enumerate(script["scenes"]))
            right += (f'<details class="card fold"{" open" if status != "review" else ""}><summary><h2>Lời đọc</h2><small>{len(script["scenes"])} cảnh</small></summary>'
                      f'<form method="post" action="{base}/script">{scenes}'
                      '<label>Thêm cảnh<small class="side">Để trống nếu không cần</small><textarea name="voiceover" rows="2"></textarea></label>'
                      '<div class="row end"><button class="btn">Lưu và dựng lại video</button></div></form></details>')
        if status in ("idea", "failed") and "muse" not in script and on("content.create", c):
            right += card("Sửa ý tưởng", f'<form method="post" action="{base}/update"><label>Chủ đề'
                          f'<input type="text" name="topic" required maxlength="300" value="{esc(c["topic"])}"></label><label>Tư liệu nguồn'
                          f'<textarea name="material" rows="8">{esc(c["material"])}</textarea></label>'
                          '<div class="row end"><button class="btn">Lưu</button></div></form>')
        if "muse" in script:
            order = script["muse"]
            line = f'<p class="caption"><b>Lời thoại, giọng {esc(order["voice"])}:</b> {esc(order["line"])}</p>' if order.get("sound") else ""
            right += (f'<details class="card fold"><summary><h2>Mô tả cảnh quay</h2><small>{order["seconds"]} giây</small></summary>'
                      f'<p class="caption">{esc(c["material"])}</p>{line}</details>')
        body = self.steps(c, jobs, state, script) + (
            f'<div class="detail"><div class="left">{left}</div><div>{right}</div></div>' if left else right) + (self.lipsync_dialog(c) if self.can_lipsync(c) else "")
        return f"Video #{cid}", body, status in BUSY or any(map(moving, jobs)) or any(v["status"] in ("sending", "running") for v in versions)

    # --- khớp miệng trên video chờ duyệt ---

    def voice_box(self, hidden=False, video=0, side=""):
        """Lời thoại, giọng ElevenLabs và nút nghe trước. Chưa nghe file giọng thì không gửi được lệnh tính phí."""
        chosen = self.service.takes.chosen(self.access.user["id"] if self.access.user else None)
        name = (chosen["name"] or f"Mã {chosen['id']}") if chosen else "Chưa chọn giọng"
        return (f'<div class="voice-box" data-voice-box{f" data-video={video}" if video else ""}{" hidden" if hidden else ""}>'
                f'<label>Lời thoại<small class="side">{side}</small><textarea name="line" rows="3" maxlength="{take.MAX_TEXT}" '
                'placeholder="Canh chua hôm nay ngoại nấu, cả nhà về ăn nhé."></textarea></label>'
                f'<div class="pick-voice"><div id="take-voice" class="voice-now">{self.play(chosen["preview"] if chosen else "", name)}'
                f'<div><small>Giọng ElevenLabs</small><b>{esc(name)}</b></div></div>'
                f'<a class="btn" href="/portal/muse/voices" data-picker="take-voice">{icon("mic")}Chọn giọng</a></div>'
                f'<div class="row quick"><button type="button" class="btn" data-speak>{icon("sound")}Tạo giọng để nghe</button><small>Tốn credit ElevenLabs</small></div>'
                '<div data-heard hidden><audio controls preload="metadata"></audio><p class="muted" data-length></p></div>'
                '<input type="hidden" name="sound" value=""></div>')

    def can_lipsync(self, c):
        return c["status"] == "review" and bool(c["video"]) and "scenes" not in script_of(c) and self.access.on("muse.create", c)

    def lipsync_dialog(self, c):
        admin = self.access.can("settings.manage")
        for ok, text, section in ((self.cfg.fal_key, "Chưa có khóa fal.ai.", "fal"), (self.cfg.tts_key, "Chưa có khóa ElevenLabs.", "tts")):
            if not ok:
                inner = empty(text, f"/portal/settings#{section}", "Mở Cấu hình") if admin else empty(text + " Nhờ quản trị viên cấu hình.")
                break
        else:
            cost = usd(lipsync.PRICE_PER_CLIP)
            length = self.service.clip_seconds(self.service.takes.source(c))
            inner = (f'<p class="muted">LatentSync sửa miệng nhân vật theo giọng bạn chọn. Bản gốc được giữ lại để so sánh. Video cần thấy rõ một khuôn mặt.</p>'
                     f'<form method="post" action="/portal/video/{c["id"]}/lipsync" data-confirm="Gửi lệnh khớp miệng? Phí khoảng {cost} USD.">'
                     + self.voice_box(video=c["id"], side=f"Video dài {take.secs(length)} giây")
                     + f'<div class="row pay"><div class="grow"><strong>{cost} USD</strong><small>Phí ước tính</small></div>'
                     '<button class="btn primary">Khớp miệng</button></div></form>')
        return f'<dialog id="khop-mieng" class="sync"><header class="row"><h2 class="grow">Khớp miệng</h2><button type="button" class="btn" data-close>Đóng</button></header>{inner}</dialog>'

    def versions(self, c, rows):
        """Bản gốc và các bản khớp miệng để so rồi chọn."""
        if len(rows) < 2:
            return ""
        out = ""
        for v in rows:
            original = v["kind"] == "original"
            name = "Bản gốc" if original else f'Khớp miệng, giọng {esc(v["voice_name"])}'
            if v["status"] == "done":
                body = f'<video class="player" controls playsinline preload="metadata" src="/media/{esc(v["file"])}"></video>'
                if v["file"] == c["video"]:
                    act = dot("Đang dùng", "ok")
                elif self.can_lipsync(c):
                    act = button(f'/portal/video/{c["id"]}/version', "Dùng bản này", "sm", "", f'<input type="hidden" name="take" value="{v["id"]}">')
                else:
                    act = ""
            elif v["status"] == "failed":
                fault = explain(v["error"])
                body, act = f'<p>{esc(fault.text)}</p>{raw_box(fault.raw)}', dot("Lỗi", "bad")
            else:
                body, act = '<p class="muted">Thường mất vài phút. Trang tự cập nhật.</p>', dot("Đang chạy", "busy")
            line = "" if original else f'<p class="caption">{esc(v["line"])}</p>'
            out += f'<div><b>{name}</b>{body}{line}<div class="row">{act}</div></div>'
        return card("Các bản video", f'<div class="versions">{out}</div>')

    def fault_panel(self, fault, tone, actions, source="Phản hồi gốc"):
        raw = f'<details class="why"><summary class="link">Xem phản hồi gốc</summary>{raw_box(fault.raw, source)}</details>' if fault.raw else ""
        return (f'<section class="banner top {tone}">{icon("alert")}<div class="grow"><h2>{esc(fault.title)}</h2><p>{esc(fault.text)}</p>'
                f'<div class="row">{actions}{self.fix_link(fault)}{raw}</div></div></section>')

    def captions(self, jobs, cid, manage):
        """Caption luôn hiện; các kênh có caption giống nhau dùng chung một ô."""
        groups = {}
        for j in jobs:
            if j["status"] != "cancelled" or len(jobs) == 1:
                free = (job_state(j) == "queued" and not j["publish_sent"] and not j["platform_ref"]) or j["status"] == "failed"
                groups.setdefault((j["caption"], manage and free), []).append(j)
        out = ""
        for (caption, editable), found in groups.items():
            shared = "Dùng chung cho mọi kênh" if len(groups) == 1 else "Dùng cho " + ", ".join(NAMES[j["platform"]] for j in found)
            if editable:
                also = "".join(f'<input type="hidden" name="also" value="{j["id"]}">' for j in found[1:])
                inner = (f'<form method="post" action="/portal/job/{found[0]["id"]}/caption"><input type="hidden" name="content" value="{cid}">{also}'
                         f'<textarea name="caption" rows="4" maxlength="2200" required data-size aria-label="Caption">{esc(caption)}</textarea>'
                         f'<div class="row"><small class="grow">{shared}</small><button class="btn">Lưu caption</button></div></form>')
            else:
                inner = f'<p class="caption boxed">{esc(caption)}</p><small>{shared}</small>'
            out += card("Caption", inner, aside=f'<small class="size">{len(caption)} ký tự</small>')
        return out

    def channels(self, c, jobs, manage):
        """Mỗi kênh đăng một dòng, kể cả kênh chưa kết nối."""
        mine, rows, failed_at = {j["platform"]: j for j in jobs}, "", self.error_times().get(c["id"])
        for p in PLATFORMS:
            j, action = mine.get(p), ""
            if j:
                state = job_state(j)
                text = {"queued": self.friendly(j["scheduled_at"]), "published": f"Đã đăng {self.when(j['done_at'])}"}.get(state, STATUS[state])
                if state in ("failed", "needs_check") and failed_at:
                    text = f"{'Lỗi' if state == 'failed' else STATUS[state]} lúc {self.clock(failed_at)}"
                note = f'<small>{esc(explain(j["error"], p).text)}</small>' if j["error"] and state not in ("failed", "needs_check") else ""
                status = f'<div class="grow">{dot(text, TONE.get(state, ""))}{note}</div>'
                if manage:
                    action = self.retry_later(j, c["id"]) if state in ("failed", "needs_check") else self.job_actions(j, c["id"])
            elif p in self.cfg.enabled_platforms():
                status = '<small class="grow">Chưa đăng kênh này</small>'
            else:
                status = '<small class="grow">Chưa kết nối</small>'
                action = f'<a class="link" href="/portal/settings#{p}">Kết nối</a>' if self.access.can("settings.manage") else ""
            rows += f"<li>{chip(p)}<b>{NAMES[p]}</b>{status}<div class=\"row\">{action}</div></li>"
        return card("Đăng lên", f'<ul class="lines posts">{rows}</ul>')

    def publish_form(self, action, platforms, script, prefix="", seen="", when="", back=""):
        if not platforms:
            if not self.access.can("settings.manage"):
                return empty("Chưa cấu hình nền tảng nào. Nhờ quản trị viên cấu hình.")
            return empty("Chưa cấu hình nền tảng nào.", "/portal/settings#facebook", "Mở Cấu hình")
        captions = script.get("captions", {})
        text = {p: captions.get(p) or captions.get("facebook") or "" for p in platforms}
        fields = f'<input type="hidden" name="video" value="{esc(seen)}">' if seen else ""
        fields += f'<input type="hidden" name="back" value="{back}">' if back else ""
        single = len(platforms) > 1 and len(set(text.values())) == 1
        if single:  # một ô chung, script chép sang ô của từng kênh
            fields += (f'<label class="shared">Caption<small class="side">Dùng chung cho mọi kênh</small><textarea rows="4" maxlength="2200" data-shared placeholder="Cần có caption trước khi duyệt">'
                       f'{esc(next(iter(text.values())))}</textarea></label>')
        for p in platforms:
            note = "<small>chỉ vào hộp nháp</small>" if p == "tiktok" else ""
            box = f'<textarea name="caption_{p}" rows="4" maxlength="2200" aria-label="Caption {NAMES[p]}" placeholder="Cần có caption trước khi duyệt">{esc(text[p])}</textarea>'
            if single:
                box = f'<details class="own"><summary class="link">Caption riêng</summary>{box}</details>'
            fields += (f'<div class="channel"><label class="row">{switch("platform", True, "Đăng lên " + NAMES[p], p)}{chip(p)}<b>{NAMES[p]}</b>{note}</label>{box}</div>')
        try:
            chosen = self.parse_when(when)
        except ValueError:
            chosen = None
        # Nút lên lịch đứng trước để phím Enter không bao giờ thành đăng ngay.
        name = lambda text: (prefix + text).capitalize()
        return (f'<form method="post" action="{action}" class="publish">{fields}<div class="go"><label>Giờ đăng (UTC{self.cfg.tz_offset:+g})'
                f'{self.time_input(chosen if chosen and chosen > now() else self.suggest_slot())}</label>'
                f'<button class="btn primary" name="mode" value="schedule">{name("đăng theo lịch")}</button>'
                '<button class="btn" name="mode" value="now" formnovalidate '
                f'data-confirm="Đăng ngay lên các nền tảng đã chọn?">{name("đăng ngay")}</button></div></form>')

    def move_menu(self, j, content_id, label="Đổi giờ"):
        extra = f'<input type="hidden" name="content" value="{content_id}">' + self.time_input(j["scheduled_at"])
        return menu(label, button(f"/portal/job/{j['id']}/reschedule", "Đăng theo lịch", "primary", "", extra), "btn sm")

    def retry_later(self, j, content_id):
        extra = (f'<input type="hidden" name="content" value="{content_id}"><input type="hidden" name="mode" value="schedule">'
                 + self.time_input(self.suggest_slot()))
        return menu(icon("clock") + "Đặt giờ", button(f"/portal/job/{j['id']}/retry", "Đăng lại theo giờ này", "primary", RETRY_ASK, extra), "btn sm")

    def retry_button(self, c):
        """Nút làm lại cho nội dung lỗi lúc sản xuất."""
        base, paid = f"/portal/video/{c['id']}", self.muse_retry_cost(c)
        if c["status"] != "failed" or not self.access.on("content.produce", c) or paid is not None and not self.access.can("muse.create"):
            return ""
        if paid is None:
            return button(base + "/retry", "Thử lại", "primary", symbol="retry")
        if paid:
            return button(base + "/retry", "Tạo lại (tính phí)", "primary",
                          f"Gửi lệnh mới cho MUSE, phí khoảng {usd(paid)} USD. Đã kiểm tra dev.meta.ai chưa?")
        return button(base + "/retry", "Kiểm tra lại (miễn phí)", "primary")

    def content_actions(self, c, jobs):
        base, status, out = f"/portal/video/{c['id']}", c["status"], ""
        on = self.access.on
        if status == "idea" and on("content.produce", c):
            out += button(base + "/write", "Viết và dựng ngay", "primary", symbol="spark")
        if status == "failed" and not c["error"]:
            out += self.retry_button(c)
        if status != "idea" and on("content.create", c):
            out += menu("Đổi tên", f'<form method="post" action="{base}/rename"><label>Tên video<input type="text" name="title" maxlength="100" '
                        f'value="{esc(c["title"] or "")}" placeholder="{esc(title_of(c))}"></label><button class="btn primary">Lưu tên</button></form>')
        if self.can_lipsync(c):
            out += f'<a class="btn" href="#khop-mieng">{icon("mic")}Khớp miệng</a>'
        if status == "review" and on("content.approve", c):
            out += menu("Từ chối", self.reject_form(base), "btn danger")
        if status == "rejected" and c["video"] and on("content.approve", c):
            out += button(base + "/restore", "Khôi phục để duyệt lại", "primary")
        if status == "approved" and on("content.approve", c) and all(j["status"] in ("cancelled", "failed") and not j["publish_sent"] for j in jobs):
            out += button(base + "/back", "Đưa về chờ duyệt")
        if status in ("idea", "review", "rejected", "failed") and not jobs and on("content.delete", c):
            out += button(base + "/delete", "Xóa", "danger", "Xóa hẳn nội dung này?", symbol="trash")
        return out

    def reject_form(self, base, back=""):
        return button(base + "/reject", "Từ chối video", "danger", "",
                      (f'<input type="hidden" name="back" value="{back}">' if back else "")
                      + '<label>Lý do<textarea name="reason" rows="3" maxlength="500" placeholder="Cần sửa gì?"></textarea></label>')

    # --- Duyệt toàn màn hình (điện thoại) ---

    def review(self, chosen=""):
        queue = self.pending()
        if not queue:
            return "Duyệt video", empty("Không còn video nào chờ duyệt.", "/portal/schedule", "Mở lịch đăng"), False
        at = next((i for i, c in enumerate(queue) if str(c["id"]) == chosen), 0)
        c, self.bare = queue[at], True
        base, script, platforms = f"/portal/video/{c['id']}", script_of(c), self.cfg.enabled_platforms()
        skip = lambda i, symbol, name: (f'<a href="/portal/review?id={queue[i]["id"]}" aria-label="{name}">{icon(symbol)}</a>' if 0 <= i < len(queue)
                                        else f"<span>{icon(symbol)}</span>")
        flags = "".join(f"<li>{esc(f)}</li>" for f in script.get("fact_flags", []))
        flags = f'<details class="note"><summary>{icon("alert")}Cần kiểm chứng trước khi duyệt</summary><ul>{flags}</ul></details>' if flags else ""
        slot = self.friendly(self.suggest_slot())
        body = (f'<div class="reel"><video playsinline loop preload="auto" poster="/portal/thumb/{c["id"]}" src="/media/{esc(c["video"])}"></video>'
                f'<header><a href="/portal" aria-label="Đóng">{icon("left")}</a><b>Duyệt {at + 1} trên {len(queue)}</b>'
                f'<span class="row">{skip(at - 1, "left", "Video trước")}{skip(at + 1, "right", "Video sau")}</span></header>'
                f'<button type="button" class="tap" aria-label="Phát hoặc dừng">{icon("play")}</button>'
                f'<div class="track"><i class="bar"><u></u></i><span>0:00</span><button type="button" class="mute" aria-label="Bật hoặc tắt tiếng">{icon("sound")}</button></div>'
                f'<div class="sheet">{flags}<div class="row"><div class="grow"><b>{esc(title_of(c))}</b><small data-plan>{", ".join(NAMES[p] for p in platforms) or "Chưa kết nối kênh nào"}'
                f' · {slot}</small></div><button type="button" class="btn sm" data-edit>{icon("pen")}Sửa</button></div>'
                f'{self.publish_form(base + "/approve", platforms, script, "Duyệt và ", c["video"], back="review")}'
                f'{menu("Từ chối", self.reject_form(base, "review"), "btn danger")}</div></div>')
        return "Duyệt video", body, False

    # --- Video MUSE ---

    def muse_retry_cost(self, c):
        """None: không phải video MUSE. 0: chỉ hỏi lại. Số khác: phí đặt mới."""
        data = script_of(c)
        if "muse" not in data:
            return None
        row = self.db.one("select * from muse where content_id=? order by id desc limit 1", c["id"])
        if row and row["video_id"] and not row["dead"]:
            return 0
        return data["muse"]["seconds"] * muse.PRICE_PER_SECOND

    def muse_page(self):
        cfg = self.cfg
        self.heading, self.sub = "Tạo video MUSE", "Mô tả một cảnh, MUSE quay thành video dọc có âm thanh"
        items = [x for x in self.contents() if "muse" in script_of(x[0])]
        used = self.db.one("select count(*) n from muse where sent_at>?", now() - 86400)["n"]
        left = max(0, cfg.muse_max - used)
        last = self.db.one("select value from kv where key='last_muse_tick'")
        warn, admin = "", self.access.can("settings.manage")
        if admin and (not last or now() - float(last["value"]) > 600):
            warn = (f'<section class="note">{icon("alert")}<p>n8n chưa gọi bước lấy video MUSE. Nhập lại workflow và bật Publish, '
                    'nếu không video sẽ không về.</p></section>')
        if not cfg.muse_key:
            form = (empty("Nhập Meta Model API key trong Cấu hình trước.", "/portal/settings#muse", "Mở Cấu hình")
                    if admin else empty("Chưa có khóa MUSE. Nhờ quản trị viên cấu hình."))
        else:
            hints = [("Góc máy", "máy quay đẩy chậm lại gần"), ("Ánh sáng", "nắng chiều hắt qua cửa sổ"),
                     ("Nhân vật", "một phụ nữ lớn tuổi mặc áo bà ba"), ("Lời thoại", 'nhân vật nói: "..."')]
            chips = "".join(f'<button type="button" class="pill" data-add="{esc(text)}">{name}</button>' for name, text in hints)
            cost = usd(10 * muse.PRICE_PER_SECOND)
            suggest = ('<div class="row quick"><button type="button" class="btn" data-suggest>'
                       f'{icon("spark")}AI gợi ý caption</button><button type="button" class="btn" data-restore hidden>Lấy lại caption cũ</button></div>')
            if not cfg.ai_key:
                suggest = ('<div class="row quick"><small><a href="/portal/settings#ai">Nhập khóa Claude</a> để AI gợi ý caption</small></div>'
                           if admin else "")
            form = (f'<form method="post" action="/portal/muse/create" data-confirm="Gửi cho MUSE? Phí khoảng {cost} USD.">'
                    '<label>Tên video<small class="side">Không bắt buộc</small><input type="text" name="title" maxlength="100" placeholder="Để trống thì lấy phần đầu của mô tả"></label>'
                    '<label>Mô tả cảnh quay<small class="side">Đặt lời thoại trong ngoặc kép</small><textarea name="prompt" rows="5" maxlength="4000" required '
                    'placeholder="Bà ngoại nấu canh chua trong bếp quê, nắng chiều, máy quay đẩy chậm"></textarea></label>'
                    f'<div class="row quick"><small>Thêm nhanh:</small>{chips}</div>'
                    + self.sound_choice() +
                    f'<label>Độ dài<b class="side"><output>10</output> giây</b><input type="range" name="seconds" value="10" min="{muse.MIN_SECONDS}" '
                    f'max="{muse.MAX_SECONDS}" data-price="{muse.PRICE_PER_SECOND}"></label>'
                    '<label>Caption đăng bài<small class="side">Có thể viết sau, trước khi duyệt</small><textarea name="caption" rows="6" '
                    'maxlength="2200" placeholder="Dòng đầu là tiêu đề YouTube"></textarea></label>'
                    f'{suggest}<div class="note">{icon("sound")}<p>Meta chưa công bố hỗ trợ tiếng Việt. Nghe kỹ lời thoại, xem kỹ khẩu hình trước khi duyệt. '
                    'Người nổi tiếng và nhân vật của hãng phim sẽ bị chặn.</p></div>'
                    f'<div class="row pay"><div class="grow"><strong><span class="cost">{cost}</span> USD</strong>'
                    f'<small>Phí ước tính. 24 giờ này còn {left} trên {cfg.muse_max} lượt</small></div>'
                    f'<button class="btn primary big"{"" if left else " disabled"}>{icon("spark")}{"Tạo video" if left else "Hết lượt"}</button></div></form>')
        latest = next((x for x in items if x[0]["video"]), items[0] if items else None)
        preview = empty("Video MUSE đầu tiên sẽ hiện ở đây.")
        if latest:
            c, _, state = latest
            seconds = script_of(c)["muse"]["seconds"]
            player = (f'<video class="player" controls playsinline preload="metadata" poster="/portal/thumb/{c["id"]}" src="/media/{esc(c["video"])}"></video>'
                      if c["video"] else self.thumb(c, "player", f'<i class="bar"><u style="width:{PROGRESS.get(state, 0)}%"></u></i>'))
            again = (f'<button type="button" class="btn" data-prompt="{esc(c["material"])}" data-caption="{esc(next(iter(script_of(c)["captions"].values()), ""))}">'
                     f'{icon("copy")}Dùng lại mô tả</button>' if cfg.muse_key else "")
            preview = (f'<header class="bare-head"><h2>Video gần nhất</h2>{badge(state)}</header>{player}<p>{self.link(c["id"], title_of(c))}<small>{seconds} giây, 720p</small></p>'
                       f'<div class="row"><a class="btn" href="/portal/video/{c["id"]}">Mở video</a>{again}</div>')
        rows = "".join(
            f'<li>{self.thumb(c, "s")}<div class="grow">{self.link(c["id"], title_of(c))}'
            + (f'<small>{esc(explain(c["error"]).text)}</small>' if c["error"] else "") + f"</div>{badge(state)}</li>" for c, _, state in items[:30])
        listing = card("Video đã đặt", f'<ul class="lines">{rows}</ul>', aside=f'<small>{used}/{cfg.muse_max} trong 24 giờ</small>') if rows else ""
        body = f'{warn}<div class="cols side-view"><div><section class="card roomy">{form}</section>{listing}</div><div>{preview}</div></div>'
        return "Video MUSE", body, any(state in MAKING for _, _, state in items)

    def sound_choice(self):
        if not self.cfg.tts_key:
            more = ' <a href="/portal/settings#tts">Nhập khóa ElevenLabs</a> để chọn giọng đọc.' if self.access.can("settings.manage") else ""
            return f'<p class="muted">Âm thanh: tiếng gốc của MUSE.{more}</p>'
        return ('<fieldset class="choice"><legend>Âm thanh</legend>'
                '<label><input type="radio" name="audio" value="native" checked><span><b>Tiếng gốc của MUSE</b><small>MUSE tự tạo lời và tiếng nền theo mô tả</small></span></label>'
                '<label><input type="radio" name="audio" value="voice"><span><b>Giọng ElevenLabs</b><small>Nhân vật nói theo giọng bạn chọn, không có nhạc nền</small></span></label>'
                f'</fieldset>{self.voice_box(hidden=True)}')

    # --- Thử khớp miệng ---

    def lipsync_page(self, sound=""):
        self.heading, self.sub = "Thử khớp miệng", "So hai cách trên cùng một giọng đọc, chọn cách khớp tiếng Việt tốt hơn"
        runs, sounds, chosen = self.service.trial.rows(), self.service.trial.sounds(), self.service.trial.chosen()
        voice = next((r for r in sounds if str(r["id"]) == sound), sounds[0] if sounds else None)
        busy = {r["kind"] for r in runs if r["status"] in ("sending", "running")}
        text = voice["text"] if voice else ("Xin chào các bạn. Hôm nay mình chia sẻ ba mẹo nhỏ giúp tiết kiệm điện trong mùa hè, "
                                            "nhớ xem đến cuối nhé.")
        if not self.cfg.tts_key:
            left = card("1. Tạo giọng đọc", empty("Chưa có khóa ElevenLabs.", "/portal/settings#tts", "Mở Cấu hình"))
        else:
            name = (chosen["name"] or f"Mã {chosen['id']}") if chosen else "Chưa chọn giọng"
            left = card("1. Tạo giọng đọc", f'<div class="pick-voice"><div id="trial-voice" class="voice-now">{self.play(chosen["preview"] if chosen else "", name)}'
                        f'<div><small>Giọng đọc thử</small><b>{esc(name)}</b></div></div><a class="btn" href="/portal/voices?for=trial" data-picker="trial-voice">{icon("mic")}Chọn giọng</a></div>'
                        '<form method="post" action="/portal/lipsync/voice"><label>Câu đọc thử<small class="side">Tốn credit ElevenLabs</small>'
                        f'<textarea name="text" rows="3" maxlength="{trial.MAX_TEXT}" required>{esc(text)}</textarea></label>'
                        f'<button class="btn{"" if voice else " primary"}">{icon("mic")}Tạo giọng đọc</button></form>')
        if voice:
            others = "".join(f'<li><a href="/portal/lipsync?voice={r["id"]}">{esc(r["prompt"] or "Giọng cũ")}</a><small>{esc(r["text"][:70])}</small></li>'
                             for r in sounds if r["id"] != voice["id"])
            left += card("File giọng đang dùng", f'<audio controls preload="metadata" src="/media/{esc(voice["file"])}"></audio>'
                         f'<p class="caption"><b>{esc(voice["prompt"] or "Giọng cũ")}</b>: {esc(voice["text"])}</p>'
                         + (f'<details class="sounds"><summary>Dùng lại file giọng trước</summary><ul>{others}</ul></details>' if others else ""),
                         aside=f'<small>{voice["seconds"]:.1f} giây</small>'.replace(".", ","))
            right = (card(trial.LABELS["muse"], self.trial_muse(voice, runs, busy))
                     + card(trial.LABELS["latentsync"], self.trial_latentsync(voice, busy)))
        else:
            right = empty("Tạo giọng đọc trước, rồi chạy hai cách thử.")
        last = self.db.one("select value from kv where key='last_muse_tick'")
        warn = (f'<section class="note">{icon("alert")}<p>n8n chưa gọi bước lấy video MUSE trong 10 phút qua. Mở n8n và bật Publish, '
                'nếu không kết quả sẽ không về.</p></section>' if busy and (not last or now() - float(last["value"]) > 600) else "")
        results = (f'<header class="bare-head"><h2>Kết quả</h2></header><div class="trials">{"".join(map(self.trial_result, runs))}</div>'
                   if runs else "")
        return "Thử khớp miệng", f'{warn}<div class="cols even"><div>{left}</div><div>{right}</div></div>{results}', bool(busy)

    def trial_form(self, kind, voice, busy, fields, label):
        cost, running = usd(trial.price(kind, voice)), kind in busy
        return (f'<form method="post" action="/portal/lipsync/{kind}" data-confirm="Gửi lệnh {trial.NAMES[kind]} với file giọng {esc(voice["prompt"] or "đang dùng")}? Phí khoảng {cost} USD.">'
                f'<input type="hidden" name="voice" value="{voice["id"]}">{fields}<div class="row pay"><div class="grow"><strong>{cost} USD</strong>'
                f'<small>Phí ước tính</small></div><button class="btn primary"{" disabled" if running else ""}>{"Đang chạy" if running else label}</button></div></form>')

    def trial_muse(self, voice, runs, busy):
        if not self.cfg.muse_key:
            return empty("Chưa có khóa MUSE.", "/portal/settings#muse", "Mở Cấu hình")
        described = next((r["prompt"] for r in runs if r["kind"] == "muse"),
                         "Một phụ nữ trẻ nhìn thẳng ống kính, khuôn mặt rõ, đang nói chuyện tự nhiên trong phòng khách sáng")
        return self.trial_form("muse", voice, busy, '<label>Mô tả nhân vật<textarea name="prompt" rows="3" maxlength="2000" required>'
                               f'{esc(described)}</textarea></label>{self.gap(take.muse_note(trial.muse_seconds(voice["seconds"]), voice["seconds"]))}', "Quay thử")

    def trial_latentsync(self, voice, busy):
        if not self.cfg.fal_key:
            return empty("Chưa có khóa fal.ai.", "/portal/settings#fal", "Mở Cấu hình")
        clips = [c for c in self.service.trial.clips() if c["seconds"] >= voice["seconds"]]
        if not clips:
            return empty("Chưa có video MUSE nào dài hơn giọng đọc.", "/portal/muse", "Tạo video MUSE")
        options = "".join(f'<option value="{c["id"]}" data-note="{take.gap_note(c["seconds"], voice["seconds"])}">#{c["id"]} · {take.secs(c["seconds"])} giây · {esc(title_of(c)[:60])}</option>' for c in clips)
        return self.trial_form("latentsync", voice, busy, '<label>Clip gốc<small class="side">Chọn clip thấy rõ mặt</small>'
                               f'<select name="clip" data-notes>{options}</select></label>{self.gap(take.gap_note(clips[0]["seconds"], voice["seconds"]))}', "Khớp miệng")

    def gap(self, text):
        return f'<p class="gap" role="status"{"" if text else " hidden"}>{text}</p>'

    def trial_result(self, r):
        tone, label = {"done": ("ok", "Xong"), "failed": ("bad", "Lỗi")}.get(r["status"], ("busy", "Đang chạy"))
        if r["status"] == "done":
            body = f'<video class="player" controls playsinline preload="metadata" src="/media/{esc(r["file"])}"></video>'
        elif r["error"]:
            fault = explain(r["error"])
            body = f'<p>{esc(fault.text)}</p>{raw_box(fault.raw)}'
        else:
            body = '<p class="muted">Thường mất vài phút. Trang tự cập nhật.</p>'
        remove = "" if label == "Đang chạy" else button("/portal/lipsync/delete", "Xóa", "sm danger", "Xóa bản thử này?",
                                                        f'<input type="hidden" name="id" value="{r["id"]}">')
        return card(trial.LABELS[r["kind"]], f'{body}<p class="caption">Giọng {esc(r["voice_name"] or "cũ")}: {esc(r["text"])}</p><p class="caption">{esc(r["prompt"])}</p><div class="row"><small class="grow">{self.when(r["created_at"])}</small>{remove}</div>',
                    aside=dot(label, tone))

    def job_actions(self, j, content_id):
        base, extra = f"/portal/job/{j['id']}", f'<input type="hidden" name="content" value="{content_id}">'
        if job_state(j) == "queued" and not j["publish_sent"]:
            return (button(base + "/now", "Đăng ngay", "sm", "Đăng ngay bây giờ?", extra) + self.move_menu(j, content_id)
                    + button(base + "/cancel", "Hủy", "sm danger", "Hủy bài đăng này?", extra))
        if j["status"] == "cancelled":
            if j["scheduled_at"] > now():
                return button(base + "/restore", "Khôi phục", "sm", "", extra)
            return menu("Khôi phục", button(base + "/restore", "Khôi phục theo giờ mới", "primary", "", extra + self.time_input(self.suggest_slot())), "btn sm")
        if j["status"] == "inbox":
            return button(base + "/confirm", "Tôi đã đăng trên TikTok", "sm primary", "", extra)
        if j["status"] in ("failed", "needs_check"):
            return (button(base + "/retry", "Đăng lại", "sm", RETRY_ASK, extra, "retry")
                    + button(base + "/published", "Đã thấy trên trang", "sm", "Xác nhận bài đã đăng?", extra) + self.retry_later(j, content_id))
        return ""

    # --- Lịch đăng ---

    def schedule(self, start=""):
        today = self.local(now()).date()
        try:
            first = datetime.strptime(start, "%Y-%m-%d").date() if start else today
        except ValueError:
            first = today
        if abs((first - today).days) > 3650:
            first = today
        week = [first + timedelta(days=i) for i in range(7)]
        manage, items = self.access.can("schedule.manage"), self.contents()
        posts = sorted(((c, j) for c, jobs, _ in items for j in jobs), key=lambda x: x[1]["scheduled_at"])
        day_of = lambda j: self.local(j["scheduled_at"]).date()
        span = f"{first.day} – {week[-1].day} tháng {week[-1].month}" if first.month == week[-1].month else f"{first.day}/{first.month} – {week[-1].day}/{week[-1].month}"
        queue = self.pending()
        self.tools = (f'<a class="btn square" href="/portal/schedule?from={first - timedelta(days=7)}" aria-label="7 ngày trước">{icon("left")}</a><b>{span}</b>'
                      f'<a class="btn square" href="/portal/schedule?from={first + timedelta(days=7)}" aria-label="7 ngày sau">{icon("right")}</a>'
                      + ("" if first == today else '<a class="btn" href="/portal/schedule">Hôm nay</a>')
                      + (f'<button type="button" class="btn primary" data-day="">{icon("plus")}Xếp lịch video</button>' if queue else ""))
        strip = columns = ""
        for day in week:
            found = [(c, j) for c, j in posts if day_of(j) == day and j["status"] != "cancelled"]
            tone = "bad" if any(j["status"] in ("failed", "needs_check") for _, j in found) else "info" if found else ""
            name = {0: "Hôm nay", 1: "Ngày mai"}.get((day - today).days)
            strip += (f'<a href="#d{day}" class="{"here" if day == today else ""}"><small>{DAYS[day.weekday()]}</small><b>{day.day}</b>'
                      f'<i class="{tone}"></i></a>')
            cards = "".join(self.event(c, j, manage) for c, j in found)
            if not found and day >= today and queue:
                cards = f'<button type="button" class="add" data-day="{day}" aria-label="Xếp video vào ngày {day.day}/{day.month}">{icon("plus")}</button>'
            columns += (f'<section id="d{day}" class="day{" today" if day == today else ""}{"" if found else " free"}"{f" data-drop={day}" if day >= today else ""}>'
                        f'<header><small>{"Hôm nay" if day == today else DAYS[day.weekday()]}</small><b>{day.day}/{day.month}</b>'
                        f'<span class="phone-only">{name or LONG_DAYS[day.weekday()]}</span></header>{cards}</section>')
        side = "".join(
            f'<article class="card" draggable="true" data-video="{c["id"]}"><div class="row">{self.thumb(c, "l")}<b class="grow">{esc(title_of(c))}</b></div>'
            f'<a class="btn" href="/portal/video/{c["id"]}">Xem và duyệt</a></article>' for c in queue[:12])
        side = (f'<div class="wait"><h2>Chờ duyệt</h2><p class="muted">Kéo vào ngày muốn đăng, xem lại rồi duyệt.</p>{side}</div>' if side else "")
        choose = "".join(f'<li>{self.thumb(c, "s")}<div class="grow">{self.link(c["id"], title_of(c))}</div><a class="btn sm" data-pick href="/portal/video/{c["id"]}">Chọn</a></li>' for c in queue)
        choose = (f'<dialog id="pick"><h2>Chọn video để xếp lịch</h2><p class="muted" data-for></p><ul class="lines">{choose}</ul>'
                  '<div class="row end"><button type="button" class="btn" data-close>Đóng</button></div></dialog>') if queue else ""

        def listing(title, rows, fold=False):
            if not rows:
                return ""
            inner = "".join(
                f'<li>{self.thumb(c, "s")}<div class="grow">{self.link(c["id"], title_of(c))}<span class="on">{chip(j["platform"])} {self.when(j["scheduled_at"])}</span>'
                + (f'<small>{esc(explain(j["error"], j["platform"]).text)}</small>' if j["error"] else "")
                + f'</div>{badge(job_state(j))}<div class="row">{self.job_actions(j, 0) if manage else ""}</div></li>' for c, j in rows[:100])
            inner = f'<ul class="lines">{inner}</ul>'
            return (f'<details class="card fold"><summary><h2>{title}</h2><small>{len(rows)}</small></summary>{inner}</details>' if fold
                    else f'<div id="xu-ly">{card(title, inner)}</div>')

        broken = [(c, j) for c, j in posts if j["status"] in ("failed", "needs_check", "inbox")]
        later = [(c, j) for c, j in posts if j["status"] in ("queued", "working") and day_of(j) not in week]
        history = [(c, j) for c, j in reversed(posts) if j["status"] in ("published", "cancelled")]
        body = (self.problems(items, "/portal/schedule", "#xu-ly") + f'<nav class="week">{strip}</nav><div class="planner{"" if side else " full"}"><div class="calendar">{columns}</div>{side}</div>'
                + choose + listing("Cần bạn xử lý" if manage else "Chờ quản trị viên xử lý", broken)
                + listing("Ngoài 7 ngày này", later, True) + listing("Lịch sử", history, True))
        if not posts and not queue:
            body = empty("Chưa có lịch đăng nào.") + body
        return "Lịch đăng", body, any(moving(j) for _, j in posts)

    def event(self, c, j, manage):
        state = job_state(j)
        tone = {"failed": "bad", "needs_check": "warn", "published": "ok", "inbox": "warn", "working": "busy"}.get(state, "")
        free = manage and state == "queued" and not j["publish_sent"]
        actions = self.job_actions(j, 0) if manage else ""
        more = menu(icon("dots"), actions, "dots", "Thao tác") if actions else ""
        label = "" if state == "queued" else badge(state)
        # Trên điện thoại, việc hay làm nhất nằm sẵn trên thẻ.
        quick = ""
        if free:
            quick = self.move_menu(j, 0)
        elif manage and state == "failed":
            quick = button(f"/portal/job/{j['id']}/retry", "Đăng lại", "sm", RETRY_ASK, '<input type="hidden" name="content" value="0">', "retry")
        quick = f'<div class="quick">{quick}</div>' if quick else ""
        return (f'<article class="event {tone}"{f" draggable=true data-job={j["id"]}" if free else ""}>{self.thumb(c, "s")}<div><b>{self.local(j["scheduled_at"]):%H:%M}</b>{chip(j["platform"])}</div>'
                f'{self.link(c["id"], title_of(c))}{label}{quick}{more}</article>')

    # --- Ảnh nền ---

    def assets(self):
        self.sub = "Hình và clip AI dùng làm nền khi dựng video"
        tiles, totals = "", {"image": 0, "clip": 0}
        for p in video.assets(self.cfg):
            kind = "image" if p.suffix.lower() in video.IMAGES else "clip"
            totals[kind] += 1
            href = f"/portal/asset/{quote(p.name)}"
            delete = button("/portal/assets/delete", "Xóa", "danger", "Xóa file này?",
                            f'<input type="hidden" name="name" value="{esc(p.name)}">') if self.access.can("assets.delete") else ""
            tiles += (f'<article class="asset" data-kind="{kind}" data-name="{esc(p.name.lower())}"><button type="button" class="thumb wide" data-view="{href}?full=1" '
                      f'data-kind="{kind}" aria-label="Xem {esc(p.name)}"><img loading="lazy" alt="" src="{href}">{"<i>" + icon("play") + "</i>" if kind == "clip" else ""}</button>'
                      f'<div class="row"><div class="grow"><b>{esc(p.name)}</b><small>{"Ảnh" if kind == "image" else "Clip"}, {p.stat().st_size / 1e6:.1f} MB</small></div>'
                      f'{menu(icon("dots"), delete, "dots", "Thao tác") if delete else ""}</div></article>')
        upload = ""
        if self.access.can("assets.upload"):
            upload = ('<form data-upload="/portal/upload/asset" data-now>'
                      f'<label class="drop line">{icon("cloud")}<span class="grow"><b>Kéo thả ảnh hoặc clip vào đây</b><small>JPG, PNG, WEBP, MP4, MOV, WEBM, tối đa 200 MB. '
                      'Chỉ dùng hình bạn có quyền sử dụng.</small></span><span class="btn primary">Chọn tệp</span>'
                      '<input type="file" name="file" required multiple accept=".jpg,.jpeg,.png,.webp,.mp4,.mov,.webm"></label>'
                      '<progress max="100" value="0" hidden></progress><p class="alert bad" role="alert" hidden></p><noscript>Cần bật JavaScript để tải lên.</noscript></form>')
        if not tiles:
            return "Ảnh nền", upload + empty("Chưa có file. Video sẽ dùng nền một màu."), False
        pills = "".join(f'<button type="button" class="pill{"" if key else " here"}" data-only="{key}">{name} {n}</button>'
                        for key, name, n in (("", "Tất cả", sum(totals.values())), ("image", "Ảnh", totals["image"]), ("clip", "Clip", totals["clip"])))
        bar = (f'<div class="filters"><div class="row grow">{pills}</div><div class="search">{icon("search")}'
               '<input type="search" data-find placeholder="Tìm theo tên tệp" aria-label="Tìm theo tên tệp"></div></div>')
        return "Ảnh nền", (f'{upload}{bar}<div class="assets">{tiles}</div><p class="muted" data-none hidden>Không có tệp nào khớp.</p>'
                           '<dialog id="view"><div></div><div class="row end"><button type="button" class="btn" data-close>Đóng</button></div></dialog>'), False

    # --- Giọng đọc ---

    def wave(self, seed, n=58):
        """Dải vạch làm thanh tiến độ khi nghe thử; hình vẽ theo mã giọng, không phải sóng âm thật."""
        digest = hashlib.sha512(seed.encode()).digest()
        return f'<span class="wave" aria-hidden="true">{"".join(f"<i style=height:{20 + digest[i % 64] % 80}%></i>" for i in range(n))}</span>'

    def play(self, url, name):
        return (f'<button type="button" class="play" data-src="{esc(url)}" aria-label="Nghe thử {esc(name)}">{icon("play")}{icon("pause")}</button>'
                if url else f'<span class="play off" title="Không có đoạn nghe thử">{icon("mute")}</span>')

    def voice_list(self, tab="", page="", gender="", q="", region="", purpose="", cast=None):
        """purpose='trial': chọn giọng cho trang Thử khớp miệng, không đổi giọng của video mới. cast: nhân vật của dự án video."""
        cfg = self.cfg
        if not cfg.tts_key:
            return "Giọng đọc", empty("Nhập ElevenLabs API key trong Cấu hình trước.",
                                      "/portal/settings#tts", "Mở Cấu hình"), False
        tab = "mine" if tab == "mine" else ""
        page = int(page) if page.isdigit() and len(page) < 4 else 0
        gender = gender if gender in voices.GENDERS else ""
        region = region if region in voices.REGIONS else ""
        purpose = "cast" if cast else purpose if purpose in ("trial", "take") else ""
        base = f"/portal/project/{cast['project_id']}/voices" if cast else "/portal/muse/voices" if purpose == "take" else "/portal/voices"
        state = {"for": "trial" if purpose == "trial" else "", "cast": cast["id"] if cast else "", "tab": tab, "gender": gender, "region": region, "q": q}

        def to(**change):
            return base + (f"?{esc(query)}" if (query := urlencode({k: v for k, v in {**state, **change}.items() if v})) else "")

        pill = lambda name, here, href: f'<a class="pill{" here" if here else ""}" href="{href}">{name}</a>'
        filters = (pill("Thư viện tiếng Việt", not tab, to(tab="")) + pill("Giọng của tôi", tab, to(tab="mine")) + "<hr>"
                   + "".join(pill(n, k == gender, to(gender="" if k == gender else k)) for k, n in voices.GENDERS.items()) + "<hr>"
                   + "".join(pill(n, k == region, to(region="" if k == region else k)) for k, (n, _) in voices.REGIONS.items()))
        hidden = "".join(f'<input type="hidden" name="{k}" value="{v}">' for k, v in state.items() if k != "q" and v)
        search = (f'<form method="get" action="{base}" class="search">{hidden}{icon("search")}'
                  f'<input type="search" name="q" value="{esc(q)}" placeholder="Tìm tên giọng" aria-label="Tìm tên giọng"></form>')
        owner = self.access.user["id"] if self.access.user else None
        using = {"trial": self.service.trial.chosen, "take": lambda: self.service.takes.chosen(owner), "cast": lambda: cast["voice"]}.get(purpose, lambda: voices.current(cfg, self.db))()
        play, plan, blocked = self.play, voices.plan(cfg), False
        if cast:  # giọng đang dùng đã hiện ở thẻ nhân vật bên cạnh
            head = ""
        elif using:
            name = using["name"] or f"Mã {using['id']}"
            head = (f'<div class="using">{play(using["preview"], name)}<div><small>{USING[purpose]}</small><b>{esc(name)}</b></div>{self.wave(using["id"], 90)}<time></time></div>')
        else:
            head = f'<div class="using"><span class="play off">{icon("mic")}</span><div><small>Chưa chọn giọng đọc</small><b>Chọn một giọng bên dưới</b></div></div>'
        if not purpose:
            head += '<p class="muted scope">Chỉ áp dụng cho video viết từ Ý tưởng. Video MUSE và Khớp miệng chọn giọng riêng ngay tại trang đó.</p>'
        head += f'<div class="filters"><div class="row grow">{filters}</div>{search}</div>'
        try:
            items, more = voices.mine(cfg) if tab else voices.library(cfg, page, gender, q.strip(), region)
        except ApiError as exc:
            message = ("API key chưa có quyền đọc Voices. Vào ElevenLabs, sửa quyền của key rồi thử lại."
                       if "-> 401" in str(exc) or "-> 403" in str(exc) else "Không lấy được danh sách giọng.")
            return "Giọng đọc", f'<div id="voice-picker">{head}<section class="banner top"><div class="grow"><p>{message}</p>{raw_box(str(exc)[:300])}</div></section></div>', False
        if tab:  # giọng của tôi không lọc được ở ElevenLabs
            items = [v for v in items if gender in ("", v["gender"]) and region in ("", v["region"]) and q.strip().lower() in v["name"].lower()]
        rows = ""
        for v in items:
            where = ", ".join(filter(None, (voices.GENDERS.get(v["gender"], ""), voices.REGIONS[v["region"]][0].lower() if v["region"] else "")))
            paid = f'<span class="paid">{dot("cần gói trả phí", "warn")}</span>' if v["free"] is False and plan != "paid" else ""
            locked = v["free"] is False and plan == "free"
            blocked |= locked
            owner = "" if v["added"] else v["owner"]
            choose = (dot("Đang dùng", "ok") if using and v["id"] == using["id"] else
                      '<button type="button" class="btn sm" disabled title="Gói ElevenLabs hiện tại không dùng được giọng này">Dùng giọng này</button>' if locked else button(
                f"/portal/project/{cast['project_id']}/voice" if cast else CHOOSE[purpose], "Dùng giọng này", "sm", "",
                "".join(f'<input type="hidden" name="{k}" value="{esc(x)}">' for k, x in
                        (("voice", v["id"]), ("owner", owner), ("name", v["name"]), ("preview", v["preview"]), *([("cast", cast["id"])] if cast else [])))))
            rows += (f'<li>{play(v["preview"], v["name"])}<div class="who"><b>{esc(v["name"])}</b><small>{where}</small></div>'
                     f'<p title="{esc(v["description"][:300])}">{v["summary"]}</p>{self.wave(v["id"])}<div class="row end">{paid}{choose}</div></li>')
        if blocked:
            head += f'<section class="note">{icon("alert")}<p>Tài khoản ElevenLabs đang dùng gói miễn phí nên các giọng cần gói trả phí bị khóa. Nâng gói rồi tải lại trang sau 10 phút.</p></section>'
        listing = f'<ul class="card lines voices">{rows}</ul>' if rows else empty(
            "Trang này không có giọng nào khớp, xem trang sau." if more else "Không tìm thấy giọng nào.")
        pages = ""
        if not tab and (page or more):
            pages = ((f'<a class="btn" href="{to(page=page - 1)}">{icon("left")}Trước</a>' if page else "") + f'<span class="muted">Trang {page + 1}</span>'
                     + (f'<a class="btn" href="{to(page=page + 1)}">Sau{icon("right")}</a>' if more else ""))
        if region:
            pages += '<small>Vùng miền dựa trên nhãn và mô tả của ElevenLabs, giọng không ghi vùng sẽ không hiện.</small>'
        return "Giọng đọc", f'<div id="voice-picker">{head}{listing}<div class="row">{pages}</div></div>', False

    # --- Cấu hình ---

    def connection(self, name):
        """(câu trạng thái, màu, chi tiết) của một mục, theo lần kiểm tra gần nhất."""
        if name == "limits":
            return f"{len(PLATFORMS)} kênh", None, ""
        if not settings.ready(self.cfg, name):
            return "Chưa kết nối", "", ""
        last = settings.last_check(self.db, name)
        if not last:
            return "Đã lưu, chưa kiểm tra", "info", ""
        detail = f"{last['message']} (kiểm tra {self.friendly(last['at'])})"
        return ("Đã kết nối", "ok", detail) if last["ok"] else ("Lỗi kết nối", "bad", detail)

    def settings_form(self):
        groups, nav, sections = {g[0]: g for g in settings.GROUPS}, "", ""
        same = ""
        for names in settings.same_keys(self.cfg):  # chỉ nêu tên dịch vụ, không hiện khóa
            links = ", ".join(f'<a href="#{n}">{groups[n][1]}</a>' for n in dict.fromkeys(names))
            same += (f'<section class="note same">{icon("alert")}<p><b>Cùng một khóa đang lưu ở: {links}.</b> Mỗi dịch vụ cấp khóa riêng, '
                     'nên ít nhất một mục đã dán nhầm. Lấy lại khóa đúng rồi bấm Thay khóa.</p></section>')
        for i, (name, about) in enumerate(SECTIONS.items()):
            _, title, _, keys = groups[name]
            text, tone, detail = self.connection(name)
            here = " here" if not i else ""
            nav += f'<a class="{here}" href="#{name}"><b>{title}</b>{f"<small>{text}</small>" if tone is None else dot(text, tone)}</a>'
            test = "" if name == "limits" else (f'<button type="button" class="btn" data-test="{name}">{icon("retry")}Kiểm tra kết nối</button>')
            fields = "".join(self.setting_field(k) for k in keys)
            if name == "tts":
                voice = voices.current(self.cfg, self.db, fetch=False)
                label = f'Đang dùng: <b>{esc(voice["name"] or voice["id"])}</b>' if voice else "Chưa chọn giọng"
                fields += (f'<div class="field"><div><b>Chọn giọng</b><small>{label}</small></div><div><a class="btn" href="/portal/voices" data-picker>{icon("mic")}Nghe thử và chọn giọng</a></div></div>'
                           if self.cfg.tts_key else '<p class="muted">Lưu API key để chọn giọng từ danh sách.</p>')
            sections += (f'<section id="{name}" class="{here}"><header><div><h2>{title}</h2><p>{about}</p></div>{test}</header>'
                         f'<p class="result {tone or ""}" role="status">{esc(detail)}</p>{fields}</section>')
        body = same + (f'<div class="setup"><nav class="sections">{nav}</nav><form method="post" action="/portal/settings" class="card" data-settings>{sections}'
                f'<footer>{dot("Lưu trước khi kiểm tra kết nối")}<span class="grow"></span><button type="reset" class="btn">Bỏ thay đổi</button>'
                '<button class="btn primary">Lưu thay đổi</button></footer></form></div>')
        return "Cấu hình", body, False

    def setting_field(self, key):
        _, label, kind, _, hint = settings.FIELDS[key]
        value = settings.value_of(self.cfg, key)
        clear = (f'<label class="btn danger clear"><input type="checkbox" name="clear_{key}">Gỡ</label>'
                 if value and kind in ("secret", "text", "textarea") and key != "GRAPH_API_VERSION" else "")
        common = f'name="{key}" aria-label="{label}"'
        if key == "AI_MODEL":
            control = '<div class="models">' + "".join(
                f'<label><input type="radio" {common} value="{o}"{" checked" if o == value else ""}><b>{n}</b><small>{t}</small>{icon("check")}</label>'
                for o, (n, t) in MODELS.items()) + "</div>"
        elif key == "AUTO_GENERATE":  # ô ẩn đứng sau: không tích thì giá trị đầu tiên là off
            control = switch(key, value == "on", label) + f'<input type="hidden" name="{key}" value="off">'
        elif key == "VIDEO_SECONDS":
            control = (f'<div class="row slide"><input type="range" {common} min="15" max="80" value="{value}"><b><output>{value}</output> giây</b></div>')
        elif kind == "secret":
            saved = f"Đã lưu ••••{esc(value[-4:])}, không hiển thị lại" if value else "Chưa có"
            control = (f'<div class="row secret">{icon("key")}<input type="password" {common} autocomplete="new-password" placeholder="{saved}">'
                       f'<button type="button" class="btn" data-change>{"Thay khóa" if value else "Hiện"}</button>{clear}</div>')
        elif kind == "select":
            names = {"public": "Công khai", "unlisted": "Không công khai", "private": "Riêng tư", "no": "Không", "yes": "Có"}
            options = "".join(f'<option value="{o}"{" selected" if o == value else ""}>{names.get(o, o)}</option>'
                              for o in settings.CHOICES[key])
            control = f"<select {common}>{options}</select>"
        elif kind == "textarea":  # xóa chữ trong ô là xóa giá trị, không cần nút Gỡ
            control = f'<textarea {common} rows="4" maxlength="1000">{esc(value)}</textarea>'
        elif kind == "number":
            limit = f' max="{settings.CAPS.get(key, 99)}" min="0"'
            control = f'<input type="number" {common} value="{esc(value)}"{limit} required>'
        else:
            control = f'<div class="row"><input type="text" {common} value="{esc(value)}" autocomplete="off">{clear}</div>'
        return f'<div class="field"><div><b>{label}</b><small>{esc(hint)}</small></div><div>{control}</div></div>'

    # --- Nhật ký ---

    def humanize(self, e):
        """(loại, câu dễ hiểu, chi tiết, phản hồi gốc, màu) của một dòng nhật ký."""
        text, cid = e["message"].strip(), e["content_id"]
        what, error = f"video #{cid}" if cid else "video", e["level"] == "error"
        platform, _, rest = text.partition(": ")
        if platform in NAMES:
            rest = rest.strip()
            if rest.startswith(("failed", "needs_check")):
                status, _, raw = rest.partition(" ")
                fault = explain(raw, platform)
                title = (f"{NAMES[platform]} không tải được {what}" if fault.code == "Lỗi 403" and "máy chủ" in fault.text
                         else f"Chưa đăng được {what} lên {NAMES[platform]}" if status == "failed" else f"Chưa rõ {NAMES[platform]} đã đăng {what} chưa")
                return "post", title, fault.text, fault.raw, "bad" if status == "failed" else "warn"
            words = JOB_WORDS.get(rest, "")
            tone = "ok" if rest in ("published", "inbox") else "busy" if "retry" in rest or rest == "now" else ""
            line = words.format(v=what, p=NAMES[platform])
            return "post", (line[:1].upper() + line[1:]) or text, "", "", tone
        if text.startswith(("Duyệt: ", "Đăng thêm: ")):
            verb, _, where = text.partition(": ")
            names = ", ".join(NAMES.get(p, p) for p in where.split(", "))
            return "post", f"Duyệt {what} để đăng lên {names}" if verb == "Duyệt" else f"Đăng thêm {what} lên {names}", "", "", "ok"
        if text == "Video chờ duyệt":
            return "make", f"Dựng xong {what}, chờ duyệt", "", "", "ok"
        if text.startswith(("Lỗi: ", "AI lỗi tạm thời: ")):
            fault = explain(text.partition(": ")[2])
            return "make", f"Chưa làm xong {what}", fault.text, fault.raw, "bad"
        kind = ("post" if text.startswith(("Từ chối", "Khôi phục", "Đưa về")) and cid else
                "make" if cid or text.startswith(("Từ chối file", "Tải ảnh", "Xóa ảnh", "Xóa nội dung")) else "config")
        if text.startswith("Không thêm được giọng: "):
            fault = explain(text.partition(": ")[2])
            return kind, "Không thêm được giọng đọc", fault.text, fault.raw, "bad"
        return kind, text + (f" ({what})" if cid else ""), "", "", "bad" if error else ""

    def logs(self, kind="", who="", days="", q=""):
        kind, days = kind if kind in LOG_KINDS else "", days if days in LOG_DAYS else "7"
        last = self.db.one("select value from kv where key='last_tick'")
        seen = float(last["value"]) if last else 0
        self.sub = (f"n8n gọi ứng dụng lần cuối {self.friendly(seen).lower()}, " + ("đang chạy bình thường" if now() - seen < 600 else "có vẻ đã dừng")
                    if seen else "n8n chưa gọi ứng dụng lần nào")
        midnight = self.local(now()).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        events = self.db.all("select * from event where at>=? order by id desc", midnight - (int(days) - 1) * 86400)
        people = sorted({e["actor"] for e in events if e["actor"]} | ({who} if who not in ("", "-") else set()))
        needle, rows, errors = q.strip().lower(), [], {}
        for e in events:
            group, title, detail, raw, tone = self.humanize(e)
            if (kind == "error" and e["level"] != "error" or kind not in ("", "error", group) or who and (e["actor"] or "-") != who
                    or needle and needle not in f"{title} {detail} {e['message']}".lower()):
                continue
            day = self.local(e["at"]).date()
            key = (day, title, detail, raw)
            twin = errors.get(key) if e["level"] == "error" else None
            if twin:  # cùng một lỗi trong ngày: gộp vào dòng mới nhất
                twin["n"], twin["first"] = twin["n"] + 1, e["at"]
                continue
            rows.append({**e, "title": title, "detail": detail, "raw": raw, "tone": tone, "n": 1, "first": e["at"], "day": day})
            if e["level"] == "error":
                errors[key] = rows[-1]
        visible = {r["id"] for r in self.db.all("select id from content")}
        out, day, gap = "", None, {0: "Hôm nay, ", -1: "Hôm qua, "}
        for r in rows[:200]:
            if r["day"] != day:
                day = r["day"]
                out += f'<li class="date">{gap.get((day - self.local(now()).date()).days, LONG_DAYS[day.weekday()] + ", ")}{day.day} tháng {day.month}</li>'
            again = f"Lặp lại {r['n']} lần từ {self.local(r['first']):%H:%M}. " if r["n"] > 1 else ""
            detail = f'<small>{again}{esc(r["detail"])}</small>' if again or r["detail"] else ""
            raw = (f'<details class="why"{" open" if r is rows[0] else ""}><summary class="link">Phản hồi gốc</summary>{raw_box(r["raw"])}</details>' if r["raw"] else "")
            link = f'<a class="btn sm" href="/portal/video/{r["content_id"]}">Mở video</a>' if r["content_id"] in visible and r["level"] == "error" else ""
            out += (f'<li class="{r["tone"]}"><time>{self.local(r["at"]):%H:%M}</time>{dot("", r["tone"])}<div class="grow"><{"b" if r["level"] == "error" else "span"}>{esc(r["title"])}</{"b" if r["level"] == "error" else "span"}>'
                    f'{detail}{raw}</div>{link}<small class="actor">{esc(r["actor"] or "Hệ thống")}</small></li>')
        if len(rows) > 200:
            out += f'<li class="muted">Đang hiện 200 trên {len(rows)} dòng mới nhất. Lọc hoặc tìm để thấy dòng cũ hơn.</li>'
        keep = {"who": who, "days": days, "q": q}
        pills = "".join(f'<a class="pill{" here" if k == kind else ""}" href="/portal/logs?{esc(urlencode({"kind": k, **keep}))}">{n}</a>' for k, n in LOG_KINDS.items())
        option = lambda value, name, chosen: f'<option value="{esc(value)}"{" selected" if value == chosen else ""}>{esc(name)}</option>'
        selects = (f'<select name="who" aria-label="Người thao tác">{option("", "Mọi người", who)}{option("-", "Hệ thống", who)}{"".join(option(p, p, who) for p in people)}</select>'
                   f'<select name="days" aria-label="Khoảng thời gian">{"".join(option(k, n, days) for k, n in LOG_DAYS.items())}</select>')
        self.tools = (f'<form method="get" action="/portal/logs" class="search" id="find">{icon("search")}<input type="hidden" name="kind" value="{kind}">'
                      f'<input type="search" name="q" value="{esc(q)}" placeholder="Tìm theo video hoặc nội dung" aria-label="Tìm theo video hoặc nội dung"></form>')
        selects = selects.replace("<select ", '<select form="find" data-submit class="pill" ')
        feed = f'<ul class="card log">{out}</ul>' if out else empty("Không có hoạt động nào khớp bộ lọc.")
        return "Nhật ký", f'<div class="filters"><div class="row grow">{pills}</div><div class="row">{selects}<noscript><button class="btn sm" form="find">Lọc</button></noscript></div></div>{feed}', False

    # --- tài khoản và phân quyền ---

    def account(self):
        user = self.access.user
        info = (f'<ul class="lines facts"><li><span>Tên đăng nhập</span><b>{esc(user["username"])}</b></li><li><span>Họ tên</span><b>{esc(user["name"])}</b></li>'
                f'<li><span>Vai trò</span><b>{perms.ROLES[user["role"]]}</b></li></ul>')
        if user["id"] == ROOT_ID:
            form = '<p class="muted">Mật khẩu của quản trị viên gốc là REVIEW_PASSWORD trong file .env trên máy chủ.</p>'
        else:
            form = (f'<div class="note">{icon("alert")}<p>Bạn đang dùng mật khẩu tạm. Hãy đổi mật khẩu để bắt đầu.</p></div>' if user["must_change"] else "")
            form += ('<form method="post" action="/portal/account/password">'
                     '<label>Mật khẩu hiện tại<input type="password" name="old" autocomplete="current-password" required></label>'
                     '<label>Mật khẩu mới<small class="side">Ít nhất 10 ký tự</small><input type="password" name="new" minlength="10" maxlength="128" '
                     'autocomplete="new-password" required></label>'
                     '<label>Nhập lại mật khẩu mới<input type="password" name="again" minlength="10" maxlength="128" '
                     'autocomplete="new-password" required></label><button class="btn primary">Đổi mật khẩu</button></form>')
        return "Tài khoản", f'<div class="cols even">{card("Đổi mật khẩu", form)}{card("Thông tin", info)}</div>', False

    def users(self):
        """Tài khoản và quyền của vai trò trên cùng một trang."""
        rows = ""
        accounts = self.db.all("select a.*, (select count(*) from content where owner_id=a.id) made from account a order by id")
        for a in accounts:
            base, more = f"/portal/users/{a['id']}", ""
            role = f'<span class="pill">{perms.ROLES[a["role"]]}</span>'
            seen = f"vào lần cuối {self.friendly(a['last_login']).lower()}" if a["last_login"] else "chưa đăng nhập"
            note = f'<small>{a["made"]} nội dung, {seen}</small>'
            if not a["active"]:
                note += '<small class="bad">Đã khóa</small>'
            elif a["must_change"]:
                note += '<small class="late">Chưa đổi mật khẩu tạm</small>'
            if a["id"] == ROOT_ID:
                note = "<small>Quản lý bằng file .env</small>"
            elif a["id"] == self.access.user["id"]:
                note += "<small>Tài khoản của bạn</small>"
            else:
                other = "user" if a["role"] == "admin" else "admin"
                role = menu(perms.ROLES[a["role"]] + icon("down"), button(
                    base + "/role", f"Chuyển thành {perms.ROLES[other]}", "", f"Chuyển {a['username']} thành {perms.ROLES[other]}?",
                    f'<input type="hidden" name="role" value="{other}">'), "pill")
                more = menu(icon("dots"), (
                    button(base + "/lock", "Khóa tài khoản", "danger", f"Khóa {a['username']}? Người này bị đăng xuất ngay.")
                    if a["active"] else button(base + "/unlock", "Mở khóa", "primary"))
                    + button(base + "/password", "Đặt lại mật khẩu", "", f"Đặt lại mật khẩu của {a['username']}?",
                             '<input type="text" name="password" minlength="10" maxlength="128" required '
                             'autocomplete="off" placeholder="Mật khẩu tạm mới" aria-label="Mật khẩu tạm">'), "dots", "Thao tác")
            rows += (f'<li>{avatar(a["name"], a["id"] - 1)}<div class="grow"><b>{esc(a["name"])}</b><small>{esc(a["username"])}</small>{note}</div>{role}{more or "<i class=gap></i>"}</li>')
        roles = "".join(f'<option value="{k}">{v}</option>' for k, v in reversed(perms.ROLES.items()))
        add = ('<dialog id="add"><h2>Thêm thành viên</h2><form method="post" action="/portal/users/add">'
               '<label>Tên đăng nhập<input type="text" name="username" required minlength="3" maxlength="32" autocomplete="off" '
               'autocapitalize="none" placeholder="lan.nguyen"></label>'
               '<label>Họ tên<input type="text" name="name" required maxlength="80" autocomplete="off"></label>'
               f'<label>Vai trò<select name="role">{roles}</select></label>'
               '<label>Mật khẩu tạm<small class="side">Ít nhất 10 ký tự</small><input type="text" name="password" required minlength="10" maxlength="128" '
               'autocomplete="off"></label>'
               '<div class="row end"><button type="button" class="btn" data-close>Đóng</button><button class="btn primary">Tạo tài khoản</button></div></form></dialog>')
        self.tools = f'<a class="btn primary" href="#add">{icon("plus")}Thêm thành viên</a>'
        now_on, table, last = perms.matrix(self.db), "", ""
        for key, (group, label, note, _, editable) in perms.PERMS.items():
            if group != last:
                table, last = table + f'<tr class="group"><th colspan="3">{group}</th></tr>', group
            box = switch("perm", now_on[key], f"Người dùng: {label}", key) if editable else '<small>Không bao giờ</small>'
            table += f'<tr><td>{label}<small>{note}</small></td><td>{icon("check")}</td><td>{box}</td></tr>'
        table = (f'<table class="matrix"><thead><tr><th>Chức năng</th><th>{perms.ROLES["admin"]}</th>'
                 f'<th>{perms.ROLES["user"]}</th></tr></thead><tbody>{table}</tbody></table>')
        body = (f'<div class="cols members"><div><header class="bare-head"><h2>{len(accounts)} tài khoản</h2></header><ul class="card lines people">{rows}</ul>'
                f'<p class="hint">{icon("shield")}Tài khoản mới nhận mật khẩu tạm và phải tự đổi ở lần đăng nhập đầu.</p></div>'
                '<div id="quyen"><header class="bare-head"><h2>Quyền theo vai trò</h2><small>Có hiệu lực ngay khi bật</small></header>'
                f'<form method="post" action="/portal/permissions" class="card" data-live>{table}<noscript><button class="btn primary">Lưu quyền</button></noscript></form></div></div>{add}')
        return "Thành viên", body, False
