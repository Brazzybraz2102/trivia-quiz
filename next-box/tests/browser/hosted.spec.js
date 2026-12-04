// A Next Box at a hosting company (serve.py --hosted, SPEC §35): no printer anywhere, so nothing offers to add one,
// every preview says why, and the About and Privacy pages name who runs the server. This file runs in the hosted
// project only (playwright.config.js); the other specs run against both servers.
const { test, expect, signIn, openTab, hostedSentence, loaded } = require("./helpers");

const HOSTING = "Testhost Hosting";  // serve.py HOSTING: the pretend host's name (tests/test_browser_suite.py keeps them equal)

test("the superadmin is offered no printer to add, and Admin → Printers says everyone prints from their own device", async ({ page }) => {
  await signIn(page, "boss");
  const words = await hostedSentence(page);
  await expect(page.locator("#status")).toHaveText("Previews · print from your device");
  await openTab(page, "admin");
  await expect(page.locator("#prAway")).toHaveText(words);
  await expect(page.locator("#printerList")).toHaveText("No printer here: everyone prints from their own device.");
  await expect(page.locator("#prAddRow")).toBeHidden();
  await expect(page.locator("#npForm")).toBeHidden();
  await expect(page.locator("#prSameNet")).toBeHidden();
  expect(await page.locator("section#admin").innerText()).not.toContain("Add a printer");
  await openTab(page, "settings");
  expect(await page.locator("section#settings").innerText()).not.toContain("Add a printer");
  await openTab(page, "print");
  expect(await page.locator("#dryRow").innerText()).not.toContain("Add a printer");
});

test("a print is a preview with the hosted sentence, and Preview only can't be switched off", async ({ page }) => {
  await signIn(page, "sam");
  const words = await hostedSentence(page);
  await openTab(page, "print");
  await expect(page.locator("#dry")).toBeChecked();
  await expect(page.locator("#dry")).toBeDisabled();
  await expect(page.locator("#dryWhy")).toHaveText(words);
  await page.fill("#text", "Soup is on the stove");
  await page.click("[data-act=text]");
  const result = page.locator("#printResult");
  await expect(result.locator("h2")).toHaveText("Preview ready");
  await expect(result.locator("p.muted").first()).toHaveText(words);
  await loaded(result.locator("img"));
});

test("/about and the About and Privacy pages name the hosting company", async ({ page }) => {
  const about = await (await page.request.get("/about")).json();
  expect(about.hosted).toBe(true);
  expect(about.hosting).toBe(HOSTING);
  await page.goto("/app/about.html");
  await expect(page.locator("[data-hosting]").first()).toHaveText(HOSTING);
  expect(await page.locator("main").innerText()).toContain(`you reach it through ${HOSTING}`);
  await page.goto("/app/privacy.html");
  await expect(page.locator("li[data-needs=hosted]")).toBeVisible();
  await expect(page.locator("li[data-needs=hosted]")).toContainText(`${HOSTING} also runs the server`);
});
