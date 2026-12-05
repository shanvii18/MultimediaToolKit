"""Standalone worker process: `python -m app.worker` (used by docker-compose)."""

import logging
import signal
from types import FrameType

from prometheus_client import start_http_server

from app.core.config import settings
from app.core.migrations import upgrade_database
from app.core.observability import setup_logging
from app.worker.runner import JobWorker

setup_logging(settings.effective_log_format, settings.LOG_LEVEL)


def main() -> None:
    """Apply migrations, then claim and run jobs until SIGINT/SIGTERM."""
    upgrade_database()
    if settings.WORKER_METRICS_PORT:
        # Counters live in this process's memory, so the standalone worker serves its own /metrics.
        start_http_server(settings.WORKER_METRICS_PORT)
        logging.info("Worker metrics on :%s/metrics", settings.WORKER_METRICS_PORT)
    worker = JobWorker()

    def _shutdown(signum: int, frame: FrameType | None) -> None:
        logging.info("Signal %s received; finishing current job then stopping.", signum)
        worker._stop.set()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)
    worker.run_forever()


if __name__ == "__main__":
    main()
