# Portal quản trị vận hành: phân tích nghiệp vụ

## 1. Mục tiêu

Người vận hành làm mọi việc hằng ngày tại `/portal`, không cần sửa `.env`, không cần mở n8n hay SSH.

## 2. Màn hình

| Màn hình | Đường dẫn | Việc làm được |
|---|---|---|
| Tổng quan | `/portal` | Lỗi bằng tiếng Việt kèm nút đăng lại, 5 bước sản xuất có ảnh video, bài sắp đăng, kênh đăng, việc còn thiếu |
| Ý tưởng | `/portal/ideas` | Thêm (một hoặc nhiều dòng), sửa, xóa; viết từng ý hoặc viết tất cả; bật tắt tự viết |
| Video | `/portal/videos` | Lọc theo trạng thái, tìm, tải video dựng sẵn; duyệt hoặc đăng lại ngay trên từng video |
| Cảnh quay | `/portal/clips` | Clip MUSE đã quay và các bản khớp miệng: xem, tìm, tải về, dung lượng, xóa bản khớp miệng không dùng |
| Duyệt nhanh | `/portal/review` | Xem toàn màn hình từng video chờ duyệt, duyệt hoặc từ chối rồi sang video kế (chủ yếu cho điện thoại) |
| Chi tiết | `/portal/video/<id>` | Xem, đổi tên, khớp miệng ([chi tiết](06-muse-youtube.md)), sửa lời đọc, duyệt, lên lịch, từ chối, xử lý lỗi, quản lý bài đăng |
| Lịch đăng | `/portal/schedule` | Lịch 7 ngày, kéo để đổi ngày, cột video chờ duyệt; đăng ngay, đăng theo lịch, hủy, khôi phục ([chi tiết](09-dang-ngay-va-len-lich.md)) |
| Ảnh nền | `/portal/assets` | Kéo thả nhiều tệp, lọc, xem lớn, xóa ảnh và clip nền |
| Cấu hình | `/portal/settings` | Khóa API, tài khoản, phong cách nội dung, hạn mức, kiểm tra kết nối; cảnh báo khi hai dịch vụ lưu cùng một khóa |
| Giọng đọc | `/portal/voices` (mở được ngay trong Cấu hình) | Nghe thử giọng tiếng Việt, lọc nam nữ và vùng miền, chọn. Chỉ áp dụng cho video tạo từ Ý tưởng |
| Dự án video | `/portal/projects`, `/portal/project/<id>` | Chia ý tưởng thành nhiều cảnh, mỗi nhân vật một giọng ([chi tiết](07-du-an-video.md)). Hiện có bước 1 và 2 |
| Video MUSE | `/portal/muse` | Tạo video AI tính phí, xem tiến độ ([chi tiết](06-muse-youtube.md)) |
| Nhật ký | `/portal/logs` | Ai làm gì, lỗi gì, lúc nào; gộp lỗi trùng, lọc, sao chép phản hồi gốc |
| Thành viên | `/portal/users` (`/portal/permissions` mở cùng trang) | Tạo, khóa, đổi vai trò, đặt lại mật khẩu; công tắc quyền của vai trò Người dùng |
| Tài khoản | `/portal/account` | Đổi mật khẩu của mình |

### Menu

Nút **Tạo video** ở đầu menu, rồi Tổng quan và bốn nhóm: **Sáng tạo**, **Thư viện**, **Xuất bản**, **Quản trị**. Mục nào không có quyền thì không hiện.
Điện thoại: thanh dưới có Tổng quan, Video, Tạo video, Lịch đăng, Thêm. Người không có quyền tạo video MUSE thấy Ý tưởng thay cho Tạo video.

| Mã | Quy tắc |
|---|---|
| BR89 | Cho đến khi có Dự án video, nút Tạo video mở trang Video MUSE; Video MUSE và Thử khớp miệng vẫn nằm trong menu |
| BR90 | Trang Cảnh quay chỉ hiện clip của nội dung người đó được xem |
| BR91 | Chỉ xóa được bản khớp miệng không dùng, cần quyền xóa nội dung. Bản gốc chỉ mất khi xóa video |

## 3. Luồng chính

1. **Thiết lập lần đầu:** Tổng quan liệt kê việc còn thiếu → Cấu hình → kiểm tra kết nối → tải ảnh nền.
2. **Sản xuất:** thêm ý tưởng → "Viết và dựng ngay" (hoặc n8n tự chạy) → nhận video chờ duyệt.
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
| BR24 | Chỉ sửa caption khi bài đang chờ và chưa gửi gì lên nền tảng, hoặc bài lỗi rõ ràng (BR50) |
| BR25 | Bài của nền tảng chưa cấu hình được giữ lại, không tính là lỗi |
| BR26 | Chưa chọn giọng đọc thì không gọi AI viết kịch bản, để khỏi tốn phí vô ích |
| BR27 | Chọn giọng thư viện thì thêm vào tài khoản ElevenLabs trước; thêm không được thì giữ giọng cũ |
| BR50 | Bài "Lỗi" sửa được caption rồi đăng lại. Bài "Cần kiểm tra" thì không, vì có thể đã lên |
| BR51 | "Đăng lại cả N" chỉ nhận bài "Lỗi". Bài "Cần kiểm tra" phải xem từng bài, để không đăng trùng |
| BR52 | "Viết tất cả" viết lần lượt, dừng khi hết hạn mức 24 giờ hoặc khi Claude báo lỗi; ý tưởng còn lại về hàng chờ |
| BR53 | Bài lỗi đăng lại ngay hoặc hẹn giờ; hẹn giờ theo cùng quy tắc BR43 |
| BR54 | Caption dùng chung chỉ áp dụng cho các kênh của cùng một video |
| BR55 | Lỗi hiện bằng tiếng Việt kèm cách xử lý; phản hồi gốc của nền tảng luôn xem và sao chép được |
| BR56 | Kết quả kiểm tra kết nối được nhớ; đổi khóa thì về "chưa kiểm tra" |

## 5. Quyết định kiến trúc

- Việc gọi Claude chuyển từ n8n vào ứng dụng, để khóa, mô hình và phong cách sửa được trên portal và kiểm thử được. n8n giữ vai trò hẹn giờ.
- Ứng dụng gọi API bằng HTTP của thư viện chuẩn (không dùng SDK) để không thêm phụ thuộc, giống các dịch vụ khác trong dự án.
- `/review` và `/setup` chuyển hướng sang `/portal`, tránh hai giao diện song song.
- Đăng nhập bằng trang `/portal/login` (quản trị viên gốc `admin`, mật khẩu `REVIEW_PASSWORD`; tài khoản khác tạo tại `/portal/users`, xem [tài liệu 07](07-phan-quyen.md)). Phiên cookie HttpOnly, hết hạn sau 7 ngày, đăng xuất được, đổi mật khẩu là mất phiên cũ. Sai 10 lần trong 5 phút thì tạm khóa 5 phút (tính riêng từng tên đăng nhập).
- Kiểu dáng, script và font (Be Vietnam Pro, giấy phép OFL) nằm trong `app/autopost/static/`, phục vụ tại `/portal/static/` và không cần đăng nhập. Trang không tải gì từ bên ngoài, trừ đoạn nghe thử giọng của ElevenLabs.
- Ảnh đại diện video và ảnh nền tạo bằng FFmpeg ở lần xem đầu, lưu trong `data/thumbs`, kiểm tra quyền như trang chi tiết. Xóa thư mục này lúc nào cũng được.
- Câu lỗi tiếng Việt nằm một chỗ ở `app/autopost/explain.py`.
- ElevenLabs không có bộ lọc vùng miền, nên miền Bắc, Trung, Nam được suy ra từ nhãn và mô tả giọng; giọng không ghi rõ sẽ không hiện khi lọc.
- Giao diện mới chỉ có nền sáng, theo thiết kế.
