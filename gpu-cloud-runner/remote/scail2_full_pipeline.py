#!/usr/bin/env python3
"""Run the full-quality SCAIL2 workflow with its original FP16 and 1080p output."""

import argparse
import json
import os
from pathlib import Path
import shutil

import scail2_installer as installer
import scail2_pipeline as common


FP16_MODEL = "wan2.1_14B_SCAIL_2_fp16.safetensors"


def full_model_specs():
    models = dict(installer.MODEL_SPECS)
    directory, url = models.pop(common.LOW_MEMORY_MODEL)
    models[FP16_MODEL] = (directory, url.replace(common.LOW_MEMORY_MODEL, FP16_MODEL))
    return models


def ensure_full_installation(comfyui, workflow, output_dir, timings, *, skip_setup=False):
    models = full_model_specs()
    if skip_setup:
        common.use_installed_setup(comfyui, installer, model_specs=models)
        return []
    # The shared validator resolves FP16 to FP8 for the low-memory installer.
    installer.workflow_models(workflow)

    return installer.install_models(comfyui, models, output_dir, timings)


def patch_full_workflow(source, destination, image_name, video_name, output_prefix, attention, scene_image_name=None):
    workflow = json.loads(source.read_text(encoding="utf-8"))
    image = common.find_node(workflow, 42, "LoadImage")
    video = common.find_node(workflow, 41, "VHS_LoadVideo")
    output = common.find_node(workflow, 44, "VHS_VideoCombine")
    model = common.find_node(workflow, 16, "DiffusionModelLoaderKJ")
    if model["widgets_values"][0] != FP16_MODEL:
        raise ValueError("Preset máy khỏe cần workflow FP16")
    resize = common.find_node(workflow, 49, "ImageResizeKJv2")
    output_link = next(
        item["link"] for item in output["inputs"] if item["name"] == "images"
    )
    if resize["widgets_values"][:2] != [1080, 1920] or not any(
        link[:5] == [output_link, 49, 0, 44, 0] for link in workflow["links"]
    ):
        raise ValueError("Preset máy khỏe cần nối resize 1080×1920 vào VideoCombine")
    image["widgets_values"][0] = image_name
    common.configure_scene_reference(workflow, scene_image_name=scene_image_name)
    video["widgets_values"].update(video=video_name, force_rate=30.0)
    common.disconnect_input(workflow, video, "force_rate")
    output["widgets_values"]["filename_prefix"] = output_prefix
    model["widgets_values"][4] = attention
    destination.write_text(json.dumps(workflow, ensure_ascii=False), encoding="utf-8")


def parse_args():
    parser = argparse.ArgumentParser(description="SCAIL2 Fast 15s FP16")
    parser.add_argument("--comfyui", required=True)
    parser.add_argument("--workflow", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--install-only", action="store_true")
    parser.add_argument("--image")
    parser.add_argument("--scene-image", default=None)
    parser.add_argument("--video")
    parser.add_argument("--port", type=int, default=8189)
    parser.add_argument("--skip-setup", action="store_true", default=False)
    parser.add_argument("--no-scene-composite", dest="scene_composite", action="store_false", default=True)
    args = parser.parse_args()
    if not args.install_only and not (args.image and args.video):
        parser.error("Chạy render cần --image và --video")
    return args


def main():
    installer.reexec_with_torch_python_if_available()
    args = parse_args()
    comfyui = Path(args.comfyui).expanduser().resolve()
    workflow = Path(args.workflow).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    timings = {}
    if args.install_only:
        models = ensure_full_installation(comfyui, workflow, output_dir, timings)
        report = {"workflow": workflow.name, "comfyui": str(comfyui), "models": models, "timings_seconds": timings}
        (output_dir / "install-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        installer.emit_progress(100, f"Hoàn tất cài SCAIL2 Fast FP16: {len(models)} model", eta_seconds=0)
        print(f"Hoàn tất cài SCAIL2 Fast FP16: {len(models)} model", flush=True)
        return

    image = Path(args.image).resolve()
    scene_image = Path(args.scene_image).resolve() if args.scene_image else None
    video = Path(args.video).resolve()
    script_dir = Path(__file__).resolve().parent
    job_dir = workflow.parent
    input_dir = comfyui / "input"
    prefix = f"gpu-cloud-runner-{job_dir.name}"
    use_remote_scene_composite = bool(scene_image is not None and args.scene_composite)
    image_suffix = ".png" if use_remote_scene_composite else (image.suffix.lower() or ".png")
    image_target = input_dir / f"{prefix}-reference{image_suffix}"
    scene_target = (
        input_dir / f"{prefix}-scene{scene_image.suffix.lower() or '.png'}"
        if (scene_image is not None and not use_remote_scene_composite)
        else None
    )
    video_target = input_dir / f"{prefix}-driving-30fps.mp4"
    relative_output = Path("gpu-cloud-runner") / job_dir.name
    patched = job_dir / "scail2-full-run.json"
    log_path = output_dir / "comfyui.log"
    process = log_file = None
    scene_composite_meta = None
    if (
        not image.is_file()
        or (scene_image is not None and not scene_image.is_file())
        or not video.is_file()
        or not workflow.is_file()
    ):
        raise ValueError("Thiếu ảnh, video hoặc workflow trên remote")
    try:
        patch_full_workflow(
            workflow, patched, image_target.name, video_target.name,
            (relative_output / "SCAIL2_V46_FULL_15S").as_posix(),
            common.detect_sage_attention_mode(),
            scene_image_name=scene_target.name if scene_target is not None else None,
        )
        skip_setup = bool(args.skip_setup) or os.environ.get("SCAIL2_SKIP_SETUP") == "1"
        with installer.record_stage(timings, "setup"):
            ensure_full_installation(comfyui, workflow, output_dir, timings, skip_setup=skip_setup)
        input_dir.mkdir(parents=True, exist_ok=True)
        if use_remote_scene_composite:
            with installer.record_stage(timings, "scene_composite"):
                scene_composite_meta = common.composite_scene_remote(
                    image,
                    scene_image,
                    image_target,
                    output_dir / "composited-reference.png",
                    script_dir=script_dir,
                    installer=installer,
                )
        with installer.record_stage(timings, "prepare_inputs"):
            if not use_remote_scene_composite:
                shutil.copy2(image, image_target)
            if scene_image is not None and scene_target is not None:
                shutil.copy2(scene_image, scene_target)
                print(f"Đã nạp ảnh background (scene_image): {scene_image.name}", flush=True)
            common.normalize_video(video, video_target)
        port = common.reserve_port(args.port)
        vram_gib = common.detect_gpu_vram_gib()
        with installer.record_stage(timings, "comfyui_start"):
            process, log_file = common.start_comfyui(comfyui, port, log_path, vram_gib=vram_gib)
        with installer.record_stage(timings, "render"):
            common.run_workflow(patched, port)
        videos = common.find_outputs(comfyui, relative_output)
        outputs = []
        with installer.record_stage(timings, "collect_outputs"):
            for source in videos:
                # VHS can write both a silent intermediate and a muxed audio output.
                if source.with_name(f"{source.stem}-audio.mp4") in videos:
                    continue
                shutil.copy2(source, output_dir / source.name)
                outputs.append(source.name)
        report = {
            "workflow": workflow.name,
            "setup_skipped": skip_setup,
            "image": image.name,
            "scene_image": scene_image.name if scene_image is not None else None,
            "scene_composited_remote": use_remote_scene_composite,
            "scene_composite_report": scene_composite_meta,
            "video": video.name,
            "outputs": outputs,
            "timings_seconds": timings,
        }
        (output_dir / "run-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
    finally:
        common.stop_comfyui(process, log_file)
        image_target.unlink(missing_ok=True)
        if scene_target is not None:
            scene_target.unlink(missing_ok=True)
        video_target.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
