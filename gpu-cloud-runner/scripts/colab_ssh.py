#!/usr/bin/env python3
"""Start OpenSSH + a TCP tunnel (pinggy, bore, or ngrok) inside a Google Colab runtime."""

import argparse
import io
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tarfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DEFAULT_BORE_VERSION = "v0.5.2"
DEFAULT_KEY_HINT = "~/.ssh/id_ed25519"
WORKSPACE_DIR = Path("/workspace")
COLAB_WORKSPACE_DIR = Path("/content/workspace")
SSH_DIR = Path("/root/.ssh")
SSHD_PORT = 22
VALID_KEY_PREFIXES = (
    "ssh-ed25519 ",
    "ssh-rsa ",
    "ecdsa-sha2-nistp256 ",
    "ecdsa-sha2-nistp384 ",
    "ecdsa-sha2-nistp521 ",
    "sk-ssh-ed25519@openssh.com ",
    "sk-ecdsa-sha2-nistp256@openssh.com ",
)
PRESERVED_ENV_KEYS = (
    "PATH",
    "LD_LIBRARY_PATH",
    "CUDA_HOME",
    "PYTHONPATH",
)
EXTRA_ENV_VARS = {
    "UV_SYSTEM_PYTHON": "1",
    "HF_XET_RECONSTRUCTION_DOWNLOAD_BUFFER_SIZE": "1gb",
    "HF_XET_RECONSTRUCTION_DOWNLOAD_BUFFER_LIMIT": "4gb",
}


def validate_public_key(raw_key):
    """Validate and normalize a single OpenSSH public key line."""
    lines = [line.strip() for line in str(raw_key or "").splitlines() if line.strip()]
    if len(lines) != 1:
        raise ValueError("Provide exactly one OpenSSH public key line (e.g. from ~/.ssh/id_ed25519.pub)")
    key = lines[0]
    if not key.startswith(VALID_KEY_PREFIXES):
        raise ValueError("Unsupported SSH public key format; expected ssh-ed25519, ssh-rsa, or ecdsa-sha2-*")
    parts = key.split()
    if len(parts) < 2:
        raise ValueError("SSH public key is missing key data")
    return key


def build_ssh_environment(environ=None):
    """Build sanitized KEY=VALUE lines for /root/.ssh/environment."""
    source = os.environ if environ is None else environ
    lines = []
    seen = set()
    for key in PRESERVED_ENV_KEYS:
        value = source.get(key)
        if value:
            clean = str(value).replace("\r", "").replace("\n", "")
            lines.append(f"{key}={clean}")
            seen.add(key)
    for key, value in EXTRA_ENV_VARS.items():
        if key not in seen:
            lines.append(f"{key}={value}")
    return "\n".join(lines) + "\n"


def parse_pinggy_tcp_endpoint(line):
    """Extract (host, port) from a Pinggy tcp://host:port output line."""
    clean = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", str(line or ""))
    match = re.search(r"tcp://([A-Za-z0-9.-]+):(\d+)", clean)
    if not match:
        return None
    port = int(match.group(2))
    return (match.group(1), port) if 1 <= port <= 65535 else None


def parse_bore_port(line):
    """Extract the assigned remote port from bore's log line."""
    match = re.search(r"listening at\s+[^:\s]+:(\d+)", str(line or ""))
    if not match:
        return None
    port = int(match.group(1))
    return port if 1 <= port <= 65535 else None


def parse_ngrok_tcp_endpoint(payload):
    """Extract (host, port) from ngrok's local API /api/tunnels JSON payload."""
    tunnels = payload.get("tunnels") if isinstance(payload, dict) else None
    if not isinstance(tunnels, list):
        return None
    for tunnel in tunnels:
        public_url = str(tunnel.get("public_url") or "")
        match = re.fullmatch(r"tcp://([^:/\s]+):(\d+)", public_url)
        if match:
            port = int(match.group(2))
            if 1 <= port <= 65535:
                return match.group(1), port
    return None


def bore_asset_suffix(machine=None):
    """Return the bore release asset suffix matching the Linux CPU architecture."""
    arch = (machine or platform.machine()).lower()
    if arch in {"x86_64", "amd64"}:
        return "x86_64-unknown-linux-musl.tar.gz"
    if arch in {"aarch64", "arm64"}:
        return "aarch64-unknown-linux-musl.tar.gz"
    raise RuntimeError(f"Unsupported architecture for bore binary: {arch}")


def format_ssh_command(host, port, identity_hint=DEFAULT_KEY_HINT, username="root"):
    """Format an OpenSSH command accepted by GPU Cloud Runner."""
    return shlex.join(["ssh", "-p", str(port), "-i", str(identity_hint), f"{username}@{host}"])


def ensure_workspace(workspace=WORKSPACE_DIR, colab_workspace=COLAB_WORKSPACE_DIR):
    """Ensure /workspace/gpu-jobs exists and maps to /content/workspace on Colab."""
    if not workspace.exists() and not workspace.is_symlink() and colab_workspace.parent.exists():
        colab_workspace.mkdir(parents=True, exist_ok=True)
        workspace.symlink_to(colab_workspace)
    else:
        workspace.mkdir(parents=True, exist_ok=True)
    jobs_dir = workspace / "gpu-jobs"
    jobs_dir.mkdir(parents=True, exist_ok=True)
    return jobs_dir


def run_checked(cmd, **kwargs):
    print("+", shlex.join(map(str, cmd)), flush=True)
    return subprocess.run(cmd, check=True, **kwargs)


def ensure_openssh_server():
    """Install openssh-server and sshpass if missing."""
    missing = []
    if not Path("/usr/sbin/sshd").is_file():
        missing.append("openssh-server")
    if not shutil.which("sshpass"):
        missing.append("sshpass")
    if not missing:
        return
    run_checked(["apt-get", "update", "-qq"])
    run_checked(["apt-get", "install", "-qq", "-y", *missing])


def write_secure_file(path, content, mode):
    path.write_text(content, encoding="utf-8")
    os.chmod(path, mode)


def start_sshd(public_key):
    """Configure authorized_keys and launch sshd in the background."""
    ensure_openssh_server()
    SSH_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(SSH_DIR, 0o700)
    write_secure_file(SSH_DIR / "authorized_keys", f"{public_key}\n", 0o600)
    write_secure_file(SSH_DIR / "environment", build_ssh_environment(), 0o600)
    Path("/run/sshd").mkdir(parents=True, exist_ok=True)
    run_checked(["ssh-keygen", "-A"])
    # Stop any stale sshd on port 22 before starting a fresh configured daemon.
    subprocess.run(["pkill", "-x", "sshd"], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    cmd = [
        "/usr/sbin/sshd",
        "-D",
        "-e",
        "-p",
        str(SSHD_PORT),
        "-o",
        "PermitRootLogin=prohibit-password",
        "-o",
        "AuthenticationMethods=publickey",
        "-o",
        "PasswordAuthentication=no",
        "-o",
        "KbdInteractiveAuthentication=no",
        "-o",
        "PermitUserEnvironment=yes",
        "-o",
        "DisableForwarding=yes",
    ]
    log_file = open("/tmp/colab-sshd.log", "w", encoding="utf-8")
    proc = subprocess.Popen(cmd, stdout=log_file, stderr=subprocess.STDOUT)
    time.sleep(0.5)
    if proc.poll() is not None:
        log_file.close()
        detail = Path("/tmp/colab-sshd.log").read_text(encoding="utf-8", errors="replace")
        raise RuntimeError(f"sshd failed to start:\n{detail}")
    return proc, log_file


def download_bytes(url, timeout=30):
    req = Request(url, headers={"User-Agent": "gpu-cloud-runner-colab"})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read()


def ensure_bore():
    """Download the static bore binary to /usr/local/bin/bore if missing."""
    existing = shutil.which("bore")
    if existing:
        return existing
    suffix = bore_asset_suffix()
    download_url = f"https://github.com/ekzhang/bore/releases/download/{DEFAULT_BORE_VERSION}/bore-{DEFAULT_BORE_VERSION}-{suffix}"
    try:
        release_json = json.loads(download_bytes("https://api.github.com/repos/ekzhang/bore/releases/latest", timeout=15))
        for asset in release_json.get("assets", []):
            name = str(asset.get("name") or "")
            if name.endswith(suffix) and asset.get("browser_download_url"):
                download_url = asset["browser_download_url"]
                break
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
        pass

    print(f"Downloading bore from {download_url}...", flush=True)
    archive_bytes = download_bytes(download_url, timeout=60)
    target = Path("/usr/local/bin/bore")
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as tar:
        member = next((m for m in tar.getmembers() if m.isfile() and Path(m.name).name == "bore"), None)
        if member is None:
            raise RuntimeError("bore binary not found inside release archive")
        extracted = tar.extractfile(member)
        if extracted is None:
            raise RuntimeError("Failed to extract bore binary")
        target.write_bytes(extracted.read())
    os.chmod(target, 0o755)
    return str(target)


def ensure_ngrok(authtoken):
    """Download ngrok if missing and configure its authtoken."""
    existing = shutil.which("ngrok")
    if not existing:
        arch = platform.machine().lower()
        ngrok_arch = "arm64" if arch in {"aarch64", "arm64"} else "amd64"
        url = f"https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-{ngrok_arch}.tgz"
        print(f"Downloading ngrok from {url}...", flush=True)
        archive_bytes = download_bytes(url, timeout=60)
        target = Path("/usr/local/bin/ngrok")
        with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as tar:
            member = next((m for m in tar.getmembers() if m.isfile() and Path(m.name).name == "ngrok"), None)
            if member is None:
                raise RuntimeError("ngrok binary not found inside archive")
            extracted = tar.extractfile(member)
            if extracted is None:
                raise RuntimeError("Failed to extract ngrok binary")
            target.write_bytes(extracted.read())
        os.chmod(target, 0o755)
        existing = str(target)
    run_checked([existing, "config", "add-authtoken", authtoken])
    return existing


def print_runtime_summary():
    """Show GPU, VRAM, and free disk space so the user knows which presets fit."""
    try:
        gpu = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        gpu = "No NVIDIA GPU detected (check Runtime -> Change runtime type)"
    usage = shutil.disk_usage(WORKSPACE_DIR if WORKSPACE_DIR.exists() else "/")
    free_gib = usage.free / (2**30)
    print(f"GPU: {gpu} | Free disk at /workspace: {free_gib:.1f} GiB", flush=True)


def run_pinggy_tunnel(host, identity_hint):
    cmd = [
        "sshpass",
        "-p",
        "",
        "ssh",
        "-p",
        "443",
        "-T",
        "-o",
        "StrictHostKeyChecking=no",
        "-o",
        "UserKnownHostsFile=/dev/null",
        "-o",
        "ServerAliveInterval=30",
        "-o",
        "ExitOnForwardFailure=yes",
        "-R",
        f"0:localhost:{SSHD_PORT}",
        f"tcp@{host}",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    printed = False
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            if not printed:
                endpoint = parse_pinggy_tcp_endpoint(line)
                if endpoint is not None:
                    printed = True
                    pub_host, pub_port = endpoint
                    ssh_cmd = format_ssh_command(pub_host, pub_port, identity_hint=identity_hint)
                    print("\nPaste this into GPU Cloud Runner:", flush=True)
                    print(ssh_cmd, flush=True)
                    print("Remote workspace: /workspace/gpu-jobs", flush=True)
                    print("Keep this cell running while using GPU Cloud Runner.\n", flush=True)
        return proc.wait()
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)


def run_bore_tunnel(bore_bin, server, identity_hint):
    cmd = [bore_bin, "local", str(SSHD_PORT), "--to", server]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    printed = False
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            if not printed:
                port = parse_bore_port(line)
                if port is not None:
                    printed = True
                    ssh_cmd = format_ssh_command(server, port, identity_hint=identity_hint)
                    print("\nPaste this into GPU Cloud Runner:", flush=True)
                    print(ssh_cmd, flush=True)
                    print("Remote workspace: /workspace/gpu-jobs", flush=True)
                    print("Keep this cell running while using GPU Cloud Runner.\n", flush=True)
        return proc.wait()
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)


def run_ngrok_tunnel(ngrok_bin, identity_hint):
    log_file = open("/tmp/colab-ngrok.log", "w", encoding="utf-8")
    proc = subprocess.Popen([ngrok_bin, "tcp", str(SSHD_PORT), "--log", "stdout"], stdout=log_file, stderr=subprocess.STDOUT)
    try:
        endpoint = None
        for _ in range(30):
            if proc.poll() is not None:
                break
            try:
                payload = json.loads(download_bytes("http://127.0.0.1:4040/api/tunnels", timeout=2))
                endpoint = parse_ngrok_tcp_endpoint(payload)
                if endpoint:
                    break
            except (OSError, URLError, TimeoutError, json.JSONDecodeError):
                time.sleep(0.5)
        if not endpoint:
            log_file.flush()
            detail = Path("/tmp/colab-ngrok.log").read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(f"Failed to read ngrok TCP tunnel endpoint:\n{detail}")
        host, port = endpoint
        ssh_cmd = format_ssh_command(host, port, identity_hint=identity_hint)
        print("\nPaste this into GPU Cloud Runner:", flush=True)
        print(ssh_cmd, flush=True)
        print("Remote workspace: /workspace/gpu-jobs", flush=True)
        print("Keep this cell running while using GPU Cloud Runner.\n", flush=True)
        return proc.wait()
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)
        log_file.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--public-key",
        default=os.environ.get("COLAB_SSH_PUBLIC_KEY", ""),
        help="Your local OpenSSH public key line (e.g. contents of ~/.ssh/id_ed25519.pub)",
    )
    parser.add_argument(
        "--identity-hint",
        default=DEFAULT_KEY_HINT,
        help="Local private key path printed in the ready-to-paste ssh command",
    )
    parser.add_argument(
        "--tunnel",
        choices=("pinggy", "bore", "ngrok"),
        default="pinggy",
        help="TCP tunnel provider (default: pinggy over port 443, no account required)",
    )
    parser.add_argument("--pinggy-host", default="free.pinggy.io", help="Pinggy relay host (default: free.pinggy.io)")
    parser.add_argument("--bore-server", default="bore.pub", help="bore relay host (default: bore.pub)")
    parser.add_argument(
        "--ngrok-token",
        default=os.environ.get("NGROK_AUTHTOKEN", ""),
        help="ngrok authtoken (required only with --tunnel ngrok)",
    )
    args = parser.parse_args()

    raw_key = args.public_key
    if not raw_key and sys.stdin.isatty():
        raw_key = input("Paste your local SSH public key (cat ~/.ssh/id_ed25519.pub): ")
    public_key = validate_public_key(raw_key)

    ensure_workspace()
    print_runtime_summary()
    sshd_proc, sshd_log = start_sshd(public_key)

    def handle_sigterm(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, handle_sigterm)
    try:
        if args.tunnel == "ngrok":
            if not args.ngrok_token:
                parser.error("--ngrok-token (or NGROK_AUTHTOKEN) is required when --tunnel ngrok")
            ngrok_bin = ensure_ngrok(args.ngrok_token)
            return run_ngrok_tunnel(ngrok_bin, args.identity_hint)
        if args.tunnel == "bore":
            bore_bin = ensure_bore()
            return run_bore_tunnel(bore_bin, args.bore_server, args.identity_hint)
        return run_pinggy_tunnel(args.pinggy_host, args.identity_hint)
    except KeyboardInterrupt:
        print("\nStopping Colab SSH tunnel...", flush=True)
        return 0
    finally:
        if sshd_proc.poll() is None:
            sshd_proc.terminate()
            sshd_proc.wait(timeout=5)
        sshd_log.close()


if __name__ == "__main__":
    raise SystemExit(main())
