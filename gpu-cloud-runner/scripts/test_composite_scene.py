"""Unit tests for scripts/composite_scene.py."""

import importlib.util
from pathlib import Path
import unittest

import numpy as np
from PIL import Image


SCRIPT = Path(__file__).with_name("composite_scene.py")
SPEC = importlib.util.spec_from_file_location("composite_scene", SCRIPT)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class CompositeSceneTest(unittest.TestCase):
    def test_decontamination_eliminates_white_halo_on_overshot_mask(self):
        h, w = 900, 540
        yy, xx = np.mgrid[0:h, 0:w]
        radius = np.sqrt(((xx - 270) / 140.0) ** 2 + ((yy - 480) / 340.0) ** 2)
        px_dist = (1.0 - radius) * 200.0
        true_alpha = np.clip(px_dist / 2.0 + 0.5, 0.0, 1.0)
        # Simulate 2.5px mask overshoot leaking pure white background around dark subject
        leaked_alpha = np.clip((px_dist + 2.5) / 2.0 + 0.5, 0.0, 1.0)

        fg_color = np.array([28.0, 24.0, 24.0]) / 255.0
        white_bg = np.array([1.0, 1.0, 1.0])
        img_rgb = fg_color * true_alpha[..., None] + white_bg * (1.0 - true_alpha[..., None])
        subj = Image.fromarray(np.clip(img_rgb * 255.0, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")

        scene_color = [160, 130, 100]
        scene = Image.fromarray(np.full((1856, 1024, 3), scene_color, dtype=np.uint8), mode="RGB")

        out, meta = MOD.composite_subject_onto_scene(
            subj,
            scene,
            alpha=leaked_alpha,
            target_width=512,
            target_height=928,
            harmonize=0.25,
            edge_erode=2,
        )
        self.assertEqual(out.size, (512, 928))
        self.assertFalse(meta["touches_bottom"])
        arr = np.asarray(out, dtype=np.float64)
        # Compare against naive cutout (which leaks 255 pure white halo)
        p999 = np.percentile(arr, 99.9, axis=(0, 1))
        for ch, expected in enumerate(scene_color):
            self.assertLessEqual(float(p999[ch]), expected + 1.0)
            self.assertLessEqual(float(arr[..., ch].max()), expected + 10.0)

    def test_pins_waist_up_subject_flush_to_bottom_edge(self):
        h, w = 800, 600
        alpha = np.zeros((h, w), dtype=np.float64)
        alpha[100:h, 150:450] = 1.0  # touches bottom edge (y1 == h)
        subj = Image.fromarray(np.full((h, w, 3), [120, 120, 120], dtype=np.uint8)).convert("RGBA")
        scene = Image.fromarray(np.full((1000, 1000, 3), [200, 170, 140], dtype=np.uint8))

        out, meta = MOD.composite_subject_onto_scene(
            subj,
            scene,
            alpha=alpha,
            target_width=512,
            target_height=928,
            harmonize=0.25,
            edge_erode=1,
        )
        paste_x, paste_y, new_w, new_h = meta["placement"]
        self.assertTrue(meta["touches_bottom"])
        self.assertEqual(paste_y + new_h, 928)
        self.assertGreaterEqual(paste_y, 70)
        self.assertEqual(out.size, (512, 928))

    def test_decontamination_suppresses_low_alpha_hair_haze(self):
        h, w = 128, 128
        crop_rgb = np.full((h, w, 3), [0.1, 0.08, 0.08], dtype=np.float64)
        crop_alpha = np.zeros((h, w), dtype=np.float64)
        # Solid core + 8px low-alpha smoky fringe (0.09)
        crop_alpha[40:88, 40:88] = 1.0
        crop_alpha[32:40, 40:88] = 0.09
        _fg, alpha_final = MOD.decontaminate_and_refine(crop_rgb, crop_alpha, edge_erode=1)
        self.assertEqual(float(alpha_final[32:39, 45:80].max()), 0.0)
        self.assertGreater(float(alpha_final[50:78, 50:78].min()), 0.99)

    def test_harmonize_nudges_cool_subject_toward_warm_scene(self):
        fg = np.full((100, 100, 3), [0.5, 0.5, 0.6], dtype=np.float64)
        alpha = np.ones((100, 100), dtype=np.float64)
        warm_scene = np.full((100, 100, 3), [0.7, 0.55, 0.4], dtype=np.float64)
        harmonized = MOD.harmonize_foreground_to_scene(fg, alpha, warm_scene, strength=0.25)
        # Red increases slightly, blue decreases slightly
        self.assertGreater(float(harmonized[..., 0].mean()), float(fg[..., 0].mean()))
        self.assertLess(float(harmonized[..., 2].mean()), float(fg[..., 2].mean()))

    def test_select_onnx_providers_respects_cpu_device(self):
        self.assertEqual(MOD.select_onnx_providers("cpu"), ["CPUExecutionProvider"])


if __name__ == "__main__":
    unittest.main()
