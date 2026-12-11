# Câu lệnh check trạng thái GPU / CPU Cloud (Flexible SSH)

SSH host / port / key thay đổi theo từng phiên GPU, nên dùng một trong 2 cách dưới đây (hoạt động trên cả `zsh` và `bash`):

---

## 1. Dán lệnh SSH của phiên hiện tại

Thay dòng `SSH_CMD=...` bằng bất kỳ lệnh SSH nào của bạn (`-p`, `-i`, `user@host` tùy ý):

```bash
SSH_CMD="ssh -p <PORT> -i <KEY_PATH> <USER>@<HOST>"

eval "$SSH_CMD bash -s" <<'EOF'
hostname; uptime
free -h
df -h /workspace /content 2>/dev/null || df -h /
command -v nvidia-smi >/dev/null && {
  nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader
  nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total --format=csv,noheader
} || echo '(no nvidia-smi)'
ps -ef | grep -E 'python|comfy|ffmpeg|h3_runner' | grep -v grep || true
ss -tulpn 2>/dev/null | grep -E '8188|8196' || true
EOF
```

Ví dụ `SSH_CMD`:
- Colab / IP trực tiếp: `SSH_CMD="ssh -i ~/.ssh/id_ed25519 root@100.83.35.93"`
- RunPod / Vast.ai có port riêng: `SSH_CMD="ssh -p 41234 -i ~/.ssh/id_ed25519 root@203.0.113.10"`

Muốn **ghi output ra file**, thêm `> cloud_status.log 2>&1` ngay sau `bash -s` (ví dụ: `eval "$SSH_CMD bash -s" <<'EOF' > cloud_status.log 2>&1`).

---

## 2. Tự lấy lệnh SSH đang lưu trong `gpu-cloud-runner` UI

Nếu bạn đã dán SSH mới vào UI (`gpu-cloud-runner` tự lưu tại `.tmp/runner-config.json`), chạy tại thư mục repo:

```bash
eval "$(node -pe "JSON.parse(require('fs').readFileSync('.tmp/runner-config.json','utf8')).sshCommand") bash -s" <<'EOF'
hostname; uptime
free -h
df -h /workspace /content 2>/dev/null || df -h /
command -v nvidia-smi >/dev/null && {
  nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader
  nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total --format=csv,noheader
} || echo '(no nvidia-smi)'
ps -ef | grep -E 'python|comfy|ffmpeg|h3_runner' | grep -v grep || true
ss -tulpn 2>/dev/null | grep -E '8188|8196' || true
EOF
```

Kiểm tra thêm server local `gpu-cloud-runner` (nếu cần):

```bash
lsof -i :4173 -n -P || true
```

---

## 3. Ý nghĩa từng lệnh con

- `hostname; uptime`: xem tên container và **load average** CPU (`< 1` là gần như rảnh).
- `free -h`: kiểm tra RAM tổng / đang dùng / khả dụng.
- `df -h /workspace /content`: kiểm tra dung lượng ổ đĩa còn trống.
- `nvidia-smi --query-compute-apps=...`: liệt kê process đang chiếm VRAM GPU (rỗng = GPU đang trống).
- `nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total`: xem `%` tải GPU và VRAM đang dùng.
- `ps -ef | grep -E 'python|comfy|ffmpeg|h3_runner' | grep -v grep`: kiểm tra còn job Python / ComfyUI / `ffmpeg` chạy ngầm không (trên Colab chỉ nên còn tiến trình nền mặc định như `colab-fileshim.py`, `jupyter-server`, `colab_kernel_launcher`, `drive-filter.py`).
- `ss -tulpn | grep -E '8188|8196'`: kiểm tra port ComfyUI (`8188`, `8196`) còn bị chiếm không.

---

## 4. Output thực tế vừa chạy kiểm tra

```text
63bda1c3beb8
 06:47:18 up  2:42,  0 user,  load average: 0.22, 0.60, 1.12
               total        used        free      shared  buff/cache   available
Mem:            52Gi       2.2Gi        24Gi       2.6Mi        26Gi        50Gi
Swap:             0B          0B          0B
Filesystem      Size  Used Avail Use% Mounted on
overlay         236G   50G  186G  22% /
overlay         236G   50G  186G  22% /
0 %, 3 MiB, 23034 MiB
root          93       7  0 04:05 ?        00:00:18 [python3] <defunct>
root          94       7  0 04:05 ?        00:00:01 python3 /usr/local/bin/colab-fileshim.py
root         150       7  0 04:05 ?        00:00:07 /usr/bin/python3 /usr/local/bin/jupyter-server --debug --transport="ipc" --ip=172.28.0.12 --ServerApp.token= --port=9000 --FileContentsManager.root_dir=/ --FileContentsManager.allow_hidden=True --ServerApp.log_format="|%(levelname)s|%(message)s" --ServerApp.iopub_data_rate_limit=1e10 --MappingKernelManager.root_dir=/content
root         497     150  0 04:06 ?        00:00:06 /usr/bin/python3 -m colab_kernel_launcher -f /root/.local/share/jupyter/runtime/kernel-4487ca35-ddc7-44ac-8f80-d79ef55869f4.json
root        3802       1  0 04:12 ?        00:00:00 bash -c tail -n +0 -F "/root/.config/Google/DriveFS/Logs/drive_fs.txt" | python3 /opt/google/drive/drive-filter.py > "/root/.config/Google/DriveFS/Logs/timeouts.txt" 
root        3805    3802  0 04:12 ?        00:00:00 python3 /opt/google/drive/drive-filter.py
```

Kết quả từ `lsof -i :4173 -n -P`:

```text
COMMAND   PID       USER   FD   TYPE             DEVICE SIZE/OFF NODE NAME
node    80323 hungnguyen   15u  IPv4 0xc4afac5c1c51360d      0t0  TCP 127.0.0.1:4173 (LISTEN)
```
