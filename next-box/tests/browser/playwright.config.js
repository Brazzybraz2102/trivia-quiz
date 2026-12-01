// The browser tests: a real (headless) Chromium drives the web app against the throwaway Next Box that
// tests/browser/serve.py starts. Run them with scripts/browser-tests.sh. Nothing here prints or leaves this computer
// (helpers.js refuses every request that isn't for the test server).
// @ts-check
const path = require("path");
const { defineConfig } = require("playwright/test");

const root = path.resolve(__dirname, "..", "..");
const port = Number(process.env.NEXTBOX_BROWSER_PORT || 8790);
const python = process.env.NEXTBOX_PYTHON || path.join(root, ".venv", "bin", "python");

module.exports = defineConfig({
  testDir: __dirname,
  testMatch: /.*\.spec\.js$/,
  fullyParallel: false,
  workers: 1,  // one server, one browser: the tests share accounts and run in order
  retries: 0,
  timeout: 30_000,
  expect: { timeout: 5_000 },
  reporter: "list",
  outputDir: path.join(root, "out", "browser"),  // screenshots and traces of failures (out/ is in .gitignore)
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    browserName: "chromium",
    headless: true,
    viewport: { width: 1100, height: 900 },
    locale: "en-US",
    timezoneId: "America/New_York",
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  webServer: {
    command: `"${python}" tests/browser/serve.py`,
    cwd: root,
    url: `http://127.0.0.1:${port}/health`,
    reuseExistingServer: false,  // always a fresh Next Box with fresh accounts
    timeout: 60_000,
    env: { NEXTBOX_BROWSER_PORT: String(port) },
    stdout: "pipe",
    stderr: "pipe",
  },
});
