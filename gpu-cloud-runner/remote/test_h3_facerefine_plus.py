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


H3FR = load_module("h3_facerefine_plus_pipeline", "h3_facerefine_plus_pipeline.py")


SAMPLE_OBJECT_INFO = {
    "H3FaceTrackCrop": {
        "display_name": "H3 Face Track + Crop",
        "output": ["IMAGE", "H3FACEXFORM", "IMAGE", "STRING", "INT", "INT", "INT"],
        "output_name": ["crops", "transform", "preview", "report", "w", "h", "K"],
        "input": {
            "required": {
                "images": ["IMAGE"],
                "detector": [["face_yolov8n.pt", "face_yolov8m.pt"]],
                "canvas_width": ["INT", {"default": 768}],
                "canvas_height": ["INT", {"default": 768}],
                "crop_factor": ["FLOAT", {"default": 2.5}],
                "confidence": ["FLOAT", {"default": 0.35}],
            },
            "optional": {},
        },
    },
    "H3InjectVideoLatent": {
        "display_name": "H3 Inject Video Latent (img2img)",
        "output": ["LATENT", "STRING"],
        "output_name": ["latent", "report"],
        "input": {
            "required": {
                "av_latent": ["LATENT"],
                "images": ["IMAGE"],
                "vae": ["VAE"],
            },
            "optional": {},
        },
    },
    "H3FaceMaskToLatent": {
        "display_name": "H3 Face Mask To Latent",
        "output": ["LATENT", "MASK", "MASK", "STRING"],
        "output_name": ["latent", "latent_mask", "clean_masks", "report"],
        "input": {
            "required": {
                "latent": ["LATENT"],
                "masks": ["MASK"],
                "grow_spatial": ["INT", {"default": 8}],
                "grow_temporal": ["INT", {"default": 2}],
            },
            "optional": {},
        },
    },
    "H3FaceStitchPlus": {
        "display_name": "H3 Face Stitch Plus",
        "output": ["IMAGE", "STRING"],
        "output_name": ["images", "report"],
        "input": {
            "required": {
                "base_images": ["IMAGE"],
                "refined_crops": ["IMAGE"],
                "transform": ["H3FACEXFORM"],
                "tone_mode": [["none", "freq_sep", "lab"]],
                "lowpass_face_frac": ["FLOAT", {"default": 0.15}],
                "detail_gain": ["FLOAT", {"default": 1.0}],
            },
            "optional": {
                "masks": ["MASK"],
            },
        },
    },
    "H3FaceFlowLock": {
        "display_name": "H3 Face Flow Lock",
        "output": ["IMAGE", "STRING"],
        "output_name": ["images", "report"],
        "input": {
            "required": {
                "base_images": ["IMAGE"],
                "refined_images": ["IMAGE"],
                "sigma_frac": ["FLOAT", {"default": 0.0067}],
                "threshold": ["FLOAT", {"default": 4.0}],
            },
            "optional": {},
        },
    },
    "H3FaceToneMatch": {
        "display_name": "H3 Face Tone Match",
        "output": ["IMAGE", "STRING"],
        "output_name": ["images", "report"],
        "input": {
            "required": {
                "source_images": ["IMAGE"],
                "processed_images": ["IMAGE"],
                "source_offset": ["INT", {"default": 0}],
            },
            "optional": {},
        },
    },
    "SAM3_VideoTrack": {
        "display_name": "Run SAM3 Video Track",
        "output": ["SAM3_TRACK_DATA"],
        "output_name": ["track_data"],
        "input": {
            "required": {
                "images": ["IMAGE"],
                "model": ["MODEL"],
                "detection_threshold": ["FLOAT", {"default": 0.5}],
                "max_objects": ["INT", {"default": 4}],
                "detect_interval": ["INT", {"default": 1}],
            },
            "optional": {
                "conditioning": ["CONDITIONING"],
            },
        },
    },
    "SAM3_TrackToMask": {
        "display_name": "SAM3 Track To Mask",
        "output": ["MASK"],
        "output_name": ["mask"],
        "input": {
            "required": {
                "track_data": ["SAM3_TRACK_DATA"],
            },
            "optional": {},
        },
    },
    "DifferentialDiffusion": {
        "display_name": "Differential Diffusion",
        "output": ["MODEL"],
        "output_name": ["MODEL"],
        "input": {
            "required": {
                "model": ["MODEL"],
            },
            "optional": {
                "strength": ["FLOAT", {"default": 1.0}],
            },
        },
    },
    "VOSR2ModelLoader": {
        "display_name": "VOSR2 Model Loader",
        "output": ["VOSR2_MODEL"],
        "output_name": ["model"],
        "input": {
            "required": {
                "model": [["VOSR2"]],
                "dtype": [["default", "bf16", "fp16"]],
            },
            "optional": {},
        },
    },
    "VOSR2Upscale": {
        "display_name": "VOSR2 Upscale",
        "output": ["IMAGE"],
        "output_name": ["IMAGE"],
        "input": {
            "required": {
                "model": ["VOSR2_MODEL"],
                "image": ["IMAGE"],
                "upscale": ["INT", {"default": 2}],
                "seed": ["INT", {"default": 0}],
                "color_alignment": [["wavelet", "adain", "none"]],
                "tile_size": ["INT", {"default": 512}],
                "tile_overlap": ["INT", {"default": 32}],
                "vae_tile_size": ["INT", {"default": 1024}],
                "vae_tile_overlap": ["INT", {"default": 32}],
            },
            "optional": {},
        },
    },
}


class H3FaceRefinePlusPipelineTest(unittest.TestCase):
    def test_model_specs_for_v1_and_v2(self):
        v1 = H3FR.build_facerefine_plus_model_specs(precision="int8", turbo_steps=4, mode="v1")
        self.assertIn("minimax_h3_ref2va_pruned_int8_convrot.safetensors", v1)
        self.assertIn("minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors", v1)
        self.assertIn("face_yolov8n.pt", v1)
        self.assertIn("face_yolov8m.pt", v1)
        self.assertNotIn("sam3.1_multiplex_fp16.safetensors", v1)

        v2 = H3FR.build_facerefine_plus_model_specs(precision="int8", turbo_steps=8, mode="v2_face")
        self.assertIn("minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors", v2)
        self.assertEqual(v2["sam3.1_multiplex_fp16.safetensors"][0], "checkpoints")

    def test_build_v1_api_prompt_wires_3_refs_flow_lock_stitch_plus_and_tone_match(self):
        graph = H3FR.build_facerefine_plus_api_prompt(
            object_info=SAMPLE_OBJECT_INFO,
            video_name="clip.mp4",
            output_prefix="gpu-cloud-runner/job-1/h3fr_item_01/clip_h3fr_v1",
            precision="int8",
            turbo_steps=4,
            mode="v1",
            identity_ref_names=["front.png", "side_l.png", "side_r.png"],
            denoise=0.35,
            canvas_size=512,
            seed=99,
            has_audio=True,
        )
        self.assertNotIn("50", graph)
        self.assertEqual(graph["6"]["class_type"], "MiniMaxH3SigmaShift")
        self.assertEqual(graph["30"]["class_type"], "H3FaceTrackCrop")
        self.assertEqual(graph["30"]["inputs"]["detector"], "face_yolov8m.pt")
        self.assertEqual(graph["30"]["inputs"]["canvas_width"], 512)
        self.assertEqual(graph["30"]["inputs"]["canvas_height"], 512)
        self.assertEqual(graph["35"]["class_type"], "MiniMaxH3ReferenceToVideo")
        self.assertEqual(graph["35"]["inputs"]["ref_images.ref_image_0"], ["20", 0])
        self.assertEqual(graph["35"]["inputs"]["ref_images.ref_image_1"], ["21", 0])
        self.assertEqual(graph["35"]["inputs"]["ref_images.ref_image_2"], ["22", 0])
        self.assertEqual(graph["35"]["inputs"]["width"], ["30", 4])
        self.assertEqual(graph["35"]["inputs"]["height"], ["30", 5])
        self.assertEqual(graph["35"]["inputs"]["length"], ["30", 6])
        self.assertEqual(graph["61"]["inputs"]["model"], ["6", 0])
        self.assertEqual(graph["63"]["inputs"]["model"], ["6", 0])
        self.assertEqual(graph["36"]["class_type"], "H3InjectVideoLatent")
        self.assertEqual(graph["63"]["inputs"]["denoise"], 0.35)
        self.assertEqual(graph["64"]["inputs"]["latent_image"], ["36", 0])
        self.assertEqual(graph["70"]["class_type"], "H3FaceStitchPlus")
        self.assertEqual(graph["70"]["inputs"]["tone_mode"], "freq_sep")
        self.assertEqual(graph["71"]["class_type"], "H3FaceFlowLock")
        self.assertEqual(graph["72"]["class_type"], "H3FaceToneMatch")
        self.assertEqual(graph["80"]["inputs"]["images"], ["72", 0])
        self.assertEqual(graph["80"]["inputs"]["audio"], ["11", 1])

    def test_build_v2_api_prompt_wires_sam3_mask_to_latent_and_clean_masks(self):
        graph = H3FR.build_facerefine_plus_api_prompt(
            object_info=SAMPLE_OBJECT_INFO,
            video_name="clip.mp4",
            output_prefix="gpu-cloud-runner/job-2/h3fr_item_01/clip_h3fr_v2_face_hair",
            precision="int8",
            turbo_steps=8,
            mode="v2_face_hair",
            identity_ref_names=["sheet.png"],
            denoise=0.50,
            canvas_size=512,
            flow_lock=False,
            tone_match=True,
            has_audio=False,
        )
        self.assertEqual(graph["50"]["class_type"], "CheckpointLoaderSimple")
        self.assertEqual(graph["50"]["inputs"]["ckpt_name"], "sam3.1_multiplex_fp16.safetensors")
        self.assertEqual(graph["51"]["inputs"]["text"], "face and hair")
        self.assertEqual(graph["52"]["class_type"], "SAM3_VideoTrack")
        self.assertEqual(graph["53"]["class_type"], "SAM3_TrackToMask")
        self.assertEqual(graph["54"]["class_type"], "H3FaceMaskToLatent")
        self.assertEqual(graph["62"]["inputs"]["sampler_name"], "res_multistep")
        self.assertEqual(graph["63"]["inputs"]["denoise"], 0.50)
        self.assertEqual(graph["64"]["inputs"]["latent_image"], ["54", 0])
        self.assertEqual(graph["70"]["inputs"]["masks"], ["54", 2])
        self.assertNotIn("71", graph)
        self.assertEqual(graph["72"]["inputs"]["processed_images"], ["70", 0])
        self.assertNotIn("audio", graph["80"]["inputs"])
        self.assertNotIn("55", graph)
        self.assertNotIn("66", graph)
        self.assertNotIn("67", graph)
        self.assertEqual(graph["61"]["inputs"]["model"], ["6", 0])
        self.assertEqual(graph["70"]["inputs"]["refined_crops"], ["65", 0])

    def test_build_v2_perfect_enhance_wires_differential_diffusion_and_vosr2(self):
        graph = H3FR.build_facerefine_plus_api_prompt(
            object_info=SAMPLE_OBJECT_INFO,
            video_name="clip.mp4",
            output_prefix="gpu-cloud-runner/job-3/h3fr_item_01/clip_h3fr_v2_face_v2enhance",
            precision="int8",
            turbo_steps=8,
            mode="v2_face",
            identity_ref_names=["headshot.png"],
            denoise=0.50,
            canvas_size=768,
            flow_lock=True,
            tone_match=True,
            v2_enhance=True,
            seed=1234,
            has_audio=True,
        )
        # Improvement 1: DifferentialDiffusion between MiniMaxH3SigmaShift (6) and BasicGuider (61)
        self.assertEqual(graph["55"]["class_type"], "DifferentialDiffusion")
        self.assertEqual(graph["55"]["inputs"]["model"], ["6", 0])
        self.assertEqual(graph["55"]["inputs"]["strength"], 1.0)
        self.assertEqual(graph["61"]["inputs"]["model"], ["55", 0])
        self.assertEqual(graph["63"]["inputs"]["model"], ["6", 0])

        # Improvement 2: VOSR2 (1x wavelet) between VAEDecode (65) and H3FaceStitchPlus (70)
        self.assertEqual(graph["66"]["class_type"], "VOSR2ModelLoader")
        self.assertEqual(graph["66"]["inputs"]["model"], "VOSR2")
        self.assertEqual(graph["66"]["inputs"]["dtype"], "default")
        self.assertEqual(graph["67"]["class_type"], "VOSR2Upscale")
        self.assertEqual(graph["67"]["inputs"]["model"], ["66", 0])
        self.assertEqual(graph["67"]["inputs"]["image"], ["65", 0])
        self.assertEqual(graph["67"]["inputs"]["upscale"], 1)
        self.assertEqual(graph["67"]["inputs"]["color_alignment"], "wavelet")
        self.assertEqual(graph["67"]["inputs"]["seed"], 1234)
        self.assertEqual(graph["70"]["inputs"]["refined_crops"], ["67", 0])
        self.assertEqual(graph["71"]["class_type"], "H3FaceFlowLock")
        self.assertEqual(graph["72"]["class_type"], "H3FaceToneMatch")

        # V2 Perfect Enhance must reject V1 mode clearly.
        with self.assertRaises(ValueError):
            H3FR.build_facerefine_plus_api_prompt(
                object_info=SAMPLE_OBJECT_INFO,
                video_name="clip.mp4",
                output_prefix="out/clip",
                mode="v1",
                v2_enhance=True,
            )

        parsed_off = H3FR.parse_args(["--inputs", "a.mp4", "--output-dir", "/tmp/out", "--mode", "v2_face"])
        self.assertFalse(parsed_off.v2_perfect_enhance)
        parsed_on = H3FR.parse_args(
            ["--inputs", "a.mp4", "--output-dir", "/tmp/out", "--mode", "v2_face", "--v2-perfect-enhance"]
        )
        self.assertTrue(parsed_on.v2_perfect_enhance)

    def test_patch_ultralytics_registration_and_mirror_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            comfyui = Path(tmp) / "ComfyUI"
            node_dir = comfyui / "custom_nodes" / "ComfyUI-H3-FaceRefine"
            node_dir.mkdir(parents=True)
            init_py = node_dir / "__init__.py"
            init_py.write_text('"""H3 FaceRefine."""\nfrom .nodes import NODE_CLASS_MAPPINGS\n', encoding="utf-8")

            self.assertTrue(H3FR.patch_ultralytics_folder_registration(node_dir))
            patched = init_py.read_text(encoding="utf-8")
            self.assertIn(H3FR.ULTRALYTICS_PATCH_MARKER, patched)
            self.assertFalse(H3FR.patch_ultralytics_folder_registration(node_dir))

            fake_fp = type("FakeFP", (), {"models_dir": "/workspace/ComfyUI/models", "folder_names_and_paths": {}})()
            fake_nodes = type("FakeNodes", (), {"NODE_CLASS_MAPPINGS": {}})()
            with patch.dict(sys.modules, {"folder_paths": fake_fp}):
                ns = {"__name__": "test_pkg.__init__", "__package__": "test_pkg"}
                with patch.dict(sys.modules, {"test_pkg.nodes": fake_nodes}):
                    exec(compile(patched, str(init_py), "exec"), ns)
            self.assertIn("ultralytics_bbox", fake_fp.folder_names_and_paths)
            self.assertIn(".pt", fake_fp.folder_names_and_paths["ultralytics_bbox"][1])

            face_m = comfyui / "models" / "ultralytics" / "bbox" / H3FR.FACE_YOLO_M_NAME
            sam3 = comfyui / "models" / "checkpoints" / H3FR.SAM3_MODEL_NAME
            face_m.parent.mkdir(parents=True)
            sam3.parent.mkdir(parents=True)
            face_m.write_bytes(b"yolo")
            sam3.write_bytes(b"sam3")
            H3FR.mirror_detector_and_sam_links(comfyui)
            self.assertTrue((comfyui / "models" / "ultralytics_bbox" / H3FR.FACE_YOLO_M_NAME).is_file())
            self.assertTrue((comfyui / "models" / "sams" / H3FR.SAM3_MODEL_NAME).is_file())

    def test_isolated_consecutive_runs_cleanup_temp_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            comfyui = tmp_path / "ComfyUI"
            (comfyui / "input").mkdir(parents=True)
            (comfyui / "output").mkdir(parents=True)

            metrics = {
                "width": 640,
                "height": 1152,
                "fps": 24.0,
                "frame_count": 243,
                "duration_seconds": 10.125,
                "has_audio": True,
            }

            class FakeProc:
                def poll(self):
                    return None

            def run_once(job_name, mode, payload):
                out_dir = tmp_path / job_name / "output"
                out_dir.mkdir(parents=True)
                vid = out_dir / "clip.mp4"
                vid.write_bytes(b"in")
                ref = out_dir / "face.png"
                ref.write_bytes(b"png")

                def fake_run_api(_port, api_prompt, **_kwargs):
                    prefix = api_prompt["81"]["inputs"]["filename_prefix"]
                    out_file = comfyui / "output" / f"{prefix}_00001_.mp4"
                    out_file.parent.mkdir(parents=True, exist_ok=True)
                    out_file.write_bytes(payload)

                args = H3FR.parse_args(
                    [
                        "--comfyui",
                        str(comfyui),
                        "--inputs",
                        str(vid),
                        "--identity-refs",
                        str(ref),
                        "--output-dir",
                        str(out_dir),
                        "--mode",
                        mode,
                        "--seed",
                        "42",
                    ]
                )
                with patch.object(
                    H3FR,
                    "ensure_facerefine_plus_environment",
                    return_value={
                        "precision": "int8",
                        "cuda_info": {"vram_gib": 22.0},
                        "sageattention": True,
                        "models": [],
                        "cold_start": False,
                    },
                ), patch.object(H3FR.installer, "detect_system_ram_gib", return_value=52.0), patch.object(
                    H3FR.relayvsr, "verify_available_vram", return_value={"used_mib": 10.0}
                ), patch.object(H3FR.h3, "reserve_port", return_value=8193), patch.object(
                    H3FR.h3, "start_comfyui", return_value=(FakeProc(), None)
                ), patch.object(
                    H3FR, "fetch_comfyui_object_info", return_value=SAMPLE_OBJECT_INFO
                ), patch.object(
                    H3FR.h3, "run_api_prompt", side_effect=fake_run_api
                ), patch.object(
                    H3FR.relayvsr, "probe_video_metrics", return_value=metrics
                ), patch.object(H3FR.relayvsr, "release_comfyui_memory"), patch.object(
                    H3FR.h3, "stop_comfyui"
                ):
                    report = H3FR.run_facerefine_plus(args, [vid], [ref], comfyui, out_dir, {})
                return (out_dir / report["outputs"][0]).read_bytes()

            self.assertEqual(run_once("job-v1", "v1", b"out-v1"), b"out-v1")
            self.assertEqual(run_once("job-v2", "v2_face", b"out-v2"), b"out-v2")
            self.assertEqual(list((comfyui / "output" / "gpu-cloud-runner").iterdir()), [])

    def test_identity_reference_wired_and_multi_person_chains_passes(self):
        obj_info = json.loads(json.dumps(SAMPLE_OBJECT_INFO))
        obj_info["H3FaceTrackCrop"]["input"]["optional"] = {
            "identity_reference": ["IMAGE"],
            "identity_track": ["BOOLEAN", {"default": False}],
            "identity_threshold": ["FLOAT", {"default": 0.35}],
            "identity_model": [["insightface", "none"]],
        }
        graph = H3FR.build_facerefine_plus_api_prompt(
            object_info=obj_info,
            video_name="clip.mp4",
            output_prefix="gpu-cloud-runner/job-id/item",
            precision="int8",
            turbo_steps=4,
            mode="v1",
            identity_ref_names=["char_a.png"],
            seed=7,
            has_audio=True,
        )
        self.assertEqual(graph["30"]["inputs"]["identity_reference"], ["20", 0])
        self.assertTrue(graph["30"]["inputs"]["identity_track"])
        self.assertEqual(graph["30"]["inputs"]["identity_model"], "insightface")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            comfyui = tmp_path / "ComfyUI"
            (comfyui / "input").mkdir(parents=True)
            (comfyui / "output").mkdir(parents=True)
            out_dir = tmp_path / "job-multi" / "output"
            out_dir.mkdir(parents=True)
            vid = out_dir / "scene.mp4"
            vid.write_bytes(b"scene-in")
            ref_a = out_dir / "char_a.png"
            ref_b = out_dir / "char_b.png"
            ref_a.write_bytes(b"png-a")
            ref_b.write_bytes(b"png-b")
            metrics = {
                "width": 1344,
                "height": 768,
                "fps": 24.0,
                "frame_count": 120,
                "duration_seconds": 5.0,
                "has_audio": True,
            }

            class FakeProc:
                def poll(self):
                    return None

            seen_prompts = []

            def fake_run_api(_port, api_prompt, **_kwargs):
                seen_prompts.append(api_prompt)
                prefix = api_prompt["81"]["inputs"]["filename_prefix"]
                out_file = comfyui / "output" / f"{prefix}_00001_.mp4"
                out_file.parent.mkdir(parents=True, exist_ok=True)
                out_file.write_bytes(f"pass-{len(seen_prompts)}".encode("utf-8"))

            args = H3FR.parse_args([
                "--comfyui", str(comfyui),
                "--inputs", str(vid),
                "--identity-refs", str(ref_a), str(ref_b),
                "--multi-person",
                "--output-dir", str(out_dir),
                "--mode", "v1",
                "--seed", "42",
            ])
            with patch.object(
                H3FR,
                "ensure_facerefine_plus_environment",
                return_value={
                    "precision": "int8",
                    "cuda_info": {"vram_gib": 22.0},
                    "sageattention": True,
                    "models": [],
                    "cold_start": False,
                },
            ), patch.object(H3FR.installer, "detect_system_ram_gib", return_value=52.0), patch.object(
                H3FR.relayvsr, "verify_available_vram", return_value={"used_mib": 10.0}
            ), patch.object(H3FR.h3, "reserve_port", return_value=8193), patch.object(
                H3FR.h3, "start_comfyui", return_value=(FakeProc(), None)
            ), patch.object(
                H3FR, "fetch_comfyui_object_info", return_value=obj_info
            ), patch.object(
                H3FR.h3, "run_api_prompt", side_effect=fake_run_api
            ), patch.object(
                H3FR.relayvsr, "probe_video_metrics", return_value=metrics
            ), patch.object(H3FR.relayvsr, "release_comfyui_memory"), patch.object(
                H3FR.h3, "stop_comfyui"
            ):
                report = H3FR.run_facerefine_plus(args, [vid], [ref_a, ref_b], comfyui, out_dir, {})

            self.assertEqual(len(seen_prompts), 2)
            self.assertTrue(report["multi_person"])
            self.assertEqual(len(report["videos"][0]["passes"]), 2)
            self.assertEqual((out_dir / report["outputs"][0]).read_bytes(), b"pass-2")
            # Pass 1 uses ref1, Pass 2 uses ref2, each wired into H3FaceTrackCrop.identity_reference.
            self.assertIn("-ref1.png", seen_prompts[0]["20"]["inputs"]["image"])
            self.assertIn("-ref2.png", seen_prompts[1]["20"]["inputs"]["image"])
            self.assertEqual(seen_prompts[0]["30"]["inputs"]["identity_reference"], ["20", 0])
            self.assertEqual(seen_prompts[1]["30"]["inputs"]["identity_reference"], ["20", 0])


if __name__ == "__main__":
    unittest.main()
