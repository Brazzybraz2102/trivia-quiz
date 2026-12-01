// Shared by every spec: the test accounts, signing in, and the rule that nothing leaves the test server.
// @ts-check
const fs = require("fs");
const path = require("path");
const base = require("playwright/test");

const ACCOUNTS = Object.fromEntries(Object.entries(JSON.parse(fs.readFileSync(path.join(__dirname, "accounts.json"), "utf8")))
  .filter(([k]) => !k.startsWith("_")));

// Like the Python suite's no_real_printer and no_real_networks: a request for anything but the test server (a
// font, an update check, an analytics call someone adds one day) is refused, and the test that made it fails.
const test = base.test.extend({
  page: async ({ page, baseURL }, use) => {
    const origin = new URL(String(baseURL)).origin;
    const outside = [];
    await page.route("**/*", (route) => {
      const url = route.request().url();
      if (url.startsWith(origin + "/") || url.startsWith("data:") || url.startsWith("blob:")) return route.continue();
      outside.push(url);
      return route.abort("blockedbyclient");
    });
    await use(page);
    base.expect(outside, "requests that tried to leave the test server").toEqual([]);
  },
});

async function signIn(page, name) {
  await page.goto("/app/");
  await page.fill("#user", name);
  await page.fill("#pass", ACCOUNTS[name].password);
  await page.click("#loginForm button[type=submit]");
  await base.expect(page.locator("#appShell")).toBeVisible();
}

// The top bar's tab. The screen is a <section> with the same id, shown with class "on".
async function openTab(page, tab) {
  await page.click(`#topnav button[data-tab=${tab}]`);
  await base.expect(page.locator(`section#${tab}`)).toHaveClass(/\bon\b/);
}

const toast = (page) => page.locator("#toastText");

module.exports = { test, expect: base.expect, ACCOUNTS, signIn, openTab, toast };
