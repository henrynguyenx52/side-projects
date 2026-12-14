import importlib.util
import json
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


FF = load_module("facefusion_hyperswap_pipeline", "facefusion_hyperswap_pipeline.py")


class FaceFusionHyperSwapPipelineTest(unittest.TestCase):
    def test_select_onnxruntime_spec_by_cuda_major(self):
        self.assertEqual(FF.select_onnxruntime_spec(13, "linux"), ("onnxruntime-gpu", "1.31.0"))
        self.assertEqual(FF.select_onnxruntime_spec(12, "linux"), ("onnxruntime-gpu", "1.24.4"))
        self.assertEqual(FF.select_onnxruntime_spec(0, "linux"), ("onnxruntime", "1.31.0"))
        self.assertEqual(FF.select_onnxruntime_spec(13, "darwin"), ("onnxruntime", "1.31.0"))

    def test_parse_requirements_strips_onnxruntime_and_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            req = Path(tmp) / "requirements.txt"
            req.write_text(
                "# comment\nnumpy==2.5.4\nonnxruntime==1.31.0\nonnxruntime-gpu==1.24.4\nscipy==1.18.1\n\n",
                encoding="utf-8",
            )
            self.assertEqual(FF.parse_requirements_without_onnxruntime(req), ["numpy==2.5.4", "scipy==1.18.1"])

    def test_build_facefusion_command_handles_cuda_coreml_and_optional_modules(self):
        cmd = FF.build_facefusion_command(
            "/workspace/facefusion/.venv/bin/python",
            "/workspace/facefusion",
            source_paths=["/tmp/face1.png", "/tmp/face2.png"],
            target_path="/tmp/in.mp4",
            output_path="/tmp/out.mp4",
            execution_providers=["cuda", "cpu"],
            swapper_model="hyperswap_1b_256",
            pixel_boost="512x512",
            enhancer_model="gpen_bfr_512",
            enhancer_blend=60,
            occluder_model="xseg_2",
            mask_blur=0.45,
            execution_threads=6,
            video_quality=92,
        )
        self.assertEqual(cmd[2], "headless-run")
        self.assertEqual(cmd[cmd.index("--execution-thread-count") + 1], "6")
        self.assertIn("face_enhancer", cmd)
        self.assertEqual(cmd[cmd.index("--face-swapper-model") + 1], "hyperswap_1b_256")
        self.assertEqual(cmd[cmd.index("--face-enhancer-model") + 1], "gpen_bfr_512")
        self.assertEqual(cmd[cmd.index("--face-enhancer-blend") + 1], "60")
        self.assertEqual(cmd[cmd.index("--face-occluder-model") + 1], "xseg_2")
        self.assertIn("occlusion", cmd)

        minimal = FF.build_facefusion_command(
            "/venv/bin/python",
            "/workspace/facefusion",
            source_paths=["/tmp/face1.png"],
            target_path="/tmp/in.mp4",
            output_path="/tmp/out.mp4",
            execution_providers=["coreml", "cpu"],
            enhancer_model="none",
            occluder_model="none",
            execution_threads=8,
        )
        # CoreML must clamp execution threads to 1 to avoid cache compiler races.
        self.assertEqual(minimal[minimal.index("--execution-thread-count") + 1], "1")
        self.assertNotIn("face_enhancer", minimal)
        self.assertNotIn("--face-enhancer-model", minimal)
        self.assertNotIn("--face-occluder-model", minimal)
        self.assertNotIn("occlusion", minimal)

    def test_main_runs_end_to_end_and_writes_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ff_dir = root / "facefusion"
            ff_dir.mkdir()
            src_img = root / "headshot.png"
            src_img.write_bytes(b"png")
            in_vid = root / "clip.mp4"
            in_vid.write_bytes(b"mp4-in")
            out_dir = root / "output"

            fake_runtime = {
                "facefusion_dir": ff_dir,
                "venv_python": ff_dir / ".venv" / "bin" / "python",
                "env": {},
                "gpu_info": {"gpu_name": "NVIDIA L4", "driver_version": "580.82.07", "cuda_major": 13},
                "available_ort_providers": ["CUDAExecutionProvider", "CPUExecutionProvider"],
                "execution_providers": ["cuda", "cpu"],
                "cold_start": False,
            }
            metrics = {
                "width": 1280,
                "height": 2304,
                "fps": 24.0,
                "fps_raw": "24/1",
                "frame_count": 243,
                "duration_seconds": 10.125,
                "has_audio": True,
            }

            def fake_run_item(cmd, _cwd, _env, _idx, _total, _label):
                out_path = Path(cmd[cmd.index("--output-path") + 1])
                out_path.write_bytes(b"swapped-mp4")

            with patch.object(FF, "ensure_facefusion_env", return_value=fake_runtime), patch.object(
                FF, "probe_video_metrics", return_value=metrics
            ), patch.object(FF, "run_facefusion_item", side_effect=fake_run_item):
                report = FF.main([
                    "--facefusion-dir",
                    str(ff_dir),
                    "--inputs",
                    str(in_vid),
                    "--source-paths",
                    str(src_img),
                    "--output-dir",
                    str(out_dir),
                ])

            self.assertEqual(report["method"], "facefusion_hyperswap")
            self.assertEqual(report["outputs"], ["clip_hyperswap256.mp4"])
            self.assertTrue((out_dir / "clip_hyperswap256.mp4").is_file())
            saved = json.loads((out_dir / "run-report.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["outputs"], ["clip_hyperswap256.mp4"])
            self.assertEqual(saved["execution_providers"], ["cuda", "cpu"])

    def test_main_rejects_too_many_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vid = root / "v.mp4"
            vid.write_bytes(b"v")
            imgs = []
            for i in range(4):
                p = root / f"f{i}.png"
                p.write_bytes(b"p")
                imgs.append(str(p))
            with self.assertRaises(ValueError):
                FF.main(["--inputs", str(vid), "--source-paths", *imgs, "--output-dir", str(root / "out")])


if __name__ == "__main__":
    unittest.main()
