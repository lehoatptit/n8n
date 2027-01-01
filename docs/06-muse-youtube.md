# Video MUSE và đăng YouTube Shorts

## Luồng nghiệp vụ

Video MUSE → nhập mô tả, độ dài, caption → xác nhận phí → n8n lấy video về → **Chờ duyệt** → chọn nền tảng
(Facebook, Instagram, TikTok, YouTube) và giờ → đăng theo lịch.

| Mã | Quy tắc |
|---|---|
| BR28 | Mỗi lệnh MUSE phải xác nhận; có trần số video trong 24 giờ |
| BR29 | Không tự gửi lại lệnh MUSE. Mất phản hồi thì người dùng kiểm tra dev.meta.ai rồi mới bấm tạo lại |
| BR30 | Đã có mã video thì "Kiểm tra lại" miễn phí, không tạo video mới |
| BR31 | Video MUSE luôn gắn nhãn nội dung AI và phải duyệt trước khi đăng |
| BR32 | YouTube: tải đứt thì tải tiếp đúng phiên cũ, không tạo video thứ hai |
| BR33 | YouTube để video khác chế độ đã chọn thì báo "Cần kiểm tra", không báo đã đăng |

## Bật MUSE

1. Tạo API key tại https://dev.meta.ai và bật thanh toán. Giá công bố: 0,08 USD mỗi giây (video 10 giây = 0,80 USD).
2. Portal → **Cấu hình → Video MUSE** → dán key, lưu, bấm **Kiểm tra kết nối**.
3. Cập nhật workflow n8n (bên dưới).

Giới hạn: 4-30 giây, 720p dọc. Meta không công bố danh sách ngôn ngữ thoại và quốc gia được dùng.

## Bật YouTube

1. Google Cloud Console: tạo dự án, bật **YouTube Data API v3**.
2. Màn hình đồng ý OAuth: loại External. Để trạng thái **Testing thì refresh token hết hạn sau 7 ngày**;
   chuyển sang In production để dùng lâu dài.
3. Tạo OAuth client loại Web, thêm redirect URI `https://developers.google.com/oauthplayground`.
4. Mở https://developers.google.com/oauthplayground, bánh răng → **Use your own OAuth credentials**, chọn scope
   `https://www.googleapis.com/auth/youtube.upload`, đăng nhập kênh, đổi mã lấy **refresh token**.
5. Portal → **Cấu hình → YouTube** → dán Client ID, Client secret, Refresh token, lưu, kiểm tra kết nối.
6. Đăng thử một video và xem chế độ hiển thị trong YouTube Studio.

Video dọc tối đa 3 phút được YouTube xếp vào Shorts.

## Cập nhật trên VPS

```sh
cd /opt/autopost && git pull && docker compose up -d --build && sh deploy/n8n-setup.sh
```

Sau đó mở n8n, vào **Autopost - Hẹn giờ**, bấm **Publish** lại. Workflow có thêm nhánh **Mỗi 1 phút → Lấy video MUSE**.
n8n chỉ hẹn giờ; khóa MUSE và việc gọi API nằm trong ứng dụng.
