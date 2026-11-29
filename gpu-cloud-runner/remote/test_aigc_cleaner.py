import hashlib
import importlib.metadata
import json
import sys
import tempfile
import types
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import aigc_cleaner


class AigcCleanerTests(unittest.TestCase):
    def test_work_size_and_chunk_selection(self) -> None:
        self.assertEqual(aigc_cleaner.compute_work_size(1080, 1920, 1280), (720, 1280))
        self.assertEqual(aigc_cleaner.compute_chunk_frames(720, 1280), 81)
        self.assertEqual(aigc_cleaner.compute_work_size(1080, 1920, 0), (1088, 1920))
        self.assertEqual(aigc_cleaner.compute_chunk_frames(1088, 1920), 81)

    def test_estimate_video_chunks_uses_single_ffprobe_and_exact_fps(self) -> None:
        probe_payload = {
            "format": {"duration": "10.0"},
            "streams": [
                {
                    "codec_type": "video",
                    "width": 1080,
                    "height": 1920,
                    "avg_frame_rate": "30000/1001",
                    "r_frame_rate": "30000/1001",
                },
                {"codec_type": "audio"},
            ],
        }
        with mock.patch.object(
            aigc_cleaner.subprocess,
            "run",
            return_value=mock.Mock(stdout=json.dumps(probe_payload)),
        ) as run_mock:
            orig_w, orig_h, target_fps, has_audio, work_w, work_h, chunk_frames, est_chunks = (
                aigc_cleaner.estimate_video_chunks(Path("clip.mp4"), max_side=1280)
            )

        run_mock.assert_called_once()
        self.assertEqual((orig_w, orig_h, has_audio, work_w, work_h, chunk_frames, est_chunks), (1080, 1920, True, 720, 1280, 81, 5))
        self.assertEqual(target_fps, Fraction(30000, 1001))
        self.assertEqual(aigc_cleaner._format_fps(target_fps), "30000/1001")

    def test_module_version_satisfaction_checks_minimum_version(self) -> None:
        with (
            mock.patch.object(aigc_cleaner.importlib.util, "find_spec", return_value=object()),
            mock.patch.object(aigc_cleaner.importlib.metadata, "version", return_value="0.31.0"),
        ):
            self.assertFalse(aigc_cleaner._is_module_satisfied("diffusers", "diffusers>=0.38.0"))

        with (
            mock.patch.object(aigc_cleaner.importlib.util, "find_spec", return_value=object()),
            mock.patch.object(aigc_cleaner.importlib.metadata, "version", return_value="0.38.0.dev0"),
        ):
            self.assertTrue(aigc_cleaner._is_module_satisfied("diffusers", "diffusers>=0.38.0"))

        with (
            mock.patch.object(aigc_cleaner.importlib.util, "find_spec", return_value=object()),
            mock.patch.object(
                aigc_cleaner.importlib.metadata,
                "version",
                side_effect=importlib.metadata.PackageNotFoundError("diffusers"),
            ),
        ):
            self.assertFalse(aigc_cleaner._is_module_satisfied("diffusers", "diffusers>=0.38.0"))

    def test_download_wan_model_uses_local_cache_before_hub_api(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = Path(tmp)
            (snapshot / "model_index.json").write_text("{}", encoding="utf-8")
            for sub in ("scheduler", "transformer", "vae"):
                (snapshot / sub).mkdir()
                (snapshot / sub / "config.json").write_text("{}", encoding="utf-8")

            fake_hf = types.SimpleNamespace(
                HfApi=mock.Mock(side_effect=AssertionError("HfApi should not be called on cache hit")),
                hf_hub_download=mock.Mock(),
                snapshot_download=mock.Mock(return_value=str(snapshot)),
            )
            with mock.patch.dict(sys.modules, {"huggingface_hub": fake_hf}):
                resolved = aigc_cleaner.download_wan_model(include_text_encoder=False)

            self.assertEqual(resolved, snapshot)
            fake_hf.snapshot_download.assert_called_once()
            _, kwargs = fake_hf.snapshot_download.call_args
            self.assertTrue(kwargs["local_files_only"])

    def test_configure_attention_backend_prefers_sage_and_falls_back(self) -> None:
        transformer = mock.Mock()
        pipe = types.SimpleNamespace(transformer=transformer)
        with mock.patch.object(
            aigc_cleaner.importlib.util,
            "find_spec",
            side_effect=lambda name: object() if name == "sageattention" else None,
        ):
            self.assertEqual(aigc_cleaner._configure_attention_backend(pipe), "sage")
        transformer.set_attention_backend.assert_called_once_with("sage")

        failing_transformer = mock.Mock()
        failing_transformer.set_attention_backend.side_effect = RuntimeError("unsupported")
        failing_pipe = types.SimpleNamespace(transformer=failing_transformer)
        with mock.patch.object(
            aigc_cleaner.importlib.util,
            "find_spec",
            side_effect=lambda name: object() if name in ("sageattention", "flash_attn") else None,
        ):
            self.assertEqual(aigc_cleaner._configure_attention_backend(failing_pipe), "sdpa")

    def test_select_video_encoder_caches_ffmpeg_probe(self) -> None:
        aigc_cleaner._select_video_encoder.cache_clear()
        try:
            with mock.patch.object(
                aigc_cleaner.subprocess,
                "run",
                return_value=mock.Mock(returncode=0),
            ) as run_mock:
                first = aigc_cleaner._select_video_encoder()
                second = aigc_cleaner._select_video_encoder()
            self.assertEqual(first, second)
            self.assertIn("h264_nvenc", first)
            run_mock.assert_called_once()
        finally:
            aigc_cleaner._select_video_encoder.cache_clear()

    def test_ensure_sageattention_uses_existing_verified_package(self) -> None:
        with (
            mock.patch.object(aigc_cleaner.importlib.util, "find_spec", return_value=object()),
            mock.patch.object(aigc_cleaner, "_sageattention_kernel_ready", return_value=True) as kernel_mock,
            mock.patch.object(aigc_cleaner, "_probe_sage_environment") as probe_mock,
        ):
            self.assertTrue(aigc_cleaner.ensure_sageattention_best_effort())
        kernel_mock.assert_called_once_with()
        probe_mock.assert_not_called()

    def test_ensure_sageattention_installs_verified_wheel_when_missing(self) -> None:
        wheel_bytes = b"fake-sage-wheel-payload"
        wheel_sha = hashlib.sha256(wheel_bytes).hexdigest()
        filename = "sageattention-2.2.0+cu124.torch2.5.1.sm89-cp312-cp312-linux_x86_64.whl"
        fake_response = mock.MagicMock()
        fake_response.__enter__.return_value = fake_response
        fake_response.read.return_value = wheel_bytes

        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.dict("os.environ", {"XDG_CACHE_HOME": tmp}),
                mock.patch.object(aigc_cleaner.importlib.util, "find_spec", return_value=None),
                mock.patch.object(
                    aigc_cleaner,
                    "_probe_sage_environment",
                    return_value={
                        "python": "cp312",
                        "implementation": "CPython",
                        "platform": "linux",
                        "machine": "x86_64",
                        "torch": "2.5.1",
                        "cuda": "12.4",
                        "sm": "89",
                    },
                ),
                mock.patch.object(
                    aigc_cleaner,
                    "_find_sage_wheel",
                    return_value=(f"https://github.com/pixeloven/SageAttention-Wheels/releases/download/v2.2.0/{filename}", wheel_sha),
                ),
                mock.patch.object(aigc_cleaner, "urlopen", return_value=fake_response),
                mock.patch.object(aigc_cleaner, "_install_local_wheel") as install_mock,
                mock.patch.object(aigc_cleaner, "_sageattention_kernel_ready", side_effect=[True, True]),
                mock.patch.object(aigc_cleaner, "_emit_progress") as progress_mock,
            ):
                self.assertTrue(aigc_cleaner.ensure_sageattention_best_effort())

        self.assertEqual(install_mock.call_count, 2)
        progress_mock.assert_called_once_with(4, "Cài & kiểm tra SageAttention")

    def test_ensure_sageattention_falls_back_and_caches_miss(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.dict("os.environ", {"XDG_CACHE_HOME": tmp}),
                mock.patch.object(aigc_cleaner.importlib.util, "find_spec", return_value=None),
                mock.patch.object(
                    aigc_cleaner,
                    "_probe_sage_environment",
                    return_value={
                        "python": "cp312",
                        "implementation": "CPython",
                        "platform": "linux",
                        "machine": "x86_64",
                        "torch": "2.9.0",
                        "cuda": "12.8",
                        "sm": "120",
                    },
                ),
                mock.patch.object(aigc_cleaner, "_find_sage_wheel", side_effect=RuntimeError("no wheel")) as find_mock,
            ):
                self.assertFalse(aigc_cleaner.ensure_sageattention_best_effort())
                self.assertFalse(aigc_cleaner.ensure_sageattention_best_effort())

            find_mock.assert_called_once()

    def test_format_duration_and_chunk_total_eta_estimates(self) -> None:
        self.assertEqual(aigc_cleaner._format_duration(42.4), "42s")
        self.assertEqual(aigc_cleaner._format_duration(195), "3m15s")
        self.assertEqual(aigc_cleaner._format_duration(3720), "1h02m")

        # Chunk 1, step 1/3 done in 20s across 3 total chunks -> estimates both chunk and all chunks
        c_rem, c_total, all_rem = aigc_cleaner._estimate_chunk_and_total_eta(
            chunk_elapsed=20.0,
            done=1,
            total=3,
            first_step_elapsed=20.0,
            last_step_elapsed=20.0,
            chunk_durations=[],
            chunks_done=0,
            effective_total=3,
        )
        self.assertIsNotNone(c_rem)
        self.assertIsNotNone(c_total)
        self.assertIsNotNone(all_rem)
        self.assertAlmostEqual(c_total, 69.0, places=2)
        self.assertAlmostEqual(c_rem, 49.0, places=2)
        self.assertAlmostEqual(all_rem, 49.0 + 2 * 69.0, places=2)

        # Chunk 2 with history (chunk 1 took 60s), currently 15s into chunk 2 of 3
        c_rem2, c_total2, all_rem2 = aigc_cleaner._estimate_chunk_and_total_eta(
            chunk_elapsed=15.0,
            done=0,
            total=3,
            first_step_elapsed=None,
            last_step_elapsed=None,
            chunk_durations=[60.0],
            chunks_done=1,
            effective_total=3,
        )
        self.assertEqual((c_rem2, c_total2, all_rem2), (45.0, 60.0, 105.0))

    def test_defaults_to_optimized_wan_8_steps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "outputs"
            out_dir.mkdir()
            video = out_dir / "clip.mp4"
            video.write_bytes(b"mp4")

            fake_pipe = object()
            fake_embeds = object()
            with (
                mock.patch.object(sys, "argv", ["aigc_cleaner.py", "--output-dir", str(out_dir)]),
                mock.patch.object(aigc_cleaner, "ensure_wan_dependencies") as dep_mock,
                mock.patch.object(
                    aigc_cleaner,
                    "estimate_video_chunks",
                    return_value=(1080, 1920, Fraction(30, 1), True, 720, 1280, 193, 4),
                ),
                mock.patch.object(aigc_cleaner, "load_wan_pipeline", return_value=(fake_pipe, fake_embeds)) as load_mock,
                mock.patch.object(aigc_cleaner, "clean_video_wan") as clean_mock,
            ):
                exit_code = aigc_cleaner.main()

            self.assertEqual(exit_code, 0)
            dep_mock.assert_called_once()
            load_mock.assert_called_once_with(vae_bf16=True)
            clean_mock.assert_called_once()
            _, kwargs = clean_mock.call_args
            self.assertEqual(kwargs["wan_steps"], 10)
            self.assertEqual(kwargs["max_side"], 1280)
            self.assertEqual(kwargs["strength"], 0.45)
            self.assertIsInstance(kwargs["seed"], int)
            self.assertEqual(kwargs["progress_state"]["total_chunks"], 4)

    def test_video_hardening_and_audio_scrub_filters(self) -> None:
        vf = aigc_cleaner._build_video_hardening_filter(1072, 1920)
        self.assertIn("crop=iw-4:ih-4:2:2", vf)
        self.assertIn("scale=1072:1920:flags=lanczos,setsar=1", vf)
        self.assertIn("noise=alls=2:allf=t+u", vf)

        af_from_44 = aigc_cleaner._build_audio_scrub_args(44100)
        self.assertIn("adelay=7:all=1,highpass=f=30,lowpass=f=17500,aresample=48000", af_from_44)
        self.assertIn("aac", af_from_44)
        af_from_48 = aigc_cleaner._build_audio_scrub_args(48000)
        self.assertIn("aresample=44100", " ".join(af_from_48))

    def test_synthid_reinstalls_pinned_075_when_076_present(self) -> None:
        calls = []

        def fake_run(cmd, **_kwargs):
            calls.append(cmd)
            if len(cmd) >= 2 and cmd[1] == "--version":
                return mock.Mock(returncode=0, stdout="remove-ai-watermarks, version 0.76.0\n")
            return mock.Mock(returncode=0, stdout="")

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "outputs"
            out_dir.mkdir()
            video = Path(tmp) / "clip.mp4"
            video.write_bytes(b"mp4")

            with (
                mock.patch.object(
                    sys,
                    "argv",
                    ["aigc_cleaner.py", "--output-dir", str(out_dir), "--profile", "synthid", "--inputs", str(video)],
                ),
                mock.patch.object(aigc_cleaner.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}"),
                mock.patch.object(aigc_cleaner, "probe_video", return_value=(1080, 1920, Fraction(30, 1), True)),
                mock.patch.object(aigc_cleaner, "_select_video_encoder", return_value=("-c:v", "libx264")),
                mock.patch.object(aigc_cleaner.subprocess, "run", side_effect=fake_run),
            ):
                exit_code = aigc_cleaner.main()

            self.assertEqual(exit_code, 0)
            install_cmds = [cmd for cmd in calls if cmd[:3] == ["uv", "tool", "install"]]
            self.assertEqual(len(install_cmds), 1)
            self.assertIn("remove-ai-watermarks[video,diffusion]==0.75.0", install_cmds[0])
            run_cmds = [cmd for cmd in calls if "video" in cmd and "invisible" in cmd]
            self.assertEqual(len(run_cmds), 1)
            self.assertIn("--long-side", run_cmds[0])
            scrub_cmds = [cmd for cmd in calls if cmd and cmd[0] == "ffmpeg" and "-af" in cmd]
            self.assertEqual(len(scrub_cmds), 1)
            self.assertIn("-map_metadata", scrub_cmds[0])


if __name__ == "__main__":
    unittest.main()
