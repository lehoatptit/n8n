"""Tài khoản, mật khẩu, phiên cookie và trang đăng nhập."""
import hashlib
import hmac
import html
import re
import secrets
import sqlite3
import threading
from http.cookies import CookieError, SimpleCookie

from .core import ROOT_ID, now
from .perms import ROLES
from .service import Rejected

COOKIE = "op_session"
TTL = 7 * 86400
MAX_FAILS, WINDOW = 10, 300
MIN_PASSWORD, MAX_PASSWORD = 10, 128
USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{2,31}")
SAFE_NEXT = re.compile(r"/portal(/[A-Za-z0-9_-]+)*(\?status=[a-z_]+)?")


class Locked(Exception):
    """Sai quá nhiều lần, tạm khóa."""


class Disabled(Exception):
    """Đúng mật khẩu nhưng tài khoản đã bị khóa."""


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=5)
    return f"{salt.hex()}${digest.hex()}"


NO_ACCOUNT = hash_password(secrets.token_hex(16))  # tên không tồn tại vẫn tốn thời gian như nhau


def matches(password, stored):
    return hmac.compare_digest(hash_password(password, bytes.fromhex(stored.split("$")[0])), stored)


def check_new_password(password):
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise Rejected(f"mật khẩu cần {MIN_PASSWORD}-{MAX_PASSWORD} ký tự")


class Auth:
    def __init__(self, db, cfg):
        self.db, self.cfg = db, cfg
        self.fails = {}  # tên đăng nhập -> các lần sai gần đây
        self.lock = threading.Lock()
        self.hashing = threading.Lock()  # scrypt tốn RAM: tính lần lượt
        # Cách vào lại khi quên mật khẩu gốc: đổi REVIEW_PASSWORD trong .env rồi khởi động lại,
        # mật khẩu đặt trên web bị bỏ. kv 'root_env' là dấu vết của REVIEW_PASSWORD lúc đặt.
        mark = db.one("select value from kv where key='root_env'") if db else None
        if mark and not matches(cfg.review_password, mark["value"]):
            db.update("account", ROOT_ID, password="")
            db.run("delete from kv where key='root_env'")

    # --- phiên ---

    def _key(self, token):
        # Khóa theo mật khẩu gốc: đổi REVIEW_PASSWORD thì mọi phiên cũ hết hiệu lực.
        return hmac.new(self.cfg.review_password.encode(), token.encode(), hashlib.sha256).hexdigest()

    def _verify(self, name, account, password):
        """Kiểm tra mật khẩu và đếm số lần sai. Locked nếu đã sai quá nhiều."""
        with self.lock:
            recent = {k: [t for t in v if t > now() - WINDOW] for k, v in self.fails.items()}
            self.fails = {k: v for k, v in recent.items() if v}
            if len(self.fails.get(name, [])) >= MAX_FAILS:
                raise Locked
            # Ghi trước khi tính để nhiều yêu cầu cùng lúc không vượt được trần. Tên không tồn tại
            # cũng bị đếm, để không dò được tên nào có thật.
            self.fails.setdefault(name, []).append(now())
        if len(password) > 1000:
            return False
        if account and account["id"] == ROOT_ID and not account["password"]:  # chưa đổi trên web
            ok = bool(self.cfg.review_password) and hmac.compare_digest(password.encode(),
                                                                        self.cfg.review_password.encode())
        else:
            with self.hashing:
                ok = matches(password, account["password"] if account else NO_ACCOUNT) and bool(account)
        if ok:
            with self.lock:
                self.fails.pop(name, None)
        return ok

    def login(self, username, password):
        """Trả token phiên, hoặc None nếu sai."""
        name = username.strip().lower()[:64]
        account = self.db.one("select * from account where username=?", name)
        if not self._verify(name, account, password):
            return None
        if not account["active"]:
            raise Disabled
        token = secrets.token_urlsafe(32)
        self.db.run("delete from session where expires<?", now())
        self.db.run("insert into session(id, expires, user_id) values(?,?,?)",
                    self._key(token), now() + TTL, account["id"])
        self.db.update("account", account["id"], last_login=now())
        return token

    @staticmethod
    def token(headers):
        try:
            jar = SimpleCookie(headers.get("Cookie", ""))
        except CookieError:
            return ""
        return jar[COOKIE].value if COOKIE in jar else ""

    def user(self, headers):
        """Tài khoản của phiên này (đọc lại từ DB mỗi lần, nên khóa hay đổi vai trò có hiệu lực ngay)."""
        token = self.token(headers)
        if not token or not self.cfg.review_password:
            return None
        return self.db.one("select a.* from session s join account a on a.id=s.user_id "
                           "where s.id=? and s.expires>? and a.active=1", self._key(token), now())

    def logout(self, headers):
        if self.cfg.review_password:
            self.db.run("delete from session where id=?", self._key(self.token(headers)))

    @staticmethod
    def cookie(token, secure):
        age = TTL if token else 0
        return (f"{COOKIE}={token}; Path=/; Max-Age={age}; HttpOnly; SameSite=Lax"
                + ("; Secure" if secure else ""))

    # --- tài khoản ---

    def create(self, username, name, role, password):
        username, name = username.strip().lower(), name.strip()
        if not USERNAME.fullmatch(username):
            raise Rejected("tên đăng nhập cần 3-32 ký tự: chữ không dấu, số, dấu chấm, gạch")
        if not 1 <= len(name) <= 80:
            raise Rejected("họ tên cần 1-80 ký tự")
        if role not in ROLES:
            raise Rejected("vai trò không hợp lệ")
        check_new_password(password)
        with self.hashing:
            hashed = hash_password(password)
        try:
            self.db.run("insert into account(username,name,role,password,created_at) values(?,?,?,?,?)",
                        username, name, role, hashed, now())
        except sqlite3.IntegrityError:
            raise Rejected("tên đăng nhập đã có người dùng") from None
        return username

    def _target(self, actor, account_id):
        account = self.db.one("select * from account where id=?", account_id)
        if not account:
            raise Rejected("không tìm thấy tài khoản")
        if account_id == ROOT_ID:
            raise Rejected("không sửa được quản trị viên gốc ở đây")
        if account_id == actor["id"]:
            raise Rejected("không tự khóa, đổi vai trò hay đặt lại mật khẩu của chính mình ở đây")
        return account

    def set_role(self, actor, account_id, role):
        account = self._target(actor, account_id)
        if role not in ROLES:
            raise Rejected("vai trò không hợp lệ")
        self.db.update("account", account_id, role=role)
        return account["username"]

    def set_active(self, actor, account_id, active):
        account = self._target(actor, account_id)
        self.db.update("account", account_id, active=int(active))
        if not active:
            self.db.run("delete from session where user_id=?", account_id)
        return account["username"]

    def reset_password(self, actor, account_id, password):
        account = self._target(actor, account_id)
        check_new_password(password)
        with self.hashing:
            hashed = hash_password(password)
        self.db.update("account", account_id, password=hashed, must_change=1)
        self.db.run("delete from session where user_id=?", account_id)
        with self.lock:
            self.fails.pop(account["username"], None)
        return account["username"]

    def change_password(self, account, headers, old, new, again):
        try:
            if not self._verify(account["username"], account, old):
                raise Rejected("mật khẩu hiện tại không đúng")
        except Locked:
            raise Rejected("sai quá nhiều lần, thử lại sau 5 phút") from None
        check_new_password(new)
        if new != again:
            raise Rejected("hai lần nhập mật khẩu mới không giống nhau")
        if new == old:
            raise Rejected("mật khẩu mới phải khác mật khẩu cũ")
        with self.hashing:
            hashed = hash_password(new)
            mark = hash_password(self.cfg.review_password) if account["id"] == ROOT_ID else ""
        if mark:  # ghi trước mật khẩu, để không bao giờ có mật khẩu gốc mà thiếu đường vào lại
            self.db.run("insert or replace into kv(key,value) values('root_env',?)", mark)
        self.db.update("account", account["id"], password=hashed, must_change=0)
        # Giữ phiên đang dùng, đăng xuất các thiết bị khác.
        self.db.run("delete from session where user_id=? and id<>?", account["id"], self._key(self.token(headers)))


def safe_next(target):
    return target if SAFE_NEXT.fullmatch(target or "") and "login" not in target else "/portal"


def login_page(next_url="/portal", error="", insecure=False):
    alert = f'<p class="error" role="alert">{html.escape(error)}</p>' if error else ""
    warn = ('<p class="warn">Kết nối này chưa mã hóa (HTTP). Mật khẩu có thể bị đọc trên đường truyền: '
            'hãy dùng HTTPS hoặc đường hầm SSH.</p>') if insecure else ""
    return (PAGE.replace("__NEXT__", html.escape(next_url, quote=True)).replace("__SHAKE__", " shake" if error else "")
            .replace("__ERROR__", alert).replace("__WARN__", warn))


PAGE = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Oneplatform - All in one solution !</title>
<style>
*{box-sizing:border-box;margin:0}
body{min-height:100vh;display:grid;place-items:center;padding:24px;font:15px/1.5 system-ui,Segoe UI,Roboto,sans-serif;color:#f8fafc;overflow:hidden auto;
 background:linear-gradient(125deg,#0b1026,#1e1b4b,#4c1d95,#0f172a);background-size:300% 300%;animation:flow 16s ease infinite}
.orb{position:fixed;border-radius:50%;filter:blur(70px);opacity:.55;pointer-events:none;animation:float 14s ease-in-out infinite}
.o1{width:420px;height:420px;background:#6366f1;top:-120px;left:-100px}
.o2{width:360px;height:360px;background:#db2777;bottom:-130px;right:-80px;animation-delay:-5s}
.o3{width:260px;height:260px;background:#06b6d4;top:55%;left:12%;animation-delay:-9s}
.grid{position:fixed;inset:0;pointer-events:none;background-image:linear-gradient(rgba(255,255,255,.05) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.05) 1px,transparent 1px);
 background-size:46px 46px;mask-image:radial-gradient(circle at center,#000,transparent 75%);animation:pan 24s linear infinite}
main{position:relative;width:min(420px,100%);text-align:center}
.logo{position:relative;width:96px;height:96px;margin:0 auto 20px;animation:rise .7s both}
.logo b{position:absolute;inset:18px;display:grid;place-items:center;border-radius:20px;font-size:28px;background:linear-gradient(135deg,#6366f1,#db2777);box-shadow:0 12px 40px rgba(139,92,246,.7);animation:beat 3s ease-in-out infinite}
.ring{position:absolute;inset:0;border-radius:50%;border:1px solid rgba(255,255,255,.22);animation:spin 9s linear infinite}
.ring:after{content:"";position:absolute;top:-5px;left:50%;width:10px;height:10px;border-radius:50%;background:#22d3ee;box-shadow:0 0 16px #22d3ee}
h1{font-size:34px;letter-spacing:-.5px;background:linear-gradient(90deg,#fff,#a5b4fc,#f9a8d4,#67e8f9,#fff);background-size:300% 100%;-webkit-background-clip:text;background-clip:text;color:transparent;
 animation:shine 7s linear infinite,rise .7s .1s both}
.slogan{color:#c7d2fe;letter-spacing:3px;text-transform:uppercase;font-size:13px;margin:4px 0 22px;animation:rise .7s .2s both}
.card{padding:28px;text-align:left;border-radius:24px;background:rgba(15,23,42,.55);border:1px solid rgba(255,255,255,.14);backdrop-filter:blur(18px);box-shadow:0 30px 80px rgba(0,0,0,.45);animation:rise .7s .3s both}
.card.shake{animation:shake .5s}
label{display:block;font-size:13px;font-weight:600;color:#cbd5e1;margin-bottom:16px}
.field{position:relative;display:block;margin-top:6px}
input{width:100%;padding:13px 14px;border-radius:12px;border:1px solid rgba(255,255,255,.16);background:rgba(2,6,23,.55);color:#fff;font:inherit;transition:border-color .2s,box-shadow .2s}
input:focus{outline:0;border-color:#818cf8;box-shadow:0 0 0 4px rgba(99,102,241,.3)}
.eye{position:absolute;right:6px;top:50%;transform:translateY(-50%);border:0;background:none;color:#a5b4fc;cursor:pointer;font:inherit;font-size:13px;padding:6px 8px}
.go{position:relative;overflow:hidden;width:100%;padding:14px;margin-top:4px;border:0;border-radius:12px;cursor:pointer;font:600 16px system-ui,Segoe UI,sans-serif;color:#fff;background:linear-gradient(120deg,#4f46e5,#9333ea,#db2777);background-size:200% 100%;transition:transform .15s,background-position .5s,box-shadow .3s}
.go:hover{transform:translateY(-2px);background-position:100% 0;box-shadow:0 14px 34px rgba(147,51,234,.55)}
.go:after{content:"";position:absolute;top:0;left:-60%;width:40%;height:100%;transform:skewX(-20deg);background:linear-gradient(90deg,transparent,rgba(255,255,255,.4),transparent);animation:sweep 3.6s infinite}
.go.busy{pointer-events:none;color:transparent}.go.busy:before{content:"";position:absolute;inset:0;margin:auto;width:20px;height:20px;border-radius:50%;border:3px solid rgba(255,255,255,.35);border-top-color:#fff;animation:spin .8s linear infinite}
.error,.warn{font-size:13px;border-radius:10px;padding:10px 12px;margin-bottom:16px}
.error{background:rgba(220,38,38,.22);border:1px solid rgba(248,113,113,.5);color:#fecaca}
.warn{background:rgba(217,119,6,.18);border:1px solid rgba(251,191,36,.4);color:#fde68a}
.chips{display:flex;gap:10px;justify-content:center;flex-wrap:wrap;margin-top:22px}
.chips span{font-size:12px;padding:6px 14px;border-radius:99px;border:1px solid rgba(255,255,255,.16);background:rgba(255,255,255,.07);animation:rise .6s both,bob 4s ease-in-out infinite}
.chips span:nth-child(1){animation-delay:.5s,0s}.chips span:nth-child(2){animation-delay:.6s,-1s}.chips span:nth-child(3){animation-delay:.7s,-2s}.chips span:nth-child(4){animation-delay:.8s,-3s}
@keyframes flow{50%{background-position:100% 100%}}@keyframes float{50%{transform:translate(50px,40px) scale(1.15)}}@keyframes pan{to{background-position:46px 46px}}
@keyframes rise{from{opacity:0;transform:translateY(22px)}}@keyframes spin{to{transform:rotate(360deg)}}@keyframes beat{50%{transform:scale(1.07)}}
@keyframes shine{to{background-position:300% 0}}@keyframes sweep{60%,100%{left:130%}}@keyframes bob{50%{translate:0 -5px}}
@keyframes shake{20%,60%{transform:translateX(-9px)}40%,80%{transform:translateX(9px)}}
@media (prefers-reduced-motion:reduce){*,*:before,*:after{animation:none!important;transition:none!important}}
</style></head><body>
<div class="orb o1"></div><div class="orb o2"></div><div class="orb o3"></div><div class="grid"></div>
<main>
<div class="logo"><div class="ring"></div><b>▶</b></div>
<h1>Oneplatform</h1><p class="slogan">All in one solution !</p>
<form class="card__SHAKE__" method="post" action="/portal/login">
__ERROR____WARN__<input type="hidden" name="next" value="__NEXT__">
<label>Tên đăng nhập<span class="field"><input type="text" name="user" autocomplete="username" required autofocus></span></label>
<label>Mật khẩu<span class="field"><input type="password" name="password" autocomplete="current-password" required><button type="button" class="eye">Hiện</button></span></label>
<button class="go">Đăng nhập</button>
</form>
<div class="chips"><span>AI viết kịch bản</span><span>Facebook</span><span>Instagram</span><span>TikTok</span><span>YouTube</span></div>
</main>
<script>
if(location.protocol==='https:')document.querySelector('.warn')?.remove();
const eye=document.querySelector('.eye');eye.onclick=()=>{const i=eye.previousElementSibling,s=i.type==='password';i.type=s?'text':'password';eye.textContent=s?'Ẩn':'Hiện'};
document.querySelector('form').addEventListener('submit',()=>document.querySelector('.go').classList.add('busy'));
</script></body></html>"""
