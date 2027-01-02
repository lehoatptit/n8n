# Test case giao diện mới và báo cáo kiểm thử (2027-01-02)

Màn hình và quy tắc BR50 đến BR56: [tài liệu 05](05-portal.md). Mỗi mã TC là một hàm `test_tcNNN_...` trong `tests/test_ui.py`.

```bash
python -m unittest discover -s tests -v
```

Kết quả: **171/171 đạt** (39 test mới, 132 test cũ) trên Linux, Python 3.13. Dev và tester do cùng một trợ lý AI thực hiện, nên đây không phải kiểm thử độc lập.

| Mã | Tình huống | Kết quả mong đợi |
|---|---|---|
| TC100, TC101 | Tệp kiểu dáng, script, font | Mở được khi chưa đăng nhập; không đọc được tệp ngoài thư mục; trang không tải gì từ bên ngoài |
| TC102, TC103 | Ảnh đại diện video | Người khác không xem được; xóa video thì xóa ảnh; video hỏng hoặc mất thì trang vẫn mở |
| TC104 | Ảnh nền | Tên tiếng Việt chạy đúng; tắt quyền thì không xem được |
| TC105 | Tua video | Trả đúng đoạn được yêu cầu |
| TC110 đến TC114 | Đăng lại cả loạt | Gộp lỗi cùng nguyên nhân; mỗi bài đăng đúng một lần kể cả bấm hai lần; bỏ qua bài chưa rõ kết quả; chặn người không có quyền và dữ liệu rác |
| TC115 | Đăng lại theo giờ | Giờ trống hoặc đã qua bị chặn; chưa đến giờ thì không gọi nền tảng |
| TC116, TC117 | Sáu lần bấm cùng lúc; nút trên thẻ video | Chỉ một lần có tác dụng; người chỉ được xem không thấy nút |
| TC120 đến TC123 | Caption dùng chung, caption bài lỗi | Không sửa được video khác; bài lỗi sửa được; bài chưa rõ hoặc đã đăng thì không |
| TC130 đến TC132 | Viết tất cả | Dừng ở hạn mức; khóa sai chỉ hỏng một ý tưởng; chỉ viết ý tưởng của mình |
| TC133 | Công tắc tự viết | Chỉ quản trị viên; không đụng cấu hình khác |
| TC140 đến TC143 | Lịch 7 ngày | Bài nằm đúng ngày; đổi ngày đúng giờ; ngày sai không làm hỏng trang; người xem không thấy nút |
| TC150, TC151 | Duyệt toàn màn hình | Duyệt xong sang video kế; cần quyền duyệt; không thấy nội dung người khác |
| TC160 đến TC162 | Dịch lỗi | Lỗi thường gặp ra tiếng Việt; lỗi lạ không làm hỏng trang |
| TC170 đến TC172 | Nhật ký | Gộp lỗi trùng trong ngày; lọc đúng; nội dung lạ không chạy được thành mã |
| TC180 đến TC183 | Cấu hình, giọng đọc | Nhớ kết quả kiểm tra đến khi đổi khóa; không lộ khóa; lọc vùng miền |
| TC190 | Thành viên và quyền chung trang | Cả hai đường dẫn cũ dùng được |

## Lỗi tìm được khi kiểm thử, đã sửa

| Lỗi | Cách sửa |
|---|---|
| "Viết tất cả" khi khóa Claude sai làm mọi ý tưởng thành lỗi | Dừng ở ý tưởng đầu, trả các ý còn lại về hàng chờ |
| "Viết tất cả" chạy quá 1 giờ có thể bị lượt tự động viết trùng, tốn phí hai lần | Gia hạn chỗ đã giữ trước mỗi ý tưởng |
| Chuyển trang khi ảnh đang tải làm nhật ký máy chủ đầy lỗi kết nối | Coi là bình thường, đóng kết nối |
| Mũi tên ở ô lọc nhật ký bị mất; nút ba chấm đè lên tên video trong lịch | Sửa kiểu dáng |
| Điện thoại: trang Thành viên bị bóp chữ; thông báo che nút từ chối khi duyệt | Xếp lại bố cục, chuyển thông báo lên trên |

## Kiểm bằng trình duyệt (Chromium, dịch vụ giả lập)

12 trang ở 1440px và 390px: không tràn ngang, không lỗi JavaScript. Đã bấm thử: đếm ý tưởng, phí MUSE, chuyển mục và đếm thay đổi trong Cấu hình, kiểm tra kết nối, chọn giọng, công tắc quyền, tạo và khóa tài khoản, tải nhiều ảnh, tải và duyệt video cho hai kênh, kéo bài sang ngày khác, kéo video chờ duyệt vào lịch, đăng lại cả loạt, lọc và sao chép nhật ký, duyệt và từ chối trên điện thoại.

## Chưa kiểm thử

- Facebook, Instagram, TikTok, YouTube, ElevenLabs và Claude thật.
- Safari, Firefox và điện thoại thật.
- Kéo thả lịch bằng ngón tay: trên điện thoại dùng nút "Đổi giờ".
