import { defineConfig, devices } from "@playwright/test";

/**
 * The same browser tests against the deployed site (no local servers):
 *
 *   npm run e2e:live                                  (default https://multimedia-tool-kit.vercel.app)
 *   $env:LIVE_URL = "https://…"; npm run e2e:live     (another deployment)
 *
 * The password-reset test is skipped: it reads the email from the local SMTP sink. Every test signs up one account,
 * so a run uses 5 of the API's 10 sign-ups per IP per hour.
 */
export default defineConfig({
  testDir: "./e2e",
  testIgnore: /screenshots\.spec\.ts/,
  grepInvert: /forgot password/,
  timeout: 180_000, // Render's free tier can take ~1 min to wake up
  expect: { timeout: 30_000 },
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.LIVE_URL || "https://multimedia-tool-kit.vercel.app",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    acceptDownloads: true,
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
