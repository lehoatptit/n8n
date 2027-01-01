# Đăng bài theo nền tảng (kiểm tra ngày 2027-01-01)

Mục lục: Facebook · Instagram · TikTok · Lỗi thường gặp · Token

`{V}` là phiên bản Graph API (ví dụ trong tài liệu dùng `v27.0`). Đặt thành biến môi trường để nâng một chỗ.

## Facebook Page Reels

Nguồn: https://developers.facebook.com/documentation/video-api/guides/reels-publishing

1. `POST https://graph.facebook.com/{V}/{page-id}/video_reels` với `upload_phase=start` → `video_id`, `upload_url`
2. `POST https://rupload.facebook.com/video-upload/{V}/{video_id}` (dùng đúng `upload_url` trả về). Header `Authorization: OAuth {page_token}` và `file_url` (file lưu công khai), hoặc gửi nhị phân kèm `offset`, `file_size`
3. `POST .../{page-id}/video_reels` với `video_id`, `upload_phase=finish`, `video_state=PUBLISHED|DRAFT|SCHEDULED`, `description`, `title`, `is_ai_generated`

- Hẹn giờ: `scheduled_publish_time` cách hiện tại 10 phút đến 29 ngày
- Giới hạn: 30 bài qua API / Page / 24 giờ trượt
- Quyền: `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`; Page token có task `CREATE_CONTENT`
- Video: MP4, 9:16, khuyến nghị 1080x1920 (tối thiểu 540x960), 24-60 fps, 3-90 giây, H.264/H.265, AAC 48 kHz

## Instagram Reels

Nguồn: https://developers.facebook.com/docs/instagram-platform/content-publishing/

Host là `graph.instagram.com` (Instagram Login) hoặc `graph.facebook.com` (Facebook Login).

1. `POST /{V}/{ig-id}/media` với `media_type=REELS`, `video_url`, `caption`, `is_ai_generated` → `container_id`
2. `GET /{V}/{container_id}?fields=status_code` mỗi phút, tối đa 5 phút: `IN_PROGRESS`, `FINISHED`, `ERROR`, `EXPIRED`, `PUBLISHED`
3. Khi `FINISHED`: `POST /{V}/{ig-id}/media_publish` với `creation_id`

- `video_url` phải truy cập công khai lúc gọi. Thay thế: `upload_type=resumable` rồi tải lên `rupload.facebook.com/ig-api-upload/{container_id}`
- Giới hạn: 100 bài / 24 giờ (cùng trang có chỗ ghi 50). Đọc `GET /{ig-id}/content_publishing_limit` trước khi đăng, đừng ghi cứng
- Không có tham số hẹn giờ và container hết hạn sau 24 giờ: n8n tự giữ lịch, tạo container ngay trước giờ đăng
- Quyền: `instagram_business_basic` + `instagram_business_content_publish` (Instagram Login), hoặc `instagram_basic` + `instagram_content_publish` + `pages_read_engagement` (Facebook Login)

## TikTok Content Posting

Nguồn: https://developers.tiktok.com/doc/content-posting-api-reference-direct-post và https://developers.tiktok.com/doc/content-sharing-guidelines

### Direct Post (`video.publish`)

1. `POST https://open.tiktokapis.com/v2/post/publish/creator_info/query/` → nickname, `privacy_level_options`, thời lượng tối đa
2. `POST https://open.tiktokapis.com/v2/post/publish/video/init/`

```json
{
  "post_info": {
    "title": "caption #hashtag",
    "privacy_level": "<giá trị người dùng chọn>",
    "disable_comment": true,
    "disable_duet": true,
    "disable_stitch": true,
    "brand_content_toggle": false,
    "brand_organic_toggle": false,
    "is_aigc": true
  },
  "source_info": { "source": "PULL_FROM_URL", "video_url": "https://media.example.com/v.mp4" }
}
```

3. `POST https://open.tiktokapis.com/v2/post/publish/status/fetch/` với `publish_id` đến khi xong hoặc thất bại

- `PULL_FROM_URL` cần xác minh domain/tiền tố URL trong cổng developer. `FILE_UPLOAD` cần `video_size`, `chunk_size`, `total_chunk_count`; `upload_url` sống 1 giờ
- Giới hạn: 6 lần init / phút / token; thường khoảng 15 bài / ngày / creator, tính chung mọi app
- Chưa audit: chỉ `SELF_ONLY`, tối đa 5 người đăng / 24 giờ, tài khoản phải đang để riêng tư

### Yêu cầu UX khi làm màn hình đăng

Hiện nickname lấy từ creator_info; dropdown quyền riêng tư không có giá trị mặc định; Comment/Duet/Stitch mặc định không chọn; công tắc nội dung thương mại mặc định tắt; hiện dòng đồng ý Music Usage Confirmation; chỉ gửi video sau khi người dùng đồng ý; không chèn watermark quảng cáo của app.

Vì thế giá trị `privacy_level` và các công tắc phải được lưu từ bước duyệt của người, không để workflow tự điền.

### Đẩy vào hộp nháp (`video.upload`)

`POST https://open.tiktokapis.com/v2/post/publish/inbox/video/init/` với `source_info`. Người dùng nhận thông báo trong app và tự hoàn tất bài đăng. Kiểm tra lại điều kiện duyệt scope này trên tài liệu chính thức trước khi cam kết.

## Lỗi thường gặp

| Dấu hiệu | Nguyên nhân | Xử lý |
|---|---|---|
| `unaudited_client_can_only_post_to_private_accounts` | App chưa audit | Dùng hộp nháp, dịch vụ đã audit, hoặc xin audit |
| `url_ownership_unverified` | Domain chưa xác minh | Xác minh domain hoặc dùng `FILE_UPLOAD` |
| `spam_risk_too_many_posts` | Vượt hạn mức ngày của creator | Dời job sang hôm sau |
| `reached_active_user_cap` | App hết hạn mức người dùng ngày | Dời job, xem lại hạn mức audit |
| `privacy_level_option_mismatch` | Giá trị không nằm trong creator_info | Gọi lại creator_info, hỏi lại người dùng |
| Instagram `ERROR` / `EXPIRED` | Video sai chuẩn, URL không công khai, quá 24 giờ | Chạy `check_video.py`, thử tải URL, tạo container mới |
| Facebook từ chối `file_url` | URL bị robots.txt chặn hoặc là fbcdn | Dùng storage của mình |

Phân loại để retry: lỗi tạm (429, 5xx, timeout) thì backoff tăng dần; lỗi nội dung/quyền thì chuyển `failed` và báo người.

## Token

Kiểm tra thời hạn hiện hành trong tài liệu trước khi cấu hình. Thông thường access token TikTok sống khoảng 24 giờ (làm mới bằng refresh token), token người dùng Meta dài hạn khoảng 60 ngày. Có workflow làm mới định kỳ và cảnh báo trước khi hết hạn. Meta cần App Review để dùng quyền đăng bài cho tài khoản ngoài nhóm phát triển app.
