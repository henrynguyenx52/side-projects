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

    def test_select_flashvsr_runtime_profile_branches_t4_vs_l4(self):
        t4 = FLASHVSR.select_flashvsr_runtime_profile(
            {"capability": [7, 5], "vram_gib": 14.56, "gpu_name": "Tesla T4"},
            sage_ready=True,
            tile_size=384,
            tile_overlap=48,
            precision="auto",
        )
        self.assertEqual(t4["profile"], "t4_low_vram")
        self.assertTrue(t4["is_low_vram"])
        self.assertEqual(t4["precision"], "fp16")
        self.assertFalse(t4["sageattention"])
        self.assertEqual(t4["tile_size"], 256)
        self.assertEqual(t4["tile_overlap"], 32)
        self.assertTrue(t4["disable_dynamic_vram"])

        l4 = FLASHVSR.select_flashvsr_runtime_profile(
            {"capability": [8, 9], "vram_gib": 22.5, "gpu_name": "NVIDIA L4"},
            sage_ready=True,
            tile_size=384,
            tile_overlap=48,
            precision="auto",
        )
        self.assertEqual(l4["profile"], "l4_or_high_vram")
        self.assertFalse(l4["is_low_vram"])
        self.assertEqual(l4["precision"], "bf16")
        self.assertTrue(l4["sageattention"])
        self.assertEqual(l4["tile_size"], 384)
        self.assertEqual(l4["tile_overlap"], 48)
        self.assertFalse(l4["disable_dynamic_vram"])

        override = FLASHVSR.select_flashvsr_runtime_profile(
            {"capability": [7, 5], "vram_gib": 14.56},
            sage_ready=False,
            precision="bf16",
        )
        self.assertEqual(override["precision"], "bf16")

    def test_select_safe_flashvsr_scale_prevents_cpu_ram_oom_and_keeps_4x_when_safe(self):
        scale_51g, note_51g = FLASHVSR.select_safe_flashvsr_scale(
            768,
            1344,
            360,
            requested_scale=4,
            short_edge=1080,
            ram_gib=51.0,
            is_low_vram=False,
        )
        self.assertEqual(scale_51g, 2)
        self.assertIsNotNone(note_51g)

        scale_small_src, note_small = FLASHVSR.select_safe_flashvsr_scale(
            360,
            640,
            120,
            requested_scale=4,
            short_edge=1080,
            ram_gib=51.0,
            is_low_vram=True,
        )
        self.assertEqual(scale_small_src, 4)
        self.assertIsNone(note_small)

        scale_l4_short, note_l4 = FLASHVSR.select_safe_flashvsr_scale(
            768,
            1344,
            175,
            requested_scale=4,
            short_edge=1080,
            ram_gib=53.0,
            is_low_vram=False,
        )
        self.assertEqual(scale_l4_short, 4)
        self.assertIsNone(note_l4)

    def test_patch_flashvsr_node_guards_sageattention_and_tile_ram_idempotently(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dit_path = root / "FlashVSR" / "models" / "wan_video_dit.py"
            dit_path.parent.mkdir(parents=True)
            dit_path.write_text(
                "try:\n"
                "    from sageattention import sageattn\n"
                "    SAGE_ATTN_AVAILABLE = True\n"
                "except ModuleNotFoundError:\n"
                "    SAGE_ATTN_AVAILABLE = False\n"
                "def flash_attention(q, k, v, enable_sageattention=True):\n"
                "    if False:\n"
                "        pass\n"
                "    elif SAGE_ATTN_AVAILABLE:\n"
                "        return sageattn(q, k, v)\n",
                encoding="utf-8",
            )
            node_py = root / "AILab_FlashVSR.py"
            node_py.write_text(
                "def _tile():\n"
                "    canvas = torch.zeros((nf, oh, ow, C), dtype=torch.float32)\n"
                "    weights = torch.zeros_like(canvas)\n"
                "    for _ in range(1):\n"
                "        if True:\n"
                "            canvas[:, oy1:oy2, ox1:ox2, :] += tres * mask\n"
                "            weights[:, oy1:oy2, ox1:ox2, :] += mask\n"
                "    weights[weights == 0] = 1.0\n"
                "    return canvas / weights\n",
                encoding="utf-8",
            )
            FLASHVSR.patch_flashvsr_node(root)
            patched_dit = dit_path.read_text(encoding="utf-8")
            patched_node = node_py.read_text(encoding="utf-8")
            self.assertIn("FLASHVSR_DISABLE_SAGE", patched_dit)
            self.assertIn("elif enable_sageattention and SAGE_ATTN_AVAILABLE:", patched_dit)
            self.assertIn("dtype=torch.float16", patched_node)
            self.assertIn("weights = torch.zeros((nf, oh, ow, 1), dtype=torch.float16)", patched_node)
            self.assertIn("canvas.div_(weights)", patched_node)
            FLASHVSR.patch_flashvsr_node(root)
            self.assertEqual(dit_path.read_text(encoding="utf-8"), patched_dit)
            self.assertEqual(node_py.read_text(encoding="utf-8"), patched_node)


if __name__ == "__main__":
    unittest.main()
