"""Đăng YouTube Shorts bằng tải lên nối tiếp được (resumable upload).

Video xuất hiện khi byte cuối cùng tới nơi. Mất phản hồi thì hỏi lại đúng phiên
tải đó, nên không bao giờ tạo ra hai video.
"""
import json
import urllib.error
import urllib.request

from .core import ApiError, now, request


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _call(method, url, headers, data):
    """Trả (mã, header, nội dung); 308 là 'chưa xong', không phải lỗi."""
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=600) as res:
            return res.status, res.headers, res.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 308:
            return 308, exc.headers, b""
        detail = exc.read()[:300].decode("utf-8", "replace")
        raise ApiError(f"YouTube -> {exc.code}: {detail}", exc.code == 429 or exc.code >= 500) from None
    except Exception as exc:
        raise ApiError(f"YouTube -> {type(exc).__name__}", True) from None


def token(ctx):
    db, cfg = ctx.db, ctx.cfg
    saved = {r["key"]: r["value"] for r in db.all("select * from kv where key like 'youtube_%'")}
    if (saved.get("youtube_seed") == cfg.youtube_refresh and saved.get("youtube_access")
            and float(saved.get("youtube_expires", 0)) > now() + 300):
        return saved["youtube_access"]
    res = request("POST", cfg.google_token_url, form={
        "client_id": cfg.youtube_id, "client_secret": cfg.youtube_secret,
        "grant_type": "refresh_token", "refresh_token": cfg.youtube_refresh})
    if "access_token" not in res:
        raise ApiError("YouTube từ chối làm mới token", False)
    values = {"youtube_access": res["access_token"], "youtube_seed": cfg.youtube_refresh,
              "youtube_expires": str(now() + float(res.get("expires_in", 3600)))}
    with db.tx() as c:
        c.executemany("insert or replace into kv(key,value) values(?,?)", values.items())
    return res["access_token"]


def metadata(cfg, job, content):
    text = job["caption"].replace("<", "‹").replace(">", "›").strip()
    title = text.splitlines()[0][:100]
    while len(text.encode()) > 5000:
        text = text[:-100]
    return {"snippet": {"title": title, "description": text},
            "status": {"privacyStatus": cfg.youtube_privacy, "selfDeclaredMadeForKids": cfg.youtube_kids == "yes",
                       "containsSyntheticMedia": bool(content["ai_generated"])}}


def _finished(cfg, body):
    res = json.loads(body)
    video_id, state = res["id"], res.get("status", {})
    if state.get("uploadStatus") in ("failed", "rejected"):
        reason = state.get("failureReason") or state.get("rejectionReason")
        return {"status": "failed", "post_id": video_id, "error": f"YouTube không nhận video: {reason}"}
    if state.get("privacyStatus", cfg.youtube_privacy) != cfg.youtube_privacy:
        return {"status": "needs_check", "post_id": video_id,
                "error": f"YouTube đang để video ở chế độ {state['privacyStatus']}. Mở YouTube Studio kiểm tra "
                         "(dự án API chưa được Google xét duyệt có thể bị giữ riêng tư)"}
    return {"status": "published", "post_id": video_id}


def publish(ctx, job, content):
    cfg = ctx.cfg
    video = (cfg.data / "media" / content["video"]).read_bytes()
    size, session, start = len(video), job["platform_ref"], 0
    auth = {"Authorization": f"Bearer {token(ctx)}"}
    if session:
        try:
            code, headers, body = _call("PUT", session, {**auth, "Content-Range": f"bytes */{size}"}, b"")
        except ApiError as exc:
            if "-> 404" not in str(exc):
                raise
            if job["publish_sent"]:
                return {"status": "needs_check", "error": "phiên tải YouTube đã hết hạn, kiểm tra trên kênh"}
            return {"status": "queued", "platform_ref": None, "error": "phiên tải hết hạn, tạo phiên mới"}
        if code in (200, 201):
            return _finished(cfg, body)
        received = headers.get("Range", "")
        start = int(received.rsplit("-", 1)[1]) + 1 if received else 0
    else:
        code, headers, _ = _call(
            "POST", f"{cfg.youtube_base}/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
            {**auth, "Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Length": str(size),
             "X-Upload-Content-Type": "video/mp4"}, json.dumps(metadata(cfg, job, content)).encode())
        session = headers.get("Location", "")
        # Địa chỉ phiên nhận token: chỉ tin đúng máy chủ đã gọi.
        if not session.startswith(cfg.youtube_base + "/"):
            raise ApiError("YouTube không trả về phiên tải hợp lệ", True)
        ctx.db.update("job", job["id"], platform_ref=session)
        job["platform_ref"] = session
    ctx.db.update("job", job["id"], publish_sent=1)
    job["publish_sent"] = 1
    chunk = {**auth, "Content-Type": "video/mp4"}
    if start:
        chunk["Content-Range"] = f"bytes {start}-{size - 1}/{size}"
    code, _, body = _call("PUT", session, chunk, video[start:])
    if code in (200, 201):
        return _finished(cfg, body)
    return {"status": "working"}
