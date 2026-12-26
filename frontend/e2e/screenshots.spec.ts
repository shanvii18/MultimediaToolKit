import path from "node:path";
import { expect, signUp, test, uniqueEmail, openConversion } from "./fixtures";

/** README screenshots from the real app: SCREENSHOTS=1 npx playwright test screenshots (skipped otherwise). */
const OUT = path.resolve(__dirname, "..", "..", "docs", "screenshots");
const DEMO = path.resolve(__dirname, "..", "..", "demo-files");

test.skip(!process.env.SCREENSHOTS, "set SCREENSHOTS=1 to refresh docs/screenshots");
test.use({ viewport: { width: 1366, height: 820 }, colorScheme: "dark" });

test("README screenshots", async ({ page }) => {
  await signUp(page, uniqueEmail("shots"), "e2e-pass-4471");
  await page.goto("/convert");
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: path.join(OUT, "convert-catalogue.png") });

  await openConversion(page, "image_to_text");
  await page.locator('input[type="file"]').setInputFiles(path.join(DEMO, "sign.png"));
  await page.getByRole("button", { name: /^Run Image → Text/ }).click();
  await expect(page.getByText(/Done\. \d+ file\(s\) produced\./)).toBeVisible({ timeout: 90_000 });
  await page.screenshot({ path: path.join(OUT, "ocr-result.png") });

  await openConversion(page, "text_to_image");
  // With no AI keys the poster is the only mode, so the page shows no mode picker.
  const poster = page.getByRole("button", { name: /Typography poster/ });
  if (await poster.count()) await poster.click();
  await page.getByPlaceholder("Type or paste text…").fill("Convert anything into anything");
  await page.getByRole("button", { name: /^Run Text → Image/ }).click();
  await expect(page.getByText(/Done\. 1 file\(s\) produced\./)).toBeVisible({ timeout: 60_000 });
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: path.join(OUT, "poster-result.png") });

  await page.goto("/jobs");
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: path.join(OUT, "history.png") });
});
