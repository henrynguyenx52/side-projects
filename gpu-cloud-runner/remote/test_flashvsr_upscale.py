import importlib.util
from pathlib import Path
import sys
import unittest

REMOTE_DIR = Path(__file__).resolve().parent


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, REMOTE_DIR / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


FLASHVSR = load_module("flashvsr_upscale_pipeline", "flashvsr_upscale_pipeline.py")


class FlashVSRUpscalePipelineTest(unittest.TestCase):
    def test_model_specs_include_all_five_required_files_in_flashvsr_dir(self):
        specs = FLASHVSR.build_flashvsr_model_specs()
        self.assertEqual(len(specs), 5)
        for name in FLASHVSR.FLASHVSR_REQUIRED_FILES:
            self.assertIn(name, specs)
            self.assertEqual(specs[name][0], "FlashVSR")

    def test_compute_target_dimensions_handles_4x_to_1080p_and_raw_scale(self):
        self.assertEqual(FLASHVSR.compute_target_dimensions(576, 768, scale=4, short_edge=1080), (1080, 1440, True))
        self.assertEqual(FLASHVSR.compute_target_dimensions(576, 768, scale=4, short_edge=0), (2304, 3072, False))
        self.assertEqual(FLASHVSR.compute_target_dimensions(576, 768, scale=2, short_edge=1080), (1080, 1440, True))
        self.assertEqual(FLASHVSR.compute_target_dimensions(544, 960, scale=2, short_edge=1080), (1080, 1906, True))

    def test_build_flashvsr_api_prompt_tiny_long_and_options(self):
        graph = FLASHVSR.build_flashvsr_api_prompt(
            video_name="guide.mp4",
            output_prefix="gpu-cloud-runner/job1/fvsr_01/guide_flashvsr",
            src_width=576,
            src_height=768,
            mode="tiny-long",
            scale=4,
            short_edge=1080,
            sage_enabled=True,
            seed=0,
            has_audio=True,
        )
        node = graph["10"]
        self.assertEqual(node["class_type"], "AILab_FlashVSR_Advanced")
        self.assertEqual(node["inputs"]["model_version"], "Tiny Long (Low VRAM)")
        self.assertEqual(node["inputs"]["scale"], 4)
        self.assertEqual(node["inputs"]["sageattention"], "enable")
        self.assertEqual(node["inputs"]["seed"], 1)
        self.assertEqual(node["inputs"]["audio"], ["4", 1])
        self.assertEqual(graph["11"]["class_type"], "ImageScale")
        self.assertEqual(graph["11"]["inputs"]["width"], 1080)
        self.assertEqual(graph["11"]["inputs"]["height"], 1440)
        self.assertEqual(graph["16"]["inputs"]["images"], ["11", 0])
        self.assertEqual(graph["16"]["inputs"]["audio"], ["10", 1])

        raw_silent = FLASHVSR.build_flashvsr_api_prompt(
            video_name="silent.mp4",
            output_prefix="out/silent",
            src_width=576,
            src_height=768,
            mode="tiny",
            scale=2,
            short_edge=0,
            color_fix=False,
            sage_enabled=False,
            seed=42,
            has_audio=False,
        )
        self.assertEqual(raw_silent["10"]["inputs"]["model_version"], "Tiny (Fast)")
        self.assertEqual(raw_silent["10"]["inputs"]["sageattention"], "disable")
        self.assertFalse(raw_silent["10"]["inputs"]["color_fix"])
        self.assertNotIn("audio", raw_silent["10"]["inputs"])
        self.assertNotIn("11", raw_silent)
        self.assertEqual(raw_silent["16"]["inputs"]["images"], ["10", 0])
        self.assertNotIn("audio", raw_silent["16"]["inputs"])


if __name__ == "__main__":
    unittest.main()
