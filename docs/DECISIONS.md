# Design decisions

Each entry: **what** we chose, **why**, and the **trade-off**. Newest phases at the bottom.

---

## Existing architecture (before the upgrade)

### D1. The database *is* the job queue
- **What:** jobs are rows in PostgreSQL. A worker claims one with `SELECT … FOR UPDATE SKIP LOCKED`, then holds a lease (`job_leases`) that it refreshes with heartbeats.
- **Why:** one source of truth. A job survives restarts, deploys and free-tier sleep. Jobs whose worker vanished are re-queued (up to `JOB_MAX_ATTEMPTS`) and then failed with `WORKER_LOST`, so they can never stay "running" forever.
- **Trade-off:** polling the DB costs a few queries per second and is slower than a broker at very high volume. Redis is used only as an optional "wake up now" signal.

### D2. Process isolation for each job
- **What:** with `JOB_ISOLATION=true`, every conversion runs in a child process, not inside the API process.
- **Why:** on a 512 MB server, one heavy FFmpeg/Whisper job used to push the *API* over the limit, and the platform killed the whole service. Now only the child dies, the API keeps answering, and the job is marked failed with a clear message.
- **Trade-off:** spawning a process costs ~1 s and re-imports libraries. `JOB_START_METHOD=fork` on Linux shares already-loaded libraries and saves ~80 MB per job.

### D3. cgroup memory watchdog (not summed RSS)
- **What:** inside a Linux container the watchdog reads the container's real working set (`memory.current − inactive_file`, cgroup v1/v2) and stops the job when it gets within `JOB_CONTAINER_MARGIN_MB` of the limit.
- **Why:** this is the number the platform's OOM killer uses. Adding up process RSS double-counts shared libraries and stopped jobs that would have fit.
- **Trade-off:** Linux only. On Windows/macOS it falls back to process-tree RSS with `JOB_MEMORY_LIMIT_MB`.

### D4. Idempotency keys on job creation
- **What:** `POST /api/v1/jobs` accepts an `Idempotency-Key` header. There is a unique index on `(user_id, idempotency_key)`.
- **Why:** on a flaky mobile network the first response can be lost and the browser retries. Without the key, every retry would start a duplicate (expensive) conversion. With it, the retry returns the first job.
- **Trade-off:** clients must generate and keep a key per submission. If two retries race, the loser catches the `IntegrityError` and returns the winner's job.

### D5. Cloud speech first, local models as fallback
- **What:** with a provider configured, TTS runs on Gemini or Cloudflare Aura-2 and speech-to-text on Cloudflare Whisper large-v3-turbo. Local Kokoro and faster-whisper run only when the cloud call fails or no provider is set.
- **Why:** Render Free has 0.1 CPU, where local Kokoro took ~25 s for one sentence. A GPU API answers in about a second and uses no server RAM.
- **Trade-off:** depends on free-tier quotas and sends user text/audio to a third party. After a provider error, `AI_FAILURE_COOLDOWN_SECONDS` stops us retrying a failing API on every job.

### D6. Opaque session tokens, stored hashed
- **What:** sign-in returns a random 256-bit token. Only its SHA-256 hash is stored. Passwords use scrypt (memory-hard, standard library).
- **Why:** a database leak does not reveal usable tokens or cheap-to-crack passwords. Revoking a token is a single row update.
- **Trade-off:** every request does one DB lookup. (Phase 6 revisits this with short-lived JWTs plus rotating refresh tokens.)

---

## Phase 0: cleanup

### D7. Delete dead code, keep the storyboard engine
- **What:** removed 12 frontend components that nothing imported, the legacy `worker/` stub and two empty packages. Moved 6 planning documents to `docs/archive/`.
- **Why:** reviewers read repositories quickly, and dead code makes them doubt the live code. `idea_to_storyboard` *looks* legacy but is used by the `/workspace` page and by about 10 queue tests as the fast, deterministic job, so it stays.
- **Trade-off:** none at runtime. The history keeps everything that was removed.

### D8. MIT licence
- **What:** added an MIT `LICENSE`.
- **Why:** without a licence, public code is "all rights reserved", which is odd for a portfolio project. MIT is compatible with every dependency (docs/LICENSE_AUDIT.md §1).
- **Trade-off:** anyone may reuse the code with attribution.

---

## Phase 1: code quality

### D9. ruff + black + mypy, strict where it matters most
- **What:** ruff (lint, import order, security checks), black (formatting) and mypy. mypy is *strict* (every function fully typed) for `core/`, `services/`, `api/` and `worker/`, and checks the typed parts everywhere else.
- **Why:** the strict folders hold auth, the queue and persistence, where a wrong type is a security or data bug. A single command (`ruff check`, `black --check`, `mypy`) gives CI a clear pass/fail.
- **Trade-off:** annotations take time to write, and image/numpy objects from lazily imported libraries are typed through `TYPE_CHECKING` imports, which needs `from __future__ import annotations` in those files.

### D10. SQLAlchemy 2.0 typed models (`Mapped[...]`)
- **What:** models moved from `Column(...)` to `Mapped[str] = mapped_column(...)`. Same tables, columns and indexes, so no migration was needed.
- **Why:** with the old style, mypy saw every attribute as a `Column` object, so comparing a column with a string type-checked fine even when wrong. Typed columns let mypy catch mixing up `str | None` and `str`. Example: it forced an explicit `None` check when a job row disappears while being marked failed.
- **Trade-off:** a big but mechanical diff. Nullability now comes from the type (`str | None`), so it must match the migrations. The full test suite, which includes the migration tests, confirms it does.

### D11. Exception chaining (`raise … from err`)
- **What:** every error translated inside an `except` block now chains the original (24 places).
- **Why:** logs then show *both* the user-facing error and the real cause (for example the Pillow decode error behind "could not be read as an image"). Without chaining, Python reports it as "another exception happened while handling", which hides the cause.
- **Trade-off:** none at runtime. API responses still show only the friendly message.

### D12. Dev tools out of the runtime image
- **What:** `requirements.txt` = runtime only. `requirements-dev.txt` = pytest, moto, ruff, black, mypy.
- **Why:** smaller, safer production images, with fewer packages that could carry vulnerabilities.
- **Trade-off:** developers and CI must install `requirements-dev.txt`.

---

## Phase 2: Docker

### D13. Multi-stage backend image, non-root, no compilers
- **What:** stage 1 installs Python packages into `/opt/venv`; stage 2 copies only that venv plus FFmpeg and Tesseract onto `python:3.11-slim` and runs as user `app` (uid 10001), with a `HEALTHCHECK`.
- **Why:** smaller image and smaller attack surface. Nothing in the final image can compile code, and a container break-out does not start as root. `psycopg2-binary` ships wheels, so `gcc` was never needed.
- **Trade-off:** dependency changes rebuild the venv stage. The requirements-only layer keeps that cache hit rate high.

### D14. `NEXT_PUBLIC_API_URL` is a build argument
- **What:** the frontend Dockerfile takes the API URL as `ARG`, and compose passes it under `build.args`.
- **Why:** Next.js inlines `NEXT_PUBLIC_*` into the browser bundle at build time. The old compose file set it as a runtime env var, which Next.js ignores. It only worked because the code's fallback happened to be `http://localhost:8000`.
- **Trade-off:** a different API URL needs a rebuild of the frontend image (normal for static bundles).

### D15. One command, ordered start-up
- **What:** `docker compose up --build` starts postgres → redis → backend (which runs migrations) → worker + frontend, each waiting for the previous one's healthcheck. Redis wake-ups are on (`QUEUE_NOTIFY_REDIS=true`), and model weights live in a named volume shared by API and worker.
- **Why:** previously Redis ran but was never used, and the worker could start before migrations finished.
- **Trade-off:** first start downloads models (~330 MB) into the volume; later starts reuse it.

---

## Phase 3: CI/CD

### D16. Test on SQLite *and* PostgreSQL
- **What:** the CI test job is a matrix: the same 188 tests run against a throw-away SQLite file and against a PostgreSQL 16 service container (`TEST_DATABASE_URL`).
- **Why:** production runs PostgreSQL (Neon) and developers run SQLite. The job queue uses `FOR UPDATE SKIP LOCKED`, which only PostgreSQL really executes, so testing only SQLite would leave the production path untested.
- **Trade-off:** two test jobs per push (they run in parallel). Model weights are cached between runs so each job does not download ~330 MB.

### D17. Deploy only after green CI, through a deploy hook
- **What:** Render's auto-deploy is off. A `workflow_run` workflow fires only when CI concluded `success` for a *push* to `main`, then calls Render's deploy hook (stored as a GitHub secret) and waits for `/health`.
- **Why:** before, every push to `main` deployed even if it broke tests. Now the pipeline is test → build → deploy.
- **Trade-off:** deploys start a few minutes later (after CI). Without the secret, the workflow skips with a warning instead of failing, so forks stay green.

### D18. LF line endings enforced by `.gitattributes`
- **What:** `* text=auto eol=lf`, CRLF only for `.ps1`.
- **Why:** this repo is edited on Windows (git turns LF into CRLF on checkout). A CRLF Dockerfile or shell script can break Linux builds and containers.
- **Trade-off:** none for developers. Editors handle LF fine.
