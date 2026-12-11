# Hướng dẫn chạy MiniMax H3 trên Google Colab (Step-by-Step)

Tài liệu này gom đầy đủ các bước lặp lại mỗi lần mở phiên Google Colab mới để chạy MiniMax H3 với `gpu-cloud-runner` (kèm khôi phục nhanh `SageAttention` từ Google Drive để không phải đợi `nvcc` compile lại 10–15 phút).

---

## Step 1 — Tạo runtime GPU trên Google Colab

1. Mở [Google Colab](https://colab.research.google.com) → **New notebook**.
2. Vào **Runtime → Change runtime type**:
   - **Runtime type**: `Python 3`
   - **Hardware accelerator**:
     - **`L4 GPU`** (~22.5 GiB VRAM, `~2.81 CU/h`): phù hợp test clip catwalk ngắn **5–7 giây** (Ref2VA Turbo).
     - **`G4 GPU`** (RTX PRO 6000 Blackwell · 96 GB VRAM, `~9–11 CU/h`): ưu tiên khi cần render nhanh, không offload qua RAM, chạy mượt clip **10–15 giây** hoặc **20 steps**.
   - **Runtime version**:
     - Chọn **`Latest`** (`2026.10`, Python `3.13`) nếu muốn dùng lại bản backup `cp313` trên Drive.
     - Chọn **`2026.07`** (Python `3.12`) nếu cần hệ sinh thái Python 3.12 ổn định hơn.
3. Bấm **Save** → **Connect**, rồi kiểm tra nhanh GPU & dung lượng đĩa:

```python
!nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
!df -h /content
```

---

## Step 2 — Khôi phục `SageAttention` từ Google Drive (bỏ qua ~11 phút compile)

> Chỉ dùng được khi bản backup trên Drive khớp đúng **Python (`cp312`/`cp313`) + GPU (`L4`/`G4`) + PyTorch/CUDA** của runtime đang bật. Nếu đây là lần đầu chạy trên tổ hợp mới (ví dụ lần đầu chuyển sang `G4 GPU` hoặc `2026.07`), **bỏ qua Step 2** để installer tự build ở Step 5 rồi backup ở Step 6.

Chạy cell thuần Python sau trên Colab (không dùng `!` heredoc để tránh lỗi `EOF`):

```python
from google.colab import drive
import pathlib, sysconfig, tarfile

ARCHIVE_PATH = "/content/drive/MyDrive/sageattention-2.2.0-cp313-l4-colab.tar.gz"

drive.mount("/content/drive")
if pathlib.Path(ARCHIVE_PATH).is_file():
    target = sysconfig.get_path("platlib")
    with tarfile.open(ARCHIVE_PATH, "r:gz") as tf:
        tf.extractall(target)
    import torch, sageattention
    print("Khôi phục xong vào:", target, "| GPU:", torch.cuda.get_device_name(0))
else:
    print("Chưa có file backup tại:", ARCHIVE_PATH, "-> Bỏ qua, installer sẽ tự cài ở Step 5.")
```

*(Nếu trước đó bạn lưu file `.whl` từ `pip wheel`, thay bằng `!pip install --no-deps /content/drive/MyDrive/sageattention-*.whl`.)*

---

## Step 3 — Bật SSH + Tunnel trên Google Colab

1. Trên máy Mac, lấy SSH public key (`cat ~/.ssh/id_ed25519.pub`). Nếu chưa có thì tạo bằng `ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519`.
2. Chọn 1 trong 2 cách dưới đây trên Colab (thay `ssh-ed25519 AAAA...` bằng public key của bạn):

### Cách A: Dùng `scripts/colab_ssh.py` (khuyên dùng)
Upload [colab_ssh.py](colab_ssh.py) vào `/content/colab_ssh.py`, rồi chạy:

```python
!python /content/colab_ssh.py --public-key "ssh-ed25519 AAAA... thay-bang-public-key-cua-ban"
```

*(Mặc định dùng Pinggy cổng `443`. Có thể đổi `--tunnel bore` hoặc `--tunnel ngrok --ngrok-token "YOUR_TOKEN"`.)*

### Cách B: Dán trực tiếp cell `%%bash` (không cần upload file)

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

*(Nếu dùng Tailscale trực tiếp tới IP nội bộ như `100.x.y.z`, chỉ cần chạy phần cấu hình `/workspace` + `sshd` ở trên rồi kết nối thẳng `ssh -i ~/.ssh/id_ed25519 root@100.x.y.z`.)*

---

## Step 4 — Kết nối `gpu-cloud-runner` trên máy Mac

1. Khởi chạy app ở terminal hoặc double-click [start.command](../start.command):

```bash
cd /Users/hungnguyen/Documents/side-projects/gpu-cloud-runner
npm start
```

2. Mở <http://127.0.0.1:4173>.
3. Dán dòng `ssh -p ... -i ~/.ssh/id_ed25519 root@...` từ Step 3 vào ô **SSH command**.
4. Giữ **Remote workspace** là `/workspace/gpu-jobs` và bấm **Test SSH**.

---

## Step 5 — Cài đặt (lần đầu mỗi phiên) & Chạy tạo video catwalk có âm thanh

1. **Chọn preset**:
   - Muốn **khoá mặt & trang phục** từ 1–9 ảnh (`<Picture 1>`, `<Picture 2>`...): chọn **MiniMax H3 Ref2VA · Turbo 4 steps + Audio**.
   - Muốn dùng **1 ảnh làm khung hình mở đầu** (hoặc 2 ảnh đầu–cuối): chọn **MiniMax H3 FL2VA · Turbo 8 steps + Audio**.
2. **Thông số gợi ý**:
   - Trên **L4**: test **5–7 giây**, tỷ lệ **9:16** (`768×1344`).
   - Trên **G4**: chạy **10–12 giây** hoặc **15 giây**, tỷ lệ **9:16**.
   - Nếu ảnh `<Picture 1>` là khung hình mở đầu cảnh quay → bật **Ghim Frame 0 (`--guide-first`)**; nếu là character sheet → tắt.
   - Tham khảo mẫu prompt multi-shot tại [minimaxH3-catwalk-instruction.md](minimaxH3-catwalk-instruction.md).
3. Bấm **Run on cloud GPU**.
   - Lần chạy đầu sẽ cài ComfyUI + tải model song song (~5–10 phút).
   - Nếu không khôi phục từ Drive ở Step 2 và log dừng ở `Building wheel for sageattention (pyproject.toml): started`, `nvcc` đang compile im lặng (thường mất 5–15 phút). Có thể kiểm tra từ máy local:
     ```bash
     ssh -p <PORT> -i ~/.ssh/id_ed25519 root@<HOST> "ps -eo pid,pcpu,pmem,comm | grep -E 'ninja|nvcc|cc1plus|python'"
     ```

---

## Step 6 — Lưu lại `SageAttention` (nếu vừa compile mới) & Dừng tính CU

1. Nếu Step 5 vừa compile mới `SageAttention` (hoặc đổi sang GPU/Python mới như `G4 GPU` / `2026.07`), chạy cell thuần Python sau để lưu lại lên Google Drive cho các phiên sau:

```python
from google.colab import drive
import importlib.util, pathlib, sys, tarfile

drive.mount("/content/drive")
spec = importlib.util.find_spec("sageattention")
if not spec or not spec.origin:
    raise RuntimeError("Không tìm thấy sageattention trong Python hiện tại")
pkg = pathlib.Path(spec.origin).parent
site_dir = pkg.parent
items = [pkg, *site_dir.glob("sageattention-*.dist-info")]
py_tag = f"cp{sys.version_info.major}{sys.version_info.minor}"
out = f"/content/drive/MyDrive/sageattention-2.2.0-{py_tag}-colab.tar.gz"
with tarfile.open(out, "w:gz") as tf:
    for item in items:
        tf.add(item, arcname=item.name)
print("Đã lưu:", out, [i.name for i in items])
```

*(Nhớ đổi `ARCHIVE_PATH` ở Step 2 khớp với tên file bạn vừa lưu, hoặc giữ tên cố định theo `py_tag` + loại GPU.)*

2. Sau khi `gpu-cloud-runner` tải xong MP4 về thư mục `outputs/<dd-mm-yyyy>/<job-id>/` trên máy Mac, vào menu Colab bấm **Runtime → Disconnect and delete runtime** để dừng trừ Compute Units ngay lập tức.
