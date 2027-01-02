# Video MUSE và đăng YouTube Shorts

## Luồng nghiệp vụ

Video MUSE → nhập mô tả, độ dài, caption → xác nhận phí → n8n lấy video về → **Chờ duyệt** → chọn nền tảng
(Facebook, Instagram, TikTok, YouTube) và giờ → đăng theo lịch.

Nút **AI gợi ý caption** nhờ Claude viết caption từ Mô tả cảnh quay, tối đa 50 lần trong 24 giờ. Caption chỉ điền vào ô để bạn sửa, không tự đăng. Cần khóa Claude trong Cấu hình.

| Mã | Quy tắc |
|---|---|
| BR28 | Mỗi lệnh MUSE phải xác nhận; có trần số video trong 24 giờ |
| BR29 | Không tự gửi lại lệnh MUSE. Mất phản hồi thì người dùng kiểm tra dev.meta.ai rồi mới bấm tạo lại |
| BR30 | Đã có mã video thì "Kiểm tra lại" miễn phí, không tạo video mới |
| BR31 | Video MUSE luôn gắn nhãn nội dung AI và phải duyệt trước khi đăng |
| BR32 | YouTube: tải đứt thì tải tiếp đúng phiên cũ, không tạo video thứ hai |
| BR33 | YouTube để video khác chế độ đã chọn thì báo "Cần kiểm tra", không báo đã đăng |

### Tên, âm thanh và khớp miệng

Khi tạo video MUSE có thể chọn **Tiếng gốc của MUSE** hoặc **Giọng ElevenLabs**. Với giọng ElevenLabs: nhập lời thoại, chọn giọng,
bấm **Tạo giọng để nghe**, nghe xong mới gửi được lệnh; nhân vật nói theo đúng file giọng đó.

Video MUSE hoặc video tải lên đang **Chờ duyệt** có nút **Khớp miệng** (LatentSync, 0,20 USD mỗi lần, video đến 40 giây).
Kết quả là một bản mới nằm cạnh bản gốc. Bấm **Dùng bản này** để đổi, đổi lại lúc nào cũng được trước khi duyệt.

| Mã | Quy tắc |
|---|---|
| BR79 | Tên video không bắt buộc. Chưa đặt tên thì hiện phần đầu của mô tả kèm dấu "…" |
| BR80 | Caption để trống được khi tạo video MUSE, bắt buộc khi duyệt đăng |
| BR81 | Chưa tạo file giọng, hoặc vừa sửa lời thoại hay đổi giọng, thì không gửi được lệnh tính phí |
| BR82 | Video MUSE phải dài hơn file giọng ít nhất 0,5 giây; file giọng phải do chính người đó tạo |
| BR83 | Khớp miệng luôn sửa từ bản gốc, không ghi đè bản nào; xóa video thì xóa mọi bản |
| BR84 | Tối đa 10 lần khớp miệng và 30 file giọng trong 24 giờ; mỗi video chỉ chạy một lần khớp miệng cùng lúc |
| BR85 | Mất phản hồi khi gửi khớp miệng thì báo lỗi và không tự gửi lại |
| BR86 | Khớp miệng cần quyền `muse.create` và chỉ làm trên video của mình |
| BR87 | Kiểm tra khóa fal.ai bằng cách đọc bảng giá ở `api.fal.ai`, không mất phí, không cho biết số dư |
| BR88 | Gói ElevenLabs miễn phí thì khóa các giọng cần trả phí; không đọc được gói thì chỉ nhắc |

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

## Thử khớp miệng tiếng Việt

So chất lượng tiếng Việt của hai cách (A: MUSE tự khớp, B: LatentSync sửa clip có sẵn) ở trang
**Thử khớp miệng** (chỉ quản trị viên thấy, sau khi nhập `FAL_KEY` trong Cấu hình → Khớp miệng): tạo một giọng đọc, chạy hai cách,
xem kết quả cạnh nhau. Tối đa 10 lần thử trong 24 giờ, không tính vào hạn mức video. Kết quả về theo nhịp 1 phút của n8n.

| Mã | Quy tắc |
|---|---|
| BR74 | Giọng chọn ở trang này chỉ để đọc thử, không đổi giọng của video mới |
| BR75 | Mỗi kết quả ghi rõ giọng và câu đọc; dùng lại được file giọng trước để so hai cách trên cùng một giọng |
| BR76 | Hộp xác nhận phí ghi tên giọng của file sẽ gửi |
| BR77 | Đọc thử tối đa 30 lần trong 24 giờ vì tốn credit ElevenLabs |
| BR78 | `PUBLIC_URL` không phải https thì không gửi lệnh tính phí |

Cũng có thể thử bằng dòng lệnh với `tools/thu_khop_mieng.py` (chỉ cần Python 3, không cần cài thêm gì). Nên dùng **cùng một file giọng dưới 29 giây** cho cả hai cách.

| Cách | Lệnh | Phí mỗi lần |
|---|---|---|
| LatentSync sửa miệng clip có sẵn | `python3 tools/thu_khop_mieng.py latentsync --clip <link clip> --tieng <link mp3>` | 0,20 USD |
| MUSE quay clip mới theo giọng | `python3 tools/thu_khop_mieng.py muse --tieng giong.mp3 --giay 10 --mota "..."` | 0,08 USD mỗi giây |

- Clip: link `/media/...mp4` của một video MUSE đang có, mặt rõ, gần chính diện, dài hơn file giọng.
- Giọng: link công khai hoặc file trên máy. File trên máy được nhúng vào lệnh;
  tài liệu fal.ai không khuyên cách này với file lớn, nên nếu bị từ chối thì dùng link.
- `--giay`: số giây của file giọng cộng 0,5, làm tròn lên, từ 4 đến 30.
- Script hỏi `FAL_KEY` hoặc `MUSE_API_KEY` và hỏi lại phí trước khi gửi. Khóa không được lưu hay in ra.
- Kết quả nằm ở `data/thu-khop-mieng/`. Bị ngắt giữa chừng: `python3 tools/thu_khop_mieng.py tiep <file .json>`, không mất thêm phí.

## Cập nhật trên VPS

```sh
cd /opt/autopost && git pull && docker compose up -d --build && sh deploy/n8n-setup.sh
```

Sau đó mở n8n, vào **Autopost - Hẹn giờ**, bấm **Publish** lại. Workflow có thêm nhánh **Mỗi 1 phút → Lấy video MUSE**.
n8n chỉ hẹn giờ; khóa MUSE và việc gọi API nằm trong ứng dụng.
