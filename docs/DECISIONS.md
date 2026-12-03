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
