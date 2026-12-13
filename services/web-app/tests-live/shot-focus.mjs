// Focus with card insight on the real deck. Run from web/: pnpm exec node tests-live/shot-focus.mjs <deckId>
import { chromium } from "@playwright/test";
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 1300 }, deviceScaleFactor: 2 });
await page.goto(`http://127.0.0.1:3000/decks/${process.argv[2]}/synergy?view=focus`, { waitUntil: "load" });
await page.waitForTimeout(7000);
await page.screenshot({ path: "../../docs/screenshots/ui-focus-insight.png" });
await browser.close();
