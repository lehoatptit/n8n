# Yêu cầu: thêm nhánh B "video nhân vật nói, khớp miệng"

Repo: `lehoatptit/n8n`. Yêu cầu này viết theo commit `3f5bec4`; đã đối chiếu với `main` ở `7e93e83`, chỉ khác phần cảnh báo HTTP ở trang đăng nhập. Nếu `main` đổi tiếp, hãy đọc lại code trước khi làm.

## 1. Mục tiêu

Ứng dụng có hai nhánh tạo video **độc lập**, chỉ gặp nhau ở trạng thái Chờ duyệt (`review`):

- **Nhánh A (đã có):** kịch bản → giọng ElevenLabs → FFmpeg ghép ảnh nền và phụ đề. **Không đổi hành vi.**
- **Nhánh B (làm mới):** kịch bản → giọng → clip Muse → LatentSync khớp miệng → FFmpeg ghép.

Một nhánh lỗi, hết hạn mức hoặc thiếu khóa thì nhánh kia vẫn chạy. Từ Chờ duyệt trở đi (duyệt, lên lịch, đăng, báo tin) giữ nguyên.

Hai nhánh được dùng chung hàm cấp thấp (`core.request`, `video.tts`, `video.publish_file`, `muse.py`), nhưng không dùng chung trạng thái hay hàng đợi sản xuất.

## 2. Luồng nhánh B

Số bước theo sơ đồ `so-do-toan-luong.drawio`.

| Bước | Việc |
|---|---|
| 11 | Trên portal, người dùng nhập chủ đề, tư liệu, mô tả nhân vật; xem phí ước tính và xác nhận |
| 12 | Claude trả về các cảnh, caption 4 nền tảng, `fact_flags`. Mỗi cảnh có `voiceover`, `visual` (mô tả hình), `lipsync` (true/false) |
| 13–14 | ElevenLabs đọc từng cảnh thành MP3; đo số giây bằng ffprobe |
| 15–16 | Gửi Muse từng cảnh. Độ dài = số giây của giọng + khoảng 0,5, làm tròn lên, trong khoảng 4–30 giây |
| 17–18 | n8n gọi `/api/muse/tick` mỗi phút; ứng dụng hỏi cả clip Muse lẫn lệnh LatentSync đang chạy |
| 19–21 | Cảnh `lipsync: true`: gửi link clip và link MP3 cho LatentSync, chờ xong thì tải clip về |
| 23 | Cảnh `lipsync: false`: bỏ qua LatentSync, không tốn phí |
| 22, 24 | Đủ cảnh thì FFmpeg bỏ tiếng gốc của clip, gắn MP3, cắt theo độ dài giọng, thêm phụ đề, nối cảnh, rồi chuyển sang `review` |

Nhạc nền là tùy chọn, chưa cần ở bản đầu.

Yêu cầu cho prompt gửi Muse: nhân vật đang nói, mặt rõ và gần chính diện, ít quay đầu, không che miệng, không có lời thoại hay nhạc trong clip. Mô tả nhân vật phải lặp lại y nguyên ở mọi cảnh.

## 3. API LatentSync (fal.ai)

- Gửi: `POST https://queue.fal.run/fal-ai/latentsync`, header `Authorization: Key <FAL_KEY>`, body `{"video_url": "...", "audio_url": "..."}`.
- Tham số tùy chọn: `guidance_scale` (1–2, mặc định 1), `seed`, `loop_mode` (`pingpong` hoặc `loop`).
- Phản hồi có `request_id`, `status_url`, `response_url`. **Lưu và dùng đúng các URL này, không tự ghép.** Tài liệu fal nói URL tự ghép theo đường dẫn đầy đủ của model có thể trả 405.
- Trạng thái: `IN_QUEUE`, `IN_PROGRESS`, `COMPLETED`. **Lệnh lỗi hoặc bị hủy cũng là `COMPLETED`**, nên phải kiểm tra `error` và kết quả thật.
- Kết quả nằm ở `video.url`. Khi tải file này, không gửi kèm `FAL_KEY` (làm giống `muse.download`).
- Chỉ gửi `FAL_KEY` tới máy chủ fal đã cấu hình, kể cả khi dùng `status_url` và `response_url`.
- Giá trên trang fal: 0,20 USD mỗi clip đến 40 giây; dài hơn tính 0,005 USD mỗi giây.

Hãy đối chiếu lại tài liệu trước khi code: https://fal.ai/models/fal-ai/latentsync/llms.txt và https://fal.ai/docs/documentation/model-apis/inference/queue

## 4. Chỗ dễ sai trong code hiện tại

1. **`/media` chỉ trả file `.mp4`** (`web.py`, hàm `media`), nên fal sẽ nhận 404 với MP3. Cần cho phép MP3 của nhánh B, tên ngẫu nhiên khó đoán, đúng Content-Type (`TYPES` chưa có `.mp3`). Xóa file tạm khi đã ghép xong.
2. **Link `/media` có thể bị từ chối.** Facebook từng báo lỗi 403 robots.txt với link này. Nếu fal cũng không tải được, hãy dùng cách tải file lên kho của fal theo tài liệu chính thức.
3. **Code phân loại nội dung bằng `"scenes" in script` và `"muse" in script`.** Kịch bản nhánh B cũng có cảnh, nên dễ bị đưa nhầm vào luồng dựng của nhánh A. Rà `retry_content`, `edit_script`, `pending_renders`, `recover` trong `service.py` và `steps`, `detail`, `ideas`, `muse_page`, `muse_retry_cost` trong `portal.py`. Nên có trường loại rõ ràng.
4. **Bảng `muse` đang hiểu là một video cho mỗi nội dung.** Nhánh B cần nhiều clip, mỗi cảnh một trạng thái. Nên có bảng riêng theo cảnh: số thứ tự, file MP3, số giây, mã Muse, clip gốc, URL của fal, clip đã khớp miệng, trạng thái, lỗi.
5. **`MUSE_MAX_PER_DAY` đang đếm theo video, mặc định 3.** Nhánh B tạo nhiều clip cho một video nên cần hạn mức riêng. Kiểm tra đủ hạn mức cho toàn bộ cảnh **trước khi** gửi lệnh đầu tiên.
6. **`recover()` phải xử lý được khi ứng dụng khởi động lại giữa chừng** ở mọi bước của nhánh B.
7. **Ghép FFmpeg không được làm `/api/muse/tick` bị treo.** Chạy nền và dùng `render_lock` như hiện nay.

## 5. Quy tắc nghiệp vụ

Mã lớn nhất hiện có trong `docs` là BR41, hãy đánh số tiếp.

- Phải xác nhận phí trước khi chạy. Phí ước tính = số giây Muse × 0,08 USD + số cảnh khớp miệng × 0,20 USD, chưa gồm Claude và ElevenLabs. Số cảnh và số giây chỉ biết chắc sau khi có giọng, nên phải có trần tổng số giây và số cảnh.
- Giữ tinh thần BR29 cho cả Muse và fal: **không tự gửi lại lệnh tính tiền** khi mất phản hồi. Lưu dấu "đang gửi" trước khi gọi; không rõ kết quả thì dừng và báo người dùng.
- Đã có mã lệnh thì kiểm tra lại miễn phí, không tạo lệnh mới (như BR30).
- Thử lại chỉ làm lại cảnh bị lỗi, không trả tiền lại cho cảnh đã xong.
- Video nhánh B luôn gắn nhãn AI và phải duyệt trước khi đăng.
- Nhánh B không tự chạy theo nhịp 30 phút của `/api/generate`; chỉ chạy khi người dùng bấm.

## 6. Phạm vi sửa

| Nơi | Việc |
|---|---|
| `app/autopost/` | Thêm module gọi fal (theo mẫu `muse.py`). Sửa `ai.py`, `core.py` (`Config`, schema, tương thích database cũ), `service.py`, `video.py`, `web.py` |
| `settings.py` | Thêm `FAL_KEY` (loại secret) và hạn mức nhánh B, thêm nhóm cấu hình. Không cho sửa địa chỉ API trên web |
| `portal.py`, `static/` | Trang tạo video nhân vật nói, tiến độ từng cảnh, nút thử lại, nhãn trạng thái mới |
| `perms.py` | Quyền tạo video nhánh B, mặc định tắt với người dùng thường như `muse.create`. Thử lại có phí cũng phải kiểm tra quyền này |
| `explain.py` | Dịch lỗi fal.ai và LatentSync sang câu dễ hiểu |
| `.env.example` | Thêm biến mới, không có giá trị thật |
| `n8n/` | Dùng lại `/api/muse/tick` thì không cần sửa workflow |
| `docs/` | Cập nhật 01, 02, 04, 05, 06, 07 và README |

Giữ nguyên trang tạo video Muse từ mô tả hiện có. Chỉ bỏ khi tôi yêu cầu.

## 7. Kiểm thử

Chạy: `python -m unittest discover -s tests -v`. Ở commit `3f5bec4`, cả 171 test đều đạt. Các test này phải tiếp tục đạt.

Thêm test với dịch vụ giả lập (mở rộng lớp `Fake` trong `tests/test_system.py`), FFmpeg thật:

- Chạy trọn nhánh B nhiều cảnh, có cả cảnh khớp miệng và không khớp miệng, đến `review`.
- Cảnh `lipsync: false` không gọi fal.
- Giọng ngắn hơn 4 giây; giọng dài vượt giới hạn 30 giây của Muse.
- fal trả `COMPLETED` nhưng có lỗi; mất phản hồi khi gửi; lỗi 401, 429, 500.
- Khởi động lại giữa chừng không gửi trùng lệnh tính tiền.
- Thử lại chỉ chạy cảnh lỗi.
- `FAL_KEY` không lộ trên trang, trong nhật ký, hay khi tải file từ máy chủ khác.
- Nhánh A vẫn chạy khi nhánh B lỗi hoặc thiếu khóa, và ngược lại.
- Mở được database của bản cũ.

## 8. Thứ tự làm

1. Đọc code, nêu kế hoạch ngắn và những điểm chưa rõ. **Chờ tôi đồng ý rồi mới code.**
2. Viết script nhỏ nhận link một clip và một file MP3, gọi LatentSync rồi tải kết quả, để tôi thử chất lượng tiếng Việt. Không tự chạy bằng khóa thật.
3. **Dừng lại chờ tôi xác nhận chất lượng.** Nếu không đạt, ta sẽ đổi dịch vụ, nên phần gọi khớp miệng phải tách riêng để thay được.
4. Làm phần xử lý và test, sau đó đến portal, cuối cùng là tài liệu.
5. Làm trên nhánh git riêng và mở pull request. Không đẩy thẳng vào `main`, không tự triển khai lên VPS.

Không đưa khóa API, token hay mật khẩu vào code, test, log hoặc tài liệu.

## 9. Cần hỏi lại tôi

- Giọng: dùng giọng chung trong Cấu hình hay chọn riêng cho từng video? Bản đầu nên dùng giọng chung.
- Giữ mặt nhân vật giống nhau giữa các cảnh: chỉ lặp mô tả, hay gửi thêm ảnh tham chiếu? Code hiện chỉ gửi mô tả. Kiểm tra tài liệu Muse về ảnh tham chiếu trước khi đề xuất.
- Trần số cảnh, tổng số giây và số video nhánh B mỗi ngày.
