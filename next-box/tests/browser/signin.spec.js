// Signing in and out, and what a brand-new account is asked first.
const { test, expect, signIn } = require("./helpers");

test("a visitor sees the sign-in screen and nothing of the app", async ({ page }) => {
  await page.goto("/app/");
  await expect(page.locator("#login")).toBeVisible();
  await expect(page.locator("#appShell")).toBeHidden();
  await expect(page.locator("#user")).toBeFocused();
});

test("a wrong password is refused in plain words, and the app stays closed", async ({ page }) => {
  await page.goto("/app/");
  await page.fill("#user", "sam");
  await page.fill("#pass", "not the password");
  await page.click("#loginForm button[type=submit]");
  const msg = page.locator("#loginMsg");
  await expect(msg).toHaveClass("err");
  await expect(msg).not.toBeEmpty();
  await expect(page.locator("#appShell")).toBeHidden();
});

test("signing in opens My list; signing out comes back to the sign-in screen", async ({ page }) => {
  await signIn(page, "sam");
  await expect(page.locator("#listTitle")).toHaveText("My list");
  await expect(page.locator("#noticeDialog")).not.toHaveAttribute("open", "");  // agreed long ago
  await page.click("#meBtn");
  await expect(page.locator("#meDialog")).toHaveAttribute("open", "");
  await page.click("#meDialog [data-me=signout]");
  await expect(page.locator("#login")).toBeVisible();
  await expect(page.locator("#loginMsg")).toHaveText("Signed out.");
  await expect(page.locator("#appShell")).toBeHidden();
});

test("a new account agrees to the data notice first, then can skip the setup questions", async ({ page }) => {
  await signIn(page, "newbie");
  const notice = page.locator("#noticeDialog");
  await expect(notice).toHaveAttribute("open", "");
  await expect(notice.locator("#noticeBody")).not.toBeEmpty();
  await page.keyboard.press("Escape");  // the notice is answered, never dismissed
  await expect(notice).toHaveAttribute("open", "");
  await page.click("#noticeOk");
  await expect(notice).not.toHaveAttribute("open", "");
  const quiz = page.locator("#quizDialog");
  await expect(quiz).toHaveAttribute("open", "");
  await page.click("#quizSkip");
  await expect(quiz).not.toHaveAttribute("open", "");
  await expect(page.locator("#listTitle")).toBeVisible();
  // Agreed once is agreed: the next visit goes straight in.
  await page.reload();
  await expect(page.locator("#appShell")).toBeVisible();
  await expect(notice).not.toHaveAttribute("open", "");
});
