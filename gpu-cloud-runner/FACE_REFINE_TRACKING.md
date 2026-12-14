# Face Restoration Tracking — MiniMax H3 Small-Face Identity Recovery

Tài liệu theo dõi thử nghiệm và tích hợp **3 phương pháp phục hồi danh tính khuôn mặt nhỏ** cho video toàn thân sinh từ MiniMax H3 trên GPU **NVIDIA L4 (24 GB VRAM)** và máy **Apple Silicon local**.

- **Video mẫu baseline:** `outputs/13-12-2026/13-12-2026-18-05/13-12-2026-18-13.mp4` (`640×1152`, 243 frames / 10.1s, 24 fps, không lời thoại, mặt gốc ~65–80 px).
- **Ảnh mặt tham chiếu:** `Clean Studio Beauty Headshot.png`.
- **Mục tiêu:** Giữ đúng danh tính khuôn mặt khi nhân vật đứng toàn thân + xoay nghiêng nhẹ (`00:06`) + tay chạm cằm (`00:09`), thời gian xử lý tăng thêm tối đa **~1.5–3 phút** trên L4 (hoặc <30s local), không lộ viền dán / trượt mặt (wobble).

---

## 1. Tổng quan 3 phương pháp đang theo dõi

| # | Phương pháp | Nền tảng / Repo | Thứ tự pipeline tối ưu | Thời gian dự kiến (clip 10s) | Model tải thêm | Trạng thái |
|---|---|---|---|---|---|---|
| **1** | **BSAI FaceRefine Longshot** | ComfyUI · [xm6018924/BSAI-ComfyUI-FaceRefine](https://github.com/xm6018924/BSAI-ComfyUI-FaceRefine) | `MiniMax H3` → BSAI → `RelayVSR X2` | ~3.3 phút (L4) | `face_yolov8m.pt` + `person_yolov8m-seg.pt` | **Đã loại & xoá code** *(nhiều lỗi tương thích ComfyUI 0.48, kết quả mờ/không cải thiện rõ)* |
| **2** | **H3 FaceRefine Plus (Mode V1 / V2)** | ComfyUI · [Carasibana/ComfyUI-H3-FaceRefine](https://github.com/Carasibana/ComfyUI-H3-FaceRefine) + [AnniCodex/ComfyUI-H3-FaceRefine-Plus](https://github.com/AnniCodex/ComfyUI-H3-FaceRefine-Plus) | `MiniMax H3` → **H3 FaceRefine Plus V1/V2** → `RelayVSR X2` | **~3.5 – 5.5 phút** (V1) / **~2.5 – 4 phút** (V2) trên L4 | 2 custom node repos; Mode V2 tải thêm `sam3.1_multiplex_fp16.safetensors` | **Đã tích hợp preset độc lập (`h3_facerefine_plus` · V1/V2)** |
| **3** | **FaceFusion 3.x · HyperSwap 256** *(Siêu nhanh / chạy local 0đ GPU)* | Local Apple Silicon CoreML / Cloud ONNX · [facefusion/facefusion](https://github.com/facefusion/facefusion) | `MiniMax H3` → `RelayVSR X2` → **HyperSwap 256 + Occlusion + GPEN/GFPGAN** | **~15 – 30 giây** (Mac local hoặc L4) | Đã có sẵn ~3 GB trong `facefusion/.assets/models` (`hyperswap_1a_256.onnx`, `gfpgan_1.4.onnx`, `xseg_1.onnx`); tùy chọn tải thêm `hyperswap_1b_256` + `gpen_bfr_512` | **Sẵn sàng test local** |

### Các phương pháp đã loại sau bước nghiên cứu
- **TIGER** (`arXiv:2606.24336`, ECCV 2026): Chưa public code và pretrained weights.
- **BFVR-STC** (CVPR 2025): Blind restoration (không nhận ảnh mặt tham chiếu) → không phục hồi được danh tính đã mất.
- **TaoMate-FVSR** (Alibaba): Tối ưu cho video có lời thoại (Audio-Guided), phải tải thêm ~15 GB model riêng ngoài hệ H3.
- **RG-FVR** (TUM): Repo research nền Wan 2.1, chưa có pipeline ComfyUI/stitch full-body hoàn chỉnh.

---

## 2. Cấu hình khuyến nghị cho từng phương pháp

### Phương pháp 1 — BSAI FaceRefine Longshot
- **Preset độc lập trong UI:** `BSAI FaceRefine · Longshot (Phục hồi mặt nhỏ · MiniMax H3)`
- **Tuỳ chọn tự động trong preset MiniMax H3:** `Phục hồi mặt sau khi tạo (FaceRefine)` → chạy trước `Auto-upscale` (`H3 → BSAI → RelayVSR X2 / RTX VSR`).
- **Thông số điểm ngọt (Longshot):**
  - `canvas_size`: `512` (mặt gốc ~70px phóng lên 512px đã tăng ~7×, giảm >2× token so với 768)
  - `crop_factor`: `3.5` (giảm độ phóng đại quá gắt ở cảnh toàn thân)
  - `small_face_denoise`: `0.40` (có thể dò `0.35` – `0.45`)
  - `blur_face_threshold`: `120`
  - `steps`: `4` với `minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors` (hoặc `8` với `turbo_8step` nếu muốn chi tiết cao hơn)
  - `person_fallback`: `true` (`person_yolov8m-seg.pt` giữ tracking ổn định ở cảnh xa)
  - `stage2_enable`: `false` (để RelayVSR X2 xử lý upscale tổng thể sau cùng)
  - `identity_ref_1`: ảnh headshot rõ mặt (`Clean Studio Beauty Headshot.png`)

### Phương pháp 2 — H3 FaceRefine Plus (Mode V1 / V2)
- **Khi nào kích hoạt:** Chỉ cần tích hợp nếu Phương pháp 1 (BSAI) gặp lỗi trượt viền mặt (wobble) lúc xoay nghiêng `00:06` hoặc lệch tông màu da ở cổ/cằm.
- **Thông số khuyến nghị (V1):**
  - Mode: `V1` (Flow Lock + Stitch Plus + Tone Match)
  - Ảnh tham chiếu: 2–3 ảnh cùng nhân vật (chính diện + nghiêng 3/4)
  - Canvas: `512` hoặc `640`, Turbo 4-step, `denoise = 0.35` (dò `0.30 – 0.42`)

### Phương pháp 3 — FaceFusion 3.x (`HyperSwap 256`)
- **Khi nào dùng:** Cần tốc độ cực nhanh (~20s) cho clip đứng chính diện, xoay nhẹ ≤35°, hoặc test miễn phí trên Mac Apple Silicon.
- **Thông số khuyến nghị:**
  - `--processors face_swapper face_enhancer`
  - `--face-swapper-model hyperswap_1a_256` (hoặc `hyperswap_1b_256`)
  - `--face-swapper-pixel-boost 512x512`
  - `--face-enhancer-model gpen_bfr_512` (hoặc `gfpgan_1.4`), `--face-enhancer-blend 45`
  - `--face-mask-types box occlusion` (tránh mặt đè lên ngón tay ở `00:09`)
  - Chạy **sau** `RelayVSR X2` để tận dụng mặt ~140px ở `1280×2304`.

---

## 3. Nhật ký chấm điểm & Benchmark thực tế

Thang điểm đánh giá (1–5): **Identity** (độ giống ảnh gốc), **Temporal** (không rung/nhấp nháy), **Blending** (viền cổ/tóc/tay tự nhiên), **Speed** (tổng thời gian xử lý).

| Ngày | Phương pháp | Input video & độ phân giải | Cấu hình chính | Thời gian chạy (s) | Peak VRAM (MiB) | Identity (1–5) | Temporal (1–5) | Blending (1–5) | Ghi chú / Output |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| 2026-12-13 | Baseline (MiniMax H3 CodecOPSD Extra) | `13-12-2026-18-13.mp4` (`640×1152`, 243f) | 6 steps, `drop_rate=68%`, no refine | 396.2 | — | 2 | 4 | 5 | Mặt nhỏ ~70px, mờ và lệch danh tính |
| 2026-12-13 | #1 BSAI FaceRefine Longshot (Lần 1) | `13-12-2026-18-13.mp4` (`640×1152`) | `canvas=512`, `crop=3.5`, `denoise=0.40`, `small_face=1.0` (bị auto-clamp `0.40` → thực `0.16`), 4 steps | 202.4 | 22038 | 2 | 5 | 5 | Chạy sạch 243/243f nhưng denoise thực chỉ `0.16` nên gần như chưa đổi mặt (`20-13.mp4`) |
| — | #1 BSAI FaceRefine Longshot (Lần 2) | `13-12-2026-18-13.mp4` | `canvas=512`, `crop=2.5`, `denoise=0.45`, `small_face=0.99`, `blur_thresh=40`, 4 steps | _chờ test_ | _chờ test_ | — | — | — | Tắt auto-clamp `0.40`, tăng tỉ lệ mặt ~40% ô crop |
| — | #3 FaceFusion HyperSwap 256 | `13-12-2026-18-13.mp4` (hoặc bản RelayVSR X2) | `hyperswap_1a/1b_256`, `boost=512`, `blend=45`, `box+occlusion` | _chờ test_ | _local/L4_ | — | — | — | Test nhanh local |
| — | #2 H3 FaceRefine Plus V1 | `13-12-2026-18-13.mp4` | Mode V1, `denoise=0.35`, Flow Lock + Stitch Plus + Tone Match | _chờ test_ | _chờ test_ | — | — | — | Dự phòng nếu #1 wobble/lệch màu |

---

## 4. Checklist quyết định chốt phương án

- [x] Nghiên cứu & lọc từ 7 phương pháp + các lựa chọn ngoài danh sách xuống Top 3 thực chiến
- [x] Tạo tài liệu tracking `FACE_REFINE_TRACKING.md`
- [x] Test thực tế & loại bỏ **BSAI FaceRefine Longshot** (đã xoá toàn bộ code BSAI khỏi `gpu-cloud-runner`)
- [x] Tích hợp preset độc lập **H3 FaceRefine Plus (V1 / V2)** vào `gpu-cloud-runner`
- [ ] Chạy test thực tế H3 FaceRefine Plus V1 & V2 trên `13-12-2026-18-13.mp4` và điền bảng benchmark mục 3
- [ ] Quyết định chốt BSAI / HyperSwap hay tích hợp thêm H3 FaceRefine Plus V1
