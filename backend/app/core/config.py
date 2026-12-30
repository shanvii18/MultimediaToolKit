import logging
import os
import secrets

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

AUTH_MODE_ACCESS_KEY = "access_key"
AUTH_MODE_DEV_OPEN = "dev_open"


class Settings(BaseSettings):
    PROJECT_NAME: str = "MultimediaToolKit API"
    # Shown in /, /health/ready and the OpenAPI docs. CI/CD sets it to the git commit (GIT_SHA build arg).
    APP_VERSION: str = "1.1.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    PORT: int = 8000
    HOST: str = "0.0.0.0"

    # CORS configuration (comma-separated origins, or "*").
    # Auth uses a bearer header, not cookies, so credentials are never allowed cross-origin.
    ALLOWED_ORIGINS: str = "*"
    # Optional regex for extra origins, e.g. Vercel preview deployments:
    #   ^https://multimedia-toolkit(-[a-z0-9-]+)?\.vercel\.app$
    ALLOWED_ORIGIN_REGEX: str = ""

    # Database configuration (PostgreSQL; SQLite only for local development)
    DATABASE_URL: str = "sqlite:///./multimediatoolkit.db"
    # Development only: fall back to local SQLite if PostgreSQL is unreachable.
    # Never honoured outside ENVIRONMENT=development (silent fallback = silent data loss).
    ALLOW_SQLITE_FALLBACK: bool = True

    # Redis configuration (optional; not required by the job queue)
    REDIS_URL: str = "redis://localhost:6379/0"

    # File storage root directory
    STORAGE_DIR: str = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "storage"
    )
    MAX_UPLOAD_SIZE_BYTES: int = 100 * 1024 * 1024  # 100 MB default cap

    # ---- Access control (invite-only access keys) ----
    # "access_key": every request needs a valid personal access key.
    # "dev_open":   keyless requests act as a single local developer user (development only).
    # Unset -> "dev_open" when ENVIRONMENT=development, otherwise "access_key".
    AUTH_MODE: str | None = None
    # Secret for signing short-lived download URLs. Required outside development.
    SIGNING_SECRET: str = ""
    DOWNLOAD_URL_TTL_SECONDS: int = 3600
    # Public sign-up / sign-in abuse limits (per client IP / per email, in-memory)
    SIGNUP_RATE_LIMIT_PER_HOUR: int = 10
    LOGIN_RATE_LIMIT_PER_15_MIN: int = 10
    # Public site URL: invite links (CLI) and password-reset links in emails.
    FRONTEND_URL: str = "http://localhost:3000"

    # ---- Sign-in sessions (Phase 6) ----
    # Short-lived JWT access token (HS256) sent as a Bearer header; kept only in browser memory.
    # Signed with JWT_SECRET, or SIGNING_SECRET when JWT_SECRET is empty.
    JWT_SECRET: str = ""
    ACCESS_TOKEN_TTL_SECONDS: int = 900  # 15 min
    # Long-lived refresh token in an httpOnly cookie; rotated on every use (one-time tokens).
    REFRESH_TOKEN_TTL_DAYS: int = 30
    # Two browser tabs refreshing at the same moment both present the same token; a reuse within this
    # window is answered with 401 (the tab retries with the new cookie) instead of being treated as theft.
    REFRESH_REUSE_GRACE_SECONDS: int = 10
    # Cookie flags. COOKIE_SECURE unset -> Secure everywhere except ENVIRONMENT=development (plain http).
    COOKIE_SECURE: bool | None = None
    COOKIE_SAMESITE: str = "lax"  # lax | strict | none (none needs Secure)
    # Password reset by email
    PASSWORD_RESET_TTL_MINUTES: int = 30
    PASSWORD_RESET_RATE_LIMIT_PER_HOUR: int = 5
    # Outgoing email (generic SMTP: Mailpit in development, e.g. Brevo's free SMTP relay in production).
    # Empty SMTP_HOST -> emails are not sent; in development the reset link is logged instead.
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_STARTTLS: bool = True
    SMTP_FROM: str = "MultimediaToolKit <no-reply@localhost>"

    # ---- Guests (try without an account; see app/services/guests.py, D59) ----
    GUEST_MAX_CONVERSIONS: int = 3  # in total per guest account; then sign-up is required
    GUEST_IP_DAILY_LIMIT: int = 10  # guest conversions per IP per rolling 24 h (cookie clearing, shared Wi-Fi)
    GUEST_MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024
    GUEST_MAX_MEDIA_SECONDS: int = 60
    GUEST_RETENTION_HOURS: int = 24  # guest files and jobs are deleted after this; the account row is kept
    GUEST_ACCOUNTS_PER_IP_PER_HOUR: int = 20

    # ---- Keep-alive (free hosting sleeps after 15 idle minutes; see app/core/keepalive.py, D58) ----
    # Ping this public base URL's /health from inside the app. Empty = use RENDER_EXTERNAL_URL (set by
    # Render itself); both empty (local dev, tests, Docker) = off.
    KEEPALIVE_URL: str = ""
    KEEPALIVE_INTERVAL_SECONDS: int = 600
    # UTC hours "START-END" when pings are sent (END exclusive). 2-19 = 07:30-00:30 IST: about 17 h a day,
    # roughly 530 h a month, inside Render's 750 free instance-hours. Empty = all day.
    KEEPALIVE_HOURS_UTC: str = "2-19"

    # ---- Job processing ----
    # Run the job worker loop inside the API process (single-service deployments such as Render Free).
    EMBEDDED_WORKER: bool = True
    WORKER_POLL_INTERVAL_SECONDS: float = 2.0
    WORKER_HEARTBEAT_SECONDS: int = 15
    # A running job whose heartbeat is older than this is considered abandoned.
    JOB_STALE_AFTER_SECONDS: int = 180
    JOB_MAX_ATTEMPTS: int = 2
    # Run each job in a child process with a memory watchdog (recommended on small servers).
    JOB_ISOLATION: bool = False
    # Watchdog limit for one job's process tree (MB, 0 = off). Render Free has 512 MB in total.
    JOB_MEMORY_LIMIT_MB: int = 400
    # On Linux containers the watchdog instead watches the container's real working set (cgroup memory,
    # the number the platform's OOM killer uses) and stops the job when it gets within this margin of
    # the container limit. Summed process RSS double-counts shared libraries and stopped jobs that fit.
    JOB_CONTAINER_MARGIN_MB: int = 40
    JOB_START_METHOD: str = "spawn"
    # Hard wall-clock limit for one isolated job (0 = off). A job that hangs (a stalled provider call,
    # a stuck encoder) is stopped and marked TIMEOUT, so it can never block the queue behind it.
    JOB_MAX_SECONDS: int = 300
    # Small servers (Render Free = 0.1 CPU, where 1 CPU-second takes ~10 s): x264 ultrafast, videos at 75%
    # size / 20 fps, fast PNG compression. Output stays sharp enough for the web; jobs finish several x faster.
    FAST_MEDIA: bool = False  # "fork" on Linux shares loaded libraries (saves ~80 MB/job)
    JOB_CONTAINER_LIMIT_MB: int = 0  # 0 = read the limit from the cgroup (memory.max)

    # ---- FFmpeg ----
    FFMPEG_TIMEOUT_SECONDS: int = 600
    # 0 = FFmpeg decides (one thread per visible core). Small servers (Render Free, 512 MB):
    # 1-2 keeps encoder/filter memory low, because containers often "see" many host cores.
    FFMPEG_THREADS: int = 0

    # ---- Storage backend ----
    # "local": files under STORAGE_DIR (development / tests).
    # "s3": any S3-compatible bucket (Backblaze B2, Cloudflare R2, MinIO, AWS S3...).
    STORAGE_BACKEND: str = "local"
    S3_BUCKET: str = ""
    S3_ENDPOINT_URL: str = ""  # e.g. https://s3.us-west-004.backblazeb2.com
    S3_REGION: str = "auto"
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    S3_KEY_PREFIX: str = "mtk/"
    S3_PRESIGN_TTL_SECONDS: int = 900
    # Create the bucket at start-up when it does not exist (LocalStack / moto in development only;
    # real buckets are created by Terraform or by hand).
    S3_CREATE_BUCKET: bool = False
    # Development only: if the S3 endpoint is unreachable at start-up, use local disk instead of failing
    # every upload (like ALLOW_SQLITE_FALLBACK). Ignored outside ENVIRONMENT=development.
    STORAGE_FALLBACK_LOCAL: bool = False
    # Phase 8: S3 ObjectCreated -> SQS -> thumbnail Lambda (or `python -m app.worker.thumbnails`).
    # Only the consumer needs the queue URL; the API just looks for thumbnails/<name>.jpg in the bucket.
    THUMBNAIL_QUEUE_URL: str = ""
    THUMBNAIL_PREFIX: str = "thumbnails/"

    # Optional: Azure Application Insights tracing (app/core/telemetry.py, Azure Container Apps deployment)
    APPLICATIONINSIGHTS_CONNECTION_STRING: str = ""
    OTEL_SERVICE_NAME: str = "mtk-backend"
    # Scratch space for jobs (downloaded inputs, intermediates). Cleaned after each job.
    WORK_DIR: str = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "work")

    # ---- CPU AI engines ----
    # Model weights/caches. Point this at a large drive (e.g. D:/MultimediaToolKit/models).
    MODEL_CACHE_DIR: str = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "models"
    )
    # Download missing models on first use. Set false on servers that must stay offline.
    AUTO_DOWNLOAD_MODELS: bool = True
    WHISPER_DEFAULT_MODEL: str = "base"  # tiny | base | small
    WHISPER_COMPUTE_TYPE: str = "int8"
    WHISPER_CPU_THREADS: int = 0  # 0 = library default
    KOKORO_MODEL_FILE: str = "kokoro-v1.0.int8.onnx"
    KOKORO_VOICES_FILE: str = "voices-v1.0.bin"
    KOKORO_RELEASE_URL: str = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
    TTS_CPU_THREADS: int = 0  # 0 = ONNX Runtime default; 1-2 on 512 MB servers
    TESSERACT_CMD: str = ""  # auto-detected when empty
    # false = release Whisper/Kokoro from RAM after every job (slower next job, lower idle memory)
    KEEP_MODELS_LOADED: bool = True
    OCR_TIMEOUT_SECONDS: int = 120

    # ---- Optional hosted AI provider (image generation + image description) ----
    # "none" (default): AI modes report "needs configuration"; CPU modes still work.
    # "cloudflare": Cloudflare Workers AI (free daily allowance; needs account id + API token).
    # "huggingface": Hugging Face Inference (needs an access token).
    AI_PROVIDER: str = "none"
    AI_TIMEOUT_SECONDS: int = 120
    # One retry after this pause when Gemini answers 429/5xx (its free tier limits requests per minute).
    AI_RETRY_PAUSE_SECONDS: float = 3.0
    CLOUDFLARE_ACCOUNT_ID: str = ""
    CLOUDFLARE_API_TOKEN: str = ""
    CLOUDFLARE_IMAGE_MODEL: str = "@cf/black-forest-labs/flux-1-schnell"
    # LLaVA 1.5 was deprecated by Cloudflare on 2026-11-20 (HTTP 410); Moondream 3.1 captions images.
    CLOUDFLARE_CAPTION_MODEL: str = "@cf/moondream/moondream3.1-9B-A2B"
    # Reference-image editing. DreamShaper 8 LCM (the earlier img2img model) was deprecated by Cloudflare on
    # 2026-11-20 (HTTP 410); FLUX.2 [klein] 4B edits from a multipart reference image instead.
    CLOUDFLARE_IMG2IMG_MODEL: str = "@cf/black-forest-labs/flux-2-klein-4b"
    # Speech on Cloudflare's GPUs when AI_PROVIDER=cloudflare (Render Free has 0.1 CPU: local Kokoro takes
    # ~25 s for one sentence). Local Kokoro / faster-whisper remain the automatic fallback.
    CLOUD_SPEECH: bool = True
    # Google AI Studio (Gemini API) free tier: image description + text-to-speech. Tried before
    # Cloudflare so Cloudflare's small daily allowance is left for image generation. Image generation
    # ("Nano Banana") has no free quota on this API (429 on the first request), so it is not used.
    GEMINI_API_KEY: str = ""
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta/models"
    GEMINI_VISION_MODEL: str = "gemini-flash-lite-latest"
    GEMINI_TTS_MODEL: str = "gemini-3.8-flash-tts"
    CLOUDFLARE_TTS_MODEL: str = "@cf/deepgram/aura-2-en"
    CLOUDFLARE_TTS_FALLBACK_MODEL: str = "@cf/myshell-ai/melotts"  # deprecated by Cloudflare on 2026-11-20
    CLOUDFLARE_ASR_MODEL: str = "@cf/openai/whisper-large-v3-turbo"
    CLOUD_ASR_MAX_BYTES: int = 20_000_000

    # ---- Lecture to Notes (/study, D61) ----
    # The Gemini API reads public YouTube lectures by URL (no download, no transcript scraping).
    # Free tier: 8 hours of YouTube video a day for the whole API key, so usage is counted per day.
    GEMINI_LECTURE_MODEL: str = "gemini-flash-lite-latest"
    LECTURE_PROMPT_VERSION: str = "v3"
    LECTURE_MAX_SECONDS: int = 3600  # version 1: lectures up to 60 minutes
    LECTURE_SECTION_SECONDS: int = 900  # long lectures are read in 15-minute sections, then combined
    LECTURE_VIDEO_FPS: float = 0.2  # one frame every 5 s: slides are still readable, ~4x fewer tokens
    LECTURE_PROJECT_DAILY_SECONDS: int = 7 * 3600  # keep 1 h of the 8 h free allowance spare
    LECTURE_USER_DAILY_SECONDS: int = 3600  # new lecture video per user per day (cached ones are free)
    LECTURE_DOUBTS_PER_DAY: int = 20
    LECTURE_JOB_MAX_SECONDS: int = 1500  # a lecture job reads several sections; each one is saved
    LECTURE_UPLOAD_MAX_BYTES: int = 300 * 1024 * 1024
    YOUTUBE_API_KEY: str = ""  # optional (free): exact length and privacy before any Gemini call
    LECTURE_SAMPLE_ID: str = ""  # a finished lecture shown at /study without an account
    LECTURE_FAKE_AI: bool = False  # browser tests only: scripted answers; ignored outside development
    # After a provider failure (5xx / 429 / network) AI modes show "temporarily unavailable" this long.
    AI_FAILURE_COOLDOWN_SECONDS: int = 180
    HF_API_TOKEN: str = ""
    HF_INFERENCE_BASE_URL: str = "https://router.huggingface.co/hf-inference/models"
    HF_IMAGE_MODEL: str = "black-forest-labs/FLUX.1-schnell"
    HF_CAPTION_MODEL: str = "Salesforce/blip-image-captioning-large"

    # ---- Observability ----
    LOG_FORMAT: str = ""  # "json" | "text"; empty = json outside development, text in development
    LOG_LEVEL: str = "INFO"
    # When set, GET /metrics requires "Authorization: Bearer <METRICS_TOKEN>" (keep metrics private in production).
    METRICS_TOKEN: str = ""
    # Standalone worker (python -m app.worker): serve its own Prometheus metrics on this port (0 = off).
    WORKER_METRICS_PORT: int = 0

    # ---- Optional Redis wake-up queue (the database remains the source of truth) ----
    QUEUE_NOTIFY_REDIS: bool = False
    # Result cache: an identical request (same user, conversion, options and input file contents) reuses the
    # earlier result instantly. Looked up in Redis (REDIS_URL) when deployed, otherwise in the jobs table
    # (jobs.cache_key), so single-service hosts without Redis get it too. Unset = on in production only.
    RESULT_CACHE: bool | None = None
    RESULT_CACHE_TTL_SECONDS: int = 86400

    # ---- Input limits (protect a small CPU server) ----
    MAX_TEXT_CHARS: int = 5000
    MAX_VIDEO_SCENES: int = 10  # text-to-video scenes (one per sentence); 6 on 512 MB servers
    MAX_TRANSCRIBE_SECONDS: int = 1800  # 30 minutes of audio/video
    MAX_IMAGE_PIXELS: int = 40_000_000

    # Whitelist of supported media and document extensions
    ALLOWED_EXTENSIONS: set = {
        # Video
        ".mp4",
        ".mov",
        ".avi",
        ".mkv",
        ".webm",
        ".flv",
        ".wmv",
        ".m4v",
        # Audio
        ".mp3",
        ".wav",
        ".aac",
        ".flac",
        ".ogg",
        ".m4a",
        ".wma",
        # Images
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".svg",
        ".bmp",
        ".gif",
        # Documents & Captions
        ".pdf",
        ".docx",
        ".txt",
        ".json",
        ".srt",
        ".vtt",
    }

    @property
    def is_development(self) -> bool:
        return self.ENVIRONMENT.strip().lower() == "development"

    @property
    def result_cache_enabled(self) -> bool:
        enabled = (
            self.RESULT_CACHE if self.RESULT_CACHE is not None else self.ENVIRONMENT.strip().lower() == "production"
        )
        return enabled and self.RESULT_CACHE_TTL_SECONDS > 0

    @property
    def effective_log_format(self) -> str:
        fmt = self.LOG_FORMAT.strip().lower()
        if fmt in ("json", "text"):
            return fmt
        return "text" if self.is_development else "json"

    @property
    def effective_auth_mode(self) -> str:
        if self.AUTH_MODE:
            return self.AUTH_MODE.strip().lower()
        return AUTH_MODE_DEV_OPEN if self.is_development else AUTH_MODE_ACCESS_KEY

    @property
    def cookie_secure(self) -> bool:
        return (not self.is_development) if self.COOKIE_SECURE is None else self.COOKIE_SECURE

    @property
    def jwt_secret(self) -> str:
        return self.JWT_SECRET or self.SIGNING_SECRET

    @property
    def cors_origins(self) -> list[str]:
        if self.ALLOWED_ORIGINS.strip() == "*":
            return ["*"]
        return [origin.strip() for origin in self.ALLOWED_ORIGINS.split(",") if origin.strip()]

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", case_sensitive=True, extra="ignore")


def validate_settings(s: Settings) -> list[str]:
    """Return a list of fatal configuration errors (empty list = OK)."""
    errors: list[str] = []
    mode = s.effective_auth_mode
    if mode not in (AUTH_MODE_ACCESS_KEY, AUTH_MODE_DEV_OPEN):
        errors.append(f"AUTH_MODE must be '{AUTH_MODE_ACCESS_KEY}' or '{AUTH_MODE_DEV_OPEN}', got '{mode}'.")
    if not s.is_development:
        if mode == AUTH_MODE_DEV_OPEN:
            errors.append("AUTH_MODE=dev_open is only allowed when ENVIRONMENT=development.")
        if not s.SIGNING_SECRET or len(s.SIGNING_SECRET) < 32:
            errors.append("SIGNING_SECRET (at least 32 characters) is required outside development.")
        if s.JWT_SECRET and len(s.JWT_SECRET) < 32:
            errors.append("JWT_SECRET must be at least 32 characters (or leave it empty to use SIGNING_SECRET).")
    samesite = s.COOKIE_SAMESITE.strip().lower()
    if samesite not in ("lax", "strict", "none"):
        errors.append(f"COOKIE_SAMESITE must be lax, strict or none, got '{s.COOKIE_SAMESITE}'.")
    elif samesite == "none" and not s.cookie_secure:
        errors.append("COOKIE_SAMESITE=none requires Secure cookies (COOKIE_SECURE=true, served over https).")
    if s.ACCESS_TOKEN_TTL_SECONDS < 60 or s.REFRESH_TOKEN_TTL_DAYS < 1:
        errors.append("ACCESS_TOKEN_TTL_SECONDS must be >= 60 and REFRESH_TOKEN_TTL_DAYS >= 1.")
    backend = s.STORAGE_BACKEND.strip().lower()
    if backend not in ("local", "s3"):
        errors.append(f"STORAGE_BACKEND must be 'local' or 's3', got '{s.STORAGE_BACKEND}'.")
    if backend == "s3":
        missing = [n for n in ("S3_BUCKET", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY") if not getattr(s, n)]
        if missing:
            errors.append(f"STORAGE_BACKEND=s3 requires: {', '.join(missing)}.")
    return errors


# Directories that are wiped on restart on most hosts (only compared against, never written to).
EPHEMERAL_DIRS = ("/tmp", "/var/tmp")  # noqa: S108


def storage_warnings(s: Settings) -> list[str]:
    warnings: list[str] = []
    raw = s.STORAGE_DIR.replace("\\", "/")
    is_local = s.STORAGE_BACKEND.strip().lower() == "local"
    if is_local and not s.is_development and raw.startswith(EPHEMERAL_DIRS):
        warnings.append(
            f"STORAGE_DIR={s.STORAGE_DIR} is ephemeral: uploaded and generated files are lost on every "
            "restart/redeploy. Downloads of lost files return 410 Gone. Set STORAGE_BACKEND=s3 for durable files (see README)."
        )
    return warnings


settings = Settings()

# Empty values (e.g. "STORAGE_DIR=" copied from .env.example) mean "use the default".
for _name in (
    "STORAGE_DIR",
    "WORK_DIR",
    "MODEL_CACHE_DIR",
    "WHISPER_DEFAULT_MODEL",
    "AI_PROVIDER",
    "STORAGE_BACKEND",
    "ENVIRONMENT",
):
    if not str(getattr(settings, _name) or "").strip():
        setattr(settings, _name, Settings.model_fields[_name].default)

_errors = validate_settings(settings)
if _errors:
    raise RuntimeError("Invalid configuration:\n  - " + "\n  - ".join(_errors))

if not settings.SIGNING_SECRET:
    # Development only (validated above): per-process secret; signed URLs expire on restart.
    settings.SIGNING_SECRET = secrets.token_hex(32)

for _w in storage_warnings(settings):
    logger.warning(_w)

os.makedirs(settings.STORAGE_DIR, exist_ok=True)
os.makedirs(settings.WORK_DIR, exist_ok=True)

# Keep every model/cache download (Hugging Face hub, etc.) inside MODEL_CACHE_DIR,
# never in the user's home directory on the system drive.
os.environ.setdefault("HF_HOME", os.path.join(settings.MODEL_CACHE_DIR, "hf"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
