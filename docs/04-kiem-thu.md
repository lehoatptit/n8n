# Báo cáo kiểm thử (2027-01-01)

Môi trường: Windows 11, Python 3.11, FFmpeg 8.0. Nền tảng ngoài được giả lập bằng máy chủ HTTP cục bộ.

Lệnh chạy:

```bash
python -m unittest discover -s tests -v
```

Kết quả: **25/25 đạt**. Các vai BA, kiến trúc sư, dev và tester đều do cùng một trợ lý AI thực hiện, nên đây không phải kiểm thử độc lập.

## Phạm vi đã kiểm

| Nhóm | Nội dung |
|---|---|
| Luồng chính | Ý tưởng → dựng video thật → duyệt qua HTTP → đăng 3 nền tảng (AC01, AC02, AC09) |
| Chống đăng trùng | Duyệt hai lần, mất phản hồi, chết giữa chừng, khóa job, chạy song song (AC03, AC05, BR02, BR03) |
| Lỗi | 429/503, 400, tải lên đứt, mất file, TTS lỗi (AC06, AC07) |
| Quy tắc | Lịch, hạn mức, caption, chuẩn video, trần kịch bản, phản hồi AI sai (AC04, AC08, BR01, BR04, BR05, BR11, BR12) |
| Bảo mật | Thiếu hoặc sai xác thực, CSRF, path traversal, XSS, dữ liệu sai |

## Lỗi tìm thấy khi kiểm thử

| Lỗi | Xử lý |
|---|---|
| Phụ đề có ô vuông ở cuối mỗi dòng (phát hiện khi xem khung hình) | Vẽ từng dòng riêng; đã xem lại khung hình |

## CHƯA kiểm thử

Phải làm trên VPS trước khi coi là chạy thật:

| Việc | Cách kiểm | Đạt khi |
|---|---|---|
| Docker build và compose | `docker compose up -d --build` | Ba dịch vụ chạy, `/health` trả ok |
| Import workflow vào n8n 3.7.9 | Lệnh import, chạy tay W0, W1, W2 | Không node nào báo lỗi |
| Claude API thật | Chạy W1 | Nội dung sang `rendering` |
| Giọng đọc tiếng Việt | Nghe video | Phát âm chấp nhận được |
| Facebook, Instagram, TikTok thật | Đăng từng nền tảng một | Bài xuất hiện đúng |
| Telegram | Tạo một video | Nhận được link |
| Quyền Meta khi chưa App Review | Đăng thử rồi xem bằng tài khoản khác | Người ngoài nhìn thấy bài |

Bản giả lập được viết theo tài liệu API, nên không phát hiện được chỗ tài liệu sai hoặc mình hiểu sai. Riêng việc đối soát trạng thái Facebook (`publishing_phase`, `uploading_phase`) chưa đối chiếu với tài liệu, cần kiểm kỹ.

## Hạn chế đã biết

- Job chuyển `needs_check` có thể thực ra đã đăng; người dùng phải xem trước khi bấm đăng lại.
- Nếu ứng dụng chết đúng lúc nhập video từ inbox, bản ghi kẹt ở `rendering_import`.
- Dựng video tuần tự; không tự dọn video cũ.
