// Snap: a photo of a ticket is read back and the marks land on the list. The read-back is serve.py's stand-in
// (fake_vision: "row 1 is done"), so nothing here reaches Anthropic; the photo is the small JPEG in this folder.
const { test, expect, signIn, openTab, loaded, SNAP_PHOTO } = require("./helpers");

test("a photo of today's ticket is read back, and the ticked task is done", async ({ page }) => {
  await signIn(page, "lee");  // lee's list is empty here, so the ticket has one task: row 1
  await page.click("#quickBtn");
  await page.fill("#quickText", "Feed the cat today");
  await page.click("#quickGo");
  await expect(page.locator("#listBody .task", { hasText: "Feed the cat" })).toHaveCount(1);
  await openTab(page, "print");
  await page.click("[data-act=today]");
  const result = page.locator("#printResult");
  await expect(result.locator("h2")).toHaveText("Preview ready");
  await expect(result).toContainText("1 task");
  const id = (await result.locator("p").first().innerText()).match(/#(\S+)/)[1];  // "Preview #260930-P9AM · 1 task"
  await loaded(result.locator("img"));

  await openTab(page, "scan");
  await expect(page.locator("#snapNoKey")).toBeHidden();  // the stand-in read-back counts as ready
  await expect(page.locator("#snapLib")).toBeEnabled();
  await expect(page.locator("#scanChosen")).toBeHidden();
  await page.setInputFiles("#photo", SNAP_PHOTO);
  await expect(page.locator("#scanChosen")).toBeVisible();
  await expect(page.locator("#scanName")).toHaveText("snap-photo.jpg");
  await loaded(page.locator("#scanPreview"));
  await page.locator("#scanCode summary").click();
  await page.fill("#scanLabel", id);
  await expect(page.locator("#scanGo")).toBeEnabled();
  await page.click("#scanGo");
  const card = page.locator("#scanResult .scanrec");
  await expect(card.locator("h2")).toHaveText(`Read back: ticket #${id}`);
  await expect(card.locator(".applied")).toHaveText(/✓ Complete: Feed the cat/);
  await expect(card).toContainText("Saved to your journal.");
  await expect(card.locator("[data-undo]")).toHaveText("Undo");
  await expect(page.locator("#scanChosen")).toBeHidden();  // read once: one more tap can't read it twice

  await openTab(page, "mylist");
  await expect(page.locator("#listBody .task", { hasText: "Feed the cat" })).toHaveCount(0);
  await page.click("#showDone");
  await expect(page.locator("#listBody .task.done-row", { hasText: "Feed the cat" })).toHaveCount(1);
});
