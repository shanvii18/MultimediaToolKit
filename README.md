# MultimediaToolKit

[![CI](https://github.com/shanvii18/MultimediaToolKit/actions/workflows/ci.yml/badge.svg)](https://github.com/shanvii18/MultimediaToolKit/actions/workflows/ci.yml)
[![Deploy (Render)](https://github.com/shanvii18/MultimediaToolKit/actions/workflows/deploy-render.yml/badge.svg)](https://github.com/shanvii18/MultimediaToolKit/actions/workflows/deploy-render.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Convert anything into anything: **5 formats (Text, Image, Audio, Video, Animation) and 20 directed conversions**. Each one does a real operation and produces a real downloadable file.

A full-stack media platform built like a production service: an async job queue with leases and recovery, JWT auth
with rotating refresh cookies, S3 storage with an event-driven thumbnail pipeline (SQS → Lambda, Terraform), Redis
caching, Prometheus/Grafana, Docker, Kubernetes, and CI that runs unit, PostgreSQL, browser and infrastructure tests.
Every number in this README comes from a script you can re-run ([Measured results](#measured-results)).

- **Frontend:** Next.js 14 (App Router), TypeScript, Tailwind, dark and light mode, responsive
- **Backend:** FastAPI, SQLAlchemy 2, Alembic, PostgreSQL (SQLite for local dev), a durable DB-backed job queue (optional Redis wake-ups), and S3-compatible storage
- **Engines:** FFmpeg, faster-whisper, Kokoro-82M TTS, Tesseract OCR and Pillow, all on CPU. An optional hosted AI provider (Cloudflare Workers AI or Hugging Face, plus Google Gemini for image description and speech) handles generative image models, image description and, when configured, faster cloud speech (see [Speech engines](#speech-engines)).
- **Infrastructure:** Docker Compose, Kubernetes (kind, kustomize, HPA), Terraform (S3, SQS, Lambda, IAM) on LocalStack/moto, GitHub Actions CI/CD, GHCR, Azure Container Apps (Bicep)
- **Quality and operations:** pytest (SQLite + PostgreSQL), Playwright, Locust, ruff/black/mypy, Prometheus + Grafana, structured JSON logs, OpenTelemetry (opt-in)

**Live demo:** https://multimedia-tool-kit.vercel.app (free account: sign up with email and password) · **API:** https://mtk-backend.onrender.com/health · **Presenting?** See [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md)

| Image → Text (OCR) | Text → Image (poster) |
|---|---|
| ![OCR result](docs/screenshots/ocr-result.png) | ![Poster result](docs/screenshots/poster-result.png) |
| **Conversion catalogue** | **Conversion history** |
| ![Catalogue](docs/screenshots/convert-catalogue.png) | ![History](docs/screenshots/history.png) |

<sub>Screenshots are taken from the real app by a Playwright script (`SCREENSHOTS=1 npx playwright test screenshots`).</sub>

---

## The 20 conversions

Each conversion has at least one **CPU mode that always works**. *AI modes* need an AI provider to be configured (see [AI provider](#ai-provider-optional)). Without one they say so and are never faked.

| # | Conversion | CPU modes | AI modes (provider) |
|---|---|---|---|
| 1 | Text → Audio | Kokoro neural TTS (9 voices, MP3/WAV/OGG/FLAC/M4A) | n/a |
| 2 | Audio → Text | Whisper transcript as TXT/SRT/VTT/JSON | n/a |
| 3 | Video → Text | FFmpeg + Whisper | n/a |
| 4 | Video → Audio | FFmpeg extraction (5 formats) | n/a |
| 5 | Animation → Text | On-screen text (Tesseract) + speech (Whisper) | Describe visuals |
| 6 | Animation → Audio | Extract soundtrack · read on-screen text aloud | Narrate visuals |
| 7 | Text → Image | Typography poster | AI image (FLUX.1-schnell) |
| 8 | Text → Video | Narrated scene video (cards + Kokoro + Ken Burns + captions) | AI-illustrated scenes |
| 9 | Text → Animation | Kinetic typography GIF/WebP | AI image loop |
| 10 | Audio → Image | Waveform art · spectrogram | AI cover art (speech + mood → prompt) |
| 11 | Audio → Video | Waves / spectrum / bars visualiser + Whisper captions | Visualiser on AI art |
| 12 | Audio → Animation | Waveform loop · beat pulse | AI art pulse |
| 13 | Image → Text | OCR (Tesseract) | Describe image |
| 14 | Image → Audio | Read text aloud (OCR → TTS) | Describe in speech |
| 15 | Image → Video | Ken Burns camera motion | AI-narrated video |
| 16 | Image → Animation | Seamless motion loop | n/a |
| 17 | Video → Image | Frame picker + edits · best frame · poster | AI poster |
| 18 | Video → Animation | Palette GIF/WebP, effects (cartoon, vintage, B&W), boomerang | n/a |
| 19 | Animation → Image | Best frame · poster · contact sheet | n/a |
| 20 | Animation → Video | MP4/WebM, loops, motion smoothing | n/a |

The live status of every conversion and mode on a given server is available at `GET /api/v1/conversions`. If an engine is missing (for example Tesseract), the UI shows **"Engine not installed"** and the API refuses the job with 503.

## Features
- **Conversion workspace** (`/convert/[id]`), generated from the backend registry: drag-and-drop upload, local preview (scrub a video to pick a frame), mode and settings forms, live progress with step messages, and audio, image and text previews with downloads.
- **Conversion history** (`/jobs`) with filters, errors and all output files. **Projects and media library** (`/projects`) with search, type filter, previews and delete.
- **Public accounts:** anyone can sign up with an email and password (scrypt-hashed). Sign-in issues a 15-minute JWT
  (kept in memory) and a rotating refresh token in an httpOnly cookie with reuse detection; password reset by email;
  `user`/`admin` roles. Sign-up and sign-in are rate-limited. Every user sees only their own files, jobs and history,
  and downloads use short-lived signed links. Details: [Accounts and sign-in security](#accounts-and-sign-in-security).
- **Reliability:** durable job queue with leases, heartbeats and automatic recovery; FFmpeg timeouts; honest error codes (`NO_SPEECH`, `NO_AUDIO`, `INPUT_TOO_LONG`, `AI_PROVIDER_ERROR`, …); failed jobs leave no partial files behind.
- **Security:** server-derived MIME types, `nosniff` and sandbox CSP on downloads, upload allow-list and size cap, path-traversal-safe storage keys, and refusal to start in production with an unsafe configuration.

## Architecture
```mermaid
flowchart LR
  B[Browser] -->|HTTPS| FE["Next.js 14<br/>(Vercel)"]
  FE -->|"/api proxy<br/>JWT + refresh cookie"| API["FastAPI API<br/>/api/v1"]
  API -->|"jobs = durable queue<br/>(Alembic)"| PG[(PostgreSQL)]
  API -->|"wake-ups, result cache,<br/>rate limits"| R[(Redis)]
  API -->|"presigned URLs"| S3[("S3-compatible storage<br/>R2 / B2 · LocalStack in dev")]
  W["Worker(s)<br/>python -m app.worker"] -->|"claim · heartbeat · recover"| PG
  R -.->|wake| W
  W --> ENG["Engines: FFmpeg · Whisper · Kokoro ·<br/>Tesseract · Pillow · AI provider (opt.)"]
  W -->|outputs| S3
  S3 -->|ObjectCreated| Q[[SQS + DLQ]] --> L["Thumbnail Lambda<br/>(or local consumer)"] -->|thumbnails/| S3
  API & W -->|/metrics| P[Prometheus → Grafana]
  API -.->|"opt-in OTel"| AI[Azure App Insights]
```
Runs the same way under Docker Compose, on Kubernetes (kind: HPAs for API, worker and frontend) and on free hosting
(Vercel + Render + Neon). Deeper write-up: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

Code map: `backend/app/engines/registry.py` (the 20 conversions), `backend/app/engines/pipelines/` (workflows), `backend/app/adapters/` (engines), `frontend/src/app/convert/` (workspace UI).

## Local development

### Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1                              # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
# optional: keep model weights off the system drive
Set-Content -Path .env -Value "MODEL_CACHE_DIR=D:/MultimediaToolKit/models\"
python -m app.cli download-models                      # Whisper tiny+base, Kokoro (~330 MB)
uvicorn app.main:app --reload                           # http://localhost:8000/docs
```
System tools: **FFmpeg** (required) and **Tesseract** (for OCR modes; Windows: `winget install UB-Mannheim.TesseractOCR`). Migrations run automatically at start-up (`alembic upgrade head` also works). In development, requests without a key act as a local developer user.

### Frontend
```powershell
cd frontend
npm install
npm run dev       # http://localhost:3000; /api/* is proxied to http://localhost:8000
# API elsewhere? $env:API_PROXY_TARGET = "http://localhost:8010"  (macOS/Linux: export API_PROXY_TARGET=...)
```

### Docker (full stack, one command)
```powershell
docker compose up --build      # postgres, redis, backend (API), worker, frontend, mailpit
# or build + start + wait + end-to-end check in one go:
.\scripts\docker_up.ps1
```
App: http://localhost:3000 · API docs: http://localhost:8000/docs · Email inbox (password resets): http://localhost:8025. The backend image is multi-stage and runs as a
non-root user; the worker shares it. `python scripts/smoke_test.py --api <url>` checks any running deployment
(sign-up → upload → convert → download).

### Tests and code quality
```powershell
cd backend
pip install -r requirements-dev.txt
pytest --cov=app                 # backend + workflow tests (real FFmpeg/Whisper/Kokoro; AI provider mocked)
ruff check app migrations        # lint (config: backend/pyproject.toml)
black --check app migrations     # formatting
mypy app                         # types (strict for core/, services/, api/, worker/)

cd ..\frontend
npm run typecheck; npm run lint; npm run build
```

## Measured results
Every number below is produced by a script in [`scripts/`](scripts) and saved in [`results/`](results); re-run the
script to refresh it. Machine: a 15 W laptop CPU (Intel i5-1235U, no GPU), so a server is usually faster.

| What | Result | Script |
|---|---|---|
| Backend tests | **259/259** pass on SQLite and **259/259** on PostgreSQL; 87.5% / 87.4% line coverage | `scripts/test_report.py` |
| Conversion modes that work | **27/27** runnable local modes succeed end to end through the API | `scripts/bench_conversions.py` |
| Within 5 s (click → result, warm) | **25/27**; over: `text_to_audio/speak` 5.22 s, `text_to_video/slides` 6.42 s (local Kokoro TTS on CPU) | `scripts/bench_conversions.py` |
| API response (`POST /jobs`) | slowest 79.7 ms (work runs in the worker, never in the request) | `scripts/bench_conversions.py` |
| Live site, every mode (Render Free: 0.1 CPU, 512 MB) | **40/41 runnable modes succeed** (the one failure was Cloudflare's free daily AI allowance, used up by repeated benchmark runs); on-server modes: median **5.3 s** click → result, 13/27 within 5 s, 23/27 within 10 s; hosted-AI modes: median 15.7 s | [`results/conversions_live.md`](results/conversions_live.md) (`--name conversions_live`) |
| Result cache | identical request answered in ~0.012–0.032 s; up to **159.1×** faster | `scripts/bench_cache.py` |
| Thumbnail pipeline (S3 → SQS → handler, moto) | thumbnail ready a median 0.45 s after upload (5/5, 320 px) | `scripts/check_thumbnail_flow.py` |
| Browser e2e (Playwright, Chromium) | **6/6** pass; **13/13** pages opened; 49.6% of the opened pages' own JS executed | `frontend/e2e` + `scripts/e2e_summary.mjs` |
| Load test (Locust, 10 users, 2 min, 3 light conversions) | **108 conversions, 0 failed; 1,812 API requests, 0 failed**; job median 7.0–8.2 s under load (one embedded worker, so jobs queue) | `loadtest/locustfile.py` + `loadtest/summarise.py` |
| Live site (Playwright in Chromium against Vercel + Render) | **5/5 pass**: sign up, convert, download, OCR, session reload, admin refused, all pages error-free | [`results/e2e_live.md`](results/e2e_live.md) |
| Horizontal scaling (Compose, 30 users, 1 → 4 workers) | **75 → 256.5 jobs/min (3.4×), job p95 36.6 s → 8.6 s, 0 failed jobs** | [`loadtest/scaling.py`](results/scaling.md) |
| Sign-in flow (through the `/api` proxy) | **15/15** security checks pass; median `/refresh` 18.8 ms, `/me` 16.7 ms, sign-in 82.2 ms (scrypt) | `scripts/check_auth_flow.py` |

Not run by the benchmark: 14 AI modes need a free provider key (`GEMINI_API_KEY` or Cloudflare; see below) and
5 are marked *coming soon* because they need a GPU video model that no free hosted API offers. Those 5 can be run
offline on a free Kaggle GPU with [`notebooks/gpu_modes_kaggle.ipynb`](notebooks/gpu_modes_kaggle.ipynb)
(Wan 2.1, LTX-Video, SD-Turbo, FILM); `scripts/import_gpu_samples.py` turns its output into `results/gpu_samples.md`. Full table:
[`results/conversions.md`](results/conversions.md).

Result cache, fresh vs cached (median, fakeredis 2.41 TCP server (scripts/dev_redis.py) on the same laptop):

| Conversion | Fresh | Cached | Speed-up |
|---|---|---|---|
| Video → Audio (extract) | 0.151 s | 0.028 s | 5.4× |
| Image → Text (OCR) | 0.541 s | 0.032 s | 17.1× |
| Text → Image (poster) | 0.68 s | 0.012 s | 58.0× |
| Audio → Text (Whisper transcribe) | 4.847 s | 0.03 s | 159.1× |

### Load test (Locust)
```powershell
pip install -r loadtest/requirements.txt
# API with a high sign-up limit (every simulated user signs up), then:
locust -f loadtest/locustfile.py --host http://127.0.0.1:8000 --headless -u 10 -r 2 -t 2m --stop-timeout 60 --csv results/load
python loadtest/summarise.py --users 10 --duration 2m --workers "1 uvicorn process, embedded worker"
```
Each user signs up, uploads a video and an image once, then loops over **Video → Audio (extract)**, **Image → Text
(OCR)** and **Text → Image (poster)** with `Cache-Control: no-cache` (real work, no cache hits), polling each job
until done, plus job-list and catalogue page loads. `JOB` rows in [`results/load_test.md`](results/load_test.md)
measure click → result under load. With one worker those jobs wait in the queue (single-user they take 0.15–0.7 s,
see the cache table), and that is the point of the test: the API itself stays fast (p95 ≤ 450 ms for every request
type except sign-up, which is deliberately slow scrypt hashing), and nothing fails. More throughput means more
worker replicas (`docker compose up --scale worker=3`, or the HPA in [`infra/k8s`](infra/k8s)), not a bigger API.
The summariser refuses to write results if the run took far longer than requested (e.g. the laptop slept).

### Horizontal scaling (workers vs throughput)
```powershell
docker compose up -d --build
$env:SIGNUP_RATE_LIMIT_PER_HOUR = "100000"   # every simulated user signs up
backend\.venv\Scripts\python.exe loadtest\scaling.py --workers 1 2 3 4 --users 30 --duration 2m
```
The script scales the `worker` service (`docker compose up -d --scale worker=N`), waits for an empty queue, runs the
same Locust load and writes [`results/scaling.md`](results/scaling.md). Only the worker count changes between runs,
and a run is rejected unless all 30 users signed up (an early run lost users to connection resets during ramp-up,
which made the load unequal). Measured on this laptop:

| Workers | Jobs/min | Speed-up | Job p95 (click → result) |
|---|---|---|---|
| 1 | 75.0 | 1.0× | 36.6 s |
| 2 | 132.0 | 1.76× | 16.0 s |
| 3 | 235.0 | 3.13× | 6.5 s |
| 4 | 256.5 | 3.42× | 8.6 s |

Throughput grows almost linearly to 3 workers. At 4 it flattens because every worker, the API, PostgreSQL and the
load generator share one laptop's CPU, and 30 users with think time stop generating enough work. Each worker adds
about 64 light jobs/min here, so ~16 workers would cover 1,000 jobs/min if the job mix stays the same (an
extrapolation, not a measurement). Each run happened once, so expect a few percent of noise between runs.

## CI/CD
GitHub Actions ([`.github/workflows`](.github/workflows)):
- **CI** (every push and pull request): ruff + black + mypy → the full pytest suite on **SQLite and PostgreSQL 16**
  with coverage → frontend typecheck, lint (0 warnings) and production build → **Playwright** browser tests against
  the real stack → **Terraform** fmt/validate/apply to moto plus the S3 → SQS → thumbnail pipeline end to end, and a
  Bicep build → both Docker images built, and the backend container must start, pass `/health` and run as the
  non-root user.
- **Kubernetes** (`k8s.yml`, on manifest changes or by hand): the whole stack on a kind cluster in the runner, then
  a smoke test through it.
- **Release** (`release.yml`, on `v*.*.*` tags): GHCR images with provenance attestations and Trivy scans.
- **Deploy (Render)**: runs only after CI succeeds on a push to `main`. It calls the Render deploy hook
  (GitHub secret `RENDER_DEPLOY_HOOK_URL`) and waits until `/health/ready` reports **that commit** as running
  (Render keeps the old version up while building, so plain `/health` would pass too early). `render.yaml` turns Render's own auto-deploy off,
  so an untested commit never reaches production. Without the secret (a fork or a fresh clone) the job logs a
  warning and deploys nothing.

## Observability
- **Logs:** one JSON object per line in production (`LOG_FORMAT=json`, readable text in development). Every line carries
  a `request_id`; clients may send `X-Request-ID` (letters, digits, `-_.`, ≤ 64 chars) and get it back in the response.
- **Health:** `GET /health` → `{"status":"ok"}` (liveness, 503 if the database is down). `GET /health/ready` also
  checks storage (local disk or S3 bucket, 503 when unreachable) and Redis, and lists the media engines and the
  app version.
- **Metrics:** `GET /metrics` (Prometheus format; set `METRICS_TOKEN` to require `Authorization: Bearer <token>`).
  The worker serves its job metrics on `WORKER_METRICS_PORT` (9101 in Compose). Series: HTTP requests and latency
  per route template, jobs finished per conversion and status, job duration, peak job memory, queue depth.
- **Dashboard:** `docker compose --profile monitoring up -d` adds Prometheus (http://localhost:9090) and Grafana
  (http://localhost:3001) with the provisioned *MultimediaToolKit overview* dashboard: requests/s, p50/p95 latency,
  5xx ratio, jobs/min, job p50/p95 per conversion, queue depth, failures, process and per-job memory.
  The panels are generated by [`monitoring/build_dashboard.py`](monitoring/build_dashboard.py).

## API conventions
- Versioned routes under `/api/v1`; interactive OpenAPI docs at `/docs` (grouped by tag).
- **One error format** for every 4xx/5xx:
  ```json
  {"detail": "Job not found",
   "error": {"code": "NOT_FOUND", "message": "Job not found", "request_id": "3f2c…"}}
  ```
  `detail` is kept for older clients; validation errors (422, `VALIDATION_ERROR`) add `error.fields`.
- **Rate limits** (HTTP 429, `RATE_LIMITED`, with `Retry-After`): sign-up 10/hour per IP
  (`SIGNUP_RATE_LIMIT_PER_HOUR`); sign-in 10 per 15 min per email and 30 per 15 min per IP
  (`LOGIN_RATE_LIMIT_PER_15_MIN`). Counters are in memory, per server instance. The client IP is read from the first
  `X-Forwarded-For` value, which is correct behind Render's proxy but can be spoofed when the API is reached directly,
  so the per-email sign-in limit is the one that really protects accounts.

## Configuration
All settings are environment variables; see [`.env.example`](.env.example). The important ones:

| Variable | Purpose |
|---|---|
| `ENVIRONMENT` | `development` or `production` (production requires sign-in, PostgreSQL and a signing secret) |
| `DATABASE_URL` | PostgreSQL URL (use a non-expiring one, for example Neon free tier) |
| `SIGNING_SECRET` | ≥ 32 random characters, used for signed download links |
| `ALLOWED_ORIGINS` | Your frontend origin(s) |
| `STORAGE_BACKEND` | `local` or `s3` (+ `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`) |
| `MODEL_CACHE_DIR` | Where Whisper/Kokoro weights are stored |
| `AI_PROVIDER` | `none` (default), `cloudflare` or `huggingface` |
| `QUEUE_NOTIFY_REDIS` | `true` to wake workers instantly through Redis (`REDIS_URL`) |
| `RESULT_CACHE` | `true` to reuse results of identical requests from Redis for `RESULT_CACHE_TTL_SECONDS` (24 h); `Cache-Control: no-cache` bypasses it |

### AI provider (optional)
- **Cloudflare Workers AI** (has a free daily allowance): `AI_PROVIDER=cloudflare`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` (Workers AI permission). Models: `@cf/black-forest-labs/flux-1-schnell` (images), `@cf/black-forest-labs/flux-2-klein-4b` (AI restyle from a reference image), `@cf/moondream/moondream3.1-9B-A2B` (description fallback; Gemini is tried first when `GEMINI_API_KEY` is set). LLaVA 1.5 and DreamShaper 8 LCM, used earlier, were retired by Cloudflare on 2026-11-20 (D52).
- **Hugging Face Inference**: `AI_PROVIDER=huggingface`, `HF_API_TOKEN`. Models: `black-forest-labs/FLUX.1-schnell`, `Salesforce/blip-image-captioning-large`.

- **Google Gemini API** (free tier, AI Studio key): `GEMINI_API_KEY`. Used for image description and text-to-speech
  and tried *before* Cloudflare, so Cloudflare's small daily allowance is kept for image generation.

AI usage counts against your provider account. Outputs are marked `ai_generated` in their metadata.

### Speech engines
With `CLOUD_SPEECH=true` (default) **and** a provider configured, text-to-speech runs on Gemini TTS or Cloudflare
Deepgram Aura-2, and transcription on Cloudflare Whisper large-v3-turbo. **Local Kokoro / faster-whisper are always the
automatic fallback**, and they are the only engines used when no provider is configured.

### Accounts and sign-in security
Users create their own accounts on the website (`/login` → **Create account**).

| Piece | How it works |
|---|---|
| Access token | HS256 **JWT**, 15 min (`ACCESS_TOKEN_TTL_SECONDS`), returned in the JSON body, kept **only in browser memory**, sent as `Authorization: Bearer`. The API also checks that its session is still active, so sign-out and password changes apply immediately. Roles are read from the database, never trusted from the token. |
| Refresh token | 256-bit random, **httpOnly cookie** `mtk_refresh` (path `/api/v1/auth`, `SameSite=Lax`, `Secure` outside development), stored only as SHA-256. **Rotated on every use**; presenting a spent token again revokes the whole session (reuse detection), except a 10 s grace for two tabs refreshing at once. |
| CSRF | The data API uses header auth, which browsers never send by themselves. `/refresh` and `/logout` accept the cookie only with an `X-CSRF-Token` header equal to the readable `mtk_csrf` cookie (double-submit). |
| Same-origin proxy | `next.config.mjs` proxies `/api/*`, `/health`, `/docs` to the API (`API_PROXY_TARGET`), so the refresh cookie is first-party on Vercel and needs no cross-site cookie settings. Large uploads/downloads go straight to `NEXT_PUBLIC_API_URL` when it is set. |
| Password reset | `/forgot-password` emails a single-use link (30 min, SHA-256 stored, older links stop working). Same answer for unknown emails; the email is sent after the response, so timing reveals nothing. A reset signs the account out everywhere. Dev: **Mailpit** inbox at http://localhost:8025 (Compose); prod: any SMTP relay, e.g. Brevo's free plan. |
| Roles | `user` and `admin`. Admins get `/admin` (users, roles, force sign-out, stats) and `/api/v1/admin/*`; everyone else gets 403. |

API: `POST /api/v1/auth/signup | login | refresh | logout | logout-all`,
`POST /api/v1/auth/password/forgot | reset | change`, `GET|PATCH /api/v1/admin/users`, `POST /api/v1/admin/users/{id}/sign-out`,
`GET /api/v1/admin/stats`. CLI invite keys and session tokens issued before JWTs still work until they expire.

Check the whole flow end to end through the frontend proxy (results in [`results/auth_flow.md`](results/auth_flow.md)):
```powershell
python scripts/check_auth_flow.py --base http://localhost:3000 --mailpit http://localhost:8025
```

Admin helpers:
```bash
cd backend
python -m app.cli set-role --email you@example.com --role admin   # make the first admin
python -m app.cli list-users
python -m app.cli set-password --email owner@example.com   # give an existing account a password
python -m app.cli revoke --email someone@example.com       # revoke a user's CLI access keys
```

### File storage (local disk or S3)
`STORAGE_BACKEND=local` keeps files under `STORAGE_DIR`. `STORAGE_BACKEND=s3` uses any S3-compatible bucket through
boto3, with the endpoint from `S3_ENDPOINT_URL`:

| Where | Endpoint | Cost |
|---|---|---|
| Development, Docker | LocalStack: `docker compose -f docker-compose.yml -f docker-compose.aws.yml up` | free, no AWS account |
| Development, no Docker | moto: `python -m moto.server -p 4566`, then `S3_ENDPOINT_URL=http://127.0.0.1:4566 S3_CREATE_BUCKET=true` | free |
| Production | Backblaze B2 (10 GB free, no card) or any S3 API; Cloudflare R2 also works (`S3_ENDPOINT_URL=https://<account>.r2.cloudflarestorage.com`, `S3_REGION=auto`) but needs a payment method on file to enable it | free tier |

Downloads redirect (307) to a **presigned URL** that expires after `S3_PRESIGN_TTL_SECONDS` (15 min) and forces
`Content-Disposition: attachment` with the server-derived type. The bucket is checked at start-up and in
`/health/ready` (503 when unusable); in development only, `STORAGE_FALLBACK_LOCAL=true` switches to local disk when the
endpoint is down. Verified end to end with `scripts/smoke_test.py` against the moto endpoint
([`results/smoke_s3_moto.json`](results/smoke_s3_moto.json)); this was tested against LocalStack/moto, not AWS.

### Thumbnails: S3 → SQS → Lambda (Terraform, LocalStack)
Image uploads on S3 storage get a 320 px thumbnail asynchronously: S3 `ObjectCreated` → SQS (with a dead-letter
queue) → a Python Lambda (or `python -m app.worker.thumbnails` where Lambda cannot run) → `thumbnails/<name>.jpg`,
served by `GET /api/v1/assets/{id}/thumbnail` as a presigned URL. Infrastructure is Terraform in
[`infra/terraform`](infra/terraform), applied to LocalStack or moto (no AWS account). CI applies it to moto and runs the
pipeline end to end. Measured: thumbnail ready a median **0.45 s** after upload
([`results/thumbnail_flow.md`](results/thumbnail_flow.md)). Details: [`infra/README.md`](infra/README.md).

## Deployment (all free tiers)

| Part | Service | Notes |
|---|---|---|
| Frontend | **Vercel Hobby** | Root directory `frontend`. `NEXT_PUBLIC_API_URL=https://mtk-backend.onrender.com` (build time); `/api/*` is proxied to it (or to `API_PROXY_TARGET`) so auth cookies are first-party |
| Backend | **Render Free** (Docker, Oregon) | [`render.yaml`](render.yaml), 512 MB RAM, sleeps after 15 min idle (~1 min cold start) |
| Database | **Neon Free** PostgreSQL 18 (Oregon, pooled) | Persistent; Alembic migrations run automatically at start-up |
| Files | Render local `/tmp/storage` | Temporary: cleared on restart or sleep. Old downloads return 410 Gone |

Backend environment (set in the Render dashboard; secrets never committed):
- **Secrets and URLs:** `DATABASE_URL` (Neon pooled URL), `SIGNING_SECRET` (random, at least 32 characters),
  `ALLOWED_ORIGINS` and `FRONTEND_URL` (the Vercel URL).
- **Mode:** `ENVIRONMENT=production`, `AUTH_MODE=access_key`, `EMBEDDED_WORKER=true`.
- **Email (password reset, optional):** `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`
  (e.g. Brevo free SMTP relay). Without them, reset requests are accepted but no email is sent (logged as an error).
- **Storage:** `STORAGE_BACKEND=local`, `STORAGE_DIR=/tmp/storage`.
- **512 MB tuning:** `WHISPER_DEFAULT_MODEL=tiny`, `KEEP_MODELS_LOADED=false`,
  `FFMPEG_THREADS=2`, `WHISPER_CPU_THREADS=2`, `TTS_CPU_THREADS=2`.
- **AI:** `AI_PROVIDER=cloudflare` (declared in `render.yaml`) with `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`
  and optionally `GEMINI_API_KEY` set as dashboard secrets. Without them, AI modes report "needs configuration".
- **Speed on 0.1 CPU:** `FAST_MEDIA=true` (x264 ultrafast, smaller video frames).

Long media may exceed 512 MB on the free plan; the per-job memory watchdog then stops the job with a clear error
instead of letting the server crash. See [docs/archive/DEPLOYMENT_PROGRESS.md](docs/archive/DEPLOYMENT_PROGRESS.md) for the migration record.

### Kubernetes (kind, local)
`.\scripts\kind_up.ps1` creates a kind cluster and runs everything on it: API, worker and frontend with
HorizontalPodAutoscalers, PostgreSQL StatefulSet, Redis, an in-cluster S3 (moto) and Mailpit, under the
*restricted* Pod Security Standard, then smoke-tests through the cluster. Details and design notes:
[`infra/k8s/README.md`](infra/k8s/README.md). CI runs the same script on a GitHub runner (`k8s.yml`).
Verified on a laptop (Docker Desktop, 3.7 GB for the cluster): every rollout ready and the smoke test passes
(sign up → upload → convert → presigned download) in [`results/smoke_k8s.json`](results/smoke_k8s.json). Running it end to end found
five bugs that `kubectl apply` alone never would (DNS rewrite, moto bucket addressing, forced downloads, HPA
scale-out on start-up, PowerShell 5.1), listed in D50. With under 4 GB the pods are tight; give Docker 6 GB or more.

### Container images (GHCR) and Azure Container Apps
- **Images:** pushing a tag `vX.Y.Z` runs [`release.yml`](.github/workflows/release.yml), which builds
  `ghcr.io/<owner>/mtk-backend` (plus a `-azure` variant with Application Insights tracing) and `mtk-frontend`, adds a
  signed build-provenance attestation, and scans them with Trivy (results in the Security tab). The backend image
  ships GPL-3.0 components (phonemizer, espeak-ng), so it carries their licence texts, exact versions and a written
  source offer in `/licenses` ([`backend/NOTICE`](backend/NOTICE)).
- **Azure (optional):** [`infra/azure/main.bicep`](infra/azure/main.bicep) defines Container Apps (scale to zero),
  Log Analytics (daily cap inside the free allowance) and Application Insights; deploy with the manual
  [`deploy-azure.yml`](.github/workflows/deploy-azure.yml) workflow (OIDC, no stored password). Not deployed by the
  maintainers; CI compiles the template. See [`infra/azure/README.md`](infra/azure/README.md).

## Future work
- **Queue-depth autoscaling** for workers (KEDA on the `jobs` table or Redis) instead of CPU.
- **GPU modes online:** the 5 *coming soon* video-generation modes run offline on Kaggle today; a pay-per-second GPU
  endpoint would bring them online (not free, so out of scope for now).
- **Resumable/multipart uploads** straight to S3 with presigned POSTs, so large videos skip the API.
- **WebSocket/SSE job progress** instead of polling every 0.5–2 s.
- **Per-user quotas and billing hooks** on top of the existing usage events.
- **OpenTelemetry traces end to end** (browser → API → worker) with a free backend such as Grafana Tempo.

## Licences
Project licence: [MIT](LICENSE). Third-party: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [docs/LICENSE_AUDIT.md](docs/LICENSE_AUDIT.md). Most engines and models are permissively licensed. Exception: `phonemizer`/`espeak-ng` (used by Kokoro) are GPL-3.0. That is fine for hosting; published images carry the licence texts and a written source offer in `/licenses` ([backend/NOTICE](backend/NOTICE), docs/LICENSE_AUDIT.md §4.1).
