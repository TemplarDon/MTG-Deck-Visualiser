import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

// Expected values come from the same mock file the mock API serves for /decks/1 and /decks/1/cards/:oracle.
type MockCard = { oracle_id: string; name: string; score: number; tags: { source: string; reason?: string }[] };
type MockDeck = {
  analysis: { cards: MockCard[]; edges: { a: string; b: string }[] };
};

const deck: MockDeck = JSON.parse(readFileSync(path.join(__dirname, "../mock/data/deck-1.json"), "utf8"));
const cards = deck.analysis.cards;
const korvold = cards.find((c) => c.name.startsWith("Korvold"))!;
// The mock adds one AI tag to each of the first three tagged cards in memory (see mock/server.mjs), so the
// reason is not in the JSON file. Match its wording instead.
const AI_REASON = /Benefits from .+ cards in this deck\./;

/** Cards linked to Korvold in the mock edges, highest score first. */
const partners = (() => {
  const ids = new Set(deck.analysis.edges.filter((e) => e.a === korvold.oracle_id || e.b === korvold.oracle_id)
    .map((e) => (e.a === korvold.oracle_id ? e.b : e.a)));
  return cards.filter((c) => ids.has(c.oracle_id)).sort((x, y) => y.score - x.score);
})();

test("Korvold's page shows the card, its AI note, an AI tag with its reason, and the strongest partner first", async ({ page }) => {
  await page.goto(`/decks/1/cards/${korvold.oracle_id}`);
  await expect(page.getByRole("heading", { level: 1, name: korvold.name })).toBeVisible();

  await expect(page.getByText("AI note · gpt-6-luna")).toBeVisible();
  await expect(page.getByRole("region", { name: "What it does" })).toContainText("supports the deck's main themes");

  const tags = page.getByRole("region", { name: "Keyword tags" });
  // The AI-proposed keyword tag also reads "AI" here, so take the first match (the AI source pill).
  await expect(tags.getByText("AI", { exact: true }).first()).toBeVisible();
  await expect(tags.locator("q", { hasText: AI_REASON })).toBeVisible();

  const works = page.getByRole("region", { name: "Works with" });
  await expect(works.getByRole("listitem").first()).toContainText(`Synergy ${partners[0].score}`);
});

test("clicking a partner opens that card's insight page", async ({ page }) => {
  const top = partners[0];
  await page.goto(`/decks/1/cards/${korvold.oracle_id}`);
  await page.getByRole("region", { name: "Works with" }).locator("a", { hasText: top.name }).first().click();
  await expect(page).toHaveURL(new RegExp(`/decks/1/cards/${top.oracle_id}$`));
  await expect(page.getByRole("heading", { level: 1, name: top.name })).toBeVisible();
});

test("an unknown oracle id shows that the card isn't in this deck", async ({ page }) => {
  await page.goto("/decks/1/cards/00000000-0000-0000-0000-000000000000");
  await expect(page.getByText("This card isn't in this deck.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Back to the deck" })).toHaveAttribute("href", "/decks/1");
});

test("the page has no controls that change data", async ({ page }) => {
  await page.goto(`/decks/1/cards/${korvold.oracle_id}`);
  await expect(page.getByRole("heading", { level: 1, name: korvold.name })).toBeVisible();
  await expect(page.locator("main input, main textarea, main select")).toHaveCount(0);
});

test("the page does not scroll sideways at 375 px wide", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await page.goto(`/decks/1/cards/${korvold.oracle_id}`);
  await expect(page.getByRole("heading", { level: 1, name: korvold.name })).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

test("the page says why the card is an engine, what it does here and why a pair scores", async ({ page }) => {
  await page.goto(`/decks/1/cards/${korvold.oracle_id}`);
  await expect(page.getByRole("region", { name: /Engine piece|One-shot/ })).toBeVisible();
  await expect(page.getByRole("region", { name: "In this deck" })).toContainText("feeds this deck's main plan");

  const works = page.getByRole("region", { name: "Works with" });
  await works.getByRole("button", { name: `Why this score with ${partners[0].name}` }).click();
  await expect(works).toContainText("Keyword relation");
  await expect(works).toContainText("weight 2 of 3");
});
