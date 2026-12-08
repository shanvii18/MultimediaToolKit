# syntax=docker/dockerfile:1
# MultimediaToolKit backend (FastAPI API + job worker share this image).
#
# Stage 1 "builder": install Python dependencies into a virtualenv.
# Stage 2 "runtime": slim image with only the venv, FFmpeg, Tesseract and the app code.
#   - no compilers, pip caches or dev/test tools in the final image
#   - runs as an unprivileged user (uid 10001)

ARG PYTHON_VERSION=3.11

# ---------------------------------------------------------------- builder
FROM python:${PYTHON_VERSION}-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Only requirements first, so this layer is cached until dependencies change.
COPY requirements.txt requirements-azure.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt
# Optional Application Insights tracing (the "-azure" image variant).
ARG INSTALL_AZURE=0
RUN if [ "$INSTALL_AZURE" = "1" ]; then pip install -r requirements-azure.txt; fi

# Licence texts of every installed Python package, plus their exact versions (GPL source offer: see NOTICE).
RUN mkdir -p /opt/licenses/python     && pip list --format=freeze > /opt/licenses/python-packages.txt     && for d in /opt/venv/lib/python*/site-packages/*.dist-info; do          name=$(basename "$d" .dist-info);          for f in "$d"/LICENSE* "$d"/LICENCE* "$d"/COPYING* "$d"/licenses/*; do            [ -f "$f" ] && mkdir -p "/opt/licenses/python/$name" && cp "$f" "/opt/licenses/python/$name/";          done;        done; true

# ---------------------------------------------------------------- runtime
FROM python:${PYTHON_VERSION}-slim AS runtime

LABEL org.opencontainers.image.title="mtk-backend" \
      org.opencontainers.image.description="MultimediaToolKit API and job worker (FastAPI, FFmpeg, Whisper, Kokoro, Tesseract)" \
      org.opencontainers.image.licenses="MIT AND GPL-3.0-or-later" \
      org.opencontainers.image.source="https://github.com/shanvii18/MultimediaToolKit"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    MODEL_CACHE_DIR=/app/models \
    STORAGE_DIR=/app/storage \
    WORK_DIR=/tmp/mtk-work \
    MALLOC_ARENA_MAX=2

# System engines: FFmpeg (media) and Tesseract + English data (OCR). No compilers.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /opt/licenses /licenses
COPY NOTICE /licenses/NOTICE
COPY --chown=app:app . .

# /app itself must be writable too: the development default database is SQLite at /app/multimediatoolkit.db.
RUN mkdir -p /app/models /app/storage /tmp/mtk-work \
    && chown app:app /app \
    && chown -R app:app /app/models /app/storage /tmp/mtk-work

# Optionally bake the CPU models (~330 MB) into the image so cold starts never download them:
#   docker build --build-arg PRELOAD_MODELS=1 ...
ARG PRELOAD_MODELS=0
USER app
RUN if [ "$PRELOAD_MODELS" = "1" ]; then python -m app.cli download-models; fi

EXPOSE 8000

# Liveness probe without curl: the standard library is enough.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/health', timeout=4)" || exit 1

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
