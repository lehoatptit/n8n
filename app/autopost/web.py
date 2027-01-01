"""HTTP: API cho n8n, portal quản trị, file media cho nền tảng."""
import base64
import hmac
import json
import re
import shutil
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import settings
from .core import Config, notify, now
from .portal import Portal
from .service import Rejected, Service

MAX_UPLOAD = 200_000_000
MESSAGES = {"add": "Đã thêm ý tưởng", "write": "AI đang viết kịch bản, trang sẽ tự cập nhật",
            "delete": "Đã xóa", "update": "Đã lưu ý tưởng", "retry": "Đang thử lại",
            "script": "Đang dựng lại video", "approve": "Đã duyệt và lên lịch", "reject": "Đã từ chối",
            "back": "Đã đưa về chờ duyệt", "job": "Đã cập nhật bài đăng", "settings": "Đã lưu và áp dụng ngay"}


def make_handler(service: Service):
    cfg = service.cfg
    portal = Portal(service)
    flash = {}  # một người dùng: thông báo cho lần tải trang kế tiếp

    def background(target, *args):
        threading.Thread(target=target, args=args, daemon=True).start()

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
                if path == "/" or path == "/setup" or path == "/review" or path.startswith("/review/"):
                    if m := re.fullmatch(r"/review/(\d+)", path):
                        return self.redirect(f"/portal/video/{m[1]}", 302)
                    return self.redirect("/portal/settings" if path == "/setup" else "/portal", 302)
                if path == "/portal" or path.startswith("/portal/"):
                    return self.show(path[7:].strip("/"))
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
                if not self.same_origin():
                    return
                if m := re.fullmatch(r"/portal/test/(ai|facebook|instagram|tiktok|tts|telegram)", path):
                    ok, message = settings.test_connection(service, m[1])
                    return self.reply(200, {"ok": ok, "message": message})
                self.form(path, parse_qs(raw.decode(), keep_blank_values=True))
            except Rejected as exc:
                if path.startswith("/portal/"):  # hiện lỗi ngay trên trang vừa thao tác
                    flash["next"] = ("error", str(exc))
                    back = urlsplit(self.headers.get("Referer", "")).path
                    return self.redirect(back if back.startswith("/portal") else "/portal")
                self.reply(400, {"error": str(exc)})
            except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
                if path.startswith("/portal/"):
                    flash["next"] = ("error", "dữ liệu không hợp lệ")
                    return self.redirect("/portal")
                self.reply(400, {"error": "dữ liệu không hợp lệ"})

        def do_PUT(self):
            url = urlsplit(self.path)
            temp = None
            try:
                if not self.authorized(url.path) or not self.same_origin():
                    return
                kind = {"/portal/upload/video": "video", "/portal/upload/asset": "asset"}.get(url.path)
                if not kind:
                    return self.reply(404, {"error": "not found"})
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                name = Path(query.get("name", "")).name
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 < length <= MAX_UPLOAD:
                    return self.reply(413, {"error": "file trống hoặc lớn hơn 200 MB"})
                folder = cfg.data / ("inbox" if kind == "video" else "tmp")
                folder.mkdir(parents=True, exist_ok=True)
                suffix = Path(name).suffix.lower()[:8]
                with tempfile.NamedTemporaryFile(dir=folder, suffix=suffix, delete=False) as handle:
                    temp = Path(handle.name)
                    while length:
                        chunk = self.rfile.read(min(length, 1 << 20))
                        if not chunk:
                            raise Rejected("tải lên bị đứt giữa chừng")
                        handle.write(chunk)
                        length -= len(chunk)
                if kind == "asset":
                    service.add_asset(name, temp)
                    target = "/portal/assets"
                else:
                    cid = service.import_video(temp.name, query.get("caption", ""), query.get("ai") == "1")
                    service.db.update("content", cid, topic=name[:200] or "Video tải lên")
                    target = f"/portal/video/{cid}"
                self.reply(201, {"next": target})
            except Rejected as exc:
                self.reply(400, {"error": str(exc)})
            except (ValueError, OSError):
                self.reply(400, {"error": "không nhận được file"})
            finally:
                if temp:
                    temp.unlink(missing_ok=True)

        def same_origin(self):
            # Chống CSRF: thao tác phải gửi từ chính trang này.
            if urlsplit(self.headers.get("Origin", "")).netloc == self.headers.get("Host"):
                return True
            self.reply(403, {"error": "origin không hợp lệ"})
            return False

        def redirect(self, target, code=303):
            self.reply(code, "", "text/plain", [("Location", target)])

        def show(self, route):
            query = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
            pages = {"": portal.dashboard, "ideas": portal.ideas, "schedule": portal.schedule,
                     "assets": portal.assets, "settings": portal.settings_form, "logs": portal.logs,
                     "videos": lambda: portal.videos(query.get("status", ""))}
            if m := re.fullmatch(r"video/(\d{1,12})", route):
                try:
                    active, (title, body, refresh) = "videos", portal.detail(int(m[1]))
                except Rejected as exc:
                    flash["next"] = ("error", str(exc))
                    return self.redirect("/portal/videos")
            elif route in pages:
                active, (title, body, refresh) = route, pages[route]()
            else:
                return self.reply(404, {"error": "not found"})
            document = portal.page(active, title, body, flash.pop("next", None), refresh)
            self.reply(200, document, "text/html", [
                ("Cache-Control", "no-store"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "same-origin")])

        def api(self, path, data):
            if path == "/api/ideas":
                return self.reply(201, {"id": service.add_idea(data["topic"], data.get("material", ""))})
            if path == "/api/generate":
                content_id = service.auto_claim()
                if content_id:
                    background(service.write, content_id)
                return self.reply(202, {"id": content_id})
            if path == "/api/import":
                return self.reply(201, {"id": service.import_video(
                    data["file"], data["caption"], data.get("ai_generated", False))})
            if path == "/api/tick":
                return self.reply(200, service.tick())
            if path == "/api/alert":
                message = str(data.get("message", ""))[:1000]
                service.log("n8n lỗi: " + message, level="error")
                notify(cfg, "n8n lỗi: " + message)
                return self.reply(200, {"ok": True})
            self.reply(404, {"error": "not found"})

        def form(self, path, data):
            first = {k: v[0] for k, v in data.items()}
            if path == "/portal/settings":
                errors = settings.save(service, first)
                if errors:
                    raise Rejected("chưa lưu, sai định dạng: " + ", ".join(errors))
                service.log("Đổi cấu hình")
                done, target = "settings", "/portal/settings"
            elif path == "/portal/ideas/add":
                service.add_ideas(first.get("topics", ""), first.get("material", ""))
                done, target = "add", "/portal/ideas"
            elif path == "/portal/assets/delete":
                service.delete_asset(first.get("name", ""))
                done, target = "delete", "/portal/assets"
            elif m := re.fullmatch(r"/portal/video/(\d{1,12})/(write|delete|update|retry|script|approve|reject|back)", path):
                cid, done = int(m[1]), m[2]
                target = f"/portal/video/{cid}"
                if done == "write":
                    service.claim_for_writing(cid)
                    background(service.write, cid)
                elif done == "delete":
                    service.delete_content(cid)
                    target = "/portal/videos"
                    if urlsplit(self.headers.get("Referer", "")).path == "/portal/ideas":
                        target = "/portal/ideas"
                elif done == "update":
                    service.update_idea(cid, first.get("topic", ""), first.get("material", ""))
                elif done == "retry":
                    if service.retry_content(cid) == "rendering":
                        background(service.render, cid)
                elif done == "script":
                    service.edit_script(cid, data.get("voiceover", []))
                    background(service.render, cid)
                elif done == "approve":
                    captions = {p: first.get(f"caption_{p}", "").replace("\r\n", "\n") for p in data.get("platform", [])}
                    service.approve(cid, captions, portal.parse_when(first.get("when", "")) or now())
                elif done == "reject":
                    service.reject(cid)
                else:
                    service.back_to_review(cid)
            elif m := re.fullmatch(r"/portal/job/(\d{1,12})/(now|reschedule|cancel|restore|published|retry)", path):
                job_id, action, done = int(m[1]), m[2], "job"
                if action in ("published", "retry"):
                    service.resolve(job_id, action)
                else:
                    service.job_action(job_id, action, portal.parse_when(first.get("when", "")))
                content = int(first.get("content") or 0)
                target = f"/portal/video/{content}" if content else "/portal/schedule"
            else:
                return self.reply(404, {"error": "not found"})
            flash["next"] = ("ok", MESSAGES[done])
            self.redirect(target)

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
    service.recover()
    for content_id in service.pending_renders():  # dựng dở trước khi khởi động lại
        threading.Thread(target=service.render, args=(content_id,), daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8000), make_handler(service)).serve_forever()


if __name__ == "__main__":
    main()
