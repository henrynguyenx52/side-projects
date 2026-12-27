import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile


SCRIPT = Path(__file__).with_name("rife_interpolate.py")
SPEC = importlib.util.spec_from_file_location("rife_interpolate", SCRIPT)
RIFE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RIFE)
HAS_TORCH = importlib.util.find_spec("torch") is not None and importlib.util.find_spec("numpy") is not None


class RifeInterpolateTest(unittest.TestCase):
    def test_build_frame_schedule_maps_16fps_to_exact_30fps_count(self):
        schedule = RIFE.build_frame_schedule(240, 16.0, 30.0)
        self.assertEqual(len(schedule), 450)
        self.assertEqual(schedule[0], (0, 0, 0.0))
        self.assertTrue(any(i0 != i1 and 0.0 < t < 1.0 for i0, i1, t in schedule))
        self.assertLessEqual(max(i1 for _i0, i1, _t in schedule), 239)

    def test_pad_dimensions_aligns_to_multiple_of_64(self):
        self.assertEqual(RIFE.pad_dimensions(512, 928), (0, 32))
        self.assertEqual(RIFE.pad_dimensions(512, 960), (0, 0))

    def test_resolve_and_extract_rife_weights_from_zip_ignores_macosx(self):
        with tempfile.TemporaryDirectory() as directory:
            cache_dir = Path(directory) / "volume"
            cache_dir.mkdir()
            zip_buf = io.BytesIO()
            payload = b"RIFE_WEIGHTS_" + (b"x" * 1_100_000)
            with zipfile.ZipFile(zip_buf, "w") as zf:
                zf.writestr("__MACOSX/train_log/._flownet.pkl", b"mac-junk")
                zf.writestr("train_log/flownet.pkl", payload)
            zip_bytes = zip_buf.getvalue()

            class FakeResponse(io.BytesIO):
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    self.close()

            with patch.object(RIFE, "urlopen", return_value=FakeResponse(zip_bytes)):
                weights_path = RIFE.ensure_rife_weights(cache_dir=str(cache_dir))
            self.assertEqual(weights_path, cache_dir / "rife" / "v4.26" / "flownet.pkl")
            self.assertEqual(weights_path.read_bytes(), payload)

    @unittest.skipUnless(HAS_TORCH, "requires torch and numpy")
    def test_ifnet_forward_produces_same_shape_tensor(self):
        import torch

        model = RIFE.build_ifnet().eval()
        img0 = torch.rand(1, 3, 64, 64)
        img1 = torch.rand(1, 3, 64, 64)
        with torch.inference_mode():
            out = model(img0, img1, timestep=0.5, scale_list=(16, 8, 4, 2, 1))
        self.assertEqual(tuple(out.shape), (1, 3, 64, 64))


if __name__ == "__main__":
    unittest.main()
