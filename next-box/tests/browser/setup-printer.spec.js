// Set up a printer → "A printer this computer can already print to" (SPEC §14, System printers), and Print from this
// device (§21, the label-size PDF). At home, serve.py's stand-in CUPS (FakeCups: a Brother QL-1110NWB over AirPrint,
// an office printer, and a Canon on the network that isn't set up yet) answers; the real CUPS is never asked, and
// lp and lpadmin are refused. Hosted, there's no such choice at all, and Print from this device is the main button.
// Nothing is ever sent to a printer: the test print is never pressed (it would ask "Send this to the printer?"
// first, and this Next Box only makes previews anyway).
const { test, expect, signIn, openTab, toast, hostedSentence } = require("./helpers");

// Every request that would print (a test print, a label) or change this computer's printers: there must be none.
function watchPrints(page) {
  const prints = [];
  page.on("request", (r) => {
    const { pathname, search } = new URL(r.url());
    if (r.method() !== "POST") return;
    if (/\/test$/.test(pathname) && !/dry_run=true/.test(search)) prints.push(r.url());               // a test print
    const body = /^\/print\//.test(pathname) ? r.postDataJSON() || {} : {};
    if (body.confirm === true || body.dry_run === false) prints.push(r.url());                          // a real label
  });
  return prints;
}

// A GET from the page itself, with its sign-in, as a tap on the link would make it.
const inPage = (page, url) => page.evaluate(async (u) => {
  const r = await fetch(u, { credentials: "same-origin" });
  const text = new TextDecoder("latin1").decode(await r.arrayBuffer());
  return { status: r.status, type: r.headers.get("content-type"), disposition: r.headers.get("content-disposition"),
           start: r.headers.get("content-type") === "application/pdf" ? text.slice(0, 5) : text };
}, url);

test("a printer this computer can print to: pick it, the paper and style it said it has, name it, saved; nothing prints", async ({ page, hosted }) => {
  test.skip(hosted, "a hosted Next Box has no printers of its own (the hosted test below)");
  const prints = watchPrints(page);
  page.on("dialog", (d) => d.accept());  // Remove asks first
  await signIn(page, "boss");
  await openTab(page, "admin");
  await page.click("#prAdd");
  const dlg = page.locator("#pwDialog");
  await expect(dlg).toHaveAttribute("open", "");
  await expect(page.locator("#pwTitle")).toHaveText("What kind of printer?");
  // The recommended way first; the label and receipt printers Next Box talks to itself are tucked away.
  const system = dlg.locator("[data-pw-kind=system]");
  await expect(system).toContainText("A printer this computer can already print to (recommended)");
  await expect(dlg.locator("#pwOtherKinds")).not.toHaveAttribute("open", "");
  await expect(dlg.locator("#pwOtherKinds summary")).toHaveText("Other printers (advanced)");
  await expect(dlg.locator("#pwOtherKinds [data-pw-kind=brother]")).toContainText("Brother label printer");
  await expect(dlg.locator("#pwOtherKinds [data-pw-kind=other]")).toContainText("Another label printer");

  await system.click();
  await expect(page.locator("#pwTitle")).toHaveText("Pick the printer");
  await expect(page.locator("#pwStep")).toHaveText("Step 2 of 5");
  const list = dlg.locator("#pwSys");
  await expect(list).toContainText("Found 2 printers this computer can print to. Pick yours.");
  await expect(list.locator("input[name=pwSysQueue]")).toHaveCount(2);
  await expect(list).toContainText("on the network (AirPrint)");
  await expect(list).toContainText("62 mm roll");
  // The Canon is on the network but not set up: the one-time step to add it, never done by Next Box.
  const add = dlg.locator("#pwSysAdd");
  await expect(add).toContainText("Settings → Printers");
  await expect(add.locator("code")).toHaveText("lpadmin -p Canon_TS6300_series -E -v ipps://Canon%20TS6300%20series._ipps._tcp.local/ -m everywhere");
  await dlg.locator("[data-pw=syscheck]").click();  // Check again: asks once more
  await expect(list).toContainText("Found 2 printers");
  await page.click("#pwNext");  // nothing picked yet
  await expect(page.locator("#pwDialog #pwMsg")).toHaveText("Pick a printer, or add one and tap Check again.");
  await list.locator("input[value=Brother_QL_1110NWB]").check();
  await page.click("#pwNext");

  // What the printer said, and the two questions, each picked for you from it.
  await expect(page.locator("#pwTitle")).toHaveText("Paper and style");
  await expect(page.locator("#pwStep")).toHaveText("Step 3 of 5");
  await expect(dlg.locator(".pwsays")).toContainText("It prints black only.");
  await expect(dlg.locator("input[name=pwSysMedia][value=roll_max_62x1000mm]")).toBeChecked();  // its usual: the 62 mm roll
  await expect(dlg.locator("input[name=pwSysMedia]")).toHaveCount(3);
  await expect(dlg.locator("input[name=pwSysStyle][value=thermal]")).toBeChecked();             // black dots
  await expect(dlg.locator("input[name=pwSysStyle][value=color]")).toHaveCount(0);              // it has no color
  await page.click("#pwNext");

  await expect(page.locator("#pwTitle")).toHaveText("Name it");
  await expect(page.locator("#pwNameIn")).toHaveValue("Label printer");
  await page.fill("#pwNameIn", "Kitchen QL");
  await expect(page.locator("#pwNext")).toHaveText("Save printer");
  await page.click("#pwNext");
  await expect(toast(page)).toHaveText("Printer saved");

  // Try it: the test print is there, but this Next Box only makes previews, so it can't be pressed. Never automatic.
  await expect(page.locator("#pwTitle")).toHaveText("Try it");
  await expect(dlg.locator("[data-pw=test]")).toHaveText("Print a test label");
  await expect(dlg.locator("[data-pw=test]")).toHaveAttribute("aria-disabled", "true");
  await dlg.locator("[data-pw=finish]").click();
  await expect(dlg).not.toHaveAttribute("open", "");

  const row = page.locator("#printerList [data-pid]").filter({ hasText: "Kitchen QL" });
  await expect(row).toContainText("Brother_QL_1110NWB · 62 mm roll · black dots");
  await expect(row).toContainText("A printer set up on this computer");

  // Edit opens it again at its paper, read from the printer again.
  await row.locator("[data-p=edit]").click();
  await expect(page.locator("#pwTitle")).toHaveText("Paper and style");
  await expect(dlg.locator("input[name=pwSysMedia][value=roll_max_62x1000mm]")).toBeChecked();
  await page.click("#pwClose");
  await expect(dlg).not.toHaveAttribute("open", "");

  await row.locator("[data-p=remove]").click();  // as it was, for the other specs
  await expect(toast(page)).toHaveText("Removed Kitchen QL");
  await expect(page.locator("#printerList")).toHaveText("No printers yet. Add one below.");
  expect(prints, "requests that would print").toEqual([]);
});

test("Print from this device opens the ticket as a PDF at its label's size, next to Print on paper", async ({ page, hosted }) => {
  const prints = watchPrints(page);
  await signIn(page, "sam");
  await openTab(page, "print");
  await page.fill("#text", "Feed the cat");
  await page.click("[data-act=text]");
  const result = page.locator("#printResult");
  await expect(result.locator("h2")).toHaveText("Preview ready");
  const device = result.locator("a[data-device-link]");
  await expect(device).toHaveText("Print from this device");
  await expect(device).toHaveAttribute("href", /^\/printed\/[A-Z0-9-]+\/pdf\?fit=label$/);
  await expect(device).toHaveAttribute("target", "_blank");
  await expect(result.locator("a[data-paper-link]")).toHaveText("Print on paper");
  await expect(result.locator("a[data-save-png]")).toBeVisible();
  // Hosted, it's the main print button (and comes first); at home Print on paper stays the blue one.
  await expect(device).toHaveClass(hosted ? /\bgo\b/ : /\bplain\b/);
  await expect(result.locator("a[data-paper-link]")).toHaveClass(hosted ? /\bplain\b/ : /\bgo\b/);
  const r = await inPage(page, await device.getAttribute("href"));  // what opening it gets, signed in
  expect(r.status).toBe(200);
  expect(r.type).toBe("application/pdf");
  expect(r.disposition).toMatch(/-label\.pdf"$/);
  expect(r.start).toBe("%PDF-");
  expect(prints, "requests that would print").toEqual([]);
});

test("hosted: no printer on this computer to pick, and the server won't list any", async ({ page, hosted }) => {
  test.skip(!hosted, "at home the walkthrough offers this computer's printers (the test above)");
  await signIn(page, "boss");
  const words = await hostedSentence(page);
  await openTab(page, "admin");
  await expect(page.locator("#prAddRow")).toBeHidden();
  await page.evaluate(() => openPrinterSetup({ from: "admin" }));  // as Add would, if it were there
  await expect(toast(page)).toHaveText(words);
  await expect(page.locator("#pwDialog")).not.toHaveAttribute("open", "");
  await expect(page.locator("[data-pw-kind=system]")).toHaveCount(0);
  const r = await inPage(page, "/admin/printers/system");
  expect(r.status).toBe(403);
  expect(JSON.parse(r.start).detail).toMatch(/runs online/);
});
