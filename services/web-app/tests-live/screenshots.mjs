// Screenshots of the running app (docker compose up -d) into docs/screenshots.
// Run from web/:  pnpm exec node tests-live/screenshots.mjs
import { chromium } from "@playwright/test";

const base = "http://127.0.0.1:3000";
const id = (await (await fetch(base + "/api/v1/decks")).json()).decks[0].id;
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
const shots = [
  ["1-my-decks", "/"],
  ["2-import", "/import"],
  ["3-deck", `/decks/${id}`],
  ["4-synergy-balance", `/decks/${id}/synergy?view=balance`],
  ["5-synergy-themes", `/decks/${id}/synergy?view=themes`],
];
for (const [name, path] of shots) {
  await page.goto(base + path, { waitUntil: "networkidle" });
  await page.waitForTimeout(800);
  await page.screenshot({ path: `../../docs/screenshots/${name}.png`, fullPage: name === "3-deck" });
}
await browser.close();
console.log("screenshots written");
