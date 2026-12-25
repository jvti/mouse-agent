"""Bash commands: one at a time with its output, and jobs in the background."""

import atexit
import os
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from shell_bus import Cancelled


class Commands:
    """Runs shell commands; one usually replaces many GUI steps."""

    MAX_OUTPUT = 10_000

    def __init__(self, cancel):
        self.cancel = cancel

    def run(self, command, timeout=60):
        """Its output, or what went wrong with it."""
        # A file, not a pipe: a pipe stays open until whatever the command left running exits.
        with tempfile.TemporaryFile() as out:
            proc = subprocess.Popen(["bash", "-c", command], stdin=subprocess.DEVNULL,
                                    stdout=out, stderr=subprocess.STDOUT, cwd=Path.home(),
                                    start_new_session=True)
            timed_out = self._wait(proc, timeout)
            out.seek(0)
            text = out.read().decode(errors="replace").strip()
        if len(text) > self.MAX_OUTPUT:
            text = "… " + text[-self.MAX_OUTPUT:]
        if timed_out:
            return f"Killed after {timeout:g}s.\n{text}".strip()
        if proc.returncode:
            return f"Exit code {proc.returncode}.\n{text}".strip()
        return text or "OK"

    def _wait(self, proc, timeout):
        """Waits for proc and returns whether it had to be killed for taking too long."""
        deadline = time.monotonic() + timeout
        while True:
            try:
                proc.wait(0.2)
                return False
            except subprocess.TimeoutExpired:
                pass
            cancelled = self.cancel.is_set()
            if cancelled or time.monotonic() > deadline:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except PermissionError:  # running as root after pkexec
                    raise OSError("The command is running as root and could not be stopped; "
                                  "it is still running.") from None
                proc.wait()
                if cancelled:
                    raise Cancelled
                return True


def format_seconds(seconds):
    seconds = round(seconds)
    return f"{seconds // 60}m{seconds % 60:02d}s" if seconds >= 60 else f"{seconds}s"


class Jobs:
    """Background commands that outlive a tool call, and the session."""

    MAX_RUNNING = 8
    TAIL_BYTES = 64 * 1024

    def __init__(self):
        self.folder = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "mouse-agent" / "jobs"
        self.jobs = {}  # id -> {"proc", "command", "log", "started", "ended"}
        self.next_id = 1
        self.lock = threading.Lock()

    def _get(self, job_id):
        job = self.jobs.get(int(job_id))
        if job is None:
            raise ValueError(f"there is no job {job_id}")
        return job

    def _state(self, job):
        code = job["proc"].poll()
        if code is not None and job["ended"] is None:
            job["ended"] = time.monotonic()
        took = format_seconds((job["ended"] or time.monotonic()) - job["started"])
        return f"running for {took}" if code is None else f"finished with exit code {code} after {took}"

    def start(self, command):
        with self.lock:
            return self._start(command)

    def _start(self, command):
        if sum(job["proc"].poll() is None for job in self.jobs.values()) >= self.MAX_RUNNING:
            raise ValueError("too many jobs are running; stop one first")
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        job_id, self.next_id = self.next_id, self.next_id + 1
        path = self.folder / f"{job_id}.log"
        with open(path, "wb") as out:
            proc = subprocess.Popen(["bash", "-c", command], stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=subprocess.STDOUT, cwd=Path.home(), start_new_session=True)
        self.jobs[job_id] = {"proc": proc, "command": command, "log": path,
                             "started": time.monotonic(), "ended": None}
        return f"Started job {job_id}."

    def list(self):
        with self.lock:
            return "\n".join(f"{job_id}: {self._state(job)}: {job['command'][:80]}"
                             for job_id, job in self.jobs.items()) or "No jobs."

    def status(self, job_id, lines=20):
        with self.lock:
            job = self._get(job_id)
            with open(job["log"], "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - self.TAIL_BYTES))
                tail = f.read().decode(errors="replace").splitlines()[-lines:]
            return f"Job {self._state(job)}." + ("\n" + "\n".join(tail) if tail else " No output yet.")

    def stop(self, job_id):
        with self.lock:
            job = self._get(job_id)
            proc = job["proc"]
            if proc.poll() is not None:
                return f"Already {self._state(job)}."
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(3)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
            except PermissionError:  # running as root after pkexec
                raise OSError("the job is running as root and could not be stopped") from None
            return f"Stopped; {self._state(job)}."

    def stop_all(self):
        for job in self.jobs.values():
            if job["proc"].poll() is None:
                try:
                    os.killpg(job["proc"].pid, signal.SIGTERM)
                except OSError:
                    pass


JOBS = Jobs()
atexit.register(JOBS.stop_all)
