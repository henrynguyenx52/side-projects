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


if __name__ == "__main__":
    unittest.main()
