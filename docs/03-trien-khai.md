# Hướng dẫn triển khai trên VPS Linux

## 0. Chuẩn bị

- VPS Ubuntu, khuyến nghị 2 vCPU, 4 GB RAM, 40 GB đĩa
- Tên miền, bản ghi A trỏ về IP của VPS; mở cổng 80, 443
- Docker Engine và Compose plugin: https://docs.docker.com/engine/install/ubuntu/
- Khóa Claude API, ElevenLabs (kèm voice ID), bot Telegram

Giao diện của Meta, TikTok và n8n thay đổi thường xuyên. Nếu tên nút khác, theo tài liệu chính thức.

## 1. Lấy mã nguồn và cấu hình

```bash
git clone https://github.com/lehoatptit/n8n.git autopost
cd autopost
cp .env.example .env
chmod 600 .env
nano .env
```

Sinh `APP_API_TOKEN` và `N8N_ENCRYPTION_KEY` bằng `openssl rand -hex 32`. Lưu `N8N_ENCRYPTION_KEY` ở nơi khác: mất khóa là mất credential trong n8n.

## 2. Token nền tảng

**Telegram.** Tạo bot với @BotFather, nhắn cho bot một tin, mở `https://api.telegram.org/bot<TOKEN>/getUpdates` để lấy `chat.id`.

**Facebook và Instagram.**
1. Chuyển Instagram sang Business hoặc Creator, liên kết với Facebook Page.
2. Tạo app tại developers.facebook.com, bạn là quản trị viên.
3. Xin các quyền: `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `instagram_basic`, `instagram_content_publish`.
4. Lấy user token dài hạn, gọi `GET /me/accounts` để lấy `FB_PAGE_ID` và Page token (`FB_PAGE_TOKEN`).
5. Gọi `GET /{FB_PAGE_ID}?fields=instagram_business_account` để lấy `IG_USER_ID`.

**TikTok.**
1. Tạo app tại developers.tiktok.com, thêm Login Kit và Content Posting API, xin scope `video.upload`.
2. Mở trang ủy quyền `https://www.tiktok.com/v2/auth/authorize/?client_key=...&scope=video.upload&response_type=code&redirect_uri=...&state=...`
3. Đổi `code` lấy token bằng `POST https://open.tiktokapis.com/v2/oauth/token/` với `grant_type=authorization_code`.
4. Điền `refresh_token` vào `TIKTOK_REFRESH_TOKEN`. Ứng dụng tự làm mới và lưu token mới.

Bước 2-3 chưa được kiểm chứng trong dự án này; đối chiếu tài liệu TikTok. Để trống nền tảng nào thì hệ thống bỏ qua nền tảng đó.

Các giá trị ở mục này (trừ khóa Claude) có thể nhập trên web tại `/setup` sau khi khởi động; giá trị lưu trên web ghi đè `.env` và có hiệu lực ngay. Chỉ nhập qua HTTPS hoặc đường hầm SSH.

## 3. Khởi động

```bash
docker compose up -d --build
curl https://TEN-MIEN/health
```

Kết quả mong đợi: `{"ok": true}`.

Chép ảnh hoặc clip nền (bạn có quyền sử dụng):

```bash
docker compose exec app mkdir -p /data/assets /data/inbox
docker compose cp ./hinh-nen/. app:/data/assets/
```

## 4. Cấu hình n8n

Giao diện n8n không mở ra internet. Từ máy bạn:

```bash
ssh -L 5678:127.0.0.1:5678 user@IP-VPS
```

Mở http://localhost:5678, tạo tài khoản chủ. Import workflow:

```bash
docker compose exec n8n n8n import:workflow --separate --input=/workflows
```

Tạo hai credential loại **Header Auth**:

| Tên | Header | Giá trị |
|---|---|---|
| `Autopost API` | `Authorization` | `Bearer <APP_API_TOKEN>` |
| `Anthropic` | `x-api-key` | khóa Claude API |

Mở từng workflow, chọn lại credential ở mỗi node HTTP, chạy thử, rồi **Publish**. Kiểm tra W1 và W2 đặt Error Workflow là W0.

## 5. Chạy thử lần đầu

1. Mở `https://TEN-MIEN/review` (user `admin`), thêm một ý tưởng.
2. Chạy W1 bằng tay. Chờ tin Telegram.
3. Xem video, chỉ chọn **một** nền tảng, duyệt để đăng ngay.
4. Kiểm tra bài trên nền tảng, rồi mới bật nền tảng tiếp theo.

Đăng video đã dựng sẵn:

```bash
docker compose cp video.mp4 app:/data/inbox/
docker compose exec app python -c "from autopost.core import Config;from autopost.service import Service;Service(Config()).import_video('video.mp4','Caption #hashtag')"
```

## 6. Vận hành

Trang tổng quan: `https://TEN-MIEN/review/overview` (tự làm mới mỗi phút): tình trạng hệ thống, việc cần xử lý, bài sắp đăng và đã đăng.

```bash
docker compose logs -f app
docker compose stop app
docker compose cp app:/data ./backup-app
docker compose start app
```

Sao lưu định kỳ dữ liệu ứng dụng, volume `n8n_data` và file `.env`. Bản sao lưu chứa token, cất nơi an toàn. Video trong `/data/media` không tự xóa: theo dõi dung lượng.

Cập nhật:

```bash
git pull
docker compose up -d --build
```

## 7. Sự cố

| Hiện tượng | Kiểm tra |
|---|---|
| Không có HTTPS | DNS, cổng 80/443, `docker compose logs caddy` |
| W1 báo 401 | Credential `Autopost API` hoặc `Anthropic` |
| Video lỗi khi dựng | `ELEVENLABS_API_KEY`, `TTS_VOICE_ID`, log của app |
| Instagram `ERROR` | URL `/media/...` tải được từ ngoài không |
| Job `needs_check` | Xem trên trang, rồi bấm "Đã thấy" hoặc "đăng lại" |
