import { test as base, expect, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

/**
 * Shared helpers + browser JS coverage.
 *
 * Coverage: Chromium's V8 block coverage of this app's own page bundles (/_next/static/chunks/app/...), merged
 * over all tests (a byte counts as executed if any test ran it), plus the list of routes the tests visited.
 * Written to e2e/.tmp/coverage.json at the end of the run; scripts/e2e_summary.mjs turns it into results/e2e.md.
 */
const OUT = path.resolve(__dirname, ".tmp", "coverage.json");
const executed = new Map<string, Uint8Array>(); // script URL -> 1 byte per source character (1 = ran)
const routes = new Set<string>();

function record(entries: Awaited<ReturnType<Page["coverage"]["stopJSCoverage"]>>) {
  for (const entry of entries) {
    if (!entry.url.includes("/_next/static/chunks/app/") || !entry.source) continue;
    const key = new URL(entry.url).pathname;
    const marks = executed.get(key) ?? new Uint8Array(entry.source.length);
    // V8 lists outer ranges before the nested ones they contain, so later ranges override earlier ones.
    const local = new Uint8Array(entry.source.length);
    for (const fn of entry.functions)
      for (const r of fn.ranges) local.fill(r.count > 0 ? 1 : 0, r.startOffset, Math.min(r.endOffset, local.length));
    for (let i = 0; i < local.length; i++) if (local[i]) marks[i] = 1;
    executed.set(key, marks);
  }
}

function write() {
  const files: { url: string; bytes: number; executed: number }[] = [];
  executed.forEach((marks, url) => {
    let ran = 0;
    for (let i = 0; i < marks.length; i++) ran += marks[i];
    files.push({ url, bytes: marks.length, executed: ran });
  });
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  fs.writeFileSync(OUT, JSON.stringify({ routes: Array.from(routes).sort(), files }, null, 2));
}

export const test = base.extend<{ coverage: void }, { coverageWriter: void }>({
  coverageWriter: [
    async ({}, use) => {
      await use();
      write();
    },
    { scope: "worker", auto: true },
  ],
  coverage: [
    async ({ page }, use) => {
      await page.coverage.startJSCoverage({ resetOnNavigation: false });
      page.on("framenavigated", (frame) => {
        if (frame === page.mainFrame()) routes.add(new URL(frame.url()).pathname.replace(/[0-9a-f-]{36}/g, ":id"));
      });
      await use();
      record(await page.coverage.stopJSCoverage());
    },
    { auto: true },
  ],
});

export { expect };

export const uniqueEmail = (tag: string) => `e2e-${tag}-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;

/** Sign up through the UI; ends on /convert. */
export async function signUp(page: Page, email: string, password: string) {
  await page.goto("/login?mode=signup");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("button", { name: "Create account", exact: true }).last().click();
  await expect(page).toHaveURL(/\/convert$/);
}

export async function signIn(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.locator("form").getByRole("button", { name: "Sign in", exact: true }).last().click();
}

/** Latest message the SMTP sink received for this address. */
export async function lastEmailTo(address: string): Promise<string> {
  for (let i = 0; i < 40; i++) {
    const res = await fetch(`http://127.0.0.1:2526/messages?to=${encodeURIComponent(address)}`);
    const list = (await res.json()) as string[];
    if (list.length) return list[list.length - 1];
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`no email for ${address}`);
}

/**
 * Open a conversion page and wait for the server's live list of modes. The page first draws from the
 * bundled catalogue copy (D58), which can list modes this test server cannot run (no AI keys in CI);
 * clicking before the live list arrives raced with the re-render.
 */
export async function openConversion(page: Page, id: string): Promise<void> {
  await Promise.all([
    page.waitForResponse((r) => r.url().includes("/api/v1/conversions") && r.ok()),
    page.goto(`/convert/${id}`),
  ]);
  await page.getByRole("heading", { level: 1 }).waitFor();
}
