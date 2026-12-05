# MultimediaToolKit

[![CI](https://github.com/shanvii18/MultimediaToolKit/actions/workflows/ci.yml/badge.svg)](https://github.com/shanvii18/MultimediaToolKit/actions/workflows/ci.yml)
[![Deploy (Render)](https://github.com/shanvii18/MultimediaToolKit/actions/workflows/deploy-render.yml/badge.svg)](https://github.com/shanvii18/MultimediaToolKit/actions/workflows/deploy-render.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Convert anything into anything: **5 formats (Text, Image, Audio, Video, Animation) and 20 directed conversions**. Each one does a real operation and produces a real downloadable file.

- **Frontend:** Next.js 14 (App Router), TypeScript, Tailwind, dark and light mode, responsive
- **Backend:** FastAPI, SQLAlchemy 2, Alembic, PostgreSQL (SQLite for local dev), a durable DB-backed job queue (optional Redis wake-ups), and S3-compatible storage
- **Engines:** FFmpeg, faster-whisper, Kokoro-82M TTS, Tesseract OCR and Pillow, all on CPU. An optional hosted AI provider (Cloudflare Workers AI or Hugging Face, plus Google Gemini for image description and speech) handles generative image models, image description and, when configured, faster cloud speech (see [Speech engines](#speech-engines)).

**Live demo:** https://multimedia-tool-kit.vercel.app (free account: sign up with email and password) · **API:** https://mtk-backend.onrender.com/health · **Presenting?** See [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md)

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
- **Public accounts:** anyone can sign up with an email and password (scrypt-hashed). Sign-in issues a random,
  expiring session token, stored hashed. Sign-up and sign-in are rate-limited. Every user sees only their own
  files, jobs and history, and downloads use short-lived signed links.
- **Reliability:** durable job queue with leases, heartbeats and automatic recovery; FFmpeg timeouts; honest error codes (`NO_SPEECH`, `NO_AUDIO`, `INPUT_TOO_LONG`, `AI_PROVIDER_ERROR`, …); failed jobs leave no partial files behind.
- **Security:** server-derived MIME types, `nosniff` and sandbox CSP on downloads, upload allow-list and size cap, path-traversal-safe storage keys, and refusal to start in production with an unsafe configuration.

## Architecture
```text
Next.js (Vercel)  ──HTTPS + Bearer key──►  FastAPI API ──► PostgreSQL (jobs = durable queue, Alembic)
                                              │  ▲                 ▲
                                              ▼  │ signed URLs     │ claim / heartbeat / recover
                                     S3-compatible storage   Worker (embedded thread or `python -m app.worker`)
                                     (local disk in dev)        └─ registry → pipelines → adapters:
                                                                   FFmpeg · Whisper · Kokoro · Tesseract ·
                                                                   Pillow graphics/motion · AI provider (opt.)
```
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
$env:NEXT_PUBLIC_API_URL = "http://localhost:8000"     # macOS/Linux: export NEXT_PUBLIC_API_URL=...
npm run dev                                              # http://localhost:3000
```

### Docker (full stack, one command)
```powershell
docker compose up --build      # postgres, redis, backend (API), worker, frontend
# or build + start + wait + end-to-end check in one go:
.\scripts\docker_up.ps1
```
App: http://localhost:3000 · API docs: http://localhost:8000/docs. The backend image is multi-stage and runs as a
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
| Backend tests | 206/206 pass on SQLite, 206/206 on PostgreSQL 16; 87.4% line coverage | `scripts/test_report.py` |
| Conversion modes that work | **27/27** runnable local modes succeed end to end through the API | `scripts/bench_conversions.py` |
| Within 5 s (click → result, warm) | **25/27**; over: `text_to_audio/speak` 5.22 s, `text_to_video/slides` 6.42 s (local Kokoro TTS on CPU) | `scripts/bench_conversions.py` |
| API response (`POST /jobs`) | slowest 79.7 ms (work runs in the worker, never in the request) | `scripts/bench_conversions.py` |
| Result cache | identical request answered in ~0.012–0.032 s; up to **159.1×** faster | `scripts/bench_cache.py` |

Not run by the benchmark: 14 AI modes need a free provider key (`GEMINI_API_KEY` or Cloudflare; see below) and
5 are marked *coming soon* because they need a GPU video model that no free hosted API offers. Full table:
[`results/conversions.md`](results/conversions.md).

Result cache, fresh vs cached (median, fakeredis 2.41 TCP server (scripts/dev_redis.py) on the same laptop):

| Conversion | Fresh | Cached | Speed-up |
|---|---|---|---|
| Video → Audio (extract) | 0.151 s | 0.028 s | 5.4× |
| Image → Text (OCR) | 0.541 s | 0.032 s | 17.1× |
| Text → Image (poster) | 0.68 s | 0.012 s | 58.0× |
| Audio → Text (Whisper transcribe) | 4.847 s | 0.03 s | 159.1× |

## CI/CD
GitHub Actions ([`.github/workflows`](.github/workflows)):
- **CI** (every push and pull request): ruff + black + mypy → the full pytest suite on **SQLite and PostgreSQL 16**
  with coverage → frontend typecheck, lint (0 warnings) and production build → both Docker images built, and the
  backend container must start, pass `/health` and run as the non-root user.
- **Deploy (Render)**: runs only after CI succeeds on a push to `main`. It calls the Render deploy hook
  (GitHub secret `RENDER_DEPLOY_HOOK_URL`) and waits for `/health`. `render.yaml` turns Render's own auto-deploy off,
  so an untested commit never reaches production.

## Observability
- **Logs:** one JSON object per line in production (`LOG_FORMAT=json`, readable text in development). Every line carries
  a `request_id`; clients may send `X-Request-ID` (letters, digits, `-_.`, ≤ 64 chars) and get it back in the response.
- **Health:** `GET /health` → `{"status":"ok"}` (liveness, 503 if the database is down). `GET /health/ready` also
  checks Redis and lists the media engines and the app version.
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
- **Cloudflare Workers AI** (has a free daily allowance): `AI_PROVIDER=cloudflare`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` (Workers AI permission). Models: `@cf/black-forest-labs/flux-1-schnell` (images), `@cf/llava-hf/llava-1.5-7b-hf` (description).
- **Hugging Face Inference**: `AI_PROVIDER=huggingface`, `HF_API_TOKEN`. Models: `black-forest-labs/FLUX.1-schnell`, `Salesforce/blip-image-captioning-large`.

- **Google Gemini API** (free tier, AI Studio key): `GEMINI_API_KEY`. Used for image description and text-to-speech
  and tried *before* Cloudflare, so Cloudflare's small daily allowance is kept for image generation.

AI usage counts against your provider account. Outputs are marked `ai_generated` in their metadata.

### Speech engines
With `CLOUD_SPEECH=true` (default) **and** a provider configured, text-to-speech runs on Gemini TTS or Cloudflare
Deepgram Aura-2, and transcription on Cloudflare Whisper large-v3-turbo. **Local Kokoro / faster-whisper are always the
automatic fallback**, and they are the only engines used when no provider is configured.

### Accounts
Users create their own accounts on the website (`/login` → **Create account**). API:
`POST /api/v1/auth/signup`, `POST /api/v1/auth/login` (both return a bearer token), and `POST /api/v1/auth/logout`.
Every other `/api/v1` route requires `Authorization: Bearer <token>`.

Admin helpers:
```bash
cd backend
python -m app.cli list-users
python -m app.cli set-password --email owner@example.com   # give an existing account a password
python -m app.cli revoke --email someone@example.com       # sign a user out everywhere
```

## Deployment (all free tiers)

| Part | Service | Notes |
|---|---|---|
| Frontend | **Vercel Hobby** | Root directory `frontend`. `NEXT_PUBLIC_API_URL=https://mtk-backend.onrender.com` (applied at build time) |
| Backend | **Render Free** (Docker, Oregon) | [`render.yaml`](render.yaml), 512 MB RAM, sleeps after 15 min idle (~1 min cold start) |
| Database | **Neon Free** PostgreSQL 18 (Oregon, pooled) | Persistent; Alembic migrations run automatically at start-up |
| Files | Render local `/tmp/storage` | Temporary: cleared on restart or sleep. Old downloads return 410 Gone |

Backend environment (set in the Render dashboard; secrets never committed):
- **Secrets and URLs:** `DATABASE_URL` (Neon pooled URL), `SIGNING_SECRET` (random, at least 32 characters),
  `ALLOWED_ORIGINS` and `FRONTEND_URL` (the Vercel URL).
- **Mode:** `ENVIRONMENT=production`, `AUTH_MODE=access_key`, `EMBEDDED_WORKER=true`.
- **Storage:** `STORAGE_BACKEND=local`, `STORAGE_DIR=/tmp/storage`.
- **512 MB tuning:** `WHISPER_DEFAULT_MODEL=tiny`, `KEEP_MODELS_LOADED=false`,
  `FFMPEG_THREADS=2`, `WHISPER_CPU_THREADS=2`, `TTS_CPU_THREADS=2`.
- **AI:** `AI_PROVIDER=cloudflare` (declared in `render.yaml`) with `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`
  and optionally `GEMINI_API_KEY` set as dashboard secrets. Without them, AI modes report "needs configuration".
- **Speed on 0.1 CPU:** `FAST_MEDIA=true` (x264 ultrafast, smaller video frames).

Long media may exceed 512 MB on the free plan; the per-job memory watchdog then stops the job with a clear error
instead of letting the server crash. See [docs/archive/DEPLOYMENT_PROGRESS.md](docs/archive/DEPLOYMENT_PROGRESS.md) for the migration record.

## Licences
Project licence: [MIT](LICENSE). Third-party: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [docs/LICENSE_AUDIT.md](docs/LICENSE_AUDIT.md). Most engines and models are permissively licensed. Exception: `phonemizer`/`espeak-ng` (used by Kokoro) are GPL-3.0, which is fine for hosting, but don't publish Docker images without reviewing docs/LICENSE_AUDIT.md §4.1.
