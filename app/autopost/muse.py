"""Tạo video bằng Meta Muse Video (https://dev.meta.ai/docs/muse-video). Tính tiền theo giây."""
import urllib.request

from .core import ApiError, request, save_video

MODEL = "muse-video-2.0"
PRICE_PER_SECOND = 0.08
# Câu mẫu của Meta để giữ nguyên file giọng và khớp miệng theo nó.
COPY_AUDIO = "No music.\nCopy the audio from @Audio1 exactly without any changes."
MIN_SECONDS, MAX_SECONDS = 4, 30



def speaking(prompt, line):
    """Mô tả cảnh kèm yêu cầu nói đúng file giọng gửi theo."""
    return f'{prompt}\nThe character says in Vietnamese: "{line}"\n{COPY_AUDIO}'


def _auth(cfg):
    return {"Authorization": f"Bearer {cfg.muse_key}"}


def create(cfg, prompt, seconds, audio=""):
    """Gửi lệnh tạo (bị tính phí). Trả về mã video. audio: link hoặc data URL của file giọng, gọi là @Audio1 trong prompt."""
    body = {"model": MODEL, "prompt": prompt, "duration": seconds, "ratio": "9:16", "resolution": "720p"}
    if audio:
        body["reference_audios"] = [{"audio_url": audio}]
    res = request("POST", f"{cfg.muse_base}/v1/videos", headers=_auth(cfg), timeout=90, json_body=body)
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
    save_video(req, target, "tải video MUSE")
