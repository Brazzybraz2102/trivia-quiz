// Shared by every spec: the test accounts, signing in and out, and the rules that nothing leaves the test server
// and no screen throws an error.
// @ts-check
const fs = require("fs");
const path = require("path");
const base = require("playwright/test");

const ACCOUNTS = Object.fromEntries(Object.entries(JSON.parse(fs.readFileSync(path.join(__dirname, "accounts.json"), "utf8")))
  .filter(([k]) => !k.startsWith("_")));
// A small real JPEG for the Snap journey (48×36, a tick and a box). The server's read-back is a stand-in anyway.
const SNAP_PHOTO = path.join(__dirname, "snap-photo.jpg");

const test = base.test.extend({
  // Which server this project talks to (playwright.config.js): a Next Box at home, or one at a hosting company.
  hosted: [false, { option: true }],

  // Like the Python suite's no_real_printer and no_real_networks: a request for anything but the test server (a
  // font, an update check, an analytics call someone adds one day) is refused, and the test that made it fails.
  // An error thrown on the page fails the test too, unless the test said it was going to cause one
  // (pageErrors.allow(/words in it/), for the spec that tries the error net on purpose).
  pageErrors: async ({}, use) => {
    const allowed = [];
    await use({ allow: (re) => allowed.push(re), allowed });
  },
  page: async ({ page, baseURL, pageErrors }, use) => {
    const origin = new URL(String(baseURL)).origin;
    const outside = [], thrown = [];
    await page.route("**/*", (route) => {
      const url = route.request().url();
      if (url.startsWith(origin + "/") || url.startsWith("data:") || url.startsWith("blob:")) return route.continue();
      outside.push(url);
      return route.abort("blockedbyclient");
    });
    page.on("pageerror", (e) => thrown.push(String(e)));
    await use(page);
    base.expect(outside, "requests that tried to leave the test server").toEqual([]);
    base.expect(thrown.filter((m) => !pageErrors.allowed.some((re) => re.test(m))), "errors thrown on the page").toEqual([]);
  },
});

async function signIn(page, name) {
  await page.goto("/app/");
  await page.fill("#user", name);
  await page.fill("#pass", ACCOUNTS[name].password);
  await page.click("#loginForm button[type=submit]");
  await base.expect(page.locator("#appShell")).toBeVisible();
}

// The round button, top right → Sign out. Back on the sign-in screen, ready for the next person. Signing out
// loads the page again (app.js startOver), and the sign-in screen shows a moment before that reload starts, so
// wait for the reload itself: a page.goto right after would otherwise race it ("interrupted by another navigation").
async function signOut(page) {
  await page.click("#meBtn");
  await base.expect(page.locator("#meDialog")).toHaveAttribute("open", "");
  const reloaded = page.waitForEvent("load");
  await page.click("#meDialog [data-me=signout]");
  await reloaded;
  await base.expect(page.locator("#login")).toBeVisible();
}

// The top bar's tab. The screen is a <section> with the same id, shown with class "on".
async function openTab(page, tab) {
  await page.click(`#topnav button[data-tab=${tab}]`);
  await base.expect(page.locator(`section#${tab}`)).toHaveClass(/\bon\b/);
}

const toast = (page) => page.locator("#toastText");

// The hosted sentence as the app has it (app.js PRINT_AWAY_HOSTED, pinned equal to jobs.PRINT_AWAY_HOSTED by
// tests/test_hosted.py), read from the page so the specs never carry a stale copy.
async function hostedSentence(page) {
  const words = await page.evaluate(() => PRINT_AWAY_HOSTED);
  base.expect(words).toMatch(/runs online/);
  return words;
}

// A picture really came back from the server (not a broken image).
const loaded = (img) => base.expect.poll(() => img.evaluate((el) => el.complete && el.naturalWidth > 0)).toBe(true);

module.exports = { test, expect: base.expect, ACCOUNTS, SNAP_PHOTO, signIn, signOut, openTab, toast, hostedSentence, loaded };
