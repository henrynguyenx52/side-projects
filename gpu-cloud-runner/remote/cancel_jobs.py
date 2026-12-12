"""Stop GPU Cloud Runner jobs, including workers that started a new session."""

import os
from pathlib import Path
import re
import signal
import sys
import time
from typing import NamedTuple


JOB_DIRECTORY = re.compile(r"\d{2}-\d{2}-\d{4}-\d{2}-\d{2}(?:-\d+)?")
JOB_ENV = b"GPU_CLOUD_RUNNER_JOB_DIR="


class Process(NamedTuple):
    pid: int
    parent: int
    start: str


def read_process(entry):
    try:
        fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
        if fields[0] != "Z":
            return Process(int(entry.name), int(fields[1]), fields[19])
    except (OSError, IndexError):
        pass
    return None


def belongs_to_job(filename, workspaces):
    if not filename.startswith("/"):
        return False
    for workspace in workspaces:
        prefix = f"{workspace}/"
        if filename.startswith(prefix):
            directory = filename[len(prefix):].partition("/")[0]
            if JOB_DIRECTORY.fullmatch(directory):
                return True
    return False


def is_job_process(entry, workspaces):
    # Legacy workers (including orphaned ComfyUI) still point their logs or cwd at the job.
    for name in ("cwd", "fd/1", "fd/2"):
        try:
            if belongs_to_job(os.readlink(entry / name), workspaces):
                return True
        except OSError:
            continue
    try:
        env = (entry / "environ").read_bytes().split(b"\0")
        return any(
            item.startswith(JOB_ENV) and belongs_to_job(os.fsdecode(item[len(JOB_ENV):]), workspaces)
            for item in env
        )
    except OSError:
        return False


def scan_jobs(proc_root, workspaces, tracked):
    processes = {}
    for entry in proc_root.iterdir():
        if entry.name.isdigit():
            process = read_process(entry)
            if process:
                processes[process.pid] = process

    excluded = set()
    parent = os.getpid()
    while parent in processes and parent not in excluded:
        excluded.add(parent)
        parent = processes[parent].parent

    children = {}
    targets = set()
    for process in processes.values():
        if process.pid == 1 or process.pid in excluded:
            continue
        children.setdefault(process.parent, []).append(process.pid)
        if tracked.get(process.pid) == process.start or is_job_process(proc_root / str(process.pid), workspaces):
            targets.add(process.pid)

    pending = list(targets)
    while pending:
        for child in children.get(pending.pop(), ()):
            if child not in targets:
                targets.add(child)
                pending.append(child)
    return {pid: processes[pid].start for pid in targets}


def stop_jobs(workspaces, proc_root=Path("/proc")):
    tracked = {}
    notified = set()
    empty_scan = False
    started = time.monotonic()
    while True:
        targets = scan_jobs(proc_root, workspaces, tracked)
        if not targets:
            if empty_scan:
                return len(notified)
            empty_scan = True
            time.sleep(0.2)
            continue
        empty_scan = False
        elapsed = time.monotonic() - started
        if elapsed >= 12:
            raise RuntimeError(f"Còn {len(targets)} tiến trình job trên GPU cloud")

        signum = signal.SIGTERM if elapsed < 4 else signal.SIGKILL
        for pid, start in targets.items():
            identity = (pid, start)
            if signum == signal.SIGTERM and identity in notified:
                continue
            current = read_process(proc_root / str(pid))
            if current and current.start == start:
                try:
                    os.kill(pid, signum)
                    notified.add(identity)
                except ProcessLookupError:
                    pass
        tracked = targets
        time.sleep(0.2)


def main():
    workspaces = set()
    for arg in sys.argv[1:]:
        workspace = str(Path(arg).resolve())
        if workspace == "/":
            raise ValueError("Remote workspace phải là một thư mục riêng")
        workspaces.update((arg.rstrip("/"), workspace))
    if not workspaces:
        raise ValueError("Thiếu remote workspace")
    print(stop_jobs(workspaces))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
