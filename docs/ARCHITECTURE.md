# Architecture

How MultimediaToolKit is put together, why, and where to look in the code. Design decisions with their trade-offs
are numbered in [DECISIONS.md](DECISIONS.md) (D1–D55); this document is the map.

## 1. System overview

```mermaid
flowchart TB
  subgraph Client
    B[Browser]
  end
  subgraph Web["Frontend (Next.js 14, Vercel)"]
    FE[App Router pages] --- PX["/api/* rewrite proxy"]
  end
  subgraph Core["Backend (one Docker image)"]
    API["FastAPI /api/v1<br/>auth · media · jobs · admin"]
    W["Worker<br/>python -m app.worker<br/>(or embedded thread)"]
  end
  subgraph Data
    PG[(PostgreSQL<br/>users · sessions · jobs · leases)]
    R[(Redis<br/>wake-ups · result cache)]
    S3[(S3-compatible bucket)]
  end
  subgraph Events["Event-driven (Terraform)"]
    Q[[SQS mtk-thumbnails + DLQ]]
    L[Thumbnail Lambda / local consumer]
  end
  B --> FE
  PX --> API
  API --> PG & R & S3
  W --> PG & S3
  R -.-> W
  S3 -- ObjectCreated media/* --> Q --> L -- thumbnails/*.jpg --> S3
```

| Layer | Code | Responsibility |
|---|---|---|
| Pages | `frontend/src/app/` | Catalogue, conversion workspace, history, library, account, admin |
| API client | `frontend/src/services/apiClient.ts` | In-memory access token, single-flight refresh, retry on 401 |
| Routers | `backend/app/api/v1/` | HTTP only: validation, auth, status codes; no media work |
| Registry | `backend/app/engines/registry.py` | The 20 conversions, their modes, parameters and required engines |
| Pipelines | `backend/app/engines/pipelines/` | Workflows that combine engines (e.g. OCR → TTS) |
| Adapters | `backend/app/adapters/` | One wrapper per engine (FFmpeg, Whisper, Kokoro, Tesseract, AI provider) |
| Queue | `backend/app/services/job_queue.py` | Claim, lease, heartbeat, recovery, Redis wake-up |
| Worker | `backend/app/worker/` | Runs jobs, optional per-job process isolation with a memory watchdog |
| Storage | `backend/app/services/storage_service.py` | Local disk or S3 (presigned downloads, start-up check) |
| Auth | `backend/app/services/auth_sessions.py` | JWT, refresh rotation, reuse detection, password reset |

## 2. Request and job lifecycle

```mermaid
sequenceDiagram
  participant U as Browser
  participant A as API
  participant D as PostgreSQL
  participant R as Redis
  participant W as Worker
  participant S as Storage
  U->>A: POST /api/v1/media (file)
  A->>S: put media/<uuid>.<ext>
  A-->>U: asset id
  U->>A: POST /api/v1/jobs {tool, inputs, params} + Idempotency-Key
  A->>R: result cache lookup (sha256 of user, tool, params, input bytes)
  alt cache hit
    A-->>U: job already succeeded (outputs reused)
  else miss
    A->>D: INSERT job (queued)
    A->>R: PUBLISH wake-up
    A-->>U: job id (status queued), ~30-80 ms
    W->>D: claim oldest queued job (FOR UPDATE SKIP LOCKED) + lease
    loop while running
      W->>D: heartbeat, progress %
    end
    W->>S: outputs
    W->>D: succeeded + job_outputs
  end
  U->>A: GET /api/v1/jobs/{id} (poll)
  U->>A: GET /api/v1/assets/{id}/download
  A-->>U: 307 to a presigned URL (S3) or a signed local link
```

Key properties:
- **Requests never do media work.** `POST /jobs` only validates and inserts, so API latency stays flat under load
  (load test: p95 ≤ 450 ms for every request type except sign-up, while 10 users kept the worker saturated).
- **The database is the queue.** A job row is the source of truth; Redis only wakes idle workers sooner. Losing
  Redis delays jobs by one poll interval, it never loses them.
- **At-least-once with bounded retries.** Workers heartbeat their lease. A lease silent for `JOB_STALE_AFTER_SECONDS`
  is recovered: re-queued while `attempts < JOB_MAX_ATTEMPTS`, otherwise failed with a clear message.
- **Idempotent submission.** The same `Idempotency-Key` returns the same job, so a retried request after a dropped
  response does not run the conversion twice.
- **Clean failures.** Errors map to stable codes (`NO_SPEECH`, `INPUT_TOO_LONG`, `AI_PROVIDER_ERROR`, …) and partial
  outputs are deleted.

## 3. Authentication

```mermaid
sequenceDiagram
  participant B as Browser
  participant N as Next.js proxy (same origin)
  participant A as API
  B->>N: POST /api/v1/auth/login
  N->>A: forward
  A-->>B: {access_token (JWT, 15 min)} + Set-Cookie mtk_refresh (httpOnly, path /api/v1/auth) + mtk_csrf
  B->>N: API calls with Authorization: Bearer <JWT>
  Note over B: token lives in memory only (no localStorage → nothing for XSS to steal at rest)
  B->>N: POST /auth/refresh + X-CSRF-Token (= mtk_csrf cookie)
  A->>A: UPDATE refresh_tokens SET used_at=now WHERE hash=? AND used_at IS NULL
  alt rowcount = 1
    A-->>B: new JWT + new refresh cookie (rotation)
  else token already used
    A->>A: within 10 s grace → refresh_race (two tabs); otherwise revoke the whole session (theft signal)
  end
```

- Every JWT names its session (`sid`); each request checks the session is not revoked, so sign-out, "sign out
  everywhere", password change and admin force-sign-out apply instantly, not after 15 minutes.
- Refresh and reset tokens are 256-bit random values stored only as SHA-256.
- The `/api` proxy keeps cookies first-party (`SameSite=Lax` works, no third-party-cookie problems on Vercel).

## 4. Storage and the event-driven thumbnail pipeline

- `STORAGE_BACKEND=s3` works with any S3 API (Cloudflare R2, Backblaze B2, AWS; LocalStack or moto in development).
  Downloads are presigned GETs with a forced `attachment` disposition and a short TTL. At start-up the API checks the
  bucket; `/health/ready` reports storage so an orchestrator stops routing to a pod that cannot reach it.
- `infra/terraform` creates the bucket (encryption, public-access block, lifecycle), the SQS queue with a dead-letter
  queue, the bucket → queue notification for `media/` and the Lambda with an SQS event-source mapping using
  **partial batch responses**, so one corrupt image does not make nine good ones retry.
- The handler (`app/services/thumbnails.py`) is standalone (stdlib + boto3 + Pillow), so the same file runs in
  Lambda and in `python -m app.worker.thumbnails` (long-polling consumer for environments without Lambda).
  Measured with moto: thumbnail ready a median 0.45 s after the upload request.

## 5. Deployment targets

| Target | What runs | Notes |
|---|---|---|
| Docker Compose | postgres, redis, backend, worker, frontend, mailpit (+ LocalStack, Prometheus, Grafana profiles) | one command locally |
| Free hosting | Vercel (frontend) + Render free (API with embedded worker) + Neon (PostgreSQL) | CI-gated deploy hook |
| Kubernetes (kind) | `infra/k8s`: HPAs for API (1–3), worker (1–4), frontend; PostgreSQL StatefulSet; in-cluster S3 | restricted Pod Security Standard; CI brings it up |
| Azure Container Apps | `infra/azure/main.bicep`: scale to zero, Log Analytics cap, App Insights | written and compiled, not deployed |
| GHCR | `release.yml` on tags: images + provenance + Trivy | GPL licence files in the image |

Several replicas can start at once because start-up migrations take a PostgreSQL advisory lock (D48), and every
pod is stateless when storage is S3.

## 6. Observability

- JSON logs with a per-request `request_id` (accepted from `X-Request-ID`, echoed back).
- Prometheus metrics: HTTP rate/latency per route template, jobs finished per conversion and status, job duration,
  per-job peak memory, queue depth, auth events. Grafana dashboard generated from code (`monitoring/`).
- Opt-in OpenTelemetry → Azure Application Insights (`-azure` image + connection string).

## 7. Testing strategy

| Level | Tool | What it proves |
|---|---|---|
| Unit + API | pytest (SQLite and PostgreSQL 16 in CI) | business rules, auth edge cases, queue recovery, migrations in sync with models |
| Engines | pytest with real FFmpeg/Whisper/Kokoro/Tesseract | conversions produce valid files |
| Cloud | moto in-process, Terraform apply to moto in CI | S3, SQS, DLQ redrive, partial batch failures |
| Browser | Playwright (real Next build + API + SMTP sink) | sign-up → convert → download → reset password flows |
| Load | Locust | API latency and failure rate while the worker is saturated |
| Scaling | Locust + `--scale worker=N` | throughput vs worker count: 3.4× from 1 to 4 workers (`results/scaling.md`) |
| Cluster | kind in CI | manifests deploy, probes pass, smoke test through the cluster |

## 8. Known limits

- One worker on the free Render plan: jobs queue under load (by design; scale workers, not the API).
- Render's free disk is ephemeral; S3 storage removes that limit when configured.
- In-memory rate-limit counters are per instance; with several API replicas they should move to Redis.
- Five video-generation modes need a GPU; they run offline on a free Kaggle GPU via `notebooks/gpu_modes_kaggle.ipynb`.
