// The browser tests: a real (headless) Chromium drives the web app against the throwaway Next Box that
// tests/browser/serve.py starts. Run them with scripts/browser-tests.sh. Nothing here prints or leaves this computer
// (helpers.js refuses every request that isn't for the test server).
//
// Two projects, so every spec runs twice against two servers (SPEC §35: the two ways Next Box is deployed):
//   home    serve.py            the usual Next Box on a PC at home (port 8790)
//   hosted  serve.py --hosted   a Next Box at a hosting company: no printer anywhere, the hosted words (port 8791)
// hosted.spec.js runs in the hosted project only. `scripts/browser-tests.sh --project=home` runs one of them.
// @ts-check
const path = require("path");
const { defineConfig } = require("playwright/test");

const root = path.resolve(__dirname, "..", "..");
const port = Number(process.env.NEXTBOX_BROWSER_PORT || 8790);
const hostedPort = port + 1;
const python = process.env.NEXTBOX_PYTHON || path.join(root, ".venv", "bin", "python");

const server = (p, hosted) => ({
  command: `"${python}" tests/browser/serve.py${hosted ? " --hosted" : ""}`,
  cwd: root,
  url: `http://127.0.0.1:${p}/health`,
  reuseExistingServer: false,  // always a fresh Next Box with fresh accounts
  timeout: 60_000,
  env: { NEXTBOX_BROWSER_PORT: String(p), NEXTBOX_BROWSER_HOSTED: hosted ? "1" : "" },
  stdout: "pipe",
  stderr: "pipe",
});

module.exports = defineConfig({
  testDir: __dirname,
  testMatch: /.*\.spec\.js$/,
  fullyParallel: false,
  workers: 1,  // one browser at a time: the tests share accounts and run in order
  retries: 0,
  timeout: 30_000,
  expect: { timeout: 5_000 },
  reporter: "list",
  outputDir: path.join(root, "out", "browser"),  // screenshots and traces of failures (out/ is in .gitignore)
  use: {
    browserName: "chromium",
    headless: true,
    viewport: { width: 1100, height: 900 },
    locale: "en-US",
    timezoneId: "America/New_York",
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  projects: [
    { name: "home", testIgnore: /hosted\.spec\.js$/, use: { baseURL: `http://127.0.0.1:${port}`, hosted: false } },
    { name: "hosted", use: { baseURL: `http://127.0.0.1:${hostedPort}`, hosted: true } },
  ],
  webServer: [server(port, false), server(hostedPort, true)],
});
