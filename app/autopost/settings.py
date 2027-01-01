"""Trang cấu hình: lưu vào DATA_DIR/settings.json, ghi đè giá trị trong .env.

Cố ý KHÔNG cho sửa qua web: APP_API_TOKEN, REVIEW_PASSWORD, DOMAIN và địa chỉ
các API (đổi địa chỉ API là đủ để gửi token đi nơi khác).
"""
import html
import json
import os
import re

from .core import ApiError, request
from .platforms import tiktok_token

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
CAPS = {"FB_DAILY_CAP": 30, "IG_DAILY_CAP": 50, "TIKTOK_DAILY_CAP": 5}
GROUPS = [
    ("facebook", "Facebook", "#1877f2", ["FB_PAGE_ID", "FB_PAGE_TOKEN", "GRAPH_API_VERSION"]),
    ("instagram", "Instagram", "#d6249f", ["IG_USER_ID"]),
    ("tiktok", "TikTok", "#fe2c55", ["TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN"]),
    ("tts", "Giọng đọc", "#7c3aed", ["ELEVENLABS_API_KEY", "TTS_VOICE_ID", "TTS_MODEL"]),
    ("telegram", "Telegram", "#0ea5e9", ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"]),
    ("limits", "Hạn mức 24 giờ", "#059669",
     ["MAX_VIDEOS_PER_DAY", "FB_DAILY_CAP", "IG_DAILY_CAP", "TIKTOK_DAILY_CAP"]),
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
        value = form.get(key, "").strip()
        if form.get("clear_" + key) and kind != "number":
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
        if any(k.startswith("TIKTOK_") for k in changes):
            service.db.run("delete from kv where key in ('tiktok_access','tiktok_expires')")
    return []


def test_connection(service, name):
    """Gọi thử bằng giá trị đã lưu. Trả về (đạt, thông báo)."""
    cfg = service.cfg

    def graph(object_id, field):
        return request("GET", f"{cfg.graph}/{cfg.graph_version}/{object_id}?fields={field}",
                       headers={"Authorization": f"Bearer {cfg.fb_token}"}, timeout=20)[field]

    try:
        if name == "facebook" and cfg.fb_page_id and cfg.fb_token:
            return True, "Kết nối được Page: " + graph(cfg.fb_page_id, "name")
        if name == "instagram" and cfg.ig_user_id and cfg.fb_token:
            return True, "Kết nối được @" + graph(cfg.ig_user_id, "username")
        if name == "tiktok" and "tiktok" in cfg.enabled_platforms():
            tiktok_token(service)
            return True, "Token TikTok hợp lệ"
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


def _ready(cfg, name):
    enabled = cfg.enabled_platforms()
    return {"tts": bool(cfg.tts_key and cfg.tts_voice),
            "telegram": bool(cfg.telegram_token and cfg.telegram_chat),
            "limits": True}.get(name, name in enabled)


def _field(cfg, key):
    _, label, kind, _, hint = FIELDS[key]
    value = _get(cfg, key)
    esc = lambda v: html.escape(str(v), quote=True)
    if kind == "secret":
        placeholder = f"Đã lưu ••••{esc(value[-4:])}" if value else "Chưa có"
        control = (f'<div class="secret"><input type="password" name="{key}" autocomplete="new-password" '
                   f'placeholder="{placeholder}"><button type="button" class="eye">Hiện</button></div>')
    else:
        control = (f'<input type="{"number" if kind == "number" else "text"}" name="{key}" '
                   f'value="{esc(value)}" min="0" autocomplete="off">')
    clear = (f'<label class="clear"><input type="checkbox" name="clear_{key}"> Xóa</label>'
             if value and kind != "number" else "")
    return (f'<div class="field"><div class="label"><span>{label}</span>{clear}</div>{control}'
            f'<small>{esc(hint)}</small></div>')


def render(cfg, saved=False, errors=()):
    cards = []
    for i, (name, title, color, keys) in enumerate(GROUPS):
        ready = _ready(cfg, name)
        badge = "" if name == "limits" else (
            f'<span class="badge {"on" if ready else ""}">{"Đã cấu hình" if ready else "Chưa cấu hình"}</span>')
        test = "" if name == "limits" else (
            f'<div class="test"><button type="button" class="ghost" data-test="{name}">Kiểm tra kết nối</button>'
            '<span class="result" role="status"></span></div>')
        cards.append(f'<section class="card" style="--accent:{color};--i:{i}"><header><i>{title[0]}</i>'
                     f'<h2>{title}</h2>{badge}</header>{"".join(_field(cfg, k) for k in keys)}{test}</section>')
    toast = ""
    if errors:
        toast = f'<div class="toast error">Chưa lưu. Sai định dạng: {html.escape(", ".join(errors))}</div>'
    elif saved:
        toast = '<div class="toast">Đã lưu và áp dụng ngay</div>'
    return (TEMPLATE.replace("__TOAST__", toast).replace("__CARDS__", "".join(cards)))


TEMPLATE = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Cấu hình · Autopost</title>
<style>
:root{--bg:#f4f6fb;--card:#fff;--text:#111827;--muted:#6b7280;--line:#e5e7eb;--input:#f9fafb}
@media (prefers-color-scheme:dark){:root{--bg:#0b0f1a;--card:#141a29;--text:#e5e7eb;--muted:#9aa3b5;--line:#263048;--input:#0f1524}}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--text)}
.hero{background:linear-gradient(120deg,#4f46e5,#9333ea,#db2777,#4f46e5);background-size:300% 100%;animation:flow 14s linear infinite;color:#fff;padding:28px 20px 64px}
.wrap{max-width:1040px;margin:auto}.hero h1{margin:14px 0 4px;font-size:28px}.hero p{margin:0;opacity:.9}
nav a{color:#fff;text-decoration:none;margin-right:8px;padding:6px 14px;border-radius:99px;background:rgba(255,255,255,.14);transition:background .2s}
nav a:hover,nav a.here{background:rgba(255,255,255,.34)}
main{max-width:1040px;margin:-40px auto 0;padding:0 16px 110px;display:grid;gap:16px;grid-template-columns:repeat(auto-fill,minmax(310px,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-top:3px solid var(--accent);border-radius:16px;padding:18px;box-shadow:0 8px 24px rgba(15,23,42,.08);animation:rise .5s both;animation-delay:calc(var(--i)*70ms);transition:transform .2s,box-shadow .2s}
.card:hover{transform:translateY(-3px);box-shadow:0 16px 36px rgba(15,23,42,.16)}
header{display:flex;align-items:center;gap:10px;margin-bottom:12px}header h2{font-size:17px;margin:0;flex:1}
header i{width:34px;height:34px;border-radius:10px;background:var(--accent);color:#fff;display:grid;place-items:center;font-style:normal;font-weight:700}
.badge{font-size:12px;padding:3px 10px;border-radius:99px;background:rgba(148,163,184,.2);color:var(--muted)}
.badge.on{background:rgba(16,185,129,.16);color:#059669}
.field{margin-bottom:12px}.label{display:flex;justify-content:space-between;font-weight:600;font-size:13px;margin-bottom:4px}
input[type=text],input[type=password],input[type=number]{width:100%;padding:10px 12px;border-radius:10px;border:1px solid var(--line);background:var(--input);color:var(--text);font:inherit;transition:border-color .2s,box-shadow .2s}
input:focus{outline:0;border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 25%,transparent)}
small{color:var(--muted)}.clear{font-weight:400;color:var(--muted);cursor:pointer}
.secret{display:flex;gap:6px}button{font:inherit;cursor:pointer;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--text);padding:8px 14px;transition:transform .1s,background .2s}
button:active{transform:scale(.96)}.ghost:hover{border-color:var(--accent)}
.test{display:flex;flex-direction:column;align-items:flex-start;gap:6px;border-top:1px dashed var(--line);padding-top:12px}
.result{font-size:13px;overflow-wrap:anywhere}.result.ok{color:#059669}.result.bad{color:#dc2626}
.bar{position:fixed;left:0;right:0;bottom:0;padding:12px 16px;background:color-mix(in srgb,var(--card) 82%,transparent);backdrop-filter:blur(12px);border-top:1px solid var(--line)}
.bar .wrap{display:flex;justify-content:space-between;align-items:center;gap:12px}
.save{background:linear-gradient(120deg,#4f46e5,#9333ea);color:#fff;border:0;padding:11px 28px;font-weight:600}
.toast{position:fixed;top:18px;right:18px;z-index:5;background:#059669;color:#fff;padding:12px 18px;border-radius:12px;box-shadow:0 10px 30px rgba(0,0,0,.25);animation:slide .4s both,fade .4s 5s forwards}
.toast.error{background:#dc2626;animation:slide .4s both}
@keyframes flow{to{background-position:300% 0}}@keyframes rise{from{opacity:0;transform:translateY(14px)}}
@keyframes slide{from{opacity:0;transform:translateX(30px)}}@keyframes fade{to{opacity:0;visibility:hidden}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style></head><body>
__TOAST__
<div class="hero"><div class="wrap"><nav><a href="/review/overview">Tổng quan</a><a href="/review">Danh sách</a><a class="here" href="/setup">Cấu hình</a></nav>
<h1>Cấu hình hệ thống</h1><p>Khóa bí mật chỉ nhập được, không hiển thị lại. Ô để trống thì giữ nguyên.</p></div></div>
<form method="post" action="/setup"><main>__CARDS__</main>
<div class="bar"><div class="wrap"><small>Khóa Claude API cấu hình trong n8n (Credentials).</small><button class="save">Lưu thay đổi</button></div></div></form>
<script>
document.querySelectorAll('.eye').forEach(b=>b.onclick=()=>{const i=b.previousElementSibling;const show=i.type==='password';i.type=show?'text':'password';b.textContent=show?'Ẩn':'Hiện'});
document.querySelectorAll('[data-test]').forEach(b=>b.onclick=async()=>{const out=b.nextElementSibling;b.disabled=true;out.className='result';out.textContent='Đang kiểm tra…';
try{const r=await fetch('/setup/test/'+b.dataset.test,{method:'POST'});const d=await r.json();out.className='result '+(d.ok?'ok':'bad');out.textContent=d.message||d.error}
catch(e){out.className='result bad';out.textContent='Không gọi được máy chủ'}b.disabled=false});
</script></body></html>"""
