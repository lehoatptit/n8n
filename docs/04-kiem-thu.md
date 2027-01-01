# Báo cáo kiểm thử (2027-01-01)

Môi trường: Windows 11, Python 3.11, FFmpeg 8.0. Nền tảng ngoài được giả lập bằng máy chủ HTTP cục bộ.

Lệnh chạy:

```bash
python -m unittest discover -s tests -v
```

Kết quả: **60/60 đạt**. Các vai BA, kiến trúc sư, dev và tester đều do cùng một trợ lý AI thực hiện, nên đây không phải kiểm thử độc lập.

## Phạm vi đã kiểm

| Nhóm | Nội dung |
|---|---|
| Luồng chính | Thêm ý tưởng → AI viết (giả lập) → dựng video thật → duyệt → đăng 3 nền tảng |
| Portal | Mọi trang, thêm/sửa/xóa, sửa lời đọc, lên lịch, đổi giờ, hủy, khôi phục, đưa về chờ duyệt, tải video và ảnh nền, cấu hình, kiểm tra kết nối (BR14-BR22) |
| Chống đăng trùng | Duyệt hai lần, bấm đồng thời, mất phản hồi, chết giữa chừng, khóa bài |
| Lỗi | AI 429/401, giọng đọc lỗi, API 4xx/5xx, file hỏng |
| Bảo mật | Thiếu hoặc sai xác thực, CSRF (POST và PUT), path traversal, XSS, khóa bí mật không hiển thị lại |
| Đăng nhập | Sai thông tin, khóa sau 10 lần sai, đăng xuất, hết hạn, đổi mật khẩu, cookie giả, chuyển hướng ra ngoài |
| Nối luồng | Trạng thái thực đến "Đã đăng", thêm nền tảng, khôi phục, sửa caption, xác nhận nháp, mọi liên kết và nút trỏ đúng đường dẫn |
| Trình duyệt | Thêm ý tưởng, dựng, phát video, duyệt, hủy có hộp xác nhận, đăng nhập, cỡ điện thoại 375px (dịch vụ giả lập) |

## Lỗi tìm thấy khi kiểm thử

| Lỗi | Xử lý |
|---|---|
| Phụ đề có ô vuông ở cuối mỗi dòng (phát hiện khi xem khung hình) | Vẽ từng dòng riêng; đã xem lại khung hình |
| Lời đọc quá ngắn tạo video dưới 3 giây, bị loại | Tự kéo dài cảnh tối thiểu |
| File rác đặt đuôi .png được nhận làm ảnh nền | Giải mã thử một khung hình |
| Tải video hỏng để lại bản ghi lỗi | Xóa bản ghi, ghi nhật ký |
| "Thử lại" video tải sẵn đổi trạng thái rồi mới báo lỗi | Kiểm tra trước khi đổi |
| AI lỗi tạm thời vẫn trừ vào trần kịch bản ngày | Hoàn lại lượt |
| Trang tự tải lại làm ngắt video đang xem | Không tải lại khi video đang phát |

## CHƯA kiểm thử

Phải làm trên VPS trước khi coi là chạy thật:

| Việc | Cách kiểm | Đạt khi |
|---|---|---|
| Docker build và compose | `docker compose up -d --build` | Ba dịch vụ chạy, `/health` trả ok |
| `deploy/n8n-setup.sh` trên n8n 3.7.9 | Chạy script, Publish, chạy tay | Không node nào báo lỗi |
| Tải video lớn qua nginx | Tải file trên 10 MB | Không lỗi 413 |
| Claude API thật | Bấm "Viết & dựng ngay" | Video chờ duyệt |
| Giọng đọc tiếng Việt | Nghe video | Phát âm chấp nhận được |
| Facebook, Instagram, TikTok thật | Đăng từng nền tảng một | Bài xuất hiện đúng |
| Telegram | Tạo một video | Nhận được link |
| Quyền Meta khi chưa App Review | Đăng thử rồi xem bằng tài khoản khác | Người ngoài nhìn thấy bài |

Bản giả lập được viết theo tài liệu API, nên không phát hiện được chỗ tài liệu sai hoặc mình hiểu sai. Riêng việc đối soát trạng thái Facebook (`publishing_phase`, `uploading_phase`) chưa đối chiếu với tài liệu, cần kiểm kỹ.

## Hạn chế đã biết

- Job chuyển `needs_check` có thể thực ra đã đăng; người dùng phải xem trước khi bấm đăng lại.
- Nếu ứng dụng chết đúng lúc nhập video từ inbox, bản ghi kẹt ở `rendering_import`.
- Dựng video tuần tự; không tự dọn video cũ.
