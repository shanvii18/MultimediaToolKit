"""Load test: three light conversions under concurrent users (Locust).

Each simulated user signs up once, uploads its inputs once, then loops:
  - submit one of three light conversions (video -> audio extract, image -> text OCR, text -> image poster) with
    ``Cache-Control: no-cache`` so every job is really processed (the result cache would otherwise answer),
  - poll the job every 0.5 s until it finishes; the click -> result time is reported as ``JOB <conversion>``,
  - read the job list and the conversion catalogue (typical page loads).

    locust -f loadtest/locustfile.py --host http://localhost:8000 --headless -u 10 -r 2 -t 2m --csv results/load

Run `python loadtest/summarise.py` afterwards to turn the CSV into results/load_test.{json,md}.
The API under test needs a high sign-up limit (SIGNUP_RATE_LIMIT_PER_HOUR) because every user signs up.
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path

from locust import HttpUser, between, events, task

DEMO = Path(__file__).resolve().parent.parent / "demo-files"
POLL_SECONDS = 0.5
JOB_TIMEOUT = 180


class ConverterUser(HttpUser):
    wait_time = between(1, 3)  # think time between actions

    def on_start(self) -> None:
        email = f"load-{uuid.uuid4().hex[:12]}@example.com"
        # Retry: a burst of sign-ups can see a reset connection, and a user that never signs up would silently
        # lower the load for the whole run. Every attempt is still reported (a failure stays in the stats).
        for attempt in range(5):
            try:
                res = self.client.post(
                    "/api/v1/auth/signup", json={"email": email, "password": "load-test-pass-55"}, name="auth: signup"
                )
                res.raise_for_status()
                break
            except Exception:
                if attempt == 4:
                    raise
                time.sleep(1 + attempt)
        self.client.headers["Authorization"] = f"Bearer {res.json()['access_token']}"
        self.inputs = {}
        for key, filename, ctype in (("video", "talk.mp4", "video/mp4"), ("image", "sign.png", "image/png")):
            with open(DEMO / filename, "rb") as fh:
                up = self.client.post("/api/v1/media", files={"file": (filename, fh, ctype)}, name="media: upload")
            up.raise_for_status()
            self.inputs[key] = up.json()["id"]

    def _convert(self, label: str, tool: str, inputs: list[str], params: dict) -> None:
        started = time.perf_counter()
        res = self.client.post(
            "/api/v1/jobs",
            json={"tool": tool, "input_asset_ids": inputs, "params_json": params},
            headers={"Cache-Control": "no-cache", "Idempotency-Key": uuid.uuid4().hex},
            name="jobs: submit",
        )
        if res.status_code != 200:
            return
        job = res.json()
        deadline = time.monotonic() + JOB_TIMEOUT
        while job["status"] not in ("succeeded", "failed", "cancelled") and time.monotonic() < deadline:
            time.sleep(POLL_SECONDS)
            poll = self.client.get(f"/api/v1/jobs/{job['id']}", name="jobs: poll")
            if poll.status_code == 200:
                job = poll.json()
        elapsed_ms = (time.perf_counter() - started) * 1000
        ok = job["status"] == "succeeded"
        events.request.fire(
            request_type="JOB",
            name=label,
            response_time=elapsed_ms,
            response_length=0,
            exception=None if ok else RuntimeError(f"job {job['status']}: {job.get('error_code')}"),
            context={},
        )

    @task(3)
    def extract_audio(self) -> None:
        self._convert("video_to_audio/extract", "video_to_audio", [self.inputs["video"]], {"mode": "extract"})

    @task(3)
    def ocr(self) -> None:
        self._convert("image_to_text/ocr", "image_to_text", [self.inputs["image"]], {"mode": "ocr"})

    @task(3)
    def poster(self) -> None:
        text = f"Load test {uuid.uuid4().hex[:6]}"
        self._convert("text_to_image/poster", "text_to_image", [], {"mode": "poster", "text": text})

    @task(2)
    def browse(self) -> None:
        self.client.get("/api/v1/jobs", name="jobs: list")
        self.client.get("/api/v1/conversions", name="conversions: catalogue")
