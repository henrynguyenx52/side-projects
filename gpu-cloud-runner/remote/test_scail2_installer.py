import importlib.util
import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).with_name("scail2_installer.py")
SPEC = importlib.util.spec_from_file_location("scail2_installer", SCRIPT)
INSTALLER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(INSTALLER)


class Scail2InstallerTest(unittest.TestCase):
    def test_disk_plan_ignores_cached_models_and_subtracts_partial_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            models_dir = root / "ComfyUI" / "models" / "diffusion_models"
            models_dir.mkdir(parents=True)
            output = root / "output"
            output.mkdir()
            with (models_dir / "cached.safetensors").open("wb") as file:
                file.truncate(2 * 2**20)
            with (models_dir / "missing.safetensors.part").open("wb") as file:
                file.truncate(3 * 2**20)
            models = {
                "cached.safetensors": ("diffusion_models", "cached-url"),
                "missing.safetensors": ("diffusion_models", "missing-url"),
            }
            required = INSTALLER.OUTPUT_RESERVE_BYTES + 5 * 2**20
            with patch.object(INSTALLER, "model_remote_size", return_value=8 * 2**20) as size, patch.object(
                INSTALLER.shutil, "disk_usage"
            ) as disk:
                disk.return_value.free = required
                INSTALLER.check_model_disk_space(root / "ComfyUI", models, output)
                size.assert_called_once_with("missing-url")
                disk.return_value.free -= 1
                with self.assertRaisesRegex(RuntimeError, "Không đủ dung lượng"):
                    INSTALLER.check_model_disk_space(root / "ComfyUI", models, output)

    def test_reads_model_size_from_resolver_or_final_response(self):
        for headers, expected in [
            ("HTTP/1.1 302 Found\nX-Linked-Size: 5000\n\nHTTP/2 200\n", 5000),
            ("HTTP/1.1 302 Found\nContent-Length: 50\n\nHTTP/2 200\nContent-Length: 6000\n", 6000),
        ]:
            with self.subTest(expected=expected), patch.object(INSTALLER.subprocess, "run") as request:
                request.return_value.stdout = headers
                self.assertEqual(INSTALLER.model_remote_size("https://example.invalid/model"), expected)

    def test_checks_sageattention_before_installing_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            comfyui = Path(directory) / "ComfyUI"
            with patch.object(
                INSTALLER, "install_sageattention", side_effect=RuntimeError("Không tìm thấy wheel")
            ), patch.object(INSTALLER, "ensure_repository") as install_repo:
                with self.assertRaisesRegex(RuntimeError, "Không tìm thấy wheel"):
                    INSTALLER.ensure_environment(comfyui)
                install_repo.assert_not_called()
                self.assertFalse(comfyui.exists())

    def test_checks_kernel_again_after_installing_dependencies(self):
        with tempfile.TemporaryDirectory() as directory, patch.multiple(
            INSTALLER,
            install_sageattention=lambda _python: None,
            environment_files_ready=lambda _path: False,
            ensure_repository=lambda *args, **kwargs: None,
            ensure_ffmpeg=lambda: None,
            comfy_executable=lambda: "comfy",
        ), patch.object(INSTALLER, "sageattention_ready", return_value=False) as check:
            with self.assertRaisesRegex(RuntimeError, "sau khi cài dependencies"):
                INSTALLER.ensure_environment(Path(directory) / "ComfyUI")
            check.assert_called_once_with(INSTALLER.sys.executable)

    def test_downloads_three_models_concurrently(self):
        barrier = Barrier(3)

        def download(_url, destination):
            barrier.wait(timeout=5)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"0" * (2 * 1024 * 1024))
            return "downloaded"

        specs = {
            "vae.safetensors": ("vae", "url"),
            "text.safetensors": ("text_encoders", "url"),
            "wan.safetensors": ("diffusion_models", "url"),
        }
        with tempfile.TemporaryDirectory() as directory, patch.object(INSTALLER, "download", side_effect=download):
            result = INSTALLER.download_models(Path(directory), specs)
        self.assertEqual(result[0]["name"], "wan.safetensors")
        self.assertEqual({item["name"] for item in result}, specs.keys())

    def test_uses_hf_xet_for_huggingface_urls_and_aria2_with_stall_limits(self):
        parsed = INSTALLER.parse_huggingface_url(
            "https://huggingface.co/Comfy-Org/SCAIL-2/resolve/main/diffusion_models/wan2.1_14B_SCAIL_2_fp8_scaled.safetensors"
        )
        self.assertEqual(
            parsed,
            ("Comfy-Org/SCAIL-2", "main", "diffusion_models/wan2.1_14B_SCAIL_2_fp8_scaled.safetensors"),
        )
        aria = INSTALLER.build_download_command("https://example.invalid/m", Path("/tmp/m.part"), use_aria2=True)
        self.assertEqual(aria[0], "aria2c")
        self.assertIn("--lowest-speed-limit=64K", aria)
        self.assertIn("--timeout=20", aria)

        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory) / "wan.safetensors"
            with patch.object(INSTALLER, "hf_xet_available", return_value=True), patch.object(
                INSTALLER, "download_with_hf_xet", return_value="downloaded"
            ) as hf_fn:
                state = INSTALLER.download(
                    "https://huggingface.co/Comfy-Org/SCAIL-2/resolve/main/diffusion_models/wan.safetensors",
                    dest,
                )
            self.assertEqual(state, "downloaded")
            hf_fn.assert_called_once_with("Comfy-Org/SCAIL-2", "main", "diffusion_models/wan.safetensors", dest)

    def test_install_models_overlaps_sageattention_with_downloads_and_fails_fast_on_disk(self):
        barrier = Barrier(2)

        def fake_sage(_python):
            barrier.wait(timeout=5)

        def fake_download(_comfy, models, **_kwargs):
            barrier.wait(timeout=5)
            return [{"name": name, "directory": d, "path": name, "bytes": 1, "state": "downloaded", "url": u}
                    for name, (d, u) in models.items()]

        with tempfile.TemporaryDirectory() as directory:
            comfy = Path(directory) / "ComfyUI"
            out = Path(directory) / "out"
            out.mkdir()
            timings = {}
            with patch.multiple(
                INSTALLER,
                reexec_with_torch_python_if_available=lambda: None,
                environment_files_ready=lambda _c: True,
                check_model_disk_space=lambda *_a: 1024,
                install_sageattention=fake_sage,
                download_models=fake_download,
            ), patch.object(INSTALLER.shutil, "which", return_value="/usr/bin/aria2c"):
                res = INSTALLER.install_models(comfy, {"m.safetensors": ("vae", "https://example.invalid/m")}, out, timings)
            self.assertEqual(len(res), 1)

            with patch.multiple(
                INSTALLER,
                reexec_with_torch_python_if_available=lambda: None,
                environment_files_ready=lambda _c: True,
                check_model_disk_space=lambda *_a: (_ for _ in ()).throw(RuntimeError("Không đủ dung lượng")),
                install_sageattention=lambda _py: self.fail("should fail disk check before SageAttention"),
                download_models=lambda *_a, **_kw: self.fail("should fail disk check before download"),
            ), patch.object(INSTALLER.shutil, "which", return_value="/usr/bin/aria2c"):
                with self.assertRaisesRegex(RuntimeError, "Không đủ dung lượng"):
                    INSTALLER.install_models(comfy, {"m.safetensors": ("vae", "https://example.invalid/m")}, out, {})

    def test_only_retries_unfinished_repository_requirements(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            pending = repo / INSTALLER.PENDING_REQUIREMENTS
            with patch.object(INSTALLER, "install_requirements") as install, patch.object(INSTALLER, "run") as run:
                INSTALLER.ensure_repository("url", repo, missing=False)
                install.assert_not_called()
                pending.touch()
                INSTALLER.ensure_repository("url", repo, missing=False)
                install.assert_called_once_with(INSTALLER.sys.executable, repo)
                run.assert_not_called()
            self.assertFalse(pending.exists())

    def test_resolves_fp16_workflow_to_low_memory_fp8_model(self):
        workflow = {
            "nodes": [
                {"type": node_type, "widgets_values": [filename]}
                for node_type, filename in [
                    ("CheckpointLoaderSimple", "sam3.1_multiplex_fp16.safetensors"),
                    ("CLIPLoader", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
                    ("CLIPVisionLoader", "clip_vision_vit_h.safetensors"),
                    ("DiffusionModelLoaderKJ", "wan2.1_14B_SCAIL_2_fp16.safetensors"),
                    ("LoraLoaderModelOnly", "wan2.1_SCAIL_2_DPO_lora_bf16.safetensors"),
                    ("LoraLoaderModelOnly", "lightx2v_I2V_14B_480p_cfg_step_distill_rank256_bf16.safetensors"),
                    ("VAELoader", "wan_2.1_vae.safetensors"),
                ]
            ]
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "workflow.json"
            path.write_text(json.dumps(workflow), encoding="utf-8")
            models = INSTALLER.workflow_models(path)
        self.assertIn("wan2.1_14B_SCAIL_2_fp8_scaled.safetensors", models)
        self.assertNotIn("wan2.1_14B_SCAIL_2_fp16.safetensors", models)

    def test_selects_only_exact_matching_release_asset(self):
        filename = "sageattention-2.2.0+cu130.torch2.13.0.sm86-cp312-cp312-linux_x86_64.whl"
        url = f"https://github.com/{INSTALLER.SAGE_WHEEL_REPO}/releases/download/v1/{filename}"
        digest = "ab" * 32
        assets = [{"name": filename, "browser_download_url": url, "digest": f"sha256:{digest}"}]
        payload = json.dumps([{"assets": assets}]).encode()
        with patch.object(INSTALLER, "urlopen", side_effect=lambda *a, **k: BytesIO(payload)):
            self.assertEqual(INSTALLER.find_sage_wheel(filename), (url, digest))
            with self.assertRaisesRegex(RuntimeError, "Không tìm thấy wheel"):
                INSTALLER.find_sage_wheel(filename.replace("sm86", "sm89"))

    def test_tests_wheel_before_installing_it_into_main_environment(self):
        filename = "sageattention-test.whl"
        contents = b"fixture"

        def run(command):
            if command[0] == "curl":
                Path(command[command.index("--output") + 1]).write_bytes(contents)

        for staged_ok in (True, False):
            with self.subTest(staged_ok=staged_ok), (
                patch.object(INSTALLER, "sage_wheel_name", return_value=filename)
            ), patch.object(
                INSTALLER, "find_sage_wheel", return_value=("https://example.invalid/file.whl", sha256(contents).hexdigest())
            ), patch.object(INSTALLER, "run", side_effect=run) as commands, patch.object(
                INSTALLER, "sageattention_ready", side_effect=[False, staged_ok, True]
            ) as ready:
                if staged_ok:
                    INSTALLER.install_sageattention("python3")
                    self.assertIn("--force-reinstall", commands.call_args.args[0])
                    self.assertEqual(ready.call_count, 3)
                else:
                    with self.assertRaisesRegex(RuntimeError, "chọn instance khác"):
                        INSTALLER.install_sageattention("python3")
                    self.assertEqual(commands.call_count, 2)
                    self.assertIn("--target", commands.call_args.args[0])

    @patch.object(INSTALLER, "sageattention_ready", side_effect=[False, True])
    @patch.object(INSTALLER, "sage_wheel_name", return_value="sageattention-test.whl")
    @patch.object(INSTALLER, "find_sage_wheel", side_effect=RuntimeError("Không tìm thấy wheel"))
    @patch.object(INSTALLER, "find_nvcc", return_value="/usr/local/cuda/bin/nvcc")
    @patch.object(INSTALLER, "run")
    @patch.object(INSTALLER, "pip_install")
    @patch.object(INSTALLER.subprocess, "run")
    def test_builds_sageattention_from_source_when_wheel_missing(self, sub_run, pip_inst, run, _nvcc, _find, _name, _ready):
        sub_run.return_value.stdout = "[8, 9]"
        INSTALLER.install_sageattention("python3")
        pip_inst.assert_called_once()
        env = run.call_args.kwargs["env"]
        self.assertIn("-std=c++20", env["CXX_APPEND_FLAGS"])
        self.assertIn("-std=c++20", env["NVCC_APPEND_FLAGS"])
        self.assertEqual(env["TORCH_CUDA_ARCH_LIST"], "8.9")

    @patch.object(INSTALLER, "sageattention_ready", return_value=False)
    @patch.object(INSTALLER, "sage_wheel_name", return_value="sageattention-test.whl")
    @patch.object(INSTALLER, "find_sage_wheel", side_effect=RuntimeError("Không tìm thấy wheel"))
    @patch.object(INSTALLER, "find_nvcc", return_value=None)
    @patch.object(INSTALLER, "run")
    def test_missing_wheel_and_nvcc_stops_without_building(self, run, _nvcc, _find, _name, _ready):
        with self.assertRaisesRegex(RuntimeError, "chọn instance khác"):
            INSTALLER.install_sageattention("python3")
        run.assert_not_called()

    def test_find_sage_wheel_falls_back_to_html_when_api_lacks_asset(self):
        payload = json.dumps([{"assets": [{"name": "other.whl"}]}]).encode()
        expected = ("https://github.com/pixeloven/SageAttention-Wheels/releases/download/v1/target.whl", None)
        with patch.object(INSTALLER, "urlopen", side_effect=lambda *a, **k: BytesIO(payload)), patch.object(
            INSTALLER, "find_sage_wheel_from_releases_html", return_value=expected
        ) as html_lookup:
            self.assertEqual(INSTALLER.find_sage_wheel("target.whl"), expected)
            html_lookup.assert_called_once_with("target.whl")

    def test_preserves_hf_xet_stage_on_failure_and_counts_in_disk_space(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            comfy = root / "ComfyUI"
            models_dir = comfy / "models" / "vae"
            models_dir.mkdir(parents=True)
            out = root / "out"
            out.mkdir()
            dest = models_dir / "vae.safetensors"
            stage_dir = models_dir / ".hf-stage-vae.safetensors"
            cache_file = stage_dir / ".cache" / "huggingface" / "download" / "chunk.bin"
            cache_file.parent.mkdir(parents=True)
            cache_file.write_bytes(b"x" * (3 * 2**20))

            with patch.object(INSTALLER.subprocess, "run", side_effect=RuntimeError("network drop")):
                with self.assertRaisesRegex(RuntimeError, "network drop"):
                    INSTALLER.download_with_hf_xet("repo/id", "main", "vae.safetensors", dest)
            self.assertTrue(cache_file.is_file())

            required = INSTALLER.OUTPUT_RESERVE_BYTES + 5 * 2**20
            with patch.object(INSTALLER, "model_remote_size", return_value=8 * 2**20), patch.object(
                INSTALLER.shutil, "disk_usage"
            ) as disk:
                disk.return_value.free = required
                remaining = INSTALLER.check_model_disk_space(comfy, {"vae.safetensors": ("vae", "url")}, out)
            self.assertEqual(remaining, 5 * 2**20)

    def test_install_pending_python_packages_combines_comfy_cli_and_pins_torch(self):
        with tempfile.TemporaryDirectory() as directory:
            comfy = Path(directory) / "ComfyUI"
            node = comfy / "custom_nodes" / "ComfyUI-KJNodes"
            comfy.mkdir(parents=True)
            node.mkdir(parents=True)
            (comfy / "requirements.txt").write_text("einops\n", encoding="utf-8")
            (node / "requirements.txt").write_text("scipy\n", encoding="utf-8")
            (comfy / INSTALLER.PENDING_REQUIREMENTS).touch()
            (node / INSTALLER.PENDING_REQUIREMENTS).touch()

            recorded = []

            def fake_pip(_python, *args, **_kwargs):
                recorded.append(args)
                c_idx = args.index("-c")
                constraints_text = Path(args[c_idx + 1]).read_text(encoding="utf-8")
                self.assertIn("torch==2.6.0+cu124", constraints_text)
                self.assertIn("numpy<2.6", constraints_text)
                self.assertIn("numba>=0.64", constraints_text)

            with patch.object(INSTALLER, "comfy_executable", return_value=""), patch.object(
                INSTALLER, "_torch_constraint_lines", return_value=["torch==2.6.0+cu124"]
            ), patch.object(INSTALLER, "pip_install", side_effect=fake_pip):
                ran = INSTALLER._install_pending_python_packages(comfy)

            self.assertTrue(ran)
            self.assertEqual(len(recorded), 1)
            self.assertIn("comfy-cli>=1.24,<2", recorded[0])
            self.assertEqual(recorded[0].count("-r"), 2)
            self.assertFalse((comfy / INSTALLER.PENDING_REQUIREMENTS).exists())
            self.assertFalse((node / INSTALLER.PENDING_REQUIREMENTS).exists())

    def test_install_models_runs_tools_repos_and_python_bootstrap_in_parallel(self):
        barrier = Barrier(3)

        def fake_tools():
            barrier.wait(timeout=5)

        def fake_repos(_comfy):
            barrier.wait(timeout=5)

        def fake_torch(_py):
            barrier.wait(timeout=5)

        with tempfile.TemporaryDirectory() as directory:
            comfy = Path(directory) / "ComfyUI"
            out = Path(directory) / "out"
            out.mkdir()
            with patch.multiple(
                INSTALLER,
                reexec_with_torch_python_if_available=lambda: None,
                environment_files_ready=lambda _c: False,
                ensure_system_tools=fake_tools,
                _clone_all_repositories=fake_repos,
                ensure_torch=fake_torch,
                ensure_fast_install_tools=lambda _py: None,
                check_model_disk_space=lambda *_a: 0,
                _install_pending_python_packages=lambda _c: False,
                install_sageattention=lambda _py: None,
                download_models=lambda *_a, **_kw: [],
            ):
                res = INSTALLER.install_models(comfy, {"m.safetensors": ("vae", "https://example.invalid/m")}, out, {})
            self.assertEqual(res, [])


    def test_sync_repository_handles_non_empty_destination_with_custom_nodes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source-repo"
            source.mkdir()
            INSTALLER.subprocess.run(["git", "init", "-b", "master", str(source)], check=True, capture_output=True)
            INSTALLER.subprocess.run(["git", "-C", str(source), "config", "user.email", "t@example.com"], check=True)
            INSTALLER.subprocess.run(["git", "-C", str(source), "config", "user.name", "Test"], check=True)
            (source / "main.py").write_text("print('ok')\n", encoding="utf-8")
            (source / "custom_nodes").mkdir()
            (source / "custom_nodes" / "keep.txt").write_text("base\n", encoding="utf-8")
            INSTALLER.subprocess.run(["git", "-C", str(source), "add", "."], check=True)
            INSTALLER.subprocess.run(["git", "-C", str(source), "commit", "-m", "init"], check=True, capture_output=True)

            comfy = root / "ComfyUI"
            existing_node = comfy / "custom_nodes" / "ComfyUI-KJNodes"
            existing_node.mkdir(parents=True)
            (existing_node / "node.py").write_text("x = 1\n", encoding="utf-8")

            INSTALLER.sync_repository(str(source), comfy, missing=True)
            self.assertTrue((comfy / "main.py").is_file())
            self.assertTrue((comfy / "custom_nodes" / "keep.txt").is_file())
            self.assertTrue((existing_node / "node.py").is_file())
            self.assertTrue((comfy / INSTALLER.PENDING_REQUIREMENTS).is_file())

    def test_sync_repository_upgrades_single_tag_shallow_clone_to_head(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source-repo"
            source.mkdir()
            INSTALLER.subprocess.run(["git", "init", "-b", "master", str(source)], check=True, capture_output=True)
            INSTALLER.subprocess.run(["git", "-C", str(source), "config", "user.email", "t@example.com"], check=True)
            INSTALLER.subprocess.run(["git", "-C", str(source), "config", "user.name", "Test"], check=True)
            (source / "main.py").write_text("v1\n", encoding="utf-8")
            INSTALLER.subprocess.run(["git", "-C", str(source), "add", "."], check=True)
            INSTALLER.subprocess.run(["git", "-C", str(source), "commit", "-m", "v0.22.0"], check=True, capture_output=True)
            INSTALLER.subprocess.run(["git", "-C", str(source), "tag", "v0.22.0"], check=True)

            (source / "main.py").write_text("v2\n", encoding="utf-8")
            (source / "comfy_extras").mkdir()
            (source / "comfy_extras" / "nodes_scail.py").write_text("class SCAIL2ColoredMask: pass\n", encoding="utf-8")
            (source / "comfy_extras" / "nodes_sam3.py").write_text("class SAM3_VideoTrack: pass\n", encoding="utf-8")
            INSTALLER.subprocess.run(["git", "-C", str(source), "add", "."], check=True)
            INSTALLER.subprocess.run(["git", "-C", str(source), "commit", "-m", "v0.46.0"], check=True, capture_output=True)

            comfy = root / "ComfyUI"
            INSTALLER.subprocess.run(
                ["git", "clone", "--depth", "1", "--branch", "v0.22.0", f"file://{source}", str(comfy)],
                check=True, capture_output=True,
            )
            self.assertFalse(INSTALLER.scail2_comfyui_ready(comfy))

            INSTALLER.sync_repository(f"file://{source}", comfy, missing=True)
            self.assertEqual((comfy / "main.py").read_text(encoding="utf-8"), "v2\n")
            self.assertTrue(INSTALLER.scail2_comfyui_ready(comfy))

    def test_detects_outdated_comfyui_without_scail2_nodes_and_triggers_update(self):
        with tempfile.TemporaryDirectory() as directory:
            comfy = Path(directory) / "ComfyUI"
            comfy.mkdir()
            (comfy / "main.py").write_text("", encoding="utf-8")
            for name in INSTALLER.CUSTOM_NODES:
                node_dir = comfy / "custom_nodes" / name
                node_dir.mkdir(parents=True)
                (node_dir / "nodes.py").write_text("", encoding="utf-8")

            with patch.object(INSTALLER, "comfy_executable", return_value="comfy"), patch.object(
                INSTALLER.shutil, "which", return_value="/usr/bin/ffmpeg"
            ):
                self.assertFalse(INSTALLER.environment_files_ready(comfy))

                synced = []
                with patch.object(INSTALLER, "sync_repository", side_effect=lambda url, dst, missing: synced.append((url, dst, missing))):
                    INSTALLER._clone_all_repositories(comfy)
                self.assertEqual(synced, [("https://github.com/Comfy-Org/ComfyUI.git", comfy, True)])

                extras = comfy / "comfy_extras"
                extras.mkdir()
                (extras / "nodes_scail.py").write_text("class SCAIL2ColoredMask: pass\n", encoding="utf-8")
                (extras / "nodes_sam3.py").write_text("class SAM3_VideoTrack: pass\n", encoding="utf-8")
                self.assertTrue(INSTALLER.environment_files_ready(comfy))

    def test_v51_and_v52_20s_workflow_models_match_manifest(self):
        for filename in ("SCAIL2_V51_QUALITY_20S.json", "SCAIL2_V52_4090_20S.json", "SCAIL2_V53_4090_20S.json"):
            workflow = SCRIPT.parents[2] / "workflows" / filename
            models = INSTALLER.workflow_models(workflow)
            self.assertEqual(set(models), set(INSTALLER.MODEL_SPECS.keys()))

    def test_reuses_models_from_persistent_volume_cache_via_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            comfy = root / "ComfyUI"
            volume = root / "volume"
            cached_file = volume / "diffusion_models" / "wan.safetensors"
            cached_file.parent.mkdir(parents=True)
            cached_file.write_bytes(b"x" * (2 * 2**20))
            out = root / "out"
            out.mkdir()

            models = {
                "wan.safetensors": ("diffusion_models", "https://example.invalid/wan"),
                "vae.safetensors": ("vae", "https://example.invalid/vae"),
            }

            with patch.object(INSTALLER, "model_remote_size", return_value=3 * 2**20) as remote_size, patch.object(
                INSTALLER.shutil, "disk_usage"
            ) as disk:
                disk.return_value.free = INSTALLER.OUTPUT_RESERVE_BYTES + 10 * 2**20
                remaining = INSTALLER.check_model_disk_space(comfy, models, out, cache_dir=str(volume))
            self.assertEqual(remaining, 3 * 2**20)
            remote_size.assert_called_once_with("https://example.invalid/vae")
            comfy_wan = comfy / "models" / "diffusion_models" / "wan.safetensors"
            self.assertTrue(comfy_wan.is_symlink())
            self.assertEqual(comfy_wan.resolve(), cached_file.resolve())

            downloaded_targets = []

            def fake_download(_url, destination):
                downloaded_targets.append(destination)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(b"y" * (2 * 2**20))
                return "downloaded"

            with patch.object(INSTALLER, "download", side_effect=fake_download):
                results = INSTALLER.download_models(comfy, models, cache_dir=str(volume))

            by_name = {item["name"]: item for item in results}
            self.assertEqual(by_name["wan.safetensors"]["state"], "volume_cached")
            self.assertEqual(by_name["vae.safetensors"]["state"], "downloaded")
            self.assertEqual(downloaded_targets, [volume / "vae" / "vae.safetensors"])
            comfy_vae = comfy / "models" / "vae" / "vae.safetensors"
            self.assertTrue(comfy_vae.is_symlink())
            self.assertEqual(comfy_vae.resolve(), (volume / "vae" / "vae.safetensors").resolve())


if __name__ == "__main__":
    unittest.main()
