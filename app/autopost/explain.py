"""Dịch lỗi của máy thành câu người vận hành hiểu được. Phản hồi gốc luôn được giữ lại để sao chép."""
import json
import re
from dataclasses import dataclass

NAMES = {"facebook": "Facebook", "instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube"}
HOSTS = [("anthropic", "ai", "Claude"), ("elevenlabs", "tts", "ElevenLabs"), ("api.meta.ai", "muse", "MUSE"),
         ("fal.run", "fal", "fal.ai"), ("api.fal.ai", "fal", "fal.ai"),
         ("facebook", "facebook", "Facebook"), ("tiktok", "tiktok", "TikTok"), ("google", "youtube", "YouTube"),
         ("telegram", "telegram", "Telegram")]
CALL = re.compile(r"(?:GET|POST|PUT|DELETE|tải video MUSE|tải video khớp miệng)(?: (\S+))? -> (\w+):? ?(.*)", re.S)
UNKNOWN_RESULT = re.compile(r"không xác định được kết quả|xử lý quá 1 giờ")


@dataclass
class Fault:
    title: str
    text: str
    code: str = ""     # mã ngắn để hiện trong danh sách, ví dụ "Lỗi 403"
    raw: str = ""      # phản hồi gốc; rỗng nếu text đã là toàn bộ nội dung
    section: str = ""  # mục Cấu hình cần mở để sửa


def original(detail):
    """Rút câu chính trong JSON lỗi, ví dụ '190 OAuthException: Error validating access token'."""
    try:
        data = json.loads(detail)
        node = data.get("debug_info") or data.get("error") or data.get("detail") or data
        if isinstance(node, str):
            return node, ""
        code = str(node.get("code") or node.get("status") or "")
        head = " ".join(x for x in (code, str(node.get("type") or "")) if x)
        text = str(node.get("message") or node.get("error_description") or "")
        return (f"{head}: {text}" if head and text else text or head or detail), code
    except (ValueError, AttributeError):
        return detail, ""


def explain(error, platform=""):
    """error: chuỗi lỗi đã lưu. platform: nền tảng của bài đăng, rỗng nếu là lỗi sản xuất."""
    error = (error or "").strip()
    name = NAMES.get(platform, "")
    subject = f"{name} chưa nhận được video" if name else "Chưa làm xong video"
    found = CALL.search(error)
    if not found:
        if name and UNKNOWN_RESULT.search(error):
            return Fault(f"Chưa rõ {name} đã đăng chưa", f"Mở {name} xem bài đã lên chưa, rồi chọn bên dưới. "
                         "Đăng lại khi bài đã lên sẽ thành hai bài.", "Cần kiểm tra", error)
        if error.startswith("Bị từ chối"):
            return Fault("Video bị từ chối", error)
        if re.match(r"(ffmpeg|ffprobe) lỗi", error):
            return Fault("Không dựng được video", "Phần dựng video gặp lỗi. Thử lại một lần; nếu vẫn lỗi, kiểm tra "
                         "tệp trong Ảnh nền.", "Lỗi dựng", error)
        if "No such file" in error or "FileNotFoundError" in error:
            return Fault("Không còn file video", "File video không còn trên máy chủ. Hãy dựng lại hoặc tải lên lại.",
                         "Mất file", error)
        if re.match(r"\w+(Error|Exception): ", error):
            return Fault(subject, "Có lỗi ngoài dự kiến. Thử lại; nếu vẫn lỗi, gửi phản hồi gốc cho người hỗ trợ.",
                         "Lỗi", error)
        return Fault(subject, error[:1].upper() + error[1:], "Lỗi")
    host, code, detail = found[1] or ("queue.fal.run" if "khớp miệng" in error else "api.meta.ai"), found[2], found[3].strip()
    section, service = next(((s, n) for key, s, n in HOSTS if key in host), (platform, name or host))
    message, inner = original(detail)
    raw = (f"{code} {message}" if code.isdigit() else error).strip()
    if section != "fal" and ("robots.txt" in detail or "FileUrlProcessingError" in detail):
        return Fault(f"{name or service} không tải được video", f"{service} không tải được file video từ máy chủ của bạn "
                     "(lỗi 403). Ứng dụng nay gửi thẳng file, bấm Đăng lại là được.", "Lỗi 403", raw)
    if not code.isdigit():
        return Fault(subject, f"Không kết nối được {service}. Thường chỉ là tạm thời, hãy thử lại sau vài phút.",
                     "Mất kết nối", raw)
    label = f"Lỗi {code}"
    if code == "401" or inner == "190":
        return Fault(subject, f"{service} không nhận khóa đang dùng: khóa sai hoặc đã hết hạn. Nhập khóa mới trong Cấu hình "
                     "rồi thử lại.", label, raw, section)
    if "credit balance" in detail or "quota_exceeded" in detail or code == "402":
        return Fault(subject, f"Tài khoản {service} đã hết tiền hoặc hết lượt. Nạp thêm rồi thử lại.", label, raw)
    if code == "429" or inner in ("4", "17", "32", "613"):
        return Fault(subject, f"{service} đang giới hạn số lần gọi. Đợi khoảng một giờ rồi thử lại.", label, raw)
    if code == "403" or inner in ("10", "200"):
        return Fault(subject, f"Khóa {service} chưa đủ quyền cho việc này. Cấp thêm quyền rồi nhập lại khóa trong Cấu hình.",
                     label, raw, section)
    if code.startswith("5"):
        return Fault(subject, f"{service} đang gặp sự cố. Hãy thử lại sau ít phút.", label, raw)
    return Fault(subject, f"{service} từ chối yêu cầu (lỗi {code}). Xem phản hồi gốc để biết lý do.", label, raw)
