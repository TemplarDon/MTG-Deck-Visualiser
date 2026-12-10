// Screenshots of the Graph lab on the real deck. Run from web/: pnpm exec node tests-live/shot-lab.mjs <deckId>
import { chromium } from "@playwright/test";
const browser = await chromium.launch({ args: ["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist"] });
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2 });
const go = async () => { await page.goto(`http://127.0.0.1:3000/decks/${process.argv[2]}/synergy?view=lab`, { waitUntil: "load" }); await page.waitForTimeout(6000); };
await go();
await page.screenshot({ path: "../docs/screenshots/ui-lab-2d-cards.png" });
await page.getByRole("button", { name: "Keywords", exact: true }).click();
await page.waitForTimeout(5000);
await page.screenshot({ path: "../docs/screenshots/ui-lab-2d-keywords.png" });
await page.getByRole("button", { name: "Cards", exact: true }).click();
await page.getByRole("button", { name: "3D", exact: true }).click();
await page.waitForTimeout(8000);
await page.screenshot({ path: "../docs/screenshots/ui-lab-3d-cards.png" });
await browser.close();
