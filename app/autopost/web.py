"""HTTP: API cho n8n, trang duyệt cho người dùng, file media cho nền tảng."""
import base64
import hmac
import html
import json
import re
import shutil
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import settings
from .core import Config, notify, now
from .service import Rejected, Service

PAGE = """<!doctype html><html lang="vi"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Duyệt video</title>
<style>body{{font:16px system-ui;max-width:640px;margin:auto;padding:16px}}textarea{{width:100%;height:90px}}
video{{width:100%;max-height:70vh}}table{{width:100%;border-collapse:collapse}}
td,th{{border-bottom:1px solid #ddd;padding:6px;text-align:left}}.bad{{color:#b00020}}.ok{{color:#0a7a30}}button{{padding:10px 18px;margin:6px 6px 6px 0}}</style>
<p><a href="/review/overview">Tổng quan</a> · <a href="/review">Danh sách</a> · <a href="/setup">Cấu hình</a></p>{body}</html>"""


def esc(value):
    return html.escape(str(value or ""), quote=True)


def make_handler(service: Service):
    cfg = service.cfg
    tz = timezone(timedelta(hours=cfg.tz_offset))

    def start_render(content_id):
        threading.Thread(target=service.render, args=(content_id,), daemon=True).start()

    class Handler(BaseHTTPRequestHandler):
        timeout = 60

        def log_message(self, fmt, *args):
            print(self.command, urlsplit(self.path).path.split("/")[1:2], args[1] if len(args) > 1 else "", flush=True)

        def reply(self, code, body, ctype="application/json", headers=()):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False)
            if isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", f"{ctype}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            for key, value in headers:
                self.send_header(key, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def body(self):
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 <= length <= 1_000_000:
                raise Rejected("yêu cầu quá lớn")
            return self.rfile.read(length)

        def authorized(self, path):
            got = self.headers.get("Authorization", "")
            if path.startswith("/api/"):
                ok = bool(cfg.api_token) and hmac.compare_digest(got.encode(), f"Bearer {cfg.api_token}".encode())
                if not ok:
                    self.reply(401, {"error": "unauthorized"})
                return ok
            expected = "Basic " + base64.b64encode(f"admin:{cfg.review_password}".encode()).decode()
            ok = bool(cfg.review_password) and hmac.compare_digest(got.encode(), expected.encode())
            if not ok:
                time.sleep(0.5)  # làm chậm dò mật khẩu
                self.reply(401, "Cần đăng nhập", "text/plain",
                           [("WWW-Authenticate", 'Basic realm="autopost", charset="UTF-8"')])
            return ok

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            path = urlsplit(self.path).path
            try:
                if path == "/health":
                    return self.reply(200, {"ok": True})
                if path.startswith("/media/"):
                    return self.media(path[7:])
                if not self.authorized(path):
                    return
                if path == "/api/ideas/next":
                    return self.reply(200, service.next_idea())
                if path == "/setup":
                    saved = urlsplit(self.path).query == "saved=1"
                    return self.settings_page(saved=saved)
                if path == "/review/overview":
                    return self.page(self.overview(), [("Refresh", "60")])
                if path in ("/", "/review"):
                    return self.page(self.index())
                if m := re.fullmatch(r"/review/(\d+)", path):
                    return self.page(self.detail(int(m[1])))
                self.reply(404, {"error": "not found"})
            except Rejected as exc:
                self.reply(400, {"error": str(exc)})

        def do_POST(self):
            path = urlsplit(self.path).path
            try:
                raw = self.body()
                if not self.authorized(path):
                    return
                if path.startswith("/api/"):
                    return self.api(path, json.loads(raw or b"{}"))
                # Chống CSRF: form phải gửi từ chính trang này.
                origin = self.headers.get("Origin", "")
                if urlsplit(origin).netloc != self.headers.get("Host"):
                    return self.reply(403, {"error": "origin không hợp lệ"})
                self.form(path, parse_qs(raw.decode(), keep_blank_values=True))
            except Rejected as exc:
                self.reply(400, {"error": str(exc)})
            except (ValueError, KeyError, TypeError, AttributeError):
                self.reply(400, {"error": "dữ liệu không hợp lệ"})

        def api(self, path, data):
            if path == "/api/ideas":
                return self.reply(201, {"id": service.add_idea(data["topic"], data.get("material", ""))})
            if m := re.fullmatch(r"/api/content/(\d+)/script", path):
                service.save_script(int(m[1]), data)
                start_render(int(m[1]))
                return self.reply(202, {"id": int(m[1]), "status": "rendering"})
            if path == "/api/import":
                return self.reply(201, {"id": service.import_video(
                    data["file"], data["caption"], data.get("ai_generated", False))})
            if path == "/api/tick":
                return self.reply(200, service.tick())
            if path == "/api/alert":
                notify(cfg, "n8n lỗi: " + str(data.get("message", ""))[:1000])
                return self.reply(200, {"ok": True})
            self.reply(404, {"error": "not found"})

        def form(self, path, data):
            first = {k: v[0] for k, v in data.items()}
            if path == "/setup":
                errors = settings.save(service, first)
                if errors:
                    return self.settings_page(errors=errors)
                target = "/setup?saved=1"
            elif m := re.fullmatch(r"/setup/test/(facebook|instagram|tiktok|tts|telegram)", path):
                ok, message = settings.test_connection(service, m[1])
                return self.reply(200, {"ok": ok, "message": message})
            elif path == "/review/idea":
                service.add_idea(first.get("topic", ""), first.get("material", ""))
                target = "/review"
            elif m := re.fullmatch(r"/review/(\d+)/(approve|reject)", path):
                content_id = int(m[1])
                if m[2] == "reject":
                    service.reject(content_id)
                else:
                    when = first.get("when", "")
                    scheduled = datetime.fromisoformat(when).replace(tzinfo=tz).timestamp() if when else now()
                    captions = {p: first.get(f"caption_{p}", "").replace("\r\n", "\n") for p in data.get("platform", [])}
                    service.approve(content_id, captions, scheduled)
                target = f"/review/{content_id}"
            elif m := re.fullmatch(r"/review/job/(\d+)/(published|retry)", path):
                service.resolve(int(m[1]), m[2])
                target = "/review"
            else:
                return self.reply(404, {"error": "not found"})
            self.reply(303, "", "text/plain", [("Location", target)])

        def page(self, body, headers=()):
            self.reply(200, PAGE.format(body=body), "text/html", [("Cache-Control", "no-store"), *headers])

        def settings_page(self, **state):
            self.reply(200, settings.render(cfg, **state), "text/html", [
                ("Cache-Control", "no-store"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "same-origin")])

        def overview(self):
            db, t = service.db, now()
            fmt = lambda ts: datetime.fromtimestamp(ts, tz).strftime("%d/%m %H:%M")

            def flag(good, yes, no):
                return f'<span class="{"ok" if good else "bad"}">{yes if good else no}</span>'

            def table(heads, rows):
                if not rows:
                    return "<p>Không có.</p>"
                head = "".join(f"<th>{h}</th>" for h in heads)
                body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
                return f"<table><tr>{head}</tr>{body}</table>"

            def link(cid, text):
                return f'<a href="/review/{cid}">#{cid} {esc(text)}</a>'

            last = db.one("select value from kv where key='last_tick'")
            alive = bool(last) and t - float(last["value"]) < 600
            enabled = cfg.enabled_platforms()
            health = [
                ["Lịch đăng (n8n W2)", flag(alive, "đang chạy", "chưa thấy chạy trong 10 phút")
                 + (f" · lần cuối {fmt(float(last['value']))}" if last else "")],
                ["Giọng đọc", flag(cfg.tts_key and cfg.tts_voice, "đã cấu hình", "thiếu khóa")],
                ["Telegram", flag(cfg.telegram_token and cfg.telegram_chat, "đã cấu hình", "thiếu khóa")],
            ]
            for p in ("facebook", "instagram", "tiktok"):
                used = db.one("select count(*) n from job where platform=? and done_at>?", p, t - 86400)["n"]
                health.append([p, flag(p in enabled, "đã cấu hình", "chưa cấu hình")
                               + f" · 24 giờ qua: {used}/{cfg.caps[p]}"])
            scripts = db.one("select count(*) n from content where scripted_at>?", t - 86400)["n"]
            health.append(["Kịch bản AI 24 giờ", f"{scripts}/{cfg.max_scripts}"])

            todo = [[link(r["id"], r["topic"]), "chờ duyệt", ""] for r in
                    db.all("select * from content where status='review' order by id")]
            todo += [[link(r["id"], r["topic"]), "nội dung lỗi", esc(r["error"])[:160]] for r in
                     db.all("select * from content where status='failed' order by id desc limit 10")]
            todo += [[link(r["content_id"], r["topic"]), f'{r["platform"]}: {r["status"]}', esc(r["error"])[:160]]
                     for r in db.all("select j.*, c.topic from job j join content c on c.id=j.content_id "
                                     "where j.status in ('failed','needs_check') order by j.id desc limit 20")]
            upcoming = [[fmt(r["scheduled_at"]), r["platform"], link(r["content_id"], r["topic"]), r["status"]]
                        for r in db.all("select j.*, c.topic from job j join content c on c.id=j.content_id "
                                        "where j.status in ('queued','working') order by j.scheduled_at limit 20")]
            done = [[fmt(r["done_at"]), r["platform"], link(r["content_id"], r["topic"]),
                     "nháp TikTok" if r["status"] == "inbox" else "đã đăng"]
                    for r in db.all("select j.*, c.topic from job j join content c on c.id=j.content_id "
                                    "where j.done_at is not null order by j.done_at desc limit 10")]
            names = {"idea": "ý tưởng", "scripting": "đang viết", "rendering": "đang dựng",
                     "review": "chờ duyệt", "approved": "đã duyệt", "rejected": "từ chối", "failed": "lỗi"}
            counts = db.all("select status, count(*) n from content group by status")
            summary = " · ".join(f'{names.get(r["status"], r["status"])}: <b>{r["n"]}</b>' for r in counts)
            return (f"<h2>Tổng quan vận hành</h2><p>{summary or 'Chưa có nội dung.'}</p>"
                    + "<h3>Hệ thống</h3>" + table(["Mục", "Tình trạng"], health)
                    + "<h3>Cần bạn xử lý</h3>" + table(["Nội dung", "Việc", "Chi tiết"], todo)
                    + "<h3>Sắp đăng</h3>" + table(["Giờ", "Nền tảng", "Nội dung", "Trạng thái"], upcoming)
                    + "<h3>Đăng gần đây</h3>" + table(["Giờ", "Nền tảng", "Nội dung", "Kết quả"], done)
                    + "<p>Trang tự làm mới mỗi phút.</p>")

        def index(self):
            rows = service.db.all("select * from content order by id desc limit 50")
            items = "".join(f'<li><a href="/review/{r["id"]}">#{r["id"]} {esc(r["topic"])}</a> — {r["status"]}</li>'
                            for r in rows)
            return ('<h2>Thêm ý tưởng</h2><form method="post" action="/review/idea">'
                    '<input name="topic" placeholder="Chủ đề" required size="40">'
                    '<textarea name="material" placeholder="Tư liệu nguồn"></textarea><button>Thêm</button></form>'
                    f"<h2>Nội dung</h2><ul>{items}</ul>")

        def detail(self, content_id):
            c = service.get(content_id)
            script = json.loads(c["script"]) if c["script"] else {}
            out = f'<h2>#{c["id"]} {esc(c["topic"])}</h2><p>Trạng thái: {c["status"]} {esc(c["error"])}</p>'
            if c["video"]:
                out += f'<video controls preload="metadata" src="/media/{esc(c["video"])}"></video>'
            flags = "".join(f"<li>{esc(f)}</li>" for f in script.get("fact_flags", []))
            if flags:
                out += f"<h3>Cần kiểm chứng</h3><ul>{flags}</ul>"
            if c["status"] == "review":
                out += f'<form method="post" action="/review/{c["id"]}/approve">'
                for p in cfg.enabled_platforms():
                    out += (f'<p><label><input type="checkbox" name="platform" value="{p}" checked> {p}'
                            f'{" (chỉ vào hộp nháp)" if p == "tiktok" else ""}</label>'
                            f'<textarea name="caption_{p}">{esc(script.get("captions", {}).get(p))}</textarea></p>')
                if not cfg.enabled_platforms():
                    out += "<p>Chưa cấu hình nền tảng nào trong .env</p>"
                out += (f'<p>Giờ đăng (UTC{cfg.tz_offset:+g}, để trống = ngay): '
                        '<input type="datetime-local" name="when"></p><button>Duyệt và lên lịch</button></form>'
                        f'<form method="post" action="/review/{c["id"]}/reject"><button>Từ chối</button></form>')
            for j in service.db.all("select * from job where content_id=?", content_id):
                when = datetime.fromtimestamp(j["scheduled_at"], tz).strftime("%d/%m %H:%M")
                out += f'<p><b>{j["platform"]}</b> {when} — {j["status"]} {esc(j["error"])}</p>'
                if j["status"] in ("needs_check", "failed"):
                    out += (f'<form method="post" action="/review/job/{j["id"]}/published"><button>Đã thấy trên trang'
                            f'</button></form><form method="post" action="/review/job/{j["id"]}/retry">'
                            "<button>Chưa đăng, đăng lại</button></form>")
            return out

        def media(self, name):
            if not re.fullmatch(r"[\w-]+\.mp4", name, re.ASCII):
                return self.reply(404, {"error": "not found"})
            path = cfg.data / "media" / name
            if not path.is_file():
                return self.reply(404, {"error": "not found"})
            size = path.stat().st_size
            start, end, code = 0, size - 1, 200
            if m := re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", "")):
                start, end, code = int(m[1]), min(int(m[2] or end), end), 206
                if start > end:
                    return self.reply(416, "", "text/plain", [("Content-Range", f"bytes */{size}")])
            self.send_response(code)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            with path.open("rb") as handle:
                handle.seek(start)
                if code == 200:
                    shutil.copyfileobj(handle, self.wfile)
                else:
                    self.wfile.write(handle.read(end - start + 1))

    return Handler


def main():
    cfg = Config()
    if len(cfg.api_token) < 16 or len(cfg.review_password) < 10:
        raise SystemExit("Đặt APP_API_TOKEN (>=16 ký tự) và REVIEW_PASSWORD (>=10 ký tự) trong .env")
    service = Service(cfg)
    for content_id in service.pending_renders():  # dựng dở trước khi khởi động lại
        threading.Thread(target=service.render, args=(content_id,), daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8000), make_handler(service)).serve_forever()


if __name__ == "__main__":
    main()
