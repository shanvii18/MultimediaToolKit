// Summarise a Playwright run (frontend/e2e/.tmp/report.json + coverage.json) into results/e2e.json and results/e2e.md.
//   cd frontend && npx playwright test && npm run e2e:report
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const TMP = path.join(ROOT, "frontend", "e2e", ".tmp");
const report = JSON.parse(fs.readFileSync(path.join(TMP, "report.json"), "utf8"));
const coverage = JSON.parse(fs.readFileSync(path.join(TMP, "coverage.json"), "utf8"));

const tests = [];
const walk = (suite) => {
  for (const spec of suite.specs || [])
    for (const t of spec.tests) {
      const last = t.results[t.results.length - 1] || {};
      tests.push({ title: spec.title, status: last.status || "skipped", seconds: +((last.duration || 0) / 1000).toFixed(1) });
    }
  for (const child of suite.suites || []) walk(child);
};
report.suites.forEach(walk);

// Every page route of the app (src/app/**/page.tsx), to report which ones the tests opened.
const appDir = path.join(ROOT, "frontend", "src", "app");
const allRoutes = [];
const scan = (dir, prefix) => {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (e.isDirectory()) scan(path.join(dir, e.name), `${prefix}/${e.name.replace(/^\[(.+)\]$/, ":$1")}`);
    else if (e.name === "page.tsx") allRoutes.push(prefix || "/");
  }
};
scan(appDir, "");
// A route like /convert/:id counts as opened when any visited path matches it.
const asRegex = (route) => new RegExp(`^${route.replace(/:[^/]+/g, "[^/]+")}$`);
const opened = (route) => coverage.routes.some((visitedPath) => asRegex(route).test(visitedPath));
const bytes = coverage.files.reduce((n, f) => n + f.bytes, 0);
const executed = coverage.files.reduce((n, f) => n + f.executed, 0);

const summary = {
  measured_at: new Date().toISOString().slice(0, 19) + "Z",
  machine: `${os.type()} ${os.release()}, ${os.cpus()[0]?.model ?? "?"}`,
  browser: "Chromium (Playwright)",
  passed: tests.filter((t) => t.status === "passed").length,
  total: tests.length,
  tests,
  routes_total: allRoutes.length,
  routes_visited: allRoutes.filter(opened).sort(),
  routes_not_visited: allRoutes.filter((r) => !opened(r)).sort(),
  app_js_files: coverage.files.length,
  app_js_bytes: bytes,
  app_js_executed_pct: bytes ? +((executed / bytes) * 100).toFixed(1) : 0,
};
fs.writeFileSync(path.join(ROOT, "results", "e2e.json"), JSON.stringify(summary, null, 2) + "\n");
const md = [
  "# Browser end-to-end tests (Playwright)",
  "",
  `\`npx playwright test\` then \`npm run e2e:report\` (frontend/), on ${summary.measured_at} (${summary.machine}).`,
  "Real Next.js production build → same-origin `/api` proxy → real FastAPI API (SQLite, embedded worker) → SMTP sink.",
  "",
  `**${summary.passed}/${summary.total} tests pass.**`,
  "",
  "| Test | Result | Time |",
  "|---|---|---|",
  ...tests.map((t) => `| ${t.title} | ${t.status} | ${t.seconds} s |`),
  "",
  "## Coverage",
  "",
  `- Pages opened: **${summary.routes_visited.length}/${summary.routes_total}** (${summary.routes_visited.join(", ")}); not opened: ${summary.routes_not_visited.join(", ") || "none"}`,
  `- JavaScript of the opened pages' own bundles executed (V8 block coverage, merged over tests): **${summary.app_js_executed_pct}%** of ${(bytes / 1024).toFixed(0)} KB in ${summary.app_js_files} files`,
  "- Backend line coverage comes from pytest (see test_report.md); this measures the browser side.",
];
fs.writeFileSync(path.join(ROOT, "results", "e2e.md"), md.join("\n") + "\n");
console.log(md.join("\n"));
