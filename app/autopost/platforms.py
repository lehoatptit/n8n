"""Mỗi hàm thực hiện MỘT bước của job và trả về các trường cần cập nhật.

Không hàm nào gửi lại lệnh đăng khi publish_sent đã bật.
"""
from . import youtube
from .core import ApiError, now, request

UNKNOWN = {"status": "needs_check", "error": "không xác định được kết quả đăng, hãy kiểm tra trên trang"}


def graph(ctx, method, path, **kwargs):
    cfg = ctx.cfg
    headers = kwargs.pop("headers", {"Authorization": f"Bearer {cfg.fb_token}"})
    return request(method, f"{cfg.graph}/{cfg.graph_version}/{path}", headers=headers, **kwargs)


def mark_sent(ctx, job):
    ctx.db.update("job", job["id"], publish_sent=1)
    job["publish_sent"] = 1


def send(ctx, job, call):
    """Chạy lệnh đăng không thể đảo ngược."""
    mark_sent(ctx, job)
    try:
        return call()
    except ApiError as exc:
        if not exc.transient:  # bị từ chối rõ ràng: chắc chắn chưa đăng
            ctx.db.update("job", job["id"], publish_sent=0)
        raise


def video_url(ctx, content):
    return f"{ctx.cfg.public_url}/media/{content['video']}"


def instagram(ctx, job, content):
    ref = job["platform_ref"]
    if not ref:
        res = graph(ctx, "POST", f"{ctx.cfg.ig_user_id}/media", form={
            "media_type": "REELS", "video_url": video_url(ctx, content), "caption": job["caption"],
            "is_ai_generated": "true" if content["ai_generated"] else "false"})
        return {"status": "working", "platform_ref": res["id"]}
    state = graph(ctx, "GET", f"{ref}?fields=status_code").get("status_code")
    if state == "PUBLISHED":
        return {"status": "published"}
    if job["publish_sent"]:
        return dict(UNKNOWN)
    if state in ("ERROR", "EXPIRED"):
        return {"status": "failed", "error": f"Instagram xử lý video: {state}"}
    if state != "FINISHED":
        return {"status": "working"}
    res = send(ctx, job, lambda: graph(ctx, "POST", f"{ctx.cfg.ig_user_id}/media_publish",
                                       form={"creation_id": ref}))
    return {"status": "published", "post_id": res.get("id")}


def facebook(ctx, job, content):
    ref = job["platform_ref"]
    page = ctx.cfg.fb_page_id
    if job["publish_sent"]:
        status = graph(ctx, "GET", f"{ref}?fields=status").get("status", {})
        if status.get("publishing_phase", {}).get("status") == "complete":
            return {"status": "published", "post_id": ref}
        return dict(UNKNOWN)
    if not ref:
        res = graph(ctx, "POST", f"{page}/video_reels", form={"upload_phase": "start"})
        ctx.db.update("job", job["id"], platform_ref=res["video_id"])
        job["platform_ref"] = ref = res["video_id"]
        # Gửi thẳng file, không đưa URL: Facebook không cần truy cập được máy chủ này.
        path = ctx.cfg.data / "media" / content["video"]
        size = str(path.stat().st_size)
        with path.open("rb") as video:
            request("POST", res["upload_url"], data=video, timeout=600, headers={
                "Authorization": f"OAuth {ctx.cfg.fb_token}", "offset": "0", "file_size": size,
                "Content-Type": "application/octet-stream", "Content-Length": size})
    else:
        # Lần chạy trước dừng giữa chừng: tải lại vào cùng video_id chưa đăng là an toàn.
        status = graph(ctx, "GET", f"{ref}?fields=status").get("status", {})
        if status.get("uploading_phase", {}).get("status") != "complete":
            return {"status": "queued", "platform_ref": None,
                    "error": "tải lên chưa xong, tạo phiên mới"}
    res = send(ctx, job, lambda: graph(ctx, "POST", f"{page}/video_reels", form={
        "upload_phase": "finish", "video_id": ref, "video_state": "PUBLISHED",
        "description": job["caption"],
        "is_ai_generated": "true" if content["ai_generated"] else "false"}))
    if not res.get("success", True):
        return dict(UNKNOWN)
    return {"status": "published", "post_id": ref}


def tiktok_token(ctx):
    db, cfg = ctx.db, ctx.cfg
    saved = {r["key"]: r["value"] for r in db.all("select * from kv where key like 'tiktok_%'")}
    if saved.get("tiktok_access") and float(saved.get("tiktok_expires", 0)) > now() + 300:
        return saved["tiktok_access"]
    # Refresh token đổi sau mỗi lần làm mới. Nếu người dùng đặt token mới trong .env thì dùng token đó.
    if saved.get("tiktok_seed") == cfg.tiktok_refresh:
        refresh = saved.get("tiktok_refresh", cfg.tiktok_refresh)
    else:
        refresh = cfg.tiktok_refresh
    res = request("POST", f"{cfg.tiktok_base}/v2/oauth/token/", form={
        "client_key": cfg.tiktok_key, "client_secret": cfg.tiktok_secret,
        "grant_type": "refresh_token", "refresh_token": refresh})
    if "access_token" not in res:
        raise ApiError(f"TikTok từ chối làm mới token: {res.get('error')}", False)
    values = {"tiktok_access": res["access_token"], "tiktok_refresh": res["refresh_token"],
              "tiktok_expires": str(now() + float(res["expires_in"])), "tiktok_seed": cfg.tiktok_refresh}
    with db.tx() as c:
        c.executemany("insert or replace into kv(key,value) values(?,?)", values.items())
    return res["access_token"]


def tiktok_call(ctx, path, body):
    res = request("POST", f"{ctx.cfg.tiktok_base}{path}", json_body=body,
                  headers={"Authorization": f"Bearer {tiktok_token(ctx)}"})
    code = res.get("error", {}).get("code", "ok")
    if code != "ok":
        raise ApiError(f"TikTok: {code}", code in ("rate_limit_exceeded", "internal_error"))
    return res["data"]


def tiktok(ctx, job, content):
    """Đẩy video vào hộp nháp. Người dùng tự bấm đăng trong app."""
    ref = job["platform_ref"]
    if ref and job["publish_sent"]:
        data = tiktok_call(ctx, "/v2/post/publish/status/fetch/", {"publish_id": ref})
        state = data.get("status")
        if state == "SEND_TO_USER_INBOX":
            return {"status": "inbox"}
        if state == "PUBLISH_COMPLETE":
            return {"status": "published"}
        if state == "FAILED":
            return {"status": "failed", "error": f"TikTok: {data.get('fail_reason')}"}
        return {"status": "working"}
    video = (ctx.cfg.data / "media" / content["video"]).read_bytes()
    size = len(video)
    chunk = 10_000_000
    count = max(1, size // chunk)
    if count == 1:
        chunk = size
    data = tiktok_call(ctx, "/v2/post/publish/inbox/video/init/", {"source_info": {
        "source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": count}})
    ref = data["publish_id"]
    ctx.db.update("job", job["id"], platform_ref=ref)
    job["platform_ref"] = ref
    for i in range(count):
        start = i * chunk
        end = size if i == count - 1 else start + chunk
        if i == count - 1:
            mark_sent(ctx, job)  # đủ dữ liệu thì bản nháp được tạo
        request("PUT", data["upload_url"], data=video[start:end], raw=True, timeout=600, headers={
            "Content-Type": "video/mp4", "Content-Range": f"bytes {start}-{end - 1}/{size}"})
    return {"status": "working"}


ADAPTERS = {"facebook": facebook, "instagram": instagram, "tiktok": tiktok, "youtube": youtube.publish}
