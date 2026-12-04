// Friends: two people become friends through a friend link, one sends a note, the other opens it and taps Print.
// This Next Box only makes previews, so Print shows the preview and the ways to put it on paper yourself; nothing is
// ever sent to a printer (SPEC §34: a note prints only when its recipient taps Print and confirms).
const { test, expect, signIn, signOut, openTab, toast, hostedSentence } = require("./helpers");

test("sam and lee become friends by link, sam sends a note, lee opens it and Print is a preview", async ({ page, hosted }) => {
  test.setTimeout(60_000);  // four sign-ins
  const prints = [];  // every request that would print a note: there must be none
  page.on("request", (r) => { if (/\/notes\/[^/]+\/print$/.test(new URL(r.url()).pathname)) prints.push(r.url()); });

  // sam's friend link carries a code (…/app/#friend=CODE).
  await signIn(page, "sam");
  await openTab(page, "friends");
  await page.click("#frSeg [data-frview=people]");
  const link = await page.locator("#frLink").inputValue();
  const code = link.match(/#friend=([A-Z0-9]+)$/)[1];
  await signOut(page);

  // lee opens the link: "Add sam as a friend?" → Add friend. The request goes to sam.
  await signIn(page, "lee");
  await page.goto(`/app/#friend=${code}`);
  const ask = page.locator("#frAskDialog");
  await expect(ask).toHaveAttribute("open", "");
  await expect(ask.locator("#frAskTitle")).toHaveText("Add sam as a friend?");
  await ask.locator("#frAskActs button", { hasText: "Add friend" }).click();
  await expect(ask).not.toHaveAttribute("open", "");
  await expect(toast(page)).toHaveText("Request sent. They'll see it in Friends.");
  await signOut(page);

  // sam accepts, then writes lee a note.
  await signIn(page, "sam");
  await openTab(page, "friends");
  await expect(page.locator("#frReqNoteText")).toHaveText("lee wants to be friends.");
  await page.click("#frReqNoteGo");
  await page.click("#frReqs [data-fr-accept=lee]");
  await expect(toast(page)).toHaveText("You and lee are friends now.");
  await expect(page.locator("#frList")).toContainText("lee");
  await page.click("#frNew");
  const compose = page.locator("#composeDialog");
  await expect(compose).toHaveAttribute("open", "");
  await page.fill("#composeText", "Soup is on the stove. Eat before 7!");
  await expect(compose.locator("#composeTo [data-cto=lee]")).toHaveAttribute("aria-pressed", "true");  // the one friend is picked
  await expect(page.locator("#composeSend")).toHaveText("Send to lee");
  await page.click("#composeSend");
  await expect(compose).not.toHaveAttribute("open", "");
  await expect(toast(page)).toHaveText("Sent to lee.");
  await signOut(page);

  // lee finds the note, watches it and taps Print: a preview, with Print on paper and Save label image to do the rest.
  await signIn(page, "lee");
  await openTab(page, "friends");
  await expect(page.locator("#frWatchCard")).toBeVisible();
  await expect(page.locator("#frWatchHead")).toHaveText("1 new note");
  await expect(page.locator("#frWatchSub")).toHaveText("From sam.");
  await page.click("#frWatch");
  const feed = page.locator("#feedDialog");
  await expect(feed).toHaveAttribute("open", "");
  const card = feed.locator(".fcard[data-id]").first();
  await expect(card).toContainText("Soup is on the stove. Eat before 7!");
  await expect(card).toContainText("sam");
  await card.locator("[data-fa=print]").click();
  const print = page.locator("#frPrintDialog");
  await expect(print).toHaveAttribute("open", "");
  await expect(print.locator("#frPrintTitle")).toHaveText("Print sam's note");
  const why = hosted ? await hostedSentence(page) : "This Next Box makes previews only for now.";
  await expect(print.locator("#frPrintSay")).toHaveText(`Preview only: ${why}`);
  await expect(print.locator("#frPrintRow")).toBeHidden();  // nothing here can send it to a printer
  await expect(print.locator("#frPrintPaper a[data-paper-link]")).toHaveText("Print on paper");
  await expect(print.locator("#frPrintPaper a[download]")).toBeVisible();  // Save label image
  const img = print.locator("#frPrintImg");
  await expect.poll(() => img.evaluate((el) => el.complete && el.naturalWidth > 0)).toBe(true);
  await page.click("#frPrintClose");
  await expect(print).not.toHaveAttribute("open", "");
  expect(prints, "requests that would print the note").toEqual([]);
});
