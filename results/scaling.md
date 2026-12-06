# Horizontal scaling: workers vs throughput

`python loadtest/scaling.py --users 30 --duration 2m` on 2026-12-06T16:30:50+00:00 (Windows 10, Intel64 Family 6 Model 154 Stepping 4, GenuineIntel, 12 logical CPUs).

Setup: Docker Compose stack, 30 Locust users (all signed up in every run), 2m per run, think time 1-3 s, 3 light conversions (audio extract, OCR, poster), result cache bypassed. Only the number of `worker` replicas changes between runs (`docker compose up -d --scale worker=N`).

| Workers | Jobs done | Failed | Jobs/min | Speed-up | Efficiency | Job median (worst conversion) | Job p95 (worst conversion) | `POST /jobs` p95 | API requests (failed) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 150 | 0 | **75.0** | 1.0x | 100% | 20.0 s | 36.6 s | 910 ms | 5084 (0) |
| 2 | 264 | 0 | **132.0** | 1.76x | 88% | 11.0 s | 16.0 s | 820 ms | 4747 (0) |
| 3 | 466 | 0 | **235.0** | 3.13x | 104% | 4.6 s | 6.5 s | 200 ms | 4493 (2) |
| 4 | 513 | 0 | **256.5** | 3.42x | 85% | 4.4 s | 8.6 s | 380 ms | 4310 (0) |

Speed-up = jobs/min relative to 1 worker; efficiency = speed-up / workers (100% = perfectly linear).

## Capacity estimate

At the best run, one worker completes about **64.1 light jobs/min** on this laptop. Workers needed for a target load, assuming the same job mix and near-linear scaling:

| Target | Workers needed |
|---|---|
| 100 jobs/min | 2 |
| 1,000 jobs/min | 16 |
| 10,000 jobs/min | 156 |

This is an extrapolation, not a measurement: past a few dozen workers the shared PostgreSQL queue, storage and the API would need checking, and heavy jobs (Whisper, TTS) take much longer than these light ones.
