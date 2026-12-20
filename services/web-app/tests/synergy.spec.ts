import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";

// The mock's deck (real analysis of the Korvold sample). Read here so the tests follow the data, not a copy of it.
const deck = JSON.parse(readFileSync(join(__dirname, "..", "mock", "data", "deck-1.json"), "utf8"));
const analysis = deck.analysis;
const inRule = analysis.keyword_map.keywords.filter((k: { in_rule: boolean }) => k.in_rule);
const cardId = (name: string) => analysis.cards.find((c: { name: string }) => c.name === name).oracle_id;

async function openSynergy(page: import("@playwright/test").Page, query = "") {
  await page.goto(`/decks/1/synergy${query}`);
  await expect(page.getByRole("heading", { level: 1, name: "Synergy" })).toBeVisible();
}

test("the keyword map has a node for each in-rule keyword", async ({ page }) => {
  await openSynergy(page, "?view=map");
  for (const k of inRule) {
    const def = analysis.keywords.find((d: { id: string }) => d.id === k.keyword);
    const kind = def.engine ? "engine keyword" : "support keyword";
    const ai = def.ai_generated ? ", AI-generated keyword" : "";
    await expect(
      page.getByRole("button", { name: `${def.name}, ${k.count} cards, ${kind}${ai}`, exact: true }),
    ).toBeVisible();
  }
});

test("a keyword selected on the map stays in the Keyword chip on Themes", async ({ page }) => {
  await openSynergy(page, "?view=map");
  await page.getByRole("button", { name: "Sacrifice payoff, 9 cards, engine keyword", exact: true }).click();
  const chip = page.getByRole("button", { name: "Keyword: Sacrifice payoff" });
  await expect(chip).toBeVisible();
  await page.getByRole("tab", { name: "Themes" }).click();
  await expect(page).toHaveURL(/view=themes/);
  await expect(page).toHaveURL(/kw=sac_trigger/);
  await expect(page.getByRole("button", { name: "Keyword: Sacrifice payoff" })).toBeVisible();
});

test("a card picked in the keyword panel opens Focus on it from the Card chip", async ({ page }) => {
  await openSynergy(page, "?view=map&kw=sac_trigger");
  const name = "Mayhem Devil";
  const id = cardId(name);
  const panel = page.getByRole("complementary", { name: "Keyword details" });
  await panel.getByRole("button", { name: name }).click();
  await expect(page).toHaveURL(new RegExp(`card=${id}`));
  await page.getByRole("button", { name: /^Card: / }).click();
  await expect(page).toHaveURL(/view=focus/);
  await expect(page).toHaveURL(new RegExp(`card=${id}`));
  await expect(page.getByRole("img", { name: new RegExp(`^Centre card: ${name}`) })).toBeVisible();
});

test("a card with no links shows the zero-link state in Focus", async ({ page }) => {
  // Elvish Mystic is a non-land card with no links. Maestros Theater is a land.
  for (const name of ["Elvish Mystic", "Maestros Theater"]) {
    await openSynergy(page, `?view=focus&card=${cardId(name)}`);
    await expect(page.getByText("No synergy links", { exact: true })).toBeVisible();
    await expect(
      page.getByText("None of this card's keywords appear in the rules. It may still earn its slot as a staple."),
    ).toBeVisible();
  }
});

test("the arrow keys move between the view tabs", async ({ page }) => {
  await openSynergy(page);
  const map = page.getByRole("tab", { name: "Keyword map" });
  await map.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Themes" })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Focus" })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowLeft");
  await expect(page.getByRole("tab", { name: "Themes" })).toHaveAttribute("aria-selected", "true");
});

test("each view fits 375 px wide without horizontal page scroll", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  for (const view of ["map", "themes", "focus"]) {
    await openSynergy(page, `?view=${view}`);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow, `${view} view overflows`).toBeLessThanOrEqual(0);
  }
});
