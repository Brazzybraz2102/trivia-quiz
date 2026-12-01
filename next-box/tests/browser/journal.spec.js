// The journal: a typed note is saved under its day.
const { test, expect, signIn, openTab, toast } = require("./helpers");

test("Write a note saves it under today", async ({ page }) => {
  await signIn(page, "sam");
  await openTab(page, "journal");
  await expect(page.locator("#jNew")).toBeHidden();
  await page.click("#jWrite");
  await expect(page.locator("#jNew")).toBeVisible();
  await expect(page.locator("#jDay")).not.toHaveValue("");
  await page.fill("#jText", "Walked the dog before work. Felt good.");
  await page.click("#jSave");
  await expect(toast(page)).toHaveText("Saved to your journal");
  await expect(page.locator("#jNew")).toBeHidden();
  await expect(page.locator("#jDays")).toContainText("Walked the dog before work. Felt good.");
});

test("Save with nothing written asks for something first", async ({ page }) => {
  await signIn(page, "sam");
  await openTab(page, "journal");
  await page.click("#jWrite");
  await page.click("#jSave");
  await expect(toast(page)).toHaveText("Write something first");
  await expect(page.locator("#jNew")).toBeVisible();
});
