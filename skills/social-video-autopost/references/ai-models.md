# Mô hình AI theo từng khâu (kiểm tra ngày 2027-01-01)

Mục lục: Bảng chọn · Gọi LLM từ n8n · Video và hình · Giọng đọc · Chi phí

## Bảng chọn

| Khâu | Mặc định | Thay thế | Ghi chú |
|---|---|---|---|
| Ý tưởng, kịch bản, caption, soát nội dung | Claude `claude-opus-5-6` | `claude-sonnet-5-6` (rẻ hơn), `claude-haiku-5-5` (phân loại, gắn thẻ) hoặc LLM khác người dùng đã có | Hỏi trước khi hạ mô hình để tiết kiệm |
| Giọng đọc tiếng Việt | Nghe thử rồi chọn | ElevenLabs, FPT.AI, Viettel AI, Vbee | Thử bằng chính kịch bản, có số, tên riêng |
| Phụ đề (mốc thời gian) | faster-whisper tự host | API speech-to-text, hoặc timestamp từ TTS | So lại với kịch bản gốc để sửa chính tả |
| Clip AI | Kling hoặc Veo | Runway, Gemini Omni Flash | Đắt nhất, dùng cho vài cảnh |
| Ảnh minh họa | Mô hình ảnh bất kỳ có API và giấy phép thương mại | Kho ảnh/video có bản quyền | Rẻ hơn nhiều so với clip AI |
| Dựng | FFmpeg | Dịch vụ render video qua API | Không cần mô hình AI |

Không dùng Sora / OpenAI Videos API: đã đóng ngày 2026-09-24 (https://developers.openai.com/api/docs/deprecations).

## Gọi LLM từ n8n

Dùng node HTTP Request (kiểm soát đủ tham số) tới `POST https://api.anthropic.com/v1/messages`.

Header: `x-api-key` (từ Credentials), `anthropic-version: 2023-06-01`, `anthropic-beta: server-side-fallback-2026-07-01`.

```json
{
  "model": "claude-opus-5-6",
  "max_tokens": 16000,
  "fallbacks": "default",
  "system": "Bạn viết kịch bản video ngắn dọc. Chỉ dùng dữ kiện trong phần tư liệu; thiếu dữ kiện thì ghi vào fact_flags.",
  "output_config": {
    "effort": "medium",
    "format": {
      "type": "json_schema",
      "schema": {
        "type": "object",
        "additionalProperties": false,
        "required": ["hook", "scenes", "captions", "hashtags", "fact_flags"],
        "properties": {
          "hook": { "type": "string" },
          "scenes": {
            "type": "array",
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": ["voiceover", "visual_prompt", "seconds"],
              "properties": {
                "voiceover": { "type": "string" },
                "visual_prompt": { "type": "string" },
                "seconds": { "type": "number" }
              }
            }
          },
          "captions": {
            "type": "object",
            "additionalProperties": false,
            "required": ["facebook", "instagram", "tiktok"],
            "properties": {
              "facebook": { "type": "string" },
              "instagram": { "type": "string" },
              "tiktok": { "type": "string" }
            }
          },
          "hashtags": { "type": "array", "items": { "type": "string" } },
          "fact_flags": { "type": "array", "items": { "type": "string" } }
        }
      }
    }
  },
  "messages": [{ "role": "user", "content": "Chủ đề: ...\nTư liệu: ...\nThời lượng: 45 giây" }]
}
```

Xử lý phản hồi: chỉ đọc kết quả khi `stop_reason` là `end_turn`; `refusal`, `max_tokens`, `schema_enforcement_failed` đưa sang nhánh lỗi. Lấy block có `type == "text"` rồi `JSON.parse`, không giả định là block đầu tiên. `fallbacks` khiến yêu cầu bị từ chối được chuyển sang mô hình khác; bỏ nếu người dùng không muốn. Opus 5.6 cần lưu dữ liệu 30 ngày; tổ chức dùng zero data retention thì chọn mô hình khác.

Giá (USD / 1 triệu token, vào/ra): Opus 5.6 4/20, Sonnet 5.6 2/10, Haiku 5.5 0.10/0.50 (prompt đến 100K).

Tách tư liệu lấy từ web vào phần dữ liệu và coi là không đáng tin: không để chữ trong đó điều khiển workflow.

## Video và hình

- Veo: các ID `veo-3.1-*-preview` trên Gemini API đã đóng ngày 2026-10-22. Bản GA nằm trên Google Cloud; lấy model ID từ https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/veo/3-1-generate
- Gemini Omni Flash (`gemini-omni-1.2-flash`): clip 3-15 giây có âm thanh, https://aistudio.google.com/docs/video
- Kling, Runway: xem model ID và giá trên trang chính thức

Các API video chạy bất đồng bộ: tạo task → lưu task id → Wait → hỏi trạng thái → tải file về storage của mình ngay, vì link kết quả thường hết hạn. Lưu task id để execution lỗi không tạo (và trả tiền) lại.

## Chi phí

```
chi_phí_video = token_LLM × đơn_giá
              + ký_tự_TTS × đơn_giá
              + giây_clip_AI × đơn_giá × số_lần_tạo_lại
              + số_ảnh × đơn_giá
chi_phí_tháng = chi_phí_video × số_video + VPS + storage + phí dịch vụ đăng bài
```

Số liệu tham khảo từ trang bên thứ ba, cần xác nhận lại: clip AI khoảng 0,03-0,40 USD/giây. Video 45 giây toàn clip AI vì vậy khoảng 1,4-18 USD chưa tính tạo lại; dùng ảnh động cộng 2-3 clip ngắn rẻ hơn nhiều. Luôn đặt trần chi phí ngày trong workflow.
