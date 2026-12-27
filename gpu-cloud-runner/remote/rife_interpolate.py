#!/usr/bin/env python3
"""Pure-PyTorch RIFE v4.26 GPU frame interpolator (arbitrary FPS, streaming FFmpeg)."""

import argparse
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import time
from urllib.request import Request, urlopen
import zipfile


RIFE_MODEL_URL = "https://huggingface.co/Bash2X/RIFE-Models/resolve/main/RIFE_v4.26.zip"
RIFE_MODEL_SUBPATH = Path("rife") / "v4.26" / "flownet.pkl"
DEFAULT_CACHE_DIR = "/mnt/minimax-h3"
PAD_MULTIPLE = 64
SCENE_CUT_THRESHOLD = 0.30

_BACKWARP_GRID = {}


def warp(ten_input, ten_flow):
    import torch
    import torch.nn.functional as F

    key = (str(ten_flow.device), tuple(ten_flow.size()))
    grid = _BACKWARP_GRID.get(key)
    if grid is None:
        ten_h = (
            torch.linspace(-1.0, 1.0, ten_flow.shape[3], device=ten_flow.device)
            .view(1, 1, 1, ten_flow.shape[3])
            .expand(ten_flow.shape[0], -1, ten_flow.shape[2], -1)
        )
        ten_v = (
            torch.linspace(-1.0, 1.0, ten_flow.shape[2], device=ten_flow.device)
            .view(1, 1, ten_flow.shape[2], 1)
            .expand(ten_flow.shape[0], -1, -1, ten_flow.shape[3])
        )
        grid = torch.cat([ten_h, ten_v], 1)
        _BACKWARP_GRID[key] = grid

    norm_flow = torch.cat(
        [
            ten_flow[:, 0:1, :, :] / ((ten_input.shape[3] - 1.0) / 2.0),
            ten_flow[:, 1:2, :, :] / ((ten_input.shape[2] - 1.0) / 2.0),
        ],
        1,
    )
    sample_grid = (grid + norm_flow).permute(0, 2, 3, 1).to(dtype=ten_input.dtype)
    return F.grid_sample(
        input=ten_input,
        grid=sample_grid,
        mode="bilinear",
        padding_mode="border",
        align_corners=True,
    )


def build_ifnet():
    """Construct RIFE v4.25/v4.26 IFNet lazily so pure helpers work without torch."""
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    def _conv(in_planes, out_planes, kernel_size=3, stride=1, padding=1, dilation=1):
        return nn.Sequential(
            nn.Conv2d(
                in_planes,
                out_planes,
                kernel_size=kernel_size,
                stride=stride,
                padding=padding,
                dilation=dilation,
                bias=True,
            ),
            nn.LeakyReLU(0.2, True),
        )

    class Head(nn.Module):
        def __init__(self):
            super().__init__()
            self.cnn0 = nn.Conv2d(3, 16, 3, 2, 1)
            self.cnn1 = nn.Conv2d(16, 16, 3, 1, 1)
            self.cnn2 = nn.Conv2d(16, 16, 3, 1, 1)
            self.cnn3 = nn.ConvTranspose2d(16, 4, 4, 2, 1)
            self.relu = nn.LeakyReLU(0.2, True)

        def forward(self, x, feat=False):
            x0 = self.cnn0(x)
            x = self.relu(x0)
            x1 = self.cnn1(x)
            x = self.relu(x1)
            x2 = self.cnn2(x)
            x = self.relu(x2)
            x3 = self.cnn3(x)
            if feat:
                return [x0, x1, x2, x3]
            return x3

    class ResConv(nn.Module):
        def __init__(self, c, dilation=1):
            super().__init__()
            self.conv = nn.Conv2d(c, c, 3, 1, dilation, dilation=dilation, groups=1)
            self.beta = nn.Parameter(torch.ones((1, c, 1, 1)), requires_grad=True)
            self.relu = nn.LeakyReLU(0.2, True)

        def forward(self, x):
            return self.relu(self.conv(x) * self.beta + x)

    class IFBlock(nn.Module):
        def __init__(self, in_planes, c=64):
            super().__init__()
            self.conv0 = nn.Sequential(
                _conv(in_planes, c // 2, 3, 2, 1),
                _conv(c // 2, c, 3, 2, 1),
            )
            self.convblock = nn.Sequential(*(ResConv(c) for _ in range(8)))
            self.lastconv = nn.Sequential(
                nn.ConvTranspose2d(c, 4 * 13, 4, 2, 1),
                nn.PixelShuffle(2),
            )

        def forward(self, x, flow=None, scale=1):
            x = F.interpolate(x, scale_factor=1.0 / scale, mode="bilinear", align_corners=False)
            if flow is not None:
                flow = F.interpolate(flow, scale_factor=1.0 / scale, mode="bilinear", align_corners=False) * (1.0 / scale)
                x = torch.cat((x, flow), 1)
            feat = self.conv0(x)
            feat = self.convblock(feat)
            tmp = self.lastconv(feat)
            tmp = F.interpolate(tmp, scale_factor=scale, mode="bilinear", align_corners=False)
            flow = tmp[:, :4] * scale
            mask = tmp[:, 4:5]
            feat = tmp[:, 5:]
            return flow, mask, feat

    class IFNet(nn.Module):
        def __init__(self):
            super().__init__()
            self.block0 = IFBlock(7 + 8, c=192)
            self.block1 = IFBlock(8 + 4 + 8 + 8, c=128)
            self.block2 = IFBlock(8 + 4 + 8 + 8, c=96)
            self.block3 = IFBlock(8 + 4 + 8 + 8, c=64)
            self.block4 = IFBlock(8 + 4 + 8 + 8, c=32)
            self.encode = Head()

        def forward(self, img0, img1, timestep=0.5, scale_list=(16, 8, 4, 2, 1)):
            ts = img0.new_full((img0.shape[0], 1, img0.shape[2], img0.shape[3]), float(timestep))
            f0 = self.encode(img0[:, :3])
            f1 = self.encode(img1[:, :3])
            warped_img0 = img0
            warped_img1 = img1
            flow = None
            mask = None
            feat = None
            blocks = (self.block0, self.block1, self.block2, self.block3, self.block4)
            for idx, block in enumerate(blocks):
                if flow is None:
                    flow, mask, feat = block(
                        torch.cat((img0[:, :3], img1[:, :3], f0, f1, ts), 1),
                        None,
                        scale=scale_list[idx],
                    )
                else:
                    wf0 = warp(f0, flow[:, :2])
                    wf1 = warp(f1, flow[:, 2:4])
                    fd, mask, feat = block(
                        torch.cat((warped_img0[:, :3], warped_img1[:, :3], wf0, wf1, ts, mask, feat), 1),
                        flow,
                        scale=scale_list[idx],
                    )
                    flow = flow + fd
                warped_img0 = warp(img0, flow[:, :2])
                warped_img1 = warp(img1, flow[:, 2:4])
            blend = torch.sigmoid(mask)
            return warped_img0 * blend + warped_img1 * (1.0 - blend)

    return IFNet()


def resolve_rife_weights_path(comfyui=None, cache_dir=None):
    raw_cache = (
        cache_dir
        if cache_dir is not None
        else (
            os.environ.get("SCAIL2_MODEL_CACHE")
            or os.environ.get("MINIMAX_H3_MODEL_CACHE")
            or DEFAULT_CACHE_DIR
        )
    )
    if raw_cache:
        candidate_root = Path(raw_cache)
        cached = candidate_root / RIFE_MODEL_SUBPATH
        if cached.is_file() and cached.stat().st_size > 1_000_000:
            return cached
        if candidate_root.is_dir() and os.access(candidate_root, os.W_OK):
            return cached
    if comfyui is not None:
        return Path(comfyui).resolve() / "models" / RIFE_MODEL_SUBPATH
    return Path.home() / ".cache" / "gpu-cloud-runner" / RIFE_MODEL_SUBPATH


def ensure_rife_weights(comfyui=None, cache_dir=None, url=RIFE_MODEL_URL):
    weights_path = resolve_rife_weights_path(comfyui=comfyui, cache_dir=cache_dir)
    if weights_path.is_file() and weights_path.stat().st_size > 1_000_000:
        print(f"RIFE v4.26 đã có sẵn: {weights_path}", flush=True)
        return weights_path

    weights_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = weights_path.with_suffix(".zip.part")
    tmp_pkl = weights_path.with_suffix(".pkl.part")
    print(f"Tải RIFE v4.26 (~22 MB) từ {url}", flush=True)
    try:
        request = Request(url, headers={"User-Agent": "gpu-cloud-runner/1.0"})
        with urlopen(request, timeout=120) as response, tmp_zip.open("wb") as handle:
            shutil.copyfileobj(response, handle, length=1024 * 1024)
        with zipfile.ZipFile(tmp_zip, "r") as archive:
            member = next(
                (
                    name
                    for name in archive.namelist()
                    if name.endswith("flownet.pkl") and not name.startswith("__MACOSX/")
                ),
                None,
            )
            if member is None:
                raise RuntimeError("Archive RIFE v4.26 không chứa flownet.pkl")
            with archive.open(member) as src, tmp_pkl.open("wb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 1024)
        tmp_pkl.replace(weights_path)
        print(f"Đã tải RIFE v4.26 → {weights_path} ({weights_path.stat().st_size / 2**20:.1f} MiB)", flush=True)
        return weights_path
    finally:
        tmp_zip.unlink(missing_ok=True)
        tmp_pkl.unlink(missing_ok=True)


def load_rife_model(weights_path, device=None):
    import torch

    if device is None:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = build_ifnet()
    raw_state = torch.load(str(weights_path), map_location="cpu", weights_only=False)
    state = {
        (key[7:] if key.startswith("module.") else key): value
        for key, value in raw_state.items()
    }
    model.load_state_dict(state, strict=False)
    model.eval()
    model.to(device)
    return model, device


def build_frame_schedule(src_frames, src_fps, dst_fps):
    """Map each output frame index at dst_fps to (i0, i1, t) in source frame space."""
    if src_frames < 1:
        raise ValueError(f"Số frame nguồn không hợp lệ: {src_frames}")
    if src_fps <= 0 or dst_fps <= 0:
        raise ValueError(f"FPS không hợp lệ: src={src_fps}, dst={dst_fps}")
    dst_frames = max(1, int(round(src_frames * float(dst_fps) / float(src_fps))))
    ratio = float(src_fps) / float(dst_fps)
    schedule = []
    max_index = src_frames - 1
    for out_idx in range(dst_frames):
        pos = min(out_idx * ratio, float(max_index))
        i0 = int(math.floor(pos))
        i1 = min(i0 + 1, max_index)
        t = pos - i0
        if i0 == i1 or t < 1e-4:
            schedule.append((i0, i0, 0.0))
        elif t > 1.0 - 1e-4:
            schedule.append((i1, i1, 0.0))
        else:
            schedule.append((i0, i1, t))
    return schedule


def pad_dimensions(width, height, multiple=PAD_MULTIPLE):
    pad_w = (multiple - (width % multiple)) % multiple
    pad_h = (multiple - (height % multiple)) % multiple
    return pad_w, pad_h


def probe_video_stream(source):
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-of",
            "json",
            "-show_entries",
            "stream=codec_type,width,height,avg_frame_rate,r_frame_rate,nb_frames,duration:format=duration",
            str(source),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)
    streams = payload.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        raise RuntimeError(f"Không tìm thấy video stream trong {source}")
    width = int(video["width"])
    height = int(video["height"])
    fps = None
    for rate in (video.get("avg_frame_rate"), video.get("r_frame_rate")):
        if rate and rate not in {"N/A", "0/0"} and Fraction(rate) > 0:
            fps = float(Fraction(rate))
            break
    if fps is None:
        raise RuntimeError(f"Không đọc được FPS của {source}")
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    raw_frames = video.get("nb_frames", "")
    if isinstance(raw_frames, str) and raw_frames.isdigit() and int(raw_frames) > 0:
        nb_frames = int(raw_frames)
    else:
        duration = video.get("duration") or payload.get("format", {}).get("duration")
        nb_frames = max(1, int(round(float(duration) * fps))) if duration and duration != "N/A" else 0
    return {
        "width": width,
        "height": height,
        "fps": fps,
        "nb_frames": nb_frames,
        "has_audio": has_audio,
    }


def _rgb_bytes_to_tensor(raw_bytes, width, height, device, pad_w, pad_h):
    import numpy as np
    import torch
    import torch.nn.functional as F

    arr = np.frombuffer(raw_bytes, dtype=np.uint8).reshape(height, width, 3)
    tensor = torch.from_numpy(arr.copy()).to(device=device, dtype=torch.float32)
    tensor = tensor.permute(2, 0, 1).unsqueeze(0).div_(255.0)
    if pad_w or pad_h:
        tensor = F.pad(tensor, (0, pad_w, 0, pad_h), mode="replicate")
    return tensor


def _tensor_to_rgb_bytes(tensor, width, height):
    import torch

    cropped = tensor[0, :, :height, :width].clamp_(0.0, 1.0).mul_(255.0).round_()
    return cropped.to(dtype=torch.uint8).permute(1, 2, 0).contiguous().cpu().numpy().tobytes()


def interpolate_video(
    source,
    destination,
    target_fps=30.0,
    *,
    comfyui=None,
    cache_dir=None,
    crf=6,
    scale=1.0,
    model=None,
    device=None,
):
    import torch

    source = Path(source).resolve()
    destination = Path(destination).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    info = probe_video_stream(source)
    width, height = info["width"], info["height"]
    src_fps = info["fps"]
    frame_size = width * height * 3

    if model is None or device is None:
        weights_path = ensure_rife_weights(comfyui=comfyui, cache_dir=cache_dir)
        model, device = load_rife_model(weights_path, device=device)

    pad_w, pad_h = pad_dimensions(width, height)
    scale_list = (16.0 / scale, 8.0 / scale, 4.0 / scale, 2.0 / scale, 1.0 / scale)
    use_amp = device.type == "cuda"

    # Decode source frames into RAM (at 512x928, 320 frames is only ~450 MB).
    decoder = subprocess.Popen(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(source),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ],
        stdout=subprocess.PIPE,
    )
    raw_frames = []
    assert decoder.stdout is not None
    try:
        while True:
            chunk = decoder.stdout.read(frame_size)
            if not chunk or len(chunk) < frame_size:
                break
            raw_frames.append(chunk)
    finally:
        decoder.stdout.close()
        ret = decoder.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg decode thất bại khi đọc {source} (exit {ret})")

    if not raw_frames:
        raise RuntimeError(f"Không giải mã được frame nào từ {source}")

    schedule = build_frame_schedule(len(raw_frames), src_fps, target_fps)
    tmp_out = destination.with_name(f"{destination.stem}.rife.tmp.mp4")
    encode_cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "warning",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        f"{float(target_fps):.6f}",
        "-i",
        "pipe:0",
    ]
    if info["has_audio"]:
        encode_cmd += ["-i", str(source), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy", "-shortest"]
    else:
        encode_cmd += ["-map", "0:v:0"]
    encode_cmd += [
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        str(int(crf)),
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(tmp_out),
    ]

    encoder = subprocess.Popen(encode_cmd, stdin=subprocess.PIPE)
    assert encoder.stdin is not None
    cached_idx0 = -1
    cached_idx1 = -1
    t0 = None
    t1 = None
    interpolated_count = 0
    scene_cuts = 0

    try:
        with torch.inference_mode():
            for i0, i1, ts in schedule:
                if i0 == i1 or ts == 0.0:
                    encoder.stdin.write(raw_frames[i0])
                    continue
                if cached_idx0 != i0:
                    if cached_idx1 == i0 and t1 is not None:
                        t0 = t1
                    else:
                        t0 = _rgb_bytes_to_tensor(raw_frames[i0], width, height, device, pad_w, pad_h)
                    cached_idx0 = i0
                if cached_idx1 != i1:
                    t1 = _rgb_bytes_to_tensor(raw_frames[i1], width, height, device, pad_w, pad_h)
                    cached_idx1 = i1

                # Avoid ghosting across hard scene cuts.
                if float(torch.mean(torch.abs(t0 - t1))) > SCENE_CUT_THRESHOLD:
                    scene_cuts += 1
                    encoder.stdin.write(raw_frames[i0 if ts < 0.5 else i1])
                    continue

                if use_amp:
                    with torch.amp.autocast("cuda", dtype=torch.float16):
                        pred = model(t0, t1, timestep=ts, scale_list=scale_list)
                else:
                    pred = model(t0, t1, timestep=ts, scale_list=scale_list)
                encoder.stdin.write(_tensor_to_rgb_bytes(pred, width, height))
                interpolated_count += 1
    finally:
        encoder.stdin.close()
        enc_ret = encoder.wait()
        del t0, t1
        if device.type == "cuda":
            torch.cuda.empty_cache()

    if enc_ret != 0 or not tmp_out.is_file() or tmp_out.stat().st_size == 0:
        tmp_out.unlink(missing_ok=True)
        raise RuntimeError(f"FFmpeg encode sau RIFE thất bại (exit {enc_ret})")

    tmp_out.replace(destination)
    elapsed = time.monotonic() - started
    fps_speed = len(schedule) / max(elapsed, 1e-3)
    print(
        f"RIFE v4.26 hoàn tất: {source.name} ({len(raw_frames)}f @ {src_fps:.2f}fps) → "
        f"{destination.name} ({len(schedule)}f @ {float(target_fps):.2f}fps) trong {elapsed:.1f}s "
        f"({fps_speed:.1f} fps, nội suy {interpolated_count} frame)",
        flush=True,
    )
    return {
        "interpolator": "RIFE v4.26",
        "source": source.name,
        "output": destination.name,
        "source_frames": len(raw_frames),
        "source_fps": round(src_fps, 3),
        "output_frames": len(schedule),
        "target_fps": float(target_fps),
        "interpolated_frames": interpolated_count,
        "scene_cuts_skipped": scene_cuts,
        "elapsed_seconds": round(elapsed, 2),
    }


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="RIFE v4.26 GPU frame interpolation")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--target-fps", type=float, default=30.0)
    parser.add_argument("--comfyui", default=None)
    parser.add_argument("--cache-dir", default=None)
    parser.add_argument("--crf", type=int, default=6)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    report = interpolate_video(
        args.input,
        args.output,
        target_fps=args.target_fps,
        comfyui=args.comfyui,
        cache_dir=args.cache_dir,
        crf=args.crf,
    )
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return report


if __name__ == "__main__":
    main()
