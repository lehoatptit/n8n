"""Tạo video bằng Meta Muse Video (https://dev.meta.ai/docs/muse-video). Tính tiền theo giây."""
import urllib.error
import urllib.request

from .core import ApiError, request

MODEL = "muse-video-2.0"
PRICE_PER_SECOND = 0.08
MIN_SECONDS, MAX_SECONDS = 4, 30


def _auth(cfg):
    return {"Authorization": f"Bearer {cfg.muse_key}"}


def create(cfg, prompt, seconds):
    """Gửi lệnh tạo (bị tính phí). Trả về mã video."""
    res = request("POST", f"{cfg.muse_base}/v1/videos", headers=_auth(cfg), timeout=90, json_body={
        "model": MODEL, "prompt": prompt, "duration": seconds, "ratio": "9:16", "resolution": "720p"})
    video_id = res.get("id")
    if not isinstance(video_id, str) or not video_id.replace("_", "").replace("-", "").isalnum():
        raise ApiError("MUSE không trả về mã video", True)
    return video_id


def status(cfg, video_id):
    return request("GET", f"{cfg.muse_base}/v1/videos/{video_id}", headers=_auth(cfg), timeout=30)


def download(cfg, video_id, target):
    req = urllib.request.Request(f"{cfg.muse_base}/v1/videos/{video_id}/content")
    # Không mang API key theo nếu máy chủ chuyển hướng sang nơi khác.
    req.add_unredirected_header("Authorization", f"Bearer {cfg.muse_key}")
    try:
        with urllib.request.urlopen(req, timeout=300) as res, open(target, "wb") as out:
            while chunk := res.read(1 << 20):
                out.write(chunk)
                if out.tell() > 300_000_000:
                    raise ApiError("video MUSE lớn bất thường", False)
    except urllib.error.HTTPError as exc:
        raise ApiError(f"tải video MUSE -> {exc.code}", exc.code == 429 or exc.code >= 500) from None
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError(f"tải video MUSE -> {type(exc).__name__}", True) from None
