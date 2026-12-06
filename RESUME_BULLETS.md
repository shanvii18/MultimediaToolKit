# Résumé entry: MultimediaToolKit

**Title options**
- MultimediaToolKit: Distributed Media Conversion Platform (FastAPI, Next.js, AWS, Kubernetes)
- Full-Stack Media Processing Platform with Event-Driven Cloud Pipeline

**Bullets** (every number is produced by a script in this repository; source in brackets, not for the résumé)

- Built a full-stack media conversion platform (**20 conversions**, 5 formats) with **FastAPI, Next.js/TypeScript
  and PostgreSQL**, using a fault-tolerant job queue (`SKIP LOCKED` claims, leases, heartbeats, automatic retry) and
  a Redis result cache that answers repeat requests **up to 159× faster**. [results/cache_speedup.md]
- Load-tested with **Locust**: **108 real conversions and 1,812 API requests with 0 failures** under 10 concurrent
  users, with API p95 latency ≤ 450 ms, because media work runs off the request path. [results/load_test.md]
- Designed an **event-driven AWS pipeline** (S3 → SQS + dead-letter queue → Lambda, partial batch failures) in
  **Terraform**, tested on LocalStack/moto in CI; thumbnails are ready a **median 0.45 s** after upload.
  [results/thumbnail_flow.md]
- Secured auth with **JWT access tokens, rotating httpOnly refresh cookies with reuse detection, CSRF
  double-submit, password reset and RBAC**; shipped with **259 backend tests (87.5% coverage, SQLite + PostgreSQL)**,
  **Playwright** e2e tests, Docker, **Kubernetes (kind, HPA)** and a GitHub Actions CI/CD pipeline that gates the
  deploy. [results/test_report.md, results/e2e.md, results/auth_flow.md]

**ATS keywords:** Python, FastAPI, SQLAlchemy, Alembic, PostgreSQL, Redis, TypeScript, React, Next.js, REST API,
OpenAPI, JWT, OAuth-style refresh tokens, RBAC, AWS, S3, SQS, Lambda, Terraform, Infrastructure as Code, LocalStack,
Docker, Docker Compose, Kubernetes, HPA, kustomize, Azure Container Apps, Bicep, GitHub Actions, CI/CD, GHCR,
Prometheus, Grafana, OpenTelemetry, pytest, Playwright, Locust, load testing, distributed systems, event-driven
architecture, FFmpeg, Whisper, OCR (Tesseract), text-to-speech.

**Interview prep:** [docs/INTERVIEW_PREP.md](docs/INTERVIEW_PREP.md). Be ready to open the source file behind each
bullet; the numbers are re-runnable, so say "measured on my laptop with script X" rather than presenting them as
production traffic.
