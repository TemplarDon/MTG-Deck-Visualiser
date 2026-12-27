// Screenshots of the UI round on the real deck. Run from web/: pnpm exec node tests-live/shots-ui2.mjs <deckId>
import { chromium } from "@playwright/test";
const id = process.argv[2];
const base = "http://127.0.0.1:3000";
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2 });
const out = [];
for (const [name, path] of [["ui-deck", `/decks/${id}`], ["ui-balance", `/decks/${id}/synergy?view=balance`],
  ["ui-themes", `/decks/${id}/synergy?view=themes`], ["ui-focus", `/decks/${id}/synergy?view=focus`]]) {
  await page.goto(base + path, { waitUntil: "load" });
  await page.waitForTimeout(3500);
  if (name === "ui-deck") { await page.mouse.wheel(0, 1300); await page.waitForTimeout(600); }
  const file = `../../docs/screenshots/${name}.png`;
  await page.screenshot({ path: file });
  out.push(file);
}
await browser.close();
console.log(out.join("\n"));
