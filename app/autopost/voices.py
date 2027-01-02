"""Danh sách giọng ElevenLabs để nghe thử và chọn."""
import json
import re
from urllib.parse import urlencode

from .core import ApiError, now, request

PAID = set()    # giọng thư viện đã thấy là gói miễn phí không dùng được
_plan = {}      # khóa -> (giờ hỏi, gói)
ID = re.compile(r"[A-Za-z0-9]{1,80}")
PAGE_SIZE = 24
# ElevenLabs không có bộ lọc vùng miền cố định: suy ra từ nhãn giọng và mô tả.
REGIONS = {"north": ("Miền Bắc", r"\bnorth|hanoi|hà nội|miền bắc"),
           "central": ("Miền Trung", r"\bcentral|\bhue\b|huế|da nang|đà nẵng|miền trung"),
           "south": ("Miền Nam", r"\bsouth|sai ?gon|sài gòn|ho chi minh|hồ chí minh|miền nam")}
GENDERS = {"male": "Nam", "female": "Nữ"}
TRAITS = {"deep": "trầm", "warm": "ấm", "clear": "rõ ràng", "calm": "điềm tĩnh", "confident": "tự tin", "natural": "tự nhiên",
          "soft": "nhẹ nhàng", "gentle": "dịu dàng", "friendly": "thân thiện", "energetic": "sôi nổi", "upbeat": "tươi vui",
          "young": "trẻ trung", "professional": "chuyên nghiệp", "expressive": "biểu cảm", "smooth": "mượt", "bright": "trong sáng",
          "sweet": "ngọt ngào", "strong": "mạnh mẽ", "resonant": "vang", "casual": "gần gũi", "serious": "nghiêm túc",
          "relaxed": "thoải mái", "mature": "chững chạc", "husky": "khàn", "cute": "dễ thương", "emotional": "giàu cảm xúc"}
USES = {"narrative_story": "kể chuyện", "narration": "kể chuyện", "conversational": "trò chuyện", "social_media": "mạng xã hội",
        "advertisement": "quảng cáo", "entertainment_tv": "giải trí", "informative_educational": "giáo dục",
        "characters_animation": "lồng tiếng nhân vật", "news": "tin tức", "podcast": "podcast"}


def _get(cfg, path):
    return request("GET", cfg.tts_base + path, headers={"xi-api-key": cfg.tts_key}, timeout=20)


def _sample(cfg, voice):
    """Ưu tiên đoạn nghe thử tiếng Việt."""
    verified = [v for v in voice.get("verified_languages") or [] if v.get("language") == "vi" and v.get("preview_url")]
    verified.sort(key=lambda v: v.get("model_id") != cfg.tts_model)
    return safe_url(cfg, verified[0]["preview_url"] if verified else voice.get("preview_url") or "")


def safe_url(cfg, url):
    return url if url.startswith(("https://", cfg.tts_base + "/")) else ""


def _card(cfg, voice, owner=""):
    labels = voice.get("labels") or {}

    def field(name):
        return str(voice.get(name) or labels.get(name) or "")

    about = f"{field('accent')} {field('description')}".lower()
    region = next((key for key, (_, words) in REGIONS.items() if re.search(words, about)), "")
    traits = [vi for en, vi in TRAITS.items() if re.search(rf"\b{en}", f"{field('descriptive')} {about}".lower())][:3]
    use = USES.get(field("use_case").lower().replace(" ", "_"))
    summary = ", ".join(traits + ([f"hợp {use}"] if use else []))
    return {"region": region, "summary": summary[:1].upper() + summary[1:],
            "id": str(voice.get("voice_id", "")), "owner": owner, "name": field("name"),
            "gender": field("gender"), "accent": field("accent"), "use": field("use_case"),
            "description": field("description"), "preview": _sample(cfg, voice),
            "added": bool(voice.get("is_added_by_user")), "free": voice.get("free_users_allowed")}


def library(cfg, page=0, gender="", search="", region=""):
    """Giọng tiếng Việt trong Voice Library. Lọc vùng miền ở đây nên mỗi trang lấy nhiều giọng hơn."""
    query = {"language": "vi", "page_size": 100 if region else PAGE_SIZE, "page": page, "sort": "usage_character_count_1y"}
    if gender in ("male", "female"):
        query["gender"] = gender
    if search:
        query["search"] = search[:60]
    data = _get(cfg, "/v1/shared-voices?" + urlencode(query))
    cards = [_card(cfg, v, str(v.get("public_owner_id", ""))) for v in data.get("voices", [])]
    PAID.update(c["id"] for c in cards if c["free"] is False)
    return [c for c in cards if region in ("", c["region"])], bool(data.get("has_more"))


def mine(cfg):
    """Giọng đã có trong tài khoản."""
    data = _get(cfg, "/v2/voices?page_size=100")
    return [_card(cfg, v) for v in data.get("voices", [])], False


def plan(cfg):
    """'free', 'paid', hoặc '' khi không hỏi được (khóa có thể không có quyền đọc gói). Nhớ 10 phút."""
    at, found = _plan.get(cfg.tts_key, (0, ""))
    if now() - at > 600:
        try:
            data = _get(cfg, "/v1/user/subscription")
            tier, state = str(data.get("tier") or ""), str(data.get("status") or "")
            found = "free" if tier == "free" or state.startswith("free") else "paid" if tier and state in ("active", "trialing") else ""
        except (ApiError, AttributeError):
            found = ""
        _plan.clear()
        _plan[cfg.tts_key] = (now(), found)
    return found


def add(cfg, owner, voice_id, name):
    """Thêm giọng từ thư viện vào tài khoản; trả về voice_id dùng để đọc."""
    data = request("POST", f"{cfg.tts_base}/v1/voices/add/{owner}/{voice_id}", headers={"xi-api-key": cfg.tts_key},
                   json_body={"new_name": name[:90] or voice_id}, timeout=30)
    return str(data["voice_id"])


def remember(db, voice_id, name, preview):
    db.run("insert or replace into kv(key,value) values('voice',?)",
           json.dumps({"id": voice_id, "name": name, "preview": preview}, ensure_ascii=False))


def current(cfg, db, fetch=True):
    """Tên và đoạn nghe thử của giọng đang dùng; hỏi ElevenLabs một lần rồi nhớ."""
    if not cfg.tts_voice:
        return None
    row = db.one("select value from kv where key='voice'")
    saved = json.loads(row["value"]) if row else {}
    if saved.get("id") == cfg.tts_voice:
        return saved
    if fetch and cfg.tts_key and ID.fullmatch(cfg.tts_voice):
        try:
            voice = _get(cfg, f"/v1/voices/{cfg.tts_voice}")
            if voice.get("name"):
                remember(db, cfg.tts_voice, str(voice["name"])[:90], _sample(cfg, voice))
                return current(cfg, db, False)
        except ApiError:
            pass
    return {"id": cfg.tts_voice, "name": "", "preview": ""}
