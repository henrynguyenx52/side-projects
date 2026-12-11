import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

REMOTE_DIR = Path(__file__).resolve().parent


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, REMOTE_DIR / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


SEEDVR2 = load_module("seedvr2_upscale_pipeline", "seedvr2_upscale_pipeline.py")


class SeedVR2UpscalePipelineTest(unittest.TestCase):
    def test_model_specs_default_to_7b_int8_convrot(self):
        specs = SEEDVR2.build_seedvr2_model_specs()
        self.assertIn("seedvr2_7b_int8_convrot.safetensors", specs)
        self.assertIn(SEEDVR2.SEEDVR2_VAE_NAME, specs)
        self.assertEqual(specs["seedvr2_7b_int8_convrot.safetensors"][0], "diffusion_models")
        self.assertEqual(specs[SEEDVR2.SEEDVR2_VAE_NAME][0], "vae")
        with self.assertRaises(ValueError):
            SEEDVR2.build_seedvr2_model_specs("invalid.safetensors")

    def test_compute_target_dimensions_preserves_ratio_and_never_downscales(self):
        self.assertEqual(SEEDVR2.compute_target_dimensions(576, 768, short_edge=1080), (1080, 1440))
        self.assertEqual(SEEDVR2.compute_target_dimensions(544, 960, short_edge=1080), (1080, 1906))
        self.assertEqual(SEEDVR2.compute_target_dimensions(1080, 1920, short_edge=1080), (1080, 1920))
        self.assertEqual(SEEDVR2.compute_target_dimensions(576, 768, scale=2.0), (1152, 1536))

    def test_build_seedvr2_api_prompt_wires_native_nodes_and_audio(self):
        graph_audio = SEEDVR2.build_seedvr2_api_prompt(
            video_name="clip1.mp4",
            output_prefix="gpu-cloud-runner/job1/item_01/clip1_seedvr2",
            target_width=1080,
            target_height=1440,
            dit_model="seedvr2_7b_int8_convrot.safetensors",
            color_correction="lab",
            temporal_overlap=1,
            frames_per_chunk=0,
            seed=42,
            has_audio=True,
        )
        self.assertEqual(graph_audio["1"]["class_type"], "UNETLoader")
        self.assertEqual(graph_audio["1"]["inputs"]["unet_name"], "seedvr2_7b_int8_convrot.safetensors")
        self.assertEqual(graph_audio["2"]["inputs"]["vae_name"], "seedvr2_ema_vae_fp16.safetensors")
        self.assertEqual(graph_audio["5"]["class_type"], "ImageScale")
        self.assertEqual(graph_audio["5"]["inputs"]["width"], 1080)
        self.assertEqual(graph_audio["5"]["inputs"]["height"], 1440)
        self.assertEqual(graph_audio["6"]["class_type"], "SeedVR2Preprocess")
        self.assertEqual(graph_audio["8"]["class_type"], "SeedVR2TemporalChunk")
        self.assertEqual(graph_audio["8"]["inputs"]["chunking_mode"], "auto")
        self.assertEqual(graph_audio["9"]["class_type"], "SeedVR2Conditioning")
        self.assertEqual(graph_audio["13"]["class_type"], "KSampler")
        self.assertEqual(graph_audio["13"]["inputs"]["steps"], 1)
        self.assertEqual(graph_audio["10"]["class_type"], "SeedVR2TemporalMerge")
        self.assertEqual(graph_audio["12"]["class_type"], "SeedVR2PostProcessing")
        self.assertEqual(graph_audio["12"]["inputs"]["color_correction_method"], "lab")
        self.assertEqual(graph_audio["16"]["inputs"]["audio"], ["4", 1])
        self.assertEqual(graph_audio["16"]["inputs"]["fps"], ["4", 2])

        graph_silent = SEEDVR2.build_seedvr2_api_prompt(
            video_name="silent.mp4",
            output_prefix="out/silent",
            target_width=1080,
            target_height=1920,
            frames_per_chunk=21,
            has_audio=False,
        )
        self.assertEqual(graph_silent["8"]["inputs"]["chunking_mode"], "manual")
        self.assertEqual(graph_silent["8"]["inputs"]["chunking_mode.frames_per_chunk"], 21)
        self.assertNotIn("audio", graph_silent["16"]["inputs"])

    def test_patch_seedvr2_nodes_chunks_color_transfer_idempotently(self):
        with tempfile.TemporaryDirectory() as directory:
            comfy = Path(directory)
            nodes_path = comfy / "comfy_extras" / "nodes_seedvr.py"
            nodes_path.parent.mkdir(parents=True)
            nodes_path.write_text(
                "        if color_correction_method in (\"lab\", \"wavelet\", \"adain\"):\n"
                "            reference_5d = reference_full[:b, :t, :, :, :]\n"
                "            reference_5d = cls._resize_reference(reference_5d, target_h, target_w)\n"
                "            output_device = decoded_5d.device\n"
                "            decoded_raw = cls._to_seedvr2_raw(decoded_5d)\n"
                "            reference_raw = cls._to_seedvr2_raw(reference_5d)\n"
                "            decoded_flat = decoded_raw.permute(0, 1, 4, 2, 3).reshape(b * t, decoded_raw.shape[4], target_h, target_w)\n"
                "            reference_flat = reference_raw.permute(0, 1, 4, 2, 3).reshape(b * t, reference_raw.shape[4], target_h, target_w)\n"
                "            output = cls._color_transfer_chunked(\n"
                "                decoded_flat, reference_flat, output_device, color_correction_method,\n"
                "            )\n"
                "            output = output.reshape(b, t, output.shape[1], output.shape[2], output.shape[3]).permute(0, 1, 3, 4, 2)\n"
                "            output = output.add(1.0).div(2.0).clamp(0.0, 1.0)\n",
                encoding="utf-8",
            )
            SEEDVR2.patch_seedvr2_nodes(comfy)
            patched = nodes_path.read_text(encoding="utf-8")
            self.assertIn("chunk_t = 16", patched)
            self.assertIn("add_(1.0).div_(2.0).clamp_(0.0, 1.0)", patched)
            SEEDVR2.patch_seedvr2_nodes(comfy)
            self.assertEqual(nodes_path.read_text(encoding="utf-8"), patched)


if __name__ == "__main__":
    unittest.main()
