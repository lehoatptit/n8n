# Đăng video tự động: n8n + AI → Facebook, Instagram, TikTok

AI viết kịch bản, hệ thống tạo giọng đọc và dựng video dọc, bạn duyệt trên portal quản trị `/portal`, rồi đăng theo lịch. Facebook và Instagram đăng công khai; TikTok vào hộp nháp để bạn bấm đăng.

**Trạng thái:** đã kiểm thử với dịch vụ giả lập. Chưa chạy trên Docker, n8n hay API thật; xem [báo cáo kiểm thử](docs/04-kiem-thu.md).

## Tài liệu

1. [Nghiệp vụ](docs/01-nghiep-vu.md)
2. [Kiến trúc](docs/02-kien-truc.md)
3. [Hướng dẫn triển khai](docs/03-trien-khai.md)
4. [Kiểm thử](docs/04-kiem-thu.md)
5. [Portal quản trị](docs/05-portal.md)
6. [Video MUSE và YouTube](docs/06-muse-youtube.md)
7. [Phân quyền quản trị viên và người dùng](docs/07-phan-quyen.md)
8. [Test case phân quyền](docs/08-test-case-phan-quyen.md)
9. [Đăng ngay và đăng theo lịch](docs/09-dang-ngay-va-len-lich.md)
10. [Test case đăng bài](docs/10-test-case-dang-bai.md)
11. [Test case giao diện mới](docs/11-test-case-giao-dien.md)

## Thư mục

| Đường dẫn | Nội dung |
|---|---|
| `app/` | Dịch vụ Python: portal, trạng thái, gọi AI, dựng video, đăng bài |
| `n8n/` | Một workflow hẹn giờ (`build.py` sinh ra file JSON) |
| `deploy/`, `docker-compose.yml` | Triển khai |
| `tests/` | Kiểm thử |
| `skills/social-video-autopost/` | Skill thiết kế hệ thống loại này (bản tổng quát, dùng PostgreSQL) |
