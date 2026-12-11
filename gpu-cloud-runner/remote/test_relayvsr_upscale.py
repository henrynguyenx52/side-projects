import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

REMOTE_DIR = Path(__file__).resolve().parent


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, REMOTE_DIR / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


RELAYVSR = load_module("relayvsr_upscale_pipeline", "relayvsr_upscale_pipeline.py")
H3 = load_module("minimax_h3_pipeline", "minimax_h3_pipeline.py")


class RelayVSRUpscalePipelineTest(unittest.TestCase):
    def test_model_specs_for_both_presets(self):
        orig = RELAYVSR.build_relayvsr_model_specs(RELAYVSR.PRESET_ORIGINAL)
        self.assertEqual(set(orig), {"wan_x2.safetensors", "flash_x2.safetensors"})
        self.assertEqual(orig["wan_x2.safetensors"][0], orig["flash_x2.safetensors"][0])
        self.assertIn("lightx2v/RelayVSR_X2/resolve/main/wan_x2.safetensors", orig["wan_x2.safetensors"][1])
        self.assertIn("lightx2v/RelayVSR_X2/resolve/main/flash_x2.safetensors", orig["flash_x2.safetensors"][1])

        int8 = RELAYVSR.build_relayvsr_model_specs(RELAYVSR.PRESET_INT8_CONVROT)
        self.assertEqual(
            int8["relayvsr_x2_lightx2v_int8_convrot.safetensors"][0],
            "diffusion_models",
        )
        self.assertEqual(int8["relayvsr_flash_vae_x2_fp32.safetensors"][0], "vae")
        self.assertIn(
            "Comfy-Org/RelayVSR/resolve/main/diffusion_models/relayvsr_x2_lightx2v_int8_convrot.safetensors",
            int8["relayvsr_x2_lightx2v_int8_convrot.safetensors"][1],
        )
        self.assertIn(
            "Comfy-Org/RelayVSR/resolve/main/vae/relayvsr_flash_vae_x2_fp32.safetensors",
            int8["relayvsr_flash_vae_x2_fp32.safetensors"][1],
        )

        with self.assertRaises(ValueError):
            RELAYVSR.build_relayvsr_model_specs("invalid_preset")

    def test_compute_final_dimensions_preserves_aspect_without_stretching(self):
        self.assertEqual(RELAYVSR.compute_final_dimensions(1536, 2688, short_edge=0), (1536, 2688, False))
        self.assertEqual(RELAYVSR.compute_final_dimensions(1536, 2688, short_edge=1080), (1080, 1890, True))
        self.assertEqual(
            RELAYVSR.compute_final_dimensions(1536, 2688, output_resolution="1080x1890"),
            (1080, 1890, True),
        )
        with self.assertRaises(ValueError):
            RELAYVSR.compute_final_dimensions(1536, 2688, output_resolution="1920x1080")

    def test_build_comfy_api_prompt_matches_official_relayvsr_template(self):
        graph = RELAYVSR.build_relayvsr_comfy_api_prompt(
            video_name="h3_clip.mp4",
            output_prefix="gpu-cloud-runner/job/item_01/h3_clip_relayvsr_x2",
            detail=1.0,
            seed=42,
            has_audio=True,
        )
        self.assertEqual(graph["1"]["class_type"], "UNETLoader")
        self.assertEqual(graph["1"]["inputs"]["unet_name"], "relayvsr_x2_lightx2v_int8_convrot.safetensors")
        self.assertEqual(graph["1"]["inputs"]["weight_dtype"], "default")
        self.assertEqual(graph["2"]["class_type"], "VAELoader")
        self.assertEqual(graph["2"]["inputs"]["vae_name"], "relayvsr_flash_vae_x2_fp32.safetensors")
        self.assertEqual(graph["4"]["class_type"], "GetVideoComponents")
        self.assertEqual(graph["5"]["class_type"], "RelayVSRConditioning")
        self.assertEqual(graph["6"]["class_type"], "KSampler")
        self.assertEqual(graph["6"]["inputs"]["steps"], 1)
        self.assertEqual(graph["6"]["inputs"]["cfg"], 1.0)
        self.assertEqual(graph["6"]["inputs"]["sampler_name"], "euler")
        self.assertEqual(graph["6"]["inputs"]["scheduler"], "simple")
        self.assertEqual(graph["6"]["inputs"]["denoise"], 1.0)
        self.assertEqual(graph["7"]["class_type"], "VSRDecode")
        self.assertEqual(graph["7"]["inputs"]["detail"], 1.0)
        self.assertEqual(graph["8"]["inputs"]["audio"], ["4", 1])
        self.assertEqual(graph["8"]["inputs"]["fps"], ["4", 2])

        silent = RELAYVSR.build_relayvsr_comfy_api_prompt(
            video_name="silent.mp4",
            output_prefix="out/silent",
            has_audio=False,
        )
        self.assertNotIn("audio", silent["8"]["inputs"])

    def test_comfyui_relayvsr_nodes_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            comfy = Path(tmp)
            self.assertFalse(RELAYVSR.comfyui_relayvsr_nodes_present(comfy))
            (comfy / "comfy_extras").mkdir(parents=True)
            (comfy / "comfy" / "ldm" / "wan").mkdir(parents=True)
            (comfy / "comfy_extras" / "nodes_wan.py").write_text("class RelayVSRConditioning: pass\nclass VSRDecode: pass\n", encoding="utf-8")
            (comfy / "comfy_extras" / "nodes_video.py").write_text("class GetVideoComponents: pass\nclass CreateVideo: pass\n", encoding="utf-8")
            (comfy / "comfy" / "ldm" / "wan" / "model_vsr.py").write_text("# vsr\n", encoding="utf-8")
            self.assertTrue(RELAYVSR.comfyui_relayvsr_nodes_present(comfy))

    def test_lightx2v_oom_fallback_to_block_offload_and_never_silent_int8(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            lightx2v_dir = tmp_path / "LightX2V"
            lightx2v_dir.mkdir()
            out_video = tmp_path / "out.mp4"
            calls = []

            class FakeProc:
                def __init__(self, stdout_lines, returncode):
                    self.stdout = iter(stdout_lines)
                    self._rc = returncode

                def wait(self):
                    return self._rc

            def fake_popen(cmd, **_kwargs):
                cfg = cmd[cmd.index("--config_json") + 1]
                calls.append(Path(cfg).name)
                if Path(cfg).name == "relayvsr_x2.json":
                    return FakeProc(["torch.OutOfMemoryError: CUDA out of memory\n"], 1)
                out_video.write_bytes(b"fake-mp4")
                return FakeProc(
                    [
                        "relayvsr_x2 native 2x model loaded in 4.12s\n",
                        "RelayVSR warmup cost 3.50s\n",
                        "RUN pipeline cost 5.25s\n",
                    ],
                    0,
                )

            with patch.object(RELAYVSR.subprocess, "Popen", side_effect=fake_popen):
                res = RELAYVSR.run_lightx2v_with_oom_policy(
                    python_bin="python3",
                    lightx2v_dir=lightx2v_dir,
                    model_dir=tmp_path / "models",
                    video_path=tmp_path / "in.mp4",
                    save_result_path=out_video,
                    seed=42,
                    cuda_info={"capability": [8, 9]},
                    offload_mode="auto",
                )
            self.assertEqual(calls, ["relayvsr_x2.json", "relayvsr_x2_block_offload.json"])
            self.assertTrue(res["cpu_offloading"])
            self.assertEqual(res["dtype"], "BF16")
            self.assertEqual(res["model_load_seconds"], 4.12)
            self.assertEqual(res["inference_seconds"], 5.25)

            # When even block offload fails with OOM, report clearly and suggest INT8 explicitly.
            def always_oom(cmd, **_kwargs):
                return FakeProc(["CUDA out of memory\n"], 1)

            with patch.object(RELAYVSR.subprocess, "Popen", side_effect=always_oom):
                with self.assertRaises(RuntimeError) as ctx:
                    RELAYVSR.run_lightx2v_with_oom_policy(
                        python_bin="python3",
                        lightx2v_dir=lightx2v_dir,
                        model_dir=tmp_path / "models",
                        video_path=tmp_path / "in.mp4",
                        save_result_path=out_video,
                        seed=42,
                        cuda_info={"capability": [8, 9]},
                        offload_mode="auto",
                    )
            self.assertIn("relayvsr_x2_int8_convrot", str(ctx.exception))

    def test_finalize_upscaled_video_verifies_2x_audio_and_preserve_native(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            native_src = tmp_path / "native_src.mp4"
            native_src.write_bytes(b"native-2x")
            out_dir = tmp_path / "out"
            out_dir.mkdir()

            src_metrics = {"width": 768, "height": 1344, "fps": 24.0, "frame_count": 120, "duration_seconds": 5.0, "has_audio": True}
            native_metrics = {"width": 1536, "height": 2688, "fps": 24.0, "frame_count": 120, "duration_seconds": 5.0, "has_audio": True}
            resized_metrics = {"width": 1080, "height": 1890, "fps": 24.0, "frame_count": 120, "duration_seconds": 5.0, "has_audio": True}

            def fake_probe(path):
                return resized_metrics if Path(path).name == "clip_relayvsr_x2.mp4" else native_metrics

            def fake_resize(_src, dest, _w, _h):
                Path(dest).write_bytes(b"resized-1080")

            with patch.object(RELAYVSR, "probe_video_metrics", side_effect=fake_probe), patch.object(
                RELAYVSR, "resize_video_lanczos", side_effect=fake_resize
            ):
                result = RELAYVSR.finalize_upscaled_video(
                    native_src,
                    out_dir,
                    "clip",
                    short_edge=1080,
                    preserve_native=True,
                    src_metrics=src_metrics,
                )
            self.assertEqual(result["outputs"], ["clip_relayvsr_x2_native.mp4", "clip_relayvsr_x2.mp4"])
            self.assertTrue((out_dir / "clip_relayvsr_x2_native.mp4").is_file())
            self.assertTrue((out_dir / "clip_relayvsr_x2.mp4").is_file())

            # Non-2x output or dropped audio must fail fast.
            bad_size = {**native_metrics, "width": 1080, "height": 1920}
            with patch.object(RELAYVSR, "probe_video_metrics", return_value=bad_size):
                with self.assertRaises(RuntimeError):
                    RELAYVSR.finalize_upscaled_video(native_src, out_dir, "clip", src_metrics=src_metrics)

            dropped_audio = {**native_metrics, "has_audio": False}
            with patch.object(RELAYVSR, "probe_video_metrics", return_value=dropped_audio):
                with self.assertRaises(RuntimeError):
                    RELAYVSR.finalize_upscaled_video(native_src, out_dir, "clip", src_metrics=src_metrics)

    def test_minimax_h3_accepts_auto_upscale_flags(self):
        with patch.object(
            sys,
            "argv",
            [
                "minimax_h3_pipeline.py",
                "--comfyui",
                "/workspace/ComfyUI",
                "--output-dir",
                "/tmp/out",
                "--upscale-preset",
                "relayvsr_x2_int8_convrot",
                "--upscale-short-edge",
                "1080",
                "--upscale-preserve-native",
            ],
        ):
            parsed = H3.parse_args()
        self.assertEqual(parsed.upscale_preset, "relayvsr_x2_int8_convrot")
        self.assertEqual(parsed.upscale_short_edge, 1080)
        self.assertTrue(parsed.upscale_preserve_native)

    def test_lightx2v_relayvsr_packages_include_unconditional_imports(self):
        mods = {mod for mod, _pkg in RELAYVSR.LIGHTX2V_RELAYVSR_PACKAGES}
        self.assertIn("gguf", mods)
        self.assertIn("pillow_heif", mods)
        self.assertIn("ftfy", mods)
        self.assertIn("av", mods)

    def test_ensure_lightx2v_venv_rebuilds_shadowed_torch_and_uses_pip(self):
        with tempfile.TemporaryDirectory() as tmp:
            lightx2v_dir = Path(tmp) / "LightX2V"
            venv_dir = lightx2v_dir / ".venv"
            shadowed = venv_dir / "lib" / "python3.12" / "site-packages" / "torch"
            shadowed.mkdir(parents=True)
            (venv_dir / "bin").mkdir(parents=True)
            (venv_dir / "bin" / "python").write_text("", encoding="utf-8")
            self.assertTrue(RELAYVSR._venv_has_shadowed_torch(venv_dir))

            calls = []

            def fake_run(cmd, **_kwargs):
                calls.append(cmd)
                if "venv" in cmd:
                    (venv_dir / "bin").mkdir(parents=True, exist_ok=True)
                    (venv_dir / "bin" / "python").write_text("", encoding="utf-8")

            ok_proc = type("Proc", (), {"returncode": 0, "stdout": "", "stderr": ""})()
            with patch.object(RELAYVSR.installer, "run", side_effect=fake_run), patch.object(
                RELAYVSR, "_missing_lightx2v_packages", return_value=["gguf"]
            ), patch.object(RELAYVSR, "_ensure_venv_pip"), patch.object(
                RELAYVSR.shutil, "which", return_value="/usr/local/bin/uv"
            ), patch.object(RELAYVSR.subprocess, "run", return_value=ok_proc):
                RELAYVSR.ensure_lightx2v_venv(lightx2v_dir, "/usr/local/bin/python3")

            self.assertFalse(shadowed.exists())
            self.assertEqual(calls[0][:3], ["uv", "venv", "--seed"])
            self.assertEqual(calls[1][1:4], ["-m", "pip", "install"])


if __name__ == "__main__":
    unittest.main()
