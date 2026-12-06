#!/usr/bin/env python3
"""Open a temporary Modal GPU Sandbox for the runner's existing H3 presets."""

import argparse
import asyncio
from pathlib import Path
import shlex
import ssl
import sys


SSH_PORT = 22
LOCAL_HOST = "127.0.0.1"
DEFAULT_VOLUME_NAME = "minimax-h3"
VOLUME_MOUNT_PATH = "/mnt/minimax-h3"


def build_ssh_startup(cache_dir=None):
    env_vars = [
        "HF_XET_RECONSTRUCTION_DOWNLOAD_BUFFER_SIZE=1gb",
        "HF_XET_RECONSTRUCTION_DOWNLOAD_BUFFER_LIMIT=4gb",
        "UV_SYSTEM_PYTHON=1",
    ]
    if cache_dir:
        env_vars.append(f"MINIMAX_H3_MODEL_CACHE={cache_dir}")
    set_env = " ".join(env_vars)
    return f"""
install -d -m 700 /root/.ssh
install -m 600 /tmp/runner.pub /root/.ssh/authorized_keys
install -d -m 755 /run/sshd /workspace
ssh-keygen -A
exec /usr/sbin/sshd -D -e \\
    -o PermitRootLogin=prohibit-password \\
    -o AuthenticationMethods=publickey \\
    -o PasswordAuthentication=no \\
    -o KbdInteractiveAuthentication=no \\
    -o 'SetEnv={set_env}' \\
    -o DisableForwarding=yes
"""


async def transfer(reader, writer):
    while data := await reader.read(65536):
        writer.write(data)
        await writer.drain()


async def proxy_ssh(local_reader, local_writer, remote_host, remote_port, context):
    remote_writer = None
    try:
        remote_reader, remote_writer = await asyncio.wait_for(
            asyncio.open_connection(remote_host, remote_port, ssl=context), timeout=12
        )
        transfers = (
            asyncio.create_task(transfer(local_reader, remote_writer)),
            asyncio.create_task(transfer(remote_reader, local_writer)),
        )
        try:
            done, _ = await asyncio.wait(transfers, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in transfers:
                task.cancel()
            await asyncio.gather(*transfers, return_exceptions=True)
    except (OSError, TimeoutError) as error:
        print(f"Modal SSH tunnel: {error}", file=sys.stderr)
    finally:
        local_writer.close()
        if remote_writer is not None:
            remote_writer.close()


async def serve_ssh(sandbox, tunnel, identity):
    remote_host, remote_port = tunnel.tls_socket
    context = ssl.create_default_context()

    async def connect(reader, writer):
        await proxy_ssh(reader, writer, remote_host, remote_port, context)

    async with await asyncio.start_server(connect, LOCAL_HOST, 0) as server:
        local_port = server.sockets[0].getsockname()[1]
        ssh_command = shlex.join(["ssh", "-p", str(local_port), "-i", str(identity), f"root@{LOCAL_HOST}"])
        print(f"\nPaste this into GPU Cloud Runner:\n{ssh_command}\n", flush=True)
        print("Keep this terminal open. Press Ctrl+C after the runner has downloaded the outputs.", flush=True)
        await sandbox.wait.aio(raise_on_termination=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--region",
        action="append",
        metavar="REGION",
        help="Pin a Modal container region (repeatable). Omit to let Modal choose without a region surcharge.",
    )
    parser.add_argument("--gpu", default="RTX-PRO-6000", help="Modal GPU type (default: RTX-PRO-6000)")
    parser.add_argument("--cpu", type=float, default=2.0, help="Reserved Sandbox CPU cores (default: 2)")
    parser.add_argument("--memory-gib", type=int, default=64, help="Reserved Sandbox RAM in GiB (default: 64)")
    parser.add_argument("--minutes", type=int, default=60, help="Maximum Sandbox runtime in minutes (default: 60)")
    parser.add_argument("--identity", type=Path, default=Path("~/.ssh/gpu-cloud-runner-modal"), help="SSH key path with a matching .pub file")
    parser.add_argument("--volume", default=DEFAULT_VOLUME_NAME, help="Modal Volume name for caching MiniMax H3 models (default: minimax-h3)")
    parser.add_argument("--no-volume", action="store_true", help="Disable Modal Volume cache and use Sandbox ephemeral disk only")
    args = parser.parse_args()
    if not 1 <= args.minutes <= 1440:
        parser.error("--minutes must be between 1 and 1440")
    if args.memory_gib < 1:
        parser.error("--memory-gib must be positive")
    if not args.cpu > 0:
        parser.error("--cpu must be positive")
    identity = args.identity.expanduser().absolute()
    public_key = identity.with_name(f"{identity.name}.pub")
    if not (identity.is_file() and public_key.is_file()):
        parser.error(f"SSH key pair required: {identity} and {public_key}")

    try:
        import modal
    except ImportError:
        parser.error("Install the Modal SDK in this Python environment with python -m pip install modal")

    volumes = {}
    cache_dir = None
    if not args.no_volume and args.volume:
        volumes[VOLUME_MOUNT_PATH] = modal.Volume.from_name(args.volume, create_if_missing=False)
        cache_dir = VOLUME_MOUNT_PATH

    image = (
        modal.Image.debian_slim(python_version="3.12")
        .apt_install("openssh-server", "ca-certificates", "git", "ffmpeg", "aria2", "curl")
        .run_commands("rm -f /etc/ssh/ssh_host_*")
        # Pin to torch 2.13.0+cu130 so prebuilt SageAttention 2.2.0 wheels match sm80/86/89/90/120 while keeping CUDA 13 int8.
        .pip_install(
            "torch==2.13.0",
            "torchvision==0.28.0",
            "torchaudio==2.11.0",
            index_url="https://download.pytorch.org/whl/cu130",
        )
        .pip_install("huggingface-hub", "hf-xet>=1.7.0", "uv")
        .add_local_file(public_key, "/tmp/runner.pub")
    )
    app = modal.App.lookup("gpu-cloud-runner-h3", create_if_missing=True)
    volume_note = f" · volume={args.volume}->{VOLUME_MOUNT_PATH}" if cache_dir else " · volume=disabled"
    region_note = f"requested regions: {', '.join(args.region)}" if args.region else "automatic region (1.00× region multiplier)"
    print(f"Starting Modal Sandbox with {args.gpu}{volume_note} · {region_note} · up to {args.minutes} min…", flush=True)
    with modal.enable_output():
        sandbox_kwargs = dict(
            app=app,
            image=image,
            gpu=args.gpu,
            cpu=args.cpu,
            memory=args.memory_gib * 1024,
            timeout=args.minutes * 60,
            volumes=volumes,
            encrypted_ports=[SSH_PORT],
            readiness_probe=modal.Probe.with_tcp(SSH_PORT),
        )
        if args.region:
            sandbox_kwargs["region"] = args.region
        sandbox = modal.Sandbox.create(
            "bash", "-ec", build_ssh_startup(cache_dir=cache_dir),
            **sandbox_kwargs,
        )
    try:
        print(f"Sandbox: {sandbox.object_id}", flush=True)
        sandbox.wait_until_ready()
        asyncio.run(serve_ssh(sandbox, sandbox.tunnels()[SSH_PORT], identity))
    except KeyboardInterrupt:
        pass
    finally:
        sandbox.terminate()
        print("Modal Sandbox stopped.", flush=True)


if __name__ == "__main__":
    main()
