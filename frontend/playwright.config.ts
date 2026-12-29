import { defineConfig, devices } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

/**
 * Browser end-to-end tests: real Next.js app -> same-origin /api proxy -> real FastAPI backend (SQLite,
 * embedded worker) -> SMTP sink for password-reset mail. Everything is started by Playwright:
 *
 *   npx playwright test                    (builds nothing: run `npm run build` first; CI does)
 *
 * E2E_PYTHON points at the backend interpreter (default `python`; on Windows: ..\backend\.venv\Scripts\python.exe).
 */
const BACKEND = path.resolve(__dirname, "..", "backend");
const TMP = path.resolve(__dirname, "e2e", ".tmp");
const PYTHON = process.env.E2E_PYTHON || "python";
const API_PORT = Number(process.env.E2E_API_PORT || 8000); // build the frontend with API_PROXY_TARGET on the same port
const RUN = `run-${Date.now()}`;
if (!process.env.TEST_WORKER_INDEX) fs.mkdirSync(path.join(TMP, RUN), { recursive: true }); // main process only
const WEB_PORT = 3100;

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1, // one backend + SQLite: keep it simple and deterministic
  retries: process.env.CI ? 1 : 0,
  reporter: [
    ["list"],
    ["json", { outputFile: "e2e/.tmp/report.json" }],
    ["html", { open: "never", outputFolder: "e2e/.tmp/html" }],
    // On GitHub Actions, failures also become annotations (test name + error), readable without the artifact.
    ...(process.env.CI ? ([["github"]] as const) : []),
  ],
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    acceptDownloads: true,
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "node e2e/smtp-sink.mjs",
      url: "http://127.0.0.1:2526/health",
      reuseExistingServer: !process.env.CI,
    },
    {
      command: `"${PYTHON}" -m uvicorn app.main:app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: BACKEND,
      url: `http://127.0.0.1:${API_PORT}/health`,
      timeout: 120_000,
      reuseExistingServer: false,
      env: {
        ENVIRONMENT: "development",
        AUTH_MODE: "access_key",
        DATABASE_URL: `sqlite:///${path.join(TMP, RUN, "e2e.db").split(path.sep).join("/")}`,
        STORAGE_DIR: path.join(TMP, RUN, "storage"),
        WORK_DIR: path.join(TMP, RUN, "work"),
        EMBEDDED_WORKER: "true",
        WORKER_POLL_INTERVAL_SECONDS: "0.5",
        SIGNUP_RATE_LIMIT_PER_HOUR: "1000",
        PASSWORD_RESET_RATE_LIMIT_PER_HOUR: "1000",
        // Every test shares one IP; the per-IP guest caps (D59) would otherwise trip on repeats and retries.
        GUEST_IP_DAILY_LIMIT: "1000",
        GUEST_ACCOUNTS_PER_IP_PER_HOUR: "1000",
        FRONTEND_URL: `http://127.0.0.1:${WEB_PORT}`,
        ALLOWED_ORIGINS: `http://127.0.0.1:${WEB_PORT}`,
        COOKIE_SECURE: "false",
        SMTP_HOST: "127.0.0.1",
        SMTP_PORT: "2525",
        SMTP_STARTTLS: "false",
        AI_PROVIDER: "none",
        LECTURE_FAKE_AI: "true", // scripted Gemini stand-in for /study (development only)
        CLOUD_SPEECH: "false",
      },
    },
    {
      command: `npx next start -p ${WEB_PORT} -H 127.0.0.1`,
      url: `http://127.0.0.1:${WEB_PORT}/login`,
      timeout: 120_000,
      reuseExistingServer: false,
    },
  ],
});
