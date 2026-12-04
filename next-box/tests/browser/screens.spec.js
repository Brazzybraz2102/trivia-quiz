// Every screen opens, settings stick, and the admin screens show only to those who may use them.
const { test, expect, signIn, openTab, toast } = require("./helpers");

const EVERYONE = ["mylist", "print", "scan", "journal", "friends", "printed", "board", "profile", "settings"];

test("every screen in the top bar opens for a signed-in person", async ({ page }) => {
  await signIn(page, "sam");
  for (const tab of EVERYONE) {
    await openTab(page, tab);
    await expect(page.locator(`section#${tab}`)).toBeVisible();
    await expect(page.locator(`section#${tab} h2:visible`).first()).toBeVisible();  // a heading, not an empty screen
  }
  for (const tab of ["admin", "superusers", "usage", "debug"]) {
    await expect(page.locator(`#topnav button[data-tab=${tab}]`)).toBeHidden();
  }
});

test("a setting saves and is still set after the page loads again", async ({ page }) => {
  await signIn(page, "sam");
  await openTab(page, "settings");
  const box = page.locator("[data-pref=time_24h]");
  await expect(box).not.toBeChecked();
  await box.check();
  await expect(toast(page)).toHaveText("Saved");
  await page.reload();
  await expect(page.locator("#appShell")).toBeVisible();
  await openTab(page, "settings");
  await expect(page.locator("[data-pref=time_24h]")).toBeChecked();
  await page.locator("[data-pref=time_24h]").uncheck();  // back as it was, for the next test
  await expect(toast(page)).toHaveText("Saved");
});

test("Snap is ready (the test server's stand-in read-back); the AI helpers say the key is missing", async ({ page }) => {
  await signIn(page, "sam");
  await openTab(page, "scan");
  await expect(page.locator("#snapNoKey")).toBeHidden();
  await expect(page.locator("#snapCam")).toBeEnabled();
  await openTab(page, "journal");  // Look back on my week needs the real AI key, and there is none here
  await expect(page.locator("#lookNoKey")).toBeVisible();
  await expect(page.locator("#lookNoKey")).toContainText(/AI key/);
  await expect(page.locator("#lookAsk")).toBeHidden();
});

test("the superadmin sees the admin screens", async ({ page }) => {
  await signIn(page, "boss");
  await expect(page.locator("#roleBadge")).toHaveText("superadmin");
  for (const tab of ["admin", "superusers", "usage", "debug"]) {
    await expect(page.locator(`#topnav button[data-tab=${tab}]`)).toBeVisible();
  }
  await openTab(page, "superusers");
  await expect(page.locator("section#superusers")).toContainText("sam");
});
