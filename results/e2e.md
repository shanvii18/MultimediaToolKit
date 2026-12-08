# Browser end-to-end tests (Playwright)

`npx playwright test` then `npm run e2e:report` (frontend/), on 2026-12-06T12:17:30Z (Windows_NT 10.0.26300, 12th Gen Intel(R) Core(TM) i5-1235U).
Real Next.js production build → same-origin `/api` proxy → real FastAPI API (SQLite, embedded worker) → SMTP sink.

**6/6 tests pass.**

| Test | Result | Time |
|---|---|---|
| sign up, run a conversion, download the result, sign out | passed | 12.9 s |
| upload an image and extract its text (OCR) | passed | 4.8 s |
| the session survives a page reload (refresh cookie, in-memory access token) | passed | 2.4 s |
| forgot password -> emailed link -> new password works, old one does not | passed | 7 s |
| a normal user cannot open the admin page | passed | 2.8 s |
| every other page renders for a signed-in user without browser errors | passed | 5.4 s |

## Coverage

- Pages opened: **13/13** (/, /account, /admin, /convert, /convert/:id, /forgot-password, /jobs, /login, /modules, /modules/:slug, /projects, /reset-password, /workspace); not opened: none
- JavaScript of the opened pages' own bundles executed (V8 block coverage, merged over tests): **49.6%** of 157 KB in 12 files
- Backend line coverage comes from pytest (see test_report.md); this measures the browser side.
