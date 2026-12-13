// Screenshots of the Synergy tabs after the live physics settles. Run from web/: pnpm exec node tests-live/shot-physics.mjs <deckId>
import { chromium } from "@playwright/test";
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 1100 }, deviceScaleFactor: 2 });
const deck = process.argv[2];
for (const view of ["map", "themes", "focus"]) {
  await page.goto(`http://127.0.0.1:3000/decks/${deck}/synergy?view=${view}`, { waitUntil: "load" });
  await page.waitForTimeout(view === "map" ? 400 : 400);
  await page.waitForTimeout(7000);
  await page.screenshot({ path: `../../docs/screenshots/ui-physics-${view}.png` });
}
await browser.close();
