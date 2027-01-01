---
name: social-video-autopost
description: Thiết kế và xây dựng hệ thống tự động sản xuất và đăng video lên Facebook (Reels), TikTok, Instagram (Reels) bằng n8n kết hợp mô hình AI (kịch bản, giọng đọc, hình/video, phụ đề, caption). Dùng skill này mỗi khi người dùng nói về đăng video tự động, auto post / lên lịch đa nền tảng, workflow n8n cho mạng xã hội, "kênh faceless", pipeline content AI, TikTok Content Posting API, Instagram/Facebook Graph API để đăng Reels, hoặc hỏi vì sao bài đăng tự động bị lỗi hay chỉ hiện riêng tư, kể cả khi họ không nhắc tới chữ "kiến trúc".
---

# Hệ thống đăng video tự động: n8n + AI → Facebook, TikTok, Instagram

Mục tiêu là một hệ thống chạy được lâu dài: không đăng trùng, không đăng nội dung chưa duyệt, không vi phạm điều kiện API, và biết rõ chi phí mỗi video. Phần khó nhất không phải gọi AI mà là **quyền đăng bài** và **xử lý lỗi**, nên làm rõ hai phần này trước.

Trả lời bằng ngôn ngữ của người dùng.

## Tài liệu kèm theo (đọc khi cần)

| File | Đọc khi |
|---|---|
| `references/platforms.md` | Làm phần đăng bài, quyền, giới hạn, xử lý lỗi nền tảng |
| `references/n8n-workflows.md` | Thiết kế hoặc dựng workflow, cơ sở dữ liệu, triển khai |
| `references/ai-models.md` | Chọn mô hình, viết prompt/API, ước tính chi phí |
| `scripts/check_video.py` | Kiểm tra file video trước khi đăng (cần `ffprobe`) |

Số liệu trong `references/` được kiểm tra ngày **2027-01-01**. API mạng xã hội và mô hình AI đổi nhanh: trước khi viết cấu hình thật, mở lại trang tài liệu chính thức (URL ghi trong file) và nói rõ điểm nào đã đổi.

## Bước 1: Hỏi những gì quyết định kiến trúc

Chỉ hỏi phần chưa biết, gộp trong một lượt. Nếu người dùng muốn làm ngay, tự giả định và ghi rõ giả định.

1. **Đăng cho ai?** Tài khoản của chính mình/nhóm mình, hay sản phẩm cho khách hàng bên ngoài kết nối tài khoản của họ. Câu này quyết định đường đăng TikTok.
2. **Nguồn video:** video có sẵn, quay sẵn cần dựng lại, hay AI tạo từ đầu.
3. **Số lượng:** video/ngày/tài khoản, số tài khoản.
4. **Duyệt:** người duyệt từng video hay chỉ duyệt mẫu.
5. **Ngân sách** mỗi tháng, ngôn ngữ nội dung, nơi chạy (VPS có Docker hay n8n Cloud).

## Bước 2: Chọn đường đăng cho từng nền tảng

Làm trước khi thiết kế phần còn lại, vì có thể làm đổi cả dự án.

| Nền tảng | Đường mặc định | Điều phải nói với người dùng |
|---|---|---|
| Facebook | Page Reels Publishing API | Chỉ đăng lên Page, không đăng lên trang cá nhân |
| Instagram | Content Publishing API | Cần tài khoản chuyên nghiệp (Business/Creator) |
| TikTok | Tùy câu 1, xem dưới | App chưa audit chỉ đăng được chế độ riêng tư |

**TikTok.** Hướng dẫn của TikTok coi công cụ "chỉ để đăng lên tài khoản của bạn hoặc nhóm bạn" là **không được chấp nhận** khi audit Direct Post, và yêu cầu người dùng tự chọn quyền riêng tư, đồng ý trước mỗi lần đăng. Vì vậy:

- Đăng cho tài khoản của mình: đừng hứa đăng công khai tự động 100% qua app riêng. Đề xuất (a) dịch vụ đăng bài đã qua audit, gọi bằng HTTP Request, hoặc (b) đẩy video vào hộp nháp TikTok (scope `video.upload`) rồi người dùng bấm đăng trong app.
- Làm sản phẩm cho khách hàng: dùng Direct Post, xây màn hình đăng đúng yêu cầu UX và lên kế hoạch audit.

Không đề xuất giả lập trình duyệt hoặc bot bấm nút để né API: vi phạm điều khoản và dễ mất tài khoản.

## Bước 3: Kiến trúc tham chiếu

```mermaid
flowchart LR
  A[Nguồn ý tưởng] --> B[W1 Kịch bản<br/>LLM]
  B --> C[W2 Sản xuất<br/>TTS, hình/video, phụ đề]
  C --> R[Dịch vụ render<br/>FFmpeg]
  R --> S[(Object storage<br/>HTTPS công khai)]
  S --> Q[W3 QA + duyệt]
  Q --> D[W4 Điều phối lịch]
  D --> F[Facebook]
  D --> I[Instagram]
  D --> T[TikTok]
  F & I & T --> M[W5 Số liệu] --> A
  DB[(Postgres)] --- B & C & Q & D
  E[W0 Lỗi + cảnh báo, làm mới token]
```

Các nguyên tắc, kèm lý do:

- **Trạng thái nằm trong Postgres, không nằm trong execution của n8n.** Execution có thể chết giữa chừng; database cho phép chạy tiếp đúng chỗ.
- **Tách sản xuất khỏi đăng bài.** AI lỗi không làm trễ lịch đăng video đã duyệt, và đăng lại không tốn tiền tạo lại.
- **Mỗi (nội dung, nền tảng, tài khoản) là một job riêng** có khóa duy nhất. TikTok lỗi không kéo theo Facebook.
- **Không retry mù bước publish.** Request timeout có thể đã thành công. Lưu `container_id`/`publish_id`/`video_id` trước, hỏi trạng thái rồi mới quyết định gửi lại.
- **Cổng duyệt của người** trước khi đăng, ít nhất trong giai đoạn đầu. Nội dung AI có thể sai sự thật hoặc phạm bản quyền, và hậu quả rơi vào tài khoản người dùng.
- **Gắn nhãn AI** khi video do AI tạo: `is_aigc` (TikTok), `is_ai_generated` (Instagram, Facebook).
- **Render ở container riêng**, n8n chỉ gọi qua HTTP.

## Bước 4: Giao kết quả

Mặc định giao tài liệu thiết kế theo khung sau (bỏ mục không liên quan):

1. Giả định và phạm vi
2. Đường đăng từng nền tảng, rủi ro audit/quyền
3. Sơ đồ kiến trúc
4. Danh sách workflow n8n (trigger, node chính, đầu vào/ra, xử lý lỗi)
5. Schema database và vòng đời trạng thái
6. Mô hình AI theo từng khâu, lý do, phương án thay thế
7. Chi phí ước tính mỗi video và mỗi tháng (ghi công thức)
8. Triển khai (Docker Compose, bí mật, sao lưu, giám sát)
9. Lộ trình theo giai đoạn và tiêu chí nghiệm thu
10. Việc người dùng phải tự làm (tạo app, xác minh doanh nghiệp, xin quyền, audit)

Lộ trình nên đi từ nhỏ: (1) đăng video có sẵn lên Facebook và Instagram có duyệt tay, (2) thêm TikTok, (3) thêm AI viết kịch bản/caption, (4) thêm AI tạo giọng và hình, (5) vòng phản hồi số liệu. Làm phần đăng trước vì xin quyền mất thời gian nhất.

Nếu người dùng muốn file import vào n8n, dựng từng workflow một, và nói rõ JSON chưa được chạy thử nếu bạn không có n8n để thử.

## Bảo mật

Token và API key lưu trong n8n Credentials hoặc biến môi trường, đặt `N8N_ENCRYPTION_KEY` cố định và sao lưu nó. Không ghi token vào workflow JSON, log hay database dạng thô. Không yêu cầu người dùng dán khóa vào khung chat.
