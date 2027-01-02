# Kiến trúc và đánh giá giải pháp

## 1. Sơ đồ

```mermaid
flowchart LR
  U[Chủ tài khoản] -->|HTTPS| C[Caddy]
  C -->|/portal /media| A
  N[n8n: hẹn giờ] -->|API nội bộ, Bearer| A[autopost<br/>Python + FFmpeg]
  A --> L[Claude API]
  A --> DB[(SQLite)]
  A --> T[ElevenLabs]
  A --> FB[Facebook]
  A --> IG[Instagram]
  A --> TT[TikTok hộp nháp]
  A --> TG[Telegram]
```

## 2. Các lựa chọn đã cân nhắc

| Quyết định | Chọn | Phương án khác | Lý do | Đánh đổi |
|---|---|---|---|---|
| Logic đăng bài | Dịch vụ Python | Toàn bộ bằng node n8n | Chống đăng trùng và xử lý lỗi cần kiểm thử tự động được | Sửa logic phải sửa code |
| Lịch đăng bài | Bộ hẹn giờ trong ứng dụng, n8n dự phòng | Chỉ n8n | Đăng ngay không phải chờ, n8n dừng không lỡ lịch | Hai nguồn gọi, cần khóa chống trùng |
| Vai trò n8n | Chỉ hẹn giờ; ứng dụng gọi AI | Gọi AI trong n8n | Khóa, mô hình, phong cách sửa trên portal và kiểm thử được | Thêm một dịch vụ |
| Database | SQLite | PostgreSQL | Một người dùng, vài video/ngày, một tiến trình ghi; sao lưu là chép file | Không chạy được nhiều bản ứng dụng |
| Hàng đợi | Khóa theo hàng trong DB | Redis queue mode | Tải rất nhỏ | Dựng video tuần tự |
| TikTok | Hộp nháp | Direct Post, dịch vụ trung gian | Công cụ dùng riêng không qua được audit | Còn một bước bấm tay |
| Hình ảnh | Ảnh/clip tự cung cấp | AI tạo clip | Rẻ, kiểm soát được bản quyền | Kém đa dạng |
| Phụ đề | Theo từng cảnh, thời lượng lấy từ file giọng đọc | Speech-to-text | Không cần thêm mô hình | Không chạy chữ theo từng từ |
| Trang duyệt | Trang riêng trong ứng dụng | Nút bấm Telegram, n8n Form | Xem video, sửa caption, chọn giờ một chỗ | Tự bảo vệ bằng mật khẩu |

PostgreSQL là lựa chọn đúng khi có nhiều người dùng hoặc nhiều worker. Lúc đó thay lớp `db.py`.

## 3. Mô hình AI

| Khâu | Mô hình | Ghi chú |
|---|---|---|
| Kịch bản, caption, gắn cờ dữ kiện | `claude-opus-5-6` | Đổi trên trang Cấu hình. `claude-sonnet-5-6` rẻ bằng một nửa |
| Giọng đọc | ElevenLabs `eleven_flash_v2_5` | Nghe thử tiếng Việt trước, đổi bằng `TTS_MODEL` và `TTS_VOICE_ID` |

## 4. Chống đăng trùng

- Khóa duy nhất `(content_id, platform)`.
- Job bị khóa 10 phút khi đang xử lý; ứng dụng chết thì hết khóa, job được xử lý tiếp.
- Mã phía nền tảng (`platform_ref`) được lưu ngay sau khi tạo.
- Cờ `publish_sent` được ghi **trước** lệnh đăng. Đã bật cờ thì chỉ đối soát, không gửi lại.

## 5. Rủi ro

| Rủi ro | Mức | Giảm thiểu |
|---|---|---|
| Nền tảng đổi API | Cao | Phiên bản Graph API cấu hình được; lỗi báo về Telegram |
| Token hết hạn hoặc bị thu hồi | Cao | TikTok tự làm mới; Meta dùng Page token, lỗi thì cảnh báo |
| Meta không cấp quyền khi chưa App Review | Trung bình | Kiểm tra sớm với chính tài khoản là quản trị viên của app |
| AI viết sai dữ kiện | Trung bình | Người duyệt; cờ dữ kiện |
| Một tiến trình, một máy | Thấp | Khởi động lại tự động, sao lưu thư mục dữ liệu |

## 6. Bảo mật

- Chỉ `/portal`, `/media`, `/health` lộ ra internet. `/api` và giao diện n8n chỉ truy cập nội bộ.
- `/portal` dùng trang đăng nhập, phiên cookie và kiểm tra `Origin`. `/api` dùng Bearer token.
- Bí mật nằm trong `.env` (không đưa lên git). Token TikTok đã làm mới lưu trong SQLite, **không mã hóa**: bảo vệ thư mục dữ liệu và bản sao lưu.
- Trang `/portal/settings` ghi vào `DATA_DIR/settings.json` (quyền 600, **không mã hóa**), không hiển thị lại khóa bí mật, không cho đổi mật khẩu hay địa chỉ API. Ai có mật khẩu trang duyệt thì thay được token.
- File trong `/media` công khai cho ai biết tên ngẫu nhiên, vì Instagram cần tải về.
