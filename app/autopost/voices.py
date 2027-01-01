"""Danh sách giọng ElevenLabs để nghe thử và chọn."""
import re
from urllib.parse import urlencode

from .core import request

ID = re.compile(r"[A-Za-z0-9]{1,80}")
PAGE_SIZE = 24


def _get(cfg, path):
    return request("GET", cfg.tts_base + path, headers={"xi-api-key": cfg.tts_key}, timeout=20)


def _sample(cfg, voice):
    """Ưu tiên đoạn nghe thử tiếng Việt."""
    verified = [v for v in voice.get("verified_languages") or [] if v.get("language") == "vi" and v.get("preview_url")]
    verified.sort(key=lambda v: v.get("model_id") != cfg.tts_model)
    url = verified[0]["preview_url"] if verified else voice.get("preview_url") or ""
    return url if url.startswith(("https://", cfg.tts_base + "/")) else ""


def _card(cfg, voice, owner=""):
    labels = voice.get("labels") or {}

    def field(name):
        return str(voice.get(name) or labels.get(name) or "")

    return {"id": str(voice.get("voice_id", "")), "owner": owner, "name": field("name"),
            "gender": field("gender"), "accent": field("accent"), "use": field("use_case"),
            "description": field("description"), "preview": _sample(cfg, voice),
            "added": bool(voice.get("is_added_by_user")), "free": voice.get("free_users_allowed")}


def library(cfg, page=0, gender="", search=""):
    """Giọng tiếng Việt trong Voice Library."""
    query = {"language": "vi", "page_size": PAGE_SIZE, "page": page, "sort": "usage_character_count_1y"}
    if gender in ("male", "female"):
        query["gender"] = gender
    if search:
        query["search"] = search[:60]
    data = _get(cfg, "/v1/shared-voices?" + urlencode(query))
    cards = [_card(cfg, v, str(v.get("public_owner_id", ""))) for v in data.get("voices", [])]
    return cards, bool(data.get("has_more"))


def mine(cfg):
    """Giọng đã có trong tài khoản."""
    data = _get(cfg, "/v2/voices?page_size=100")
    return [_card(cfg, v) for v in data.get("voices", [])], False


def add(cfg, owner, voice_id, name):
    """Thêm giọng từ thư viện vào tài khoản; trả về voice_id dùng để đọc."""
    data = request("POST", f"{cfg.tts_base}/v1/voices/add/{owner}/{voice_id}", headers={"xi-api-key": cfg.tts_key},
                   json_body={"new_name": name[:90] or voice_id}, timeout=30)
    return str(data["voice_id"])
