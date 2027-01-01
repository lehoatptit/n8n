# Workflow n8n, dữ liệu, triển khai (kiểm tra ngày 2027-01-01)

Mục lục: Lưu ý n8n 3 · Database · Workflow · Triển khai

## Lưu ý n8n 3.x

Nguồn: https://docs.n8n.io/changelog/v30-breaking-changes

- Tự host bắt buộc dùng Docker (không còn `npm`/`npx`)
- AI Agent phiên bản 1 đã bỏ; dùng Tools Agent bản mới
- Code node mặc định hết giờ sau 60 giây: việc nặng đưa sang dịch vụ render
- Bỏ Function, Cron, Interval, node OpenAI cũ. Dùng Code và Schedule Trigger
- Execute Command bị tắt mặc định từ 2.0; đừng thiết kế quanh nó
- Community node chưa xác minh bị tắt mặc định; ưu tiên HTTP Request

## Database

```sql
create table content (
  id uuid primary key default gen_random_uuid(),
  topic text not null,
  script jsonb,
  video_url text,
  ai_generated boolean not null default true,
  status text not null default 'idea'
    check (status in ('idea','scripted','rendering','review','approved','rejected','failed')),
  cost_usd numeric(10,4) not null default 0,
  created_at timestamptz not null default now()
);

create table account (
  id uuid primary key default gen_random_uuid(),
  platform text not null check (platform in ('facebook','instagram','tiktok')),
  external_id text not null,
  credential_ref text not null,
  unique (platform, external_id)
);

create table publish_job (
  id uuid primary key default gen_random_uuid(),
  content_id uuid not null references content(id),
  account_id uuid not null references account(id),
  caption text not null,
  options jsonb not null default '{}',   -- quyền riêng tư, công tắc người dùng đã chọn
  scheduled_at timestamptz not null,
  status text not null default 'queued'
    check (status in ('queued','claimed','processing','published','failed','needs_check')),
  platform_ref text,                     -- container_id / publish_id / video_id
  post_id text,
  attempts int not null default 0,
  claimed_at timestamptz,
  last_error text,
  unique (content_id, account_id)
);
```

Nhận job mà không bị hai execution cùng lấy:

```sql
update publish_job set status='claimed', claimed_at=now(), attempts=attempts+1
where id in (
  select j.id from publish_job j join content c on c.id=j.content_id
  where j.status='queued' and j.scheduled_at<=now() and c.status='approved'
  order by j.scheduled_at
  for update of j skip locked
  limit 5
)
returning *;
```

Job ở `claimed`/`processing` quá 30 phút chuyển sang `needs_check`: hỏi trạng thái bằng `platform_ref` trước khi đưa về `queued`. Nếu không có `platform_ref` và không xác minh được, để người kiểm tra trên trang.

## Workflow

| Mã | Trigger | Các node chính | Kết quả |
|---|---|---|---|
| W0a Lỗi | Error Trigger | Ghi log → Telegram/Slack/email | Cảnh báo |
| W0b Token | Schedule (hằng ngày) | Postgres → HTTP refresh → cập nhật → cảnh báo sắp hết hạn | Token còn hạn |
| W1 Kịch bản | Schedule / Form / Sheet | Lấy ý tưởng → HTTP Request (LLM, JSON schema) → kiểm tra `stop_reason` → Postgres | `scripted` |
| W2 Sản xuất | Postgres poll / Execute Sub-workflow | TTS → hình/clip → STT lấy mốc phụ đề → HTTP tới dịch vụ render → upload storage | `review` |
| W3 Duyệt | Ngay sau W2 | Kiểm tra video → LLM soát nội dung → Telegram/Slack "gửi và chờ" hoặc Form → tạo `publish_job` | `approved` / `rejected` |
| W4 Điều phối | Schedule (mỗi 5 phút) | Câu SQL nhận job → Switch theo nền tảng → gọi sub-workflow | Job đang xử lý |
| W4-FB / IG / TT | Execute Sub-workflow | Các bước trong `platforms.md`, lưu `platform_ref` ngay, Wait + IF để poll có giới hạn | `published` / `failed` |
| W5 Số liệu | Schedule (hằng ngày) | Insights API → Postgres → tóm tắt cho W1 | Báo cáo |

Cấu hình chung:

- Mọi workflow đặt Error Workflow là W0a
- Bước đọc/tạo được bật Retry On Fail; bước publish thì không
- Poll bằng Wait node + bộ đếm, có số lần tối đa
- Xử lý hàng loạt bằng Loop Over Items để giữ dưới giới hạn tốc độ
- Duyệt qua Form phải hiện video, nickname tài khoản và các lựa chọn TikTok theo yêu cầu UX

## Triển khai

Các dịch vụ trong Docker Compose:

- `n8n` (ghim phiên bản, không dùng `latest`), `postgres`
- `redis` + `n8n-worker` khi cần chạy song song nhiều (queue mode)
- `render`: API nhỏ bọc FFmpeg, nhận danh sách asset, trả URL video
- reverse proxy có TLS cho webhook và OAuth callback
- object storage tương thích S3 (R2, S3) với domain riêng, dùng để xác minh với TikTok

Biến cần có: `N8N_ENCRYPTION_KEY`, `WEBHOOK_URL`, `GENERIC_TIMEZONE=Asia/Ho_Chi_Minh` (đổi theo người dùng), `GRAPH_API_VERSION`. Sao lưu Postgres và khóa mã hóa; giữ bản export workflow trong git (không kèm credential).

Nghiệm thu: chạy W4 hai lần song song không đăng trùng; tắt n8n giữa lúc đăng rồi bật lại không đăng trùng; token hết hạn tạo cảnh báo; video chưa duyệt không bao giờ được đăng.
