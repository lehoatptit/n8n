"""Khớp miệng bằng LatentSync trên fal.ai (https://fal.ai/models/fal-ai/latentsync).

Nơi khác chỉ dùng submit, check, download: đổi dịch vụ thì chỉ sửa file này.
"""
import urllib.request
from urllib.parse import urlsplit

from .core import ApiError, request, save_video

MODEL = "fal-ai/latentsync"
PRICE_PER_CLIP = 0.20  # đến 40 giây; clip của MUSE dài tối đa 30 giây


def _same_server(cfg, url):
    """Khóa chỉ được gửi tới máy chủ fal đã cấu hình."""
    ours, theirs = urlsplit(cfg.fal_base), urlsplit(url if isinstance(url, str) else "")
    return (ours.scheme, ours.netloc) == (theirs.scheme, theirs.netloc)


def _call(cfg, method, url, **kwargs):
    if not _same_server(cfg, url):
        raise ApiError("fal trả về địa chỉ lạ, không gửi khóa", False)
    return request(method, url, headers={"Authorization": f"Key {cfg.fal_key}"}, redirect=False, **kwargs)


def submit(cfg, video_url, audio_url):
    """Gửi lệnh đúng một lần (bị tính phí). Trả về dict cần lưu lại để hỏi kết quả.

    ApiError có '-> 4xx' là bị từ chối rõ ràng; lỗi khác là KHÔNG rõ fal đã nhận chưa, không được tự gửi lại.
    """
    res = _call(cfg, "POST", f"{cfg.fal_base}/{MODEL}", timeout=90,
                json_body={"video_url": video_url, "audio_url": audio_url})
    job = {key: res.get(key) for key in ("request_id", "status_url", "response_url")} if isinstance(res, dict) else {}
    if not job.get("request_id"):
        raise ApiError("fal không trả về mã lệnh", True)
    # Dùng đúng URL fal trả về; tự ghép theo tên model có thể bị 405.
    if not (_same_server(cfg, job["status_url"]) and _same_server(cfg, job["response_url"])):
        raise ApiError(f"fal đã nhận lệnh {str(job['request_id'])[:80]} nhưng trả về địa chỉ lạ", False)
    return job


def check(cfg, job):
    """Hỏi một lần, miễn phí. Trả ('running', ''), ('done', link video) hoặc ('failed', lý do).

    ApiError: chưa hỏi được (mạng, khóa sai...), lệnh có thể vẫn đang chạy.
    """
    state = _call(cfg, "GET", job["status_url"], timeout=30)
    if state.get("status") != "COMPLETED":
        return "running", ""
    if state.get("error"):  # lệnh lỗi hoặc bị hủy cũng là COMPLETED
        return "failed", f"{state.get('error_type') or ''} {state['error']}".strip()[:500]
    try:
        result = _call(cfg, "GET", job["response_url"], timeout=60)
    except ApiError as exc:
        if exc.transient or "-> 401" in str(exc) or "-> 403" in str(exc):
            raise
        return "failed", str(exc)[:500]
    video = result.get("video")
    url = video.get("url") if isinstance(video, dict) else None
    if not isinstance(url, str) or urlsplit(url).scheme not in ("https", urlsplit(cfg.fal_base).scheme):
        return "failed", "fal báo xong nhưng không có video"
    return "done", url


def download(url, target):
    save_video(urllib.request.Request(url), target, "tải video khớp miệng")  # cố ý không kèm khóa
