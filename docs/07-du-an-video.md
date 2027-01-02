# Dự án video

Một ý tưởng thành video nhiều cảnh, mỗi nhân vật một giọng. Làm theo 5 bước: Kịch bản, Giọng, Quay cảnh, Khớp miệng, Ghép và xuất.
Hiện đã có bước 1 và 2. Hai bước này không gọi MUSE và fal.ai, chỉ dùng Claude và ElevenLabs.

## Dữ liệu

| Bảng | Nội dung |
|---|---|
| `project` | Tên, ý tưởng, bước, trạng thái (`draft`, `splitting`, `speaking`), lỗi gần nhất, người tạo |
| `project_cast` | Nhân vật: tên, ngoại hình, giọng ElevenLabs |
| `scene` | Thứ tự, hình ảnh, người nói, lời thoại, thời lượng, bật khớp miệng, file giọng đang dùng |
| `take.scene_id` | Cột mới: file giọng thuộc cảnh nào |

Bản cũ của ứng dụng bỏ qua các bảng và cột này nên vẫn quay lui được.

## Quy tắc

| Mã | Quy tắc |
|---|---|
| BR92 | Chỉ người tạo (và quản trị viên) mở được dự án; cần quyền Tạo video MUSE |
| BR93 | Mỗi cảnh 4 đến 30 giây, tối đa 20 cảnh và 6 nhân vật; tổng trên 90 giây thì cảnh báo |
| BR94 | Kịch bản tự lưu khi gõ; bấm nút nào cũng lưu các ô trước |
| BR95 | AI chia lại cảnh phải hỏi trước và chỉ thay cảnh cũ khi AI trả lời đúng. Nhân vật trùng tên giữ giọng đã chọn. Tối đa 30 lần trong 24 giờ |
| BR96 | Đang chia cảnh hoặc tạo giọng thì khóa sửa. Máy chủ khởi động lại giữa chừng thì mở khóa và không tự gọi lại dịch vụ |
| BR97 | Đổi lời thoại, người nói hoặc giọng của nhân vật thì phải tạo lại giọng cho cảnh đó; đổi thời lượng thì không |
| BR98 | Tạo giọng chỉ đọc các cảnh còn thiếu, nên bấm lại không đọc lại cảnh đã có. Dùng chung hạn mức 30 lần đọc trong 24 giờ |
| BR99 | Giọng dài hơn cảnh thì gợi ý tăng thời lượng (nếu không quá 30 giây) hoặc rút ngắn lời |
| BR100 | Thanh phí lấy giá trong mã: 0,08 USD mỗi giây MUSE, 0,20 USD mỗi cảnh có lời và bật khớp miệng |
