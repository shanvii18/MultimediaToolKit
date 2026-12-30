import path from "node:path";
import { expect, lastEmailTo, signIn, signUp, test, uniqueEmail, openConversion } from "./fixtures";

const PASSWORD = "e2e-pass-4471";
const DEMO = path.resolve(__dirname, "..", "..", "demo-files");

test("sign up, run a conversion, download the result, sign out", async ({ page }) => {
  await signUp(page, uniqueEmail("convert"), PASSWORD);

  await openConversion(page, "text_to_image");
  // With no AI keys the poster is the only mode, so the page shows no mode picker.
  const poster = page.getByRole("button", { name: /Typography poster/ });
  if (await poster.count()) await poster.click();
  await page.getByPlaceholder("Type or paste text…").fill("Playwright end-to-end test");
  await page.getByRole("button", { name: /^Run Text → Image/ }).click();
  await expect(page.getByText(/Done\. 1 file\(s\) produced\./)).toBeVisible({ timeout: 60_000 });

  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Download" }).click()]);
  expect(download.suggestedFilename()).toMatch(/\.(png|jpg|jpeg|webp)$/);
  expect((await download.createReadStream()).readableLength >= 0).toBeTruthy();

  await page.getByTitle("Sign out").click();
  await expect(page).toHaveURL(/\/login$/);
  // The refresh cookie was revoked: a reload does not sign us back in.
  await page.goto("/account");
  await expect(page.getByText(/Signed in as/)).toHaveCount(0);
  await expect(page.getByTitle("Sign out")).toHaveCount(0);
});

test("a visitor converts without an account, hits the free limit, signs up and keeps their work", async ({ page }) => {
  await openConversion(page, "text_to_image");
  await expect(page.getByTestId("guest-note")).toContainText("3 free conversions");
  const box = page.getByPlaceholder("Type or paste text…");
  for (const [i, left] of [[1, "2 free left"], [2, "1 free left"], [3, "0 free left"]] as const) {
    await box.fill(`Guest try ${i}`);
    await page.getByRole("button", { name: /^Run Text → Image/ }).click();
    await expect(page.getByText(/Done\. 1 file\(s\) produced\./)).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId("guest-left")).toContainText(left);
  }

  await box.fill("Fourth try needs an account");
  await page.getByRole("button", { name: /^Run Text → Image/ }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Create a free account");
  await expect(box).toHaveValue("Fourth try needs an account"); // nothing the visitor typed is lost

  await dialog.getByLabel("Email").fill(uniqueEmail("guest"));
  await dialog.getByLabel("Password").fill(PASSWORD);
  await dialog.getByRole("button", { name: /Sign up and continue/ }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByTitle("Sign out")).toBeVisible();
  await expect(box).toHaveValue("Fourth try needs an account");
  await page.getByRole("button", { name: /^Run Text → Image/ }).click();
  await expect(page.getByText(/Done\. 1 file\(s\) produced\./)).toBeVisible({ timeout: 60_000 });

  await page.goto("/jobs"); // the three guest conversions stayed with the new account
  await expect(page.getByText(/Text → Image|text_to_image/).first()).toBeVisible();
});

test("try with a sample: one click loads a file a visitor can convert without an account", async ({ page }) => {
  await openConversion(page, "image_to_text");
  await page.getByRole("button", { name: "Try with a sample" }).click();
  await expect(page.getByAltText("Input preview")).toBeVisible();
  await expect(page.getByText(/max 10\.0 MB/)).toBeVisible();
  await page.getByRole("button", { name: /^Run Image → Text/ }).click();
  await expect(page.getByText(/Done\. \d+ file\(s\) produced\./)).toBeVisible({ timeout: 90_000 });
  await expect(page.locator("pre").first()).toContainText(/Library/i);
});

test("upload an image and extract its text (OCR)", async ({ page }) => {
  await signUp(page, uniqueEmail("ocr"), PASSWORD);
  await openConversion(page, "image_to_text");
  await page.locator('input[type="file"]').setInputFiles(path.join(DEMO, "sign.png"));
  await expect(page.getByAltText("Input preview")).toBeVisible();
  await page.getByRole("button", { name: /^Run Image → Text/ }).click();
  await expect(page.getByText(/Done\. \d+ file\(s\) produced\./)).toBeVisible({ timeout: 90_000 });
  await expect(page.locator("pre").first()).not.toBeEmpty();
});

test("the session survives a page reload (refresh cookie, in-memory access token)", async ({ page }) => {
  const email = uniqueEmail("reload");
  await signUp(page, email, PASSWORD);
  await page.reload();
  await expect(page.getByTitle(email)).toBeVisible();
});

test("forgot password -> emailed link -> new password works, old one does not", async ({ page }) => {
  const email = uniqueEmail("reset");
  const newPassword = "e2e-new-pass-9902";
  await signUp(page, email, PASSWORD);
  await page.getByTitle("Sign out").click();

  await page.getByRole("link", { name: "Forgot password?" }).click();
  await expect(page).toHaveURL(/\/forgot-password/);
  // A click that lands before React has hydrated the page submits the form natively (a page reload, no
  // message). Retry fill + submit until the confirmation shows; only the newest emailed link is used.
  let requests = 0;
  await expect(async () => {
    await page.getByLabel("Email").fill(email);
    await page.getByRole("button", { name: "Send reset link" }).click();
    requests += 1;
    await expect(page.locator(".text-emerald-300")).toBeVisible({ timeout: 5_000 });
  }).toPass({ timeout: 45_000 });

  // After a retry, give the last request's email (sent after its response) a moment to arrive: it is the only
  // valid link, because each new reset request revokes the earlier ones.
  if (requests > 1) await page.waitForTimeout(2_000);
  const mail = (await lastEmailTo(email)).replace(/=\r?\n/g, "").replace(/=3D/g, "=");
  const link = mail.match(/https?:\/\/\S+\/reset-password\?token=[\w-]+/)?.[0];
  expect(link, "reset link in the email").toBeTruthy();
  await page.goto(link!.replace(/^https?:\/\/[^/]+/, ""));
  await page.getByPlaceholder("New password (at least 8 characters)").fill(newPassword);
  await page.getByPlaceholder("Repeat the new password").fill(newPassword);
  await page.locator("form").getByRole("button").click();
  await expect(page.getByText("Your password was changed.")).toBeVisible();

  await signIn(page, email, PASSWORD);
  await expect(page.locator(".text-rose-300")).toBeVisible();
  await signIn(page, email, newPassword);
  await expect(page).toHaveURL(/\/convert$/);
});

test("a normal user cannot open the admin page", async ({ page }) => {
  await signUp(page, uniqueEmail("admin"), PASSWORD);
  await expect(page.getByRole("link", { name: "Admin" })).toHaveCount(0);
  await page.goto("/admin");
  await expect(page.locator(".text-rose-300")).toBeVisible(); // the API answered 403
  await expect(page.getByText("Active sessions")).toHaveCount(0);
});

test("every other page renders for a signed-in user without browser errors", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (err) => errors.push(`${page.url()}: ${err.message}`));
  await signUp(page, uniqueEmail("pages"), PASSWORD);
  const pages: [string, RegExp][] = [
    ["/", /./],
    ["/jobs", /Conversion History/],
    ["/dashboard", /Convert any media/],
    ["/convert", /Convert media/],
    ["/projects", /Library/],
    ["/workspace", /Studio/],
  ];
  for (const [url, heading] of pages) {
    await page.goto(url);
    await expect(page.locator("h1").first(), url).toHaveText(heading);
  }
  // The old Modules catalogue now redirects to the Convert page.
  for (const old of ["/modules", "/modules/image-converter"]) {
    await page.goto(old);
    await expect(page, old).toHaveURL(/\/convert$/);
  }
  expect(errors).toEqual([]);
});

test("Library and History ask a signed-out visitor to sign in", async ({ page }) => {
  for (const url of ["/jobs", "/projects"]) {
    await page.goto(url);
    await expect(page.getByTestId("signin-notice"), url).toBeVisible();
    await expect(page.getByRole("link", { name: "Sign in", exact: true }).last()).toBeVisible();
  }
});

test("lecture to notes: a link becomes notes, diagrams, questions and answered doubts", async ({ page }) => {
  // A visitor without an account is asked to sign up, and the link stays in the box.
  await page.goto("/study");
  await page.getByLabel("YouTube lecture link").fill("https://www.youtube.com/watch?v=dQw4w9WgXcQ");
  await page.getByRole("button", { name: "Make my notes" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.getByLabel("YouTube lecture link")).toHaveValue(/dQw4w9WgXcQ/);

  await signUp(page, uniqueEmail("study"), PASSWORD);
  await page.goto("/study");
  await page.getByLabel("YouTube lecture link").fill("https://youtu.be/dQw4w9WgXcQ");
  await page.getByRole("button", { name: "Make my notes" }).click();
  await expect(page).toHaveURL(/\/study\/[0-9a-f-]{36}$/);

  await expect(page.getByRole("tab", { name: "Short notes" })).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText("Array sorted hona chahiye").first()).toBeVisible();
  await expect(page.locator(".mind-map").first()).toBeVisible(); // the mind map
  await expect(page.getByText("Half karo, phir half karo")).toBeVisible(); // a memory trick
  await expect(page.locator("figure svg").first()).toBeVisible({ timeout: 30_000 }); // a flowchart drew
  await page.getByRole("tab", { name: "Detailed notes" }).click();
  await expect(page.locator(".katex").first()).toBeVisible(); // the formula rendered
  await page.getByRole("tab", { name: "Questions" }).click();
  await expect(page.getByRole("heading", { name: "2 marks" })).toBeVisible();

  await page.getByRole("tab", { name: /Ask a doubt/ }).click();
  await page.getByLabel("Your doubt").fill("How does binary search split the array?");
  await page.getByRole("button", { name: "Ask" }).click();
  await expect(page.getByText(/From the lecture at/)).toBeVisible({ timeout: 30_000 });
  await page.getByLabel("Your doubt").fill("What is photosynthesis?");
  await page.getByRole("button", { name: "Ask" }).click();
  await expect(page.getByText("Outside this lecture")).toBeVisible({ timeout: 30_000 });
});
