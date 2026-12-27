import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch


REMOTE_DIR = Path(__file__).resolve().parent


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, REMOTE_DIR / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


INSTALLER = load_module("minimax_h3_installer", "minimax_h3_installer.py")
PIPELINE = load_module("minimax_h3_pipeline", "minimax_h3_pipeline.py")
SWAP = load_module("minimax_h3_character_swap_pipeline", "minimax_h3_character_swap_pipeline.py")


class MiniMaxH3InstallerTest(unittest.TestCase):
    def test_auto_precision_and_driver_cuda_tag_selection(self):
        self.assertEqual(INSTALLER.resolve_precision("auto", "13.0"), "int8")
        self.assertEqual(INSTALLER.resolve_precision("auto", "13.1"), "int8")
        self.assertEqual(INSTALLER.resolve_precision("auto", "12.8"), "fp8")
        self.assertEqual(INSTALLER.resolve_precision("auto", None), "fp8")
        self.assertEqual(INSTALLER.resolve_precision("fp8", "13.0"), "fp8")
        self.assertEqual(INSTALLER.select_torch_cuda_tag("13.0"), "cu130")
        self.assertEqual(INSTALLER.select_torch_cuda_tag("12.8"), "cu128")
        self.assertEqual(INSTALLER.select_torch_cuda_tag("12.6"), "cu126")
        self.assertEqual(INSTALLER.select_torch_cuda_tag("12.4"), "cu124")

    def test_ensure_torch_installs_cuda_wheel_when_missing(self):
        with patch.object(INSTALLER, "python_has_cuda_torch", side_effect=[False, True]), patch.object(
            INSTALLER, "detect_driver_cuda", return_value="13.0"
        ), patch.object(INSTALLER.shutil, "which", return_value="/usr/local/bin/uv"), patch.object(
            INSTALLER, "run"
        ) as run_cmd:
            INSTALLER.ensure_torch("/venv/main/bin/python")
        args = run_cmd.call_args.args[0]
        self.assertEqual(args[:4], ["uv", "pip", "install", "--python"])
        self.assertIn("https://download.pytorch.org/whl/cu130", args)

    def test_install_sageattention_falls_back_gracefully_without_wheel_or_nvcc(self):
        with patch.object(INSTALLER, "sageattention_ready", return_value=False), patch.object(
            INSTALLER, "detect_cuda_capability", return_value=None
        ), patch.object(
            INSTALLER, "sage_wheel_name", side_effect=RuntimeError("no wheel")
        ), patch.object(INSTALLER, "find_nvcc", return_value=None):
            self.assertFalse(INSTALLER.install_sageattention("python3"))

    def test_install_sageattention_skips_build_on_pre_ampere_gpu_such_as_t4(self):
        with patch.object(INSTALLER, "sageattention_ready", return_value=False), patch.object(
            INSTALLER, "detect_cuda_capability", return_value=(7, 5)
        ), patch.object(
            INSTALLER, "sage_wheel_name", side_effect=AssertionError("should skip wheel lookup on sm_75")
        ), patch.object(
            INSTALLER, "find_nvcc", side_effect=AssertionError("should skip nvcc build on sm_75")
        ):
            self.assertFalse(INSTALLER.install_sageattention("python3"))

    def test_build_download_command_uses_aria2_multi_connection_and_curl_fallback(self):
        partial = Path("/tmp/models/model.safetensors.part")
        aria = INSTALLER.build_download_command("https://example.invalid/m", partial, use_aria2=True)
        self.assertEqual(aria[0], "aria2c")
        self.assertIn("--max-connection-per-server=16", aria)
        self.assertIn("--split=16", aria)
        self.assertIn("--lowest-speed-limit=64K", aria)
        self.assertIn("--timeout=20", aria)
        curl = INSTALLER.build_download_command("https://example.invalid/m", partial, use_aria2=False)
        self.assertEqual(curl[0], "curl")
        self.assertIn("--continue-at", curl)

    def test_parses_huggingface_urls_and_uses_hf_xet_when_available(self):
        parsed = INSTALLER.parse_huggingface_url(
            "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/loras/model.safetensors"
        )
        self.assertEqual(parsed, ("Comfy-Org/MiniMax-H3", "main", "loras/model.safetensors"))
        self.assertIsNone(INSTALLER.parse_huggingface_url("https://example.invalid/model.safetensors"))

        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory) / "model.safetensors"
            with patch.object(INSTALLER, "hf_xet_available", return_value=True), patch.object(
                INSTALLER, "download_with_hf_xet", return_value="downloaded"
            ) as hf_fn:
                state = INSTALLER.download(
                    "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/loras/model.safetensors",
                    dest,
                )
            self.assertEqual(state, "downloaded")
            hf_fn.assert_called_once_with("Comfy-Org/MiniMax-H3", "main", "loras/model.safetensors", dest)

    def test_downloads_four_models_concurrently_prioritizing_diffusion(self):
        barrier = Barrier(4)

        def fake_download(_url, destination):
            barrier.wait(timeout=5)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"0" * (2 * 1024 * 1024))
            return "downloaded"

        specs = INSTALLER.build_model_specs("int8", include_turbo=False)
        self.assertEqual(len(specs), 4)
        with tempfile.TemporaryDirectory() as directory, patch.object(
            INSTALLER, "download", side_effect=fake_download
        ):
            results = INSTALLER.download_models(Path(directory), specs)
        self.assertEqual(results[0]["directory"], "diffusion_models")
        self.assertEqual(results[1]["directory"], "text_encoders")
        self.assertEqual({item["name"] for item in results}, set(specs))

    def test_builds_model_specs_for_ref2va_and_all_tasks(self):
        ref_specs = INSTALLER.build_model_specs("int8", include_turbo=True, task="ref2va")
        self.assertIn("minimax_h3_ref2va_pruned_int8_convrot.safetensors", ref_specs)
        self.assertIn(INSTALLER.TURBO_LORA_REF2V_NAME, ref_specs)
        self.assertNotIn(INSTALLER.TURBO_LORA_REF2V_8STEP_NAME, ref_specs)
        self.assertNotIn("minimax_h3_fl2va_pruned_int8_convrot.safetensors", ref_specs)
        self.assertEqual(len(ref_specs), 5)

        ref_8step_specs = INSTALLER.build_model_specs("int8", include_turbo=True, task="ref2va", turbo_steps=8)
        self.assertIn(INSTALLER.TURBO_LORA_REF2V_8STEP_NAME, ref_8step_specs)
        self.assertNotIn(INSTALLER.TURBO_LORA_REF2V_NAME, ref_8step_specs)
        self.assertEqual(len(ref_8step_specs), 5)

        all_specs = INSTALLER.build_model_specs("fp8", include_turbo=True, task="all")
        self.assertIn("minimax_h3_fl2va_pruned_fp8_scaled.safetensors", all_specs)
        self.assertIn("minimax_h3_ref2va_pruned_fp8_scaled.safetensors", all_specs)
        self.assertIn(INSTALLER.TURBO_LORA_FL2V_NAME, all_specs)
        self.assertIn(INSTALLER.TURBO_LORA_REF2V_NAME, all_specs)
        self.assertIn("minimax_h3_video_vae_fp16.safetensors", all_specs)
        self.assertEqual(len(all_specs), 7)

    def test_downloads_all_seven_models_concurrently_for_all_task(self):
        barrier = Barrier(7)
        specs = INSTALLER.build_model_specs("int8", include_turbo=True, task="all")
        self.assertEqual(len(specs), 7)

        def fake_download(_url, destination):
            barrier.wait(timeout=5)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"0" * (2 * 1024 * 1024))
            return "downloaded"

        with tempfile.TemporaryDirectory() as directory, patch.object(INSTALLER, "download", side_effect=fake_download):
            results = INSTALLER.download_models(Path(directory), specs)
        self.assertEqual({item["name"] for item in results}, set(specs))

    def test_install_all_overlaps_sageattention_setup_with_model_downloads(self):
        barrier = Barrier(2)

        def fake_sage(_python):
            barrier.wait(timeout=5)
            return True

        def fake_download(_comfy, models, **_kwargs):
            barrier.wait(timeout=5)
            return [{"name": name, "directory": dir_name, "path": name, "bytes": 1, "state": "downloaded", "url": url}
                    for name, (dir_name, url) in models.items()]

        with tempfile.TemporaryDirectory() as directory:
            comfy = Path(directory) / "ComfyUI"
            (comfy / "comfy_extras").mkdir(parents=True)
            (comfy / "main.py").write_text("", encoding="utf-8")
            (comfy / "comfy_extras" / "nodes_minimax_h3.py").write_text("", encoding="utf-8")
            out = Path(directory) / "out"
            out.mkdir()
            with patch.multiple(
                INSTALLER,
                reexec_with_torch_python_if_available=lambda: None,
                ensure_torch=lambda _py: None,
                ensure_system_tools=lambda: None,
                detect_cuda_environment=lambda _py: {"cuda": "13.0", "capability": [8, 6], "gpu_name": "RTX 3090", "vram_gib": 24.0},
                check_model_disk_space=lambda *_args: None,
                install_sageattention=fake_sage,
                download_models=fake_download,
            ), patch.object(INSTALLER.shutil, "which", return_value="/usr/bin/aria2c"):
                summary = INSTALLER.install_all(comfy, out, task="all", precision="auto")
        self.assertTrue(summary["sageattention"])
        self.assertEqual(summary["precision"], "int8")
        self.assertEqual(len(summary["models"]), 7)

    def test_install_all_fails_fast_on_disk_check_before_sageattention_build(self):
        with tempfile.TemporaryDirectory() as directory:
            comfy = Path(directory) / "ComfyUI"
            (comfy / "comfy_extras").mkdir(parents=True)
            (comfy / "main.py").write_text("", encoding="utf-8")
            (comfy / "comfy_extras" / "nodes_minimax_h3.py").write_text("", encoding="utf-8")
            out = Path(directory) / "out"
            out.mkdir()
            with patch.multiple(
                INSTALLER,
                reexec_with_torch_python_if_available=lambda: None,
                ensure_torch=lambda _py: None,
                ensure_system_tools=lambda: None,
                detect_cuda_environment=lambda _py: {"cuda": "13.0", "capability": [8, 6], "gpu_name": "RTX 3090", "vram_gib": 24.0},
                check_model_disk_space=lambda *_args: (_ for _ in ()).throw(RuntimeError("Không đủ dung lượng")),
                install_sageattention=lambda _py: self.fail("should not build SageAttention when disk check fails"),
                download_models=lambda *_args: self.fail("should not download models when disk check fails"),
            ), patch.object(INSTALLER.shutil, "which", return_value="/usr/bin/aria2c"):
                with self.assertRaisesRegex(RuntimeError, "Không đủ dung lượng"):
                    INSTALLER.install_all(comfy, out, task="all", precision="auto")

    def test_skip_setup_uses_only_installed_models_for_the_selected_preset(self):
        cuda_info = {"cuda": "13.0", "gpu_name": "L4", "vram_gib": 22.0, "sageattention": True}
        options = {"task": "ref2va", "include_codecopsd": True, "include_turbo": False}
        specs = INSTALLER.build_model_specs("int8", **options)
        with tempfile.TemporaryDirectory() as directory:
            comfy = Path(directory) / "ComfyUI"
            files = (
                "main.py",
                "comfy_extras/nodes_minimax_h3.py",
                "comfy_extras/nodes_sparse_attention.py",
                "custom_nodes/ComfyUI-CodecOPSD/nodes.py",
            )
            for filename in files:
                target = comfy / filename
                target.parent.mkdir(parents=True, exist_ok=True)
                target.touch()
            for name, (folder, _url) in specs.items():
                target = comfy / "models" / folder / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("wb") as file:
                    file.truncate(2 * 2**20)

            with patch.object(INSTALLER, "detect_cuda_environment", return_value=cuda_info) as detect, patch.object(
                INSTALLER.shutil, "which", return_value="/usr/bin/ffmpeg"
            ), patch.multiple(
                INSTALLER,
                _prepare_runtime_and_repo=lambda *_args, **_kwargs: self.fail("should skip setup"),
                _finish_python_and_sage=lambda *_args, **_kwargs: self.fail("should skip dependency installation"),
                check_model_disk_space=lambda *_args: self.fail("should skip disk space estimates"),
                download_models=lambda *_args: self.fail("should skip model downloads"),
            ):
                summary = INSTALLER.install_all(comfy, Path(directory) / "out", skip_setup=True, **options)
                self.assertEqual(summary["precision"], "int8")
                self.assertTrue(summary["sageattention"])
                self.assertEqual({model["name"] for model in summary["models"]}, set(specs))
                detect.assert_called_once_with(sys.executable, probe_sage=True)

                partial = comfy / "models/loras" / f"{INSTALLER.CODECOPSD_LORA_NAME}.part"
                partial.touch()
                with self.assertRaisesRegex(RuntimeError, f"{INSTALLER.CODECOPSD_LORA_NAME}.*Tắt .*Chạy thẳng"):
                    INSTALLER.install_all(comfy, Path(directory) / "out", skip_setup=True, **options)

    def test_disk_check_ignores_cached_models_and_checks_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            comfy = root / "ComfyUI"
            diff_dir = comfy / "models" / "diffusion_models"
            diff_dir.mkdir(parents=True)
            output = root / "output"
            output.mkdir()
            (diff_dir / "cached.safetensors").write_bytes(b"1" * (2 * 2**20))
            (diff_dir / "missing.safetensors.part").write_bytes(b"1" * (3 * 2**20))
            models = {
                "cached.safetensors": ("diffusion_models", "https://example.invalid/cached"),
                "missing.safetensors": ("diffusion_models", "https://example.invalid/missing"),
            }
            needed = INSTALLER.OUTPUT_RESERVE_BYTES + 5 * 2**20
            with patch.object(INSTALLER, "model_remote_size", return_value=8 * 2**20) as size_fn, patch.object(
                INSTALLER.shutil, "disk_usage"
            ) as disk:
                disk.return_value.free = needed
                INSTALLER.check_model_disk_space(comfy, models, output)
                size_fn.assert_called_once_with("https://example.invalid/missing")
                disk.return_value.free -= 1
                with self.assertRaisesRegex(RuntimeError, "Không đủ dung lượng"):
                    INSTALLER.check_model_disk_space(comfy, models, output)

    def test_environment_falls_back_when_sageattention_breaks_after_comfyui(self):
        with tempfile.TemporaryDirectory() as directory:
            comfy = Path(directory) / "ComfyUI"
            with patch.object(INSTALLER, "ensure_torch", side_effect=RuntimeError("Missing GPU driver")):
                with self.assertRaisesRegex(RuntimeError, "Missing GPU driver"):
                    INSTALLER.ensure_environment(comfy)
                self.assertFalse(comfy.exists())

        with tempfile.TemporaryDirectory() as directory, patch.multiple(
            INSTALLER,
            ensure_torch=lambda _py: None,
            install_sageattention=lambda _py: True,
            environment_ready=lambda _path: False,
            ensure_system_tools=lambda: None,
            ensure_comfyui_repository=lambda _path: None,
            sageattention_ready=lambda _py: False,
        ):
            self.assertFalse(INSTALLER.ensure_environment(Path(directory) / "ComfyUI"))

    def test_volume_cache_uses_existing_models_and_downloads_missing_into_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            comfy = root / "ComfyUI"
            cache = root / "volume"
            output = root / "output"
            (cache / "diffusion_models").mkdir(parents=True)
            (cache / "models" / "vae").mkdir(parents=True)
            output.mkdir()
            (cache / "diffusion_models" / "dit.safetensors").write_bytes(b"1" * (2 * 2**20))
            (cache / "models" / "vae" / "vae.safetensors").write_bytes(b"1" * (2 * 2**20))
            (cache / "te.safetensors").write_bytes(b"1" * (2 * 2**20))

            models = {
                "dit.safetensors": ("diffusion_models", "https://example.invalid/dit"),
                "vae.safetensors": ("vae", "https://example.invalid/vae"),
                "te.safetensors": ("text_encoders", "https://example.invalid/te"),
                "lora.safetensors": ("loras", "https://example.invalid/lora"),
            }

            with patch.object(INSTALLER, "model_remote_size", return_value=4 * 2**20) as size_fn, patch.object(
                INSTALLER.shutil, "disk_usage"
            ) as disk:
                disk.return_value.free = INSTALLER.OUTPUT_RESERVE_BYTES + 10 * 2**20
                missing = INSTALLER.check_model_disk_space(comfy, models, output, cache_dir=cache)
            self.assertEqual(missing, 4 * 2**20)
            size_fn.assert_called_once_with("https://example.invalid/lora")

            downloaded_targets = []

            def fake_download(_url, destination):
                downloaded_targets.append(destination)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(b"2" * (2 * 2**20))
                return "downloaded"

            with patch.object(INSTALLER, "download", side_effect=fake_download):
                results = INSTALLER.download_models(comfy, models, cache_dir=cache)

            self.assertEqual(downloaded_targets, [cache / "loras" / "lora.safetensors"])
            by_name = {item["name"]: item for item in results}
            self.assertEqual(by_name["dit.safetensors"]["state"], "volume_cached")
            self.assertEqual(by_name["vae.safetensors"]["state"], "volume_cached")
            self.assertEqual(by_name["te.safetensors"]["state"], "volume_cached")
            self.assertEqual(by_name["lora.safetensors"]["state"], "downloaded")
            for name, (subdir, _url) in models.items():
                link = comfy / "models" / subdir / name
                self.assertTrue(link.is_symlink())
                self.assertTrue(link.is_file())


class MiniMaxH3PipelineTest(unittest.TestCase):
    def test_adapt_canvas_and_duration_grid(self):
        self.assertEqual(PIPELINE.adapt_canvas(941, 1672), (768, 1344))
        self.assertEqual(PIPELINE.adapt_canvas(1672, 941), (1344, 768))
        self.assertEqual(PIPELINE.adapt_canvas(1024, 1024), (768, 768))
        self.assertEqual(PIPELINE.duration_to_frame_count(5.0), 124)
        self.assertEqual(PIPELINE.duration_to_frame_count(7.0), 175)
        self.assertEqual(PIPELINE.duration_to_frame_count(8.0), 192)
        for length in (124, 175, 192):
            self.assertEqual(length % 17, 5)

    def test_reads_png_header_and_resolves_vertical_dimensions(self):
        with tempfile.TemporaryDirectory() as directory:
            png = Path(directory) / "frame.png"
            ihdr = b"IHDR" + struct.pack(">IIBBBBB", 941, 1672, 8, 6, 0, 0, 0)
            png.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + ihdr + b"\x00\x00\x00\x00")
            self.assertEqual(PIPELINE.read_image_size(png), (941, 1672))
            self.assertEqual(PIPELINE.resolve_dimensions(0, 0, png), (768, 1344))

    def test_builds_fl2va_t2va_and_turbo_api_prompts(self):
        t2va = PIPELINE.build_api_prompt(
            precision="fp8",
            prompt="Cinematic shot",
            width=768,
            height=1344,
            length=175,
            steps=20,
            seed=42,
            output_prefix="out/h3",
            turbo=False,
        )
        self.assertNotIn("5", t2va)
        self.assertNotIn("6", t2va)
        self.assertNotIn("first_frame", t2va["8"]["inputs"])
        self.assertEqual(t2va["1"]["inputs"]["unet_name"], "minimax_h3_fl2va_pruned_fp8_scaled.safetensors")
        self.assertEqual(t2va["50"]["class_type"], "MiniMaxH3SigmaShift")
        self.assertEqual(t2va["50"]["inputs"]["model"], ["1", 0])
        self.assertEqual(t2va["50"]["inputs"]["shift_video"], 12.0)
        self.assertEqual(t2va["50"]["inputs"]["shift_audio"], 3.0)
        self.assertEqual(t2va["10"]["inputs"]["model"], ["50", 0])
        self.assertEqual(t2va["12"]["inputs"]["model"], ["50", 0])

        fl2va_turbo = PIPELINE.build_api_prompt(
            precision="int8",
            prompt="Drama",
            width=768,
            height=1344,
            length=175,
            steps=8,
            seed=99,
            output_prefix="out/h3_turbo",
            turbo=True,
            first_frame_name="first.png",
            last_frame_name="last.png",
        )
        self.assertEqual(fl2va_turbo["1"]["inputs"]["unet_name"], "minimax_h3_fl2va_pruned_int8_convrot.safetensors")
        self.assertEqual(fl2va_turbo["5"]["class_type"], "LoraLoaderModelOnly")
        self.assertEqual(fl2va_turbo["8"]["inputs"]["first_frame"], ["6", 0])
        self.assertEqual(fl2va_turbo["8"]["inputs"]["last_frame"], ["7", 0])
        self.assertEqual(fl2va_turbo["50"]["inputs"]["model"], ["5", 0])
        self.assertEqual(fl2va_turbo["10"]["inputs"]["model"], ["50", 0])
        self.assertEqual(fl2va_turbo["12"]["inputs"]["steps"], 8)
        self.assertEqual(fl2va_turbo["17"]["class_type"], "SaveVideo")

    def test_builds_ref2va_prompt_with_picture_tags_guide_and_ratio(self):
        self.assertEqual(PIPELINE.normalize_ref_prompt("{{ref 1}} looks at {{ref 2}}"), "<Picture 1> looks at <Picture 2>")
        self.assertEqual(
            PIPELINE.normalize_ref_prompt("Reference: image 1 = body, Image #2 = face, keep 100% consistent"),
            "Reference: <Picture 1> = body, <Picture 2> = face, keep 100% consistent",
        )
        self.assertEqual(PIPELINE.normalize_ref_prompt("image_1.png and image 12 stay"), "image_1.png and image 12 stay")
        self.assertEqual(PIPELINE.ratio_to_size("9:16"), (768, 1344))
        self.assertEqual(PIPELINE.ratio_to_size("16:9"), (1344, 768))

        with tempfile.TemporaryDirectory() as directory:
            landscape_png = Path(directory) / "char_sheet.png"
            ihdr = b"IHDR" + struct.pack(">IIBBBBB", 1672, 941, 8, 6, 0, 0, 0)
            landscape_png.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + ihdr + b"\x00\x00\x00\x00")
            self.assertEqual(PIPELINE.resolve_dimensions(0, 0, landscape_png, ratio="9:16"), (768, 1344))

        ref_turbo = PIPELINE.build_api_prompt(
            precision="int8",
            prompt="{{ref 1}} stands beside {{ref 2}} speaking with <Audio 1>",
            width=768,
            height=1344,
            length=175,
            steps=PIPELINE.DEFAULT_REF2V_TURBO_STEPS,
            seed=7,
            output_prefix="out/r2v",
            task="ref2va",
            turbo=True,
            ref_image_names=["char.png", "scene.png"],
            ref_audio_names=["voice_minh.wav", "voice_lan.wav"],
            ref_size="max",
            guide_first=True,
        )
        self.assertEqual(ref_turbo["1"]["inputs"]["unet_name"], "minimax_h3_ref2va_pruned_int8_convrot.safetensors")
        self.assertEqual(ref_turbo["5"]["inputs"]["lora_name"], INSTALLER.TURBO_LORA_REF2V_NAME)
        self.assertEqual(ref_turbo["8"]["class_type"], "MiniMaxH3ReferenceToVideo")
        self.assertEqual(ref_turbo["8"]["inputs"]["prompt"], "<Picture 1> stands beside <Picture 2> speaking with <Audio 1>")
        self.assertEqual(ref_turbo["8"]["inputs"]["ref_image_size"], "max")
        self.assertEqual(ref_turbo["8"]["inputs"]["ref_images.ref_image_0"], ["20", 0])
        self.assertEqual(ref_turbo["8"]["inputs"]["ref_images.ref_image_1"], ["21", 0])
        self.assertEqual(ref_turbo["8"]["inputs"]["ref_audios.ref_audio_0"], ["30", 0])
        self.assertEqual(ref_turbo["8"]["inputs"]["ref_audios.ref_audio_1"], ["31", 0])
        self.assertEqual(ref_turbo["20"]["inputs"]["image"], "char.png")
        self.assertEqual(ref_turbo["21"]["inputs"]["image"], "scene.png")
        self.assertEqual(ref_turbo["30"]["class_type"], "LoadAudio")
        self.assertEqual(ref_turbo["30"]["inputs"]["audio"], "voice_minh.wav")
        self.assertEqual(ref_turbo["31"]["inputs"]["audio"], "voice_lan.wav")
        self.assertEqual(ref_turbo["18"]["class_type"], "MiniMaxH3AddGuide")
        self.assertEqual(ref_turbo["18"]["inputs"]["frame_idx"], 0)
        self.assertEqual(ref_turbo["10"]["inputs"]["conditioning"], ["18", 0])
        self.assertEqual(ref_turbo["12"]["inputs"]["steps"], 4)

        ref_turbo_8step = PIPELINE.build_api_prompt(
            precision="int8",
            prompt="<Picture 1> walks smoothly",
            width=768,
            height=1344,
            length=124,
            steps=8,
            seed=9,
            output_prefix="out/r2v_8",
            task="ref2va",
            turbo=True,
            turbo_lora_name=INSTALLER.TURBO_LORA_REF2V_8STEP_NAME,
            ref_image_names=["char.png"],
        )
        self.assertEqual(ref_turbo_8step["5"]["inputs"]["lora_name"], INSTALLER.TURBO_LORA_REF2V_8STEP_NAME)
        self.assertEqual(ref_turbo_8step["12"]["inputs"]["steps"], 8)
        with patch.object(sys, "argv", [
            "minimax_h3_pipeline.py",
            "--comfyui", "/workspace/ComfyUI",
            "--task", "ref2va",
            "--turbo-8step",
            "--output-dir", "/tmp/out",
        ]):
            parsed_8step = PIPELINE.parse_args()
        self.assertTrue(parsed_8step.turbo_8step)
        self.assertFalse(parsed_8step.turbo)
        with self.assertRaisesRegex(ValueError, "tối đa 3 audio"):
            PIPELINE.build_api_prompt(
                precision="int8",
                prompt="x",
                width=768,
                height=1344,
                length=124,
                steps=4,
                seed=1,
                output_prefix="out/r2v",
                task="ref2va",
                ref_audio_names=["a.wav", "b.wav", "c.wav", "d.wav"],
            )

    def test_comfyui_command_and_env_enable_sageattention_and_memory_opts(self):
        self.assertIs(PIPELINE.emit_progress, INSTALLER.emit_progress)
        cmd = PIPELINE.build_comfyui_command("/workspace/ComfyUI", 8190, vram_gib=24.0, use_sage_attention=True)
        self.assertIn("--use-sage-attention", cmd)
        self.assertIn("--disable-pinned-memory", cmd)
        self.assertIn("--mmap-torch-files", cmd)
        self.assertIn("--reserve-vram", cmd)
        high_vram_cmd = PIPELINE.build_comfyui_command(
            "/workspace/ComfyUI", 8190, vram_gib=48.0, use_sage_attention=False, disable_dynamic_vram=True, cache_none=True
        )
        self.assertNotIn("--use-sage-attention", high_vram_cmd)
        self.assertNotIn("--reserve-vram", high_vram_cmd)
        self.assertIn("--disable-dynamic-vram", high_vram_cmd)
        self.assertIn("--cache-none", high_vram_cmd)
        env = PIPELINE.build_comfyui_env({"FLASHVSR_DISABLE_SAGE": "1"})
        self.assertIn("expandable_segments:True", env["PYTORCH_CUDA_ALLOC_CONF"])
        self.assertEqual(env["FLASHVSR_DISABLE_SAGE"], "1")

    def test_parse_args_accepts_zero_images_before_prompt(self):
        argv = [
            "minimax_h3_pipeline.py",
            "--comfyui", "/workspace/ComfyUI",
            "--images",
            "--prompt", "test scene",
            "--turbo",
            "--output-dir", "/tmp/out",
        ]
        with patch.object(sys, "argv", argv):
            args = PIPELINE.parse_args()
        self.assertEqual(args.images, [])
        self.assertEqual(args.prompt, "test scene")
        self.assertTrue(args.turbo)

    def test_ws_message_progress_and_http_polling_fallback(self):
        started = [None]
        self.assertFalse(PIPELINE._handle_ws_message({"type": "executing", "data": {"node": "13", "prompt_id": "p1"}}, "p1", 8, started))
        self.assertIsNotNone(started[0])
        self.assertFalse(PIPELINE._handle_ws_message({"type": "progress", "data": {"value": 4, "max": 8, "prompt_id": "p1"}}, "p1", 8, started))
        self.assertTrue(PIPELINE._handle_ws_message({"type": "executing", "data": {"node": None, "prompt_id": "p1"}}, "p1", 8, started))

        with patch.object(PIPELINE, "_run_with_aiohttp_ws", side_effect=RuntimeError("ws unavailable")), patch.object(
            PIPELINE, "queue_prompt", return_value="p-fallback"
        ) as q_fn, patch.object(PIPELINE, "wait_via_history", return_value={"status": {"completed": True}}) as wait_fn:
            pid = PIPELINE.run_api_prompt(8190, {}, 8, timeout=30)
        self.assertEqual(pid, "p-fallback")
        q_fn.assert_called_once()
        wait_fn.assert_called_once()

    def test_realism_lora_specs_chaining_and_trigger(self):
        models = INSTALLER.build_model_specs("int8", include_turbo=True, task="ref2va", include_realism=True)
        self.assertIn(INSTALLER.REALISM_LORA_NAME, models)
        self.assertEqual(models[INSTALLER.REALISM_LORA_NAME], ("loras", INSTALLER.REALISM_LORA_URL))

        self.assertEqual(PIPELINE.apply_realism_prompt_trigger("walk down runway", 0.8), "r34l1sm, walk down runway")
        self.assertEqual(PIPELINE.apply_realism_prompt_trigger("r34l1sm, walk down runway", 0.8), "r34l1sm, walk down runway")
        self.assertEqual(PIPELINE.apply_realism_prompt_trigger("walk down runway", 0.0), "walk down runway")

        chained = PIPELINE.build_api_prompt(
            precision="int8",
            prompt="walk down runway",
            width=768,
            height=1344,
            length=124,
            steps=4,
            seed=11,
            output_prefix="out/r2v_real",
            task="ref2va",
            turbo=True,
            realism_strength=0.8,
            ref_image_names=["char.png"],
        )
        self.assertEqual(chained["5"]["inputs"]["model"], ["1", 0])
        self.assertEqual(chained["19"]["class_type"], "LoraLoaderModelOnly")
        self.assertEqual(chained["19"]["inputs"]["model"], ["5", 0])
        self.assertEqual(chained["19"]["inputs"]["lora_name"], INSTALLER.REALISM_LORA_NAME)
        self.assertEqual(chained["19"]["inputs"]["strength_model"], 0.8)
        self.assertEqual(chained["50"]["class_type"], "MiniMaxH3SigmaShift")
        self.assertEqual(chained["50"]["inputs"]["model"], ["19", 0])
        self.assertEqual(chained["10"]["inputs"]["model"], ["50", 0])
        self.assertEqual(chained["12"]["inputs"]["model"], ["50", 0])
        self.assertTrue(chained["8"]["inputs"]["prompt"].startswith("r34l1sm, "))

        unshifted = PIPELINE.build_api_prompt(
            precision="fp8",
            prompt="Cinematic shot",
            width=768,
            height=1344,
            length=124,
            steps=20,
            seed=13,
            output_prefix="out/unshifted",
            shift_video=0.0,
            shift_audio=0.0,
        )
        self.assertNotIn("50", unshifted)
        self.assertEqual(unshifted["10"]["inputs"]["model"], ["1", 0])

        std_realism = PIPELINE.build_api_prompt(
            precision="fp8",
            prompt="R34L1SM, close up",
            width=768,
            height=1344,
            length=124,
            steps=20,
            seed=12,
            output_prefix="out/std_real",
            task="fl2va",
            turbo=False,
            realism_strength=0.75,
        )
        self.assertNotIn("5", std_realism)
        self.assertEqual(std_realism["19"]["inputs"]["model"], ["1", 0])
        self.assertEqual(std_realism["8"]["inputs"]["prompt"], "R34L1SM, close up")

        with patch.object(sys, "argv", [
            "minimax_h3_pipeline.py",
            "--comfyui", "/workspace/ComfyUI",
            "--realism-lora", "0.8",
            "--output-dir", "/tmp/out",
        ]):
            args = PIPELINE.parse_args()
        self.assertEqual(args.realism_lora, 0.8)

    def test_ref2va_supports_ref_videos_and_prompt_tags(self):
        self.assertEqual(
            PIPELINE.normalize_ref_prompt("{{ref 1}} walks like {{video 1}} with {{audio 2}}"),
            "<Picture 1> walks like <Video 1> with <Audio 2>",
        )
        graph = PIPELINE.build_api_prompt(
            precision="int8",
            prompt="{{ref 1}} copies motion from {{video 1}} and voice {{audio 1}}",
            width=768,
            height=1344,
            length=124,
            steps=4,
            seed=21,
            output_prefix="out/r2v_vid",
            task="ref2va",
            turbo=True,
            ref_image_names=["char.png"],
            ref_video_names=["catwalk_ref.mp4", "camera_ref.mov"],
            ref_audio_names=["runway.wav"],
        )
        self.assertEqual(
            graph["8"]["inputs"]["prompt"],
            "<Picture 1> copies motion from <Video 1> and voice <Audio 1>",
        )
        self.assertEqual(graph["40"]["class_type"], "LoadVideo")
        self.assertEqual(graph["40"]["inputs"]["file"], "catwalk_ref.mp4")
        self.assertEqual(graph["41"]["class_type"], "LoadVideo")
        self.assertEqual(graph["41"]["inputs"]["file"], "camera_ref.mov")
        self.assertEqual(graph["8"]["inputs"]["ref_videos.ref_video_0"], ["40", 0])
        self.assertEqual(graph["8"]["inputs"]["ref_videos.ref_video_1"], ["41", 0])
        self.assertEqual(graph["8"]["inputs"]["ref_audios.ref_audio_0"], ["30", 0])

        with self.assertRaisesRegex(ValueError, "tối đa 3 video"):
            PIPELINE.build_api_prompt(
                precision="int8",
                prompt="x",
                width=768,
                height=1344,
                length=124,
                steps=4,
                seed=1,
                output_prefix="out/r2v_vid",
                task="ref2va",
                ref_video_names=["1.mp4", "2.mp4", "3.mp4", "4.mp4"],
            )

        with patch.object(sys, "argv", [
            "minimax_h3_pipeline.py",
            "--comfyui", "/workspace/ComfyUI",
            "--task", "ref2va",
            "--videos", "ref1.mp4", "ref2.mp4",
            "--audios", "voice.wav",
            "--output-dir", "/tmp/out",
        ]):
            args = PIPELINE.parse_args()
        self.assertEqual(args.videos, ["ref1.mp4", "ref2.mp4"])
        self.assertEqual(args.audios, ["voice.wav"])


class MiniMaxH3CharacterSwapTest(unittest.TestCase):
    def test_builds_character_swap_model_specs(self):
        specs = INSTALLER.build_model_specs(
            "int8",
            include_turbo=False,
            task="ref2va",
            include_character_swap=True,
        )
        self.assertIn("minimax_h3_ref2va_pruned_int8_convrot.safetensors", specs)
        self.assertIn(INSTALLER.VIDEO_VAE_FP16_NAME, specs)
        self.assertIn(INSTALLER.DMD_TURBO_LORA_REF2V_NAME, specs)
        self.assertIn(INSTALLER.CHARACTER_SWAP_LORA_NAME, specs)
        self.assertNotIn(INSTALLER.TURBO_LORA_REF2V_NAME, specs)
        self.assertNotIn("minimax_h3_video_vae_int8_convrot.safetensors", specs)
        self.assertEqual(len(specs), 6)

    def test_adapt_swap_canvas_and_fit_frame_count(self):
        self.assertEqual(SWAP.adapt_swap_canvas(576, 768), (576, 768))
        self.assertEqual(SWAP.adapt_swap_canvas(1080, 1920), (544, 960))
        self.assertEqual(SWAP.adapt_swap_canvas(1920, 1080), (960, 544))
        self.assertEqual(SWAP.fit_frame_count(5.0, 10.0), 124)
        self.assertEqual(SWAP.fit_frame_count(7.0, 4.5), 107)
        self.assertEqual(SWAP.fit_frame_count(7.0, 4.5) % 17, 5)
        with self.assertRaises(RuntimeError):
            SWAP.fit_frame_count(5.0, 0.1)

    def test_character_swap_prompt_and_api_graph(self):
        auto_prompt = SWAP.build_character_swap_prompt(
            "Female in beige dress",
            prop_description="two stacks of pink-red banknotes",
            num_refs=2,
        )
        self.assertTrue(auto_prompt.startswith("body_swap: subject_definitions:"))
        self.assertIn("<Picture 1> and <Picture 2>", auto_prompt)
        self.assertIn("especially two stacks of pink-red banknotes", auto_prompt)

        verbatim = "body_swap: subject_definitions: <Subject 1> is the Female shown in <Picture 1>.  summary: s  detailed_description: d"
        with_prop = SWAP.build_character_swap_prompt(verbatim, prop_description="black mic", num_refs=1)
        self.assertTrue(with_prop.startswith(verbatim))
        self.assertIn("especially black mic", with_prop)

        graph = SWAP.build_character_swap_api_prompt(
            precision="int8",
            prompt=auto_prompt,
            width=576,
            height=768,
            length=124,
            steps=8,
            seed=42,
            output_prefix="gpu-cloud-runner/job1/MINIMAX_H3_CHARACTER_SWAP",
            guide_video_name="guide.mp4",
            ref_image_names=["char.png", "face.png"],
        )
        self.assertEqual(graph["3"]["inputs"]["vae_name"], INSTALLER.VIDEO_VAE_FP16_NAME)
        self.assertEqual(graph["5"]["class_type"], "MiniMaxH3SigmaShift")
        self.assertEqual(graph["6"]["class_type"], "LoadVideo")
        self.assertEqual(graph["6"]["inputs"]["file"], "guide.mp4")
        self.assertEqual(graph["7"]["class_type"], "GetVideoComponents")
        self.assertEqual(graph["8"]["inputs"]["ref_images.ref_image_0"], ["30", 0])
        self.assertEqual(graph["8"]["inputs"]["ref_images.ref_image_1"], ["31", 0])
        self.assertEqual(graph["21"]["class_type"], "EmptyMiniMaxH3LatentAV")
        self.assertEqual(graph["18"]["class_type"], "MiniMaxH3AddGuide")
        self.assertEqual(graph["18"]["inputs"]["frame_idx"], 0)
        self.assertEqual(graph["18"]["inputs"]["audio"], ["7", 1])
        self.assertEqual(graph["22"]["inputs"]["lora_name"], INSTALLER.DMD_TURBO_LORA_REF2V_NAME)
        self.assertEqual(graph["23"]["inputs"]["lora_name"], INSTALLER.CHARACTER_SWAP_LORA_NAME)
        self.assertEqual(graph["10"]["inputs"]["cfg"], 1.0)
        self.assertEqual(graph["11"]["inputs"]["sampler_name"], "euler")
        self.assertEqual(graph["16"]["inputs"]["audio"], ["7", 1])
        self.assertEqual(graph["16"]["inputs"]["fps"], 24.0)


class MiniMaxH3CodecOPSDExtraTest(unittest.TestCase):
    def test_builds_codecopsd_extra_model_specs_and_reuses_base_weights(self):
        specs = INSTALLER.build_model_specs(
            "int8",
            include_turbo=False,
            task="ref2va",
            include_codecopsd=True,
        )
        self.assertIn("minimax_h3_ref2va_pruned_int8_convrot.safetensors", specs)
        self.assertIn(INSTALLER.TEXT_ENCODER_NAME, specs)
        self.assertIn(INSTALLER.AUDIO_VAE_NAME, specs)
        self.assertEqual(specs[INSTALLER.PIKA_H3_FLEX_LORA_NAME][0], "loras")
        self.assertEqual(specs[INSTALLER.CODECOPSD_LORA_NAME][0], "loras")
        self.assertEqual(specs[INSTALLER.TAEH3_NAME][0], "vae_approx")
        self.assertEqual(specs[INSTALLER.SOL_VIDEO_VAE_NAME][0], "vae")
        self.assertNotIn("minimax_h3_video_vae_int8_convrot.safetensors", specs)
        self.assertEqual(len(specs), 7)

        with self.assertRaisesRegex(ValueError, "ref2va"):
            INSTALLER.build_model_specs("int8", include_turbo=False, task="fl2va", include_codecopsd=True)

    def test_sync_comfyui_checks_sparse_attention_and_installs_codecopsd_idempotently(self):
        with tempfile.TemporaryDirectory() as directory:
            comfy = Path(directory) / "ComfyUI"
            (comfy / "comfy_extras").mkdir(parents=True)
            (comfy / "main.py").write_text("", encoding="utf-8")
            (comfy / "comfy_extras" / "nodes_minimax_h3.py").write_text("", encoding="utf-8")
            self.assertTrue(INSTALLER.environment_ready(comfy, require_sparse_attention=False))
            self.assertFalse(INSTALLER.environment_ready(comfy, require_sparse_attention=True))
            with patch.object(INSTALLER, "run") as run_fn:
                INSTALLER.sync_comfyui_repository(comfy, require_sparse_attention=True)
            self.assertEqual(run_fn.call_count, 2)
            self.assertIn("fetch", run_fn.call_args_list[0].args[0])

            node_dir = comfy / "custom_nodes" / "ComfyUI-CodecOPSD"
            node_dir.mkdir(parents=True)
            (node_dir / "nodes.py").write_text("# ok\n", encoding="utf-8")
            (node_dir / "requirements.txt").write_text("pyyaml\n", encoding="utf-8")
            (node_dir / ".codecopsd-installed-commit").write_text(f"{INSTALLER.CODECOPSD_COMMIT}\n", encoding="utf-8")
            (node_dir / ".codecopsd-deps-commit").write_text(f"{INSTALLER.CODECOPSD_COMMIT}\n", encoding="utf-8")
            with patch.object(INSTALLER, "codecopsd_deps_ready", return_value=True), patch.object(
                INSTALLER, "run"
            ) as run_mock, patch.object(INSTALLER, "install_requirements") as req_mock:
                INSTALLER.ensure_codecopsd_custom_node(comfy, python=sys.executable)
            run_mock.assert_not_called()
            req_mock.assert_not_called()

    def test_builds_codecopsd_extra_graph_image_only_and_with_video_ref(self):
        graph_img_only = PIPELINE.build_api_prompt(
            precision="int8",
            prompt="In <Picture 3>, {{ref 1}} wearing {{ref 2}} walks toward camera",
            width=768,
            height=1024,
            length=124,
            steps=6,
            seed=2026,
            output_prefix="gpu-cloud-runner/job1/MINIMAX_H3_REF2VA_CODECOPSD_EXTRA",
            task="ref2va",
            ref_image_names=["face.png", "outfit.png", "bg.png"],
            codecopsd_extra=True,
        )
        self.assertEqual(graph_img_only["1"]["inputs"]["unet_name"], "minimax_h3_ref2va_pruned_int8_convrot.safetensors")
        self.assertEqual(graph_img_only["3"]["inputs"]["vae_name"], INSTALLER.TAEH3_NAME)
        self.assertEqual(graph_img_only["42"]["inputs"]["vae_name"], INSTALLER.SOL_VIDEO_VAE_NAME)
        self.assertEqual(graph_img_only["5"]["inputs"]["lora_name"], INSTALLER.PIKA_H3_FLEX_LORA_NAME)
        self.assertEqual(graph_img_only["40"]["class_type"], "BlockSparseAttention")
        self.assertEqual(graph_img_only["40"]["inputs"]["selection"], "sol-attn")
        self.assertEqual(graph_img_only["40"]["inputs"]["model"], ["5", 0])
        self.assertEqual(graph_img_only["41"]["class_type"], "CodecOPSDLoRA")
        self.assertEqual(graph_img_only["41"]["inputs"]["lora_name"], INSTALLER.CODECOPSD_LORA_NAME)
        self.assertEqual(graph_img_only["41"]["inputs"]["model"], ["40", 0])
        self.assertTrue(graph_img_only["41"]["inputs"]["sage_attention"])
        self.assertEqual(graph_img_only["8"]["class_type"], "CodecOPSDRef2VAEncode")
        self.assertEqual(graph_img_only["8"]["inputs"]["vae"], ["3", 0])
        self.assertEqual(graph_img_only["8"]["inputs"]["prompt"], "In <Picture 3>, <Picture 1> wearing <Picture 2> walks toward camera")
        self.assertEqual(graph_img_only["8"]["inputs"]["picture_size"], "Adjusted (CodecOPSD)")
        self.assertEqual(graph_img_only["8"]["inputs"]["vlm_precision"], "bf16")
        self.assertEqual(graph_img_only["8"]["inputs"]["ref_images.ref_image_2"], ["22", 0])
        self.assertNotIn("ref_videos.ref_video_0", graph_img_only["8"]["inputs"])
        self.assertEqual(graph_img_only["10"]["inputs"]["model"], ["41", 0])
        self.assertEqual(graph_img_only["11"]["inputs"]["sampler_name"], "lcm")
        self.assertEqual(graph_img_only["12"]["class_type"], "ManualSigmas")
        self.assertEqual(graph_img_only["12"]["inputs"]["sigmas"], PIPELINE.CODECOPSD_SIGMAS)
        self.assertEqual(graph_img_only["14"]["inputs"]["vae"], ["42", 0])
        self.assertEqual(graph_img_only["15"]["class_type"], "VAEDecodeAudio")
        self.assertEqual(graph_img_only["16"]["inputs"]["audio"], ["15", 0])
        self.assertEqual(graph_img_only["17"]["class_type"], "FastSaveVideoCodecOPSD")
        self.assertEqual(graph_img_only["17"]["inputs"]["encoder"], "auto")

        graph_toggles = PIPELINE.build_api_prompt(
            precision="int8",
            prompt="Replace background with <Picture 2> following <Video 1>",
            width=768,
            height=1344,
            length=175,
            steps=6,
            seed=77,
            output_prefix="out/bg_swap",
            task="ref2va",
            ref_image_names=["char.png", "bg.png"],
            ref_video_names=["motion.mp4"],
            codecopsd_extra=True,
            codecopsd_enabled=False,
            sol_attn=False,
            picture_size="official",
            video_size="exact",
            gpu_video_encode=False,
            generate_audio=False,
            realism_strength=0.8,
        )
        self.assertNotIn("40", graph_toggles)
        self.assertNotIn("41", graph_toggles)
        self.assertEqual(graph_toggles["19"]["inputs"]["lora_name"], INSTALLER.REALISM_LORA_NAME)
        self.assertEqual(graph_toggles["10"]["inputs"]["model"], ["19", 0])
        self.assertEqual(graph_toggles["8"]["inputs"]["codec_pruning"], "off")
        self.assertFalse(graph_toggles["8"]["inputs"]["vlm_drop"])
        self.assertEqual(graph_toggles["8"]["inputs"]["picture_size"], "Official setting")
        self.assertEqual(graph_toggles["8"]["inputs"]["video_size"], "Exact input size")
        self.assertEqual(graph_toggles["8"]["inputs"]["ref_videos.ref_video_0"], ["60", 0])
        self.assertNotIn("15", graph_toggles)
        self.assertNotIn("audio", graph_toggles["16"]["inputs"])
        self.assertEqual(graph_toggles["17"]["class_type"], "SaveVideo")

        graph_keep_audio = PIPELINE.build_api_prompt(
            precision="int8",
            prompt="In <Picture 3>, <Picture 1> talks like <Video 1>",
            width=768,
            height=1024,
            length=175,
            steps=6,
            seed=99,
            output_prefix="out/keep_audio",
            task="ref2va",
            ref_image_names=["char.png", "face.png", "bg.png"],
            ref_video_names=["motion.mp4"],
            codecopsd_extra=True,
            keep_video_audio=True,
        )
        self.assertEqual(graph_keep_audio["65"]["class_type"], "GetVideoComponents")
        self.assertEqual(graph_keep_audio["65"]["inputs"]["video"], ["60", 0])
        self.assertEqual(graph_keep_audio["8"]["inputs"]["ref_video_audios.ref_video_audio_0"], ["65", 1])
        self.assertEqual(graph_keep_audio["16"]["inputs"]["audio"], ["65", 1])
        self.assertNotIn("15", graph_keep_audio)

    def test_codecopsd_extra_validations_and_stage_log_parser(self):
        with self.assertRaisesRegex(ValueError, "6 steps"):
            PIPELINE.build_api_prompt(
                precision="int8",
                prompt="x",
                width=576,
                height=768,
                length=124,
                steps=8,
                seed=1,
                output_prefix="out/x",
                task="ref2va",
                codecopsd_extra=True,
            )
        with self.assertRaisesRegex(ValueError, "bội số của 32"):
            PIPELINE.resolve_dimensions(570, 768, strict_multiple=True)

        with tempfile.TemporaryDirectory() as directory:
            log_file = Path(directory) / "comfyui.log"
            log_file.write_text(
                "\n".join([
                    "INFO loading",
                    '[CodecOPSD] {"stage": "gaze", "s": 0.41}',
                    '[CodecOPSD] {"stage": "vlm", "s": 2.34}',
                    '[CodecOPSD] {"stage": "dit_call", "s": 4.0, "tokens": 22000, "tokens_full": 50000}',
                    '[CodecOPSD] {"stage": "dit_call", "s": 4.2, "tokens": 22000, "tokens_full": 50000}',
                    '[CodecOPSD] {"stage": "save", "encoder": "h264_nvenc", "node_s": 0.8}',
                ]),
                encoding="utf-8",
            )
            metrics = PIPELINE.parse_codecopsd_stage_logs(log_file)
        self.assertEqual(metrics["dit_calls"], 2)
        self.assertEqual(metrics["dit_total_s"], 8.2)
        self.assertEqual(metrics["dit_avg_step_s"], 4.1)
        self.assertEqual(metrics["tokens_kept"], 22000)
        self.assertEqual(metrics["tokens_full"], 50000)
        self.assertEqual(metrics["save"]["encoder"], "h264_nvenc")

        with patch.object(sys, "argv", [
            "minimax_h3_pipeline.py",
            "--comfyui", "/workspace/ComfyUI",
            "--task", "ref2va",
            "--codecopsd-extra",
            "--videos", "clip.mp4",
            "--start", "2.2",
            "--duration", "7",
            "--output-dir", "/tmp/out",
        ]):
            parsed_start = PIPELINE.parse_args()
        self.assertEqual(parsed_start.start, 2.2)
        with patch.object(PIPELINE.subprocess, "run") as run_mock:
            PIPELINE.trim_ref_video(Path("in.mp4"), Path("out.mp4"), start_seconds=2.2, duration_seconds=7.0)
        ffmpeg_cmd = run_mock.call_args.args[0]
        self.assertEqual(ffmpeg_cmd[0], "ffmpeg")
        self.assertIn("2.200000", ffmpeg_cmd)
        self.assertIn("7.000000", ffmpeg_cmd)

    def test_sharp_8step_ref2va_uses_fp16_vae_sol_attn_and_preserves_existing_presets(self):
        specs = INSTALLER.build_model_specs(
            "int8",
            include_turbo=True,
            task="ref2va",
            turbo_steps=8,
            include_codecopsd=False,
            use_fp16_video_vae=True,
        )
        self.assertIn(INSTALLER.VIDEO_VAE_FP16_NAME, specs)
        self.assertIn(INSTALLER.TURBO_LORA_REF2V_8STEP_NAME, specs)
        self.assertNotIn(INSTALLER.PIKA_H3_FLEX_LORA_NAME, specs)
        self.assertNotIn(INSTALLER.CODECOPSD_LORA_NAME, specs)

        graph = PIPELINE.build_api_prompt(
            precision="int8",
            prompt="Close-up of <Picture 1> wearing <Picture 2>",
            width=768,
            height=1344,
            length=243,
            steps=8,
            seed=77,
            output_prefix="out/sharp",
            task="ref2va",
            sharp_8step=True,
            ref_image_names=["face.png", "dress.png"],
            guide_first=True,
            realism_strength=0.8,
        )
        self.assertEqual(graph["3"]["inputs"]["vae_name"], INSTALLER.VIDEO_VAE_FP16_NAME)
        self.assertEqual(graph["5"]["inputs"]["lora_name"], INSTALLER.TURBO_LORA_REF2V_8STEP_NAME)
        self.assertEqual(graph["19"]["inputs"]["lora_name"], INSTALLER.REALISM_LORA_NAME)
        self.assertEqual(graph["50"]["class_type"], "MiniMaxH3SigmaShift")
        self.assertEqual(graph["40"]["class_type"], "BlockSparseAttention")
        self.assertEqual(graph["40"]["inputs"]["selection"], "sol-attn")
        self.assertEqual(graph["40"]["inputs"]["dense_blocks"], "0, 1, 48, 49")
        self.assertEqual(graph["8"]["class_type"], "MiniMaxH3ReferenceToVideo")
        self.assertEqual(graph["18"]["class_type"], "MiniMaxH3AddGuide")
        self.assertEqual(graph["10"]["inputs"]["model"], ["40", 0])
        self.assertEqual(graph["10"]["inputs"]["conditioning"], ["18", 0])
        self.assertEqual(graph["11"]["inputs"]["sampler_name"], "res_multistep")
        self.assertEqual(graph["12"]["inputs"]["steps"], 8)
        self.assertEqual(graph["14"]["inputs"]["vae"], ["3", 0])
        self.assertEqual(graph["16"]["inputs"]["chroma_subsampling"], "none")
        self.assertNotIn("41", graph)

        dense_graph = PIPELINE.build_api_prompt(
            precision="int8",
            prompt="<Picture 1> smiles",
            width=640,
            height=1152,
            length=124,
            steps=8,
            seed=99,
            output_prefix="out/sharp_dense",
            task="ref2va",
            sharp_8step=True,
            sol_attn=False,
            ref_image_names=["face.png"],
        )
        self.assertNotIn("40", dense_graph)
        self.assertEqual(dense_graph["10"]["inputs"]["model"], ["50", 0])

    def test_codecopsd_extra_fp16_preset_only_swaps_vae_and_dense_blocks(self):
        specs = INSTALLER.build_model_specs(
            "int8",
            include_turbo=False,
            task="ref2va",
            include_codecopsd=True,
            use_fp16_video_vae=True,
        )
        self.assertIn(INSTALLER.VIDEO_VAE_FP16_NAME, specs)
        self.assertIn(INSTALLER.PIKA_H3_FLEX_LORA_NAME, specs)
        self.assertIn(INSTALLER.CODECOPSD_LORA_NAME, specs)
        self.assertNotIn(INSTALLER.TAEH3_NAME, specs)
        self.assertNotIn(INSTALLER.SOL_VIDEO_VAE_NAME, specs)

        graph = PIPELINE.build_api_prompt(
            precision="int8",
            prompt="Portrait of <Picture 1> in <Picture 2>",
            width=640,
            height=1152,
            length=243,
            steps=6,
            seed=123,
            output_prefix="out/codecopsd_fp16",
            task="ref2va",
            codecopsd_extra=True,
            use_fp16_vae=True,
            sol_dense_blocks="0,1,47,48,49",
            ref_image_names=["face.png", "dress.png"],
        )
        self.assertEqual(graph["3"]["inputs"]["vae_name"], INSTALLER.VIDEO_VAE_FP16_NAME)
        self.assertNotIn("42", graph)
        self.assertEqual(graph["8"]["class_type"], "CodecOPSDRef2VAEncode")
        self.assertEqual(graph["8"]["inputs"]["vae"], ["3", 0])
        self.assertEqual(graph["14"]["inputs"]["vae"], ["3", 0])
        self.assertEqual(graph["40"]["class_type"], "BlockSparseAttention")
        self.assertEqual(graph["40"]["inputs"]["dense_blocks"], "0, 1, 47, 48, 49")
        self.assertEqual(graph["5"]["inputs"]["lora_name"], INSTALLER.PIKA_H3_FLEX_LORA_NAME)
        self.assertEqual(graph["41"]["class_type"], "CodecOPSDLoRA")
        self.assertEqual(graph["17"]["class_type"], "FastSaveVideoCodecOPSD")

    def test_singularity_v13_ref2va_model_specs_and_workflows(self):
        singularity_name = INSTALLER.SINGULARITY_V13_REF2VA_NAME
        specs = INSTALLER.build_model_specs(
            precision="int8",
            include_turbo=False,
            task="ref2va",
            include_codecopsd=True,
            use_fp16_video_vae=True,
            ref2va_model="singularity_v1.3",
        )
        self.assertIn(singularity_name, specs)
        self.assertEqual(specs[singularity_name][0], "diffusion_models")
        self.assertIn("WarmBloodAban/Minimax-h3_Singularity/resolve/main/", specs[singularity_name][1])
        self.assertNotIn("minimax_h3_ref2va_pruned_int8_convrot.safetensors", specs)

        for kwargs in (
            dict(codecopsd_extra=True, steps=6, use_fp16_vae=True),
            dict(sharp_8step=True, steps=8),
            dict(turbo=True, steps=8, turbo_lora_name=INSTALLER.TURBO_LORA_REF2V_8STEP_NAME),
        ):
            graph = PIPELINE.build_api_prompt(
                precision="int8",
                prompt="<Picture 1> walks gracefully",
                width=640,
                height=1152,
                length=124,
                seed=42,
                output_prefix="out/singularity",
                task="ref2va",
                ref_image_names=["ref0.png"],
                ref2va_model="singularity_v1.3",
                **kwargs,
            )
            self.assertEqual(graph["1"]["class_type"], "UNETLoader")
            self.assertEqual(graph["1"]["inputs"]["unet_name"], singularity_name)

        with self.assertRaises(ValueError):
            INSTALLER.resolve_ref2va_unet("int8", "unknown_model")

    def test_codecopsd_facefusion_hyperswap_flag_and_validation(self):
        with patch.object(
            sys,
            "argv",
            ["minimax_h3_pipeline.py", "--comfyui", "/workspace/ComfyUI", "--output-dir", "/tmp/out", "--task", "ref2va", "--codecopsd-extra"],
        ):
            default_args = PIPELINE.parse_args()
        self.assertFalse(default_args.facefusion_hyperswap)

        with patch.object(
            sys,
            "argv",
            [
                "minimax_h3_pipeline.py",
                "--comfyui",
                "/workspace/ComfyUI",
                "--output-dir",
                "/tmp/out",
                "--task",
                "ref2va",
                "--codecopsd-extra",
                "--facefusion-hyperswap",
            ],
        ):
            enabled_args = PIPELINE.parse_args()
        self.assertTrue(enabled_args.facefusion_hyperswap)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            comfy_dir = tmp_path / "ComfyUI"
            out_dir = tmp_path / "out"
            img_path = tmp_path / "ref1.png"
            img_path.write_bytes(b"\x89PNG\r\n\x1a\n")

            with patch.object(
                sys,
                "argv",
                [
                    "minimax_h3_pipeline.py",
                    "--comfyui",
                    str(comfy_dir),
                    "--output-dir",
                    str(out_dir),
                    "--task",
                    "ref2va",
                    "--images",
                    str(img_path),
                    "--facefusion-hyperswap",
                ],
            ):
                with self.assertRaisesRegex(RuntimeError, "--codecopsd-extra"):
                    PIPELINE.main()

            with patch.object(
                sys,
                "argv",
                [
                    "minimax_h3_pipeline.py",
                    "--comfyui",
                    str(comfy_dir),
                    "--output-dir",
                    str(out_dir),
                    "--task",
                    "ref2va",
                    "--codecopsd-extra",
                    "--prompt",
                    "A person smiling",
                    "--facefusion-hyperswap",
                ],
            ):
                with self.assertRaisesRegex(RuntimeError, "--images"):
                    PIPELINE.main()

    def test_codecopsd_facefusion_hyperswap_runs_after_render_and_upscale(self):
        relayvsr = load_module("relayvsr_upscale_pipeline", "relayvsr_upscale_pipeline.py")
        facefusion = load_module("facefusion_hyperswap_pipeline", "facefusion_hyperswap_pipeline.py")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            comfy_dir = tmp_path / "ComfyUI"
            out_dir = tmp_path / "job" / "out"
            ref1 = tmp_path / "char.png"
            ref2 = tmp_path / "outfit.png"
            ref1.write_bytes(b"\x89PNG\r\n\x1a\n")
            ref2.write_bytes(b"\x89PNG\r\n\x1a\n")
            raw_mp4 = comfy_dir / "output" / "gpu-cloud-runner" / "job" / "MINIMAX_H3_REF2VA_CODECOPSD_EXTRA_00001.mp4"
            raw_mp4.parent.mkdir(parents=True, exist_ok=True)
            raw_mp4.write_bytes(b"raw")

            def fake_ff_main(argv):
                ff_out_dir = Path(argv[argv.index("--output-dir") + 1])
                ff_out_dir.mkdir(parents=True, exist_ok=True)
                out_name = "MINIMAX_H3_REF2VA_CODECOPSD_EXTRA_00001_hyperswap256.mp4"
                (ff_out_dir / out_name).write_bytes(b"swapped")
                report = {"method": "facefusion_hyperswap", "outputs": [out_name]}
                (ff_out_dir / "run-report.json").write_text(json.dumps(report), encoding="utf-8")
                return report

            with patch.object(
                sys,
                "argv",
                [
                    "minimax_h3_pipeline.py",
                    "--comfyui",
                    str(comfy_dir),
                    "--output-dir",
                    str(out_dir),
                    "--task",
                    "ref2va",
                    "--codecopsd-extra",
                    "--images",
                    str(ref1),
                    str(ref2),
                    "--width",
                    "640",
                    "--height",
                    "1152",
                    "--facefusion-hyperswap",
                ],
            ), patch.object(
                INSTALLER,
                "install_all",
                return_value={"precision": "int8", "sageattention": True, "cuda_info": {"vram_gib": 24.0}},
            ), patch.object(
                PIPELINE, "reserve_port", return_value=8199
            ), patch.object(
                PIPELINE, "start_comfyui", return_value=("proc", None)
            ), patch.object(
                PIPELINE, "run_api_prompt"
            ), patch.object(
                PIPELINE, "stop_comfyui"
            ) as mock_stop, patch.object(
                PIPELINE, "find_outputs", return_value=[raw_mp4]
            ), patch.object(
                relayvsr, "release_comfyui_memory"
            ) as mock_release_comfy, patch.object(
                relayvsr, "release_local_cuda_cache"
            ) as mock_release_cuda, patch.object(
                facefusion, "main", side_effect=fake_ff_main
            ) as mock_ff_main:
                PIPELINE.main()

            mock_release_comfy.assert_called_once_with(8199)
            self.assertGreaterEqual(mock_stop.call_count, 1)
            mock_release_cuda.assert_called_once()
            ff_argv = mock_ff_main.call_args.args[0]
            self.assertIn(str((out_dir / raw_mp4.name).resolve()), ff_argv)
            src_idx = ff_argv.index("--source-paths")
            self.assertEqual(ff_argv[src_idx + 1], str(ref1.resolve()))
            self.assertNotIn(str(ref2.resolve()), ff_argv)

            report = json.loads((out_dir / "run-report.json").read_text(encoding="utf-8"))
            self.assertTrue(report["facefusion_hyperswap"])
            self.assertEqual(
                report["outputs"],
                [raw_mp4.name, "MINIMAX_H3_REF2VA_CODECOPSD_EXTRA_00001_hyperswap256.mp4"],
            )
            self.assertEqual(report["facefusion_report"]["method"], "facefusion_hyperswap")
            self.assertTrue((out_dir / "facefusion-run-report.json").is_file())

            # When auto-upscale is also enabled, FaceFusion must run on the upscaled video.
            out_dir_up = tmp_path / "job_up" / "out"
            raw_mp4_up = comfy_dir / "output" / "gpu-cloud-runner" / "job_up" / "MINIMAX_H3_REF2VA_CODECOPSD_EXTRA_00001.mp4"
            raw_mp4_up.parent.mkdir(parents=True, exist_ok=True)
            raw_mp4_up.write_bytes(b"raw")

            def fake_relay_main(argv):
                up_stage = Path(argv[argv.index("--output-dir") + 1])
                up_stage.mkdir(parents=True, exist_ok=True)
                up_name = "MINIMAX_H3_REF2VA_CODECOPSD_EXTRA_00001_relayvsr_x2.mp4"
                (up_stage / up_name).write_bytes(b"upscaled")
                return {"outputs": [up_name]}

            with patch.object(
                sys,
                "argv",
                [
                    "minimax_h3_pipeline.py",
                    "--comfyui",
                    str(comfy_dir),
                    "--output-dir",
                    str(out_dir_up),
                    "--task",
                    "ref2va",
                    "--codecopsd-extra",
                    "--images",
                    str(ref1),
                    "--width",
                    "640",
                    "--height",
                    "1152",
                    "--upscale-preset",
                    "relayvsr_x2_int8_convrot",
                    "--facefusion-hyperswap",
                ],
            ), patch.object(
                INSTALLER,
                "install_all",
                return_value={"precision": "int8", "sageattention": True, "cuda_info": {"vram_gib": 24.0}},
            ), patch.object(
                PIPELINE, "reserve_port", return_value=8199
            ), patch.object(
                PIPELINE, "start_comfyui", return_value=("proc", None)
            ), patch.object(
                PIPELINE, "run_api_prompt"
            ), patch.object(
                PIPELINE, "stop_comfyui"
            ), patch.object(
                PIPELINE, "find_outputs", return_value=[raw_mp4_up]
            ), patch.object(
                relayvsr, "release_comfyui_memory"
            ), patch.object(
                relayvsr, "release_local_cuda_cache"
            ), patch.object(
                relayvsr, "verify_available_vram"
            ), patch.object(
                relayvsr, "main", side_effect=fake_relay_main
            ), patch.object(
                facefusion, "main", side_effect=fake_ff_main
            ) as mock_ff_up:
                PIPELINE.main()

            ff_up_argv = mock_ff_up.call_args.args[0]
            self.assertIn(
                str((out_dir_up / "MINIMAX_H3_REF2VA_CODECOPSD_EXTRA_00001_relayvsr_x2.mp4").resolve()),
                ff_up_argv,
            )
            self.assertNotIn(str((out_dir_up / raw_mp4_up.name).resolve()), ff_up_argv)

    def test_codecopsd_motion_transfer_remove_video_bg_flags_validation_and_flow(self):
        self.assertEqual(PIPELINE.parse_rgb_color("235, 235, 235"), (235, 235, 235))
        self.assertEqual(PIPELINE.parse_rgb_color("0,128,255"), (0, 128, 255))
        with self.assertRaises(ValueError):
            PIPELINE.parse_rgb_color("300,0,0")
        with self.assertRaises(ValueError):
            PIPELINE.parse_rgb_color("10,20")

        with patch.object(
            sys,
            "argv",
            [
                "minimax_h3_pipeline.py",
                "--comfyui", "/workspace/ComfyUI",
                "--output-dir", "/tmp/out",
                "--task", "ref2va",
                "--codecopsd-extra",
                "--remove-video-bg",
                "--drop-rate", "75",
            ],
        ):
            parsed = PIPELINE.parse_args()
        self.assertTrue(parsed.remove_video_bg)
        self.assertEqual(parsed.video_bg_color, "235,235,235")
        self.assertEqual(parsed.drop_rate, 75)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            comfy_dir = tmp_path / "ComfyUI"
            out_dir = tmp_path / "job" / "out"
            img_path = tmp_path / "char.png"
            vid_path = tmp_path / "drive.mp4"
            img_path.write_bytes(b"\x89PNG\r\n\x1a\n")
            vid_path.write_bytes(b"mp4-bytes")

            # Validation: --remove-video-bg requires --videos
            with patch.object(
                sys,
                "argv",
                [
                    "minimax_h3_pipeline.py",
                    "--comfyui", str(comfy_dir),
                    "--output-dir", str(out_dir),
                    "--task", "ref2va",
                    "--codecopsd-extra",
                    "--images", str(img_path),
                    "--remove-video-bg",
                ],
            ):
                with self.assertRaisesRegex(RuntimeError, "--videos"):
                    PIPELINE.main()

            # End-to-end flow: remove_ref_video_background runs before ComfyUI and records report
            raw_mp4 = comfy_dir / "output" / "gpu-cloud-runner" / "job" / "MINIMAX_H3_REF2VA_CODECOPSD_MOTION_TRANSFER_00001.mp4"
            raw_mp4.parent.mkdir(parents=True, exist_ok=True)
            raw_mp4.write_bytes(b"rendered-mp4")

            def fake_rvm(src, dst, *, bg_rgb, start_seconds, duration_seconds, comfyui):
                Path(dst).write_bytes(b"nobg-mp4")
                return {
                    "source": Path(src).name,
                    "output": Path(dst).name,
                    "frames": 360,
                    "width": 720,
                    "height": 1280,
                    "bg_rgb": list(bg_rgb),
                    "audio": True,
                    "elapsed_seconds": 6.5,
                    "processing_fps": 55.38,
                }

            with patch.object(
                sys,
                "argv",
                [
                    "minimax_h3_pipeline.py",
                    "--comfyui", str(comfy_dir),
                    "--output-dir", str(out_dir),
                    "--task", "ref2va",
                    "--codecopsd-extra",
                    "--remove-video-bg",
                    "--drop-rate", "75",
                    "--keep-video-audio",
                    "--images", str(img_path),
                    "--videos", str(vid_path),
                    "--width", "640",
                    "--height", "1152",
                    "--duration", "15",
                    "--prompt", "Dance from <Video 1> using <Picture 1>",
                ],
            ), patch.object(
                INSTALLER,
                "install_all",
                return_value={"precision": "int8", "sageattention": True, "cuda_info": {"vram_gib": 24.0}},
            ), patch.object(
                PIPELINE, "remove_ref_video_background", side_effect=fake_rvm
            ) as mock_rvm, patch.object(
                PIPELINE, "reserve_port", return_value=8199
            ), patch.object(
                PIPELINE, "start_comfyui", return_value=("proc", None)
            ), patch.object(
                PIPELINE, "run_api_prompt"
            ) as mock_run_prompt, patch.object(
                PIPELINE, "stop_comfyui"
            ), patch.object(
                PIPELINE, "find_outputs", return_value=[raw_mp4]
            ):
                PIPELINE.main()

            mock_rvm.assert_called_once()
            _, rvm_kwargs = mock_rvm.call_args
            self.assertEqual(rvm_kwargs["bg_rgb"], (235, 235, 235))
            api_prompt = mock_run_prompt.call_args.args[1]
            self.assertTrue(api_prompt["60"]["inputs"]["file"].endswith("-nobg.mp4"))
            self.assertEqual(api_prompt["8"]["inputs"]["drop_rate"], 75)
            report = json.loads((out_dir / "run-report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["preset_mode"], "codecopsd_motion_transfer")
            self.assertTrue(report["remove_video_bg"])
            self.assertEqual(report["video_bg_removal"][0]["frames"], 360)


if __name__ == "__main__":
    unittest.main()
