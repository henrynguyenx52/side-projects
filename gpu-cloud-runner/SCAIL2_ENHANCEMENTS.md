# SCAIL-2 & GPU Cloud Runner — Tổng hợp các Enhancement đã triển khai

Tài liệu này tổng hợp toàn bộ các tối ưu tốc độ, chất lượng hình ảnh và độ ổn định đã được triển khai cho pipeline **SCAIL-2** (và lớp truyền tải SSH dùng chung cho mọi preset) trong `gpu-cloud-runner`.

---

## 1. Tự động tối ưu cho GPU VRAM lớn (`>= 32 GiB`, ví dụ NVIDIA L40S / A100 / H100)

- **File:** `remote/scail2_pipeline.py`, `remote/test_scail2_pipeline.py`
- **Cơ chế:**
  - Thêm `detect_available_ram_gib()` (tôn trọng giới hạn RAM Linux cgroup v2/v1) và `resolve_gpu_memory_optimizations()`.
  - Khi phát hiện GPU có `VRAM >= 32 GiB` (`HIGH_VRAM_AUTO_GIB = 32.0`), tự động bật:
    1. `disable_dynamic_vram=True`: truyền `--disable-dynamic-vram` cho ComfyUI và bật tham số tương ứng trong `TorchCompileModelAdvanced` (widget `[7]`).
    2. `bypass_chunk_ffn=True`: bỏ qua node `WanChunkFeedForward` (node `19`).
    3. `pinned_memory=True`: gỡ `--disable-pinned-memory` **chỉ khi** RAM khả dụng `>= 48 GiB` (`PINNED_MEMORY_MIN_RAM_GIB = 48.0`), giữ an toàn cho container RAM nhỏ (32 GiB) và GPU 24 GiB (L4).
  - Thêm cờ ghi đè thủ công: `--no-disable-dynamic-vram`, `--no-bypass-chunk-ffn`, `--pinned-memory`, `--no-pinned-memory`.
  - Ghi log đầy đủ `gpu_vram_gib`, `available_ram_gib`, `disable_dynamic_vram`, `bypass_chunk_ffn`, `pinned_memory` vào `run-report.json`.
- **Hiệu quả đo thực tế (clip 15s, 24fps, 4 steps):**
  - Diffusion 4 steps giảm từ **~12p33s (L4)** xuống còn **3p51s – 4p05s (L40S)** (~**50.5–55s/step** sau bước compile đầu).

---

## 2. Chế độ "Chạy thẳng (bỏ qua setup)" (`skipSetup`) cho SCAIL-2

- **File:** `public/app.js`, `src/server.js`, `remote/scail2_pipeline.py`, `remote/scail2_full_pipeline.py`, `remote/test_scail2_pipeline.py`
- **Cơ chế:**
  - Mở checkbox **Chạy thẳng (bỏ qua setup)** (`#minimax-skip-setup-wrap`) trên UI cho các preset SCAIL-2 (`scail2_run`, `scail2_run_20s`, `scail2_run_v53`, `scail2_run_v53_fast`, `scail2_full`).
  - Khi bật:
    - `src/server.js` bỏ qua các vòng SSH preflight (`true`, kiểm tra `python3`/`git`/`curl`) và export `SCAIL2_SKIP_SETUP=1`.
    - `scail2_pipeline.py` và `scail2_full_pipeline.py` hỗ trợ cờ `--skip-setup` / `SCAIL2_SKIP_SETUP=1`, dùng `use_installed_setup()` kiểm tra nhanh ComfyUI, `ffprobe` và model sẵn có (báo lỗi rõ nếu thiếu model, bỏ qua kiểm tra git/pip/SageAttention).
    - Ghi `"setup_skipped": true` vào `run-report.json`.
- **Hiệu quả đo thực tế:**
  - Thời gian `setup` giảm từ **`32–51s`** xuống còn **`0.006s`**, cộng thêm bỏ qua các vòng SSH preflight.

---

## 3. Upload gói 1 kết nối (`tar | ssh`) + OpenSSH `ControlMaster` multiplexing

- **File:** `src/remote.js`, `src/server.js`, `test/remote.test.js`
- **Vấn đề trước đó:**
  - Mỗi job gọi `scp` tuần tự **11+ lần riêng lẻ** (8 script/workflow chỉ `~0.5 MB` + các file input) không có `ControlMaster`, mỗi lần bắt tay SSH qua Modal tunnel tốn `~5s` → upload chỉ `5.8 MB` mà mất **`59 giây`** (cộng thêm `mkdir` & launch).
- **Cơ chế mới (áp dụng cho toàn bộ preset):**
  - **`src/remote.js`:**
    - `buildSshControlPath(config)`: tạo đường dẫn socket ngắn `/tmp/gcr-ssh-<12hex>.sock` (an toàn giới hạn 104 byte `sun_path` trên macOS).
    - `buildTarUploadRemoteCommand(remoteJobDir, inputDir, outputDir)`: gộp `rm -rf`, `mkdir -p` và `tar -xf - -C <remoteJobDir>` vào **1 lệnh SSH duy nhất**.
    - Mở rộng `isTransientSshFailure()` để nhận diện lỗi `ControlSocket`/`mux_client`/`muxserver`.
  - **`src/server.js`:**
    - Bật `ControlMaster=auto`, `ControlPath=...`, `ControlPersist=120` trong `sshArgs()` và `scpArgs()`, kèm `resetSshControlMaster()` tự dọn socket và retry khi gặp lỗi SSH tạm thời.
    - Thêm `uploadFilesBatch()`: tạo staging symlink không tốn dung lượng đĩa, stream toàn bộ script + workflow + input qua **1 luồng `tar | ssh` duy nhất** (`COPYFILE_DISABLE=1` và `--no-xattrs` trên macOS để tránh file rác `._*`), hỗ trợ hủy job (kill cả `tar` và `ssh`) và tự retry khi đứt kết nối tạm thời.
- **Hiệu quả kỳ vọng:**
  - Thời gian upload toàn bộ job + `mkdir` + launch giảm từ **`~68s`** xuống còn **`~5–8s`** (tiết kiệm **~60 giây/job**).

---

## 4. Tách nền `BiRefNet-portrait` + khử viền trắng `PyMatting` + hòa sắc bối cảnh trên GPU remote

- **File:** `scripts/composite_scene.py`, `scripts/test_composite_scene.py`, `remote/scail2_pipeline.py`, `remote/scail2_full_pipeline.py`, `src/server.js`
- **Vấn đề trước đó:**
  - Node `SCAIL2ReferenceSAMBuilder` của `ComfyUI-SCAIL2-Easy` dùng mask nhị phân thô (`> 0.1`, resize `nearest`, không khử màu viền) dán chủ thể lên `scene_image` → để lại viền trắng/xanh quanh tóc, tay, quần áo xuyên suốt video.
  - Phiên bản chạy local ban đầu bằng `uv run --script` trên CPU Mac tốn **`~52s`** (trong đó `~36s` là cold-start `uv` + JIT `numba`).
- **Cơ chế mới (chạy trực tiếp trên GPU remote):**
  - `src/server.js` không còn chạy `composite_scene.py` trên local mà gửi kèm `composite_scene.py` và `scene_image` trong cùng gói `tar | ssh` (vẫn tự bỏ qua bước `remove_background.py` thừa ở local cho Ảnh 1 nếu người dùng lỡ tick).
  - `scripts/composite_scene.py`:
    - Tự động chọn `CUDAExecutionProvider` trên GPU NVIDIA (`--device auto|cuda|cpu`), tự fallback `CPUExecutionProvider` nếu thiếu thư viện CUDA/cuDNN cho ONNX Runtime, và giải phóng session ngay sau khi chạy để không chiếm VRAM của ComfyUI.
    - Quy trình xử lý chất lượng VFX:
      1. Tách alpha matte mịn bằng **`birefnet-portrait`** (fallback `isnet-general-use`, giữ nguyên alpha nếu ảnh đã trong suốt).
      2. Co nhẹ viền (`edge_erode=2`, tương đương ~1px ở `512×928`) + làm mềm Gaussian (`sigma=0.65`) + `alpha_guide = grey_erosion(alpha_final, size=(5, 5))`.
      3. Khử màu nền ám viền bằng **`pymatting.foreground.estimate_foreground_ml`** dùng ảnh biên resize `BILINEAR` (loại bỏ ringing của Lanczos) trong khi giữ nguyên 100% pixel sắc nét `LANCZOS` ở vùng lõi (`alpha_guide > 0.92`).
      4. Hòa nhẹ cân bằng trắng/độ sáng (`harmonize=0.25`) theo ánh sáng phòng của `scene_image` và ghim sát đáy khung hình `1024×1856` cho ảnh bán thân/từ eo trở lên.
  - `remote/scail2_pipeline.py` & `remote/scail2_full_pipeline.py`:
    - Mặc định bật ghép bối cảnh trên remote khi có `--scene-image` (có cờ `--no-scene-composite` nếu muốn quay về SAM3 cũ).
    - Tự động bỏ qua `SCAIL2ReferenceSAMBuilder` trên ComfyUI (không còn viền trắng SAM3) và lưu ảnh xem trước `composited-reference.png` vào thư mục `output/` (tự động tải về máy local cùng video).
    - Cache vĩnh viễn **`birefnet-portrait.onnx`** vào `<volume>/u2net/` (tải trước bằng `aria2c` 16 luồng) và cache JIT Numba/PyMatting vào `<volume>/.scail2-numba-cache/`; tự cài `rembg[gpu]==2.0.67` (fallback `rembg[cpu]`) nếu container chưa có (hoạt động cả khi bật `--skip-setup`).
    - Ghi `scene_composited_remote`, `scene_composite_report` và timing `scene_composite` vào `run-report.json`.
- **Hiệu quả:**
  - **Sạch hoàn toàn viền trắng** quanh tóc, tay và trang phục trên video đầu ra (đã xác minh trực quan trên job `29-12-2026-10-15`).
  - Tốc độ ghép nền giảm từ **`~52s` (local CPU)** xuống **`~2–4s` (remote GPU sau lần warm-up đầu)**, giảm tổng khúc chuẩn bị trước render từ **`2p26s`** xuống còn **`~30–35s`**.

---

## 5. Gỡ mặc định `--premerge-loras` & dọn dung lượng Modal Volume

- **File:** `public/app.js`, `public/index.html`, `remote/scail2_pipeline.py`
- **Thay đổi:**
  - Gỡ `--premerge-loras` khỏi preset mặc định `scail2_run_v53_fast` (giữ cờ CLI tùy chọn `--premerge-loras`, mặc định `False`) vì pre-merge FP8 làm mờ nhẹ chi tiết tay và không cải thiện tốc độ đáng kể.
  - Đã xóa thư mục `diffusion_models/merged` (`~16.5 GiB`) trên Modal Volume `minimax-h3`.

---

## 6. Ghi chú chẩn đoán & khuyến nghị vận hành thực tế

- **Lỗi nhảy cận mặt ở giây thứ 3–5 (`Context window 2/6`):**
  - Đã xác định nguyên nhân gốc trong `ComfyUI-SCAIL2-Easy`: ở chế độ `animation` 1 nhân vật, `SCAIL2ReferencePack` ghép Ảnh 1 (toàn thân) và Ảnh 2 (`reference_1` cận mặt) thành 2 frame latent ngang hàng toàn khung hình `512×928` không có mask phân biệt. Nếu Ảnh 2 là ảnh cực cận mặt và khác trang phục (áo dây/vai trần so với áo thun ở Ảnh 1), Window 2 dễ bị hút attention sang Ảnh 2.
  - **Khuyến nghị:** Chỉ nạp **1 ảnh nhân vật toàn thân/bán thân** (bỏ Ảnh 2 cận mặt) + 1 ảnh bối cảnh — vừa loại bỏ 100% lỗi nhảy cận mặt vừa giảm `1856` token/window.
- **Cấu hình Modal Sandbox (`modal-command.md`):**
  - Nên giữ **`--cpu 2`** (không nên hạ xuống `--cpu 1` vì chỉ tiết kiệm ~\$0.047/giờ nhưng dễ gây nghẽn FFmpeg / RTX VSR / `torch.compile` khi host bận).

---

## 7. Kiểm thử tự động đã xác minh

Tất cả các bộ test đều chạy pass sau lần chỉnh sửa cuối:
- `node --check src/remote.js src/server.js public/app.js` — OK
- `node --test test/remote.test.js` — **22/22 passed**
- `python3 -m unittest discover -s remote -p "test_scail2*.py"` — **51/51 passed**
- `uv run --with "rembg[cpu]==2.0.67" python3 -m unittest scripts/test_composite_scene.py` — **4/4 passed**
