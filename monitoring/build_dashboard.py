"""Generate monitoring/grafana/dashboards/mtk.json (the Grafana dashboard) from readable panel specs.

    python monitoring/build_dashboard.py

Each panel is (title, PromQL query, legend, unit, width). Edit here, re-run, commit the JSON.
"""

import json
from pathlib import Path

PANELS = [
    # Row 1: traffic and latency
    ("Requests / s by status", "sum by (status) (rate(mtk_http_requests_total[5m]))", "{{status}}", "reqps", 8),
    (
        "API latency p50 / p95 (s)",
        "histogram_quantile(0.50, sum by (le) (rate(mtk_http_request_duration_seconds_bucket[5m])))",
        "p50",
        "s",
        8,
    ),
    (
        "5xx error ratio",
        'sum(rate(mtk_http_requests_total{status=~"5.."}[5m])) / clamp_min(sum(rate(mtk_http_requests_total[5m])), 1e-9)',
        "5xx share",
        "percentunit",
        8,
    ),
    # Row 2: jobs
    ("Jobs finished / min by status", "sum by (status) (rate(mtk_jobs_total[5m])) * 60", "{{status}}", "short", 8),
    (
        "Job duration p50 / p95 by conversion (s)",
        "histogram_quantile(0.95, sum by (le, tool) (rate(mtk_job_duration_seconds_bucket[15m])))",
        "p95 {{tool}}",
        "s",
        8,
    ),
    ("Queue: jobs waiting / running", 'mtk_jobs_in_state{status=~"queued|running"}', "{{status}}", "short", 8),
    # Row 3: failures and memory
    (
        "Failed jobs / min by conversion",
        'sum by (tool) (rate(mtk_jobs_total{status="failed"}[5m])) * 60',
        "{{tool}}",
        "short",
        8,
    ),
    ("Process memory (MB)", "process_resident_memory_bytes / 1024 / 1024", "{{job}}", "decmbytes", 8),
    (
        "Isolated job peak memory p95 (MB)",
        "histogram_quantile(0.95, sum by (le, tool) (rate(mtk_job_peak_memory_mb_bucket[30m])))",
        "{{tool}}",
        "decmbytes",
        8,
    ),
]

# Extra queries drawn on an existing panel (title -> list of (query, legend)).
EXTRA = {
    "API latency p50 / p95 (s)": [
        ("histogram_quantile(0.95, sum by (le) (rate(mtk_http_request_duration_seconds_bucket[5m])))", "p95")
    ],
    "Job duration p50 / p95 by conversion (s)": [
        ("histogram_quantile(0.50, sum by (le, tool) (rate(mtk_job_duration_seconds_bucket[15m])))", "p50 {{tool}}")
    ],
}


def panel(pid: int, title: str, expr: str, legend: str, unit: str, width: int, x: int, y: int) -> dict:
    targets = [{"refId": "A", "expr": expr, "legendFormat": legend, "datasource": {"uid": "prometheus"}}]
    for i, (extra_expr, extra_legend) in enumerate(EXTRA.get(title, []), start=1):
        targets.append(
            {
                "refId": chr(65 + i),
                "expr": extra_expr,
                "legendFormat": extra_legend,
                "datasource": {"uid": "prometheus"},
            }
        )
    return {
        "id": pid,
        "type": "timeseries",
        "title": title,
        "datasource": {"type": "prometheus", "uid": "prometheus"},
        "gridPos": {"h": 8, "w": width, "x": x, "y": y},
        "fieldConfig": {"defaults": {"unit": unit}, "overrides": []},
        "options": {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}},
        "targets": targets,
    }


def build() -> dict:
    panels, x, y = [], 0, 0
    for pid, (title, expr, legend, unit, width) in enumerate(PANELS, start=1):
        if x + width > 24:
            x, y = 0, y + 8
        panels.append(panel(pid, title, expr, legend, unit, width, x, y))
        x += width
    return {
        "uid": "mtk-overview",
        "title": "MultimediaToolKit overview",
        "tags": ["mtk"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 1,
        "refresh": "10s",
        "time": {"from": "now-1h", "to": "now"},
        "panels": panels,
    }


if __name__ == "__main__":
    out = Path(__file__).parent / "grafana" / "dashboards" / "mtk.json"
    out.write_text(json.dumps(build(), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(PANELS)} panels)")
