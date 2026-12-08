"""Optional distributed tracing to Azure Application Insights (OpenTelemetry).

Enabled only when ``APPLICATIONINSIGHTS_CONNECTION_STRING`` is set *and* the optional package is installed
(``requirements-azure.txt``; the ``-azure`` image variant). Then requests (FastAPI), outgoing HTTP calls and
PostgreSQL queries become traces with timings and exceptions in Application Insights, alongside the Prometheus
metrics and JSON logs. Anything missing just logs why and leaves the app running unchanged.
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)


def setup_azure_monitor() -> bool:
    """Configure the Azure Monitor exporter (traces, exceptions). True when tracing is active."""
    connection = settings.APPLICATIONINSIGHTS_CONNECTION_STRING.strip()
    if not connection:
        return False
    try:
        from azure.monitor.opentelemetry import configure_azure_monitor
    except ImportError:
        logger.warning(
            "APPLICATIONINSIGHTS_CONNECTION_STRING is set but azure-monitor-opentelemetry is not installed "
            "(use the -azure image or pip install -r requirements-azure.txt); tracing is off."
        )
        return False
    configure_azure_monitor(
        connection_string=connection,
        logger_name="mtk",  # only our loggers are exported, not every library's debug output
        resource_attributes={"service.name": settings.OTEL_SERVICE_NAME, "service.version": settings.APP_VERSION},
    )
    logger.info("Azure Monitor (Application Insights) tracing enabled.")
    return True


def instrument_app(app: Any) -> None:
    """Trace every request of this FastAPI app. Explicit, because ``main`` imports FastAPI before telemetry is
    configured, so patching the class at configure time would miss the app object."""
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    except ImportError:
        return
    FastAPIInstrumentor.instrument_app(app, excluded_urls="health,health/ready,metrics")
