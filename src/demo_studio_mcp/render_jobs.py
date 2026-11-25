"""
Background render jobs for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Jobs are JSON files under the project jobs folder. A single worker runs
them so a tool call can return before the encode finishes. Jobs left
running by an older process are marked failed on startup.
"""

from __future__ import annotations

import os
import threading
import uuid
from pathlib import Path

from demo_studio_mcp.models import Project, RenderJob
from demo_studio_mcp.project_store import ProjectStore, _atomic_write, utc_now

class JobManager:
    def __init__(self, store: ProjectStore):
        self.store = store
        workers = max(1, int(os.environ.get("DEMO_STUDIO_RENDER_WORKERS", "1") or "1"))
        self._slots = threading.Semaphore(workers)
        self._jobs: dict[str, RenderJob] = {}
        self._lock = threading.Lock()
        self._recover()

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
                if job.state == "running":
                    job.state = "failed"
                    job.error = "interrupted_by_restart"
                    job.finished_at = utc_now()
                    self._write(project, job)
                self._jobs[job.job_id] = job

    def create(self, project: Project, **options) -> RenderJob:
        job = RenderJob(job_id=uuid.uuid4().hex, project_id=project.project_id, state="queued", **options)
        with self._lock:
            self._jobs[job.job_id] = job
        self._write(project, job)

        def launch() -> None:
            with self._slots:
                self._run(job.job_id)

        threading.Thread(target=launch, name="demo-render", daemon=True).start()
        return job

    def get(self, job_id: str) -> RenderJob | None:
        with self._lock:
            if job_id in self._jobs:
                return self._jobs[job_id]
        for project in self.store.list_projects():
            path = Path(project.folder) / "jobs" / f"{job_id}.json"
            if path.is_file():
                job = RenderJob.model_validate_json(path.read_text(encoding="utf-8"))
                with self._lock:
                    self._jobs[job_id] = job
                return job
        return None

    def request_cancel(self, job_id: str) -> RenderJob | None:
        job = self.get(job_id)
        if job is None:
            return None
        job.cancel_requested = True
        if job.state in ("succeeded", "failed", "cancelled"):
            return job
        job.state = "cancelled" if job.state == "queued" else job.state
        self._persist(job)
        return job

    def cancelled(self, job_id: str) -> bool:
        job = self.get(job_id)
        return bool(job and job.cancel_requested)

    def update(self, job: RenderJob, **changes) -> None:
        for key, value in changes.items():
            setattr(job, key, value)
        self._persist(job)

    def _run(self, job_id: str) -> None:
        from demo_studio_mcp.flow_renderer import CaptureCancelled
        from demo_studio_mcp.render_tools import RenderCancelled, render_storyboard

        job = self.get(job_id)
        if job is None or job.cancel_requested:
            if job is not None:
                job.state = "cancelled"
                job.finished_at = utc_now()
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
