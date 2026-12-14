import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REMOTE_DIR = Path(__file__).resolve().parent


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, REMOTE_DIR / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


FACE_RESTORE = load_module("h3_face_restore_pipeline", "h3_face_restore_pipeline.py")


class H3FaceRestorePipelineTest(unittest.TestCase):
    def test_model_specs_include_face_and_optional_body_detectors(self):
        with_body = FACE_RESTORE.build_face_restore_model_specs(include_body_fallback=True)
        self.assertEqual(with_body[FACE_RESTORE.FACE_DETECTOR_NAME][0], "ultralytics/bbox")
        self.assertEqual(with_body[FACE_RESTORE.PERSON_DETECTOR_NAME][0], "ultralytics/segm")

        face_only = FACE_RESTORE.build_face_restore_model_specs(include_body_fallback=False)
        self.assertIn(FACE_RESTORE.FACE_DETECTOR_NAME, face_only)
        self.assertNotIn(FACE_RESTORE.PERSON_DETECTOR_NAME, face_only)

    def test_resolve_detector_choice_handles_bare_and_prefixed_names(self):
        self.assertEqual(
            FACE_RESTORE.resolve_detector_choice(["face_yolov8m.pt"], "face_yolov8m.pt"),
            "face_yolov8m.pt",
        )
        self.assertEqual(
            FACE_RESTORE.resolve_detector_choice(["bbox/face_yolov8m.pt", "segm/person_yolov8m-seg.pt"], "face_yolov8m.pt"),
            "bbox/face_yolov8m.pt",
        )
        self.assertEqual(
            FACE_RESTORE.resolve_detector_choice(["bbox\\face_yolov8m.pt"], "face_yolov8m.pt"),
            "bbox\\face_yolov8m.pt",
        )
        self.assertEqual(
            FACE_RESTORE.resolve_detector_choice(["none", "bbox/face_yolov8m.pt"], "person_yolov8m-seg.pt", fallback="none"),
            "none",
        )
        with self.assertRaises(RuntimeError):
            FACE_RESTORE.resolve_detector_choice(["other.pt"], "face_yolov8m.pt")

    def test_build_face_restore_api_prompt_wires_four_core_nodes_and_audio(self):
        graph = FACE_RESTORE.build_face_restore_api_prompt(
            video_name="clip1.mp4",
            output_prefix="gpu-cloud-runner/job1/item_01/clip1_face_restore",
            detector="bbox/face_yolov8m.pt",
            fallback_detector="segm/person_yolov8m-seg.pt",
            identity_image_name="face.png",
            crop_size=256,
            vosr2_upscale=2,
            crop_factor=2.5,
            confidence=0.35,
            color_alignment="wavelet",
            paste_region="face_only",
            blend=0.85,
            seed=123,
            has_audio=True,
        )
        self.assertEqual(graph["1"]["class_type"], "LoadVideo")
        self.assertEqual(graph["4"]["class_type"], "GetVideoComponents")
        self.assertEqual(graph["5"]["class_type"], "LoadImage")
        self.assertEqual(graph["5"]["inputs"]["image"], "face.png")

        self.assertEqual(graph["163"]["class_type"], "H3FaceTrackCrop")
        self.assertEqual(graph["163"]["inputs"]["images"], ["4", 0])
        self.assertEqual(graph["163"]["inputs"]["detector"], "bbox/face_yolov8m.pt")
        self.assertEqual(graph["163"]["inputs"]["fallback_detector"], "segm/person_yolov8m-seg.pt")
        self.assertEqual(graph["163"]["inputs"]["canvas_width"], 256)
        self.assertEqual(graph["163"]["inputs"]["canvas_height"], 256)
        self.assertEqual(graph["163"]["inputs"]["canvas_mode"], "manual")
        self.assertEqual(graph["163"]["inputs"]["identity_reference"], ["5", 0])

        self.assertEqual(graph["188"]["class_type"], "VOSR2ModelLoader")
        self.assertEqual(graph["188"]["inputs"]["model"], "VOSR2")

        self.assertEqual(graph["187"]["class_type"], "VOSR2Upscale")
        self.assertEqual(graph["187"]["inputs"]["model"], ["188", 0])
        self.assertEqual(graph["187"]["inputs"]["image"], ["163", 0])
        self.assertEqual(graph["187"]["inputs"]["upscale"], 2)
        self.assertEqual(graph["187"]["inputs"]["tile_size"], 512)
        self.assertEqual(graph["187"]["inputs"]["color_alignment"], "wavelet")

        self.assertEqual(graph["191"]["class_type"], "H3FaceStitch")
        self.assertEqual(graph["191"]["inputs"]["base_images"], ["4", 0])
        self.assertEqual(graph["191"]["inputs"]["refined_crops"], ["187", 0])
        self.assertEqual(graph["191"]["inputs"]["transform"], ["163", 1])
        self.assertEqual(graph["191"]["inputs"]["paste_region"], "face_only")
        self.assertEqual(graph["191"]["inputs"]["blend"], 0.85)

        self.assertEqual(graph["16"]["class_type"], "CreateVideo")
        self.assertEqual(graph["16"]["inputs"]["images"], ["191", 0])
        self.assertEqual(graph["16"]["inputs"]["fps"], ["4", 2])
        self.assertEqual(graph["16"]["inputs"]["audio"], ["4", 1])
        self.assertEqual(graph["17"]["class_type"], "SaveVideo")

    def test_build_face_restore_api_prompt_silent_and_no_identity_image(self):
        graph = FACE_RESTORE.build_face_restore_api_prompt(
            video_name="silent.mp4",
            output_prefix="out/silent",
            identity_image_name=None,
            has_audio=False,
        )
        self.assertNotIn("5", graph)
        self.assertNotIn("identity_reference", graph["163"]["inputs"])
        self.assertNotIn("audio", graph["16"]["inputs"])

    def test_build_face_restore_api_prompt_validates_params(self):
        with self.assertRaises(ValueError):
            FACE_RESTORE.build_face_restore_api_prompt(
                video_name="a.mp4", output_prefix="out/a", tile_size=0
            )
        with self.assertRaises(ValueError):
            FACE_RESTORE.build_face_restore_api_prompt(
                video_name="a.mp4", output_prefix="out/a", crop_size=300
            )
        with self.assertRaises(ValueError):
            FACE_RESTORE.build_face_restore_api_prompt(
                video_name="a.mp4", output_prefix="out/a", vosr2_dtype="fp32"
            )

    def test_vosr2_bundle_cached_checks_required_files(self):
        with tempfile.TemporaryDirectory() as directory:
            comfy = Path(directory)
            self.assertFalse(FACE_RESTORE.vosr2_bundle_cached(comfy))
            bundle = comfy / "models" / "vosr2" / "VOSR2"
            (bundle / "checkpoints").mkdir(parents=True)
            (bundle / "Qwen-Image-vae-2d").mkdir(parents=True)
            (bundle / "args.json").write_text("{}", encoding="utf-8")
            (bundle / "checkpoints" / "ema_model.safetensors").write_bytes(b"dit")
            (bundle / "Qwen-Image-vae-2d" / "config.json").write_text("{}", encoding="utf-8")
            (bundle / "Qwen-Image-vae-2d" / "diffusion_pytorch_model.safetensors").write_bytes(b"vae")
            self.assertTrue(FACE_RESTORE.vosr2_bundle_cached(comfy))

    def test_ensure_onnxruntime_if_missing_skips_when_already_installed(self):
        with mock.patch.object(FACE_RESTORE, "_python_imports_ready", return_value=True), mock.patch.object(
            FACE_RESTORE, "_pip_install"
        ) as pip_mock:
            FACE_RESTORE.ensure_onnxruntime_if_missing("/venv/bin/python")
            pip_mock.assert_not_called()

        with mock.patch.object(FACE_RESTORE, "_python_imports_ready", return_value=False), mock.patch.object(
            FACE_RESTORE, "_pip_install"
        ) as pip_mock:
            FACE_RESTORE.ensure_onnxruntime_if_missing("/venv/bin/python")
            pip_mock.assert_called_once_with("/venv/bin/python", ["onnxruntime-gpu"])

    def test_comfyui_face_restore_ready_requires_comfy_api_and_video_nodes(self):
        with tempfile.TemporaryDirectory() as directory:
            comfy = Path(directory)
            (comfy / "main.py").write_text("", encoding="utf-8")
            self.assertFalse(FACE_RESTORE.comfyui_face_restore_ready(comfy))
            (comfy / "comfy_api" / "latest").mkdir(parents=True)
            (comfy / "comfy_extras").mkdir(parents=True)
            (comfy / "comfy_extras" / "nodes_video.py").write_text("", encoding="utf-8")
            self.assertTrue(FACE_RESTORE.comfyui_face_restore_ready(comfy))

    def test_ensure_h3_facerefine_deps_falls_back_when_insightface_fails_without_identity(self):
        def fake_imports(_python, modules):
            return list(modules) == ["ultralytics", "scipy", "scenedetect"]

        with mock.patch.object(FACE_RESTORE, "_python_imports_ready", side_effect=fake_imports), mock.patch.object(
            FACE_RESTORE, "_pip_install", side_effect=OSError("no g++")
        ), mock.patch.object(FACE_RESTORE.shutil, "which", return_value=None):
            self.assertFalse(FACE_RESTORE.ensure_h3_facerefine_deps(Path("/tmp/n"), "/venv/bin/python", require_insightface=False))
            with self.assertRaises(RuntimeError):
                FACE_RESTORE.ensure_h3_facerefine_deps(Path("/tmp/n"), "/venv/bin/python", require_insightface=True)


if __name__ == "__main__":
    unittest.main()
