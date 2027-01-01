"""Giao diện quản trị /portal. Trả HTML; mọi thay đổi đi qua Service."""
import html
import json
from datetime import datetime, timedelta, timezone

from . import settings, video
from .core import now

STATUS = {"idea": "Ý tưởng", "scripting": "AI đang viết", "rendering": "Đang dựng", "rendering_import": "Đang nhập",
          "review": "Chờ duyệt", "approved": "Đã duyệt", "rejected": "Từ chối", "failed": "Lỗi",
          "queued": "Chờ đăng", "working": "Đang đăng", "published": "Đã đăng", "inbox": "Nháp TikTok",
          "needs_check": "Cần kiểm tra", "cancelled": "Đã hủy"}
TONE = {"review": "warn", "needs_check": "warn", "failed": "bad", "published": "ok", "inbox": "ok",
        "approved": "ok", "scripting": "busy", "rendering": "busy", "working": "busy"}
BUSY = ("scripting", "rendering", "working")
NAV = [("", "Tổng quan"), ("ideas", "Ý tưởng"), ("videos", "Video"), ("schedule", "Lịch đăng"),
       ("assets", "Ảnh nền"), ("settings", "Cấu hình"), ("logs", "Nhật ký")]
PLATFORMS = ("facebook", "instagram", "tiktok")


def esc(value):
    return html.escape(str("" if value is None else value), quote=True)


def badge(status):
    return f'<span class="badge {TONE.get(status, "")}">{STATUS.get(status, esc(status))}</span>'


def button(action, label, cls="", confirm="", extra=""):
    ask = f' data-confirm="{esc(confirm)}"' if confirm else ""
    return (f'<form method="post" action="{action}" class="inline"{ask}>{extra}'
            f'<button class="btn {cls}">{label}</button></form>')


def table(heads, rows, empty="Chưa có dữ liệu."):
    if not rows:
        return f'<p class="empty">{empty}</p>'
    head = "".join(f"<th>{h}</th>" for h in heads)
    body = "".join("<tr>" + "".join(f'<td data-l="{heads[i]}">{c}</td>' for i, c in enumerate(r)) + "</tr>"
                   for r in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def card(title, body, cls=""):
    return f'<section class="card {cls}"><h2>{title}</h2>{body}</section>'


class Portal:
    def __init__(self, service):
        self.service, self.db, self.cfg = service, service.db, service.cfg
        self.tz = timezone(timedelta(hours=self.cfg.tz_offset))

    def when(self, ts):
        return datetime.fromtimestamp(ts, self.tz).strftime("%d/%m %H:%M") if ts else ""

    def parse_when(self, text):
        return datetime.fromisoformat(text).replace(tzinfo=self.tz).timestamp() if text else None

    def link(self, content_id, text):
        return f'<a href="/portal/video/{content_id}">#{content_id} {esc(text)}</a>'

    def page(self, active, title, body, flash=None, refresh=False):
        nav = "".join(f'<a class="{"here" if k == active else ""}" href="/portal{"/" + k if k else ""}">{n}</a>'
                      for k, n in NAV)
        toast = f'<div class="toast {flash[0]}" role="status">{esc(flash[1])}</div>' if flash else ""
        return (SHELL.replace("__NAV__", nav).replace("__TITLE__", esc(title))
                .replace("__REFRESH__", ' data-refresh="1"' if refresh else "")
                .replace("__TOAST__", toast).replace("__BODY__", body))

    # --- Tổng quan ---

    def dashboard(self):
        db, cfg, t = self.db, self.cfg, now()
        count = {r["status"]: r["n"] for r in db.all("select status,count(*) n from content group by status")}
        problems = db.one("select count(*) n from job where status in ('failed','needs_check')")["n"]
        posted = db.one("select count(*) n from job where done_at>?", t - 86400)["n"]
        stats = "".join(
            f'<a class="stat {tone}" href="{href}"><b>{value}</b><span>{label}</span></a>' for label, value, tone, href in [
                ("Ý tưởng chờ", count.get("idea", 0), "", "/portal/ideas"),
                ("Chờ duyệt", count.get("review", 0), "warn", "/portal/videos?status=review"),
                ("Cần xử lý", problems + count.get("failed", 0), "bad", "#todo"),
                ("Đăng 24 giờ", posted, "ok", "/portal/schedule")])
        last = db.one("select value from kv where key='last_tick'")
        alive = bool(last) and t - float(last["value"]) < 600
        checks = [
            (settings.ready(cfg, "ai"), "Khóa Claude API", "/portal/settings"),
            (settings.ready(cfg, "tts"), "Giọng đọc ElevenLabs", "/portal/settings"),
            (bool(cfg.enabled_platforms()), "Ít nhất một nền tảng đăng bài", "/portal/settings"),
            (settings.ready(cfg, "telegram"), "Thông báo Telegram", "/portal/settings"),
            (bool(video.assets(cfg)), "Ảnh hoặc clip nền (không có thì nền một màu)", "/portal/assets"),
            (alive, "n8n đang gọi lịch đăng", "/portal/logs"),
        ]
        setup = "".join(f'<li class="{"done" if ok else ""}"><a href="{href}">{label}</a></li>'
                        for ok, label, href in checks)
        todo = [[self.link(r["id"], r["topic"]), badge(r["status"]), esc(r["error"])[:160]] for r in
                db.all("select * from content where status in ('review','failed') order by id desc limit 30")]
        todo += [[self.link(r["content_id"], r["topic"]), f'{r["platform"]} {badge(r["status"])}', esc(r["error"])[:160]]
                 for r in db.all("select j.*,c.topic from job j join content c on c.id=j.content_id "
                                 "where j.status in ('failed','needs_check') order by j.id desc limit 30")]
        upcoming = [[self.when(r["scheduled_at"]), r["platform"], self.link(r["content_id"], r["topic"]),
                     badge(r["status"])] for r in
                    db.all("select j.*,c.topic from job j join content c on c.id=j.content_id "
                           "where j.status in ('queued','working') order by j.scheduled_at limit 10")]
        caps = []
        for p in PLATFORMS:
            used = db.one("select count(*) n from job where platform=? and done_at>?", p, t - 86400)["n"]
            width = min(100, int(used * 100 / cfg.caps[p])) if cfg.caps[p] else 100
            state = "Đã cấu hình" if p in cfg.enabled_platforms() else "Chưa cấu hình"
            caps.append(f'<div class="meter"><span>{p} · {state}</span><span>{used}/{cfg.caps[p]}</span>'
                        f'<i><u style="width:{width}%"></u></i></div>')
        body = (f'<div class="stats">{stats}</div><div class="grid">'
                + card("Sẵn sàng vận hành", f'<ul class="checks">{setup}</ul>')
                + card("Hạn mức 24 giờ", "".join(caps)) + "</div>"
                + f'<div id="todo">{card("Cần bạn xử lý", table(["Nội dung", "Trạng thái", "Chi tiết"], todo, "Không có việc tồn."))}</div>'
                + card("Sắp đăng", table(["Giờ", "Nền tảng", "Nội dung", "Trạng thái"], upcoming, "Chưa có lịch.")))
        return "Tổng quan", body, bool(count.get("scripting") or count.get("rendering"))

    # --- Ý tưởng ---

    def ideas(self):
        rows = []
        items = self.db.all("select * from content where status in ('idea','scripting','rendering') order by id")
        for r in items:
            actions = ""
            if r["status"] == "idea":
                actions = (button(f"/portal/video/{r['id']}/write", "Viết & dựng ngay", "primary")
                           + button(f"/portal/video/{r['id']}/delete", "Xóa", "danger", "Xóa ý tưởng này?"))
            note = f'<br><small class="bad">{esc(r["error"])[:160]}</small>' if r["error"] else ""
            rows.append([self.link(r["id"], r["topic"]) + note, badge(r["status"]), actions])
        add = ('<form method="post" action="/portal/ideas/add"><label>Chủ đề (mỗi dòng một ý tưởng)'
               '<textarea name="topics" required rows="4" placeholder="5 mẹo tiết kiệm điện mùa hè"></textarea></label>'
               '<label>Tư liệu nguồn (AI chỉ dùng dữ kiện ở đây)<textarea name="material" rows="5"></textarea></label>'
               '<button class="btn primary">Thêm ý tưởng</button></form>')
        body = card("Thêm ý tưởng", add) + card(
            "Hàng chờ", table(["Chủ đề", "Trạng thái", "Thao tác"], rows, "Chưa có ý tưởng nào."))
        return "Ý tưởng", body, any(r["status"] in BUSY for r in items)

    # --- Video ---

    def videos(self, status=""):
        statuses = ["review", "approved", "failed", "rejected"]
        chosen = status if status in statuses else ""
        sql = "select * from content where status not in ('idea')"
        args = []
        if chosen:
            sql, args = sql + " and status=?", [chosen]
        items = self.db.all(sql + " order by id desc limit 100", *args)
        tabs = "".join(f'<a class="tab {"here" if s == chosen else ""}" href="/portal/videos{"?status=" + s if s else ""}">'
                       f'{STATUS.get(s, "Tất cả")}</a>' for s in ["", *statuses])
        rows = [[self.link(r["id"], r["topic"]), badge(r["status"]), self.when(r["created_at"])] for r in items]
        upload = ('<form id="upload-video" data-upload="/portal/upload/video"><label>File MP4 dọc 9:16, 3-90 giây'
                  '<input type="file" name="file" accept="video/mp4" required></label>'
                  '<label>Caption<textarea name="caption" rows="3" required></textarea></label>'
                  '<label class="row"><input type="checkbox" name="ai"> Video do AI tạo (gắn nhãn AI)</label>'
                  '<progress max="100" value="0" hidden></progress>'
                  '<button class="btn primary">Tải lên</button></form>')
        body = (f'<nav class="tabs">{tabs}</nav>' + card("Danh sách", table(["Nội dung", "Trạng thái", "Tạo lúc"], rows))
                + card("Tải video dựng sẵn", upload))
        return "Video", body, any(r["status"] in BUSY for r in items)

    def detail(self, content_id):
        c = self.service.get(content_id)
        cid, status = c["id"], c["status"]
        script = json.loads(c["script"]) if c["script"] else {}
        jobs = self.db.all("select * from job where content_id=? order by id", cid)
        base = f"/portal/video/{cid}"
        head = f'<p>{badge(status)} <span class="bad">{esc(c["error"])}</span></p>'
        parts = [card(f"#{cid} {esc(c['topic'])}", head + self.content_actions(c, jobs))]
        if c["video"]:
            parts.append(card("Xem trước", f'<video controls preload="metadata" src="/media/{esc(c["video"])}"></video>'))
        flags = "".join(f"<li>{esc(f)}</li>" for f in script.get("fact_flags", []))
        if flags:
            parts.append(card("⚠ Cần kiểm chứng trước khi duyệt", f"<ul>{flags}</ul>", "warn"))
        if status in ("idea", "failed"):
            parts.append(card("Sửa ý tưởng", f'<form method="post" action="{base}/update"><label>Chủ đề'
                              f'<input type="text" name="topic" required value="{esc(c["topic"])}"></label><label>Tư liệu'
                              f'<textarea name="material" rows="5">{esc(c["material"])}</textarea></label>'
                              '<button class="btn">Lưu</button></form>'))
        if status in ("review", "failed") and "scenes" in script:
            scenes = "".join(f'<label>Cảnh {i + 1}<textarea name="voiceover" rows="2">{esc(s["voiceover"])}</textarea></label>'
                             for i, s in enumerate(script["scenes"]))
            parts.append(card("Lời đọc", f'<form method="post" action="{base}/script">{scenes}'
                              '<label>Thêm cảnh (để trống nếu không cần)<textarea name="voiceover" rows="2"></textarea></label>'
                              '<button class="btn">Lưu và dựng lại video</button></form>'))
        if status == "review":
            fields = ""
            for p in self.cfg.enabled_platforms():
                note = " (chỉ vào hộp nháp)" if p == "tiktok" else ""
                fields += (f'<fieldset><label class="row"><input type="checkbox" name="platform" value="{p}" checked> '
                           f'<b>{p}</b>{note}</label><textarea name="caption_{p}" rows="4" maxlength="2200">'
                           f'{esc(script.get("captions", {}).get(p))}</textarea></fieldset>')
            if fields:
                fields = (f'<form method="post" action="{base}/approve">{fields}<label>Giờ đăng (UTC{self.cfg.tz_offset:+g}, '
                          'để trống = ngay)<input type="datetime-local" name="when"></label>'
                          '<button class="btn primary">Duyệt và lên lịch</button></form>')
            else:
                fields = '<p class="empty">Chưa cấu hình nền tảng nào. <a href="/portal/settings">Mở Cấu hình</a></p>'
            parts.append(card("Duyệt và đăng", fields))
        if jobs:
            rows = [[j["platform"], self.when(j["scheduled_at"]), badge(j["status"]), esc(j["error"])[:200],
                     self.job_actions(j, cid)] for j in jobs]
            parts.append(card("Bài đăng", table(["Nền tảng", "Giờ", "Trạng thái", "Ghi chú", "Thao tác"], rows)))
        busy = status in BUSY or any(j["status"] == "working" for j in jobs)
        return f"Video #{cid}", "".join(parts), busy

    def content_actions(self, c, jobs):
        base, status, out = f"/portal/video/{c['id']}", c["status"], ""
        if status == "idea":
            out += button(base + "/write", "Viết & dựng ngay", "primary")
        if status == "failed":
            out += button(base + "/retry", "Thử lại", "primary")
        if status == "review":
            out += button(base + "/reject", "Từ chối", "danger", "Từ chối video này?")
        if status == "approved" and all(j["status"] in ("cancelled", "failed") and not j["publish_sent"] for j in jobs):
            out += button(base + "/back", "Đưa về chờ duyệt")
        if status in ("idea", "review", "rejected", "failed") and not jobs:
            out += button(base + "/delete", "Xóa", "danger", "Xóa hẳn nội dung này?")
        return out

    def job_actions(self, j, content_id):
        base, extra = f"/portal/job/{j['id']}", f'<input type="hidden" name="content" value="{content_id}">'
        if j["status"] == "queued" and not j["publish_sent"]:
            picker = extra + '<input type="datetime-local" name="when" required aria-label="Giờ mới">'
            return (button(base + "/now", "Đăng ngay", "primary", "Đăng ngay bây giờ?", extra)
                    + button(base + "/reschedule", "Đổi giờ", "", "", picker)
                    + button(base + "/cancel", "Hủy", "danger", "Hủy bài đăng này?", extra))
        if j["status"] == "cancelled":
            return button(base + "/restore", "Khôi phục", "", "", extra)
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
                            "limit 100")
        rows = [[self.when(j["scheduled_at"]), j["platform"], self.link(j["content_id"], j["topic"]), badge(j["status"]),
                 self.job_actions(j, 0)] for j in items]
        body = card("Bài đăng", table(["Giờ", "Nền tảng", "Nội dung", "Trạng thái", "Thao tác"], rows, "Chưa có lịch."))
        return "Lịch đăng", body, any(j["status"] == "working" for j in items)

    def assets(self):
        rows = [[esc(p.name), f"{p.stat().st_size / 1e6:.1f} MB",
                 button("/portal/assets/delete", "Xóa", "danger", "Xóa file này?",
                        f'<input type="hidden" name="name" value="{esc(p.name)}">')] for p in video.assets(self.cfg)]
        upload = ('<form data-upload="/portal/upload/asset"><label>Ảnh hoặc clip (jpg, png, webp, mp4, mov, webm)'
                  '<input type="file" name="file" required accept=".jpg,.jpeg,.png,.webp,.mp4,.mov,.webm"></label>'
                  '<progress max="100" value="0" hidden></progress><button class="btn primary">Tải lên</button></form>'
                  '<p><small>Chỉ dùng hình bạn có quyền sử dụng. Tối đa 200 MB.</small></p>')
        return "Ảnh nền", card("Tải lên", upload) + card("Thư viện", table(["File", "Dung lượng", ""], rows)), False

    def settings_form(self):
        cfg, cards = self.cfg, []
        for name, title, color, keys in settings.GROUPS:
            ok = settings.ready(cfg, name)
            state = "" if name == "limits" else (
                f'<span class="badge {"ok" if ok else ""}">{"Đã cấu hình" if ok else "Chưa cấu hình"}</span>')
            test = "" if name == "limits" else (
                f'<div class="test"><button type="button" class="btn" data-test="{name}">Kiểm tra kết nối</button>'
                '<span class="result" role="status"></span></div>')
            fields = "".join(self.setting_field(k) for k in keys)
            cards.append(f'<section class="card" style="border-top:3px solid {color}"><h2>{title} {state}</h2>'
                         f'{fields}{test}</section>')
        body = ('<p class="hint">Khóa bí mật chỉ nhập được, không hiển thị lại. Ô để trống thì giữ nguyên. '
                'Lưu trước khi kiểm tra kết nối.</p>'
                f'<form method="post" action="/portal/settings"><div class="grid">{"".join(cards)}</div>'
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
        rows = [[self.when(e["at"]), f'<span class="{"bad" if e["level"] == "error" else ""}">{esc(e["message"])}</span>',
                 f'<a href="/portal/video/{e["content_id"]}">#{e["content_id"]}</a>' if e["content_id"] else ""]
                for e in self.db.all("select * from event order by id desc limit 200")]
        last = self.db.one("select value from kv where key='last_tick'")
        seen = self.when(float(last["value"])) if last else "chưa lần nào"
        return "Nhật ký", card("Hoạt động gần đây", f"<p>n8n gọi lịch đăng lần cuối: <b>{seen}</b></p>"
                               + table(["Lúc", "Sự kiện", "Nội dung"], rows)), False


SHELL = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>__TITLE__ · Autopost</title>
<style>
:root{--bg:#f4f6fb;--card:#fff;--text:#111827;--muted:#6b7280;--line:#e5e7eb;--input:#f9fafb;--brand:#4f46e5}
@media (prefers-color-scheme:dark){:root{--bg:#0b0f1a;--card:#141a29;--text:#e5e7eb;--muted:#9aa3b5;--line:#263048;--input:#0f1524;--brand:#818cf8}}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--text)}
a{color:var(--brand)}.layout{display:grid;grid-template-columns:220px 1fr;min-height:100vh}
aside{background:linear-gradient(170deg,#312e81,#6b21a8);color:#fff;padding:20px 12px;position:sticky;top:0;height:100vh}
aside b{display:block;font-size:20px;padding:0 10px 16px}aside a{display:block;color:#fff;text-decoration:none;padding:10px 12px;border-radius:10px;transition:background .2s,transform .2s}
aside a:hover{background:rgba(255,255,255,.14);transform:translateX(3px)}aside a.here{background:rgba(255,255,255,.24);font-weight:600}
main{padding:24px;max-width:1150px;width:100%;min-width:0}h1{margin:0 0 18px;font-size:25px}h2{font-size:16px;margin:0 0 12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px;margin-bottom:16px;box-shadow:0 6px 20px rgba(15,23,42,.07);animation:rise .4s both;min-width:0}
.card.warn{border-left:4px solid #d97706}.grid{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));align-items:start}.grid .card{margin:0}.grid{margin-bottom:16px}
.stats{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));margin-bottom:16px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px;text-decoration:none;color:var(--text);transition:transform .2s,box-shadow .2s}
.stat:hover{transform:translateY(-3px);box-shadow:0 14px 30px rgba(15,23,42,.16)}.stat b{display:block;font-size:30px}.stat span{color:var(--muted)}
.stat.warn b{color:#d97706}.stat.bad b{color:#dc2626}.stat.ok b{color:#059669}
label{display:block;font-weight:600;font-size:13px;margin-bottom:10px}label.row{display:flex;gap:8px;align-items:center;font-weight:400}
input[type=text],input[type=password],input[type=number],input[type=datetime-local],select,textarea{display:block;width:100%;margin-top:4px;padding:10px 12px;border-radius:10px;border:1px solid var(--line);background:var(--input);color:var(--text);font:inherit}
input:focus,textarea:focus,select:focus{outline:2px solid var(--brand);outline-offset:1px}input[type=file]{display:block;margin-top:6px}
fieldset{border:1px solid var(--line);border-radius:12px;margin:0 0 12px;padding:12px}small{display:block;color:var(--muted);font-weight:400}
.btn{font:inherit;cursor:pointer;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--text);padding:8px 14px;transition:transform .1s,filter .2s}
.btn:hover{filter:brightness(1.12)}.btn:active{transform:scale(.96)}.btn:disabled{opacity:.5;cursor:wait}
.btn.primary{background:linear-gradient(120deg,#4f46e5,#9333ea);color:#fff;border:0}.btn.danger{color:#dc2626;border-color:#dc262655}
.inline{display:inline-flex;gap:6px;align-items:center;margin:0 6px 6px 0}.inline input[type=datetime-local]{width:auto;margin:0;padding:7px}
.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:9px 8px;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted);font-size:12px;text-transform:uppercase}
.badge{display:inline-block;font-size:12px;font-weight:600;padding:2px 10px;border-radius:99px;background:rgba(148,163,184,.22);white-space:nowrap}
.badge.ok{background:rgba(16,185,129,.16);color:#059669}.badge.warn{background:rgba(217,119,6,.16);color:#d97706}.badge.bad{background:rgba(220,38,38,.14);color:#dc2626}
.badge.busy{background:rgba(79,70,229,.16);color:var(--brand);animation:pulse 1.4s infinite}
.bad{color:#dc2626}.empty,.hint{color:var(--muted)}.tabs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px}
.tab{padding:6px 14px;border-radius:99px;border:1px solid var(--line);text-decoration:none;background:var(--card)}.tab.here{background:var(--brand);color:#fff}
.checks{list-style:none;padding:0;margin:0}.checks li{padding:6px 0}.checks li:before{content:"○";margin-right:10px;color:#d97706;font-weight:700}.checks li.done:before{content:"✓";color:#059669}
.meter{display:grid;grid-template-columns:1fr auto;margin-bottom:14px}.meter i{grid-column:1/-1;height:8px;background:var(--line);border-radius:9px;overflow:hidden}.meter u{display:block;height:100%;background:linear-gradient(90deg,#4f46e5,#db2777);transition:width .6s}
video{display:block;max-width:100%;max-height:70vh;margin:auto;border-radius:12px;background:#000}progress{width:100%;margin-bottom:10px}
.secret{display:flex;gap:6px;align-items:end}.secret input{flex:1}.test{border-top:1px dashed var(--line);padding-top:12px}.result{display:block;font-size:13px;margin-top:6px;overflow-wrap:anywhere}.result.ok{color:#059669}.result.bad{color:#dc2626}
.savebar{position:sticky;bottom:0;padding:12px;background:var(--bg);text-align:right}
.toast{position:fixed;top:16px;right:16px;max-width:min(420px,90vw);z-index:9;color:#fff;background:#059669;padding:12px 18px;border-radius:12px;box-shadow:0 12px 30px rgba(0,0,0,.3);animation:slide .3s both,fade .4s 6s forwards}
.toast.error{background:#dc2626;animation:slide .3s both}
@keyframes rise{from{opacity:0;transform:translateY(10px)}}@keyframes slide{from{opacity:0;transform:translateX(24px)}}@keyframes fade{to{opacity:0;visibility:hidden}}@keyframes pulse{50%{opacity:.45}}
@media (max-width:760px){.layout{display:block}aside{position:static;height:auto;display:flex;overflow-x:auto;gap:4px;padding:10px}aside b{display:none}aside a{white-space:nowrap}main{padding:14px}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style></head><body__REFRESH__>__TOAST__<div class="layout"><aside><b>▶ Autopost</b>__NAV__</aside><main><h1>__TITLE__</h1>__BODY__</main></div>
<script>
let dirty=false;document.addEventListener('input',()=>dirty=true);
document.querySelectorAll('form[method=post]').forEach(f=>f.addEventListener('submit',e=>{
 if(f.dataset.confirm&&!confirm(f.dataset.confirm)){e.preventDefault();return}
 const b=f.querySelector('button.btn:not([type=button])');if(b)setTimeout(()=>b.disabled=true,0)}));
document.querySelectorAll('.eye').forEach(b=>b.onclick=()=>{const i=b.previousElementSibling,s=i.type==='password';i.type=s?'text':'password';b.textContent=s?'Ẩn':'Hiện'});
document.querySelectorAll('[data-test]').forEach(b=>b.onclick=async()=>{const o=b.nextElementSibling;b.disabled=true;o.className='result';o.textContent='Đang kiểm tra…';
 try{const d=await(await fetch('/portal/test/'+b.dataset.test,{method:'POST'})).json();o.className='result '+(d.ok?'ok':'bad');o.textContent=d.message||d.error}
 catch(e){o.className='result bad';o.textContent='Không gọi được máy chủ'}b.disabled=false});
document.querySelectorAll('form[data-upload]').forEach(f=>f.addEventListener('submit',e=>{e.preventDefault();
 const file=f.file.files[0],bar=f.querySelector('progress'),btn=f.querySelector('button');if(!file)return;
 if(file.size>200e6){alert('File lớn hơn 200 MB');return}
 const q=new URLSearchParams({name:file.name});if(f.caption){q.set('caption',f.caption.value);if(f.ai.checked)q.set('ai','1')}
 const x=new XMLHttpRequest();x.open('PUT',f.dataset.upload+'?'+q);btn.disabled=true;bar.hidden=false;
 x.upload.onprogress=p=>{if(p.lengthComputable)bar.value=p.loaded*100/p.total};
 x.onload=()=>{let d={};try{d=JSON.parse(x.responseText)}catch(e){}
  if(x.status===201){location.href=d.next}else{alert(d.error||('Tải lên lỗi '+x.status));btn.disabled=false;bar.hidden=true}};
 x.onerror=()=>{alert('Mất kết nối khi tải lên');btn.disabled=false};x.send(file)}));
if(document.body.dataset.refresh)setInterval(()=>{const playing=[...document.querySelectorAll('video')].some(v=>!v.paused);
 if(!dirty&&!playing&&!document.hidden)location.reload()},5000);
</script></body></html>"""
