import logging
import os
import socket
import threading
import time
import uuid

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.observability import JOB_DURATION, JOB_PEAK_MEMORY, JOBS_FINISHED
from app.models.entities import Job
from app.services.job_queue import LOCAL_WAKE, claim_next_job, heartbeat, recover_stale_jobs, wait_for_job_signal
from app.services.job_runner_service import job_runner_service

logger = logging.getLogger(__name__)


def default_worker_id(prefix: str = "worker") -> str:
    return f"{prefix}-{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"


class JobWorker:
    """Polls the jobs table, executes one job at a time, and sends lease heartbeats."""

    def __init__(self, worker_id: str | None = None) -> None:
        self.worker_id = worker_id or default_worker_id()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_recovery = 0.0
        self._last_guest_purge = 0.0

    # ---- single iteration (used by tests and the loop) ----
    def recover(self) -> int:
        db = SessionLocal()
        try:
            return recover_stale_jobs(db)
        finally:
            db.close()

    def purge_guest_data(self) -> int:
        """Hourly: delete guest files older than GUEST_RETENTION_HOURS (services/guests.py)."""
        from app.services.guests import purge_expired

        with SessionLocal() as db:
            return purge_expired(db)

    def run_once(self) -> str | None:
        """Claim and execute at most one job. Returns the job id processed, or None."""
        db = SessionLocal()
        try:
            job_id = claim_next_job(db, self.worker_id)
        finally:
            db.close()
        if job_id is None:
            return None

        peak_mb: float | None = None
        beat_stop = threading.Event()
        beat = threading.Thread(target=self._heartbeat_loop, args=(job_id, beat_stop), daemon=True)
        beat.start()
        try:
            if settings.JOB_ISOLATION:
                # Separate process + memory watchdog: a heavy job can never take the API down.
                from app.worker.isolated import run_job_isolated

                peak_mb = run_job_isolated(job_id, max_seconds=self._time_limit(job_id)).get("peak_mb")
            else:
                job_runner_service.process_job(job_id, already_claimed=True)
        except Exception:  # process_job records failures itself; never let the loop die
            logger.exception("Unexpected error while processing job %s", job_id)
        finally:
            beat_stop.set()
            beat.join(timeout=5)
        self._record_metrics(job_id, peak_mb)
        return job_id

    @staticmethod
    def _time_limit(job_id: str) -> float | None:
        """Lecture jobs read several sections (each saved as it finishes), so they get a longer limit."""
        with SessionLocal() as db:
            job = db.get(Job, job_id)
            return float(settings.LECTURE_JOB_MAX_SECONDS) if job and job.tool == "lecture_to_notes" else None

    @staticmethod
    def _record_metrics(job_id: str, peak_mb: float | None) -> None:
        """Count the finished job and its duration (read back from the DB: works for isolated jobs too)."""
        try:
            with SessionLocal() as db:
                job = db.get(Job, job_id)
                if job is None:
                    return
                JOBS_FINISHED.labels(job.tool, job.status).inc()
                if job.started_at and job.completed_at:
                    JOB_DURATION.labels(job.tool).observe((job.completed_at - job.started_at).total_seconds())
                if peak_mb:
                    JOB_PEAK_MEMORY.labels(job.tool).observe(peak_mb)
        except Exception:  # metrics must never stop the worker
            logger.warning("Could not record metrics for job %s", job_id, exc_info=True)

    def drain(self, max_jobs: int = 100) -> int:
        processed = 0
        while processed < max_jobs and self.run_once():
            processed += 1
        return processed

    def _heartbeat_loop(self, job_id: str, stop: threading.Event) -> None:
        while not stop.wait(settings.WORKER_HEARTBEAT_SECONDS):
            db = SessionLocal()
            try:
                heartbeat(db, job_id, self.worker_id)
            except Exception:
                logger.exception("Heartbeat failed for job %s", job_id)
            finally:
                db.close()

    # ---- continuous loop ----
    def run_forever(self) -> None:
        logger.info("Job worker %s started (poll every %ss).", self.worker_id, settings.WORKER_POLL_INTERVAL_SECONDS)
        while not self._stop.is_set():
            try:
                if time.monotonic() - self._last_recovery > max(30, settings.WORKER_HEARTBEAT_SECONDS):
                    self.recover()
                    self._last_recovery = time.monotonic()
                if time.monotonic() - self._last_guest_purge > 3600:
                    self.purge_guest_data()
                    self._last_guest_purge = time.monotonic()
                # Idle: wake instantly on a Redis signal if enabled, otherwise poll the database.
                if self.run_once() is None and wait_for_job_signal(settings.WORKER_POLL_INTERVAL_SECONDS) is None:
                    # Wakes at once when this process accepts a job; DB polling still covers others.
                    LOCAL_WAKE.wait(settings.WORKER_POLL_INTERVAL_SECONDS)
                    LOCAL_WAKE.clear()
            except Exception:
                logger.exception("Worker loop error; retrying shortly.")
                self._stop.wait(settings.WORKER_POLL_INTERVAL_SECONDS)
        logger.info("Job worker %s stopped.", self.worker_id)

    def start_in_background(self) -> None:
        self._thread = threading.Thread(target=self.run_forever, name="mtk-job-worker", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        LOCAL_WAKE.set()  # do not sit out the poll interval on shutdown
        if self._thread:
            self._thread.join(timeout=timeout)
