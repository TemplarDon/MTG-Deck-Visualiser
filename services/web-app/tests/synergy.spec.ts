import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";

// The mock's deck (real analysis of the Korvold sample). Read here so the tests follow the data, not a copy of it.
const deck = JSON.parse(readFileSync(join(__dirname, "..", "mock", "data", "deck-1.json"), "utf8"));
const analysis = deck.analysis;
const cardId = (name: string) => analysis.cards.find((c: { name: string }) => c.name === name).oracle_id;

async function openSynergy(page: import("@playwright/test").Page, query = "") {
  await page.goto(`/decks/1/synergy${query}`);
  await expect(page.getByRole("heading", { level: 1, name: "Synergy" })).toBeVisible();
}

test("a keyword picked on Balance stays in the Keyword chip on Themes", async ({ page }) => {
  await openSynergy(page);
  await page.getByRole("button", { name: /^Sacrificing/ }).click();
  await page.getByRole("tab", { name: "Themes" }).click();
  await expect(page).toHaveURL(/view=themes/);
  await expect(page).toHaveURL(/kw=sac_trigger/);
  await expect(page.getByRole("button", { name: "Keyword: Sacrifice payoff" })).toBeVisible();
});

test("a card picked on Themes opens Focus on it from the Card chip", async ({ page }) => {
  await openSynergy(page, "?view=themes&kw=sac_trigger");
  const name = "Mayhem Devil";
  const id = cardId(name);
  const panel = page.getByRole("complementary", { name: "Theme details" });
  await panel.getByRole("button", { name }).first().click();
  await expect(page).toHaveURL(new RegExp(`card=${id}`));
  await page.getByRole("button", { name: /^Card: / }).click();
  await expect(page).toHaveURL(/view=focus/);
  await expect(page).toHaveURL(new RegExp(`card=${id}`));
  await expect(page.getByRole("img", { name: new RegExp(`^Centre card: ${name}`) })).toBeVisible();
});

test("the Keyword chip opens Themes for a theme and the Graph lab for any other keyword", async ({ page }) => {
  const themes = new Set(analysis.themes.themes.map((t: { keyword: string }) => t.keyword));
  const other = analysis.keyword_map.keywords.find((k: { keyword: string; in_rule: boolean }) => k.in_rule && !themes.has(k.keyword));
  for (const [kw, view] of [["sac_trigger", "themes"], [other.keyword, "lab"]]) {
    await openSynergy(page, `?view=focus&kw=${kw}`);
    await page.getByRole("button", { name: /^Keyword: / }).click();
    await expect(page).toHaveURL(new RegExp(`view=${view}`));
  }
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
  const balance = page.getByRole("tab", { name: "Balance" });
  await expect(balance).toHaveAttribute("aria-selected", "true");
  await balance.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Themes" })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Focus" })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowLeft");
  await expect(page.getByRole("tab", { name: "Themes" })).toHaveAttribute("aria-selected", "true");
});

test("each view fits 375 px wide without horizontal page scroll", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  for (const view of ["balance", "themes", "focus"]) {
    await openSynergy(page, `?view=${view}`);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow, `${view} view overflows`).toBeLessThanOrEqual(0);
  }
});
