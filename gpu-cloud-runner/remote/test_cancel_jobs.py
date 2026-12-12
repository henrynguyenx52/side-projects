import os
from pathlib import Path
import signal
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cancel_jobs


def make_process(root, pid, parent, start, links=(), env=b""):
    proc = root / str(pid)
    (proc / "fd").mkdir(parents=True)
    fields = ["S", str(parent)] + ["0"] * 17 + [start]
    (proc / "stat").write_text(f"{pid} (worker) " + " ".join(fields))
    (proc / "environ").write_bytes(env)
    for name, target in links:
        (proc / name).symlink_to(target)


class CancelJobsTests(unittest.TestCase):
    def test_finds_orphan_with_job_log_and_worker_in_another_session(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            workspace = "/content/workspace/gpu-jobs"
            job = f"{workspace}/11-12-2026-18-00"
            make_process(root, 10, 1, "100", [("fd/1", f"{job}/output/comfyui.log")])
            make_process(root, 11, 10, "101")
            make_process(root, 12, 1, "102", env=os.fsencode(f"GPU_CLOUD_RUNNER_JOB_DIR={job}\0"))
            make_process(root, 13, 1, "103", [("cwd", f"{workspace}/shared")])
            make_process(root, 14, 1, "104")
            make_process(root, 15, 1, "105")
            with patch.object(cancel_jobs.os, "getpid", return_value=15):
                found = cancel_jobs.scan_jobs(root, {workspace}, {14: "different-start", 15: "105"})
            self.assertEqual(found, {10: "100", 11: "101", 12: "102"})

    def test_escalates_to_kill_and_verifies_processes_are_gone(self):
        with (
            patch.object(cancel_jobs, "scan_jobs", side_effect=[{17: "100"}, {17: "100"}, {}, {}]) as scan,
            patch.object(cancel_jobs, "read_process", return_value=cancel_jobs.Process(17, 1, "100")),
            patch.object(cancel_jobs.os, "kill") as kill,
            patch.object(cancel_jobs.time, "monotonic", side_effect=[0, 0, 5]),
            patch.object(cancel_jobs.time, "sleep"),
        ):
            self.assertEqual(cancel_jobs.stop_jobs({"/workspace/gpu-jobs"}), 1)
        self.assertEqual([call.args for call in kill.call_args_list], [(17, signal.SIGTERM), (17, signal.SIGKILL)])
        self.assertEqual(scan.call_count, 4)

    def test_reports_failure_when_worker_is_still_alive(self):
        with (
            patch.object(cancel_jobs, "scan_jobs", return_value={17: "100"}),
            patch.object(cancel_jobs.time, "monotonic", side_effect=[0, 13]),
        ):
            with self.assertRaisesRegex(RuntimeError, "Còn 1 tiến trình"):
                cancel_jobs.stop_jobs({"/workspace/gpu-jobs"})
