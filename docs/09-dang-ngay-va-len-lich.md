# Đăng ngay và đăng theo lịch: phân tích nghiệp vụ

Nối tiếp [tài liệu 01](01-nghiep-vu.md), [05](05-portal.md) và [07](07-phan-quyen.md). Kiểm thử: [tài liệu 10](10-test-case-dang-bai.md).

## 1. Rà soát luồng cũ

| Vấn đề | Hậu quả | Cách xử lý |
|---|---|---|
| "Đăng ngay" chỉ đổi giờ đăng thành bây giờ rồi chờ n8n gọi (2 phút một lần) | Bấm xong vẫn "Chờ đăng"; n8n chưa bật thì không bao giờ đăng | Ứng dụng tự đăng ngay khi bấm |
| Đăng theo lịch phụ thuộc hoàn toàn vào n8n | n8n dừng là lỡ lịch | Ứng dụng tự kiểm tra lịch mỗi 10 giây |
| Form duyệt chỉ có một nút, "để trống giờ = đăng ngay" | Quên chọn giờ là bài lên công khai | Tách hai nút, lên lịch bắt buộc có giờ |
| Chọn giờ đã qua vẫn nhận | Bài bị đăng ngay ngoài ý muốn | Chặn giờ đã qua |
| Khôi phục bài đã hủy khi giờ cũ đã qua | Bài bị đăng ngay ngoài ý muốn | Bắt chọn giờ mới |
| Thông báo chung "Đã cập nhật bài đăng"; đang gửi video vẫn hiện "Chờ đăng" kèm nút bấm không được | Không biết bài đang ở đâu | Thông báo theo từng thao tác, hiện "Đang đăng", trang tự cập nhật |

## 2. Luồng mới

```mermaid
flowchart TD
  R[Video chờ duyệt] --> C{Người duyệt chọn}
  C -->|Duyệt và đăng ngay| X[Xác nhận] --> D[Đang đăng]
  C -->|Duyệt và đăng theo lịch| G{Giờ hợp lệ?}
  G -->|Trống hoặc đã qua| C
  G -->|Hợp lệ| Q[Chờ đăng]
  Q -->|Đến giờ| D
  Q -->|Đăng ngay| X
  Q -->|Đăng theo lịch: giờ khác| G
  Q -->|Hủy| H[Đã hủy]
  H -->|Khôi phục, giờ cũ chưa qua| Q
  H -->|Khôi phục theo giờ mới| G
  D -->|Thành công| P[Đã đăng, hoặc Nháp TikTok]
  D -->|Hết hạn mức 24 giờ| Q
  D -->|Bị từ chối| F[Lỗi]
  D -->|Không rõ kết quả| K[Cần kiểm tra]
  F -->|Đăng lại| D
  F -->|Đặt giờ| G
  K -->|Đăng lại| D
  K -->|Đã thấy trên trang| P
```

Hai nút có ở ba nơi: form duyệt, form "Đăng thêm nền tảng", và từng bài đang chờ (trang chi tiết video và trang Lịch đăng).

## 3. Quy tắc nghiệp vụ

| Mã | Quy tắc |
|---|---|
| BR42 | Đăng ngay phải xác nhận, bỏ qua ô giờ, bắt đầu ngay không đợi n8n |
| BR43 | Đăng theo lịch bắt buộc có giờ. Giờ đã qua quá 1 phút thì từ chối, dữ liệu không đổi |
| BR44 | Giờ nhập và hiển thị theo `TZ_OFFSET_HOURS` (mặc định UTC+7), không theo múi giờ của máy người dùng |
| BR45 | Đến giờ thì đăng trong khoảng 10 giây, nếu không có bài khác đang được gửi. Các bài đăng lần lượt |
| BR46 | Bài đã hủy phải khôi phục trước khi đăng; giờ cũ đã qua thì phải chọn giờ mới |
| BR47 | Ứng dụng tắt đúng giờ đăng thì bài đăng bù ngay khi chạy lại |
| BR48 | Bài đang gửi hiện "Đang đăng", không sửa, đổi giờ hay hủy được |
| BR49 | "Đăng ngay" vẫn theo hạn mức 24 giờ (BR06, BR07) và chống đăng trùng (BR02, BR03) |

Quyền không đổi: duyệt kèm đăng ngay hoặc lên lịch cần `content.approve`; thao tác trên bài đang chờ cần `schedule.manage`.

## 4. Tiêu chí nghiệm thu

| Mã | Khi | Thì |
|---|---|---|
| AC15 | Bấm "Duyệt và đăng ngay", n8n đang tắt | Bài vẫn được đăng, trang tự chuyển sang "Đã đăng" |
| AC16 | Lên lịch giờ tương lai | Không đăng trước giờ; đến giờ tự đăng |
| AC17 | Lên lịch mà trống giờ hoặc giờ đã qua | Báo lỗi, chưa duyệt, không tạo bài |
| AC18 | Bấm nhiều lần, n8n và ứng dụng cùng chạy | Chỉ một bài được đăng |

## 5. Bàn giao cho dev

| Việc | Nơi sửa |
|---|---|
| Bộ hẹn giờ trong ứng dụng, tín hiệu đánh thức | `Service.clock()`, `Service.wake` trong `app/autopost/service.py`; khởi động ở `main()` trong `web.py` |
| Trạng thái hiển thị "Đang đăng" | `job_state()` trong `service.py`, `moving()` trong `portal.py` |
| Đọc và kiểm tra giờ theo nút bấm (`mode=now` hoặc `mode=schedule`) | `Portal.pick_time()` |
| Form hai nút, ô giờ | `publish_form()`, `time_input()`, `job_actions()` trong `portal.py` |
| Hộp xác nhận theo từng nút | `app/autopost/static/portal.js` |

- Không đổi cấu trúc database, `.env`, nginx hay workflow n8n.
- Nhánh n8n "Đăng bài đến hạn" vẫn giữ làm dự phòng. Khóa `tick_lock` và khóa theo bài bảo đảm hai bên không đăng trùng.
- n8n vẫn cần cho tự viết kịch bản và lấy video MUSE.
- Form gửi từ trang mở trước khi cập nhật (không có `mode`) vẫn chạy: có giờ là lên lịch, không có giờ là đăng ngay.

### Lưu ý khi triển khai

Bài "Chờ đăng" có giờ đã qua sẽ được đăng ngay khi bản mới khởi động (BR47). Không muốn đăng thì bấm **Hủy** trước khi cập nhật.

## 6. Giới hạn

- Các bài đăng lần lượt, nên một video lớn đang tải lên có thể làm bài kế tiếp trễ vài phút.
- TikTok chỉ vào hộp nháp, kể cả khi bấm "Đăng ngay".
