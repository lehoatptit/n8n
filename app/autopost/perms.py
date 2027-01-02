"""Ma trận phân quyền. Mọi kiểm tra quyền của portal đi qua file này.

user là một dòng của bảng account; None là hệ thống (toàn quyền).
"""
import json
import re

# mã: (nhóm, nhãn, ghi chú, mặc định cho người dùng, quản trị viên có đổi được không)
PERMS = {
    "content.create": ("Nội dung", "Thêm, sửa ý tưởng; tải video dựng sẵn", "Của mình", True, True),
    "content.produce": ("Nội dung", "Viết và dựng video, sửa lời đọc, thử lại", "Của mình. Tốn phí AI", True, True),
    "content.delete": ("Nội dung", "Xóa nội dung chưa có bài đăng", "Của mình", True, True),
    "content.view_all": ("Nội dung", "Xem nội dung của mọi người", "Chỉ xem", False, True),
    "muse.create": ("Nội dung", "Tạo video MUSE", "Tính phí theo giây", False, True),
    "content.approve": ("Duyệt và đăng", "Duyệt, từ chối, khôi phục, đăng thêm nền tảng", "Nội dung xem được", False, True),
    "schedule.manage": ("Duyệt và đăng", "Đăng ngay, đổi giờ, hủy, sửa caption, xử lý bài lỗi", "Nội dung xem được",
                        False, True),
    "assets.upload": ("Ảnh nền", "Xem và tải ảnh nền", "Kho chung", True, True),
    "assets.delete": ("Ảnh nền", "Xóa ảnh nền", "Kho chung", False, True),
    "settings.manage": ("Hệ thống", "Cấu hình, khóa API, hạn mức, giọng đọc", "", False, False),
    "logs.view": ("Hệ thống", "Nhật ký", "", False, False),
    "users.manage": ("Hệ thống", "Tài khoản và ma trận phân quyền", "", False, False),
}
ROLES = {"admin": "Quản trị viên", "user": "Người dùng"}
ADMIN_ONLY = "users.manage"  # đường dẫn chưa khai báo thì chỉ quản trị viên gọi được

# Trang xem: cần một trong các quyền; rỗng = ai đăng nhập cũng xem được (dữ liệu vẫn lọc theo chủ).
PAGE_PERMS = {"": (), "videos": (), "clips": (), "schedule": (), "account": (),
              "ideas": ("content.create", "content.produce"), "muse": ("muse.create",), "muse/voices": ("muse.create",), "projects": ("muse.create",),
              "assets": ("assets.upload", "assets.delete"), "voices": ("settings.manage",),
              "settings": ("settings.manage",), "lipsync": ("settings.manage",),
              "logs": ("logs.view",),
              "review": ("content.approve",), "users": ("users.manage",), "permissions": ("users.manage",)}
VIDEO_PERMS = {"update": "content.create", "write": "content.produce", "script": "content.produce",
               "retry": "content.produce", "delete": "content.delete", "rename": "content.create", "drop": "content.delete",
               "lipsync": "muse.create", "version": "muse.create",
               **dict.fromkeys(("approve", "reject", "restore", "back", "platforms"), "content.approve")}
OWN_ONLY = ("content.create", "content.produce", "content.delete", "muse.create")
POST_PERMS = {"/portal/ideas/add": "content.create", "/portal/ideas/write-all": "content.produce",
              "/portal/jobs/retry": "schedule.manage", "/portal/settings/auto": "settings.manage",
              "/portal/upload/video": "content.create",
              "/portal/upload/asset": "assets.upload", "/portal/assets/delete": "assets.delete",
              "/portal/muse/create": "muse.create", "/portal/muse/caption": "muse.create",
              "/portal/muse/voice": "muse.create", "/portal/muse/choose": "muse.create", "/portal/projects/add": "muse.create", "/portal/settings": "settings.manage",
              "/portal/voices/choose": "settings.manage",
              **dict.fromkeys(("/portal/lipsync/voice", "/portal/lipsync/muse", "/portal/lipsync/latentsync",
                               "/portal/lipsync/delete", "/portal/lipsync/choose"), "settings.manage"),
              "/portal/account/password": None}


class Forbidden(Exception):
    """Đã đăng nhập nhưng không có quyền."""


def matrix(db):
    """Quyền hiện tại của vai trò người dùng."""
    row = db.one("select value from kv where key='perms_user'")
    saved = json.loads(row["value"]) if row else {}
    return {key: saved.get(key, default) if editable else default
            for key, (_, _, _, default, editable) in PERMS.items()}


def save_matrix(db, enabled):
    """enabled: các mã được bật. Quyền khóa cứng bị bỏ qua. Trả về danh sách thay đổi."""
    before = matrix(db)
    after = {key: key in enabled for key, spec in PERMS.items() if spec[4]}
    db.run("insert or replace into kv(key,value) values('perms_user',?)", json.dumps(after))
    return [("bật " if on else "tắt ") + PERMS[key][1] for key, on in after.items() if on != before[key]]


class Access:
    """Quyền của một người trong một yêu cầu."""

    def __init__(self, db, user=None):
        self.user = user
        self.full = user is None or user["role"] == "admin"
        self.grants = {} if self.full else matrix(db)

    def can(self, perm):
        return self.full or self.grants.get(perm, False)

    def page(self, name):
        needed = PAGE_PERMS.get(name, (ADMIN_ONLY,))
        return not needed or any(self.can(p) for p in needed)

    def owns(self, content):
        return self.full or content["owner_id"] == self.user["id"]

    def sees(self, content):
        return self.owns(content) or self.can("content.view_all")

    def on(self, perm, content):
        """Được dùng quyền này trên nội dung này không."""
        return self.can(perm) and (self.owns(content) if perm in OWN_ONLY else self.sees(content))


def required(path):
    """Quyền cần cho một thao tác ghi. None = ai đăng nhập cũng được."""
    if m := re.fullmatch(r"/portal/video/\d+/(\w+)", path):
        return VIDEO_PERMS.get(m[1], ADMIN_ONLY)
    if re.fullmatch(r"/portal/job/\d+/\w+", path):
        return "schedule.manage"
    if re.fullmatch(r"/portal/project/\d+/\w+", path):
        return "muse.create"
    if path.startswith("/portal/test/"):
        return "settings.manage"
    return POST_PERMS.get(path, ADMIN_ONLY)
