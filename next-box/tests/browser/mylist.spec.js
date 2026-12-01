// My list: adding tasks (the dialog, Quick add, the n key), ticking them done, finding them.
const { test, expect, signIn, toast } = require("./helpers");

test.beforeEach(async ({ page }) => { await signIn(page, "sam"); });

test("Add task opens the dialog; the task appears, and ticking it done moves it to Show done", async ({ page }) => {
  await page.click("#addTask");
  const dialog = page.locator("#taskDialog");
  await expect(dialog).toHaveAttribute("open", "");
  await expect(dialog.locator("#tdTitle")).toHaveText("New task");
  await page.fill("#tdContent", "Water the plants");
  await page.click("#tdSave");
  await expect(dialog).not.toHaveAttribute("open", "");
  await expect(toast(page)).toHaveText(/Added/);
  const row = page.locator("#listBody .task", { hasText: "Water the plants" });
  await expect(row).toHaveCount(1);
  await row.locator("[data-done]").click();
  await expect(page.locator("#snackText")).toHaveText(/✓/);
  await expect(page.locator("#snackUndo")).toBeVisible();
  await expect(row).toHaveCount(0);
  await page.click("#showDone");
  const done = page.locator("#listBody .task.done-row", { hasText: "Water the plants" });
  await expect(done).toHaveCount(1);
  await expect(done.locator("[data-reopen]")).toHaveText("Undo");
});

test("Quick add from the + button understands a day, and the n key opens it too", async ({ page }) => {
  await page.click("#quickBtn");
  const quick = page.locator("#quickDialog");
  await expect(quick).toHaveAttribute("open", "");
  await page.fill("#quickText", "Call the dentist tomorrow");
  await expect(page.locator("#quickLines li")).toHaveCount(1);  // the preview of what it understood
  await page.click("#quickGo");
  await expect(quick).not.toHaveAttribute("open", "");
  await expect(toast(page)).toHaveText(/Added 1/);
  await expect(page.locator("#listBody .task", { hasText: "Call the dentist" })).toHaveCount(1);
  await page.locator("#listTitle").click();  // off any box, so the key is a shortcut
  await page.keyboard.press("n");
  await expect(quick).toHaveAttribute("open", "");
  await page.click("#quickClose");
  await expect(quick).not.toHaveAttribute("open", "");
});

test("Search my list shows only what matches, and Show all brings everything back", async ({ page }) => {
  const rows = page.locator("#listBody .task");
  await page.click("#quickBtn");
  await page.fill("#quickText", "Buy milk\nRenew passport");
  await page.click("#quickGo");
  await expect(toast(page)).toHaveText(/Added 2/);
  await expect(rows.filter({ hasText: "Renew passport" })).toHaveCount(1);
  const all = await rows.count();  // the other tests' tasks are here too: sam's list is one list
  expect(all).toBeGreaterThanOrEqual(2);
  await page.fill("#listSearch", "passport");
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText("Renew passport");
  await expect(page.locator("#listFilterSay")).not.toBeEmpty();
  await page.click("#listFilterClear");
  await expect(rows).toHaveCount(all);
});
