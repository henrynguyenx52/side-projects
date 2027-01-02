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

        targeted = FF.build_facefusion_command(
            "/venv/bin/python",
            "/workspace/facefusion",
            source_paths=["/tmp/face_b.png"],
            target_path="/tmp/in.mp4",
            output_path="/tmp/out.mp4",
            execution_providers=["cuda", "cpu"],
            face_selector_mode="reference",
            face_selector_order="left-right",
            reference_frame_number=48,
            reference_face_position=1,
            reference_face_distance=0.43,
        )
        self.assertEqual(targeted[targeted.index("--face-selector-mode") + 1], "reference")
        self.assertEqual(targeted[targeted.index("--face-selector-order") + 1], "left-right")
        self.assertEqual(targeted[targeted.index("--reference-frame-number") + 1], "48")
        self.assertEqual(targeted[targeted.index("--reference-face-position") + 1], "1")
        # 0.43 snaps cleanly to FaceFusion's valid 0.05 CLI increment (0.45).
        self.assertEqual(targeted[targeted.index("--reference-face-distance") + 1], "0.45")
        self.assertEqual(targeted[targeted.index("--face-detector-model") + 1], "many")
        self.assertEqual(targeted[targeted.index("--face-detector-score") + 1], "0.25")
        self.assertEqual(targeted[targeted.index("--face-tracker-score") + 1], "0.20")
        self.assertEqual(targeted[targeted.index("--target-frame-amount") + 1], "4")

    def test_extreme_side_profile_character_is_skipped_by_default_and_toggleable(self):
        emb_a = [1.0, 0.0, 0.0]
        emb_b = [0.0, 1.0, 0.0]
        source_records = [
            {"path": "/tmp/a.png", "name": "a.png", "embedding": emb_a, "score": 0.96, "area": 40000},
            {"path": "/tmp/b.png", "name": "b.png", "embedding": emb_b, "score": 0.95, "area": 39000},
        ]
        observations = [
            # Character A has frontal/3-4 frames (yaw ~ 0.30).
            {"frame_number": 53, "face_position": 0, "embedding": emb_a, "score": 0.96, "area": 25000, "yaw_ratio": 0.30},
            # Character B only appears in ~85 deg extreme side profile (yaw ~ 1.35).
            {"frame_number": 7, "face_position": 1, "embedding": emb_b, "score": 0.85, "area": 14000, "yaw_ratio": 1.35},
            {"frame_number": 14, "face_position": 1, "embedding": emb_b, "score": 0.84, "area": 14000, "yaw_ratio": 1.42},
        ]
        plan_safe = FF.plan_identity_passes(source_records, observations, skip_extreme_profile=True)
        self.assertEqual([p["label"] for p in plan_safe["passes"]], ["a.png"])
        self.assertEqual([s["label"] for s in plan_safe["skipped_extreme_profile"]], ["b.png"])

        plan_force = FF.plan_identity_passes(source_records, observations, skip_extreme_profile=False)
        self.assertEqual([p["label"] for p in plan_force["passes"]], ["a.png", "b.png"])
        self.assertEqual(plan_force["skipped_extreme_profile"], [])

    def test_solve_optimal_assignment_finds_global_optimum(self):
        # Greedy picks (0,0)=0.30 then (1,1)=0.90 (total 1.20),
        # while optimal Hungarian picks (0,1)=0.35 + (1,0)=0.35 (total 0.70).
        pairs = FF.solve_optimal_assignment([
            [0.30, 0.35],
            [0.35, 0.90],
        ])
        self.assertEqual(pairs, [(0, 1), (1, 0)])

    def test_plan_identity_passes_maps_multiple_characters_and_skips_non_face_images(self):
        emb_a = [1.0, 0.0, 0.0, 0.0]
        emb_a_side = [0.95, 0.31, 0.0, 0.0]  # cosine dist ~ 0.05 -> same person as A
        emb_b = [0.0, 0.0, 1.0, 0.0]
        source_records = [
            {"path": "/tmp/char_a.png", "name": "char_a.png", "embedding": emb_a, "score": 0.95, "area": 40000},
            {"path": "/tmp/bg.png", "name": "bg.png", "embedding": None, "score": 0.0, "area": 0},
            {"path": "/tmp/char_b.png", "name": "char_b.png", "embedding": emb_b, "score": 0.92, "area": 38000},
            {"path": "/tmp/char_a_side.png", "name": "char_a_side.png", "embedding": emb_a_side, "score": 0.90, "area": 36000},
        ]
        # In the video, person B is on the left (pos 0) and person A is on the right (pos 1).
        observations = [
            {"frame_number": 0, "face_position": 0, "embedding": [0.1, 0.0, 0.99, 0.0], "score": 0.85, "area": 9000},
            {"frame_number": 0, "face_position": 1, "embedding": [0.97, 0.24, 0.0, 0.0], "score": 0.80, "area": 8500},
            {"frame_number": 24, "face_position": 0, "embedding": [0.05, 0.0, 0.998, 0.0], "score": 0.96, "area": 14000},
            {"frame_number": 24, "face_position": 1, "embedding": [0.99, 0.14, 0.0, 0.0], "score": 0.95, "area": 13500},
        ]

        plan = FF.plan_identity_passes(
            source_records,
            observations,
            identity_mode="auto",
            match_threshold=0.72,
            base_reference_distance=0.55,
        )
        self.assertEqual(len(plan["skipped_no_face"]), 1)
        self.assertEqual(plan["skipped_no_face"][0]["name"], "bg.png")
        self.assertEqual(plan["source_identities_detected"], 2)
        self.assertEqual(plan["video_clusters_detected"], 2)
        self.assertEqual(len(plan["passes"]), 2)

        pass_a = next(p for p in plan["passes"] if "char_a.png" in p["source_names"])
        pass_b = next(p for p in plan["passes"] if "char_b.png" in p["source_names"])
        # Auto mode groups char_a + char_a_side together and targets pos 1 on the clearest frame (24).
        self.assertEqual(pass_a["source_names"], ["char_a.png", "char_a_side.png"])
        self.assertEqual(pass_a["reference_frame_number"], 24)
        self.assertEqual(pass_a["reference_face_position"], 1)
        # Person B targets pos 0 on frame 24.
        self.assertEqual(pass_b["source_names"], ["char_b.png"])
        self.assertEqual(pass_b["reference_frame_number"], 24)
        self.assertEqual(pass_b["reference_face_position"], 0)
        # Clusters A and B are nearly orthogonal (cosine_dist ~ 1.0 -> FaceFusion scaled dist ~ 0.50 -> 82% cap = 0.40).
        self.assertEqual(pass_a["reference_face_distance"], 0.4)
        self.assertEqual(pass_b["reference_face_distance"], 0.4)

        # Verify scanner helper syntax compiles cleanly and supports FaceFusion 3.5+ face_creator.
        compile(FF._SCAN_FACES_HELPER_CODE, "scan_faces.py", "exec")
        self.assertIn("face_creator", FF._SCAN_FACES_HELPER_CODE)

        # In strict multi mode, char_a and char_a_side are NOT merged.
        multi_plan = FF.plan_identity_passes(source_records, observations, identity_mode="multi")
        self.assertEqual(multi_plan["source_identities_detected"], 3)
        self.assertEqual(len(multi_plan["passes"]), 2)
        self.assertEqual(len(multi_plan["unmatched_sources"]), 1)

    def test_side_profile_subcluster_does_not_crush_reference_face_distance(self):
        # Regression test for real job 31-12-2026-17-43:
        # Person A has front frames (cluster 0) and a side-profile subcluster ~0.51 away from cluster 0
        # (and ~0.52 from Person A's portrait), while Person B is ~0.87 away.
        # Person A's side-profile subcluster must merge or NOT crush reference_face_distance down to 0.20.
        emb_a = [1.0, 0.0, 0.0, 0.0]
        emb_a_profile = [0.49, 0.8717, 0.0, 0.0]  # cosine distance to emb_a = 0.51
        emb_b = [0.13, 0.0, 0.9915, 0.0]          # cosine distance to emb_a = 0.87
        source_records = [
            {"path": "/tmp/a.png", "name": "a.png", "embedding": emb_a, "score": 0.95, "area": 40000},
            {"path": "/tmp/b.png", "name": "b.png", "embedding": emb_b, "score": 0.95, "area": 40000},
        ]
        observations = [
            {"frame_number": 53, "face_position": 0, "embedding": emb_a, "score": 0.96, "area": 25000},
            {"frame_number": 120, "face_position": 0, "embedding": emb_a_profile, "score": 0.80, "area": 12000},
            {"frame_number": 7, "face_position": 1, "embedding": emb_b, "score": 0.90, "area": 14000},
        ]
        plan = FF.plan_identity_passes(
            source_records,
            observations,
            identity_mode="auto",
            base_reference_distance=0.40,
        )
        self.assertEqual(plan["video_clusters_detected"], 2)
        pass_a = next(p for p in plan["passes"] if p["label"] == "a.png")
        pass_b = next(p for p in plan["passes"] if p["label"] == "b.png")
        # Both should retain 0.35 (from 0.87 / 2 * 0.82 = 0.356 -> 0.35), never crushed to 0.20.
        self.assertGreaterEqual(pass_a["reference_face_distance"], 0.35)
        self.assertGreaterEqual(pass_b["reference_face_distance"], 0.35)

        # Even if a more extreme profile splits into a 3rd cluster at dist ~0.61 from emb_a (< 0.65),
        # it must still NOT crush Person A's reference_face_distance down to 0.20.
        emb_a_extreme = [0.39, 0.9208, 0.0, 0.0]  # cosine distance to emb_a = 0.61
        observations_split = [
            {"frame_number": 53, "face_position": 0, "embedding": emb_a, "score": 0.96, "area": 25000},
            {"frame_number": 120, "face_position": 0, "embedding": emb_a_extreme, "score": 0.80, "area": 12000},
            {"frame_number": 7, "face_position": 1, "embedding": emb_b, "score": 0.90, "area": 14000},
        ]
        plan_split = FF.plan_identity_passes(
            source_records,
            observations_split,
            identity_mode="auto",
            base_reference_distance=0.40,
        )
        self.assertEqual(plan_split["video_clusters_detected"], 3)
        pass_a_split = next(p for p in plan_split["passes"] if p["label"] == "a.png")
        self.assertGreaterEqual(pass_a_split["reference_face_distance"], 0.35)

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
                    "--identity-mode",
                    "single",
                    "--output-dir",
                    str(out_dir),
                ])

            self.assertEqual(report["method"], "facefusion_hyperswap")
            self.assertEqual(report["identity_mode"], "single")
            self.assertEqual(report["outputs"], ["clip_hyperswap256.mp4"])
            self.assertTrue((out_dir / "clip_hyperswap256.mp4").is_file())
            saved = json.loads((out_dir / "run-report.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["outputs"], ["clip_hyperswap256.mp4"])
            self.assertEqual(saved["execution_providers"], ["cuda", "cpu"])

    def test_main_multi_person_runs_sequential_passes_with_reference_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ff_dir = root / "facefusion"
            ff_dir.mkdir()
            img_a = root / "char_a.png"
            img_b = root / "char_b.png"
            img_bg = root / "bg.png"
            for p in (img_a, img_b, img_bg):
                p.write_bytes(b"png")
            in_vid = root / "scene.mp4"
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
                "width": 1344,
                "height": 768,
                "fps": 24.0,
                "fps_raw": "24/1",
                "frame_count": 240,
                "duration_seconds": 10.0,
                "has_audio": True,
            }
            fake_scan = {
                "total_frames": 240,
                "sampled_frames": 30,
                "source_records": [
                    {"path": str(img_a.resolve()), "name": img_a.name, "embedding": [1.0, 0.0, 0.0], "score": 0.96, "area": 40000},
                    {"path": str(img_b.resolve()), "name": img_b.name, "embedding": [0.0, 1.0, 0.0], "score": 0.95, "area": 39000},
                    {"path": str(img_bg.resolve()), "name": img_bg.name, "embedding": None, "score": 0.0, "area": 0},
                ],
                "observations": [
                    {"frame_number": 12, "face_position": 0, "embedding": [0.05, 0.998, 0.0], "score": 0.95, "area": 12000},
                    {"frame_number": 12, "face_position": 1, "embedding": [0.998, 0.05, 0.0], "score": 0.96, "area": 12500},
                ],
            }
            recorded_cmds = []

            def fake_run_item(cmd, _cwd, _env, _idx, _total, _label):
                recorded_cmds.append(list(cmd))
                out_path = Path(cmd[cmd.index("--output-path") + 1])
                out_path.write_bytes(f"pass-{len(recorded_cmds)}".encode("utf-8"))

            with patch.object(FF, "ensure_facefusion_env", return_value=fake_runtime), patch.object(
                FF, "probe_video_metrics", return_value=metrics
            ), patch.object(FF, "scan_video_and_sources", return_value=fake_scan), patch.object(
                FF, "run_facefusion_item", side_effect=fake_run_item
            ):
                report = FF.main([
                    "--facefusion-dir",
                    str(ff_dir),
                    "--inputs",
                    str(in_vid),
                    "--source-paths",
                    str(img_a),
                    str(img_b),
                    str(img_bg),
                    "--identity-mode",
                    "auto",
                    "--output-dir",
                    str(out_dir),
                ])

            self.assertEqual(len(recorded_cmds), 2)
            # Pass 1 reads original video and swaps Character A (pos 1 on frame 12).
            cmd1, cmd2 = recorded_cmds
            self.assertEqual(cmd1[cmd1.index("--target-path") + 1], str(in_vid.resolve()))
            self.assertEqual(cmd1[cmd1.index("--source-paths") + 1], str(img_a.resolve()))
            self.assertEqual(cmd1[cmd1.index("--face-selector-mode") + 1], "reference")
            self.assertEqual(cmd1[cmd1.index("--face-selector-order") + 1], "left-right")
            self.assertEqual(cmd1[cmd1.index("--reference-frame-number") + 1], "12")
            self.assertEqual(cmd1[cmd1.index("--reference-face-position") + 1], "1")
            # Pass 2 chains from Pass 1's output and swaps Character B (pos 0 on frame 12).
            self.assertEqual(cmd2[cmd2.index("--target-path") + 1], cmd1[cmd1.index("--output-path") + 1])
            self.assertEqual(cmd2[cmd2.index("--source-paths") + 1], str(img_b.resolve()))
            self.assertEqual(cmd2[cmd2.index("--reference-frame-number") + 1], "12")
            self.assertEqual(cmd2[cmd2.index("--reference-face-position") + 1], "0")

            self.assertEqual(report["outputs"], ["scene_hyperswap256.mp4"])
            self.assertEqual((out_dir / "scene_hyperswap256.mp4").read_bytes(), b"pass-2")
            self.assertEqual(len(report["videos"][0]["passes"]), 2)
            self.assertEqual(len(report["videos"][0]["identity_matching"]["skipped_no_face"]), 1)

    def test_main_allow_unmatched_skips_cleanly_without_raising(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ff_dir = root / "facefusion"
            ff_dir.mkdir()
            img_bg = root / "bg.png"
            img_bg.write_bytes(b"png")
            in_vid = root / "scene.mp4"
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
                "width": 1344,
                "height": 768,
                "fps": 24.0,
                "fps_raw": "24/1",
                "frame_count": 120,
                "duration_seconds": 5.0,
                "has_audio": True,
            }
            fake_scan = {
                "total_frames": 120,
                "sampled_frames": 30,
                "source_records": [
                    {"path": str(img_bg.resolve()), "name": img_bg.name, "embedding": None, "score": 0.0, "area": 0},
                ],
                "observations": [],
            }
            with patch.object(FF, "ensure_facefusion_env", return_value=fake_runtime), patch.object(
                FF, "probe_video_metrics", return_value=metrics
            ), patch.object(FF, "scan_video_and_sources", return_value=fake_scan):
                report = FF.main([
                    "--facefusion-dir",
                    str(ff_dir),
                    "--inputs",
                    str(in_vid),
                    "--source-paths",
                    str(img_bg),
                    "--identity-mode",
                    "auto",
                    "--allow-unmatched",
                    "--output-dir",
                    str(out_dir),
                ])

            self.assertEqual(report["outputs"], [])
            self.assertTrue(report["videos"][0]["skipped"])

    def test_main_rejects_too_many_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vid = root / "v.mp4"
            vid.write_bytes(b"v")
            imgs = []
            for i in range(10):
                p = root / f"f{i}.png"
                p.write_bytes(b"p")
                imgs.append(str(p))
            with self.assertRaises(ValueError):
                FF.main(["--inputs", str(vid), "--source-paths", *imgs, "--output-dir", str(root / "out")])


if __name__ == "__main__":
    unittest.main()
