# Browser tests against the live site

`cd frontend; npm run e2e:live` (config: `frontend/playwright.live.config.ts`) on 2026-12-09, Chromium, against
https://multimedia-tool-kit.vercel.app (Vercel) → https://mtk-backend.onrender.com (Render free, Neon PostgreSQL).
The password-reset test is skipped here because it reads mail from the local SMTP sink.

```
Running 5 tests using 1 worker

  ok 1 [chromium] › e2e\app.spec.ts:7:1 › sign up, run a conversion, download the result, sign out (18.6s)
  ok 2 [chromium] › e2e\app.spec.ts:28:1 › upload an image and extract its text (OCR) (10.3s)
  ok 3 [chromium] › e2e\app.spec.ts:38:1 › the session survives a page reload (refresh cookie, in-memory access token) (6.3s)
  ok 4 [chromium] › e2e\app.spec.ts:71:1 › a normal user cannot open the admin page (5.5s)
  ok 5 [chromium] › e2e\app.spec.ts:79:1 › every other page renders for a signed-in user without browser errors (9.5s)

  5 passed (1.0m)
```

Same day, `python scripts/smoke_test.py --api https://mtk-backend.onrender.com`: health 0.49 s, sign-up 0.82 s,
upload 1.53 s, video → audio conversion 4.54 s, download 0.49 s, PASS.
