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

Các giá trị ở mục này có thể nhập trên web tại `/portal/settings` sau khi khởi động; giá trị lưu trên web ghi đè `.env` và có hiệu lực ngay. Chỉ nhập qua HTTPS hoặc đường hầm SSH.

## 3. Khởi động

```bash
docker compose up -d --build
curl https://TEN-MIEN/health
```

Kết quả mong đợi: `{"ok": true}`.

### Nếu máy chủ đã có nginx giữ cổng 80/443

Thêm dòng này vào `.env`. Nó tắt caddy và mở ứng dụng ở `127.0.0.1:8010`; mọi lệnh `docker compose` sau đó tự áp dụng:

```
COMPOSE_FILE=docker-compose.yml:deploy/compose.nginx.yml
```

Nếu đang dùng `docker-compose.override.yml` tự viết cho việc này thì giữ nguyên, không cần dòng trên.

Cấu hình nginx, rồi xin chứng chỉ HTTPS (đổi `TEN-MIEN`):

```bash
docker compose up -d --build
sudo cp deploy/nginx.conf.example /etc/nginx/conf.d/autopost.conf
sudo sed -i 's/video.example.com/TEN-MIEN/' /etc/nginx/conf.d/autopost.conf
sudo nginx -t && sudo systemctl reload nginx
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d TEN-MIEN --redirect
curl https://TEN-MIEN/health
```

Chép đè file nginx sẽ mất phần HTTPS mà certbot đã thêm; khi đó chạy lại lệnh certbot. Thiếu `client_max_body_size` thì tải video lên sẽ lỗi 413.

## 4. Cấu hình n8n (một lần)

n8n chỉ hẹn giờ viết kịch bản và lấy video MUSE; lịch đăng bài do ứng dụng tự chạy. Nạp credential và workflow bằng một lệnh:

```bash
sh deploy/n8n-setup.sh
```

Giao diện n8n không mở ra internet. Từ máy bạn:

```bash
ssh -L 5678:127.0.0.1:5678 user@IP-VPS
```

Mở http://localhost:5678, tạo tài khoản chủ nếu chưa có, mở **Autopost - Hẹn giờ** và bấm **Publish**.

Nâng cấp từ bản cũ: Unpublish và Archive các workflow `W0`, `W1`, `W2`. Workflow gộp cũ được ghi đè.

## 5. Chạy thử lần đầu

Mở `https://TEN-MIEN/portal` và đăng nhập (user `admin`, mật khẩu `REVIEW_PASSWORD`). Khi chưa có HTTPS, dùng đường hầm SSH, đừng nhập khóa qua HTTP.

1. **Cấu hình:** nhập khóa Claude, ElevenLabs, Telegram, một nền tảng; lưu; bấm "Kiểm tra kết nối".
2. **Ảnh nền:** tải lên ảnh hoặc clip bạn có quyền sử dụng.
3. **Ý tưởng:** thêm một ý tưởng, bấm "Viết & dựng ngay".
4. **Video:** xem, chỉ chọn **một** nền tảng, duyệt.
5. Kiểm tra bài trên nền tảng, rồi mới bật nền tảng tiếp theo.

Video đã dựng sẵn: tải lên ở trang **Video**.

## 6. Vận hành

Trang **Tổng quan** cho biết còn thiếu gì, việc cần xử lý, bài sắp đăng. Trang **Nhật ký** cho biết n8n gọi lần cuối lúc nào.

```bash
docker compose logs -f app
docker compose stop app
docker compose cp app:/data ./backup-app
docker compose start app
```

Sao lưu định kỳ dữ liệu ứng dụng, volume `n8n_data` và file `.env`. Bản sao lưu chứa token, cất nơi an toàn. Video trong `/data/media` không tự xóa sau khi đăng: theo dõi dung lượng.

Cập nhật:

```bash
git pull
docker compose up -d --build
```

## 7. Sự cố

| Hiện tượng | Kiểm tra |
|---|---|
| Không có HTTPS | DNS, cổng 80/443, log caddy hoặc certbot |
| n8n báo "invalid credential" hoặc 401 | Chạy lại `sh deploy/n8n-setup.sh` |
| Không tự viết kịch bản | Khóa Claude, công tắc "Tự viết kịch bản", hạn mức ngày, workflow đã Publish |
| Video lỗi khi dựng | Khóa ElevenLabs, voice ID, trang Nhật ký |
| Instagram `ERROR` | URL `/media/...` tải được từ ngoài không |
| Bài "Cần kiểm tra" | Xem trên nền tảng, rồi bấm "Đã thấy trên trang" hoặc "Đăng lại" |
