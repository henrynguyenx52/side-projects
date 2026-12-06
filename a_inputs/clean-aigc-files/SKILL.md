---
name: clean-aigc-files
description: >-
  Kiểm tra và xoá dấu vết AIGC (metadata C2PA/EXIF/PNG chunks/TC260, watermark
  ẩn trong pixel như SynthID, và watermark hiển thị) cho ảnh và video bằng
  workspace local `ai-watermark-cleaner`. Dùng khi user yêu cầu clean file,
  xoá AIGC, xoá watermark AI, strip metadata ảnh/video trong `a_inputs/` hoặc
  các thư mục dự án khác.
---

# Clean AIGC Files (Ảnh & Video)

Skill này hướng dẫn quy trình chuẩn để kiểm tra và làm sạch file ảnh/video sinh bởi AI (OpenAI/ChatGPT, Google/Gemini, Kling, Seedance/Jimeng, RunningHub...) tại workspace `/Users/hungnguyen/Documents/side-projects/ai-watermark-cleaner/`.

> [!NOTE]
> Bộ `awesome-short-drama-skills` chỉ có các skill de-AI cho *văn bản/kịch bản* (`humanizer`, `human-writing`, `sepia`), không chứa tool xoá AIGC cho ảnh/video. Công cụ xử lý ảnh/video thực tế nằm ở `ai-watermark-cleaner/`.

## Đường dẫn công cụ & thư mục làm việc

- **CLI wrapper:** `/Users/hungnguyen/Documents/side-projects/ai-watermark-cleaner/run.sh` (`remove-ai-watermarks`)
- **Script clean ảnh trên macOS (FLUX.2 Klein 4B):** `/Users/hungnguyen/Documents/side-projects/ai-watermark-cleaner/clean_klein.py`
- **Python venv:** `/Users/hungnguyen/Documents/side-projects/ai-watermark-cleaner/.venv/bin/python`
- **Model Draw Things mặc định:** `~/Library/Containers/com.liuliu.draw-things/Data/Documents/Models/flux_2_klein_4b_q6p.ckpt`
- **Thư mục input/output theo ngày:** `a_inputs/<dd-mm>/` -> xuất file sạch vào `a_inputs/<dd-mm>/cleaned/` với hậu tố `_clean`.

---

## Bước 1 — Kiểm tra file trước khi clean

Luôn chạy `identify` trước để biết file có C2PA, SynthID, TC260 hay không (tránh chạy lại lên file đã sạch hoặc file không cần can thiệp pixel):

```bash
/Users/hungnguyen/Documents/side-projects/ai-watermark-cleaner/run.sh identify "/path/to/file.png"
```

Kiểm tra riêng metadata (không sửa file):

```bash
/Users/hungnguyen/Documents/side-projects/ai-watermark-cleaner/run.sh metadata --check "/path/to/file.png"
```

---

## Bước 2 — Clean Ảnh

### Cách 1 (Khuyên dùng trên macOS Apple Silicon): Two-stage Klein (`clean_klein.py`)

`remove-ai-watermarks invisible` cho ảnh chỉ hỗ trợ GPU NVIDIA CUDA (`qwen-zimage`/`sdxl-zimage`, không có profile CPU/MPS). Trên macOS, dùng `clean_klein.py` (gọi `draw-things-cli` với `flux_2_klein_4b_q6p.ckpt`):

1. **Global pass:** Edge-pad ảnh lên bội số 64px, chạy img2img độ mạnh thấp (`--strength 0.20`) để phá nhiễu watermark ẩn toàn khung hình.
2. **Face repair pass:** Detect khuôn mặt bằng YuNet, crop mở rộng `2.5x`, tái tạo sắc nét (`--face-strength 0.15`), khớp tông da với ảnh global và feather blend (`feather=12`).
3. **Strip metadata:** Xoá sạch C2PA, EXIF AI tags, PNG text chunks, TC260 qua `strip_written_output`.

**Yêu cầu:** `draw-things-cli` có trong `PATH` và đã tải sẵn `flux_2_klein_4b_q6p.ckpt`.

```bash
# Clean nhiều ảnh vào thư mục cleaned/ với hậu tố _clean
/Users/hungnguyen/Documents/side-projects/ai-watermark-cleaner/.venv/bin/python \
  /Users/hungnguyen/Documents/side-projects/ai-watermark-cleaner/clean_klein.py \
  --suffix _clean \
  -o "/Users/hungnguyen/Documents/side-projects/a_inputs/30-11/cleaned" \
  "/Users/hungnguyen/Documents/side-projects/a_inputs/30-11/"*.png
```

**Tham số tuỳ chỉnh khi cần:**
- `--strength 0.20`: Độ biến đổi toàn ảnh (OpenAI thường dùng `0.15–0.20`; tăng lên `0.25–0.30` nếu cần phá mạnh hơn, giảm xuống `0.15` nếu muốn bám sát pixel gốc hơn).
- `--face-strength 0.15`: Độ tái tạo vùng mặt (đặt `0` để tắt bước sửa mặt).
- `--seed 0`: Giữ kết quả lặp lại được.
- `--suffix _clean`: Hậu tố tên file đầu ra (`<tên_gốc>_clean.png`).

> [!TIP]
> Nếu user gửi ảnh qua khung chat (thường bị nén/resize xuống 576px JPEG), hãy kiểm tra xem file gốc độ phân giải đầy đủ có nằm sẵn trong `a_inputs/<dd-mm>/` không và ưu tiên clean từ file gốc để giữ chất lượng cao nhất.

### Cách 2: Chỉ xoá metadata (giữ nguyên 100% pixel)

Dùng khi ảnh không có watermark ẩn trong pixel (hoặc chỉ cần bỏ C2PA / EXIF / PNG chunks):

```bash
/Users/hungnguyen/Documents/side-projects/ai-watermark-cleaner/run.sh metadata \
  --remove -o "/path/to/cleaned/output_clean.png" "/path/to/input.png"
```

### Cách 3: Xoá watermark hiển thị (logo góc ảnh)

Nếu ảnh có logo/chữ nổi (Gemini, Jimeng, Doubao, Kling, RunningHub...):

```bash
/Users/hungnguyen/Documents/side-projects/ai-watermark-cleaner/run.sh visible \
  --mark auto -o "/path/to/cleaned/output_clean.png" "/path/to/input.png"
```

Nếu `visible` tự động nhận diện sót, dùng `erase` theo toạ độ hoặc tắt `--detect` với `--mark <tên_hãng>`.

---

## Bước 3 — Clean Video

### Trên macOS (Apple Silicon MPS)

```bash
/Users/hungnguyen/Documents/side-projects/ai-watermark-cleaner/run.sh video invisible \
  "/path/to/input.mp4" \
  --device mps \
  --long-side 1024 \
  --no-temporal-stabilize \
  --keep-fps \
  -o "/path/to/cleaned/input_clean.mp4"
```

### Trên Windows (NVIDIA GPU >= 24GB VRAM)

```powershell
# Nhanh (2D VAE giữ phân giải gốc)
remove-ai-watermarks video invisible input.mp4 --profile synthid --long-side 1920 --keep-fps -o clean.mp4

# Muốn nét hơn, giảm dần --noise-std từ 0.15 xuống 0.12 hoặc 0.10
remove-ai-watermarks video invisible input.mp4 --profile synthid --long-side 1920 --noise-std 0.12 --keep-fps -o clean.mp4
```

### Chỉ xoá metadata video (không transcode)

```bash
/Users/hungnguyen/Documents/side-projects/ai-watermark-cleaner/run.sh video metadata \
  --remove -o "/path/to/cleaned/output_clean.mp4" "/path/to/input.mp4"
```

---

## Bước 4 — Xác minh sau khi clean

Chạy lại `identify` và `metadata --check` trên toàn bộ file đầu ra:

```bash
for f in "/Users/hungnguyen/Documents/side-projects/a_inputs/<dd-mm>/cleaned/"*_clean.*; do
  echo "=== $(basename "$f") ==="
  /Users/hungnguyen/Documents/side-projects/ai-watermark-cleaner/run.sh identify "$f"
  /Users/hungnguyen/Documents/side-projects/ai-watermark-cleaner/run.sh metadata --check "$f"
done
```

**Tiêu chí đạt:**
- `Verdict: unknown (confidence: none)`
- `No watermarks or provenance markers found.`
- Kích thước ảnh khớp với ảnh gốc và khuôn mặt/chi tiết không bị bệt hay lệch tông da.

> [!IMPORTANT]
> `remove-ai-watermarks` không có bộ giải mã SynthID cục bộ (proprietary decoder). Trạng thái `unknown` xác nhận đã xoá sạch C2PA/EXIF/PNG chunks và đã tái tạo pixel qua mô hình diffusion, nhưng không tự kiểm chứng được 100% pixel SynthID ở máy local — khi cần chắc chắn tuyệt đối cho nền tảng kiểm duyệt gắt, hãy test upload thực tế hoặc kiểm tra qua công cụ xác minh chính thức.
