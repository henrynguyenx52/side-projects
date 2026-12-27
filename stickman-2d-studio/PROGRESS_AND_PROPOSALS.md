# 2D Animation Studio (`stickman-2d-studio`) — Tiến Độ Đã Làm & Đề Xuất Tiếp Theo

> **Ngày cập nhật:** 2026-12-27  
> **Thư mục dự án:** `/Users/hungnguyen/Documents/side-projects/stickman-2d-studio`  
> **Stack lõi:** Remotion 4 (`1080×1920`, `30 fps`) + 2D SVG / PNG-tuber Sprites + Local Kokoro-82M TTS (CPU) + Rhubarb Lip Sync `v1.14.0` + FFmpeg (`$0` GPU).

---

## Phần I — Những Gì Đã Hoàn Thành

### 1. Bốn Video MP4 Thành Phẩm Đã Render & Kiểm Tra (Hình + Tiếng)

| # | Video | Phong cách | Thời lượng | Dung lượng | Thời gian render (Mac CPU) | Kịch bản |
|---|---|---|---|---|---|---|
| 1 | [stickman-bar-20s.mp4](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/out/stickman-bar-20s.mp4) | Stickman 2D SVG | 20.0s (600f) | 9.0 MB | `16s` | `"Work smart, not hard"` ([demo-20s.json](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/scripts/demo-20s.json)) |
| 2 | [stickman-gym-30s.mp4](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/out/stickman-gym-30s.mp4) | Stickman 2D SVG | 30.0s (900f) | 13 MB | `20s` (+51s TTS/lip-sync) | `"My gym membership works"` ([gym-30s.json](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/scripts/gym-30s.json)) |
| 3 | [anime-pngtuber-gym-30s.mp4](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/out/anime-pngtuber-gym-30s.mp4) | **Anime PNG-tuber** (minh họa chi tiết + miệng Rhubarb) | 30.0s (900f) | 10 MB | `30s` | `"My gym membership works"` ([gym-30s.json](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/scripts/gym-30s.json)) |
| 4 | [anime-svg-gym-30s.mp4](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/out/anime-svg-gym-30s.mp4) | **Anime 2D Vector / Chibi** (100% SVG, 6 dáng tay) | 30.0s (900f) | 14 MB | `20s` | `"My gym membership works"` ([gym-30s.json](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/scripts/gym-30s.json)) |

---

### 2. Pipeline Audio + Lip-Sync Tự Động (`$0` GPU)
- **Script tự động hóa:** [build-timeline.mjs](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/scripts/build-timeline.mjs)
  - Đọc kịch bản JSON (`demo-20s.json` hoặc `gym-30s.json`).
  - Chạy **Kokoro-82M ONNX (q8, CPU)** cục bộ (giọng `am_adam` cho Sam, `am_michael` cho Leo), tự cắt khoảng lặng thừa và chuẩn hóa âm lượng bằng FFmpeg (`loudnorm=I=-19:TP=-2:LRA=7`).
  - Chạy **Rhubarb Lip Sync v1.14.0** (`/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/tools/rhubarb/rhubarb`) với `--extendedShapes GHX` + transcript để sinh 9 viseme (`A`–`H`, `X`) khớp từng âm tiết.
  - Tổng hợp nhạc nền bar nhẹ (`public/audio/bgm-pad.wav`) và xuất [timeline.json](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/src/data/timeline.json) kèm timing từng từ cho phụ đề highlight.
- **Tốc độ tái sử dụng:** Đổi kịch bản mới 30s chỉ mất **~50s** sinh TTS/lip-sync + **20–30s** render MP4 (**~1.2 phút/video**, ~0 token, `$0` GPU).

---

### 3. Bộ Asset Hình Ảnh & Character Sheet Đã Tạo (Nano Banana + Python Cutout)
- **Bối cảnh quán bar:**
  - Phong cách hoạt hình 2D (Stickman): [bar-bg.png](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/bar-bg.png)
  - Phong cách Anime slice-of-life (9:16): [anime-bar-bg.jpg](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime/anime-bar-bg.jpg)
- **Bộ Character Sheet anime chuẩn TV slice-of-life (toàn thân trước/sau + 4 biểu cảm):**
  - **Sam** (tóc nâu rối, hoodie xanh navy): [sheet-sam.jpg](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime/sheet-sam.jpg)
  - **Leo** (tóc đen, đeo kính, sơ mi xanh + cà vạt đỏ rượu): [sheet-leo.jpg](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime/sheet-leo.jpg)
- **Tách sprite PNG-tuber tự động:** [extract-anime-sprites.py](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/scripts/extract-anime-sprites.py)
  - Cắt 8 sprite biểu cảm trong suốt (border flood-fill bảo toàn áo trắng & mắt trắng) + xóa sạch miệng tĩnh gốc theo màu da xung quanh + đo tọa độ miệng `(mouthX, mouthY)` và tọa độ ghế bar:
    - Sam: [sam_neutral.png](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime/pngtuber/sam_neutral.png), [sam_squint.png](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime/pngtuber/sam_squint.png), [sam_shocked.png](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime/pngtuber/sam_shocked.png), [sam_annoyed.png](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime/pngtuber/sam_annoyed.png)
    - Leo: [leo_smug.png](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime/pngtuber/leo_smug.png), [leo_neutral.png](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime/pngtuber/leo_neutral.png), [leo_angry.png](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime/pngtuber/leo_angry.png), [leo_wink.png](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime/pngtuber/leo_wink.png)

---

### 4. Các Component & Remotion Composition Đã Xây Dựng
- [Root.tsx](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/src/Root.tsx) — đăng ký 3 composition dùng chung `timeline.json`: `StickmanBarDemo`, `AnimePngTuberDemo`, `AnimeSvgDemo`.
- [Stickman.tsx](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/src/components/Stickman.tsx) & [StickmanBarDemo.tsx](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/src/compositions/StickmanBarDemo.tsx) — rig người que 2D (6 pose tay × 6 biểu cảm × 9 viseme + chớp mắt + virtual camera `wide`/`left`/`right`).
- [AnimeMouth.tsx](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/src/components/AnimeMouth.tsx) — bộ 9 viseme miệng anime Rhubarb dùng chung cho cả PNG-tuber và SVG Anime.
- [AnimePngTuberChar.tsx](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/src/components/AnimePngTuberChar.tsx) & [AnimePngTuberDemo.tsx](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/src/compositions/AnimePngTuberDemo.tsx) — sân khấu Visual Novel / PNG-tuber (xóa phông nền bar, quầy bar tiền cảnh che gọn chân ngực, bật sáng & nhún nhân vật đang nói, lip-sync khớp miệng).
- [AnimeVectorChar.tsx](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/src/components/AnimeVectorChar.tsx) & [AnimeSvgDemo.tsx](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/src/compositions/AnimeSvgDemo.tsx) — rig anime chibi 100% SVG ngồi ghế bar, đủ 6 dáng tay, mắt anime highlight + chớp mắt + gân nổi/giọt mồ hôi.
- [Captions.tsx](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/src/components/Captions.tsx) — tiêu đề bo tròn phía trên & phụ đề highlight từng từ phía dưới.

---

### 5. So Sánh Nhanh 3 Style Đã Kiểm Chứng

| Tiêu chí | Stickman SVG | Anime PNG-tuber | Anime SVG Chibi |
|---|---|---|---|
| **Độ đẹp / thẩm mỹ** | Hài tối giản | **Cao nhất** (chuẩn anime TV/Visual Novel) | Dễ thương, hoạt hình tối giản |
| **Cử động tay / toàn thân** | Toàn thân ngồi ghế + 6 pose tay | Bán thân sau quầy bar + đổi 4 biểu cảm + nhún nói | Toàn thân ngồi ghế + 6 pose tay |
| **Tốc độ render 30s (CPU)** | `20s` | `30s` | `20s` |
| **Chi phí GPU / API mỗi tập** | `$0` | `$0` (sau khi có sheet) | `$0` |

> **Kết luận về AI Video Diffusion (Wan / MiniMax H3 / SCAIL-2):** Với dạng clip đối thoại hài 2D (như các Reel stickman/anime), pipeline 2D Remotion + TTS + Rhubarb nhanh hơn gấp nhiều lần, nét vẽ sắc 100%, không flicker/lệch mặt, và chi phí `$0` GPU. AI Video chỉ nên dùng khi cần shot hành động 3D/phức tạp (chạy, đánh nhau, xoay 360°).

---

## Phần II — Những Gì Đang Đề Xuất Tiếp Theo (Proposals)

### Đề Xuất 1 (Trọng tâm): Nâng Cấp Anime Toàn Thân + Cử Động Mượt

Có 4 phương án tùy theo mức độ đầu tư ban đầu và độ mượt mong muốn:

| Phương án | Cơ chế kỹ thuật | Độ mượt | Độ đẹp nét anime | Tự động hóa | Render 30s |
|---|---|---|---|---|---|
| **1A. Cutout Rig toàn thân theo khớp *(Khuyên dùng)*** | Tách nhân vật anime ngồi ghế thành ~10–12 part PNG có khớp xoay (`đầu`, `thân+chân`, `cánh tay trên`, `cẳng tay`, `bàn tay`) và nội suy góc xoay bằng `spring()` trong Remotion | **Cao** (xoay vai/khuỷu/cổ mượt 30–60fps) | Cao | Cao (làm 1 lần/nhân vật, dùng mãi) | ~25–30s CPU (`$0`) |
| **1B. Full-body Pose Swap + Đầu tách rời *(Nhanh nhất)*** | Sinh 3–4 tư thế ngồi ghế toàn thân (khoanh tay, chỉ tay, giải thích, nhún vai) từ cùng Character Sheet + tách đầu riêng chạy biểu cảm & lip-sync + squash-stretch khi đổi pose | Khá (kiểu *limited animation* anime TV) | **Rất cao** (nếp áo & bàn tay tự nhiên) | Rất cao (~10–15p/nhân vật) | ~25–30s CPU (`$0`) |
| **1C. Live2D Cubism / Rive nhúng Remotion** | Chạy Live2D Web SDK hoặc `@rive-app/canvas` trong Remotion, drive trục `AngleX/Y`, `MouthOpen`, `EyeOpen`, `Arm` theo từng frame | **Rất cao** (mesh 2.5D kiểu VTuber) | Rất cao | Thấp (cần rig tay bằng Editor hoặc mua model `~$20–$100`) | ~30–45s CPU (`$0`) |
| **1D. Hybrid AI Video (Wan-Animate-2 / Wan2.2-I2V / Kling)** | Giữ Remotion cho cảnh thoại; chỉ chèn shot AI Video 3–5s khi cần hành động phức tạp (đứng dậy đi lại, nhảy, quay lưng) | Tự do động tác | Dễ nhấp nháy nét khi thoại dài | Cao | Vài phút + tốn GPU |

**Lộ trình triển khai đề xuất nếu chọn 1A hoặc 1B (ngay trên cặp Sam & Leo):**
1. Sinh sprite toàn thân ngồi ghế bar cho Sam & Leo (tham chiếu trực tiếp [sheet-sam.jpg](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime/sheet-sam.jpg) và [sheet-leo.jpg](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime/sheet-leo.jpg)).
2. Tách nền + tách khớp (1A) hoặc tách thân/đầu (1B) bằng script Python, ghép khớp với [anime-bar-bg.jpg](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime/anime-bar-bg.jpg).
3. Thêm **Auto-Blink (chớp mắt tự động)** cho các sprite anime PNG bằng lớp mí mắt đồng màu da (hoặc swap ảnh nhắm mắt).
4. Tạo composition `AnimeFullBodyDemo` và render test trên cùng kịch bản 30s để so sánh trực tiếp.

---

### Đề Xuất 2: Nâng Cấp Nhỏ Cho Bản PNG-tuber Hiện Tại (Nhanh — 10 phút)
- Thêm **chớp mắt tự động** định kỳ (3–4s/lần) cho Sam & Leo trong [AnimePngTuberChar.tsx](/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/src/components/AnimePngTuberChar.tsx).
- Thêm hiệu ứng biểu cảm anime nổi (gân tức giận `💢`, giọt mồ hôi 💧, vệt lấp lánh ✨) đồng bộ theo `emotion` trong `timeline.json`.
- Thêm 2 ly đồ uống / đạo cụ nhẹ trên quầy bar tiền cảnh để khung hình sống động hơn.

---

### Đề Xuất 3: Mở Rộng Sản Xuất Hàng Loạt & Tiếng Việt
1. **Hỗ trợ kịch bản Tiếng Việt:** Tích hợp TTS tiếng Việt cục bộ đã có sẵn trong workspace (`VieNeu-TTS` hoặc `VoiceStudio`) + chạy Rhubarb với bộ nhận diện ngữ âm `-r phonetic` để làm clip hài anime/stickman tiếng Việt.
2. **Thư viện nhiều bối cảnh (Scene Templates):** Thêm bối cảnh văn phòng (sếp–nhân viên như Reel mẫu đầu tiên), quán cà phê, lớp học, với file cấu hình anchor riêng cho từng nền.
3. **Batch Script Runner:** Một lệnh `node scripts/render-batch.mjs` nhận thư mục chứa nhiều file kịch bản `.json` và xuất tự động hàng loạt MP4 theo style được chọn (`stickman` / `anime-pngtuber` / `anime-fullbody`).
4. **Dọn file tạm trước khi chốt production:** Xóa `out/verify_frames/`, `out/verify_anime_svg/`, `out/verify_anime_png/`, `public/assets/anime/pngtuber/_debug_contact.png` khi không cần debug nữa.

---

## Phụ Lục — Lệnh Chạy Lại Nhanh

```bash
cd /Users/hungnguyen/Documents/side-projects/stickman-2d-studio

# 1. Sinh TTS + Rhubarb lip-sync + timeline từ kịch bản JSON bất kỳ
node scripts/build-timeline.mjs --script scripts/gym-30s.json

# 2. Render theo 1 trong 3 style có sẵn (hoặc cả 3)
npx remotion render src/index.ts StickmanBarDemo   out/stickman-gym-30s.mp4       --codec=h264
npx remotion render src/index.ts AnimePngTuberDemo out/anime-pngtuber-gym-30s.mp4 --codec=h264
npx remotion render src/index.ts AnimeSvgDemo      out/anime-svg-gym-30s.mp4      --codec=h264
```
