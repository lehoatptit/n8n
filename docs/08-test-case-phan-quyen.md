# Test case phân quyền và báo cáo kiểm thử (2027-01-02)

Nghiệp vụ và mã quy tắc: [tài liệu 07](07-phan-quyen.md). Mỗi mã TC là một hàm `test_tcNN_...` trong `tests/test_permissions.py`, chạy qua HTTP với máy chủ thật và FFmpeg thật; dịch vụ ngoài là giả lập.

```bash
python -m unittest discover -s tests -v
```

Kết quả: **114/114 đạt** (33 test phân quyền mới, 81 test cũ) trên Linux, Python 3.13. BA, dev và tester đều do cùng một trợ lý AI thực hiện, nên đây không phải kiểm thử độc lập.

Bổ sung đổi mật khẩu quản trị viên gốc (TC50-TC52): cả bộ 174/174 test đạt.

## Tính năng nghiệp vụ

| Mã | Tình huống | Kết quả mong đợi | Quy tắc |
|---|---|---|---|
| TC01 | Người dùng tạo, quản trị viên duyệt, hệ thống đăng | Đăng thành công; người dùng thấy "Đã đăng", không thấy nút duyệt | BR28 |
| TC02 | Từ chối kèm lý do, sửa lời đọc, gửi lại; duyệt từ trang cũ | Người tạo thấy lý do; video dựng lại chờ duyệt; duyệt bản chưa xem bị chặn | BR32, BR33 |
| TC03 | Lý do quá 500 ký tự; khôi phục video bị từ chối | Bị từ chối nhập; khôi phục xong thì xóa lý do | BR32 |
| TC04 | Hai người dùng và nội dung hệ thống | Mỗi người chỉ thấy của mình ở mọi trang, kể cả tìm kiếm | BR29, BR31 |
| TC05 | Gọi thẳng 10 thao tác nội dung và 8 thao tác lịch trên nội dung người khác | "Không tìm thấy", dữ liệu không đổi | BR29 |
| TC06 | Chỉ bật "Xem nội dung của mọi người" | Xem được, mọi thao tác trả 403 | BR30 |
| TC07 | Bật thêm quyền duyệt và quản lý lịch | Duyệt, hủy lịch được; vẫn không xóa được của người khác | BR30 |
| TC08 | Tắt quyền khi người dùng đang đăng nhập | Thao tác kế tiếp bị chặn, nút biến mất; bật lại dùng được ngay | BR36 |
| TC09 | MUSE khi chưa có quyền, kể cả "Thử lại" | 403, không gọi dịch vụ tính phí | BR28 |
| TC10 | Hai người dùng chung hạn mức kịch bản | Người thứ hai bị báo đạt hạn mức | BR41 |
| TC11 | Thông báo của người này | Không hiện ở phiên người khác | |

## Tính năng hệ thống: kiểm soát truy cập

| Mã | Tình huống | Kết quả mong đợi | Quy tắc |
|---|---|---|---|
| TC20 | Người dùng gọi thẳng 27 thao tác quản trị | Tất cả 403, dữ liệu và cấu hình không đổi | BR28 |
| TC21 | Mở mọi trang bằng hai vai trò | Trang và menu đúng ma trận, không lộ khóa | BR28 |
| TC22 | 11 cấu hình ma trận × mọi trang | Không nút hay liên kết nào hiện ra mà bấm vào bị chặn | BR28 |
| TC23 | Gửi yêu cầu bật quyền khóa cứng | Bị bỏ qua | |
| TC24 | Chưa đăng nhập | Về trang đăng nhập hoặc 401 | BR28 |
| TC25 | CSRF trên các form mới | 403 | |
| TC26 | Dùng phiên web gọi `/api` | 401 | |

## Tính năng hệ thống: tài khoản và mật khẩu

| Mã | Tình huống | Kết quả mong đợi | Quy tắc |
|---|---|---|---|
| TC40 | Đăng nhập bằng mật khẩu tạm | Chỉ vào được trang đổi mật khẩu; 5 kiểu nhập sai bị chặn | BR34, BR38 |
| TC41 | 13 kiểu dữ liệu sai khi tạo tài khoản; tên có thẻ HTML | Bị từ chối; HTML không chạy | BR38 |
| TC42 | Khóa, mở khóa | Mất phiên ngay, không đăng nhập được; mở khóa thì vào lại được | BR35 |
| TC43 | Đặt lại mật khẩu | Mất phiên, mật khẩu cũ hỏng, phải đổi mật khẩu tạm | BR34, BR35 |
| TC44 | Đổi vai trò | Có hiệu lực không cần đăng nhập lại | BR36 |
| TC45 | Sửa quản trị viên gốc hoặc chính mình | Bị chặn | BR37 |
| TC46 | Tự đổi mật khẩu | Giữ phiên này, đăng xuất thiết bị khác | |
| TC47 | Sai 10 lần | Chỉ khóa tạm tên đó; tên không có thật phản hồi giống hệt | BR39 |
| TC48 | 16 lần đoán cùng lúc; đoán qua form đổi mật khẩu | Đúng 10 lần được thử | BR39 |
| TC50 | Quản trị viên gốc đổi mật khẩu trên web | Mật khẩu cũ hỏng, mật khẩu mới dùng được, còn nguyên sau khởi động lại; nhập sai bị chặn | BR42 |
| TC51 | Quên mật khẩu gốc, đổi `REVIEW_PASSWORD` rồi khởi động lại | Vào được bằng giá trị mới; đổi lại giá trị cũ thì mật khẩu trên web không sống lại | BR42 |
| TC52 | Mục "Đổi mật khẩu" trong nhóm Quản trị | Chỉ quản trị viên thấy; người dùng vẫn đổi ở menu tên mình | BR42 |
| TC49 | Đọc database, trang quản trị | Không có mật khẩu dạng chữ | |

## Tính năng hệ thống: dữ liệu và vận hành

| Mã | Tình huống | Kết quả mong đợi | Quy tắc |
|---|---|---|---|
| TC60 | Mở database của bản cũ | Giữ nội dung, nhật ký, phiên đăng nhập `admin` | BR31, AC14 |
| TC61 | Nhật ký | Ghi đúng người; n8n ghi là hệ thống | BR40 |
| TC62 | Khởi động lại | Ma trận giữ nguyên | |
| TC63 | Ba người thao tác cùng lúc | Nội dung không lẫn chủ | |
| TC64 | Ý tưởng tạo từ API | Không có chủ, chỉ quản trị viên thấy | BR31 |

## Kiểm tra bổ sung

- **Trình duyệt (Chromium):** đăng nhập hai vai trò, đổi ma trận, từ chối kèm lý do, khóa tài khoản, mật khẩu tạm; cỡ 1280px và 390px. Không lỗi JavaScript, hai trang quản trị mới không tràn ngang trên điện thoại.
- **Thử độ nhạy của test:** cố ý bỏ lần lượt ba chốt kiểm tra quyền (xem nội dung, quyền thao tác, chỉ của mình); test tương ứng đều báo hỏng.

## Vấn đề tìm thấy khi phân tích và xử lý

| Vấn đề | Xử lý |
|---|---|
| Người tạo dựng lại video trong lúc quản trị viên đang xem, lệnh duyệt sẽ đăng bản chưa ai xem | Lệnh duyệt kèm tên file đã xem (BR33) |
| Khóa đăng nhập tính chung: một người nhập sai làm cả nhóm không vào được | Đếm riêng từng tên (BR39) |
| Thông báo dùng chung một chỗ: người này thấy thông báo của người kia | Tách theo tài khoản |
| "Thử lại" video MUSE lỗi có thể phát sinh phí mới | Cần thêm quyền MUSE |

## CHƯA kiểm thử

| Việc | Cách kiểm trên máy chủ |
|---|---|
| Nâng cấp trên dữ liệu thật | Sao lưu, chạy `docker compose up -d --build app`, đăng nhập `admin`, xem nội dung cũ còn đủ |
| Qua nginx và HTTPS | Tạo một tài khoản thử, đăng nhập, tải video trên 10 MB |
| Facebook, Instagram, TikTok, YouTube, Claude, ElevenLabs, MUSE thật | Xem [tài liệu 04](04-kiem-thu.md) |
