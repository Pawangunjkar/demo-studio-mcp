"""
Background render jobs for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Jobs are JSON files under the project jobs folder. A semaphore limits how
many renders run at once (DEMO_STUDIO_RENDER_WORKERS), for both async jobs
and synchronous renders. Each job records the process that owns it. On
startup, jobs whose owner process is gone are marked failed; jobs owned by
another live server process sharing the same data root are left alone.
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from demo_studio_mcp.models import Project, RenderJob
from demo_studio_mcp.project_store import ProjectStore, _atomic_write, utc_now

_FINAL_STATES = ("succeeded", "failed", "cancelled")


LOCK_POLL_SEC = 2.0


@contextmanager
def project_render_lock(folder: Path, check=None, on_wait=None):
    """One render per project at a time, across server processes: renders share scene files and caches.

    A second render waits while the lock owner is alive; a lock left by a dead process is taken over.
    check() is called while waiting (it raises to cancel); on_wait() once when waiting starts.
    """
    lock = folder / "render.lock"
    me = f"{os.getpid()}@{socket.gethostname()}:{threading.get_ident()}"
    waited = False
    while True:
        try:
            handle = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                owner = lock.read_text(encoding="utf-8").strip()
            except OSError:
                owner = ""
            pid, _, rest = owner.partition("@")
            host = rest.split(":", 1)[0]
            if not owner or (host == socket.gethostname() and not (pid.isdigit() and pid_alive(int(pid)))):
                try:
                    lock.unlink()
                except OSError:
                    pass
                continue
            if not waited and on_wait:
                on_wait()
            waited = True
            if check:
                check()
            time.sleep(LOCK_POLL_SEC)
            continue
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(me)
        break
    try:
        yield
    finally:
        try:
            if lock.read_text(encoding="utf-8").strip() == me:
                lock.unlink()
        except OSError:
            pass


def pid_alive(pid: int) -> bool:
    """Best-effort check that a local process id is still running."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        process_query_limited_information = 0x1000
        still_active = 259
        error_access_denied = 5
        handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return ctypes.get_last_error() == error_access_denied
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


class JobManager:
    def __init__(self, store: ProjectStore):
        self.store = store
        self.workers = max(1, int(os.environ.get("DEMO_STUDIO_RENDER_WORKERS", "1") or "1"))
        self._slots = threading.Semaphore(self.workers)
        self._jobs: dict[str, RenderJob] = {}
        self._waiting: list[str] = []
        self._sync_renders: list[str] = []
        self._lock = threading.Lock()
        self._pid = os.getpid()
        self._host = socket.gethostname()
        self._recover()

    def _owns(self, job: RenderJob) -> bool:
        return job.owner_pid == self._pid and job.owner_host == self._host

    def _owner_alive(self, job: RenderJob) -> bool:
        if job.owner_pid is None or job.owner_pid == self._pid:
            return False
        if job.owner_host and job.owner_host != self._host:
            return True
        return pid_alive(job.owner_pid)

    def _recover(self) -> None:
        try:
            projects = self.store.list_projects()
        except Exception:
            projects = []
        for project in projects:
            jobs_dir = Path(project.folder) / "jobs"
            if not jobs_dir.is_dir():
                continue
            for path in jobs_dir.glob("*.json"):
                try:
                    job = RenderJob.model_validate_json(path.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if job.state in _FINAL_STATES:
                    self._jobs[job.job_id] = job
                    continue
                if self._owner_alive(job):
                    continue
                job.state = "failed"
                job.error = "interrupted_by_restart"
                job.queue_position = None
                job.finished_at = utc_now()
                self._write(project, job)
                self._jobs[job.job_id] = job

    def create(self, project: Project, **options) -> RenderJob:
        job = RenderJob(
            job_id=uuid.uuid4().hex,
            project_id=project.project_id,
            state="queued",
            owner_pid=self._pid,
            owner_host=self._host,
            **options,
        )
        with self._lock:
            self._jobs[job.job_id] = job
            self._waiting.append(job.job_id)
        self._write(project, job)

        def launch() -> None:
            if not self._slots.acquire(blocking=False):
                self._mark_waiting(job.job_id)
                self._slots.acquire()
            try:
                self._leave_queue(job.job_id)
                self._run(job.job_id)
            finally:
                self._slots.release()

        threading.Thread(target=launch, name="demo-render", daemon=True).start()
        return job

    def acquire_sync_slot(self, project_id: str, timeout: float = 5.0) -> bool:
        """Take a render slot for a synchronous render, waiting at most timeout seconds."""
        if not self._slots.acquire(timeout=max(0.0, timeout)):
            return False
        with self._lock:
            self._sync_renders.append(project_id)
        return True

    def release_sync_slot(self, project_id: str) -> None:
        with self._lock:
            if project_id in self._sync_renders:
                self._sync_renders.remove(project_id)
        self._slots.release()

    def active_renders(self) -> list[str]:
        """Describe the renders currently holding a slot in this process."""
        with self._lock:
            running = [
                f"job {job.job_id} (project {job.project_id})"
                for job in self._jobs.values()
                if job.state == "running" and self._owns(job)
            ]
            running.extend(f"synchronous render (project {project_id})" for project_id in self._sync_renders)
        return running

    def get(self, job_id: str) -> RenderJob | None:
        with self._lock:
            cached = self._jobs.get(job_id)
        if cached is not None and (self._owns(cached) or cached.state in _FINAL_STATES):
            return cached
        for project in self.store.list_projects():
            path = Path(project.folder) / "jobs" / f"{job_id}.json"
            if path.is_file():
                job = RenderJob.model_validate_json(path.read_text(encoding="utf-8"))
                if self._owns(job) or job.state in _FINAL_STATES:
                    with self._lock:
                        self._jobs[job_id] = job
                return job
        return cached

    def request_cancel(self, job_id: str) -> RenderJob | None:
        job = self.get(job_id)
        if job is None:
            return None
        job.cancel_requested = True
        if job.state in _FINAL_STATES:
            return job
        if job.state == "queued":
            job.state = "cancelled"
            job.queue_position = None
            job.finished_at = utc_now()
            self._leave_queue(job_id)
        self._persist(job)
        return job

    def cancelled(self, job_id: str) -> bool:
        job = self.get(job_id)
        return bool(job and job.cancel_requested)

    def update(self, job: RenderJob, **changes) -> None:
        for key, value in changes.items():
            setattr(job, key, value)
        self._persist(job)

    def _mark_waiting(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.state != "queued":
                return
            job.stage = "waiting_for_slot"
        self._refresh_positions()

    def _leave_queue(self, job_id: str) -> None:
        with self._lock:
            if job_id in self._waiting:
                self._waiting.remove(job_id)
            job = self._jobs.get(job_id)
            if job is not None:
                job.queue_position = None
                if job.stage == "waiting_for_slot":
                    job.stage = "validating"
        self._refresh_positions()

    def _refresh_positions(self) -> None:
        changed: list[RenderJob] = []
        with self._lock:
            position = 0
            for job_id in self._waiting:
                job = self._jobs.get(job_id)
                if job is None or job.state != "queued":
                    continue
                position += 1
                if job.queue_position != position:
                    job.queue_position = position
                    changed.append(job)
        for job in changed:
            self._persist(job)

    def _run(self, job_id: str) -> None:
        from demo_studio_mcp.flow_renderer import CaptureCancelled
        from demo_studio_mcp.render_tools import RenderCancelled, render_storyboard

        job = self.get(job_id)
        if job is None or job.cancel_requested:
            if job is not None:
                job.state = "cancelled"
                job.finished_at = job.finished_at or utc_now()
                self._persist(job)
            return
        job.state = "running"
        job.started_at = utc_now()
        self._persist(job)
        try:
            project = self.store.load(job.project_id)

            def progress(stage: str, percent: float, scene_id: str | None) -> None:
                if self.cancelled(job_id):
                    raise RenderCancelled()
                self.update(job, stage=stage, percent=percent, current_scene_id=scene_id)

            result = render_storyboard(project, self.store, job, progress, lambda: self.cancelled(job_id))
        except CaptureCancelled:
            job.state = "cancelled"
            job.error = None
        except Exception as exc:
            job.state = "failed"
            job.error = str(exc)
            job.stage = job.stage or "validating"
            work = getattr(exc, "work", None)
            if work is not None:
                job.log_path = str(Path(work) / "compose.log")
        else:
            job.state = "succeeded"
            job.stage = "done"
            job.percent = 100
            job.output_mp4 = result["mp4"]
            job.output_srt = result["srt"]
            job.output_vtt = result.get("vtt")
            job.output_timeline = result.get("timeline")
            job.scenes_cached = result["cached"]
            job.scenes_rendered = result["rendered"]
        job.finished_at = utc_now()
        self._persist(job)

    def _persist(self, job: RenderJob) -> None:
        try:
            project = self.store.load(job.project_id)
        except Exception:
            return
        self._write(project, job)

    def _write(self, project: Project, job: RenderJob) -> None:
        if not job.log_path:
            job.log_path = str(Path(project.folder) / "scenes" / "render.log")
        path = Path(project.folder) / "jobs" / f"{job.job_id}.json"
        _atomic_write(path, job.model_dump_json(indent=2))
