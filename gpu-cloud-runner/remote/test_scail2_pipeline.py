import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).with_name("scail2_pipeline.py")
SPEC = importlib.util.spec_from_file_location("scail2_pipeline", SCRIPT)
PIPELINE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PIPELINE)
WORKFLOW = SCRIPT.parents[2] / "workflows" / "22_v4.6_full_15s_fast_low_memory.json"


class Scail2PipelineTest(unittest.TestCase):
    @patch.object(PIPELINE, "server_ready", return_value=True)
    @patch.object(PIPELINE, "get_history", return_value={"status": {"completed": True, "status_str": "success"}})
    def test_recovers_completed_job_after_websocket_disconnect(self, _history, _ready):
        self.assertTrue(PIPELINE.recover_disconnected_job(8189, "prompt-1", timeout=1))

    @patch.object(PIPELINE, "server_ready", return_value=False)
    def test_reports_unrecoverable_disconnect_when_server_died(self, _ready):
        self.assertFalse(PIPELINE.recover_disconnected_job(8189, "prompt-1", timeout=1))

    def test_ffmpeg_preserves_source_audio(self):
        command = PIPELINE.build_ffmpeg_command(Path("in.mp4"), Path("out.mp4"), True)
        self.assertIn("0:a:0", command)
        self.assertIn("apad", command)
        self.assertNotIn("anullsrc=channel_layout=stereo:sample_rate=48000", command)

    def test_ffmpeg_adds_silent_audio_when_source_has_none(self):
        command = PIPELINE.build_ffmpeg_command(Path("in.mp4"), Path("out.mp4"), False)
        self.assertIn("anullsrc=channel_layout=stereo:sample_rate=48000", command)
        self.assertIn("1:a:0", command)
        self.assertIn("aac", command)

    def test_patches_known_input_and_output_nodes(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "run.json"
            PIPELINE.patch_workflow(
                WORKFLOW,
                destination,
                "gpu-cloud-runner/job/reference.png",
                "gpu-cloud-runner/job/driving.mp4",
                "gpu-cloud-runner/job/result",
                "sageattn_qk_int8_pv_fp16_cuda",
            )
            workflow = json.loads(destination.read_text(encoding="utf-8"))
            nodes = {node["id"]: node for node in workflow["nodes"]}
            self.assertEqual(nodes[42]["widgets_values"][0], "gpu-cloud-runner/job/reference.png")
            self.assertEqual(nodes[41]["widgets_values"]["video"], "gpu-cloud-runner/job/driving.mp4")
            self.assertEqual(nodes[41]["widgets_values"]["force_rate"], 30.0)
            self.assertEqual(nodes[41]["widgets_values"]["frame_load_cap"], 450)
            force_rate = next(item for item in nodes[41]["inputs"] if item["name"] == "force_rate")
            self.assertIsNone(force_rate["link"])
            self.assertNotIn(52, [link[0] for link in workflow["links"]])
            self.assertEqual(nodes[44]["widgets_values"]["filename_prefix"], "gpu-cloud-runner/job/result")
            self.assertTrue(nodes[44]["widgets_values"]["no_preview"])
            self.assertEqual(nodes[44]["inputs"][0]["link"], 63)
            self.assertEqual(next(link for link in workflow["links"] if link[0] == 63)[1:5], [48, 0, 44, 0])
            self.assertNotIn(64, [link[0] for link in workflow["links"]])
            self.assertEqual(nodes[16]["widgets_values"][0], PIPELINE.LOW_MEMORY_MODEL)
            self.assertEqual(nodes[16]["widgets_values"][4], "sageattn_qk_int8_pv_fp16_cuda")
            self.assertEqual(nodes[21]["widgets_values"][6], 453)
            self.assertEqual(nodes[48]["widgets_values"], [0, 450])
            self.assertEqual(nodes[50]["widgets_values"], [449, 1])
            self.assertEqual(next(item for item in nodes[1]["inputs"] if item["name"] == "video")["link"], 71)
            self.assertEqual(next(link for link in workflow["links"] if link[0] == 71), [71, 54, 0, 1, 0, "IMAGE"])

    def test_upscale_runs_after_comfyui_at_fixed_output_size(self):
        command = PIPELINE.build_upscale_command(Path("native.mp4"), Path("final.mp4"))
        video_filter = command[command.index("-vf") + 1]
        self.assertIn("scale=1080:1920", video_filter)
        self.assertIn("crop=1080:1920", video_filter)
        self.assertIn("0:a?", command)

    def test_can_patch_an_already_low_memory_workflow(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "first.json"
            second = Path(directory) / "second.json"
            PIPELINE.patch_workflow(WORKFLOW, first, "a.png", "b.mp4", "first", "sage-mode")
            PIPELINE.patch_workflow(first, second, "c.png", "d.mp4", "second", "sage-mode")
            nodes = {node["id"]: node for node in json.loads(second.read_text())["nodes"]}
            self.assertEqual(nodes[44]["inputs"][0]["link"], 63)
            self.assertIsNone(nodes[49]["inputs"][0]["link"])
            self.assertEqual(nodes[21]["widgets_values"][6], 453)
            self.assertEqual(next(item for item in nodes[1]["inputs"] if item["name"] == "video")["link"], 71)

    def test_normalization_caps_video_at_15_seconds_without_padding_short_clips(self):
        command = PIPELINE.build_ffmpeg_command(Path("in.mp4"), Path("out.mp4"), True)
        self.assertEqual(command[command.index("-frames:v") + 1], "450")
        self.assertNotIn("tpad", command[command.index("-vf") + 1])

    def test_20_second_preset_retains_its_frame_cap_and_native_bound(self):
        source = WORKFLOW.with_name("22_v4.6_full_20s_fast_low_memory.json")
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "run.json"
            cap = PIPELINE.patch_workflow(source, destination, "a.png", "b.mp4", "result", "sage-mode")
            graph = json.loads(destination.read_text())
            nodes = {node["id"]: node for node in graph["nodes"]}
            self.assertEqual(cap, 600)
            self.assertEqual(nodes[36]["widgets_values"][0], 704)
            self.assertEqual(nodes[21]["widgets_values"][6], 601)
            self.assertEqual(nodes[50]["widgets_values"], [599, 1])
            self.assertEqual(nodes[48]["widgets_values"], [0, 600])
            self.assertIn([67, 51, 0, 1, 0, "IMAGE"], graph["links"])
            self.assertIn([63, 48, 0, 44, 0, "IMAGE"], graph["links"])
            command = PIPELINE.build_ffmpeg_command(Path("in.mp4"), Path("out.mp4"), True, cap)
            self.assertEqual(command[command.index("-frames:v") + 1], "600")

    def test_v51_20s_workflow_preserves_auto_sage_decode_height_and_handles_missing_node49(self):
        source = WORKFLOW.with_name("SCAIL2_V51_QUALITY_20S.json")
        decode_height, output_prefix = PIPELINE.workflow_runtime_options(source)
        self.assertEqual(decode_height, 928)
        self.assertEqual(output_prefix, "SCAIL2_V51_QUALITY_20S")

        with tempfile.TemporaryDirectory() as directory:
            ampere_out = Path(directory) / "ampere.json"
            cap = PIPELINE.patch_workflow(
                source, ampere_out, "ref.png", "drive.mp4", "job/SCAIL2_V51_QUALITY_20S",
                sage_attention_mode=None, torch_compile=False,
            )
            self.assertEqual(cap, 600)
            ampere_graph = json.loads(ampere_out.read_text(encoding="utf-8"))
            ampere_nodes = {node["id"]: node for node in ampere_graph["nodes"]}
            self.assertNotIn(49, ampere_nodes)
            self.assertEqual(ampere_nodes[16]["widgets_values"][4], "auto")
            self.assertEqual(ampere_nodes[36]["widgets_values"][0], 512)
            self.assertEqual(ampere_nodes[53]["widgets_values"][0], 928)
            self.assertEqual(ampere_nodes[41]["widgets_values"]["custom_height"], 928)
            self.assertEqual(ampere_nodes[44]["inputs"][0]["link"], 63)
            self.assertEqual(ampere_nodes[54]["mode"], 4)
            self.assertIsNone(ampere_nodes[54]["inputs"][0]["link"])
            self.assertEqual(ampere_nodes[11]["inputs"][0]["link"], 69)
            self.assertIn([69, 29, 0, 11, 0, "MODEL"], ampere_graph["links"])
            self.assertNotIn(68, [link[0] for link in ampere_graph["links"]])

            # Re-patching an already bypassed workflow remains idempotent.
            ampere_repatched = Path(directory) / "ampere_repatched.json"
            PIPELINE.patch_workflow(
                ampere_out, ampere_repatched, "ref2.png", "drive2.mp4", "job/SCAIL2_V51_QUALITY_20S",
                sage_attention_mode=None, torch_compile=False,
            )
            repatched_nodes = {node["id"]: node for node in json.loads(ampere_repatched.read_text())["nodes"]}
            self.assertEqual(repatched_nodes[11]["inputs"][0]["link"], 69)

            ada_out = Path(directory) / "ada.json"
            PIPELINE.patch_workflow(
                source, ada_out, "ref.png", "drive.mp4", "job/SCAIL2_V51_QUALITY_20S",
                sage_attention_mode=None, torch_compile=True,
            )
            ada_graph = json.loads(ada_out.read_text(encoding="utf-8"))
            ada_nodes = {node["id"]: node for node in ada_graph["nodes"]}
            self.assertEqual(ada_nodes[54]["mode"], 0)
            self.assertEqual(ada_nodes[54]["inputs"][0]["link"], 68)
            self.assertEqual(ada_nodes[11]["inputs"][0]["link"], 69)
            self.assertIn([69, 54, 0, 11, 0, "MODEL"], ada_graph["links"])

        command = PIPELINE.build_ffmpeg_command(Path("in.mp4"), Path("out.mp4"), True, 600, decode_height=928)
        vf = command[command.index("-vf") + 1]
        self.assertIn("min(928,ih)", vf)
        self.assertNotIn("704", vf)

    def test_configure_15s_does_not_clobber_nodes_53_54_when_present(self):
        source = WORKFLOW.with_name("SCAIL2_V52_4090_20S.json")
        workflow = json.loads(source.read_text(encoding="utf-8"))
        PIPELINE.configure_15_second_duration(workflow)
        nodes = {node["id"]: node for node in workflow["nodes"]}
        self.assertEqual(nodes[53]["type"], "PrimitiveInt")
        self.assertEqual(nodes[54]["type"], "TorchCompileModelAdvanced")
        self.assertEqual(nodes[21]["widgets_values"][6], 453)
        self.assertEqual(nodes[48]["widgets_values"], [0, 450])

    def test_shorter_video_keeps_exact_duration_and_valid_4n_plus_1_guard(self):
        source = WORKFLOW.with_name("SCAIL2_V52_4090_20S.json")
        with tempfile.TemporaryDirectory() as directory:
            # 12s (360 frames) -> guard 1 -> 361 guarded -> trim [0, 360]
            out_12s = Path(directory) / "run_12s.json"
            cap_12s = PIPELINE.patch_workflow(
                source, out_12s, "ref.png", "drive.mp4", "job/res",
                sage_attention_mode="sage-mode", target_frames=360,
            )
            self.assertEqual(cap_12s, 360)
            graph_12s = json.loads(out_12s.read_text(encoding="utf-8"))
            nodes_12s = {node["id"]: node for node in graph_12s["nodes"]}
            self.assertEqual(nodes_12s[41]["widgets_values"]["frame_load_cap"], 360)
            self.assertEqual(nodes_12s[50]["widgets_values"], [359, 1])
            self.assertEqual(nodes_12s[21]["widgets_values"][6], 361)
            self.assertEqual(nodes_12s[48]["widgets_values"], [0, 360])
            self.assertIn([67, 51, 0, 1, 0, "IMAGE"], graph_12s["links"])

            # 361 frames (already 4n+1) -> guard 0 -> direct 35 -> 1
            out_361 = Path(directory) / "run_361.json"
            PIPELINE.patch_workflow(
                source, out_361, "ref.png", "drive.mp4", "job/res",
                sage_attention_mode="sage-mode", target_frames=361,
            )
            graph_361 = json.loads(out_361.read_text(encoding="utf-8"))
            nodes_361 = {node["id"]: node for node in graph_361["nodes"]}
            self.assertEqual(nodes_361[21]["widgets_values"][6], 361)
            self.assertEqual(nodes_361[48]["widgets_values"], [0, 361])
            fit_link_361 = next(item for item in nodes_361[1]["inputs"] if item["name"] == "video")["link"]
            self.assertEqual(next(link for link in graph_361["links"] if link[0] == fit_link_361)[1], 35)

            # 363 frames -> guard 2 -> 365 guarded -> 51 -> extra -> 1
            out_363 = Path(directory) / "run_363.json"
            PIPELINE.patch_workflow(
                source, out_363, "ref.png", "drive.mp4", "job/res",
                sage_attention_mode="sage-mode", target_frames=363,
            )
            graph_363 = json.loads(out_363.read_text(encoding="utf-8"))
            nodes_363 = {node["id"]: node for node in graph_363["nodes"]}
            self.assertEqual(nodes_363[50]["widgets_values"], [362, 1])
            self.assertEqual(nodes_363[21]["widgets_values"][6], 365)
            self.assertEqual(nodes_363[48]["widgets_values"], [0, 363])
            fit_link_363 = next(item for item in nodes_363[1]["inputs"] if item["name"] == "video")["link"]
            fit_src_363 = next(link for link in graph_363["links"] if link[0] == fit_link_363)[1]
            self.assertEqual(nodes_363[fit_src_363]["type"], "ImageBatch")
            self.assertNotIn(fit_src_363, {53, 54})

            # Over-limit (e.g. 900 frames) caps at 600
            out_900 = Path(directory) / "run_900.json"
            cap_900 = PIPELINE.patch_workflow(
                source, out_900, "ref.png", "drive.mp4", "job/res",
                sage_attention_mode="sage-mode", target_frames=900,
            )
            self.assertEqual(cap_900, 600)

    def test_v51_quality_20s_workflow_settings_and_12s_dynamic_duration(self):
        source = WORKFLOW.with_name("SCAIL2_V51_QUALITY_20S.json")
        self.assertEqual(PIPELINE.workflow_frame_cap(source), 600)
        decode_height, output_prefix = PIPELINE.workflow_runtime_options(source)
        self.assertEqual(decode_height, 928)
        self.assertEqual(output_prefix, "SCAIL2_V51_QUALITY_20S")

        with tempfile.TemporaryDirectory() as directory:
            out_12s = Path(directory) / "v51_12s.json"
            cap = PIPELINE.patch_workflow(
                source, out_12s, "ref.png", "drive.mp4", "job/SCAIL2_V51_QUALITY_20S",
                sage_attention_mode=None, torch_compile=False, target_frames=360,
            )
            self.assertEqual(cap, 360)
            graph = json.loads(out_12s.read_text(encoding="utf-8"))
            nodes = {node["id"]: node for node in graph["nodes"]}
            self.assertNotIn(49, nodes)
            self.assertEqual(nodes[16]["widgets_values"][4], "auto")
            self.assertEqual(nodes[29]["widgets_values"][1], 0.8)
            self.assertEqual(nodes[45]["widgets_values"][1], 6)
            self.assertEqual(nodes[36]["widgets_values"][0], 512)
            self.assertEqual(nodes[53]["widgets_values"][0], 928)
            self.assertEqual(nodes[41]["widgets_values"]["custom_height"], 928)
            self.assertEqual(nodes[41]["widgets_values"]["frame_load_cap"], 360)
            self.assertEqual(nodes[50]["widgets_values"], [359, 1])
            self.assertEqual(nodes[21]["widgets_values"][6], 361)
            self.assertEqual(nodes[48]["widgets_values"], [0, 360])
            self.assertEqual(nodes[54]["mode"], 4)
            self.assertIsNone(nodes[54]["inputs"][0]["link"])
            self.assertIn([69, 29, 0, 11, 0, "MODEL"], graph["links"])

        command = PIPELINE.build_ffmpeg_command(Path("in.mp4"), Path("out.mp4"), True, 600, decode_height=928)
        vf = command[command.index("-vf") + 1]
        self.assertIn("min(928,ih)", vf)
        self.assertNotIn("tpad", vf)

    def test_v52_4090_20s_workflow_settings_preserves_float_force_rate_and_adapts_per_gpu(self):
        source = WORKFLOW.with_name("SCAIL2_V52_4090_20S.json")
        self.assertEqual(PIPELINE.workflow_frame_cap(source), 600)
        decode_height, output_prefix = PIPELINE.workflow_runtime_options(source)
        self.assertEqual(decode_height, 928)
        self.assertEqual(output_prefix, "SCAIL2_V52_4090_20S")

        with tempfile.TemporaryDirectory() as directory:
            # RTX 4090 (SM 8.9): fp8++ SageAttention + TorchCompile enabled + 12s dynamic frames
            ada_out = Path(directory) / "v52_ada_12s.json"
            with patch.object(PIPELINE, "detect_sage_attention_mode", return_value="sageattn_qk_int8_pv_fp8_cuda++"):
                cap = PIPELINE.patch_workflow(
                    source, ada_out, "ref.png", "drive.mp4", "job/SCAIL2_V52_4090_20S",
                    sage_attention_mode=None, torch_compile=True, target_frames=360,
                )
            self.assertEqual(cap, 360)
            ada_graph = json.loads(ada_out.read_text(encoding="utf-8"))
            ada_nodes = {node["id"]: node for node in ada_graph["nodes"]}
            self.assertEqual(ada_nodes[16]["widgets_values"][4], "sageattn_qk_int8_pv_fp8_cuda++")
            self.assertEqual(ada_nodes[54]["mode"], 0)
            self.assertEqual(ada_nodes[54]["inputs"][0]["link"], 68)
            self.assertEqual(ada_nodes[21]["widgets_values"][6:9], [361, 85, 9])
            self.assertEqual(ada_nodes[48]["widgets_values"], [0, 360])
            self.assertEqual(ada_nodes[44]["widgets_values"]["crf"], 6)
            force_rate_in = next(item for item in ada_nodes[41]["inputs"] if item["name"] == "force_rate")
            self.assertEqual(force_rate_in["link"], 70)
            self.assertIn([70, 20, 1, 41, 3, "FLOAT"], ada_graph["links"])

            # Non-Ada fallback (3090/A5000/A10): fp16 SageAttention + TorchCompile bypassed
            ampere_out = Path(directory) / "v52_ampere.json"
            with patch.object(PIPELINE, "detect_sage_attention_mode", return_value="sageattn_qk_int8_pv_fp16_cuda"):
                PIPELINE.patch_workflow(
                    source, ampere_out, "ref.png", "drive.mp4", "job/SCAIL2_V52_4090_20S",
                    sage_attention_mode=None, torch_compile=False, target_frames=363,
                )
            ampere_graph = json.loads(ampere_out.read_text(encoding="utf-8"))
            ampere_nodes = {node["id"]: node for node in ampere_graph["nodes"]}
            self.assertEqual(ampere_nodes[16]["widgets_values"][4], "sageattn_qk_int8_pv_fp16_cuda")
            self.assertEqual(ampere_nodes[54]["mode"], 4)
            self.assertIsNone(ampere_nodes[54]["inputs"][0]["link"])
            self.assertEqual(ampere_nodes[21]["widgets_values"][6], 365)
            self.assertEqual(ampere_nodes[48]["widgets_values"], [0, 363])

    def test_v53_4090_20s_supports_dual_and_single_reference_images(self):
        source = WORKFLOW.with_name("SCAIL2_V53_4090_20S.json")
        self.assertEqual(PIPELINE.workflow_frame_cap(source), 600)
        decode_height, output_prefix = PIPELINE.workflow_runtime_options(source)
        self.assertEqual(decode_height, 928)
        self.assertEqual(output_prefix, "SCAIL2_V53_4090_20S")

        with tempfile.TemporaryDirectory() as directory:
            dual_out = Path(directory) / "v53_dual.json"
            with patch.object(PIPELINE, "detect_sage_attention_mode", return_value="sageattn_qk_int8_pv_fp8_cuda++"):
                cap = PIPELINE.patch_workflow(
                    source, dual_out, "full_body.png", "drive.mp4", "job/SCAIL2_V53_4090_20S",
                    sage_attention_mode=None, torch_compile=True, target_frames=360,
                    face_image_name="face_closeup.png",
                )
            self.assertEqual(cap, 360)
            dual_graph = json.loads(dual_out.read_text(encoding="utf-8"))
            dual_nodes = {node["id"]: node for node in dual_graph["nodes"]}
            self.assertEqual(dual_nodes[42]["widgets_values"][0], "full_body.png")
            self.assertEqual(dual_nodes[55]["widgets_values"][0], "face_closeup.png")
            self.assertEqual(dual_nodes[55]["mode"], 0)
            self.assertEqual(dual_nodes[34]["widgets_values"], [1, 1])
            self.assertEqual(dual_nodes[21]["widgets_values"][5], "context_sampling")
            self.assertEqual(dual_nodes[21]["widgets_values"][6], 361)
            self.assertEqual(dual_nodes[48]["widgets_values"], [0, 360])
            self.assertIn([71, 55, 0, 34, 1, "IMAGE"], dual_graph["links"])

            # Without close-up image: bypass node 55 and reset reference_count = 0.
            single_out = Path(directory) / "v53_single.json"
            with patch.object(PIPELINE, "detect_sage_attention_mode", return_value="sageattn_qk_int8_pv_fp8_cuda++"):
                PIPELINE.patch_workflow(
                    source, single_out, "full_body.png", "drive.mp4", "job/SCAIL2_V53_4090_20S",
                    sage_attention_mode=None, torch_compile=True, target_frames=360,
                    face_image_name=None,
                )
            single_graph = json.loads(single_out.read_text(encoding="utf-8"))
            single_nodes = {node["id"]: node for node in single_graph["nodes"]}
            self.assertEqual(single_nodes[55]["mode"], 4)
            self.assertEqual(single_nodes[34]["widgets_values"], [1, 0])
            ref_1 = next(item for item in single_nodes[34]["inputs"] if item["name"] == "reference_1")
            self.assertIsNone(ref_1["link"])
            self.assertNotIn(71, [link[0] for link in single_graph["links"]])

        with patch("sys.argv", [
            "scail2_pipeline.py", "--comfyui", "/c", "--workflow", "/w.json",
            "--image", "body.png", "face.png", "--video", "v.mp4", "--output-dir", "/o",
        ]):
            parsed = PIPELINE.parse_args()
            self.assertEqual(parsed.image, ["body.png", "face.png"])

    def test_rejects_wrong_node_type(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "bad.json"
            destination = Path(directory) / "run.json"
            workflow = json.loads(WORKFLOW.read_text(encoding="utf-8"))
            next(node for node in workflow["nodes"] if node["id"] == 42)["type"] = "WrongNode"
            source.write_text(json.dumps(workflow), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "Node 42 phải là LoadImage"):
                PIPELINE.patch_workflow(source, destination, "a.png", "b.mp4", "result", "sageattn_qk_int8_pv_fp16_cuda")

    def test_build_comfyui_command_sets_sage_mmap_pinned_and_vram_reserve_for_24gb(self):
        cmd_24gb = PIPELINE.build_comfyui_command(Path("/workspace/ComfyUI"), 8189, vram_gib=22.5)
        self.assertIn("--mmap-torch-files", cmd_24gb)
        self.assertIn("--disable-pinned-memory", cmd_24gb)
        self.assertIn("--use-sage-attention", cmd_24gb)
        self.assertIn("--reserve-vram", cmd_24gb)
        self.assertEqual(cmd_24gb[cmd_24gb.index("--reserve-vram") + 1], "1.5")

        cmd_96gb = PIPELINE.build_comfyui_command(Path("/workspace/ComfyUI"), 8189, vram_gib=96.0)
        self.assertIn("--use-sage-attention", cmd_96gb)
        self.assertNotIn("--reserve-vram", cmd_96gb)

    def test_build_comfyui_env_configures_persistent_compile_cache_and_expandable_segments(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            comfy = root / "ComfyUI"
            comfy.mkdir()
            volume = root / "volume"
            volume.mkdir()

            with patch.dict(PIPELINE.os.environ, {}, clear=True):
                env_vol = PIPELINE.build_comfyui_env(comfy, cache_dir=str(volume))
                self.assertIn("expandable_segments:True", env_vol["PYTORCH_CUDA_ALLOC_CONF"])
                self.assertEqual(env_vol["TORCHINDUCTOR_FX_GRAPH_CACHE"], "1")
                self.assertEqual(env_vol["TORCHINDUCTOR_CACHE_DIR"], str(volume / ".scail2-compile-cache" / "inductor"))
                self.assertEqual(env_vol["TRITON_CACHE_DIR"], str(volume / ".scail2-compile-cache" / "triton"))
                self.assertTrue(Path(env_vol["TORCHINDUCTOR_CACHE_DIR"]).is_dir())
                self.assertTrue(Path(env_vol["TRITON_CACHE_DIR"]).is_dir())

                env_local = PIPELINE.build_comfyui_env(comfy, cache_dir="")
                expected_local = comfy.resolve().parent / ".scail2-compile-cache"
                self.assertEqual(env_local["TORCHINDUCTOR_CACHE_DIR"], str(expected_local / "inductor"))
                self.assertEqual(env_local["TRITON_CACHE_DIR"], str(expected_local / "triton"))

    def test_installation_ready_links_models_from_persistent_volume(self):
        installer_spec = importlib.util.spec_from_file_location(
            "scail2_installer", SCRIPT.with_name("scail2_installer.py")
        )
        installer_mod = importlib.util.module_from_spec(installer_spec)
        installer_spec.loader.exec_module(installer_mod)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            comfy = root / "ComfyUI"
            volume = root / "volume"
            for name, (subdir, _url) in installer_mod.MODEL_SPECS.items():
                cached = volume / subdir / name
                cached.parent.mkdir(parents=True, exist_ok=True)
                cached.write_bytes(b"z" * (2 * 2**20))

            with patch.dict(installer_mod.os.environ, {"SCAIL2_MODEL_CACHE": str(volume)}), patch.object(
                installer_mod, "environment_files_ready", return_value=True
            ), patch.object(installer_mod, "sageattention_ready", return_value=True):
                self.assertTrue(PIPELINE.installation_ready(comfy, installer_mod))

            for name, (subdir, _url) in installer_mod.MODEL_SPECS.items():
                self.assertTrue((comfy / "models" / subdir / name).is_symlink())

    def test_parses_upscale_arguments_and_builds_rtx_and_relayvsr_commands(self):
        with patch("sys.argv", [
            "scail2_pipeline.py", "--comfyui", "/c", "--workflow", "/w.json",
            "--image", "body.png", "--video", "v.mp4", "--output-dir", "/o",
            "--upscale-preset", "rtx_vsr_upscale",
            "--upscale-rtx-quality", "high",
            "--upscale-rtx-size", "portrait",
            "--upscale-rtx-sharpen",
        ]):
            parsed = PIPELINE.parse_args()
            self.assertEqual(parsed.upscale_preset, "rtx_vsr_upscale")
            self.assertEqual(parsed.upscale_rtx_quality, "high")
            self.assertEqual(parsed.upscale_rtx_size, "portrait")
            self.assertTrue(parsed.upscale_rtx_sharpen)

        cmd = PIPELINE.build_rtx_vsr_command(
            SCRIPT.parent,
            [Path("/tmp/in.mp4")],
            Path("/tmp/stage"),
            quality="high",
            size="portrait",
            sharpen=True,
        )
        self.assertIn("--quality", cmd)
        self.assertEqual(cmd[cmd.index("--quality") + 1], "high")
        self.assertEqual(cmd[cmd.index("--size") + 1], "portrait")
        self.assertIn("--sharpen", cmd)

        argv = PIPELINE.build_relayvsr_argv(
            "relayvsr_x2_int8_convrot",
            Path("/workspace/ComfyUI"),
            [Path("/tmp/in.mp4")],
            Path("/tmp/stage"),
            short_edge=1080,
            preserve_native=True,
            port=8189,
        )
        self.assertEqual(argv[argv.index("--preset") + 1], "relayvsr_x2_int8_convrot")
        self.assertEqual(argv[argv.index("--short-edge") + 1], "1080")
        self.assertIn("--preserve-native", argv)

    def test_select_primary_native_videos_skips_silent_intermediate(self):
        videos = [
            Path("/tmp/SCAIL2_00001_.mp4"),
            Path("/tmp/SCAIL2_00001_-audio.mp4"),
            Path("/tmp/SCAIL2_00002_.mp4"),
        ]
        self.assertEqual(
            PIPELINE.select_primary_native_videos(videos),
            [Path("/tmp/SCAIL2_00001_-audio.mp4"), Path("/tmp/SCAIL2_00002_.mp4")],
        )

    def test_run_post_upscale_supports_none_and_rtx_vsr(self):
        installer_spec = importlib.util.spec_from_file_location(
            "scail2_installer", SCRIPT.with_name("scail2_installer.py")
        )
        installer_mod = importlib.util.module_from_spec(installer_spec)
        installer_spec.loader.exec_module(installer_mod)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            native = root / "native" / "SCAIL2_00001_-audio.mp4"
            native.parent.mkdir(parents=True)
            native.write_bytes(b"native-mp4")

            # Mode: none (keep native 512x928)
            out_none = root / "out_none"
            out_none.mkdir()
            args_none = type("Args", (), {"upscale_preset": "none", "fps": 30, "rife_fps": 0.0})()
            videos_none, report_none, rife_none = PIPELINE.run_post_upscale(
                args_none, root / "ComfyUI", [native], out_none, SCRIPT.parent, installer_mod, {}
            )
            self.assertIsNone(report_none)
            self.assertIsNone(rife_none)
            self.assertEqual([p.name for p in videos_none], ["SCAIL2_00001_-audio.mp4"])
            self.assertTrue((out_none / "SCAIL2_00001_-audio.mp4").is_file())

            # Mode: rtx_vsr_upscale (keeps native + adds upscaled output)
            out_rtx = root / "out_rtx"
            out_rtx.mkdir()
            args_rtx = type("Args", (), {
                "upscale_preset": "rtx_vsr_upscale",
                "upscale_rtx_quality": "ultra",
                "upscale_rtx_size": "short-edge",
                "upscale_rtx_sharpen": False,
                "fps": 30,
                "rife_fps": 0.0,
                "port": 8189,
            })()

            def fake_rtx(_script_dir, _inputs, stage_dir, **_kw):
                upscaled = Path(stage_dir) / "SCAIL2_00001_-audio_rtx-vsr.mp4"
                upscaled.write_bytes(b"upscaled-mp4")
                return {"upscaler": "NVIDIA RTX Video Super Resolution", "outputs": [upscaled.name]}

            with patch.object(PIPELINE, "run_rtx_vsr_auto_upscale", side_effect=fake_rtx), patch(
                "relayvsr_upscale_pipeline.release_local_cuda_cache"
            ), patch("relayvsr_upscale_pipeline.verify_available_vram"):
                videos_rtx, report_rtx, rife_rtx = PIPELINE.run_post_upscale(
                    args_rtx, root / "ComfyUI", [native], out_rtx, SCRIPT.parent, installer_mod, {}
                )
            self.assertIsNone(rife_rtx)
            self.assertEqual(
                [p.name for p in videos_rtx],
                ["SCAIL2_00001_-audio.mp4", "SCAIL2_00001_-audio_rtx-vsr.mp4"],
            )
            self.assertEqual(report_rtx["upscaler"], "NVIDIA RTX Video Super Resolution")
            self.assertTrue((out_rtx / "SCAIL2_00001_-audio_rtx-vsr.mp4").is_file())

    def test_v53_fast_patches_16fps_4steps_lightx2v_and_chains_rife_before_rtx_vsr(self):
        with patch("sys.argv", [
            "scail2_pipeline.py", "--comfyui", "/c", "--workflow", "/w.json",
            "--image", "body.png", "--video", "v.mp4", "--output-dir", "/o",
            "--fps", "16", "--steps", "4", "--lightx2v-strength", "1.0",
            "--rife-fps", "30", "--upscale-preset", "rtx_vsr_upscale",
        ]):
            parsed = PIPELINE.parse_args()
            self.assertEqual(parsed.fps, 16)
            self.assertEqual(parsed.steps, 4)
            self.assertEqual(parsed.lightx2v_strength, 1.0)
            self.assertEqual(parsed.rife_fps, 30.0)
            self.assertEqual(parsed.upscale_preset, "rtx_vsr_upscale")

        v53_source = WORKFLOW.with_name("SCAIL2_V53_4090_20S.json")
        self.assertEqual(PIPELINE.workflow_frame_cap(v53_source, fps=16), 320)
        ffmpeg_cmd = PIPELINE.build_ffmpeg_command(Path("in.mp4"), Path("out.mp4"), True, frame_cap=320, decode_height=928, fps=16)
        self.assertIn("fps=16", ffmpeg_cmd[ffmpeg_cmd.index("-vf") + 1])

        with tempfile.TemporaryDirectory() as directory:
            out_fast = Path(directory) / "v53_fast.json"
            with patch.object(PIPELINE, "detect_sage_attention_mode", return_value="sageattn_qk_int8_pv_fp8_cuda++"):
                cap = PIPELINE.patch_workflow(
                    v53_source, out_fast, "char.png", "drive.mp4", "job/res",
                    sage_attention_mode=None, torch_compile=True, target_frames=240,
                    face_image_name="face.png", scene_image_name="bg.png",
                    fps=16, steps=4, lightx2v_strength=1.0,
                )
            self.assertEqual(cap, 240)
            graph = json.loads(out_fast.read_text(encoding="utf-8"))
            nodes = {node["id"]: node for node in graph["nodes"]}
            self.assertEqual(nodes[32]["widgets_values"][0], "16")
            self.assertEqual(nodes[41]["widgets_values"]["force_rate"], 16.0)
            self.assertEqual(nodes[41]["widgets_values"]["frame_load_cap"], 240)
            self.assertEqual(nodes[44]["widgets_values"]["frame_rate"], 16)
            self.assertEqual(nodes[9]["widgets_values"][2], 1)
            self.assertEqual(nodes[45]["widgets_values"][1], 4)
            self.assertEqual(nodes[29]["widgets_values"][1], 1.0)
            self.assertEqual(nodes[21]["widgets_values"][5], "context_sampling")
            self.assertEqual(nodes[21]["widgets_values"][6], 241)
            self.assertEqual(nodes[48]["widgets_values"], [0, 240])

            # Verify RIFE runs first and feeds its 30fps MP4 into RTX VSR
            installer_spec = importlib.util.spec_from_file_location(
                "scail2_installer", SCRIPT.with_name("scail2_installer.py")
            )
            installer_mod = importlib.util.module_from_spec(installer_spec)
            installer_spec.loader.exec_module(installer_mod)

            root = Path(directory)
            native = root / "native" / "SCAIL2_V53_00001_-audio.mp4"
            native.parent.mkdir(parents=True)
            native.write_bytes(b"native-16fps")
            out_dir = root / "out_fast"
            out_dir.mkdir()
            args_fast = type("Args", (), {
                "upscale_preset": "rtx_vsr_upscale",
                "upscale_rtx_quality": "ultra",
                "upscale_rtx_size": "short-edge",
                "upscale_rtx_sharpen": False,
                "fps": 16,
                "rife_fps": 30.0,
                "port": 8189,
            })()

            seen_rtx_inputs = []

            def fake_rife(_args, _comfyui, videos, output_dir, _script_dir, _installer, _timings):
                stage = output_dir / ".rife_stage"
                stage.mkdir(parents=True, exist_ok=True)
                rife_mp4 = stage / f"{videos[0].stem}_rife30.mp4"
                rife_mp4.write_bytes(b"rife-30fps")
                return [rife_mp4], [{"interpolator": "RIFE v4.26", "output": rife_mp4.name}]

            def fake_rtx(_script_dir, inputs, stage_dir, **_kw):
                seen_rtx_inputs.extend(p.name for p in inputs)
                upscaled = Path(stage_dir) / f"{inputs[0].stem}_rtx-vsr.mp4"
                upscaled.write_bytes(b"upscaled-30fps")
                return {"upscaler": "NVIDIA RTX Video Super Resolution", "outputs": [upscaled.name]}

            with patch.object(PIPELINE, "run_post_rife", side_effect=fake_rife), patch.object(
                PIPELINE, "run_rtx_vsr_auto_upscale", side_effect=fake_rtx
            ), patch("relayvsr_upscale_pipeline.release_local_cuda_cache"), patch(
                "relayvsr_upscale_pipeline.verify_available_vram"
            ):
                videos_fast, up_report, rife_report = PIPELINE.run_post_upscale(
                    args_fast, root / "ComfyUI", [native], out_dir, SCRIPT.parent, installer_mod, {}
                )
            self.assertEqual(seen_rtx_inputs, ["SCAIL2_V53_00001_-audio_rife30.mp4"])
            self.assertEqual(rife_report[0]["interpolator"], "RIFE v4.26")
            self.assertEqual(
                [p.name for p in videos_fast],
                ["SCAIL2_V53_00001_-audio_rife30.mp4", "SCAIL2_V53_00001_-audio_rife30_rtx-vsr.mp4"],
            )
            self.assertEqual(up_report["upscaler"], "NVIDIA RTX Video Super Resolution")

    def test_wires_optional_scene_image_on_v46_v53_and_full_workflows_idempotently(self):
        with patch("sys.argv", [
            "scail2_pipeline.py", "--comfyui", "/c", "--workflow", "/w.json",
            "--image", "body.png", "--scene-image", "bg.jpg",
            "--video", "v.mp4", "--output-dir", "/o",
        ]):
            parsed = PIPELINE.parse_args()
            self.assertEqual(parsed.scene_image, "bg.jpg")

        v53_source = WORKFLOW.with_name("SCAIL2_V53_4090_20S.json")
        full_source = WORKFLOW.with_name("22_v4.6_full_15s_fast.json")
        full_spec = importlib.util.spec_from_file_location(
            "scail2_full_pipeline", SCRIPT.with_name("scail2_full_pipeline.py")
        )
        full_mod = importlib.util.module_from_spec(full_spec)
        full_spec.loader.exec_module(full_mod)

        with tempfile.TemporaryDirectory() as directory:
            # v5.3: 1 character + 1 background (no face close-up)
            out_bg_only = Path(directory) / "v53_bg_only.json"
            with patch.object(PIPELINE, "detect_sage_attention_mode", return_value="sageattn_qk_int8_pv_fp8_cuda++"):
                PIPELINE.patch_workflow(
                    v53_source, out_bg_only, "char.png", "drive.mp4", "job/res",
                    sage_attention_mode=None, torch_compile=True, target_frames=360,
                    face_image_name=None, scene_image_name="room_bg.png",
                )
            graph = json.loads(out_bg_only.read_text(encoding="utf-8"))
            nodes = {node["id"]: node for node in graph["nodes"]}
            ref_pack = nodes[34]
            self.assertEqual(ref_pack["widgets_values"], [1, 0])
            scene_slot = next(item for item in ref_pack["inputs"] if item["name"] == "scene_image")
            self.assertIsNotNone(scene_slot["link"])
            pack_link = next(link for link in graph["links"] if link[0] == scene_slot["link"])
            resize_node = nodes[pack_link[1]]
            self.assertEqual(resize_node["type"], "ImageResizeKJv2")
            self.assertEqual(resize_node["title"], PIPELINE.SCENE_RESIZE_TITLE)
            load_link_id = next(item for item in resize_node["inputs"] if item["name"] == "image")["link"]
            load_link = next(link for link in graph["links"] if link[0] == load_link_id)
            load_node = nodes[load_link[1]]
            self.assertEqual(load_node["type"], "LoadImage")
            self.assertEqual(load_node["widgets_values"][0], "room_bg.png")
            self.assertEqual(load_node["title"], PIPELINE.SCENE_LOAD_TITLE)

            # Verify SCAIL2ReferenceSAMBuilder is wired between node 34 and node 21
            sam_builders = [n for n in graph["nodes"] if n.get("type") == "SCAIL2ReferenceSAMBuilder"]
            self.assertEqual(len(sam_builders), 1)
            sam_node = sam_builders[0]
            self.assertEqual(sam_node["title"], PIPELINE.SCENE_SAM_BUILDER_TITLE)
            self.assertEqual(sam_node["widgets_values"], [0.5, 1, 1])
            video_ref_link_id = next(item for item in nodes[21]["inputs"] if item["name"] == "reference_image")["link"]
            video_ref_link = next(link for link in graph["links"] if link[0] == video_ref_link_id)
            self.assertEqual(video_ref_link[1], sam_node["id"])
            sam_pack_link_id = next(item for item in sam_node["inputs"] if item["name"] == "reference_pack")["link"]
            sam_pack_link = next(link for link in graph["links"] if link[0] == sam_pack_link_id)
            self.assertEqual(sam_pack_link[1], 34)
            sam_model_link_id = next(item for item in sam_node["inputs"] if item["name"] == "sam_model")["link"]
            sam_model_link = next(link for link in graph["links"] if link[0] == sam_model_link_id)
            self.assertEqual(sam_model_link[1], 28)
            sam_cond_link_id = next(item for item in sam_node["inputs"] if item["name"] == "conditioning")["link"]
            sam_cond_link = next(link for link in graph["links"] if link[0] == sam_cond_link_id)
            self.assertEqual(sam_cond_link[1], 3)

            # Re-patching with a different background + face close-up stays idempotent (no duplicate scene/SAM nodes)
            out_repatched = Path(directory) / "v53_repatched.json"
            with patch.object(PIPELINE, "detect_sage_attention_mode", return_value="sageattn_qk_int8_pv_fp8_cuda++"):
                PIPELINE.patch_workflow(
                    out_bg_only, out_repatched, "char.png", "drive.mp4", "job/res",
                    sage_attention_mode=None, torch_compile=True, target_frames=360,
                    face_image_name="face.png", scene_image_name="street_bg.jpg",
                )
            repatched = json.loads(out_repatched.read_text(encoding="utf-8"))
            scene_loads = [n for n in repatched["nodes"] if n.get("title") == PIPELINE.SCENE_LOAD_TITLE]
            scene_resizes = [n for n in repatched["nodes"] if n.get("title") == PIPELINE.SCENE_RESIZE_TITLE]
            repatched_sams = [n for n in repatched["nodes"] if n.get("type") == "SCAIL2ReferenceSAMBuilder"]
            self.assertEqual(len(scene_loads), 1)
            self.assertEqual(len(scene_resizes), 1)
            self.assertEqual(len(repatched_sams), 1)
            self.assertEqual(scene_loads[0]["widgets_values"][0], "street_bg.jpg")
            repatched_nodes = {n["id"]: n for n in repatched["nodes"]}
            self.assertEqual(repatched_nodes[34]["widgets_values"], [1, 1])
            self.assertEqual(repatched_nodes[55]["widgets_values"][0], "face.png")
            # Nodes 28 and 3 should each have exactly 2 outgoing links (SAM3_VideoTrack + SAMBuilder)
            self.assertEqual(len(repatched_nodes[28]["outputs"][0]["links"]), 2)
            self.assertEqual(len(repatched_nodes[3]["outputs"][0]["links"]), 2)

            # Re-patching without background removes injected scene & SAM nodes and restores direct 34 -> 21 link
            out_cleared = Path(directory) / "v53_cleared.json"
            with patch.object(PIPELINE, "detect_sage_attention_mode", return_value="sageattn_qk_int8_pv_fp8_cuda++"):
                PIPELINE.patch_workflow(
                    out_repatched, out_cleared, "char.png", "drive.mp4", "job/res",
                    sage_attention_mode=None, torch_compile=True, target_frames=360,
                    face_image_name=None, scene_image_name=None,
                )
            cleared = json.loads(out_cleared.read_text(encoding="utf-8"))
            self.assertEqual([n for n in cleared["nodes"] if n.get("title") == PIPELINE.SCENE_LOAD_TITLE], [])
            self.assertEqual([n for n in cleared["nodes"] if n.get("type") == "SCAIL2ReferenceSAMBuilder"], [])
            cleared_nodes = {n["id"]: n for n in cleared["nodes"]}
            cleared_pack = cleared_nodes[34]
            cleared_slot = next(item for item in cleared_pack["inputs"] if item["name"] == "scene_image")
            self.assertIsNone(cleared_slot["link"])
            cleared_video_link_id = next(item for item in cleared_nodes[21]["inputs"] if item["name"] == "reference_image")["link"]
            cleared_video_link = next(link for link in cleared["links"] if link[0] == cleared_video_link_id)
            self.assertEqual(cleared_video_link[1], 34)
            self.assertEqual(len(cleared_nodes[28]["outputs"][0]["links"]), 1)
            self.assertEqual(len(cleared_nodes[3]["outputs"][0]["links"]), 1)

            # Full FP16 workflow also wires scene_image + SAMBuilder
            out_full = Path(directory) / "full_with_bg.json"
            full_mod.patch_full_workflow(
                full_source, out_full, "char.png", "drive.mp4", "job/res",
                "sageattn_qk_int8_pv_fp8_cuda++", scene_image_name="studio_bg.png",
            )
            full_graph = json.loads(out_full.read_text(encoding="utf-8"))
            full_pack = next(n for n in full_graph["nodes"] if n["id"] == 34)
            full_slot = next(item for item in full_pack["inputs"] if item["name"] == "scene_image")
            self.assertIsNotNone(full_slot["link"])
            full_scene_loads = [n for n in full_graph["nodes"] if n.get("title") == PIPELINE.SCENE_LOAD_TITLE]
            self.assertEqual(len(full_scene_loads), 1)
            self.assertEqual(full_scene_loads[0]["widgets_values"][0], "studio_bg.png")
            full_sams = [n for n in full_graph["nodes"] if n.get("type") == "SCAIL2ReferenceSAMBuilder"]
            self.assertEqual(len(full_sams), 1)

    def test_v53_fast_24fps_sol_attn_fast_fp8_and_vram_optimizations(self):
        with patch("sys.argv", [
            "scail2_pipeline.py", "--comfyui", "/c", "--workflow", "/w.json",
            "--image", "body.png", "--video", "v.mp4", "--output-dir", "/o",
            "--fps", "24", "--steps", "4", "--lightx2v-strength", "1.0",
            "--sol-attn", "--sol-tau", "1.1", "--sol-dense-blocks", "0, 1, 38, 39",
            "--fast-fp8", "--disable-dynamic-vram", "--bypass-chunk-ffn",
            "--upscale-preset", "rtx_vsr_upscale",
        ]):
            parsed = PIPELINE.parse_args()
            self.assertEqual(parsed.fps, 24)
            self.assertEqual(parsed.steps, 4)
            self.assertEqual(parsed.lightx2v_strength, 1.0)
            self.assertEqual(parsed.rife_fps, 0.0)
            self.assertTrue(parsed.sol_attn)
            self.assertEqual(parsed.sol_tau, 1.1)
            self.assertEqual(parsed.sol_dense_blocks, "0, 1, 38, 39")
            self.assertTrue(parsed.fast_fp8)
            self.assertTrue(parsed.disable_dynamic_vram)
            self.assertTrue(parsed.bypass_chunk_ffn)

        cmd = PIPELINE.build_comfyui_command(
            Path("/workspace/ComfyUI"),
            8189,
            vram_gib=22.6,
            disable_dynamic_vram=True,
            fast_fp8=True,
        )
        self.assertIn("--disable-dynamic-vram", cmd)
        self.assertIn("--fast", cmd)
        fast_idx = cmd.index("--fast")
        self.assertEqual(cmd[fast_idx + 1 : fast_idx + 3], ["fp8_matrix_mult", "cublas_ops"])
        env = PIPELINE.build_comfyui_env(Path("/workspace/ComfyUI"), cache_dir="")
        self.assertEqual(env.get("TORCHDYNAMO_CAPTURE_SCALAR_OUTPUTS"), "1")

        v53_source = WORKFLOW.with_name("SCAIL2_V53_4090_20S.json")
        self.assertEqual(PIPELINE.workflow_frame_cap(v53_source, fps=24), 480)

        with tempfile.TemporaryDirectory() as directory:
            out_opt = Path(directory) / "v53_fast_24fps.json"
            with patch.object(PIPELINE, "detect_sage_attention_mode", return_value="sageattn_qk_int8_pv_fp8_cuda++"):
                cap = PIPELINE.patch_workflow(
                    v53_source, out_opt, "char.png", "drive.mp4", "job/res",
                    sage_attention_mode=None, torch_compile=True, target_frames=360,
                    face_image_name="face.png", scene_image_name="bg.png",
                    fps=24, steps=4, lightx2v_strength=1.0,
                    sol_attn=True, sol_tau=1.0, sol_dense_blocks="0, 1, 38, 39",
                    bypass_chunk_ffn=True, disable_dynamic_vram=True,
                )
            self.assertEqual(cap, 360)
            graph = json.loads(out_opt.read_text(encoding="utf-8"))
            nodes = {node["id"]: node for node in graph["nodes"]}
            # 24 FPS keeps SAM3 detect_interval=2 (12Hz), guarded 361 frames
            self.assertEqual(nodes[32]["widgets_values"][0], "24")
            self.assertEqual(nodes[41]["widgets_values"]["force_rate"], 24.0)
            self.assertEqual(nodes[44]["widgets_values"]["frame_rate"], 24)
            self.assertEqual(nodes[9]["widgets_values"][2], 2)
            self.assertEqual(nodes[21]["widgets_values"][6], 361)
            # WanChunkFeedForward (19) bypassed: 16 -> 23 directly
            self.assertEqual(nodes[19]["mode"], 4)
            lora_dpo_link_id = next(item for item in nodes[23]["inputs"] if item["name"] == "model")["link"]
            lora_dpo_link = next(link for link in graph["links"] if link[0] == lora_dpo_link_id)
            self.assertEqual(lora_dpo_link[1], 16)
            # TorchCompileModelAdvanced (54) sets disable_dynamic_vram=True
            self.assertTrue(nodes[54]["widgets_values"][7])
            # BlockSparseAttention (sol-attn) inserted between 54 and 11 (ModelSamplingSD3)
            sol_nodes = [n for n in graph["nodes"] if n.get("type") == "BlockSparseAttention"]
            self.assertEqual(len(sol_nodes), 1)
            sol = sol_nodes[0]
            self.assertEqual(
                sol["widgets_values"],
                ["sol-attn", 1.0, 0.0, 0.74, "0, 1, 38, 39", 12288, 256, "exact_kv_and_rows", True],
            )
            sampling_link_id = next(item for item in nodes[11]["inputs"] if item["name"] == "model")["link"]
            sampling_link = next(link for link in graph["links"] if link[0] == sampling_link_id)
            self.assertEqual(sampling_link[1], sol["id"])
            sol_in_link_id = next(item for item in sol["inputs"] if item["name"] == "model")["link"]
            sol_in_link = next(link for link in graph["links"] if link[0] == sol_in_link_id)
            self.assertEqual(sol_in_link[1], 54)

            # Re-patching with sol_attn=False & torch_compile=False removes BlockSparseAttention cleanly
            out_no_sol = Path(directory) / "v53_no_sol.json"
            with patch.object(PIPELINE, "detect_sage_attention_mode", return_value="sageattn_qk_int8_pv_fp8_cuda++"):
                PIPELINE.patch_workflow(
                    out_opt, out_no_sol, "char.png", "drive.mp4", "job/res",
                    sage_attention_mode=None, torch_compile=False, target_frames=360,
                    face_image_name=None, scene_image_name=None,
                    fps=24, steps=4, lightx2v_strength=1.0,
                    sol_attn=False, bypass_chunk_ffn=False, disable_dynamic_vram=False,
                )
            no_sol = json.loads(out_no_sol.read_text(encoding="utf-8"))
            self.assertEqual([n for n in no_sol["nodes"] if n.get("type") == "BlockSparseAttention"], [])
            no_sol_nodes = {n["id"]: n for n in no_sol["nodes"]}
            no_sol_sampling_link_id = next(item for item in no_sol_nodes[11]["inputs"] if item["name"] == "model")["link"]
            no_sol_sampling_link = next(link for link in no_sol["links"] if link[0] == no_sol_sampling_link_id)
            self.assertEqual(no_sol_sampling_link[1], 29)

    def test_premerge_loras_mapping_caching_fallback_and_workflow_bypass(self):
        with patch("sys.argv", [
            "scail2_pipeline.py", "--comfyui", "/c", "--workflow", "/w.json",
            "--image", "body.png", "--video", "v.mp4", "--output-dir", "/o",
            "--premerge-loras",
        ]):
            self.assertTrue(PIPELINE.parse_args().premerge_loras)
        with patch("sys.argv", [
            "scail2_pipeline.py", "--comfyui", "/c", "--workflow", "/w.json",
            "--image", "body.png", "--video", "v.mp4", "--output-dir", "/o",
            "--premerge-loras", "--no-premerge-loras",
        ]):
            self.assertFalse(PIPELINE.parse_args().premerge_loras)

        v53_source = WORKFLOW.with_name("SCAIL2_V53_4090_20S.json")
        specs = PIPELINE.workflow_lora_specs(v53_source, lightx2v_strength=1.0)
        self.assertEqual(
            specs,
            [
                (23, "wan2.1_SCAIL_2_DPO_lora_bf16.safetensors", 1.0),
                (29, "lightx2v_I2V_14B_480p_cfg_step_distill_rank256_bf16.safetensors", 1.0),
            ],
        )

        # Verify key mapping covers lora_up/down, alpha, diff_b, diff->weight, and diff->modulation
        base_keys = [
            "blocks.0.cross_attn.k.scale_weight",
            "blocks.0.cross_attn.k.weight",
            "blocks.0.cross_attn.k.bias",
            "blocks.0.cross_attn.norm_k.weight",
            "blocks.0.modulation",
            "scaled_fp8",
        ]
        lora_keys = [
            "diffusion_model.blocks.0.cross_attn.k.lora_down.weight",
            "diffusion_model.blocks.0.cross_attn.k.lora_up.weight",
            "diffusion_model.blocks.0.cross_attn.k.diff_b",
            "diffusion_model.blocks.0.cross_attn.norm_k.diff",
            "diffusion_model.blocks.0.modulation.diff",
        ]
        mapped = PIPELINE.parse_lora_target_map(lora_keys, base_keys)
        self.assertEqual(
            mapped["blocks.0.cross_attn.k.weight"],
            [("lora", "diffusion_model.blocks.0.cross_attn.k.lora_up.weight", "diffusion_model.blocks.0.cross_attn.k.lora_down.weight", None)],
        )
        self.assertEqual(mapped["blocks.0.cross_attn.k.bias"], [("diff", "diffusion_model.blocks.0.cross_attn.k.diff_b")])
        self.assertEqual(mapped["blocks.0.cross_attn.norm_k.weight"], [("diff", "diffusion_model.blocks.0.cross_attn.norm_k.diff")])
        self.assertEqual(mapped["blocks.0.modulation"], [("diff", "diffusion_model.blocks.0.modulation.diff")])
        with self.assertRaises(RuntimeError):
            PIPELINE.parse_lora_target_map(["diffusion_model.unknown.foo"], base_keys)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            comfy = root / "ComfyUI"
            volume = root / "volume"
            (comfy / "models" / "diffusion_models").mkdir(parents=True)
            (comfy / "models" / "loras").mkdir(parents=True)
            base_file = comfy / "models" / "diffusion_models" / PIPELINE.LOW_MEMORY_MODEL
            base_file.write_bytes(b"B" * 2048)
            dpo_file = comfy / "models" / "loras" / "wan2.1_SCAIL_2_DPO_lora_bf16.safetensors"
            ltx_file = comfy / "models" / "loras" / "lightx2v_I2V_14B_480p_cfg_step_distill_rank256_bf16.safetensors"
            dpo_file.write_bytes(b"D" * 512)
            ltx_file.write_bytes(b"L" * 1024)

            installer_stub = type("Inst", (), {"resolve_model_cache_dir": staticmethod(lambda: volume)})()

            # First run calls merge_fp8_scaled_checkpoint and symlinks into ComfyUI/models/diffusion_models
            def fake_merge(_base, _entries, out_path):
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(b"M" * 2048)
                return out_path

            with patch.object(PIPELINE, "merge_fp8_scaled_checkpoint", side_effect=fake_merge) as merge_mock:
                merged_name, merged_ids = PIPELINE.prepare_premerged_model(
                    comfy, v53_source, installer_stub, lightx2v_strength=1.0
                )
            self.assertEqual(merge_mock.call_count, 1)
            self.assertEqual(merged_ids, [23, 29])
            self.assertIn("__premerged_dpo1_ltx1_", merged_name)
            comfy_link = comfy / "models" / "diffusion_models" / merged_name
            self.assertTrue(comfy_link.is_symlink())
            self.assertEqual(comfy_link.resolve(), (volume / "diffusion_models" / "merged" / merged_name).resolve())

            # Second run reuses cached file without calling merge_fp8_scaled_checkpoint
            with patch.object(PIPELINE, "merge_fp8_scaled_checkpoint", side_effect=AssertionError("should hit cache")):
                cached_name, cached_ids = PIPELINE.prepare_premerged_model(
                    comfy, v53_source, installer_stub, lightx2v_strength=1.0
                )
            self.assertEqual(cached_name, merged_name)
            self.assertEqual(cached_ids, [23, 29])

            # Workflow patching with merged model bypasses nodes 23 & 29 and wires 19 -> 54 -> Sol-Attn -> 11
            out_merged = root / "v53_premerged.json"
            with patch.object(PIPELINE, "detect_sage_attention_mode", return_value="sageattn_qk_int8_pv_fp8_cuda++"):
                PIPELINE.patch_workflow(
                    v53_source, out_merged, "char.png", "drive.mp4", "job/res",
                    sage_attention_mode=None, torch_compile=True, target_frames=360,
                    face_image_name="face.png", scene_image_name=None,
                    fps=24, steps=4, lightx2v_strength=1.0,
                    sol_attn=True, merged_model_name=merged_name, merged_lora_node_ids=merged_ids,
                )
            graph = json.loads(out_merged.read_text(encoding="utf-8"))
            nodes = {node["id"]: node for node in graph["nodes"]}
            self.assertEqual(nodes[16]["widgets_values"][0], merged_name)
            self.assertEqual(nodes[23]["mode"], 4)
            self.assertEqual(nodes[29]["mode"], 4)
            compile_in_link_id = next(item for item in nodes[54]["inputs"] if item["name"] == "model")["link"]
            compile_in_link = next(link for link in graph["links"] if link[0] == compile_in_link_id)
            self.assertEqual(compile_in_link[1], 19)

    def test_auto_unlocks_high_vram_optimizations_for_l40s_while_keeping_24gb_and_32gb_ram_safe(self):
        # 24 GiB L4 (22.3 GiB VRAM, 32 GiB RAM): defaults keep DynamicVRAM, ChunkFFN, and --disable-pinned-memory
        l4_auto = PIPELINE.resolve_gpu_memory_optimizations(22.3, 32.0)
        self.assertFalse(l4_auto["disable_dynamic_vram"])
        self.assertFalse(l4_auto["bypass_chunk_ffn"])
        self.assertFalse(l4_auto["pinned_memory"])
        self.assertEqual(l4_auto["notes"], [])

        # 24 GiB L4 with explicit flags still blocked by 32 GiB VRAM OOM guard
        l4_forced = PIPELINE.resolve_gpu_memory_optimizations(
            22.3, 32.0, disable_dynamic_vram=True, bypass_chunk_ffn=True
        )
        self.assertFalse(l4_forced["disable_dynamic_vram"])
        self.assertFalse(l4_forced["bypass_chunk_ffn"])
        self.assertEqual(len(l4_forced["notes"]), 2)

        # L40S (44.4 GiB VRAM) with 32 GiB container RAM: unlocks VRAM opts, keeps --disable-pinned-memory safe
        l40s_32ram = PIPELINE.resolve_gpu_memory_optimizations(44.4, 32.0)
        self.assertTrue(l40s_32ram["disable_dynamic_vram"])
        self.assertTrue(l40s_32ram["bypass_chunk_ffn"])
        self.assertFalse(l40s_32ram["pinned_memory"])
        self.assertTrue(any("giữ --disable-pinned-memory" in note for note in l40s_32ram["notes"]))

        # L40S (44.4 GiB VRAM) with 64 GiB container RAM: unlocks all three including pinned memory
        l40s_64ram = PIPELINE.resolve_gpu_memory_optimizations(44.4, 64.0)
        self.assertTrue(l40s_64ram["disable_dynamic_vram"])
        self.assertTrue(l40s_64ram["bypass_chunk_ffn"])
        self.assertTrue(l40s_64ram["pinned_memory"])
        cmd_l40s = PIPELINE.build_comfyui_command(
            Path("/workspace/ComfyUI"),
            8189,
            vram_gib=44.4,
            disable_pinned_memory=not l40s_64ram["pinned_memory"],
            disable_dynamic_vram=l40s_64ram["disable_dynamic_vram"],
            fast_fp8=True,
        )
        self.assertIn("--disable-dynamic-vram", cmd_l40s)
        self.assertNotIn("--disable-pinned-memory", cmd_l40s)
        self.assertNotIn("--reserve-vram", cmd_l40s)

        # Explicit opt-out flags override L40S auto-unlock
        with patch("sys.argv", [
            "scail2_pipeline.py", "--comfyui", "/c", "--workflow", "/w.json",
            "--image", "body.png", "--video", "v.mp4", "--output-dir", "/o",
            "--no-disable-dynamic-vram", "--no-bypass-chunk-ffn", "--no-pinned-memory",
        ]):
            parsed = PIPELINE.parse_args()
            self.assertFalse(parsed.disable_dynamic_vram)
            self.assertFalse(parsed.bypass_chunk_ffn)
            self.assertFalse(parsed.pinned_memory)

        l40s_optout = PIPELINE.resolve_gpu_memory_optimizations(
            44.4,
            64.0,
            disable_dynamic_vram=parsed.disable_dynamic_vram,
            bypass_chunk_ffn=parsed.bypass_chunk_ffn,
            pinned_memory=parsed.pinned_memory,
        )
        self.assertFalse(l40s_optout["disable_dynamic_vram"])
        self.assertFalse(l40s_optout["bypass_chunk_ffn"])
        self.assertFalse(l40s_optout["pinned_memory"])

    def test_skip_setup_uses_installed_models_without_running_installer_or_sage_probe(self):
        with patch("sys.argv", [
            "scail2_pipeline.py", "--comfyui", "/c", "--workflow", "/w.json",
            "--image", "body.png", "--video", "v.mp4", "--output-dir", "/o",
            "--skip-setup",
        ]):
            self.assertTrue(PIPELINE.parse_args().skip_setup)

        installer_spec = importlib.util.spec_from_file_location(
            "scail2_installer", SCRIPT.with_name("scail2_installer.py")
        )
        installer_mod = importlib.util.module_from_spec(installer_spec)
        installer_spec.loader.exec_module(installer_mod)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            comfy = root / "ComfyUI"
            volume = root / "volume"
            for name, (subdir, _url) in installer_mod.MODEL_SPECS.items():
                cached = volume / subdir / name
                cached.parent.mkdir(parents=True, exist_ok=True)
                cached.write_bytes(b"m" * (2 * 2**20))

            with patch.dict(installer_mod.os.environ, {"SCAIL2_MODEL_CACHE": str(volume)}), patch.object(
                installer_mod, "environment_files_ready", return_value=True
            ), patch.object(
                installer_mod, "sageattention_ready", side_effect=AssertionError("should skip sage probe")
            ), patch.object(
                installer_mod, "install_models", side_effect=AssertionError("should skip install_models")
            ), patch.object(
                PIPELINE.shutil, "which", return_value="/usr/bin/ffprobe"
            ):
                PIPELINE.ensure_installation(
                    comfy, WORKFLOW, root / "out", SCRIPT.parent, installer_mod, {}, skip_setup=True
                )

            # Missing model raises a clear error telling user to turn off skip-setup
            first_model, (first_dir, _url) = next(iter(installer_mod.MODEL_SPECS.items()))
            (volume / first_dir / first_model).unlink()
            (comfy / "models" / first_dir / first_model).unlink(missing_ok=True)
            with patch.dict(installer_mod.os.environ, {"SCAIL2_MODEL_CACHE": str(volume)}), patch.object(
                installer_mod, "environment_files_ready", return_value=True
            ), patch.object(
                PIPELINE.shutil, "which", return_value="/usr/bin/ffprobe"
            ):
                with self.assertRaisesRegex(RuntimeError, "Chạy thẳng \\(bỏ qua setup\\)"):
                    PIPELINE.ensure_installation(
                        comfy, WORKFLOW, root / "out", SCRIPT.parent, installer_mod, {}, skip_setup=True
                    )

    def test_remote_scene_composite_flags_caches_and_execution(self):
        with patch("sys.argv", [
            "scail2_pipeline.py", "--comfyui", "/c", "--workflow", "/w.json",
            "--image", "body.png", "--scene-image", "bg.png", "--video", "v.mp4", "--output-dir", "/o",
        ]):
            self.assertTrue(PIPELINE.parse_args().scene_composite)

        with patch("sys.argv", [
            "scail2_pipeline.py", "--comfyui", "/c", "--workflow", "/w.json",
            "--image", "body.png", "--scene-image", "bg.png", "--video", "v.mp4", "--output-dir", "/o",
            "--no-scene-composite",
        ]):
            self.assertFalse(PIPELINE.parse_args().scene_composite)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            volume = root / "volume"
            volume.mkdir()
            downloads = []

            class FakeInstaller:
                def resolve_model_cache_dir(self):
                    return volume

                def model_cached(self, path):
                    return path.is_file() and path.stat().st_size > 0

                def download(self, url, dest):
                    downloads.append((url, dest))
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(b"onnx")

                def pip_install(self, *args, **kwargs):
                    raise AssertionError("pip_install should not run when packages are present")

            fake_installer = FakeInstaller()
            with patch.dict(PIPELINE.os.environ, {}, clear=False), patch.object(
                PIPELINE.importlib.util, "find_spec", return_value=object()
            ), patch.object(
                PIPELINE, "probe_scene_composite_runtime", return_value=(True, "")
            ):
                u2net_home = PIPELINE.ensure_scene_composite_runtime(fake_installer)
                self.assertEqual(u2net_home, volume / "u2net")
                self.assertEqual(PIPELINE.os.environ["U2NET_HOME"], str(volume / "u2net"))
                self.assertEqual(
                    PIPELINE.os.environ["NUMBA_CACHE_DIR"], str(volume / ".scail2-numba-cache")
                )
                self.assertEqual(len(downloads), 1)
                self.assertEqual(downloads[0][0], PIPELINE.BIREFNET_PORTRAIT_URL)

                # Second call finds cached model and skips download
                PIPELINE.ensure_scene_composite_runtime(fake_installer)
                self.assertEqual(len(downloads), 1)

            # Verify broken numpy/numba runtime is repaired even when find_spec finds all packages
            repair_calls = []

            class RepairInstaller(FakeInstaller):
                def _torch_constraint_lines(self, _python):
                    return ["torch==2.13.0+cu130"]

                def pip_install(self, _python, *args, **_kwargs):
                    c_idx = args.index("-c")
                    constraints_text = Path(args[c_idx + 1]).read_text(encoding="utf-8")
                    repair_calls.append((args, constraints_text))

            with patch.dict(PIPELINE.os.environ, {}, clear=False), patch.object(
                PIPELINE.importlib.util, "find_spec", return_value=object()
            ), patch.object(
                PIPELINE,
                "probe_scene_composite_runtime",
                return_value=(False, "AttributeError: module 'numpy' has no attribute 'row_stack'"),
            ):
                PIPELINE.ensure_scene_composite_runtime(RepairInstaller())

            self.assertEqual(len(repair_calls), 1)
            repaired_args, repaired_constraints = repair_calls[0]
            self.assertIn("torch==2.13.0+cu130", repaired_constraints)
            self.assertIn("rembg[gpu]==2.0.67", repaired_args)
            self.assertIn("numpy<2.6", repaired_args)
            self.assertIn("numba>=0.64", repaired_args)

            # Verify composite_scene_remote writes both destination and preview PNG
            dest = root / "input" / "ref.png"
            preview = root / "output" / "composited-reference.png"

            class FakeImage:
                def convert(self, _mode):
                    return self

                def save(self, path, format="PNG"):
                    Path(path).write_bytes(b"PNG-COMPOSITED")

            class FakeCompositeMod:
                @staticmethod
                def load_exif_image(_path):
                    return FakeImage()

                @staticmethod
                def composite_subject_onto_scene(_subj, _scene, *, device="auto"):
                    return FakeImage(), {
                        "mask_source": "birefnet-portrait",
                        "provider": "CUDAExecutionProvider",
                        "output_size": [1024, 1856],
                        "elapsed_seconds": 1.2,
                    }

            with patch.object(
                PIPELINE, "ensure_scene_composite_runtime", return_value=volume / "u2net"
            ), patch.object(
                PIPELINE, "load_composite_scene_module", return_value=FakeCompositeMod
            ):
                meta = PIPELINE.composite_scene_remote(
                    root / "subject.png",
                    root / "scene.png",
                    dest,
                    preview,
                    script_dir=SCRIPT.parent,
                    installer=fake_installer,
                )
            self.assertEqual(meta["provider"], "CUDAExecutionProvider")
            self.assertEqual(dest.read_bytes(), b"PNG-COMPOSITED")
            self.assertEqual(preview.read_bytes(), b"PNG-COMPOSITED")

    def test_sol_attn_defaults_reference_area_resize_and_scail_sink_hook(self):
        # Default CLI flags use safer tau=1.2 and end_percent=0.74 (dense final step)
        with patch("sys.argv", [
            "scail2_pipeline.py", "--comfyui", "/c", "--workflow", "/w.json",
            "--image", "body.png", "--video", "v.mp4", "--output-dir", "/o",
            "--sol-attn",
        ]):
            parsed = PIPELINE.parse_args()
            self.assertEqual(parsed.sol_tau, 1.2)
            self.assertEqual(parsed.sol_start_percent, 0.0)
            self.assertEqual(parsed.sol_end_percent, 0.74)

        with patch("sys.argv", [
            "scail2_pipeline.py", "--comfyui", "/c", "--workflow", "/w.json",
            "--image", "body.png", "--video", "v.mp4", "--output-dir", "/o",
            "--sol-attn", "--sol-start-percent", "0.1", "--sol-end-percent", "0.8",
        ]):
            custom = PIPELINE.parse_args()
            self.assertEqual(custom.sol_start_percent, 0.1)
            self.assertEqual(custom.sol_end_percent, 0.8)

        # Composited reference switches node 17 resize from lanczos -> area (anti-ringing)
        v53_source = WORKFLOW.with_name("SCAIL2_V53_4090_20S.json")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            out_comp = root / "v53_composited.json"
            with patch.object(PIPELINE, "detect_sage_attention_mode", return_value="sageattn_qk_int8_pv_fp8_cuda++"):
                PIPELINE.patch_workflow(
                    v53_source, out_comp, "char.png", "drive.mp4", "job/res",
                    sage_attention_mode=None, torch_compile=True, target_frames=340,
                    fps=24, steps=4, lightx2v_strength=0.88,
                    sol_attn=True, composited_reference=True,
                )
            graph = json.loads(out_comp.read_text(encoding="utf-8"))
            nodes = {n["id"]: n for n in graph["nodes"]}
            self.assertEqual(nodes[17]["widgets_values"][2], "area")
            sol = next(n for n in graph["nodes"] if n.get("type") == "BlockSparseAttention")
            self.assertEqual(
                sol["widgets_values"],
                ["sol-attn", 1.2, 0.0, 0.74, "0, 1, 38, 39", 12288, 256, "exact_kv_and_rows", True],
            )

            # Install and execute the generated ComfyUI sink hook against a fake SCAILWanModel
            comfy = root / "ComfyUI"
            (comfy / "custom_nodes").mkdir(parents=True)
            hook_path = PIPELINE.ensure_scail2_sol_attn_sink_hook(comfy)
            self.assertEqual(hook_path, comfy / "custom_nodes" / PIPELINE.SOL_ATTN_SINK_HOOK_FILENAME)
            self.assertTrue(hook_path.is_file())

            import sys
            import types

            seen_layouts = []

            class FakeTensor:
                def __init__(self, shape):
                    self.shape = shape
                    self.ndim = len(shape)

            class FakeSCAILWanModel:
                patch_size = (1, 2, 2)

                def forward_orig(self, x, t, context, transformer_options=None, **_kwargs):
                    seen_layouts.append(transformer_options.get("minimax_h3_layout"))
                    return "ok"

            fake_comfy = types.ModuleType("comfy")
            fake_ldm = types.ModuleType("comfy.ldm")
            fake_wan = types.ModuleType("comfy.ldm.wan")
            fake_model = types.ModuleType("comfy.ldm.wan.model")
            fake_model.SCAILWanModel = FakeSCAILWanModel
            fake_wan.model = fake_model
            fake_ldm.wan = fake_wan
            fake_comfy.ldm = fake_ldm

            with patch.dict(sys.modules, {
                "comfy": fake_comfy,
                "comfy.ldm": fake_ldm,
                "comfy.ldm.wan": fake_wan,
                "comfy.ldm.wan.model": fake_model,
            }):
                hook_spec = importlib.util.spec_from_file_location("scail2_sol_attn_sinks_test", hook_path)
                hook_mod = importlib.util.module_from_spec(hook_spec)
                hook_spec.loader.exec_module(hook_mod)

                model = FakeSCAILWanModel()
                opts = {}
                # Window 1: 1 ref frame + 21 video frames + 21 half-res pose frames = 50576 tokens
                res = model.forward_orig(
                    FakeTensor((1, 16, 21, 116, 64)),
                    None,
                    None,
                    transformer_options=opts,
                    reference_latent=FakeTensor((1, 16, 1, 116, 64)),
                    pose_latents=FakeTensor((1, 16, 21, 58, 32)),
                )
                self.assertEqual(res, "ok")
                self.assertNotIn("minimax_h3_layout", opts)
                # Second call with same shapes reuses cached layout object (torch.compile-friendly)
                model.forward_orig(
                    FakeTensor((1, 16, 21, 116, 64)),
                    None,
                    None,
                    transformer_options=opts,
                    reference_latent=FakeTensor((1, 16, 1, 116, 64)),
                    pose_latents=FakeTensor((1, 16, 21, 58, 32)),
                )
                # Window 2: 1 ref + 22 video + 22 pose = 52896 tokens
                model.forward_orig(
                    FakeTensor((1, 16, 22, 116, 64)),
                    None,
                    None,
                    transformer_options=opts,
                    reference_latent=FakeTensor((1, 16, 1, 116, 64)),
                    pose_latents=FakeTensor((1, 16, 22, 58, 32)),
                )
                self.assertTrue(hook_mod.install_scail2_sol_attn_sink_patch())

            self.assertEqual(len(seen_layouts), 3)
            self.assertIs(seen_layouts[0], seen_layouts[1])
            self.assertEqual(seen_layouts[0].seq_len, 50576)
            self.assertEqual(seen_layouts[0].segments, ((0, 1856, "ref"), (1856, 50576, "video")))
            self.assertEqual(seen_layouts[2].seq_len, 52896)
            self.assertEqual(seen_layouts[2].segments, ((0, 1856, "ref"), (1856, 52896, "video")))


if __name__ == "__main__":
    unittest.main()
