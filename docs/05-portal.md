# Portal quản trị vận hành: phân tích nghiệp vụ

## 1. Mục tiêu

Người vận hành làm mọi việc hằng ngày tại `/portal`, không cần sửa `.env`, không cần mở n8n hay SSH.

## 2. Màn hình

| Màn hình | Đường dẫn | Việc làm được |
|---|---|---|
| Tổng quan | `/portal` | Việc còn thiếu để chạy, việc cần xử lý, bài sắp đăng, đã đăng |
| Ý tưởng | `/portal/ideas` | Thêm (một hoặc nhiều dòng), sửa, xóa, viết và dựng ngay |
| Video | `/portal/videos` | Lọc theo trạng thái, tải video dựng sẵn lên |
| Chi tiết | `/portal/video/<id>` | Xem, sửa lời đọc, duyệt, lên lịch, từ chối, xử lý lỗi, quản lý bài đăng |
| Lịch đăng | `/portal/schedule` | Đăng ngay, đăng theo lịch, hủy, khôi phục ([chi tiết](09-dang-ngay-va-len-lich.md)) |
| Ảnh nền | `/portal/assets` | Tải lên, xóa ảnh và clip nền |
| Cấu hình | `/portal/settings` | Khóa API, tài khoản, phong cách nội dung, hạn mức, kiểm tra kết nối |
| Giọng đọc | `/portal/voices` (mở được ngay trong Cấu hình) | Nghe thử giọng tiếng Việt, lọc, chọn |
| Video MUSE | `/portal/muse` | Tạo video AI tính phí, xem tiến độ ([chi tiết](06-muse-youtube.md)) |
| Nhật ký | `/portal/logs` | Ai làm gì, lỗi gì, lúc nào |
| Người dùng | `/portal/users` | Tạo, khóa, đổi vai trò, đặt lại mật khẩu |
| Phân quyền | `/portal/permissions` | Ma trận quyền của vai trò Người dùng |
| Tài khoản | `/portal/account` | Đổi mật khẩu của mình |

## 3. Luồng chính

1. **Thiết lập lần đầu:** Tổng quan liệt kê việc còn thiếu → Cấu hình → kiểm tra kết nối → tải ảnh nền.
2. **Sản xuất:** thêm ý tưởng → "Viết & dựng ngay" (hoặc n8n tự chạy) → nhận video chờ duyệt.
3. **Duyệt:** xem video → sửa lời đọc nếu cần (dựng lại) → chọn nền tảng, caption → duyệt và đăng ngay, hoặc duyệt và đăng theo lịch.
4. **Đăng:** đăng ngay hoặc đến giờ tự đăng; TikTok vào hộp nháp.
5. **Xử lý sự cố:** Tổng quan → mở mục lỗi → thử lại, đổi giờ, hủy, hoặc xác nhận đã đăng.

### Trạng thái thực của nội dung

Sau khi duyệt, trạng thái hiển thị suy ra từ các bài đăng, theo thứ tự ưu tiên: **Đăng lỗi** → **Đang đăng** → **Chờ đăng** → **Nháp TikTok** → **Đã đăng** → **Đã hủy**. Tổng quan, danh sách video, huy hiệu trên menu và thanh tiến trình cùng dùng một hàm này.

### Nối luồng

| Từ | Đến | Thao tác |
|---|---|---|
| Đã từ chối | Chờ duyệt | Khôi phục |
| Đã duyệt | thêm bài đăng | Đăng thêm nền tảng chưa có |
| Bài chờ đăng | sửa nội dung | Sửa caption |
| Nháp TikTok | Đã đăng | "Tôi đã đăng trên TikTok" |
| Nền tảng bị gỡ cấu hình | giữ bài chờ | Cấu hình lại thì tự đăng tiếp |

## 4. Quy tắc bổ sung (nối tiếp tài liệu 01)

| Mã | Quy tắc |
|---|---|
| BR14 | Chỉ sửa ý tưởng khi chưa viết hoặc đang lỗi |
| BR15 | Chỉ xóa nội dung chưa có bài đăng nào |
| BR16 | Chỉ sửa lời đọc khi chờ duyệt hoặc lỗi; sửa xong phải dựng lại và duyệt lại |
| BR17 | Chỉ hủy hoặc đổi giờ bài đang chờ và chưa gửi lệnh đăng |
| BR18 | Chỉ đưa nội dung về chờ duyệt khi mọi bài đều đã hủy hoặc thất bại mà chưa gửi lệnh đăng |
| BR19 | Lỗi AI tạm thời: ý tưởng quay lại hàng chờ, không mất |
| BR20 | Tắt "Tự viết kịch bản" thì n8n không tạo nội dung; bấm tay vẫn được |
| BR21 | File tải lên phải là ảnh hoặc video đọc được, tối đa 200 MB |
| BR22 | Thao tác xóa, từ chối, hủy phải xác nhận |
| BR23 | Mỗi nội dung chỉ có một bài đăng trên mỗi nền tảng |
| BR24 | Chỉ sửa caption khi bài đang chờ và chưa gửi gì lên nền tảng |
| BR25 | Bài của nền tảng chưa cấu hình được giữ lại, không tính là lỗi |
| BR26 | Chưa chọn giọng đọc thì không gọi AI viết kịch bản, để khỏi tốn phí vô ích |
| BR27 | Chọn giọng thư viện thì thêm vào tài khoản ElevenLabs trước; thêm không được thì giữ giọng cũ |

## 5. Quyết định kiến trúc

- Việc gọi Claude chuyển từ n8n vào ứng dụng, để khóa, mô hình và phong cách sửa được trên portal và kiểm thử được. n8n giữ vai trò hẹn giờ.
- Ứng dụng gọi API bằng HTTP của thư viện chuẩn (không dùng SDK) để không thêm phụ thuộc, giống các dịch vụ khác trong dự án.
- `/review` và `/setup` chuyển hướng sang `/portal`, tránh hai giao diện song song.
- Đăng nhập bằng trang `/portal/login` (quản trị viên gốc `admin`, mật khẩu `REVIEW_PASSWORD`; tài khoản khác tạo tại `/portal/users`, xem [tài liệu 07](07-phan-quyen.md)). Phiên cookie HttpOnly, hết hạn sau 7 ngày, đăng xuất được, đổi mật khẩu là mất phiên cũ. Sai 10 lần trong 5 phút thì tạm khóa 5 phút (tính riêng từng tên đăng nhập).
