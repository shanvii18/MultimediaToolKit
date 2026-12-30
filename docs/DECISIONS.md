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

---

## Phase 4: Observability and API consistency

### D19. JSON logs with a request ID in every line
- **What:** `python-json-logger` formats logs as JSON in production; a middleware puts the request ID (from the client's `X-Request-ID` if it is safe, else a new UUID) in a `ContextVar` that a log filter adds to every record.
- **Why:** with many concurrent requests, one ID lets you find every line of one request, and the user can quote the ID from an error message.
- **Trade-off:** JSON is harder to read by eye, so development keeps plain text (`LOG_FORMAT` overrides both).

### D20. Prometheus metrics labelled by route template, not URL
- **What:** `/metrics` exposes counters and histograms whose `route` label is the template (`/api/v1/jobs/{job_id}`), and whose job labels are the conversion id.
- **Why:** raw URLs contain ids, so every request would create a new time series (unbounded memory). Templates keep the series count fixed.
- **Trade-off:** you cannot see per-id latency in metrics; logs (with the request ID) cover that.

### D21. Worker exposes its own metrics port
- **What:** job counters, durations and peak memory are recorded in the worker process and served on `WORKER_METRICS_PORT`.
- **Why:** jobs run in the worker, not the API process; Prometheus counters live in process memory, so the API cannot report them.
- **Trade-off:** one more scrape target. With the embedded worker (free tier) everything is in the API's `/metrics`.

### D22. Liveness and readiness are separate
- **What:** `/health` stays exactly `{"status":"ok"}`; `/health/ready` adds Redis, engines and version.
- **Why:** Render, Docker and CI already depend on `/health`; changing it could restart healthy containers when an optional dependency (Redis) blips.
- **Trade-off:** two endpoints to know about; documented in the README.

### D23. One error envelope, keeping `detail`
- **What:** every error returns `{"detail", "error": {code, message, request_id}}`.
- **Why:** clients can switch on a stable `code` instead of parsing English text, and support can find the request by ID. `detail` stays so the existing frontend keeps working.
- **Trade-off:** a little duplication in the body.

### D24. Grafana dashboard generated from code
- **What:** `monitoring/build_dashboard.py` writes the dashboard JSON; Compose provisions Prometheus and Grafana under the `monitoring` profile.
- **Why:** hand-edited Grafana JSON is long and hard to review; the script keeps each panel to one readable line of PromQL.
- **Trade-off:** edits made in the Grafana UI must be copied back into the script.


---

## Phase 5: Result cache

### D25. Cache key = user + conversion + validated options + input SHA-256
- **What:** the key hashes the caller's id, the conversion, the options *after* validation (defaults filled in, sorted) and the SHA-256 already stored for each uploaded file.
- **Why:** content hashes make a re-upload of the same file hit the cache; hashing validated options means `{}` and the explicit defaults give the same key.
- **Trade-off:** the cache is per user, so two users converting the same file both pay once. Sharing across users would link one user's request to another user's files (privacy), so it is not done.

### D26. Redis stores a pointer to a job, not the output bytes
- **What:** Redis holds `key → job id` with a TTL (24 h default). A hit creates a new, already-succeeded job linked to the same output assets, after checking in the database that the source job succeeded and its files still exist.
- **Why:** outputs can be megabytes of video; storage already holds them, so Redis stays tiny. The database stays the source of truth, so a lost or stale Redis entry can never return a wrong or missing file.
- **Trade-off:** cached jobs share output files with the original; deleting that file removes it from both (same owner), and the next request is processed again.

### D27. Cache is optional and fails open
- **What:** `RESULT_CACHE=false` by default (Compose turns it on). Unreachable Redis → normal processing, with a 30 s back-off before reconnecting; `Cache-Control: no-cache` forces a fresh run.
- **Why:** the free-tier deployment has no Redis, and a cache outage must never stop conversions or add a connection timeout to every request.
- **Trade-off:** AI modes are cached like the others (saves free-tier quota); the result page says when a result was reused and offers **Run again**, which sends `no-cache` for a new variation.

---

## Performance: every module measured against a 5 s target

### D28. Kokoro's ONNX Runtime threads must not busy-wait
- **What:** the TTS session sets `session.intra_op.allow_spinning=0`.
- **Why:** profiling showed Whisper transcriptions ~2x slower once Kokoro had run in the same process (ONNX Runtime threads keep spinning after each run and steal the CPU from CTranslate2). With spinning off, transcription returned to its normal speed, and the slowest benchmark modes dropped (slides 9.2 s → 6.4 s, transcribe 5.2 s → 4.4 s).
- **Trade-off:** in theory a few ms more latency when TTS calls run back to back; not measurable in the benchmark.

### D29. Benchmarks measure processing, warm, through the real API
- **What:** `bench_conversions.py` sends `Cache-Control: no-cache` (so the result cache never flatters the numbers), reports run 1 (cold: model load) separately from the median of later runs (warm), and times click → result as the browser sees it.
- **Why:** an honest number for "how long does a user wait"; cache speed-up is measured separately in `bench_cache.py`.
- **Trade-off:** results depend on the machine; each results file records it. Tried and rejected: switching Kokoro to fp16/fp32 weights or fixing thread counts; interleaved runs showed no reliable gain on this CPU, so the smaller int8 model (less RAM on 512 MB servers) stays.

---

## Phase 6: Sign-in security

### D30. Short-lived JWT access token + opaque rotating refresh token
- **What:** a 15-minute HS256 JWT (`sub`, `sid`, `role`, `iat`, `exp`, `iss`, `typ`) for API calls, and a random 256-bit refresh token (SHA-256 stored) that is single-use: every `/refresh` spends it and issues a new one. Only HS256 is accepted on decode (no `alg: none`/algorithm confusion).
- **Why:** a leaked access token is useful for minutes, not 30 days (the old opaque session token's lifetime). Rotation means a stolen refresh token is detected the moment either party uses a spent one, and then the whole session (token family) is revoked.
- **Trade-off:** more moving parts than one long-lived token (refresh logic in the client, three new tables). Two tabs refreshing at the same instant would look like reuse, so a spent token used again within 10 s gets a plain 401 (`refresh_race`, the tab retries) instead of revoking the session; that 10 s window is the cost.

### D31. Not purely stateless: each request also checks the session row
- **What:** after verifying the JWT, the API loads the user and its `auth_sessions` row in one indexed query and rejects revoked or expired sessions. The `role` claim is informational; the database role is used.
- **Why:** sign-out, "sign out everywhere", admin force sign-out, password reset and role changes take effect immediately. The API already loaded the user from the database on every request, so the extra cost is a join, not a new round trip (measured `/me` median 16.7 ms through the proxy, `results/auth_flow.md`).
- **Trade-off:** gives up the "no database lookup" property of JWTs. That property matters when many services verify tokens; here one API does, and instant revocation matters more.

### D32. Refresh token in an httpOnly cookie, access token in memory, CSRF double-submit
- **What:** `mtk_refresh` is httpOnly, path `/api/v1/auth`, SameSite=Lax, Secure outside development. The access token lives only in a JavaScript variable (not localStorage). `/refresh` and cookie-only `/logout` require `X-CSRF-Token` = the readable `mtk_csrf` cookie.
- **Why:** XSS cannot read the long-lived credential; a page reload recovers the session via the cookie. Header-authenticated endpoints are not CSRF-able, so CSRF protection is only needed where the cookie is accepted.
- **Trade-off:** an XSS bug can still act as the user while the page is open (true of any browser session); short access-token lifetime and React's output escaping limit the damage.

### D33. Same-origin `/api` proxy instead of cross-site cookies
- **What:** Next.js rewrites `/api/*`, `/health`, `/docs`, `/openapi.json` to `API_PROXY_TARGET` (Vercel in production, the `backend` container in Compose). Uploads and downloads still go directly to `NEXT_PUBLIC_API_URL` when it is set.
- **Why:** Vercel (`*.vercel.app`) and Render (`*.onrender.com`) are different sites; a cross-site refresh cookie would need `SameSite=None` and is blocked by browsers that block third-party cookies. Through the proxy it is a first-party cookie and CORS is not involved.
- **Trade-off:** one extra hop for API calls. Large media skips the proxy so request-size and timeout limits of the hosting proxy never apply to uploads.

### D34. Password reset by email, no account enumeration
- **What:** `/password/forgot` always answers 202 with the same text; the token (256-bit, 30 min, single use, SHA-256 stored, older ones invalidated) is emailed from a background task after the response. A reset revokes every session. Rate limits: per IP and per email.
- **Why:** an attacker learns nothing about which emails have accounts (body and timing are the same), and a reset cleans out any session an attacker may hold.
- **Trade-off:** generic SMTP instead of a provider SDK: Mailpit locally (no email leaves the machine), any free relay (e.g. Brevo, no card) in production. Without SMTP configured the request is accepted but nothing is sent; development logs the link instead.

### D35. Two roles, enforced on the server, first admin via CLI
- **What:** `user` and `admin`; `require_admin` guards `/api/v1/admin/*`. The first admin is made with `python -m app.cli set-role`; admins cannot remove their own admin role.
- **Why:** no "first sign-up becomes admin" race on a public site, and no way to lock out the last admin by accident. The UI only hides controls; the API enforces access (a forged `role: admin` claim gets 403, tested).
- **Trade-off:** no fine-grained permissions; two roles cover what this app needs.

---

## Phase 7: S3 storage

### D36. One boto3 backend for every S3 API; endpoint from the environment
- **What:** `S3StorageBackend` takes `S3_ENDPOINT_URL`, so LocalStack, moto, Backblaze B2, Cloudflare R2, MinIO and AWS S3 are configuration, not code. Path-style addressing, SigV4, 3 s connect timeout.
- **Why:** development and CI need no AWS account (zero cost) and production can use a free tier without a credit card (B2). The same code path is tested in-process with moto.
- **Trade-off:** provider-specific features (R2 public buckets, S3 Object Lambda) are not used. Cloudflare R2 needs a payment method on file to enable, so it is documented but not the default.

### D37. Check the bucket at start-up; local fallback only in development
- **What:** start-up runs `HEAD bucket` (and creates it only when `S3_CREATE_BUCKET=true` in development). If it fails: development with `STORAGE_FALLBACK_LOCAL=true` → local disk with a warning; otherwise the API still starts, logs the error, and `/health/ready` answers 503 with `storage.ok=false` while `/health` stays 200.
- **Why:** a broken storage config is visible immediately instead of at the first upload. Liveness stays green because restarting the container would not fix a remote bucket (no restart loop); readiness takes it out of the load balancer.
- **Trade-off:** in production there is deliberately no silent fallback: files written to an ephemeral disk would be lost on the next restart, which is worse than a clear 503.

### D38. Downloads: presigned GET, forced attachment, 15-minute expiry
- **What:** the API authorises the download (signed app URL or owner token), then redirects to a presigned S3 URL with `response-content-type`, `response-content-disposition: attachment` and `ExpiresIn=S3_PRESIGN_TTL_SECONDS`.
- **Why:** bytes go straight from the bucket to the browser (no API bandwidth or memory), and a leaked link stops working after minutes. Forcing attachment with the server-derived type replaces the `nosniff`/CSP headers the API sets on local downloads, which a bucket does not send.
- **Trade-off:** uploads still pass through the API (it validates type and size and hashes the file for the result cache); presigned direct uploads are future work.

---

## Phase 8: Event-driven thumbnails, Terraform

### D39. S3 event → SQS → Lambda, not "API calls Lambda"
- **What:** the bucket sends `ObjectCreated` (prefix `media/`) to an SQS queue; the Lambda consumes it in batches of up to 10 with `ReportBatchItemFailures`; after 3 failed receives a message moves to a dead-letter queue.
- **Why:** the upload request does not wait for or even know about thumbnails (decoupled, no added latency). The queue absorbs bursts, retries failures, and keeps poison messages (a corrupt image) out of the way in the DLQ for inspection. Partial-batch responses mean one bad image does not re-run the nine good ones.
- **Trade-off:** eventual consistency: the thumbnail appears ~0.5 s later (measured), so the API answers 404 until then and the client polls. At-least-once delivery means a thumbnail may be made twice; writing to a fixed key makes that idempotent.

### D40. One handler file for Lambda and for a local consumer
- **What:** `app/services/thumbnails.py` depends only on the standard library, boto3 and Pillow. Lambda runs `lambda_handler`; `python -m app.worker.thumbnails` long-polls SQS and calls `handle_event` with the identical event shape, deleting only the successful messages.
- **Why:** moto (no Docker) cannot run Lambda code, and a small single server may not want Lambda at all. Both paths are the same code, so the tests and the CI pipeline exercise what Lambda would run.
- **Trade-off:** Pillow must be bundled for Linux in the Lambda zip (`build_thumbnail_lambda.py` downloads the manylinux wheel), 7 MB.

### D41. Terraform targets LocalStack/moto by default; least privilege; no secrets in state
- **What:** `localstack = true` by default switches the AWS provider to the emulator endpoint. The Lambda role may only read `media/*`, write `thumbnails/*` and consume its queue; the queue only accepts messages from this bucket (`aws:SourceArn`). The app gets an IAM policy, but no access keys are created by Terraform.
- **Why:** zero cost and no accidental AWS spend; access keys in state would put secrets in a file. CI applies the configuration to moto on every push, so it is checked, not just formatted.
- **Trade-off:** emulators differ from AWS in details (moto accepts some invalid configurations); the docs say "tested on LocalStack/moto", never "deployed to AWS".

---

## Phase 9: Images and Azure

### D42. GHCR, tags from git, provenance, scan that reports
- **What:** `release.yml` runs on `v*.*.*` tags: semver + short-SHA tags, OCI labels, a build-provenance attestation per image, a Trivy scan uploaded as SARIF.
- **Why:** GHCR is free for public repositories and uses the workflow's own token (no registry secret). Provenance lets anyone verify an image came from this repository's CI (`gh attestation verify`).
- **Trade-off:** Trivy reports instead of blocking: unfixable base-image CVEs would otherwise block every release. They are visible in the Security tab, and fixes come from rebuilding on a newer base.

### D43. Publishing the backend image means distributing GPL code
- **What:** the image includes `/licenses/NOTICE` (GPL components, written source offer), every Python package's licence file and `python-packages.txt` with exact versions. The release workflow checks these exist before scanning.
- **Why:** `docs/LICENSE_AUDIT.md` §4.1: hosting needed nothing, but distributing phonemizer/espeak-ng (GPL-3.0) in an image requires licence texts and access to corresponding source. The app's own code is MIT (GPL-compatible) and public, which covers the strict "combined work" reading too.
- **Trade-off:** a few hundred KB of licence files in the image. Replacing the GPL phonemiser would remove the obligation but would change the TTS stack; not worth it for a portfolio project.

### D44. Azure Container Apps via Bicep, opt-in tracing, nothing deployed
- **What:** Bicep (no Terraform state to secure) for Log Analytics (daily cap), workspace-based Application Insights and a scale-to-zero Container App with startup/liveness/readiness probes and secret references. OIDC login in a manual workflow that skips when not configured. Tracing via `azure-monitor-opentelemetry` only in the `-azure` image and only with a connection string; the FastAPI app is instrumented explicitly.
- **Why:** shows a second cloud with real cost guards, without adding a paid dependency (Azure for Students needs no card) or making the default image heavier.
- **Trade-off:** it cannot be called "deployed" until someone runs it with their subscription; CI compiles the Bicep, and the telemetry tests only cover the off and package-missing paths.


---

## Phase 10: Load test

### D45. Locust, real work, click-to-result as a custom metric
- **What:** Locust users sign up, upload once, and loop over three CPU-light conversions with `Cache-Control: no-cache`. The time from submit to the job finishing is reported as a custom `JOB` request type next to the HTTP requests. `loadtest/summarise.py` turns Locust's CSV into `results/load_test.{json,md}` and refuses to write when wall-clock time is far above the requested duration (a laptop that went to sleep produced a 2.7-hour "request" once).
- **Why:** Locust is Python (same language as the backend, free, MIT) and scriptable enough for multi-step flows (sign up → upload → submit → poll). Measuring only HTTP latency would hide queueing, which is what users actually feel.
- **Trade-off:** one laptop runs both the load generator and the server, so absolute numbers are pessimistic. It shows the shape (API stays fast, jobs queue behind one worker) rather than a capacity figure for a real server.

---

## Phase 11: Browser end-to-end tests

### D46. Playwright against the real stack, with an in-repo SMTP sink
- **What:** Playwright starts three servers: the FastAPI app (fresh SQLite per run, embedded worker), the production Next.js build (so the `/api` proxy and the httpOnly refresh cookie behave as deployed) and `e2e/smtp-sink.mjs`, about 70 lines of Node that accepts SMTP and exposes the inbox over HTTP. The tests read the password-reset link from it.
- **Why:** mocks would miss what usually breaks: the proxy, cookies, CSRF header, the worker finishing a job, the email link. Mailpit would need Docker, which neither this laptop nor every CI runner has running; the sink needs nothing but Node.
- **Trade-off:** slower than component tests (about 50 s) and only Chromium. Coverage is reported as pages opened plus V8 byte coverage of the app's own page bundles, not source-mapped line coverage. It is an honest signal of what the browser actually ran, but not comparable to the backend's line coverage.

---

## Phase 12: Kubernetes

### D47. kind + kustomize, stateless pods, one script for laptop and CI
- **What:** plain manifests with kustomize (no Helm): API, worker and frontend Deployments with HPAs, PostgreSQL as a StatefulSet, moto as in-cluster S3, the restricted Pod Security Standard on the namespace. `scripts/kind_up.ps1` does cluster, images, metrics-server, the CoreDNS rewrite, secrets, apply, wait and smoke test. CI runs it with `pwsh`.
- **Why:** kind is free and identical on a laptop and a CI runner. Kustomize ships with kubectl and keeps the YAML readable, and a chart would be indirection for a single environment. S3 storage makes replicas interchangeable, which is the precondition for autoscaling; local disk would need ReadWriteMany volumes that kind does not provide.
- **Trade-off:** moto loses files on restart (fine for a demo, stated in the docs). The `s3.localtest.me` trick depends on public DNS for the browser side. The worker HPA scales on CPU, while queue depth would be the better signal (KEDA could read it), at the cost of another component.

### D48. PostgreSQL advisory lock around start-up migrations
- **What:** `upgrade_database()` takes `pg_advisory_xact_lock` before running Alembic; SQLite skips it.
- **Why:** several pods (API replicas + workers) start together and each migrates at start-up; without a cross-process lock, two `alembic upgrade` runs can race on the same DDL. The lock makes them take turns, and the later ones find nothing to do.
- **Trade-off:** start-up of the other pods waits for the first one's migration. A separate migration Job is the alternative, but it adds ordering between Jobs and Deployments that the lock gives for free.

---

## Scaling experiment

### D49. Measure horizontal scaling with the same load and only the worker count changing
- **What:** `loadtest/scaling.py` scales the Compose `worker` service to 1, 2, 3 and 4 replicas, waits for an empty queue before each run, runs the same Locust load (30 users, 2 min) and writes `results/scaling.{json,md}`. The worker service lost its fixed `container_name` so it can be scaled, and Prometheus finds every replica by DNS.
- **Why:** "it scales" is a claim; a throughput-vs-workers table is evidence, and it costs nothing on a laptop. The first attempt showed why the guard matters: sign-ups reset during the ramp-up, users silently dropped out, and runs had 14–24 live users instead of 30. The locustfile now retries sign-up (every attempt still counted) and the script rejects a run unless all users signed up.
- **Trade-off:** one machine runs the workers, API, database and load generator, so scaling flattens at 4 workers (3.4×) from shared CPU rather than from the design. Each configuration ran once; repeating runs and reporting the spread would be stronger. The capacity table extrapolates per-worker throughput and is labelled as such.

### D50. Fixes found by running the kind deployment end to end on a laptop
- **What:** the Kubernetes CI job had been failing. Running `scripts/kind_up.ps1` locally found five real problems: (1) the CoreDNS rewrite for `s3.localtest.me` was unanchored, so search-domain lookups (`s3.localtest.me.default.svc.cluster.local`) got answers under a different name, which resolvers reject; it is now anchored on the full name. (2) moto read the `s3` in `s3.localtest.me` as a virtual-host bucket name, fixed with `MOTO_S3_CUSTOM_ENDPOINTS`. (3) moto 5.0.x ignored `response-content-disposition`, so presigned downloads were not forced to download; pinned 5.2.6. (4) HPAs scaled out on start-up CPU spikes and left pods unschedulable; a 90 s scale-up stabilisation window fixes it. (5) The script itself broke on Windows PowerShell 5.1 (native stderr treated as fatal, JSON arguments losing their quotes); it now checks exit codes and passes the patch through a file.
- **Why:** a manifest that only passes `kubectl apply` proves little. The smoke test through the cluster (sign up, upload, convert, download) is what exposed (1)–(3), each of which would also have broken a real deployment that used the same names.
- **Trade-off:** moto keeps buckets in memory, so restarting the S3 pod loses the bucket until the `create-bucket` Job runs again. That is acceptable for a demo stand-in and stated in `infra/k8s/README.md`; real S3/R2 does not have the problem.

## Launch readiness

### D51. The deploy waits for its own commit, and the browser tests run against the live site
- **What:** `/health/ready` reports `commit` (from `RENDER_GIT_COMMIT`, or `GIT_COMMIT` elsewhere). The deploy workflow waits until that equals the commit it deployed, for up to 20 minutes; if the platform exposes no commit it falls back to `/health` and says so in a warning. `npm run e2e:live` runs the Playwright suite (minus the password-reset mail test) against the deployed site.
- **Why:** the first CI-gated deploy passed its health check after 61 s, exactly the workflow's initial sleep plus one probe: Render keeps the previous version serving while it builds, so `/health` was answering from the old code. A check that cannot fail does not gate anything. The live browser run covers what local tests cannot: the Vercel proxy, `Secure` cookies over HTTPS, Neon, and Render's cold start.
- **Trade-off:** the commit SHA is public in `/health/ready` (the repository is public anyway). Each live run creates five test accounts and uses half of the per-IP hourly sign-up limit.


### D52. Replace the two Cloudflare models that were retired on 2026-11-20
- **What:** AI restyle moved from DreamShaper 8 LCM (JSON `image` + `strength`) to FLUX.2 [klein] 4B, which edits from a reference image sent as multipart form data (`prompt` + `input_image_0`). The Cloudflare caption fallback moved from LLaVA 1.5 to Moondream 3.1 (`task: caption`, image as a data URI). Both model ids stay configurable, and the older request shapes are still sent when an older model is configured.
- **Why:** a live run of every mode returned HTTP 410 "Model has been deprecated" for Animation/Video → Image *AI restyle*, and for *AI-narrated* Image → Video whenever Gemini (the primary describer) did not answer. Unit tests mocked the provider, so they kept passing; only calling the real service found it.
- **Trade-off:** FLUX.2 has no strength parameter, so the UI's strength slider is translated into the instruction ("keep the composition" … "loose inspiration"), which is softer than a numeric control. Provider models will keep changing; a scheduled live check of the AI modes would catch the next retirement before users do.

### D53. Every job has a hard time limit, and a queued job says how many jobs are ahead
- **What:** the isolated-job watchdog stops a job after `JOB_MAX_SECONDS` (default 300) and marks it `TIMEOUT`. `GET /jobs/{id}` returns `jobs_ahead` while the job is queued; the convert page shows "Waiting in line: N conversions ahead of yours" and an elapsed-time counter, then "Took X s".
- **Why:** the free server runs one job at a time. A job that hung (a stalled provider call, a stuck encoder) had no upper bound, so everything queued behind it waited indefinitely, which users saw as "infinite waiting". Even without a hang, a queued job looked identical to a frozen one.
- **Trade-off:** a legitimately long job (a long video on 0.1 CPU) is now stopped at 5 minutes; the message tells the user to try a shorter file or a non-AI mode. `jobs_ahead` costs one `COUNT` per poll of a queued job.

### D54. Make the 0.1-CPU server faster by doing less work, not by adding hardware
- **What:** (1) FAST_MEDIA renders video at 480p / 15 fps (was 75% / 20 fps); clips of 640 px or less (animations) keep their size. (2) The waves/bars visualiser is laid over the background with a YUV `overlay` instead of a per-pixel RGB `screen` blend, and the waveform animation is rendered straight to GIF/WebP in one FFmpeg run instead of MP4 first. (3) GIFs share one palette built from a few sample frames instead of a palette per frame. (4) OCR runs Tesseract once per image (`image_to_data`, text rebuilt from it) instead of twice, and skips frames that look the same as one already read. (5) The three AI frame descriptions of an animation are requested in parallel; video frames are sampled in ONE FFmpeg pass (keyframes only, or evenly spaced with non-reference frames skipped) instead of one seeking process per frame (12 frames of a 1080p clip: 15.6 s → 1.55 s on one thread; the live best-frame job had taken 95 s). (6) The result cache falls back to the jobs table when there is no Redis and is on by default in production, so repeating an identical request is answered instantly. (7) The convert page selects the fast on-server mode by default; hosted-AI modes are one click away (Text → Image keeps AI first).
- **Why:** Render Free has 0.1 CPU, so one CPU-second costs about ten seconds of waiting. Profiling locally (cProfile plus `ffmpeg -benchmark`) showed where the time went: GIF palette building was ~70% of a pulse animation, the second Tesseract pass ~half of every OCR job, and the RGB blend about half of the visualiser's CPU. Measured locally: GIF encoding ~7x faster and half the size, visualiser ~2x less CPU.
- **Trade-off:** 480p is below HD (fine for previews and social posts; a larger server can turn FAST_MEDIA off). Shared-palette GIFs without dithering can band on smooth gradients. Hosted-AI modes still depend on provider latency and quotas, so they cannot promise a fixed time.

### D55. A plain, owned visual identity: IBM Plex and "Ocean + Mint" instead of a Stripe-style template
- **What:** the UI font is IBM Plex Sans (IBM Plex Mono for technical labels), loaded through `next/font` instead of a Google Fonts CSS import plus Inter. The orange/coral/pink gradient brand became flat colours: blue for actions (`blue-500/600`), mint for highlights and success (`emerald-200…400`), with amber kept for warnings and rose for errors. The unused hero, animated ribbon and waveform components, and their gradient classes, animations and "Stripe" theme tokens, were deleted. The home banner copy says what the product does instead of marketing phrases.
- **Why:** the design read as AI-generated: the most common AI-default fonts, a copied "Stripe-inspired" gradient (colour tokens were literally named `stripe-orange`), gradient text, floating ribbons and glass blur. The owner chose the palette from four options built on their favourite colours (blue and light green). While checking the light theme, a substring selector (`[class*="bg-orange-5"] .text-white`) turned out to match the page wrapper's `selection:bg-orange-500`, which kept every white heading white on a white page; it now matches exact class names.
- **Trade-off:** flat colours are less eye-catching in a screenshot than a gradient. Light mode is still a set of overrides on a dark-first stylesheet rather than proper design tokens; moving the components to semantic colour names would be the cleaner long-term fix.

### D56. A landing page built from the product itself, top navigation, and a display typeface
- **What:** `/` is now a landing page; the old dashboard moved to `/dashboard` (linked in the nav once signed in). The left sidebar became a sticky top navigation bar with a mobile menu and a footer. Headings use Syne (display), body text Instrument Sans, labels IBM Plex Mono. The hero's headline cycles through real examples ("Turn your *video* into *a GIF*") and drives `FormatNetwork`, an SVG of the five formats with all twenty directed conversions as curves: the current example's edge lights up, dots travel along every edge to show direction, and hovering or clicking a format or edge opens that conversion. Below: a marquee of conversions, a clickable 5×5 from/to grid, three steps, and four measured numbers (each from `results/`).
- **Why:** the owner found the UI generic. A dashboard sidebar with feature cards is the default shape of generated admin apps; a picture of the product's actual structure (any of five formats into any other) is specific to this project and doubles as navigation. Motion is CSS and SMIL only (no animation library), and the global `prefers-reduced-motion` rule stops it.
- **Trade-off:** the landing page shows static copy before the API answers, so it does not reflect live availability (the convert pages do). The stats are hard-coded and must be updated when the measurements are re-run.

### D57. "Crimson Core": a dark, technical identity chosen from live prototypes
- **What:** the whole UI moved to crimson (`crimson-500` #FF1F3D) on near-black (#030303). Tailwind's blue-tinted `slate` scale is remapped to neutral greys in `tailwind.config.ts`, so every existing surface and border became true black/grey without touching each page; corner radii are cut to 1–6 px. Type is Chakra Petch (UI and upper-case headings) with JetBrains Mono for data and labels. The landing hero is a canvas particle network that reacts to the cursor (`NeuralCanvas`), a pulsing core with rotating rings whose five hexagons are the formats (`CoreHero`), a headline that "decrypts" between real examples and lights the matching source → target beam, HUD read-outs, scanlines, and a scrolling job log. Emerald (success), amber (warning) and rose (error) keep their meaning.
- **Why:** after D55/D56 the owner still found the site generic and rejected three rounds of static palette and font boards (warm palettes, eight "vibes", eight technical styles). An animated, self-contained HTML prototype with a colour switch (crimson / toxic / molten) settled it in one look: crimson. Prototyping in a throwaway HTML page was much cheaper than iterating inside the app.
- **Trade-off:** crimson brand and rose errors are close in hue, so errors rely on their icon and wording as well as colour. The canvas costs about 1 ms per frame; it pauses when off screen and draws a single still frame under `prefers-reduced-motion`. HUD figures are hard-coded from `results/` and must be updated when re-measured.

### D58. Fast first load on a server that sleeps: keep it awake reliably, and never make a page wait for static data
- **What:** (1) `app/core/keepalive.py`: a daemon thread pings the service's own public URL (`RENDER_EXTERNAL_URL`, or `KEEPALIVE_URL`) `/health` every 10 minutes during `KEEPALIVE_HOURS_UTC` (default 02-19 UTC = 07:30-00:30 IST). The GitHub Actions cron stays as the morning wake-up. (2) The conversion catalogue (formats, modes, parameters, about 44 KB, 6 KB compressed) ships with the frontend as `src/data/conversions.snapshot.json`; `/convert` and `/convert/[id]` render from the last live copy saved in the browser, else that snapshot, and swap in the live engine status when the API answers, keeping the user's chosen mode and typed values. A backend test fails CI if the snapshot's shape drifts from the registry; `npm run snapshot:conversions` refreshes it.
- **Why:** Render Free stops the service after 15 idle minutes, and a cold start (container boot, about 3 s of Python imports on a laptop, roughly ten times that on 0.1 CPU, plus the migration check) made the first page wait 25-60 s. The cron meant to prevent this was not doing its job: GitHub ran only 2-4 of about 100 scheduled pings a day (10-12 Dec 2026), and none at all by 06:56 UTC on 13 Dec, so the API slept most of the day. A request to its own public URL passes through Render's proxy and counts as traffic. Separately, the convert pages fetched a catalogue that only changes on deploy before showing anything, so a sleeping API blocked the whole page. Measured with the API unreachable: both pages now show their content in about 0.6-0.7 s (before: a spinner for up to ~50 s of retries, then an error).
- **Trade-off:** about 17 h a day of uptime is roughly 530 instance-hours a month: inside Render's 750 free hours only if no other free service shares the workspace (lower the window otherwise). The first visit after 00:30 IST still waits for a cold start; jobs, uploads and sign-in still need the API. A snapshot can show an engine as available that the live server has since lost for a second or two, until the live status replaces it. The cleaner fix is a paid instance that never sleeps.

### D59. Guests try the site without an account; every visit is counted anonymously
- **What:** a guest is a normal `User` row with role `guest`, a reserved `guest-<id>@guest.invalid` address and no password, signed in with the existing JWT + refresh-cookie sessions (`POST /api/v1/auth/guest`). The server enforces the allowance in `app/services/guests.py`: 3 conversions in total per guest, 10 guest conversions per IP per rolling 24 h (stored as a keyed hash on the job, never the raw IP), files up to 10 MB, audio up to 60 s, no video tools and no hosted-AI modes. Refusals carry a stable `error.reason` (`guest_limit`, `guest_video`, `guest_ai`, `guest_file_too_large`, `guest_media_too_long`) that the frontend turns into an in-page sign-up dialog, so the visitor's text, file and settings stay. Signing up from a guest session turns the same row into a full account; signing in moves the guest's jobs and files to that account. An hourly worker task deletes guest files older than 24 h and wipes the text of their jobs, keeping only status and times. Separately, each browser gets a random anonymous id in `localStorage`; `POST /api/v1/visits` counts it once per browser session in a `visitors` table (first/last seen, visits, keyed IP hash, linked account), ignoring bots by user agent. `/admin/stats` reports unique visitors (all time, 30 days, 24 h), people who converted and guest accounts.
- **Why:** first-time visitors left at the sign-up wall before seeing anything work. Making the guest an ordinary owner means the existing ownership checks already keep guests apart; nothing in the job queue or the converters changed. The owner wants an honest usage number for the résumé, so visits are counted from the first page view, without personal data.
- **Trade-off:** visitor counts are unique browsers, not people (two devices count twice; clearing storage counts again), and counting starts with this release. The per-IP cap trusts the first `X-Forwarded-For` address set by the Vercel proxy. Text-to-speech and speech-to-text run on the hosted AI provider when it is configured, so they count as AI modes and need an account. Guest account rows are never deleted (they hold no personal data), so the users table grows with visitors.

### D60. Plain language for first-time visitors; the Modules catalogue is gone
- **What:** the public pages now speak to a non-technical visitor. Popular tasks come first, there's a search box, and buttons say "Start converting" and "See all tools". Technical figures moved to a "How it's built" section. Each conversion page has a "Try with a sample" button using small files generated by `scripts/make_samples.py` (owned by the project), a video player for video results, the main options with the rest under "More options", and the size limit shown and checked before upload. Modes that can't run are hidden, and badges read "Fast" and "AI". The old Modules catalogue (from the original slide-deck plan) is deleted and `/modules` and `/modules/*` redirect permanently to `/convert`. The Studio is a simple "plan a video" page, and Library and History show a sign-in message when nobody is signed in. Link previews use Open Graph and Twitter tags with a 1200×630 image rendered from `frontend/scripts/og.html`.
- **Why:** visitors saw "Coming soon" modules next to a Convert page where all 20 conversions worked, plus internal words (Module #, Phase, isolation, watchdog), which made a working product look unfinished.
- **Trade-off:** the popular list includes video tools and text-to-speech, which need an account (D59). Guests see a sign-up note on those instead of a result. The preview image is a static file, so it has to be regenerated by hand if the wording changes.

### D61. Lecture to Notes reads public YouTube lectures through Gemini, part by part, and saves every part
- **What:** `/study` takes a public YouTube link (or an uploaded recording) and makes:
  - a revision sheet and long notes (with KaTeX formulas and every symbol explained);
  - Mermaid diagrams, and 2-, 5- and 10-mark questions with answers;
  - a doubt chat. Every point carries a timestamp that moves the embedded player.

  How the pieces work:
  - **YouTube lectures:** Gemini `generateContent` gets the public URL as `file_data` with `video_metadata` clip offsets. It reads one 15-minute part per request at 1 frame every 5 s and low media resolution, so slides stay readable at about a quarter of the tokens. Nothing is downloaded and no transcript is scraped.
  - **Uploaded recordings:** the existing transcription in 10-minute pieces (cloud Whisper first, local Whisper as fallback), then text-only notes.
  - **Saving progress:** each part is saved in `lecture_sections` the moment it is read, so a retry after a quota error or a crash continues from there.
  - **Revision sheet and questions:** one text-only request.
  - **Diagrams:** the model returns a small JSON graph, and the server writes the Mermaid with its own node ids and quoted, cleaned labels, so the syntax cannot break. An invalid graph gets one repair request, then becomes a bulleted list. The browser also runs `mermaid.parse` before drawing.
  - **Doubts:** answered from the saved transcript and notes. BM25 picks the best passages, and only those go to Gemini. An answer counts as "from the lecture" only when it cites an excerpt that was actually sent; otherwise it is labelled "Outside this lecture".
  - **Cache:** results are keyed by video id, language and prompt version, so the same lecture is never made twice. Uploads are never shared.
  - **Limits** (`ai_usage`, per Pacific day like Google's reset): 7 h of video a day for the site, 60 minutes of new lectures per user, 20 doubts.
  - **Pre-checks:** with the optional free `YOUTUBE_API_KEY`, the length and privacy are checked before any Gemini call. Without it, YouTube oEmbed catches private and removed videos, and the length is learned while reading.
- **Why:**
  - **Quota:** the free tier allows 8 h of YouTube video a day for the whole key. Reading each lecture once, saving every part and caching the result keeps most visits from using any quota.
  - **Reliability:** building Mermaid on the server and checking every timestamp against the video length means a broken diagram or a made-up timestamp is never shown.
  - **Safety:** lecture text goes in as data with JSON-only output, so the model never follows instructions inside a lecture.
- **Trade-off:**
  - **Preview feature:** YouTube input is in preview on the Gemini API and the docs now also show a newer Interactions API, so the request shape may change. It sits behind one adapter (`app/services/lectures/ai.py`), and the tests use a fake provider.
  - **Without the YouTube key:** unlisted videos are only caught when Gemini refuses them. Notes for a video longer than 60 minutes cover the first hour, and the page says so.
  - **Timestamps:** accuracy is whatever Gemini gives; `scripts/eval_lectures.py` measures it on five lectures you choose.
  - **PDF:** "Download PDF" uses the browser's print-to-PDF with an A5 layout (sharp, searchable text), not a generated file.
  - **Who can use it:** guests can't make notes, because it uses hosted AI (D59).

### D62. Lecture video timestamps are asked for as "MM:SS" text
- **Found by:** the first real Gemini run (Gate Smashers, "Binary Search", 10:33). Asked for whole seconds, Gemini glued minutes and seconds together: the closing line at 10:25 came back as `1025`, past the video's 633 s, so most timestamps would have been dropped or misplaced.
- **Decision:** the video prompt now asks for `"MM:SS"` (or `"H:MM:SS"`) strings, and `clean._t` converts clock text to seconds; plain numbers still work. The prompt also asks for a topic every 1-3 minutes, all text in the chosen language, and counts partly covered doubts as "in the lecture". `LECTURE_PROMPT_VERSION` is now `v2`, so old cached notes are not reused.
- **Result of the rerun:** 4 Hinglish topics at 0:00, 0:52, 1:59 and 6:17, a valid flowchart, 12 exam questions, and every timestamp inside the video. Tests cover the clock parsing.

### D63. Short notes get a mind map, flowcharts and memory tricks; detailed notes place diagrams by topic
- **Asked for:** two kinds of notes: short notes full of visuals (flowcharts, diagrams, a mind map) and detailed notes with everything.
- **Decision:** the one revision-sheet call now also returns a `mind_map` (main idea, 3-7 branches, short children), 1-3 lecture-wide `flowcharts` and 2-5 `memory_tricks`. No extra Gemini calls, so no extra quota. Tabs are now Short notes, Detailed notes, Questions, Ask a doubt.
- **Mind map in plain HTML, not Mermaid:** it cannot fail to draw, wraps to one column on phones and prints. If the model gives none (or for notes saved earlier), it is built from the topics.
- **Flowcharts:** pastel node colours, rounded steps, pills for start/end and diamonds for questions; comparison signs (`>`, `<=`, `!=`) become look-alike symbols instead of being stripped, so "item > A[mid]" keeps its meaning. At most 6 per lecture, repeats dropped, two repair attempts at most.
- **Detailed notes:** each flowchart sits under the topic it belongs to (by timestamp). The PDF shows the mind map and diagrams once, in the short notes.
- **Memory tricks** are labelled as memory aids; the prompt forbids adding facts.
- Prompt version `v3`; the notes language is now stated first in each prompt (one run had come back in English).

### D64. Radial mind map, Study mode on the home page, and sign-in that waits for a sleeping server
- **Mind map** is now radial, like revision-guide mind maps: the main idea in a circle, numbered sub-topic cards on both sides, joined by curved coloured SVG lines measured from the real card positions. The layout follows the map's own width (radial from 600 px, otherwise one column with a trunk), so it works beside the video, on phones and in print.
- **Home page** has a Study mode section (feature list, 3-step flow, and the real mind-map component with an example from a real run) and a "New" link in the hero. The home page and the top bar stay dark in light mode (`.always-dark`), which also fixes headings that were dark-on-dark there.
- **Sign-in on a cold server:** sign-in and sign-up first wake the server with a retried `GET /health` (about 50 s of retries) and then send the one POST with a 60 s limit. The login page starts waking the server when it opens and shows "Waking up the server…". Before, a cold start gave "The server took too long to answer".
- **Study page:** clicking "Make my notes" right after a page load waits for the account to load instead of showing the sign-up box to a signed-in user.
- Footer line about counting anonymous visits removed at the owner's request; visitor counting itself is unchanged.

### D65. Editorial type outside the hero: Instrument Serif headings, Geist text, Geist Mono labels
- The owner felt the all-caps angular face with monospace body text looked machine-made. Of five previews (poster, modern studio, editorial, art school, wide tech) the owner chose **editorial**: Instrument Serif for headings (sentence case, highlighted words in italics), Geist for text and UI, Geist Mono for small labels and data. Body paragraphs are no longer monospace.
- **The home-page hero and the top bar are unchanged** at the owner's request: they keep Chakra Petch and JetBrains Mono through the `.hero-classic` scope, with every animation untouched.
- All fonts ship with the app (latin subset, SIL OFL 1.1, licence files in `frontend/src/app/fonts`); the hero fonts are not preloaded.
- The convert-catalogue snapshot (D58) had its "→" arrows stored with broken encoding ("â†'"), visible while the server woke up; it was regenerated from the live API.
