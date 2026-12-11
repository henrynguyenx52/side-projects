#!/usr/bin/env python3
"""Stream SDR video through NVIDIA Maxine Video Super Resolution."""

import argparse
from contextlib import contextmanager
import ctypes
from dataclasses import dataclass
import fcntl
from fractions import Fraction
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time

import minimax_h3_installer as installer


NGX_COMPAT_DRIVER = "580.82.07"
NGX_COMPAT_VERSION = "580.196.11"
NGX_COMPAT_PACKAGE = f"libnvidia-gl-580={NGX_COMPAT_VERSION}-1ubuntu1"
NGX_COMPAT_ENV = "GPU_CLOUD_RUNNER_RTX_VSR_NGX"


class VsrFeatureUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class VideoInfo:
    width: int
    height: int
    fps: Fraction
    estimated_frames: int
    has_audio: bool


def probe_video(source):
    result = subprocess.run([
        "ffprobe", "-v", "error", "-of", "json",
        "-show_entries",
        "stream=codec_type,width,height,sample_aspect_ratio,avg_frame_rate,r_frame_rate,"
        "nb_frames,duration,color_transfer:stream_disposition=attached_pic:"
        "stream_side_data=rotation:format=duration",
        str(source),
    ], check=True, capture_output=True, text=True)
    payload = json.loads(result.stdout)
    streams = payload.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video" and
                  not s.get("disposition", {}).get("attached_pic")), None)
    if not video or not video.get("width") or not video.get("height"):
        raise ValueError(f"Không đọc được video: {source.name}")
    if video.get("color_transfer") in {"smpte2084", "arib-std-b67"}:
        raise ValueError(f"RTX VSR preset dùng video SDR. {source.name} có tín hiệu HDR.")

    width, height = video["width"], video["height"]
    sar = video.get("sample_aspect_ratio", "1:1")
    if sar not in {"N/A", "0:1", "0:0"}:
        width = max(1, round(width * Fraction(sar.replace(":", "/"))))
    rotation = next((item["rotation"] for item in video.get("side_data_list", [])
                     if "rotation" in item), 0)
    if rotation % 180 == 90:
        width, height = height, width

    fps = None
    for rate in (video.get("avg_frame_rate"), video.get("r_frame_rate")):
        if rate and rate not in {"N/A", "0/0"} and Fraction(rate) > 0:
            fps = Fraction(rate)
            break
    if fps is None:
        raise ValueError(f"Không đọc được FPS: {source.name}")

    duration = video.get("duration") or payload.get("format", {}).get("duration")
    frame_count = video.get("nb_frames", "")
    estimated_frames = round(float(duration) * fps) if duration and duration != "N/A" else (
        int(frame_count) if frame_count.isdecimal() else 0
    )
    return VideoInfo(width, height, fps, estimated_frames, any(s["codec_type"] == "audio" for s in streams))


def frame_dimensions(width, height, size):
    if size == "portrait":
        out_w, out_h = 1072, 1920
        ratio = Fraction(out_w, out_h)
        crop_w = min(width, max(1, round(height * ratio)))
        crop_h = min(height, max(1, round(width / ratio)))
    else:
        crop_w, crop_h = width, height
        scale = 2 if size == "2x" else min(4, Fraction(1080, min(width, height)))
        out_w = round(width * scale / 8) * 8
        out_h = round(height * scale / 8) * 8

    if not (crop_w <= out_w <= crop_w * 4 and crop_h <= out_h <= crop_h * 4
            and (out_w, out_h) != (crop_w, crop_h) and 64 <= min(out_w, out_h)
            and max(out_w, out_h) <= 8192):
        raise ValueError(
            f"Kích thước {crop_w}×{crop_h} → {out_w}×{out_h} nằm ngoài giới hạn upscale của preset. "
            "Hãy thử chế độ Giữ tỷ lệ gốc hoặc 2x."
        )
    return (crop_w, crop_h), (out_w, out_h)


def ensure_runtime():
    if sys.platform != "linux" or platform.machine() != "x86_64" or sys.version_info < (3, 10):
        raise RuntimeError("NVIDIA VFX cần Linux x86_64 và Python 3.10 trở lên trên GPU cloud")
    installer.ensure_torch(sys.executable)
    try:
        import nvvfx
    except ModuleNotFoundError as error:
        if error.name != "nvvfx":
            raise
        installer.emit_progress(17, "Cài NVIDIA VFX từ kho wheel chính thức")
        pip = ["uv", "pip", "install", "--python", sys.executable] if shutil.which("uv") else [
            sys.executable, "-m", "pip", "install",
        ]
        installer.run([*pip, "--index-url", "https://pypi.nvidia.com", "--only-binary", ":all:", "nvidia-vfx>=0.2.0.0"])
        import nvvfx
    import torch
    return torch, nvvfx


def prepare_ngx_compat(cache_root):
    directory = cache_root / f"ngx-{NGX_COMPAT_VERSION}"
    directory.mkdir(parents=True, exist_ok=True)
    library = directory / "libnvidia-ngx.so.1"
    with (directory / ".download.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if library.is_file():
            return directory
        if not shutil.which("apt-get") or not shutil.which("dpkg-deb"):
            raise RuntimeError("Cần APT và dpkg-deb để lấy thư viện NGX tương thích")

        with tempfile.TemporaryDirectory(prefix="package-", dir=directory) as temporary:
            stage = Path(temporary)
            installer.run(["apt-get", "download", NGX_COMPAT_PACKAGE], cwd=stage)
            package = next(stage.glob("libnvidia-gl-580_*.deb"))
            extracted = stage / "extracted"
            installer.run(["dpkg-deb", "-x", str(package), str(extracted)])
            source = extracted / f"usr/lib/x86_64-linux-gnu/libnvidia-ngx.so.{NGX_COMPAT_VERSION}"
            source.replace(library)
    return directory


def retry_with_ngx_compat(gpu, driver, error):
    if "NVIDIA L4" not in gpu or driver != NGX_COMPAT_DRIVER or os.environ.get(NGX_COMPAT_ENV):
        raise RuntimeError(f"RTX VSR không nạp được hiệu ứng trên {gpu} · driver {driver}: {error}") from error

    installer.emit_progress(26, f"Chuẩn bị NGX {NGX_COMPAT_VERSION} cho RTX VSR")
    cache = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "gpu-cloud-runner" / "rtx-vsr"
    try:
        directory = prepare_ngx_compat(cache)
    except (OSError, RuntimeError, StopIteration, subprocess.CalledProcessError) as compat_error:
        raise RuntimeError(f"RTX VSR lỗi -14 trên driver {driver}. Không chuẩn bị được NGX: {compat_error}") from compat_error
    environment = os.environ.copy()
    environment[NGX_COMPAT_ENV] = NGX_COMPAT_VERSION
    library_path = environment.get("LD_LIBRARY_PATH")
    environment["LD_LIBRARY_PATH"] = f"{directory}:{library_path}" if library_path else str(directory)
    print(f"Thử lại RTX VSR với NGX {NGX_COMPAT_VERSION} chỉ trong tiến trình job", flush=True)
    # The dynamic loader reads LD_LIBRARY_PATH at process startup.
    os.execve(sys.executable, [sys.executable, *sys.argv], environment)


@contextmanager
def ffmpeg_process(command, **streams):
    with subprocess.Popen(command, **streams) as process:
        try:
            yield process
        finally:
            if process.poll() is None:
                process.kill()


def stream_video(source, destination, info, crop, target, upscale_frame, progress, *, sharpen=False):
    crop_w, crop_h = crop
    out_w, out_h = target
    filters = (
        f"fps=fps={info.fps}:start_time=0,scale={info.width}:{info.height},"
        f"setsar=1,format=rgb24,crop={crop_w}:{crop_h}"
    )
    ffmpeg = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-xerror"]
    decode = [*ffmpeg, "-i", str(source), "-map", "0:V:0", "-vf", filters,
              "-c:v", "rawvideo", "-pix_fmt", "rgb24", "-threads", "1", "-f", "rawvideo", "pipe:1"]
    sharpen_filter = ["-vf", "format=yuv420p,unsharp=5:5:0.40:5:5:0.0"] if sharpen else []
    encode = [
        *ffmpeg, "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", f"{out_w}x{out_h}",
        "-framerate", str(info.fps), "-i", "pipe:0", "-i", str(source),
        "-map", "0:v:0", "-map", "1:a?", *sharpen_filter,
        "-c:v", "libx264", "-preset", "fast", "-crf", "14",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(destination),
    ]
    frame_bytes = crop_w * crop_h * 3
    frames = 0
    with ffmpeg_process(decode, stdout=subprocess.PIPE) as decoder, ffmpeg_process(
        encode, stdin=subprocess.PIPE,
    ) as encoder:
        try:
            while raw_frame := decoder.stdout.read(frame_bytes):
                if len(raw_frame) != frame_bytes:
                    raise RuntimeError(f"FFmpeg trả frame thiếu dữ liệu ở frame {frames + 1}")
                encoder.stdin.write(upscale_frame(raw_frame))
                frames += 1
                progress(frames)
            if decoder.wait() != 0 or not frames:
                raise RuntimeError(f"FFmpeg không giải mã được video: {source.name}")
            encoder.stdin.close()
        except BrokenPipeError as error:
            raise RuntimeError(f"FFmpeg dừng khi đang ghi video: {source.name}") from error
        if encoder.wait() != 0:
            raise RuntimeError(f"FFmpeg lỗi khi xuất MP4: {source.name}")
    return frames


def upscale_video(source, destination, info, crop, target, quality, torch, nvvfx, progress, *, sharpen=False):
    crop_w, crop_h = crop
    out_w, out_h = target
    quality_level = getattr(nvvfx.VideoSuperRes.QualityLevel, quality.upper())
    with torch.inference_mode(), nvvfx.VideoSuperRes(quality=quality_level) as effect:
        effect.output_width, effect.output_height = target
        try:
            effect.load()
        except nvvfx.NvVFXError as error:
            if "code -14" not in str(error):
                raise
            raise VsrFeatureUnavailable(str(error)) from error

        def upscale_frame(raw_frame):
            frame = torch.frombuffer(bytearray(raw_frame), dtype=torch.uint8).reshape(crop_h, crop_w, 3)
            frame = frame.to("cuda").permute(2, 0, 1).contiguous().float().div_(255)
            torch.cuda.synchronize()
            result = effect.run(frame)
            torch.cuda.synchronize()
            output = torch.from_dlpack(result.image)
            # Convert SDK-owned output to independent packed RGB before the next call.
            pixels = output.mul(255).round_().clamp_(0, 255).to(torch.uint8)
            packed = pixels.permute(1, 2, 0).contiguous().cpu()
            return ctypes.string_at(packed.data_ptr(), packed.numel())

        sample = upscale_frame(bytes([128]) * (crop_w * crop_h * 3))
        if len(sample) != out_w * out_h * 3 or not any(sample):
            raise RuntimeError("NVIDIA VFX trả frame sai kích thước hoặc đen trong phép thử GPU")
        started = time.monotonic()
        frames = stream_video(source, destination, info, crop, target, upscale_frame, progress, sharpen=sharpen)
        return frames, time.monotonic() - started


def main():
    parser = argparse.ArgumentParser(description="NVIDIA RTX Video Super Resolution")
    parser.add_argument("--inputs", nargs="+", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--quality", choices=("ultra", "high"), default="ultra")
    parser.add_argument("--size", choices=("short-edge", "portrait", "2x"), default="short-edge")
    parser.add_argument("--sharpen", action="store_true", help="Làm nét luma nhẹ sau RTX VSR")
    args = parser.parse_args()
    if len(args.inputs) > 10:
        parser.error("RTX VSR nhận tối đa 10 video")

    installer.reexec_with_torch_python_if_available()
    timings = {}
    args.output_dir.mkdir(parents=True, exist_ok=True)
    installer.emit_progress(8, "Kiểm tra video và GPU NVIDIA")
    with installer.record_stage(timings, "setup"):
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            installer.ensure_system_tools()
        plans = []
        for source in args.inputs:
            source = source.resolve(strict=True)
            info = probe_video(source)
            crop, target = frame_dimensions(info.width, info.height, args.size)
            plans.append((source, info, crop, target))
        torch, nvvfx = ensure_runtime()

    gpu = torch.cuda.get_device_name(0)
    driver = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
        text=True, timeout=10,
    ).splitlines()[0].strip()
    print(f"RTX VSR {args.quality.upper()} · {gpu} · NVIDIA driver {driver}", flush=True)
    video_reports = []
    feature_error = None
    with tempfile.TemporaryDirectory(prefix="rtx-vsr-", dir=args.output_dir.parent) as temporary:
        for index, (source, info, crop, target) in enumerate(plans):
            base = 25 + 70 * index / len(plans)
            stage = f"RTX VSR {index + 1}/{len(plans)} · {source.name}"
            installer.emit_progress(base, stage)
            print(f"{stage} · {info.width}×{info.height} → {target[0]}×{target[1]} · {info.fps} FPS", flush=True)

            def progress(frames):
                if frames == 1 or frames % 24 == 0:
                    fraction = min(frames / info.estimated_frames, 0.99) if info.estimated_frames else 0
                    installer.emit_progress(base + 70 * fraction / len(plans), f"{stage} · {frames} frame")

            staged = Path(temporary) / f"{index}.mp4"
            started = time.monotonic()
            try:
                frames, seconds = upscale_video(
                    source, staged, info, crop, target, args.quality, torch, nvvfx, progress,
                    sharpen=args.sharpen,
                )
            except VsrFeatureUnavailable as error:
                if video_reports:
                    raise
                feature_error = error
                break
            destination = args.output_dir / f"{source.stem}_rtx-vsr.mp4"
            suffix = 2
            while destination.exists():
                destination = args.output_dir / f"{source.stem}_rtx-vsr_{suffix}.mp4"
                suffix += 1
            staged.replace(destination)
            print(f"Xuất {destination.name} · {frames} frame trong {seconds:.2f}s ({frames / seconds:.2f} FPS xử lý)", flush=True)
            video_reports.append({
                "source": source.name,
                "output": destination.name,
                "src_size": [info.width, info.height],
                "target_size": list(target),
                "frame_count": frames,
                "fps": str(info.fps),
                "audio": info.has_audio,
                "processing_seconds": round(seconds, 3),
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "processing_fps": round(frames / seconds, 2),
            })

    if feature_error is not None:
        retry_with_ngx_compat(gpu, driver, feature_error)

    report = {
        "upscaler": "NVIDIA RTX Video Super Resolution",
        "gpu": gpu,
        "driver": driver,
        "ngx_compat_version": os.environ.get(NGX_COMPAT_ENV),
        "quality": args.quality,
        "size": args.size,
        "sharpen": args.sharpen,
        "videos": video_reports,
        "outputs": [video["output"] for video in video_reports],
        "timings_seconds": timings,
    }
    (args.output_dir / "run-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    installer.emit_progress(99, f"Hoàn tất RTX VSR · {len(video_reports)} video")


if __name__ == "__main__":
    main()
