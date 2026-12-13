// Screenshot of the keyword info popup on the real deck. Run from web/: pnpm exec node tests-live/shot-info.mjs <deckId>
import { chromium } from "@playwright/test";
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
await page.goto(`http://127.0.0.1:3000/decks/${process.argv[2]}/synergy?view=themes`, { waitUntil: "load" });
await page.waitForTimeout(3000);
await page.getByRole("complementary", { name: "Theme details" }).getByRole("button", { name: /^What .+ means$/ }).first().click();
await page.waitForTimeout(400);
await page.screenshot({ path: "../../docs/screenshots/ui-keyword-info.png" });
await browser.close();
