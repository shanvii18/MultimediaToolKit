"""Phase 9: Application Insights tracing is opt-in and never breaks start-up."""

import builtins
import logging

from app.core import config as config_module
from app.core import telemetry


def test_tracing_off_without_connection_string(monkeypatch):
    monkeypatch.setattr(config_module.settings, "APPLICATIONINSIGHTS_CONNECTION_STRING", "")
    assert telemetry.setup_azure_monitor() is False


def test_missing_package_logs_and_keeps_running(monkeypatch, caplog):
    monkeypatch.setattr(
        config_module.settings,
        "APPLICATIONINSIGHTS_CONNECTION_STRING",
        "InstrumentationKey=00000000-0000-0000-0000-000000000000",
    )
    real_import = builtins.__import__

    def no_azure(name, *args, **kwargs):
        if name.startswith("azure.monitor"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_azure)
    with caplog.at_level(logging.WARNING):
        assert telemetry.setup_azure_monitor() is False
    assert "azure-monitor-opentelemetry is not installed" in caplog.text


def test_instrument_app_is_safe_without_opentelemetry():
    from fastapi import FastAPI

    telemetry.instrument_app(FastAPI())  # no exception when the instrumentation package is absent
