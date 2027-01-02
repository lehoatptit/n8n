# Test case đăng ngay, đăng theo lịch và báo cáo kiểm thử (2027-01-02)

Nghiệp vụ và mã quy tắc: [tài liệu 09](09-dang-ngay-va-len-lich.md). Mỗi mã TC là một hàm `test_tcNN_...` trong `tests/test_publish.py`.

```bash
python -m unittest discover -s tests -v
```

Kết quả: **131/131 đạt** (17 test mới, 114 test cũ) trên Linux, Python 3.13. BA, dev và tester đều do cùng một trợ lý AI thực hiện, nên đây không phải kiểm thử độc lập.

| Mã | Tình huống | Kết quả mong đợi | Quy tắc |
|---|---|---|---|
| TC60 | Duyệt và đăng ngay khi n8n không chạy | Đăng xong, đúng một lần | BR42, AC15 |
| TC61 | Đăng ngay khi ô giờ còn giá trị | Bỏ qua ô giờ | BR42 |
| TC62 | Đăng ngay Facebook, Instagram, TikTok | Instagram qua đủ các bước, TikTok vào nháp, mỗi nơi một lần | BR42 |
| TC63 | Lên lịch 2 giờ sau | Chưa đến giờ không gọi nền tảng; đến giờ tự đăng; đúng giờ Việt Nam | BR44, BR45, AC16 |
| TC64 | Lên lịch: trống giờ, giờ đã qua, dữ liệu rác, đúng phút hiện tại | Ba trường hợp đầu bị chặn, video vẫn chờ duyệt; đúng phút hiện tại thì nhận | BR43, AC17 |
| TC65 | Gửi form từ trang mở trước khi cập nhật | Vẫn lên lịch đúng |  |
| TC66 | Đăng thêm nền tảng: theo lịch và đăng ngay | Đúng giờ từng bài; giờ đã qua bị chặn | BR42, BR43 |
| TC67 | Bài đang chờ: đổi giờ, rồi đăng ngay, rồi bấm lại | Giờ đã qua thì giữ giờ cũ; đăng đúng một lần | BR43, BR49 |
| TC68 | Hủy rồi khôi phục khi giờ cũ đã qua | Không tự đăng, phải chọn giờ mới | BR46 |
| TC69 | Đăng ngay bị từ chối, bấm Đăng lại | Báo lỗi, đăng lại chạy ngay | BR42 |
| TC70 | Mất phản hồi đúng lúc đăng | Đối soát, không gửi lại | BR03, BR49 |
| TC71 | Đăng ngay khi hết hạn mức | Không đăng, dời giờ, hiện lý do | BR49 |
| TC72 | 5 lần bấm và 5 lần n8n gọi cùng lúc với bộ hẹn giờ | Chỉ một bài | BR49, AC18 |
| TC73 | Mở trang và bấm Hủy khi video đang gửi lên | Hiện "Đang đăng", ẩn nút, không hủy được | BR48 |
| TC74 | Form duyệt | Đủ hai nút; phím Enter rơi vào lên lịch, không phải đăng ngay | BR42 |
| TC75 | Database lỗi một lần | Bộ hẹn giờ chạy tiếp |  |
| TC76 | Ứng dụng tắt lúc đến giờ | Đăng bù khi chạy lại | BR47 |

## Kiểm bằng trình duyệt (Chromium, dịch vụ giả lập)

| Thao tác | Kết quả |
|---|---|
| Lên lịch khi trống giờ hoặc giờ đã qua | Trình duyệt chặn tại chỗ, caption đang sửa còn nguyên |
| Đăng ngay, chọn "Quay lại" rồi bấm lại và đồng ý | Lần đầu không gửi; lần sau chuyển "Đang đăng" rồi tự thành "Đã đăng" |
| Lên lịch, đổi giờ, hủy, khôi phục, đăng ngay | Đúng trạng thái và giờ ở từng bước |
| Màn hình 375px | Không tràn ngang, không lỗi JavaScript |

## Chưa kiểm thử

- Đăng lên Facebook, Instagram, TikTok, YouTube thật: mọi nền tảng trong test là giả lập.
- Chạy trên VPS bằng Docker. Sau khi cập nhật, lên lịch một bài cách hiện tại 3 phút và kiểm tra bài xuất hiện trên trang.
