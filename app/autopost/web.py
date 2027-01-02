"""HTTP: API cho n8n, portal quản trị, file media cho nền tảng."""
import hmac
import json
import re
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import perms, settings, video
from .auth import Auth, Disabled, Locked, login_page, safe_next
from .core import ACTOR, Config, notify
from .perms import Access, Forbidden
from .portal import Portal
from .project_page import ProjectPage
from .service import Rejected, Service
from .take import gap_note
from .trial import muse_seconds

STATIC = Path(__file__).parent / "static"
TYPES = {".css": "text/css", ".js": "text/javascript", ".woff2": "font/woff2", ".txt": "text/plain", ".jpg": "image/jpeg",
         ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".mp4": "video/mp4", ".mp3": "audio/mpeg", ".mov": "video/quicktime",
         ".webm": "video/webm"}
BACK = ("/portal", "/portal/videos", "/portal/schedule")
MAX_UPLOAD = 200_000_000
MESSAGES = {"add": "Đã thêm ý tưởng", "write": "AI đang viết kịch bản, trang sẽ tự cập nhật",
            "delete": "Đã xóa", "update": "Đã lưu ý tưởng", "retry": "Đang thử lại",
            "script": "Đang dựng lại video", "approve": "Đã duyệt", "reject": "Đã từ chối",
            "back": "Đã đưa về chờ duyệt", "job": "Đã cập nhật bài đăng", "published": "Đã ghi nhận bài đã đăng", "cancel": "Đã hủy bài đăng", "caption": "Đã lưu caption", "voice": "Đã chọn giọng đọc",
            "muse": "Đã gửi cho MUSE, video sẽ về sau vài phút",
            "take_choose": "Đã chọn giọng. Bấm Tạo giọng để nghe lời thoại", "rename": "Đã đổi tên video",
            "lipsync": "Đã gửi khớp miệng, bản mới sẽ hiện ở đây sau vài phút", "version": "Đã đổi bản video chờ duyệt",
            "trial_voice": "Đã tạo giọng đọc thử",
            "trial_choose": "Đã chọn giọng. Bấm Tạo giọng đọc để nghe câu của bạn", "trial": "Đã gửi bản thử, kết quả sẽ hiện trên trang này sau vài phút",
            "account": "Đã cập nhật tài khoản", "created": "Đã tạo tài khoản, hãy gửi mật khẩu tạm cho người dùng",
            "password": "Đã đổi mật khẩu", "permissions": "Đã lưu ma trận phân quyền",
            "restore": "Đã khôi phục, video chờ duyệt", "platforms": "Đã thêm vào lịch đăng", "settings": "Đã lưu và áp dụng ngay"}


def from_script(path):
    """Địa chỉ do script của trang gọi: lỗi trả về dạng JSON, không chuyển trang."""
    return path.startswith("/portal/test/") or path in ("/portal/muse/caption", "/portal/muse/voice") or path.endswith("/autosave")


def make_handler(service: Service):
    cfg = service.cfg
    auth = Auth(service.db, cfg)
    flash = {}  # mã tài khoản -> thông báo cho lần tải trang kế tiếp

    def background(target, *args):
        threading.Thread(target=target, args=args, daemon=True).start()

    class Handler(BaseHTTPRequestHandler):
        timeout = 60
        user = access = None

        def toast(self, kind, text):
            flash[self.user["id"]] = (kind, text)

        def render(self, active, title, body, refresh=False, code=200, portal=None):
            document = (portal or Portal(service, self.access)).page(active, title, body, flash.pop(self.user["id"], None), refresh)
            self.reply(code, document, "text/html", [
                ("Cache-Control", "no-store"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "same-origin")])

        def forbidden(self):
            if self.command == "PUT" or from_script(self.path):  # gọi từ script
                return self.reply(403, {"error": "bạn không có quyền dùng chức năng này"})
            self.render("", "Không có quyền", Portal(service, self.access).forbidden(), code=403)

        def visible(self, content_id, perm=None):
            """Nội dung này, nếu người đang đăng nhập được xem và được dùng quyền perm trên nó."""
            content = service.get(content_id)
            if not self.access.sees(content):
                raise Rejected("không tìm thấy nội dung")  # giống mã không tồn tại
            if perm and not self.access.on(perm, content):
                raise Forbidden
            return content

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
            ACTOR.set("")
            if path.startswith("/api/"):
                got = self.headers.get("Authorization", "")
                ok = bool(cfg.api_token) and hmac.compare_digest(got.encode(), f"Bearer {cfg.api_token}".encode())
                if not ok:
                    self.reply(401, {"error": "unauthorized"})
                return ok
            self.user = auth.user(self.headers)
            if self.user:
                self.access = Access(service.db, self.user)
                ACTOR.set(self.user["username"])
                if not self.user["must_change"] or path in ("/portal/account", "/portal/account/password"):
                    return True
                if self.command == "PUT" or from_script(path):
                    self.reply(403, {"error": "hãy đổi mật khẩu tạm trước"})
                else:
                    self.redirect("/portal/account")
                return False
            if self.command == "PUT" or from_script(path):  # gọi từ script
                self.reply(401, {"error": "phiên đăng nhập đã hết, hãy tải lại trang"})
            else:
                target = safe_next(self.path) if self.command in ("GET", "HEAD") else "/portal"
                self.redirect("/portal/login" + ("" if target == "/portal" else "?next=" + quote(target)))
            return False

        def over_https(self):
            return self.headers.get("Origin", "").startswith("https://")

        def show_login(self, next_url, error="", code=200):
            host = urlsplit("//" + self.headers.get("Host", "")).hostname
            # Sau proxy không biết chắc là HTTPS: để trình duyệt tự ẩn cảnh báo.
            self.reply(code, login_page(next_url, error, host not in ("localhost", "127.0.0.1", "::1")),
                       "text/html", [("Cache-Control", "no-store"), ("X-Frame-Options", "DENY"),
                                     ("Referrer-Policy", "same-origin")])

        def login(self, raw):
            if not self.same_origin():
                return
            data = {k: v[0] for k, v in parse_qs(raw.decode(errors="replace")).items()}
            target = safe_next(data.get("next", ""))
            try:
                token = auth.login(data.get("user", ""), data.get("password", ""))
            except Locked:
                service.log(f"Tạm khóa đăng nhập '{data.get('user', '')[:32]}' do sai quá nhiều lần", level="error")
                return self.show_login(target, "Sai quá nhiều lần. Thử lại sau 5 phút.", 429)
            except Disabled:
                return self.show_login(target, "Tài khoản đã bị khóa. Hãy liên hệ quản trị viên.", 403)
            if not token:
                time.sleep(0.5)  # làm chậm dò mật khẩu
                return self.show_login(target, "Sai tên đăng nhập hoặc mật khẩu.", 401)
            self.reply(303, "", "text/plain",
                       [("Location", target), ("Set-Cookie", auth.cookie(token, self.over_https()))])

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            path = urlsplit(self.path).path
            try:
                if path == "/health":
                    return self.reply(200, {"ok": True})
                if path.startswith("/media/"):
                    return self.media(path[7:])
                if path.startswith("/portal/static/"):  # kiểu dáng, font: không có dữ liệu riêng tư
                    return self.static(path[15:])
                if path == "/portal/login":
                    if auth.user(self.headers):
                        return self.redirect("/portal")
                    query = parse_qs(urlsplit(self.path).query)
                    return self.show_login(safe_next(query.get("next", [""])[0]))
                if not self.authorized(path):
                    return
                if path == "/" or path == "/setup" or path == "/review" or path.startswith("/review/"):
                    if m := re.fullmatch(r"/review/(\d+)", path):
                        return self.redirect(f"/portal/video/{m[1]}", 302)
                    return self.redirect("/portal/settings" if path == "/setup" else "/portal", 302)
                if m := re.fullmatch(r"/portal/thumb/(\d{1,12})", path):
                    return self.thumb(int(m[1]))
                if path.startswith("/portal/asset/"):
                    return self.asset(unquote(path[14:]))
                if path == "/portal" or path.startswith("/portal/"):
                    return self.show(path[7:].strip("/"))
                self.reply(404, {"error": "not found"})
            except Forbidden:
                self.forbidden()
            except Rejected as exc:
                self.reply(400, {"error": str(exc)})

        def do_POST(self):
            path = urlsplit(self.path).path
            try:
                raw = self.body()
                if path == "/portal/login":
                    return self.login(raw)
                if path == "/portal/logout":
                    if self.same_origin():
                        auth.logout(self.headers)
                        self.reply(303, "", "text/plain", [("Location", "/portal/login"),
                                                           ("Set-Cookie", auth.cookie("", self.over_https()))])
                    return
                if not self.authorized(path):
                    return
                if path.startswith("/api/"):
                    return self.api(path, json.loads(raw or b"{}"))
                if not self.same_origin():
                    return
                perm = perms.required(path)
                if perm and not self.access.can(perm):
                    raise Forbidden
                if m := re.fullmatch(r"/portal/test/(ai|facebook|instagram|tiktok|youtube|muse|fal|tts|telegram)", path):
                    ok, message = settings.check(service, m[1])
                    return self.reply(200, {"ok": ok, "message": message})
                if path == "/portal/muse/caption":
                    fields = parse_qs(raw.decode(), keep_blank_values=True)
                    try:
                        return self.reply(200, {"caption": service.suggest_caption(fields.get("prompt", [""])[0])})
                    except Rejected as exc:
                        return self.reply(400, {"error": str(exc)})
                if m := re.fullmatch(r"/portal/project/(\d{1,12})/autosave", path):
                    fields = {k: v[0] for k, v in parse_qs(raw.decode(), keep_blank_values=True).items()}
                    try:
                        service.projects.save(self.project(int(m[1]))["id"], fields)
                        return self.reply(200, ProjectPage(Portal(service, self.access)).summary(int(m[1])))
                    except (Rejected, ValueError) as exc:
                        return self.reply(400, {"error": str(exc) if isinstance(exc, Rejected) else "dữ liệu không hợp lệ"})
                if path == "/portal/muse/voice":
                    fields = {k: v[0] for k, v in parse_qs(raw.decode(), keep_blank_values=True).items()}
                    try:
                        return self.reply(200, self.read_line(fields))
                    except (Rejected, ValueError) as exc:
                        return self.reply(400, {"error": str(exc) if isinstance(exc, Rejected) else "dữ liệu không hợp lệ"})
                self.form(path, parse_qs(raw.decode(), keep_blank_values=True), perm)
            except Forbidden:
                self.forbidden()
            except Rejected as exc:
                if path.startswith("/portal/") and self.user:  # hiện lỗi ngay trên trang vừa thao tác
                    self.toast("error", str(exc))
                    back = urlsplit(self.headers.get("Referer", "")).path
                    return self.redirect(back if back.startswith("/portal") else "/portal")
                self.reply(400, {"error": str(exc)})
            except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
                if path.startswith("/portal/") and self.user:
                    self.toast("error", "dữ liệu không hợp lệ")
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
                if not self.access.can(perms.required(url.path)):
                    return self.forbidden()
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
                    cid = service.import_video(temp.name, query.get("caption", ""), query.get("ai") == "1",
                                               self.user["id"])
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
            portal = Portal(service, self.access)
            query = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
            pages = {"": portal.dashboard, "ideas": portal.ideas, "schedule": lambda: portal.schedule(query.get("from", "")),
                     "assets": portal.assets, "muse": portal.muse_page, "projects": lambda: ProjectPage(portal).listing(),
                     "muse/voices": lambda: portal.voice_list(*(query.get(k, "") for k in ("tab", "page", "gender", "q", "region")), purpose="take"),
                     "lipsync": lambda: portal.lipsync_page(query.get("voice", "")), "settings": portal.settings_form,
                     "logs": lambda: portal.logs(*(query.get(k, "") for k in ("kind", "who", "days", "q"))),
                     "videos": lambda: portal.videos(query.get("status", ""), query.get("q", "")),
                     "clips": lambda: portal.clips(query.get("q", "")),
                     "users": portal.users, "permissions": portal.users, "account": portal.account,
                     "voices": lambda: portal.voice_list(*(query.get(k, "") for k in ("tab", "page", "gender", "q", "region", "for"))),
                     "review": lambda: portal.review(query.get("id", ""))}
            if m := re.fullmatch(r"video/(\d{1,12})", route):
                try:
                    self.visible(int(m[1]))
                    active, (title, body, refresh) = "videos", portal.detail(int(m[1]), query.get("when", ""))
                except Rejected as exc:
                    self.toast("error", str(exc))
                    return self.redirect("/portal/videos")
            elif m := re.fullmatch(r"project/(\d{1,12})(/voices)?", route):
                if not self.access.page("projects"):
                    raise Forbidden
                try:
                    project, page, cast = self.project(int(m[1])), ProjectPage(portal), query.get("cast", "")
                    if m[2]:
                        title, body, refresh = page.voices(project, cast, *(query.get(k, "") for k in ("tab", "page", "gender", "q", "region")))
                    else:
                        title, body, refresh = page.detail(project, query.get("step", ""), cast)
                    active = "projects"
                except Rejected as exc:
                    self.toast("error", str(exc))
                    return self.redirect("/portal/projects")
            elif route in pages:
                if not self.access.page(route):
                    raise Forbidden
                active, (title, body, refresh) = route, pages[route]()
            else:
                return self.reply(404, {"error": "not found"})
            self.render("users" if active == "permissions" else active, title, body, refresh, portal=portal)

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
            if path == "/api/muse/tick":
                return self.reply(200, service.muse_tick())
            if path == "/api/tick":
                return self.reply(200, service.tick())
            if path == "/api/alert":
                message = str(data.get("message", ""))[:1000]
                service.log("n8n lỗi: " + message, level="error")
                notify(cfg, "n8n lỗi: " + message)
                return self.reply(200, {"ok": True})
            self.reply(404, {"error": "not found"})

        def sound(self, fields):
            if not fields.get("sound", "").isdigit():
                raise Rejected("chưa có file giọng: bấm Tạo giọng để nghe trước")
            return int(fields["sound"])

        def read_line(self, fields):
            """Đọc lời thoại để nghe trước. video: mã video sẽ khớp miệng, để báo lệch độ dài."""
            content = self.visible(int(fields["video"]), "muse.create") if fields.get("video") else None
            voice = service.takes.voice(fields.get("line", ""), self.user["id"])
            out = {"id": voice["id"], "url": "/media/" + voice["file"], "seconds": voice["seconds"], "need": muse_seconds(voice["seconds"])}
            if content:
                length = service.clip_seconds(service.takes.source(content))
                out |= {"note": gap_note(length, voice["seconds"]), "fits": voice["seconds"] <= length}
            return out

        def project(self, project_id):
            """Dự án của chính người này; quản trị viên mở được mọi dự án."""
            row = service.projects.get(project_id)
            if not self.access.owns(row):
                raise Rejected("không tìm thấy dự án")  # giống mã không tồn tại
            return row

        def change_project(self, project_id, action, first):
            """Một nút bấm trong dự án. Lỗi thì quay lại đúng bước đang làm."""
            projects, step, cast, note = service.projects, 1, "", None
            self.project(project_id)
            try:
                if action == "save":  # luôn lưu các ô trước, rồi mới làm việc của nút
                    projects.save(project_id, first)
                    act, _, number = first.get("do", "save").partition(":")
                    if act == "add":
                        note, target = "Đã thêm cảnh", f"#scene-{projects.add_scene(project_id)}"
                    elif act == "cast":
                        note, target = "Đã thêm nhân vật", f"#cast-{projects.add_cast(project_id)}"
                    elif act == "drop":
                        projects.drop_scene(project_id, int(number))
                        note, target = "Đã xóa cảnh", ""
                    elif act == "dropcast":
                        projects.drop_cast(project_id, int(number))
                        note, target = "Đã xóa nhân vật", "#cast"
                    elif act == "split":
                        projects.order_split(project_id)
                        background(projects.split, project_id)
                        note, target = "AI đang chia cảnh, trang sẽ tự cập nhật", ""
                    elif act == "next":
                        projects.go(project_id, 2)
                        note, target, step = "Đã lưu kịch bản", "", 2
                    else:
                        note, target = "Đã lưu", ""
                else:
                    step, target = 2, ""
                    if action == "voice":
                        cast = f"&cast={int(first.get('cast') or 0)}"
                        projects.choose(project_id, int(first.get("cast") or 0), first.get("voice", ""), first.get("owner", ""),
                                        first.get("name", ""), first.get("preview", ""))
                        note = "Đã chọn giọng"
                    elif action == "speak":
                        projects.order_voices(project_id)
                        background(projects.speak, project_id, self.user["id"])
                        note = "Đang tạo giọng, trang sẽ tự cập nhật"
                    else:
                        projects.stretch(project_id, int(first.get("scene") or 0))
                        note = "Đã tăng thời lượng cảnh"
                self.toast("ok", note)
            except Rejected as exc:
                self.toast("error", str(exc))
                target = ""
            self.redirect(f"/portal/project/{project_id}?step={step}{cast}{target}")

        def form(self, path, data, perm):
            portal, me = Portal(service, self.access), self.user
            first = {k: v[0] for k, v in data.items()}
            note = None
            if path == "/portal/settings":
                errors = settings.save(service, first)
                if errors:
                    raise Rejected("chưa lưu, sai định dạng: " + ", ".join(errors))
                service.log("Đổi cấu hình")
                done, target = "settings", "/portal/settings"
            elif path == "/portal/voices/choose":
                service.choose_voice(first.get("voice", ""), first.get("owner", ""), first.get("name", ""),
                                     first.get("preview", ""))
                done = "voice"
                target = "/portal/settings" if first.get("back") == "settings" else "/portal/voices?tab=mine"
            elif path == "/portal/muse/create":
                content_id = service.muse_create(first.get("prompt", "").replace("\r\n", "\n"),
                                                 first.get("seconds", ""),
                                                 first.get("caption", "").replace("\r\n", "\n"), me["id"],
                                                 first.get("title", ""), self.sound(first) if first.get("audio") == "voice" else 0)
                background(service.muse_submit, content_id)
                done, target = "muse", "/portal/muse"
            elif path == "/portal/muse/choose":
                service.takes.choose(me["id"], first.get("voice", ""), first.get("owner", ""), first.get("name", ""), first.get("preview", ""))
                back = urlsplit(self.headers.get("Referer", "")).path
                done, target = "take_choose", back if re.fullmatch(r"/portal/video/\d{1,12}", back) else "/portal/muse"
            elif path == "/portal/lipsync/voice":
                service.trial.voice(first.get("text", ""))
                done, target = "trial_voice", "/portal/lipsync"
            elif path == "/portal/lipsync/choose":
                service.trial.choose(first.get("voice", ""), first.get("owner", ""), first.get("name", ""), first.get("preview", ""))
                done, target = "trial_choose", "/portal/lipsync"
            elif path in ("/portal/lipsync/muse", "/portal/lipsync/latentsync"):
                trial_id = service.trial.order(path.rsplit("/", 1)[1], int(first.get("voice") or 0),
                                               first.get("prompt", "").replace("\r\n", "\n"), int(first.get("clip") or 0))
                background(service.trial.submit, trial_id)
                done, target = "trial", f"/portal/lipsync?voice={int(first['voice'])}"
            elif path == "/portal/lipsync/delete":
                service.trial.delete(int(first.get("id") or 0))
                done, target = "delete", "/portal/lipsync"
            elif path == "/portal/projects/add":
                if first.get("do") == "split" and not first.get("idea", "").strip():
                    raise Rejected("nhập Ý tưởng trước")  # không để lại dự án trống
                project_id = service.projects.create(first.get("idea", "").replace("\r\n", "\n"), me["id"])
                return self.change_project(project_id, "save", {"do": "split" if first.get("do") == "split" else "add"})
            elif m := re.fullmatch(r"/portal/project/(\d{1,12})/(save|voice|speak|stretch|delete)", path):
                if m[2] != "delete":
                    return self.change_project(int(m[1]), m[2], first)
                service.projects.delete(self.project(int(m[1]))["id"])
                done, target = "delete", "/portal/projects"
            elif path == "/portal/ideas/add":
                made = service.add_ideas(first.get("topics", ""), first.get("material", ""), me["id"])
                note = f"Đã thêm {len(made)} ý tưởng" if len(made) > 1 else None
                done, target = "add", "/portal/ideas"
            elif path == "/portal/ideas/write-all":
                waiting = service.db.all("select * from content where status='idea' order by id")
                claimed, reason = service.claim_many([c["id"] for c in waiting if self.access.on(perm, c)])
                background(service.write_many, claimed)
                note = f"AI đang viết {len(claimed)} ý tưởng" + (f". Dừng ở đó vì {reason}" if reason else "")
                done, target = "write", "/portal/ideas"
            elif path == "/portal/settings/auto":
                value = "on" if first.get("auto") == "on" else "off"
                settings.save(service, {"AUTO_GENERATE": value})
                service.log("Đổi cấu hình: " + ("bật" if value == "on" else "tắt") + " tự viết kịch bản")
                note = "Đã bật tự viết kịch bản" if value == "on" else "Đã tắt tự viết kịch bản"
                done, target = "settings", "/portal/ideas"
            elif path == "/portal/jobs/retry":
                ids = [int(i) for i in data.get("job", [])[:100]]
                jobs = [service.db.one("select content_id from job where id=?", i) for i in ids]
                for job in filter(None, jobs):
                    self.visible(job["content_id"], perm)
                count = service.retry_failed(ids)
                note = f"Đang đăng lại {count} bài, kết quả sẽ hiện trên trang này"
                done, target = "job", first.get("back") if first.get("back") in BACK else "/portal/schedule"
            elif path == "/portal/assets/delete":
                service.delete_asset(first.get("name", ""))
                done, target = "delete", "/portal/assets"
            elif path == "/portal/account/password":
                auth.change_password(me, self.headers, *(first.get(k, "") for k in ("old", "new", "again")))
                service.log("Đổi mật khẩu của mình")
                done, target = "password", "/portal/account" if not me["must_change"] else "/portal"
            elif path == "/portal/permissions":
                changes = perms.save_matrix(service.db, set(data.get("perm", [])))
                if changes:
                    service.log("Đổi quyền người dùng: " + "; ".join(changes))
                done, target = "permissions", "/portal/users"
            elif path == "/portal/users/add":
                role = first.get("role", "")
                name = auth.create(first.get("username", ""), first.get("name", ""), role, first.get("password", ""))
                service.log(f"Tạo tài khoản {name} ({perms.ROLES[role]})")
                done, target = "created", "/portal/users"
            elif m := re.fullmatch(r"/portal/users/(\d{1,12})/(role|lock|unlock|password)", path):
                account, action = int(m[1]), m[2]
                if action == "role":
                    role = first.get("role", "")
                    note = f"Đổi vai trò {auth.set_role(me, account, role)} thành {perms.ROLES[role]}"
                elif action == "password":
                    note = f"Đặt lại mật khẩu {auth.reset_password(me, account, first.get('password', ''))}"
                else:
                    name = auth.set_active(me, account, action == "unlock")
                    note = f"{'Mở khóa' if action == 'unlock' else 'Khóa'} tài khoản {name}"
                service.log(note)
                done, target = "account", "/portal/users"
            elif m := re.fullmatch(r"/portal/video/(\d{1,12})/(write|delete|update|retry|script|approve|reject|back|restore|platforms|rename|lipsync|version|drop)", path):
                cid, done = int(m[1]), m[2]
                target = f"/portal/video/{cid}"
                content = self.visible(cid, perm)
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
                    if portal.muse_retry_cost(content) is not None and not self.access.can("muse.create"):
                        raise Forbidden
                    state = service.retry_content(cid)
                    if state == "rendering":
                        background(service.render, cid)
                    elif state == "muse_wait":
                        background(service.muse_submit, cid)
                elif done == "script":
                    service.edit_script(cid, data.get("voiceover", []))
                    background(service.render, cid)
                elif done in ("approve", "platforms"):
                    captions = {p: first.get(f"caption_{p}", "").replace("\r\n", "\n") for p in data.get("platform", [])}
                    when, note = portal.pick_time(first)
                    note = ("Đã duyệt. " if done == "approve" else "") + note
                    if done == "approve":
                        service.approve(cid, captions, when, first.get("video"))
                    else:
                        service.add_platforms(cid, captions, when)
                elif done == "rename":
                    service.rename(cid, first.get("title", ""))
                elif done == "lipsync":
                    background(service.takes.submit, service.takes.order(cid, self.sound(first), me["id"]))
                elif done == "drop":
                    service.takes.drop(cid, int(first.get("take") or 0))
                    done, target = "delete", "/portal/clips"
                elif done == "version":
                    service.takes.use(cid, int(first.get("take") or 0))
                elif done == "restore":
                    service.restore_rejected(cid)
                elif done == "reject":
                    service.reject(cid, first.get("reason", "").replace("\r\n", "\n"))
                else:
                    service.back_to_review(cid)
                if first.get("back") == "review" and done in ("approve", "reject"):
                    target = "/portal/review" if portal.pending() else "/portal/videos"
            elif m := re.fullmatch(r"/portal/job/(\d{1,12})/(now|reschedule|cancel|restore|published|retry|caption|confirm)", path):
                job_id, action, done = int(m[1]), m[2], "job"
                job = service.db.one("select content_id from job where id=?", job_id)
                if not job:
                    raise Rejected("không tìm thấy bài đăng")
                self.visible(job["content_id"], perm)
                if action == "caption":
                    for each in {job_id, *map(int, data.get("also", []))}:  # các kênh dùng chung caption
                        twin = service.db.one("select content_id from job where id=?", each)
                        if not twin or twin["content_id"] != job["content_id"]:
                            raise Rejected("không tìm thấy bài đăng")
                        service.set_caption(each, first.get("caption", "").replace("\r\n", "\n"))
                    done = "caption"
                elif action == "confirm":
                    service.confirm_inbox(job_id)
                    done = "published"
                elif action in ("published", "retry"):
                    when = None
                    if action == "retry" and first.get("mode") == "schedule":
                        when, note = portal.pick_time(first)
                    service.resolve(job_id, action, when)
                    done, note = "published", note or (portal.NOW_NOTE if action == "retry" else None)
                elif action == "now":
                    service.job_action(job_id, action)
                    note = portal.NOW_NOTE
                elif action == "reschedule" or first.get("when"):
                    when, note = portal.pick_time({**first, "mode": "schedule"})
                    service.job_action(job_id, action, when)
                else:
                    service.job_action(job_id, action)
                    if action == "cancel":
                        done = "cancel"
                content = int(first.get("content") or 0)
                target = f"/portal/video/{content}" if content else "/portal/schedule"
            else:
                return self.reply(404, {"error": "not found"})
            self.toast("ok", note or MESSAGES[done])
            self.redirect(target)

        def media(self, name):
            path = cfg.data / "media" / name
            if not re.fullmatch(r"[\w-]+\.mp[34]", name, re.ASCII) or not path.is_file():
                return self.reply(404, {"error": "not found"})
            self.send_file(path)

        def static(self, name):
            path = STATIC / name
            if not re.fullmatch(r"[\w-]+\.(css|js|woff2|txt)", name, re.ASCII) or not path.is_file():
                return self.reply(404, {"error": "not found"})
            self.send_file(path, "public, max-age=31536000, immutable")  # tên kèm ?v= đổi theo nội dung

        def thumb(self, content_id):
            try:
                name = self.visible(content_id)["video"]
            except Rejected:
                name = None
            source = name and cfg.data / "media" / name
            image = source and source.is_file() and video.thumb(cfg, source, name)
            if not image:
                return self.reply(404, {"error": "not found"})
            self.send_file(image, "private, max-age=86400")

        def asset(self, name):
            """Ảnh thu nhỏ của tệp nền; ?full=1 để xem bản gốc."""
            if not self.access.page("assets"):
                raise Forbidden
            source = next((p for p in video.assets(cfg) if p.name == name), None)
            if source and urlsplit(self.path).query != "full=1":
                source = video.thumb(cfg, source, "a-" + name)
            if not source:
                return self.reply(404, {"error": "not found"})
            self.send_file(source, "private, max-age=3600")

        def send_file(self, path, cache=""):
            size = path.stat().st_size
            start, end, code = 0, size - 1, 200
            if m := re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", "")):
                start, end, code = int(m[1]), min(int(m[2] or end), end), 206
                if start > end:
                    return self.reply(416, "", "text/plain", [("Content-Range", f"bytes */{size}")])
            self.send_response(code)
            self.send_header("Content-Type", TYPES[path.suffix.lower()])
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if cache:
                self.send_header("Cache-Control", cache)
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            try:
                with path.open("rb") as handle:
                    handle.seek(start)
                    left = end - start + 1
                    while left and (chunk := handle.read(min(left, 1 << 20))):
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except ConnectionError:  # trình duyệt chuyển trang khi ảnh, video đang tải
                self.close_connection = True

    return Handler


def main():
    cfg = Config()
    if len(cfg.api_token) < 16 or len(cfg.review_password) < 10:
        raise SystemExit("Đặt APP_API_TOKEN (>=16 ký tự) và REVIEW_PASSWORD (>=10 ký tự) trong .env")
    service = Service(cfg)
    service.recover()
    for content_id in service.pending_renders():  # dựng dở trước khi khởi động lại
        threading.Thread(target=service.render, args=(content_id,), daemon=True).start()
    threading.Thread(target=service.clock, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8000), make_handler(service)).serve_forever()


if __name__ == "__main__":
    main()
