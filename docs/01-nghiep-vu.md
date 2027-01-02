# Tài liệu nghiệp vụ (BA)

## 1. Mục tiêu và phạm vi

Một người dùng (chủ tài khoản) sản xuất video dọc ngắn và đưa lên Facebook Page, Instagram và TikTok **của chính mình**, tốn ít thao tác nhất mà vẫn kiểm soát được nội dung.

**Trong phạm vi (bản 1):** nhập ý tưởng; AI viết kịch bản và caption; tạo giọng đọc; dựng video từ ảnh/clip có sẵn kèm phụ đề; nhập video đã dựng sẵn; duyệt; lên lịch; đăng Facebook và Instagram; đẩy hộp nháp TikTok; cảnh báo lỗi qua Telegram.

**Ngoài phạm vi (bản 1):** AI tạo ảnh hoặc clip; thống kê hiệu quả; nhiều tài khoản cho một nền tảng; đăng ảnh, story, carousel. Nhiều người dùng đã có, xem [tài liệu 07](07-phan-quyen.md).

## 2. Tác nhân

| Tác nhân | Vai trò |
|---|---|
| Chủ tài khoản | Nhập ý tưởng, duyệt, bấm đăng trên TikTok, xử lý cảnh báo |
| n8n | Hẹn giờ viết kịch bản và lấy video MUSE; dự phòng cho lịch đăng |
| Ứng dụng autopost | Giữ trạng thái, dựng video, đăng bài ngay hoặc đúng lịch |
| Nền tảng và dịch vụ AI | Facebook, Instagram, TikTok, Claude, ElevenLabs |

## 3. Quy trình chính

1. Chủ tài khoản thêm ý tưởng (chủ đề và tư liệu nguồn).
2. Hệ thống viết kịch bản, tạo giọng, dựng video, kiểm tra chuẩn video.
3. Chủ tài khoản nhận tin nhắn, mở trang duyệt, xem video, sửa caption, chọn nền tảng, rồi bấm **đăng ngay** hoặc **đăng theo lịch** ([tài liệu 09](09-dang-ngay-va-len-lich.md)).
4. Hệ thống đăng ngay hoặc khi đến giờ. Facebook và Instagram đăng công khai. TikTok nhận bản nháp.
5. Với TikTok, chủ tài khoản mở app, dán caption, bật nhãn nội dung AI, bấm đăng.

## 4. Quy tắc nghiệp vụ

| Mã | Quy tắc | Lý do |
|---|---|---|
| BR01 | Chỉ nội dung đã duyệt mới được đăng | Tránh đăng nội dung sai |
| BR02 | Một nội dung chỉ đăng một lần trên mỗi nền tảng | Tránh đăng trùng |
| BR03 | Không gửi lại lệnh đăng khi chưa biết lệnh trước thành công hay chưa | Tránh đăng trùng khi mạng lỗi |
| BR04 | Video phải 9:16, tối thiểu 540x960, 3-90 giây, MP4/AAC | Chuẩn Facebook Reels, dùng chung |
| BR05 | Caption tối đa 2200 ký tự và 30 hashtag | Giới hạn caption |
| BR06 | Hạn mức 24 giờ: Facebook 10, Instagram 10, TikTok 5 | Thấp hơn hạn mức nền tảng (TikTok tối đa 5 bản nháp chưa đăng) |
| BR07 | Vượt hạn mức thì dời job, không tính là lỗi | |
| BR08 | Video do AI tạo được gắn nhãn AI | Chính sách nền tảng |
| BR09 | Lỗi tạm thời thử lại tối đa 5 lần, giãn dần | |
| BR10 | Không rõ kết quả đăng thì chuyển "cần kiểm tra" cho người quyết định | Xem BR03 |
| BR11 | Tối đa 3 kịch bản AI mỗi 24 giờ (đổi được) | Trần chi phí |
| BR12 | Nội dung đã từ chối không được lên lịch | |
| BR13 | Điểm AI chưa chắc về dữ kiện phải hiện ở trang duyệt | Người duyệt kiểm chứng |

## 5. Vòng đời

Nội dung: `idea → scripting → rendering → review → approved | rejected`, hoặc `failed`.

Job đăng: `queued → working → published | inbox | failed | needs_check`. `inbox` nghĩa là TikTok đã nhận bản nháp, chưa công khai.

## 6. Tiêu chí nghiệm thu

| Mã | Khi | Thì |
|---|---|---|
| AC01 | Ý tưởng mới được xử lý | Có video đạt BR04 ở trạng thái chờ duyệt, người dùng được báo |
| AC02 | Duyệt và chọn 3 nền tảng | Có đúng 3 job đúng giờ đã chọn |
| AC03 | Duyệt lần hai cùng nội dung | Bị từ chối, không thêm job |
| AC04 | Chưa tới giờ | Không đăng |
| AC05 | Mất phản hồi lúc đăng Facebook/Instagram | Không gửi lại; đối soát hoặc chuyển cần kiểm tra |
| AC06 | API trả 429/5xx trước bước đăng | Thử lại sau, không quá 5 lần |
| AC07 | API từ chối (4xx) | Job lỗi, người dùng được báo, nền tảng khác vẫn đăng |
| AC08 | Đạt hạn mức ngày | Job dời giờ |
| AC09 | TikTok nhận nháp | Người dùng nhận caption và hướng dẫn bấm đăng |

## 7. Giả định và câu hỏi còn mở

- Giả định: tài khoản Instagram là Business/Creator và liên kết với Facebook Page; nội dung tiếng Việt.
- TikTok không đăng công khai tự động được cho công cụ dùng riêng. Nếu cần tự động hoàn toàn, phải dùng dịch vụ đăng bài đã audit.
- Bản nháp TikTok không mang theo caption: người dùng tự dán.
- Cần bạn xác nhận: số video mỗi ngày, chủ đề kênh, giọng đọc, nguồn ảnh nền có bản quyền.
