"""Cấu hình, database, HTTP và thông báo."""
import contextvars
import json
import os
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from pathlib import Path


ACTOR = contextvars.ContextVar("actor", default="")  # ai đang thao tác, để ghi nhật ký; rỗng = hệ thống


class Config:
    def __init__(self, env=None):
        e = os.environ if env is None else env
        self.data = Path(e.get("DATA_DIR", "/data"))
        self.public_url = e.get("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
        self.api_token = e.get("APP_API_TOKEN", "")
        self.review_password = e.get("REVIEW_PASSWORD", "")
        self.tz_offset = float(e.get("TZ_OFFSET_HOURS", "7"))
        self.max_scripts = int(e.get("MAX_VIDEOS_PER_DAY", "3"))
        self.caps = {
            "facebook": int(e.get("FB_DAILY_CAP", "10")),
            "instagram": int(e.get("IG_DAILY_CAP", "10")),
            "tiktok": int(e.get("TIKTOK_DAILY_CAP", "5")),
            "youtube": int(e.get("YOUTUBE_DAILY_CAP", "5")),
        }
        self.youtube_base = e.get("YOUTUBE_BASE", "https://www.googleapis.com").rstrip("/")
        self.google_token_url = e.get("GOOGLE_TOKEN_URL", "https://oauth2.googleapis.com/token")
        self.youtube_id = e.get("YOUTUBE_CLIENT_ID", "")
        self.youtube_secret = e.get("YOUTUBE_CLIENT_SECRET", "")
        self.youtube_refresh = e.get("YOUTUBE_REFRESH_TOKEN", "")
        self.youtube_privacy = e.get("YOUTUBE_PRIVACY", "public")
        self.youtube_kids = e.get("YOUTUBE_MADE_FOR_KIDS", "no")
        self.muse_base = e.get("MUSE_BASE", "https://api.meta.ai").rstrip("/")
        self.muse_key = e.get("MUSE_API_KEY", "")
        self.muse_max = int(e.get("MUSE_MAX_PER_DAY", "3"))
        self.fal_base = e.get("FAL_BASE", "https://queue.fal.run").rstrip("/")
        self.fal_api = e.get("FAL_API_BASE", "https://api.fal.ai").rstrip("/")  # chỉ để kiểm tra khóa
        self.fal_key = e.get("FAL_KEY", "")
        self.graph = e.get("GRAPH_BASE", "https://graph.facebook.com").rstrip("/")
        self.graph_version = e.get("GRAPH_API_VERSION", "v27.0")
        self.fb_page_id = e.get("FB_PAGE_ID", "")
        self.fb_token = e.get("FB_PAGE_TOKEN", "")
        self.ig_user_id = e.get("IG_USER_ID", "")
        self.tiktok_base = e.get("TIKTOK_BASE", "https://open.tiktokapis.com").rstrip("/")
        self.tiktok_key = e.get("TIKTOK_CLIENT_KEY", "")
        self.tiktok_secret = e.get("TIKTOK_CLIENT_SECRET", "")
        self.tiktok_refresh = e.get("TIKTOK_REFRESH_TOKEN", "")
        self.tts_base = e.get("TTS_BASE", "https://api.elevenlabs.io").rstrip("/")
        self.tts_key = e.get("ELEVENLABS_API_KEY", "")
        self.tts_voice = e.get("TTS_VOICE_ID", "")
        self.tts_model = e.get("TTS_MODEL", "eleven_flash_v2_5")
        self.telegram_base = e.get("TELEGRAM_BASE", "https://api.telegram.org").rstrip("/")
        self.telegram_token = e.get("TELEGRAM_BOT_TOKEN", "")
        self.telegram_chat = e.get("TELEGRAM_CHAT_ID", "")
        self.ai_base = e.get("ANTHROPIC_BASE", "https://api.anthropic.com").rstrip("/")
        self.ai_key = e.get("ANTHROPIC_API_KEY", "")
        self.ai_model = e.get("AI_MODEL", "claude-opus-5-6")
        self.script_style = e.get("SCRIPT_STYLE", "")
        self.video_seconds = int(e.get("VIDEO_SECONDS", "45"))
        self.auto_generate = e.get("AUTO_GENERATE", "on")
        self.ffmpeg = e.get("FFMPEG", "ffmpeg")
        self.ffprobe = e.get("FFPROBE", "ffprobe")

    def enabled_platforms(self):
        found = []
        if self.fb_page_id and self.fb_token:
            found.append("facebook")
        if self.ig_user_id and self.fb_token:
            found.append("instagram")
        if self.tiktok_key and self.tiktok_secret and self.tiktok_refresh:
            found.append("tiktok")
        if self.youtube_id and self.youtube_secret and self.youtube_refresh:
            found.append("youtube")
        return found


SCHEMA = """
create table if not exists content(
  id integer primary key autoincrement,
  topic text not null,
  material text not null default '',
  script text,
  video text,
  ai_generated integer not null default 1,
  status text not null default 'idea',
  scripted_at real,
  error text,
  created_at real not null
);
create table if not exists job(
  id integer primary key autoincrement,
  content_id integer not null references content(id),
  platform text not null,
  caption text not null,
  scheduled_at real not null,
  status text not null default 'queued',
  platform_ref text,
  publish_sent integer not null default 0,
  post_id text,
  attempts integer not null default 0,
  next_at real not null default 0,
  locked_until real not null default 0,
  started_at real,
  done_at real,
  error text,
  unique(content_id, platform)
);
create table if not exists muse(id integer primary key autoincrement, content_id integer not null,
  sent_at real not null, watch_at real not null default 0, video_id text, dead integer not null default 0);
create table if not exists trial(id integer primary key autoincrement, kind text not null, voice_id integer,
  text text not null, prompt text, clip text, file text, seconds real not null, status text not null, job text,
  error text, created_at real not null);
create table if not exists take(id integer primary key autoincrement, content_id integer, kind text not null, owner_id integer,
  text text, voice text, sound_id integer, clip text, file text, seconds real, cost real, status text not null, job text,
  error text, created_at real not null);
create table if not exists project(id integer primary key autoincrement, name text not null default '', idea text not null default '',
  step integer not null default 1, status text not null default 'draft', error text, owner_id integer, created_at real not null, updated_at real not null);
create table if not exists project_cast(id integer primary key autoincrement, project_id integer not null references project(id) on delete cascade,
  name text not null default '', look text not null default '', voice text);
create table if not exists scene(id integer primary key autoincrement, project_id integer not null references project(id) on delete cascade,
  pos integer not null, image text not null default '', cast_id integer references project_cast(id) on delete set null,
  line text not null default '', seconds integer not null default 6, lipsync integer not null default 1, sound_id integer);
create table if not exists kv(key text primary key, value text not null);
create table if not exists session(id text primary key, expires real not null);
create table if not exists event(id integer primary key autoincrement, at real not null,
  level text not null, content_id integer, message text not null);
create table if not exists account(
  id integer primary key autoincrement,
  username text not null unique,
  name text not null,
  role text not null default 'user',
  password text not null,
  active integer not null default 1,
  must_change integer not null default 1,
  created_at real not null,
  last_login real
);
"""
# Cột thêm vào bảng đã có ở bản trước. Phiên cũ thuộc về admin (tài khoản số 1).
COLUMNS = [("content", "owner_id", "integer"), ("content", "title", "text"), ("take", "scene_id", "integer"),
           ("event", "actor", "text not null default ''"),
           ("session", "user_id", "integer not null default 1")]
ROOT_ID = 1


class DB:
    def __init__(self, cfg):
        cfg.data.mkdir(parents=True, exist_ok=True)
        self.path = cfg.data / "autopost.db"
        with self.tx() as c:
            c.executescript(SCHEMA)
            for table, column, kind in COLUMNS:
                if column not in {r["name"] for r in c.execute(f"pragma table_info({table})")}:
                    c.execute(f"alter table {table} add column {column} {kind}")
            # Quản trị viên gốc: mật khẩu là REVIEW_PASSWORD trong .env, không lưu ở đây.
            c.execute("insert or ignore into account(id,username,name,role,password,must_change,created_at) "
                      "values(?,'admin','Quản trị viên gốc','admin','',0,?)", (ROOT_ID, now()))

    @contextmanager
    def tx(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("pragma foreign_keys=on")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def one(self, sql, *args):
        with self.tx() as c:
            row = c.execute(sql, args).fetchone()
            return dict(row) if row else None

    def all(self, sql, *args):
        with self.tx() as c:
            return [dict(r) for r in c.execute(sql, args)]

    def run(self, sql, *args):
        with self.tx() as c:
            cur = c.execute(sql, args)
            return cur.lastrowid if sql.lstrip().lower().startswith("insert") else cur.rowcount

    def update(self, table, row_id, **fields):
        cols = ",".join(f"{k}=?" for k in fields)
        return self.run(f"update {table} set {cols} where id=?", *fields.values(), row_id)


class Rejected(Exception):
    """Yêu cầu vi phạm quy tắc nghiệp vụ."""


class ApiError(Exception):
    """transient=True: thử lại được. False: nền tảng từ chối."""

    def __init__(self, message, transient):
        super().__init__(message)
        self.transient = transient


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(method, url, *, headers=None, json_body=None, form=None, data=None, timeout=60, raw=False, redirect=True):
    """redirect=False: coi chuyển hướng là lỗi, để khóa trong headers không đi sang máy chủ khác."""
    headers = dict(headers or {})
    if json_body is not None:
        data = json.dumps(json_body).encode()
        headers["Content-Type"] = "application/json; charset=UTF-8"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    # Không đưa URL vào thông báo lỗi: URL có thể chứa token.
    where = f"{method} {urllib.parse.urlsplit(url).netloc}"
    send = urllib.request.urlopen if redirect else urllib.request.build_opener(NoRedirect).open
    try:
        with send(req, timeout=timeout) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:500].decode("utf-8", "replace")
        raise ApiError(f"{where} -> {exc.code}: {detail}", exc.code == 429 or exc.code >= 500) from None
    except (OSError, ValueError) as exc:
        raise ApiError(f"{where} -> {type(exc).__name__}", True) from None
    except Exception as exc:  # http.client.HTTPException: phản hồi đứt giữa chừng
        raise ApiError(f"{where} -> {type(exc).__name__}", True) from None
    if raw:
        return body
    try:
        return json.loads(body or b"{}")
    except ValueError:
        raise ApiError(f"{where} -> phản hồi không phải JSON", True) from None


def save_video(req, target, where):
    """Tải file lớn xuống đĩa. where: tên bước, hiện trong thông báo lỗi."""
    try:
        with urllib.request.urlopen(req, timeout=300) as res, open(target, "wb") as out:
            while chunk := res.read(1 << 20):
                out.write(chunk)
                if out.tell() > 300_000_000:
                    raise ApiError(f"{where}: file lớn bất thường", False)
    except urllib.error.HTTPError as exc:
        raise ApiError(f"{where} -> {exc.code}", exc.code == 429 or exc.code >= 500) from None
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError(f"{where} -> {type(exc).__name__}", True) from None


def notify(cfg, text):
    """Gửi Telegram. Lỗi gửi tin không được làm hỏng job."""
    if not (cfg.telegram_token and cfg.telegram_chat):
        print("NOTIFY:", text, flush=True)
        return
    try:
        request("POST", f"{cfg.telegram_base}/bot{cfg.telegram_token}/sendMessage",
                json_body={"chat_id": cfg.telegram_chat, "text": text[:4000]}, timeout=15)
    except ApiError as exc:
        print("NOTIFY lỗi:", exc, "|", text, flush=True)


def now():
    return time.time()
