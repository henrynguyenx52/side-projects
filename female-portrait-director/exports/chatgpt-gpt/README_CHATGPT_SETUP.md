# Hướng dẫn cài đặt & sử dụng Female Portrait Director trong ChatGPT App

Repo gốc `female-portrait-director` (53 file Markdown) được thiết kế cho Codex / Claude Code nên vượt quá giới hạn **20 file Knowledge** và **8.000 ký tự Instructions** của ChatGPT. Thư mục này đã đóng gói toàn bộ 20 phong cách (Routes), 7 lớp khí chất (Overlays), 6 công cụ (Tools) và quy tắc đạo diễn (Director Gate) thành **1 Custom GPT hoàn chỉnh** để dùng trực tiếp trong ChatGPT App (Web / macOS / iOS / Android).

---

## Cách 1: Tạo Custom GPT (Khuyên dùng — hỗ trợ tạo ảnh trực tiếp)

1. Mở **ChatGPT App** (hoặc `chatgpt.com`) → vào **Explore GPTs** → bấm **Create** (góc trên bên phải), chọn tab **Configure**.
2. Điền thông tin từ [GPT_METADATA.md](GPT_METADATA.md):
   - **Name**: `Female Portrait Director V1.6`
   - **Description**: `AI Portrait Photography Director & Image Generator with 20 curated styles, 7 temperament overlays, and reference-photo identity/outfit preservation.`
3. Mở file [gpt_instructions.txt](gpt_instructions.txt), copy toàn bộ nội dung dán vào ô **Instructions** (đã tối ưu dưới 8.000 ký tự).
4. Dán 4 câu gợi ý từ `GPT_METADATA.md` vào **Conversation starters**.
5. Ở mục **Knowledge**, bấm **Upload files** và chọn **toàn bộ 10 file `.md`** trong thư mục `knowledge/`.
6. Ở mục **Capabilities**:
   - Bật **Image Generation** (bắt buộc để tạo ảnh trực tiếp).
   - Có thể tắt Web Search và Code Interpreter.
7. Bấm **Create / Save** (chọn *Only me* hoặc *Anyone with the link*).

---

## Cách 2: Dùng với ChatGPT Projects (Nếu không tạo Custom GPT)

1. Tạo một **Project** mới trong ChatGPT App.
2. Vào **Project Instructions** → dán nội dung file [gpt_instructions.txt](gpt_instructions.txt).
3. Vào **Project Files** → upload toàn bộ 10 file trong `knowledge/`.
4. Bắt đầu chat trong Project và yêu cầu tạo ảnh bình thường.

---

## Cách sử dụng nhanh trong ChatGPT App

### 1. Tạo ảnh trực tiếp bằng câu mô tả ngắn (tiếng Việt / Anh / Trung đều được)
> "Tạo ảnh cô gái châu Á 25 tuổi phong cách Pháp lười biếng (French Lazy) trên ban công Paris buổi sáng, mặc sơ mi lụa trắng kem, ánh nắng dịu, tỉ lệ 3:4"

### 2. Tạo ảnh từ ảnh khuôn mặt / trang phục của bạn (Reference Image)
- Upload 1 tấm selfie (hoặc ảnh sản phẩm/váy áo) vào khung chat, sau đó nhắn:
> "Giữ nguyên khuôn mặt của tôi trong ảnh, tạo ảnh phong cách Hồng Kông cổ điển ngoài phố lúc hoàng hôn, áo blazer nâu, tỉ lệ 3:4"
- Hoặc thử đồ thương mại điện tử:
> "Giữ nguyên chiếc váy ở ảnh 2 và khuôn mặt ở ảnh 1, tạo ảnh người mẫu thương mại điện tử (ecommerce-tryon) ngoài trời sáng tự nhiên, không lệch màu"

### 3. Chỉ xuất Prompt chi tiết 5 đoạn (để dùng sang Midjourney / Flux / ComfyUI / Flow)
> "Xuất prompt chi tiết (không tạo ảnh): Phong cách `low-key-cinematic-photography`, bối cảnh tiệm sách cũ ban đêm, ánh đèn bàn ấm chiếu một bên mặt, tỉ lệ 9:16"

### 4. Xem danh sách 20 phong cách & hướng dẫn
> "Hướng dẫn sử dụng" hoặc "Help"
