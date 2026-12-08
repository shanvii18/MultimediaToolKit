# Load test (Locust)

`locust -f loadtest/locustfile.py --headless -u 10 -t 2m` then `python loadtest/summarise.py`, on 2026-12-06T12:08:43+00:00 (Windows 10, Intel64 Family 6 Model 154 Stepping 4, GenuineIntel).
Server: 1 uvicorn process with the embedded job worker, SQLite, local disk storage. Every job is sent with `Cache-Control: no-cache` (real processing).

**108 conversions completed, 0 failed (48.0 jobs/min); 1812 API requests, 0 failed; worst API p95 569 ms.**

| Type | Name | Count | Failed | Median | p95 | Max |
|---|---|---|---|---|---|---|
| JOB | image_to_text/ocr | 36 | 0 | 8200 ms | 22763 ms | 22763 ms |
| JOB | text_to_image/poster | 41 | 0 | 7900 ms | 21000 ms | 23961 ms |
| JOB | video_to_audio/extract | 31 | 0 | 7000 ms | 18000 ms | 20365 ms |
| POST | auth: signup | 10 | 0 | 410 ms | 569 ms | 569 ms |
| GET | conversions: catalogue | 22 | 0 | 12 ms | 50 ms | 185 ms |
| GET | jobs: list | 22 | 0 | 22 ms | 47 ms | 186 ms |
| GET | jobs: poll | 1630 | 0 | 30 ms | 200 ms | 9174 ms |
| POST | jobs: submit | 108 | 0 | 29 ms | 450 ms | 8747 ms |
| POST | media: upload | 20 | 0 | 69 ms | 207 ms | 207 ms |

`JOB` rows are click → result ready (submit + polling every 0.5 s) under load, including queueing behind
other users' jobs; the other rows are single HTTP requests.
