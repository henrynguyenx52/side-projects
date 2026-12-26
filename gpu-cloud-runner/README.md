# GPU Cloud Runner

Local web app để gửi image/video reference lên GPU cloud qua native OpenSSH, chạy command model và tự tải output về máy local. Nếu Cloudflare WARP đang bật, `ssh`/`scp` tự đi theo system route của WARP.

## Chạy app

Yêu cầu Node.js 20+.

```bash
npm install
npm start
```

Mở <http://127.0.0.1:4173>.

Trên macOS cũng có thể double-click `start.command` sau lần `npm install` đầu tiên.

## Cách dùng

1. Paste nguyên lệnh direct SSH hiện tại, ví dụ `ssh -p 22 -i ~/.ssh/id_ed25519 root@DIRECT_IP`.
2. Chọn ảnh hoặc video reference.
3. Nhập thư mục job trên remote và command chạy model.
4. Bấm **Run on cloud GPU**. App dùng native `scp` để upload, native `ssh` để stream log, rồi native `scp -r` tải toàn bộ `{output_dir}` vào `outputs/<dd-mm-yyyy>/<job-id>`. Thư mục ngày lấy theo thời điểm tạo job, ví dụ `outputs/10-12-2026/10-12-2026-00-39/`.

**Remove background** nằm dưới từng ảnh. Chọn ảnh nhân vật cần tách nền và để trống ảnh bối cảnh. Khi chạy job, máy local dùng [uv](https://docs.astral.sh/uv/) để chạy rembg trên CPU, tải thư viện và model ISNet (~179 MB) ở lần đầu. Ảnh đã có vùng trong suốt dùng sẵn kênh alpha. Runner ghép chủ thể lên nền xám nhạt (#EBEBEB) và gửi PNG theo đúng thứ tự ảnh. Nếu tách nền lỗi, job dừng trước khi upload.

API `POST /api/v1/video/generations` nhận `"removeBackground": [1, 2]` để chọn ảnh theo số thứ tự từ 1, hoặc `true` để áp dụng cho tất cả ảnh. Mặc định tắt.

Có thể bật **Xoá watermark AIGC sau khi chạy** để thêm bước hậu xử lý cho các MP4 trong output bằng worker Wan 2.1 tối ưu (`10` steps, `strength 0.45`, `BF16 + TF32`, tải song song 8 luồng + bỏ qua UMT5-XXL khi đã cache prompt). Worker dùng `ffprobe` để đọc kích thước/FPS gốc, giới hạn tối đa `30 fps`, chạy Wan ở tối đa `720p` (`81` frame/chunk) kèm log tiến độ từng step rồi dùng FFmpeg (NVENC/x264) dịch lưới pixel, thêm nhiễu cảm biến nhẹ, làm sạch track audio (`adelay + bandpass + resample AAC`), upscale Lanczos về lại độ phân giải gốc và xoá sạch metadata; file gốc vẫn được giữ lại.

Để xử lý video có sẵn bằng 2D VAE, chọn preset **Chỉ xoá watermark AIGC · SynthID**. Chọn từ 1 đến 10 video MP4, MOV hoặc M4V rồi bấm **Run on cloud GPU**. Preset chạy `remove-ai-watermarks==0.75.0` profile `synthid` (`--long-side 1920`) trên CUDA kết hợp làm sạch audio/lưới pixel và tải các bản đã xử lý về Local outputs.

Preset **Chỉ xoá watermark AIGC · Wan 2.1 (10 steps)** chạy thẳng pipeline Wan 2.1 tối ưu trên GPU NVIDIA hỗ trợ CUDA và BF16: tải model song song với `hf_transfer`, encode prompt trên GPU và lưu cache cho các lần sau, stream FFmpeg pipe không tạo file trung gian và hiển thị tiến độ chi tiết từng chunk/step. Kết quả nằm trong `aigc-cleaned/` ở Local outputs.

## WARP + direct SSH

- App parse direct host/port/key từ command SSH; `-L`, `-R`, `-D` không được mang sang các process job.
- Toàn bộ network dùng `/usr/bin/ssh` và `/usr/bin/scp` của hệ điều hành, nên WARP áp dụng tự động ở tầng route.
- Transfer tắt SSH compression vì image/video đã nén sẵn, bật `IPQoS=throughput`, keepalive và connection timeout.
- Log hoàn tất hiển thị tổng MB, số giây và tốc độ MB/s.
- App chạy lệnh trên GPU ở chế độ **detached** (`nohup`/`setsid` ghi `.runner-*.log` và `.runner-*.exit`), tự kết nối lại SSH nếu mạng chập chờn hoặc máy ngủ rồi thức dậy, dùng `caffeinate -i` trên macOS để tránh sleep khi tắt màn hình, và tự nối lại job đang chạy khi mở lại trình duyệt.
- Không còn dependency hoặc fallback qua `ssh2`/SFTP JavaScript.

## MiniMax H3 trên Modal

[Launcher Modal](scripts/modal_h3.py) mở một GPU Sandbox và in lệnh SSH để dán vào runner. Nó chuyển SSH/SCP qua tunnel TLS của Modal bằng một cổng chỉ lắng nghe trên `127.0.0.1`. Cần Python 3.11+ trên máy local và tài khoản Modal có phương thức thanh toán hợp lệ để cấp GPU. [Hướng dẫn Modal](https://modal.com/docs/guide/getting-started) · [Yêu cầu GPU](https://modal.com/docs/guide/gpu)

Giấy phép cộng đồng của MiniMax H3 loại trừ Mỹ, EU, Anh và Hàn Quốc, kể cả khi thử nghiệm cá nhân. Với giấy phép này, chỉ định vùng chạy phù hợp như `jp` (Nhật Bản) và dùng `--no-volume` vì Modal lưu Volume ở Mỹ. Khi dùng ổ tạm, model được dùng lại trong cùng phiên và tải lại khi mở phiên mới. [Giấy phép MiniMax H3](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/LICENSE) · [Vị trí lưu dữ liệu của Modal](https://modal.com/docs/guide/data-residency)

Launcher hỗ trợ ba cách chọn vùng. Ví dụ giá dưới đây chỉ tính GPU L4 theo giá niêm yết. Sandbox tính thêm CPU và RAM. [Giá Modal](https://modal.com/pricing) · [Hệ số theo vùng](https://modal.com/docs/guide/region-selection#pricing)

- Bỏ `--region` để Modal tự chọn vùng theo capacity (1.00×, khoảng $0.80/giờ GPU). Sandbox có thể chạy ở Mỹ.
- Dùng `--region ap` để chọn vùng Châu Á – Thái Bình Dương (1.15×, khoảng $0.92/giờ GPU). Vùng này bao gồm Hàn Quốc.
- Dùng `--region jp` hoặc một vùng hẹp như `au`, `ap-south` hay `ap-southeast` (1.75×, khoảng $1.40/giờ GPU). Có thể lặp `--region` để Modal chọn trong các vùng đã chỉ định.

Trong thư mục `gpu-cloud-runner`, chuẩn bị môi trường và đăng nhập vào workspace có credit. Tạo key nếu máy chưa có cặp key tại đường dẫn bên dưới.

```bash
python3.12 -m venv .tmp/modal-venv
source .tmp/modal-venv/bin/activate
python -m pip install modal
modal setup
ssh-keygen -t ed25519 -f ~/.ssh/gpu-cloud-runner-modal
ssh-add ~/.ssh/gpu-cloud-runner-modal
```

Mở Sandbox từ cùng terminal. Giữ terminal này chạy trong suốt phiên.

```bash
python scripts/modal_h3.py --region jp --no-volume --minutes 60
```

1. Chạy `npm start` ở terminal khác rồi mở <http://127.0.0.1:4173>.
2. Dán lệnh `ssh` do launcher in ra và bấm **Test SSH**. Giữ **Remote workspace** là `/workspace/gpu-jobs`.
3. Chọn **MiniMax H3 FL2VA · chỉ cài setup & tải model song song**, rồi bấm **Run on cloud GPU**. Bước này cài ComfyUI và tải weights cho FL2VA. Nếu chỉ cần thử một clip, có thể chọn preset Turbo ngay để nó tự chuẩn bị model còn thiếu.
4. Chọn **MiniMax H3 FL2VA · Turbo 8 steps + Audio**, nhập prompt và đặt 5 giây để thử. Có thể chọn thêm một ảnh làm first frame. Sau khi runner tải MP4 về **Local outputs**, nhấn `Ctrl+C` trong terminal launcher để dừng GPU.

Weights tải thẳng từ Hugging Face xuống Sandbox. Cold start của FL2VA Turbo tải song song 5 file, trong lúc ComfyUI cài dependencies. Image Modal cài sẵn `hf-xet` để installer ưu tiên chế độ high performance và giới hạn bộ đệm theo từng tiến trình tải. Nếu Xet lỗi, `aria2c` dùng tối đa 16 kết nối mỗi file rồi mới chuyển sang `curl` nếu cần. Log hiển thị tốc độ, còn `install-report.json` hoặc `run-report.json` ghi thời gian `model_download`. [Cấu hình Hugging Face Xet](https://huggingface.co/docs/hub/xet/using-xet-storage)

Với `RTX-PRO-6000`, 2 core và 64 GiB RAM ở `jp`, ước tính khoảng **$8.50/giờ compute** theo đơn giá công bố và hệ số vùng 1.75×. Sandbox còn sống vẫn tính thời gian GPU. Mỗi phiên mặc định tối đa 60 phút, kể cả lúc tải model hoặc chờ giữa hai job. Với $30, kiểm tra Usage sau lần thử đầu để biết chi phí thực. [Giá Modal](https://modal.com/pricing) · [Hệ số theo vùng](https://modal.com/docs/guide/region-selection#pricing)

## Chạy trên Google Colab

Google Colab không mở sẵn cổng SSH, nên cần bật `sshd` (chỉ nhận public key vì runner dùng `BatchMode=yes`) và mở TCP tunnel qua [launcher Colab](scripts/colab_ssh.py). Xem thêm [hướng dẫn từng bước chạy MiniMax H3 + backup SageAttention trên Colab](scripts/colab-minimax-h3-instruction.md).

Lấy public key trên máy local (`cat ~/.ssh/id_ed25519.pub`, hoặc tạo key mới bằng `ssh-keygen -t ed25519`), rồi chạy một trong hai cách sau trong cell của Google Colab (đã chọn GPU runtime):

**Cách 1: Upload `scripts/colab_ssh.py` lên `/content/colab_ssh.py` rồi chạy**

```python
!python /content/colab_ssh.py --public-key "ssh-ed25519 AAAA... thay-bang-public-key-cua-ban"
```

Mặc định script dùng Pinggy qua cổng `443` (`free.pinggy.io`, không cần tài khoản hay token và không bị chặn cổng như `bore.pub:7835`). Có thể đổi sang `--tunnel bore` hoặc `--tunnel ngrok --ngrok-token "YOUR_TOKEN"`.

**Cách 2: Dán trực tiếp vào một cell trên Google Colab**

```bash
%%bash
SSH_PUBKEY="ssh-ed25519 AAAA... thay-bang-public-key-cua-ban"
SSH_PUBKEY="$(printf '%s' "$SSH_PUBKEY" | tr -d '\r\n')"

mkdir -p /content/workspace /root/.ssh /run/sshd
[ -e /workspace ] || ln -s /content/workspace /workspace
mkdir -p /workspace/gpu-jobs
printf '%s\n' "$SSH_PUBKEY" > /root/.ssh/authorized_keys
chmod 700 /root/.ssh && chmod 600 /root/.ssh/authorized_keys
printf 'PATH=%s\nLD_LIBRARY_PATH=%s\nUV_SYSTEM_PYTHON=1\n' "$PATH" "$LD_LIBRARY_PATH" > /root/.ssh/environment
chmod 600 /root/.ssh/environment

apt-get update -qq && apt-get install -qq -y openssh-server sshpass >/dev/null
ssh-keygen -A >/dev/null
pkill -x sshd || true
/usr/sbin/sshd -p 22 \
  -o PermitRootLogin=prohibit-password \
  -o AuthenticationMethods=publickey \
  -o PasswordAuthentication=no \
  -o KbdInteractiveAuthentication=no \
  -o PermitUserEnvironment=yes \
  -o DisableForwarding=yes

pkill -f "free.pinggy.io" || true
rm -f /tmp/pinggy.log
nohup sshpass -p "" ssh -p 443 -T \
  -o StrictHostKeyChecking=no \
  -o UserKnownHostsFile=/dev/null \
  -o ServerAliveInterval=30 \
  -o ExitOnForwardFailure=yes \
  -R 0:localhost:22 tcp@free.pinggy.io </dev/null >/tmp/pinggy.log 2>&1 &

for i in $(seq 1 20); do
  if grep -q "tcp://" /tmp/pinggy.log 2>/dev/null; then break; fi
  sleep 1
done
cat /tmp/pinggy.log
ENDPOINT=$(grep -oE 'tcp://[A-Za-z0-9.-]+:[0-9]+' /tmp/pinggy.log | head -n1 || true)
if [ -n "$ENDPOINT" ]; then
  HOST_PORT=${ENDPOINT#tcp://}
  echo ""
  echo "Paste into GPU Cloud Runner:"
  echo "ssh -p ${HOST_PORT##*:} -i ~/.ssh/id_ed25519 root@${HOST_PORT%%:*}"
fi
```

Sau khi Pinggy in ra dòng dạng `tcp://<HOST>.a.pinggy.link:<PORT>`, dán lệnh SSH tương ứng vào GPU Cloud Runner và bấm **Test SSH** (giữ nguyên **Remote workspace** là `/workspace/gpu-jobs`):

```bash
ssh -p <PORT> -i ~/.ssh/id_ed25519 root@<HOST>.a.pinggy.link
```

Lưu ý khi dùng Colab:

- **Phần cứng theo gói Colab**: Colab miễn phí (T4 ~15–16 GB VRAM, ổ đĩa trống ~35–40 GB) phù hợp với **Robust Video Matting** và **Chỉ xoá watermark AIGC · SynthID**; **MiniMax H3** và **SCAIL2** cần GPU từ 24 GB VRAM trở lên (Ampere/Ada như L4/A100 trên Colab Pro) và nhiều dung lượng đĩa trống hơn.
- **Vòng đời tunnel & runtime**: Với Cách 1 (`colab_ssh.py`), giữ cell chạy trong suốt phiên; với Cách 2 (`%%bash`), tunnel chạy nền bằng `nohup` nên cell sẽ hoàn tất sau vài giây và in sẵn lệnh `ssh`. Dữ liệu trong `/workspace` tồn tại đến khi bạn đóng/xoá runtime Colab. Lưu ý tunnel miễn phí của Pinggy tự hết hạn sau 60 phút (chạy lại cell nếu cần gia hạn thêm 60 phút, hoặc dùng `--tunnel ngrok` nếu có token).
- **Trùng port / host key**: Nếu một phiên mới dùng lại địa chỉ cũ trong `~/.ssh/known_hosts`, xoá fingerprint cũ trên máy local bằng `ssh-keygen -R "[<HOST>]:<PORT>"`.

## Preset Robust Video Matting

Preset mặc định dùng official RVM MobileNetV3 qua Torch Hub. Chọn một hoặc nhiều video rồi chạy; app tự upload `remote/rvm_runner.py` và trả về ba file cho mỗi input:

- `*_green.mp4`: preview người trên nền xanh.
- `*_foreground.mp4`: foreground RGB.
- `*_alpha.mp4`: alpha matte dạng grayscale.

Cloud image cần có Python 3, CUDA, PyTorch và Torchvision tương thích GPU. Preset ưu tiên Python tại `/venv/main` trên Vast.ai rồi fallback sang `python3`, đồng thời tự cài các dependency video nhẹ (`av`, `pims`, `tqdm`, `pillow`). Lần chạy đầu cần Internet để Torch Hub tải source và official MobileNetV3 weights; các lần sau dùng cache.

Các placeholder hỗ trợ:

| Placeholder | Giá trị khi chạy |
| --- | --- |
| `{input_dir}` | Thư mục chứa tất cả reference trên remote |
| `{output_dir}` | Thư mục remote mà model phải ghi kết quả vào |
| `{images}` | Danh sách path ảnh, đã shell-quote |
| `{videos}` | Danh sách path video, đã shell-quote |
| `{prompt}` | Prompt, đã shell-quote |
| `{runner}` | Worker script được app upload cho preset tích hợp |
| `{workflow}` | Workflow JSON được app upload cho preset SCAIL2 |

Ví dụ:

```bash
python /opt/my-model/infer.py \
  --images {images} \
  --videos {videos} \
  --prompt {prompt} \
  --output {output_dir}
```

## Preset cài SCAIL2 v4.6

Chọn **Máy yếu (FP8) · chỉ cài setup** để GPU tự nhận file `22_v4.6_full_15s_fast_low_memory.json` ở thư mục cha của app. Preset không cần chọn ảnh/video. Nó sẽ:

- chạy song song cài công cụ hệ thống (`ffmpeg`, `aria2c`), clone `--depth 1` ComfyUI tại `/workspace/ComfyUI` cùng 5 custom nodes (SCAIL2 Easy, KJNodes, VideoHelperSuite, ComfyUI Essentials, ComfyLiterals) và chuẩn bị `PyTorch CUDA`/`uv`/`hf_xet` nếu thiếu;
- kiểm tra dung lượng đĩa song song trước khi tải (trừ phần `.part`/`.hf-stage-*` đã tải dở và giữ 2 GiB dự phòng cho output);
- chạy song song 2 nhánh: cài gộp requirements (ghim phiên bản `torch` hiện tại) + cài/kiểm tra kernel SageAttention (wheel PixelOven hoặc build từ source nếu có `nvcc`) **cùng lúc** với tải song song 7 model từ Hugging Face (`hf_xet` `HF_XET_HIGH_PERFORMANCE=1` hoặc fallback `aria2c`/`curl`); checkpoint diffusion FP16 trong workflow được tự thay bằng bản `fp8_scaled` để giảm khoảng một nửa RAM model;
- kiểm tra lại kernel SageAttention nếu vừa cài các phụ thuộc Python;
- tải `install-report.json` về thư mục output local sau khi hoàn tất.

Các file đã có (lớn hơn 1 MB) được giữ nguyên nên có thể chạy lại an toàn. Nên chuẩn bị ít nhất 40–45 GB trống cho bộ model FP8. Muốn dùng thư mục khác, sửa đối số `--comfyui` trong command của preset.

Trước khi tải model, runner hỏi dung lượng các file còn thiếu, trừ phần `.part` đã tải và giữ 2 GiB dự phòng cho output trên mỗi ổ chứa output. Job dừng sớm nếu thiếu disk hoặc chưa xác định được dung lượng nguồn. Báo cáo `install-report.json` ghi thời gian setup, `run-report.json` ghi thời gian render và xử lý output, còn `job-timings.json` ghi thời gian SSH, upload, chạy remote và tải kết quả về máy.

## Preset chạy SCAIL2 end-to-end

Chọn **SCAIL2 v4.6 · máy yếu (FP8) · 15 giây**, sau đó chọn đúng một ảnh reference và một driving video. Pipeline sẽ tự động:

1. chạy installer nếu ComfyUI, custom nodes, SageAttention, FFmpeg, comfy-cli hoặc model còn thiếu;
2. chuyển video về 30 FPS CFR và giới hạn tối đa 450 frame (15s) hoặc 600 frame (20s): clip ngắn hơn giữ nguyên thời lượng thực tế, không lặp frame đứng hình cuối clip; giữ audio gốc hoặc thêm silent AAC track nếu nguồn không có tiếng;
3. chép input với tên job-unique vào root `ComfyUI/input` để VideoHelperSuite nhận diện video;
4. thay ảnh/video, tháo liên kết INT không tương thích khỏi `force_rate`, chọn diffusion FP8 và đặt output prefix riêng;
5. tự chọn SageAttention FP8++ cho GPU SM89+ hoặc FP16 CUDA cho GPU SM80/SM86;
6. mở một ComfyUI server loopback tạm thời, chuyển UI workflow sang API format và queue bằng comfy-cli;
7. thêm 3 guard frame để Wan sampling 453 frame (`4n+1`), trim về đúng 450 frame, và encode ở native resolution để tránh giữ batch 1080×1920 trong RAM;
8. dừng ComfyUI để giải phóng toàn bộ model, rồi dùng FFmpeg upscale MP4 lên 1080×1920;
9. thu MP4, `run-report.json` và `comfyui.log` về output local rồi xoá input của job.

Nếu WebSocket bị ngắt sau khi sampling, pipeline kiểm tra `/history/{prompt_id}` để phục hồi job đã hoàn tất. Nếu ComfyUI thực sự crash, app tải `comfyui.log` về Local outputs và đưa phần log cuối vào thông báo lỗi.

Lần chạy đầu có thể mất nhiều thời gian vì phải cài và tải model. Các lần sau bỏ qua phần đã có. Pipeline chỉ bind ComfyUI vào `127.0.0.1`, không mở cổng GPU ra Internet.

Preset **SCAIL2 v5.2 (RTX 4090 · 24GB FP8) · tối đa 20 giây** dùng `SCAIL2_V52_4090_20S.json`: chuẩn hóa video 30 FPS CFR tối đa 600 frame (clip ngắn hơn giữ nguyên thời lượng thực tế, giới hạn chiều cao decode `928`), render `512×928` (`6` steps, `lightx2v 0.8`, `chunk 85 / overlap 9`, trung gian `CRF 6`) kèm guard `4n+1` tương ứng; trên RTX 4090 bật `SageAttention fp8++` và `torch.compile` (trên Ampere tự chuyển về `fp16` và bypass `torch.compile`), rồi upscale FFmpeg lên `1080×1920`.

Preset **SCAIL2 v5.3 (RTX 4090 · 2 ảnh toàn thân + cận mặt · Context) · tối đa 20 giây** dùng `SCAIL2_V53_4090_20S.json`: nhận 2 ảnh theo thứ tự (ảnh 1 toàn thân → node `42`, ảnh 2 cận mặt → node `55`, hoặc chỉ 1 ảnh sẽ tự bypass cận mặt), bật `long_video_mode = context_sampling` (`81/20`) để giữ mặt xuyên suốt clip và tự cập nhật `ComfyUI-SCAIL2-Easy` nếu bản trên máy chưa hỗ trợ `context_sampling`.

Preset **SCAIL2 v4.6 · máy khỏe (FP16) · 15 giây** dùng `22_v4.6_full_15s_fast.json` và worker riêng. Worker cài checkpoint FP16 nếu thiếu, tái sử dụng các model dùng chung và tải MP4 1080×1920 do ComfyUI xuất trực tiếp về máy. Workflow lấy 450 frame ở 30 FPS, thêm 3 frame cho sampling và trim 3 frame trước khi xuất.

Chọn **Máy khỏe (FP16) · chỉ cài setup** để cài trước các thành phần và model cho Fast 15s. Preset dùng cùng thư mục ComfyUI với lúc render và tự tải `install-report.json` về Local outputs. Không cần chọn ảnh hoặc video.

## Lưu ý bảo mật

- Server mặc định chỉ listen trên `127.0.0.1`.
- App không đọc nội dung private key; native OpenSSH tự dùng key file hoặc `ssh-agent`.
- Lệnh SSH chỉ được parse, không được chạy bằng local shell. `-L`/`-R`/`-D` được bỏ qua.
- Host key mới được chấp nhận bằng `StrictHostKeyChecking=accept-new`; host key đã thay đổi vẫn bị từ chối.
- File upload tạm bị xoá khi job kết thúc; kết quả local được giữ trong `outputs/`.
- Không đưa app ra Internet nếu chưa thêm authentication và host-key verification.

## Biến môi trường

- `PORT`: cổng local, mặc định `4173`.
- `HOST`: địa chỉ bind, mặc định `127.0.0.1`.
