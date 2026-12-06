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
            INSTALLER, "sage_wheel_name", side_effect=RuntimeError("no wheel")
        ), patch.object(INSTALLER, "find_nvcc", return_value=None):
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
        self.assertNotIn("minimax_h3_fl2va_pruned_int8_convrot.safetensors", ref_specs)
        self.assertEqual(len(ref_specs), 5)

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
        self.assertEqual(t2va["10"]["inputs"]["model"], ["1", 0])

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
        self.assertEqual(fl2va_turbo["10"]["inputs"]["model"], ["5", 0])
        self.assertEqual(fl2va_turbo["12"]["inputs"]["steps"], 8)
        self.assertEqual(fl2va_turbo["17"]["class_type"], "SaveVideo")

    def test_builds_ref2va_prompt_with_picture_tags_guide_and_ratio(self):
        self.assertEqual(PIPELINE.normalize_ref_prompt("{{ref 1}} looks at {{ref 2}}"), "<Picture 1> looks at <Picture 2>")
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
        high_vram_cmd = PIPELINE.build_comfyui_command("/workspace/ComfyUI", 8190, vram_gib=48.0, use_sage_attention=False)
        self.assertNotIn("--use-sage-attention", high_vram_cmd)
        self.assertNotIn("--reserve-vram", high_vram_cmd)
        env = PIPELINE.build_comfyui_env()
        self.assertIn("expandable_segments:True", env["PYTORCH_CUDA_ALLOC_CONF"])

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
        self.assertEqual(chained["10"]["inputs"]["model"], ["19", 0])
        self.assertEqual(chained["12"]["inputs"]["model"], ["19", 0])
        self.assertTrue(chained["8"]["inputs"]["prompt"].startswith("r34l1sm, "))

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


if __name__ == "__main__":
    unittest.main()



if __name__ == "__main__":
    unittest.main()
