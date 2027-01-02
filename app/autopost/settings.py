"""Trang cấu hình: lưu vào DATA_DIR/settings.json, ghi đè giá trị trong .env.

Cố ý KHÔNG cho sửa qua web: APP_API_TOKEN, REVIEW_PASSWORD, DOMAIN và địa chỉ
các API (đổi địa chỉ API là đủ để gửi token đi nơi khác).
"""
import json
import os
import re

from . import lipsync
from .core import ApiError, now, request
from .platforms import tiktok_token
from .youtube import token as youtube_token

# khóa .env -> (thuộc tính Config, nhãn, loại, mẫu hợp lệ, gợi ý)
ID = r"[0-9]{3,30}"
TOKEN = r"[\x21-\x7e]{8,600}"
FIELDS = {
    "FB_PAGE_ID": ("fb_page_id", "Page ID", "text", ID, "Dãy số của Facebook Page"),
    "FB_PAGE_TOKEN": ("fb_token", "Page access token", "secret", TOKEN, "Dùng chung cho Instagram"),
    "GRAPH_API_VERSION": ("graph_version", "Phiên bản Graph API", "text", r"v[0-9]{1,3}\.[0-9]", "Ví dụ v27.0"),
    "IG_USER_ID": ("ig_user_id", "Instagram User ID", "text", ID, "Tài khoản Business hoặc Creator"),
    "TIKTOK_CLIENT_KEY": ("tiktok_key", "Client key", "text", r"[\w-]{5,100}", ""),
    "TIKTOK_CLIENT_SECRET": ("tiktok_secret", "Client secret", "secret", TOKEN, ""),
    "TIKTOK_REFRESH_TOKEN": ("tiktok_refresh", "Refresh token", "secret", TOKEN, "Scope video.upload"),
    "YOUTUBE_CLIENT_ID": ("youtube_id", "Client ID", "text", r"[\w.-]{10,200}", "OAuth client trong Google Cloud"),
    "YOUTUBE_CLIENT_SECRET": ("youtube_secret", "Client secret", "secret", TOKEN, ""),
    "YOUTUBE_REFRESH_TOKEN": ("youtube_refresh", "Refresh token", "secret", TOKEN, "Scope youtube.upload"),
    "YOUTUBE_PRIVACY": ("youtube_privacy", "Chế độ hiển thị", "select", r"public|unlisted|private", ""),
    "YOUTUBE_MADE_FOR_KIDS": ("youtube_kids", "Nội dung dành cho trẻ em", "select", r"no|yes",
                              "Khai báo bắt buộc của YouTube, chọn đúng với kênh"),
    "YOUTUBE_DAILY_CAP": ("youtube", "YouTube mỗi ngày", "number", r"[0-9]{1,2}", ""),
    "MUSE_API_KEY": ("muse_key", "Meta Model API key", "secret", TOKEN, "Tạo tại dev.meta.ai"),
    "MUSE_MAX_PER_DAY": ("muse_max", "Video MUSE mỗi ngày", "number", r"[0-9]{1,2}", "Trần chi phí"),
    "FAL_KEY": ("fal_key", "fal.ai API key", "secret", TOKEN, "Tạo tại fal.ai/dashboard/keys"),
    "ANTHROPIC_API_KEY": ("ai_key", "Claude API key", "secret", TOKEN, "Tạo tại platform.claude.com"),
    "AI_MODEL": ("ai_model", "Mô hình viết kịch bản", "select",
                 r"claude-(opus-5-6|sonnet-5-6|haiku-5-5)", "Opus tốt nhất; Sonnet, Haiku rẻ hơn"),
    "SCRIPT_STYLE": ("script_style", "Phong cách kênh", "textarea", r"(?s).{1,1000}",
                     "Ví dụ: thân thiện, mở đầu bằng câu hỏi"),
    "VIDEO_SECONDS": ("video_seconds", "Độ dài video (giây)", "number", r"1[5-9]|[2-7][0-9]|80", "15-80"),
    "AUTO_GENERATE": ("auto_generate", "Tự viết kịch bản theo lịch", "select", r"on|off", ""),
    "ELEVENLABS_API_KEY": ("tts_key", "ElevenLabs API key", "secret", TOKEN, ""),
    "TTS_VOICE_ID": ("tts_voice", "Voice ID", "text", r"[\w-]{5,60}", ""),
    "TTS_MODEL": ("tts_model", "Mô hình giọng đọc", "text", r"[\w.-]{3,60}", "eleven_flash_v2_5"),
    "TELEGRAM_BOT_TOKEN": ("telegram_token", "Bot token", "secret", r"[0-9]+:[\w-]{20,}", "Lấy từ @BotFather"),
    "TELEGRAM_CHAT_ID": ("telegram_chat", "Chat ID", "text", r"-?[0-9]{3,20}", ""),
    "MAX_VIDEOS_PER_DAY": ("max_scripts", "Kịch bản AI mỗi ngày", "number", r"[0-9]{1,2}", "Trần chi phí"),
    "FB_DAILY_CAP": ("facebook", "Facebook mỗi ngày", "number", r"[0-9]{1,2}", "Tối đa 30"),
    "IG_DAILY_CAP": ("instagram", "Instagram mỗi ngày", "number", r"[0-9]{1,2}", ""),
    "TIKTOK_DAILY_CAP": ("tiktok", "TikTok mỗi ngày", "number", r"[0-9]{1,2}", "Tối đa 5 nháp chưa đăng"),
}
CAPS = {"FB_DAILY_CAP": 30, "IG_DAILY_CAP": 50, "TIKTOK_DAILY_CAP": 5, "YOUTUBE_DAILY_CAP": 50}
CHOICES = {"AI_MODEL": ["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"],
           "AUTO_GENERATE": ["on", "off"], "YOUTUBE_PRIVACY": ["public", "unlisted", "private"],
           "YOUTUBE_MADE_FOR_KIDS": ["no", "yes"]}
GROUPS = [
    ("ai", "AI viết kịch bản", "#d97706",
     ["ANTHROPIC_API_KEY", "AI_MODEL", "SCRIPT_STYLE", "VIDEO_SECONDS", "AUTO_GENERATE"]),
    ("facebook", "Facebook", "#1877f2", ["FB_PAGE_ID", "FB_PAGE_TOKEN", "GRAPH_API_VERSION"]),
    ("instagram", "Instagram", "#d6249f", ["IG_USER_ID"]),
    ("tiktok", "TikTok", "#fe2c55", ["TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN"]),
    ("youtube", "YouTube", "#ff0033", ["YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN",
                                       "YOUTUBE_PRIVACY", "YOUTUBE_MADE_FOR_KIDS"]),
    ("muse", "Video MUSE", "#0064e0", ["MUSE_API_KEY", "MUSE_MAX_PER_DAY"]),
    ("fal", "Khớp miệng", "#0f766e", ["FAL_KEY"]),
    ("tts", "Giọng đọc", "#7c3aed", ["ELEVENLABS_API_KEY", "TTS_VOICE_ID", "TTS_MODEL"]),
    ("telegram", "Telegram", "#0ea5e9", ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"]),
    ("limits", "Hạn mức 24 giờ", "#059669",
     ["MAX_VIDEOS_PER_DAY", "FB_DAILY_CAP", "IG_DAILY_CAP", "TIKTOK_DAILY_CAP", "YOUTUBE_DAILY_CAP"]),
]


def _path(cfg):
    return cfg.data / "settings.json"


def load(cfg):
    try:
        return json.loads(_path(cfg).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _get(cfg, key):
    attr = FIELDS[key][0]
    return cfg.caps[attr] if key in CAPS else getattr(cfg, attr)


def apply(cfg, values):
    for key, value in values.items():
        if key not in FIELDS:
            continue
        attr, _, kind, *_ = FIELDS[key]
        if kind == "number":
            value = int(value)
        if key in CAPS:
            cfg.caps[attr] = value
        else:
            setattr(cfg, attr, value)


def save(service, form):
    """Ô trống = giữ nguyên; đánh dấu 'xóa' = để trống. Sai một ô thì không lưu gì."""
    changes, errors = {}, []
    for key, (_, label, kind, pattern, _hint) in FIELDS.items():
        value = form.get(key, "").strip().replace("\r\n", "\n")
        erased = kind == "textarea" and key in form and not value and _get(service.cfg, key)
        if erased or (form.get("clear_" + key) and kind != "number"):
            changes[key] = ""
        elif value and value != str(_get(service.cfg, key)):
            if not re.fullmatch(pattern, value) or (key in CAPS and int(value) > CAPS[key]):
                errors.append(label)
            else:
                changes[key] = value
    if errors:
        return errors
    if changes:
        stored = {**load(service.cfg), **changes}
        temp = _path(service.cfg).with_suffix(".tmp")
        with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(stored, f)
        os.replace(temp, _path(service.cfg))
        apply(service.cfg, changes)
        for name, _, _, keys in GROUPS:  # khóa đã đổi thì kết quả kiểm tra cũ không còn đúng
            if set(keys) & set(changes) or name == "instagram" and "FB_PAGE_TOKEN" in changes:
                service.db.run("delete from kv where key=?", "test_" + name)
        if any(k.startswith("TIKTOK_") for k in changes):
            service.db.run("delete from kv where key in ('tiktok_access','tiktok_expires')")
        if any(k.startswith("YOUTUBE_") for k in changes):
            service.db.run("delete from kv where key in ('youtube_access','youtube_expires')")
    return []


def test_connection(service, name):
    """Gọi thử bằng giá trị đã lưu. Trả về (đạt, thông báo)."""
    cfg = service.cfg

    def graph(object_id, field):
        return request("GET", f"{cfg.graph}/{cfg.graph_version}/{object_id}?fields={field}",
                       headers={"Authorization": f"Bearer {cfg.fb_token}"}, timeout=20)[field]

    try:
        if name == "ai" and cfg.ai_key:
            model = request("GET", f"{cfg.ai_base}/v1/models/{cfg.ai_model}", timeout=20,
                            headers={"x-api-key": cfg.ai_key, "anthropic-version": "2023-06-01"})
            return True, "Khóa hợp lệ, mô hình " + str(model["id"])
        if name == "facebook" and cfg.fb_page_id and cfg.fb_token:
            return True, "Kết nối được Page: " + graph(cfg.fb_page_id, "name")
        if name == "instagram" and cfg.ig_user_id and cfg.fb_token:
            return True, "Kết nối được @" + graph(cfg.ig_user_id, "username")
        if name == "tiktok" and "tiktok" in cfg.enabled_platforms():
            tiktok_token(service)
            return True, "Token TikTok hợp lệ"
        if name == "youtube" and "youtube" in cfg.enabled_platforms():
            youtube_token(service)
            return True, "Token YouTube hợp lệ"
        if name == "muse" and cfg.muse_key:
            request("GET", f"{cfg.muse_base}/v1/videos?limit=1", timeout=20,
                    headers={"Authorization": f"Bearer {cfg.muse_key}"})
            return True, "Khóa MUSE hợp lệ (kiểm tra này không mất phí)"
        if name == "fal" and cfg.fal_key:  # xem bảng giá cần khóa đúng nhưng không mất phí
            request("GET", f"{cfg.fal_api}/v1/models/pricing?endpoint_id={lipsync.MODEL}", timeout=20, redirect=False,
                    headers={"Authorization": f"Key {cfg.fal_key}"})
            return True, "Khóa fal.ai hợp lệ (kiểm tra này không mất phí, không cho biết số dư)"
        if name == "tts" and cfg.tts_key and cfg.tts_voice:
            voice = request("GET", f"{cfg.tts_base}/v1/voices/{cfg.tts_voice}",
                            headers={"xi-api-key": cfg.tts_key}, timeout=20)
            return True, "Tìm thấy giọng: " + str(voice.get("name", cfg.tts_voice))
        if name == "telegram" and cfg.telegram_token and cfg.telegram_chat:
            request("POST", f"{cfg.telegram_base}/bot{cfg.telegram_token}/sendMessage", timeout=20,
                    json_body={"chat_id": cfg.telegram_chat, "text": "Tin thử từ autopost"})
            return True, "Đã gửi tin thử, kiểm tra Telegram"
        return False, "Chưa điền đủ thông tin (lưu trước khi kiểm tra)"
    except ApiError as exc:
        return False, str(exc)[:250]
    except (KeyError, TypeError):
        return False, "Phản hồi thiếu dữ liệu, kiểm tra lại ID"


def same_keys(cfg):
    """Các nhóm dịch vụ đang dùng chung một khóa bí mật: [(mã nhóm, mã nhóm)...]. Không bao giờ trả về khóa."""
    found = {}
    for group, _, _, keys in GROUPS:
        for key in keys:
            if FIELDS[key][2] == "secret" and (value := _get(cfg, key)):
                found.setdefault(value, []).append(group)
    return [groups for groups in found.values() if len(set(groups)) > 1]


def check(service, name):
    """Kiểm tra kết nối và nhớ kết quả để hiện trạng thái trên trang."""
    ok, message = test_connection(service, name)
    service.db.run("insert or replace into kv(key,value) values(?,?)", "test_" + name,
                   json.dumps({"ok": ok, "message": message, "at": now()}, ensure_ascii=False))
    return ok, message


def last_check(db, name):
    row = db.one("select value from kv where key=?", "test_" + name)
    return json.loads(row["value"]) if row else None


def ready(cfg, name):
    return {"ai": bool(cfg.ai_key), "muse": bool(cfg.muse_key), "fal": bool(cfg.fal_key), "tts": bool(cfg.tts_key and cfg.tts_voice),
            "telegram": bool(cfg.telegram_token and cfg.telegram_chat),
            "limits": True}.get(name, name in cfg.enabled_platforms())


def value_of(cfg, key):
    return _get(cfg, key)
