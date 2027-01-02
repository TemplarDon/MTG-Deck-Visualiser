import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

// The mock API (mock/server.mjs) answers /decks/1 with a finished AI pass and a ready summary.
const MOCK_API = "http://127.0.0.1:8100/api/v1";
const deck = JSON.parse(readFileSync(path.join(__dirname, "../mock/data/deck-1.json"), "utf8"));
const korvold = deck.analysis.cards.find((c: { name: string }) => c.name.startsWith("Korvold"));

test("the AI summary shows its four headings and the AI caveat", async ({ page }) => {
  await page.goto("/decks/1");
  const panel = page.getByRole("region", { name: "AI summary" });
  await expect(panel).toBeVisible();
  // The summary opens on the game plan; Read all shows every section.
  await expect(panel.getByText("Game plan.", { exact: true })).toBeVisible();
  await panel.getByRole("button", { name: /^Read all/ }).click();
  await expect(
    panel.getByText("Written by AI from the analysis above. Bracket and power are calculated by rules."),
  ).toBeVisible();
  for (const heading of ["Game plan", "How the themes fit", "Key engines and combos", "Three weak spots"]) {
    await expect(panel.getByRole("heading", { level: 3, name: heading, exact: true })).toBeVisible();
  }
});

test("Deep review shows its sections within 10 seconds", async ({ page }) => {
  await page.goto("/decks/1");
  await page.getByRole("region", { name: "AI summary" }).getByRole("button", { name: /^Read all/ }).click();
  await page.getByRole("button", { name: "Deep review (uses a larger model)" }).click();
  await expect(page.getByRole("heading", { level: 2, name: "Deep review" })).toBeVisible({ timeout: 10_000 });
  await expect(
    page.getByRole("heading", { level: 3, name: "Cuts and adds toward your target bracket", exact: true }),
  ).toBeVisible({ timeout: 10_000 });
});

test("the card panel shows the AI tag with its reason and a Card insight link", async ({ page, request }) => {
  const apiDeck = await (await request.get(`${MOCK_API}/decks/1`)).json();
  const aiTag = apiDeck.analysis.cards
    .find((c: { oracle_id: string }) => c.oracle_id === korvold.oracle_id)
    .tags.find((t: { source: string }) => t.source === "ai");
  expect(aiTag.reason).toBeTruthy();

  await page.goto("/decks/1");
  await page.getByRole("region", { name: "Cards" }).getByRole("button", { name: korvold.name }).click();

  const side = page.getByRole("complementary", { name: "Side panel" });
  await expect(side.getByRole("heading", { level: 2, name: korvold.name })).toBeVisible();
  // The AI-proposed keyword tag also reads "AI" in this panel, so take the first match (the AI source pill).
  await expect(side.getByText("AI", { exact: true }).first()).toBeVisible();
  await expect(side.getByText(aiTag.reason, { exact: true })).toBeVisible();
  await expect(side.getByRole("link", { name: "Card insight →" })).toHaveAttribute(
    "href",
    `/decks/1/cards/${korvold.oracle_id}`,
  );
});

test("no status bar is shown when the AI is ready", async ({ page }) => {
  await page.goto("/decks/1");
  await expect(page.getByRole("region", { name: "AI summary" })).toBeVisible();
  await expect(page.getByText(/AI is reading your cards|AI is off/)).toHaveCount(0);
});

test("a busy AI shows its progress line", async ({ page }) => {
  await page.route("**/api/v1/decks/1", async (route) => {
    const body = await (await route.fetch()).json();
    body.ai = { state: "running", cards_total: 92, cards_done: 40, message: null };
    await route.fulfill({ json: body });
  });
  await page.goto("/decks/1");
  await expect(page.getByText("AI is reading your cards… 40 of 92")).toBeVisible();
});

test("the Deck page with the AI panel has no horizontal scroll at 375 px wide", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await page.goto("/decks/1");
  await expect(page.getByRole("region", { name: "AI summary" })).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});
