// The error net (app.js): a mistake in the app's own code, or a promise nobody caught, shows one plain sentence in
// the toast and keeps the detail in the browser's console. The toast never carries the detail (it could be a
// server message or something private).
const { test, expect, signIn, toast } = require("./helpers");

const SENTENCE = "Something went wrong on this screen. Reload the page.";

test("an error thrown on the page shows the one sentence; the detail stays in the console", async ({ page, pageErrors }) => {
  pageErrors.allow(/injected test error/);  // this test throws on purpose: the thrown error isn't a failure of its own
  const logged = [];
  page.on("console", (m) => { if (m.type() === "error") logged.push(m.text()); });
  await signIn(page, "sam");
  await page.evaluate(() => { setTimeout(() => { throw new Error("injected test error 4e1f"); }, 0); });
  await expect(toast(page)).toHaveText(SENTENCE);
  await expect(page.locator("#toast")).toHaveClass(/\berr\b/);
  await expect(page.locator("#toastClose")).toBeVisible();
  await expect.poll(() => logged.some((m) => m.includes("injected test error 4e1f"))).toBe(true);
  expect(await toast(page).innerText()).not.toContain("injected");
  await page.click("#toastClose");
  await expect(page.locator("#toast")).not.toHaveClass(/\bshow\b/);
});

test("a promise nobody caught shows the same sentence", async ({ page, pageErrors }) => {
  pageErrors.allow(/injected test rejection/);
  const logged = [];
  page.on("console", (m) => { if (m.type() === "error") logged.push(m.text()); });
  await signIn(page, "sam");
  await page.evaluate(() => { setTimeout(() => { Promise.reject(new Error("injected test rejection 7b2c")); }, 0); });
  await expect(toast(page)).toHaveText(SENTENCE);
  await expect(page.locator("#toast")).toHaveClass(/\berr\b/);
  await expect.poll(() => logged.some((m) => m.includes("injected test rejection 7b2c"))).toBe(true);
  expect(await toast(page).innerText()).not.toContain("injected");
});
