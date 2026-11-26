"""
Render job queue and restart-recovery tests for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

No Chromium or FFmpeg needed: the render itself is replaced by a stub.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from demo_studio_mcp.models import RenderJob  # noqa: E402
from demo_studio_mcp.project_store import ProjectStore  # noqa: E402
from demo_studio_mcp.render_jobs import JobManager, pid_alive  # noqa: E402

_OPTIONS = dict(
    voice=None,
    tts_provider="edge",
    burn_subtitles=False,
    caption_style="lower_third",
    transition_type="none",
    bg_music_path=None,
    write_vtt=False,
    overwrite=False,
)


def _wait_for(predicate, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


class _IsolatedHome(unittest.TestCase):
    def setUp(self):
        self._old_home = os.environ.get("DEMO_STUDIO_HOME")
        os.environ["DEMO_STUDIO_HOME"] = tempfile.mkdtemp(prefix="demo-studio-jobs-")
        self.store = ProjectStore()
        self.project = self.store.create("Jobs Demo", None, "saas-dark", "16:9", (1280, 720), 30)

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("DEMO_STUDIO_HOME", None)
        else:
            os.environ["DEMO_STUDIO_HOME"] = self._old_home

    def _write_job(self, job_id: str, **fields) -> Path:
        job = RenderJob(job_id=job_id, project_id=self.project.project_id, **fields)
        path = Path(self.project.folder) / "jobs" / f"{job_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(job.model_dump_json(indent=2), encoding="utf-8")
        return path

    def _read_job(self, path: Path) -> RenderJob:
        return RenderJob.model_validate_json(path.read_text(encoding="utf-8"))


class RecoveryTests(_IsolatedHome):
    def test_pid_alive(self):
        self.assertTrue(pid_alive(os.getpid()))
        done = subprocess.Popen([sys.executable, "-c", "pass"])
        done.wait()
        self.assertFalse(pid_alive(done.pid))
        self.assertFalse(pid_alive(0))

    def test_recovery_respects_live_owner(self):
        host = socket.gethostname()
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        finished = subprocess.Popen([sys.executable, "-c", "pass"])
        finished.wait()
        try:
            live = self._write_job("live", state="running", owner_pid=sleeper.pid, owner_host=host)
            dead = self._write_job("dead", state="running", owner_pid=finished.pid, owner_host=host)
            stale_queue = self._write_job("stalequeue", state="queued", owner_pid=finished.pid, owner_host=host)
            legacy = self._write_job("legacy", state="running")
            remote = self._write_job("remote", state="running", owner_pid=finished.pid, owner_host=host + "-other")

            manager = JobManager(self.store)

            self.assertEqual(self._read_job(live).state, "running")
            self.assertEqual(self._read_job(remote).state, "running")
            for path in (dead, stale_queue, legacy):
                job = self._read_job(path)
                self.assertEqual(job.state, "failed", path.name)
                self.assertEqual(job.error, "interrupted_by_restart")

            live_job = self._read_job(live)
            live_job.percent = 42
            live.write_text(live_job.model_dump_json(indent=2), encoding="utf-8")
            self.assertEqual(manager.get("live").percent, 42)
        finally:
            sleeper.kill()
            sleeper.wait()


class QueueTests(_IsolatedHome):
    def setUp(self):
        super().setUp()
        self.release = threading.Event()
        self.manager = JobManager(self.store)
        self.assertEqual(self.manager.workers, 1)

        def fake_run(job_id: str) -> None:
            job = self.manager.get(job_id)
            if job.cancel_requested:
                job.state = "cancelled"
                self.manager._persist(job)
                return
            self.manager.update(job, state="running")
            self.release.wait(10)
            self.manager.update(job, state="succeeded", stage="done")

        self.manager._run = fake_run

    def tearDown(self):
        self.release.set()
        super().tearDown()

    def test_second_job_reports_waiting_and_position(self):
        first = self.manager.create(self.project, **_OPTIONS)
        self.assertTrue(_wait_for(lambda: self.manager.get(first.job_id).state == "running"))
        second = self.manager.create(self.project, **_OPTIONS)
        third = self.manager.create(self.project, **_OPTIONS)
        self.assertTrue(_wait_for(lambda: self.manager.get(third.job_id).stage == "waiting_for_slot"))
        self.assertTrue(_wait_for(lambda: self.manager.get(third.job_id).queue_position == 2))
        self.assertEqual(self.manager.get(second.job_id).queue_position, 1)
        self.assertEqual(self.manager.active_renders(), [f"job {first.job_id} (project {self.project.project_id})"])

        self.manager.request_cancel(second.job_id)
        self.assertEqual(self.manager.get(second.job_id).state, "cancelled")
        self.assertTrue(_wait_for(lambda: self.manager.get(third.job_id).queue_position == 1))

        self.release.set()
        self.assertTrue(_wait_for(lambda: self.manager.get(third.job_id).state == "succeeded"))
        self.assertIsNone(self.manager.get(third.job_id).queue_position)

    def test_sync_render_respects_worker_limit(self):
        first = self.manager.create(self.project, **_OPTIONS)
        self.assertTrue(_wait_for(lambda: self.manager.get(first.job_id).state == "running"))
        self.assertFalse(self.manager.acquire_sync_slot(self.project.project_id, timeout=0.1))
        self.release.set()
        self.assertTrue(_wait_for(lambda: self.manager.get(first.job_id).state == "succeeded"))
        self.assertTrue(self.manager.acquire_sync_slot(self.project.project_id, timeout=2))
        self.assertIn(self.project.project_id, self.manager.active_renders()[0])
        self.manager.release_sync_slot(self.project.project_id)
        self.assertEqual(self.manager.active_renders(), [])


if __name__ == "__main__":
    unittest.main()
