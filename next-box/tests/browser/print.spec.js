// Print: every ticket is a preview here (NEXTBOX_DRY_RUN=1, no printer), and the app says so.
const { test, expect, signIn, openTab } = require("./helpers");

test.beforeEach(async ({ page }) => { await signIn(page, "sam"); });

async function previewShown(page) {
  const result = page.locator("#printResult");
  await expect(result).toBeVisible();
  await expect(result.locator("h2")).toHaveText("Preview ready");
  await expect(result.locator("p b").first()).toHaveText("Preview");
  const img = result.locator("img");
  await expect(img).toBeVisible();
  // The ticket image really came back from the server, not a broken picture.
  await expect.poll(() => img.evaluate((el) => el.complete && el.naturalWidth > 0)).toBe(true);
  return result;
}

test("Print today makes a preview of today's label, never a real print", async ({ page }) => {
  await page.click("#quickBtn");
  await page.fill("#quickText", "Buy milk today");
  await page.click("#quickGo");
  await openTab(page, "print");
  const dry = page.locator("#dry");
  await expect(dry).toBeChecked();   // previews only, and it can't be switched off here
  await expect(dry).toBeDisabled();
  await page.click("[data-act=today]");
  const result = await previewShown(page);
  await expect(result).toContainText(/\d+ task/);  // today's tasks are on it (other tests add some too)
  await expect(result.locator("img")).toHaveAttribute("alt", /Buy milk/);
});

test("a note prints as a preview too", async ({ page }) => {
  await openTab(page, "print");
  await page.fill("#text", "Call Sam back");
  await page.click("[data-act=text]");
  const result = await previewShown(page);
  await expect(result).toContainText("note");
});

test("Print with nothing typed says what to do instead of sending anything", async ({ page }) => {
  await openTab(page, "print");
  await page.click("[data-act=text]");
  await expect(page.locator("#printResult h2")).toHaveText("Couldn't print");
  await expect(page.locator("#printResult .err")).toHaveText("Type something to print first.");
});
