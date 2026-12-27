import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";

// Expected values come from the files the mock API serves, so the tests follow the data.
const read = (name: string) => JSON.parse(readFileSync(join(__dirname, "..", "mock", "data", name), "utf8"));
type Row = { keyword: string; title: string; enabler_words: string; payoff_words: string; enabler_ids: string[]; payoff_ids: string[] };
const { balance, cards } = read("balance.json") as {
  balance: { rows: Row[] };
  cards: { rows: { keyword: string; enabler_ids: string[]; payoff_ids: string[] }[]; cards: { oracle_id: string; name: string; enabler_of: string[]; payoff_of: string[] }[] };
};
const suggestions = read("suggestions.json");
const deck = read("deck-1.json");
const commanders = deck.analysis.cards.filter((c: { board: string }) => c.board === "commander").map((c: { oracle_id: string }) => c.oracle_id);
const cardOf = (id: string) => cards.cards.find((c) => c.oracle_id === id)!;
const sac = balance.rows.find((r) => r.keyword === "sac_trigger")!;
const offered = cards.rows.find((r) => r.keyword === "sac_trigger")!;

const rowOf = (page: Page, title: string) => page.getByRole("group", { name: "Themes" }).getByRole("button", { name: new RegExp(`^${title}`) });
const toAdd = (page: Page) => page.getByRole("region", { name: "Cards to add" });
const tryButton = (page: Page, name: string) => toAdd(page).getByRole("button", { name: `Add ${name} on the trial list`, exact: true });

async function open(page: Page, query = "") {
  await page.goto(`/decks/1/synergy${query}`);
  await expect(rowOf(page, sac.title)).toBeVisible();
}

test("Balance opens first and shows both counts of every row, without judging them", async ({ page }) => {
  await open(page);
  await expect(page.getByRole("tab", { name: "Balance" })).toHaveAttribute("aria-selected", "true");
  const rows = page.getByRole("group", { name: "Themes" }).getByRole("button");
  await expect(rows).toHaveCount(balance.rows.length);
  for (const [i, r] of balance.rows.entries()) {
    await expect(rows.nth(i)).toContainText(r.title);
    await expect(rows.nth(i)).toContainText(`Enablers: ${r.enabler_ids.length}`);
    await expect(rows.nth(i)).toContainText(`Payoffs: ${r.payoff_ids.length}`);
  }
  await expect(page.getByRole("tabpanel")).not.toContainText(/short of|balanced|too (few|many)/i);
});

test("an old Keyword map link opens Balance", async ({ page }) => {
  await open(page, "?view=map&kw=sac_trigger");
  await expect(rowOf(page, sac.title)).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("tab", { name: "Keyword map" })).toHaveCount(0);
});

test("the player picks the side to add to, and the choice stays from row to row", async ({ page }) => {
  await open(page, "?kw=sac_trigger");
  await expect(toAdd(page).getByRole("article")).toHaveCount(3);
  await expect(toAdd(page).getByRole("article").first()).toContainText(cardOf(offered.enabler_ids[0]).name);
  await toAdd(page).getByRole("button", { name: "Payoffs" }).click();
  await expect(toAdd(page).getByRole("article").first()).toContainText(cardOf(offered.payoff_ids[0]).name);
  await toAdd(page).getByRole("button", { name: `Show all ${offered.payoff_ids.length}` }).click();
  await expect(toAdd(page).getByRole("article")).toHaveCount(offered.payoff_ids.length);
  await rowOf(page, balance.rows[0].title).click();
  await expect(toAdd(page).getByRole("button", { name: "Payoffs" })).toHaveAttribute("aria-pressed", "true");
  await expect(toAdd(page).getByRole("article")).toHaveCount(3);
});

test("trying a card counts in every row and side it fits, and lands on the Suggestions trial list", async ({ page }) => {
  await open(page, "?kw=sac_trigger");
  const card = cardOf(offered.enabler_ids[0]);
  await tryButton(page, card.name).click();
  for (const r of balance.rows) {
    const plus = (ids: string[], fits: string[]) => `${ids.length}${fits.includes(r.keyword) ? " +1" : ""}`;
    await expect(rowOf(page, r.title)).toContainText(`Enablers: ${plus(r.enabler_ids, card.enabler_of)}`);
    await expect(rowOf(page, r.title)).toContainText(`Payoffs: ${plus(r.payoff_ids, card.payoff_of)}`);
  }
  await page.getByRole("link", { name: "See before and after" }).click();
  await expect(page.getByRole("complementary", { name: "Trial list" })).toContainText(card.name);
  await page.goBack();
  await tryButton(page, card.name).click();
  await expect(rowOf(page, sac.title)).not.toContainText("+1");
});

test("cards tried and cut on Suggestions show up here", async ({ page }) => {
  const known = new Set(cards.cards.map((c) => c.oracle_id));
  const add = suggestions.categories.flatMap((c: { cards: { oracle_id: string; name: string }[] }) => c.cards)
    .find((c: { oracle_id: string }) => !known.has(c.oracle_id));
  const cut = sac.payoff_ids.find((id) => !commanders.includes(id))!; // a commander can't be cut
  await page.addInitScript(([a, c]) => localStorage.setItem("suggestions-trial-1", JSON.stringify({
    add: [{ oracle_id: a, name: "Added" }], cut: [{ oracle_id: c, name: "Cut" }],
  })), [add.oracle_id, cut]);
  await open(page);
  await expect(rowOf(page, balance.rows[0].title)).toContainText(`Payoffs: ${balance.rows[0].payoff_ids.length} +1`);
  await expect(rowOf(page, sac.title)).toContainText(`Payoffs: ${sac.payoff_ids.length} −1`);
  await expect(page.getByText("2 cards on your trial list.")).toBeVisible();
});

test("the deck's own cards are listed on both sides, and one opens in Focus", async ({ page }) => {
  await open(page, "?kw=sac_trigger");
  const mine = page.getByRole("region", { name: "Payoffs in the deck" });
  await expect(mine.getByRole("button")).toHaveCount(sac.payoff_ids.length);
  await mine.getByRole("button", { name: /^Mayhem Devil/ }).click();
  await expect(page).toHaveURL(/view=focus/);
  await expect(page.getByRole("img", { name: /^Centre card: Mayhem Devil/ })).toBeVisible();
});

test("deck cards show how strongly they link to the other side, when the links have a strength", async ({ page }) => {
  await open(page, "?kw=sac_trigger");
  await expect(page.getByText(/how strongly a card links/)).toHaveCount(0); // the sample deck is from before strengths
  const edges = deck.analysis.edges.map((e: object) => ({ ...e, strength: 40 }));
  await page.route("**/api/v1/decks/1", (route) => route.fulfill({ json: { ...deck, analysis: { ...deck.analysis, edges } } }));
  await open(page, "?kw=sac_trigger");
  await expect(page.getByRole("region", { name: "Enablers in the deck" }).getByRole("button").first()).toContainText("40");
  await expect(page.getByText(/how strongly a card links/)).toBeVisible();
});

test("a side without cards says so", async ({ page }) => {
  const empty = balance.rows.find((r) => !r.payoff_ids.length)!;
  await page.route("**/balance/cards*", (route) => route.fulfill({
    json: { ...cards, rows: cards.rows.map((r) => ({ ...r, payoff_ids: [] })) },
  }));
  await open(page, `?kw=${empty.keyword}`);
  await expect(page.getByRole("region", { name: "Payoffs in the deck" })).toContainText("None in the deck.");
  await toAdd(page).getByRole("button", { name: "Payoffs" }).click();
  await expect(toAdd(page)).toContainText("No payoffs found for this theme.");
});

test("the counts work without the cards to add, which can be asked for again", async ({ page }) => {
  let fail = true;
  await page.route("**/balance/cards*", (route) => (fail
    ? route.fulfill({ status: 503, json: { error: { code: "service_unavailable", message: "The analysis service is not answering." } } })
    : route.continue()));
  await open(page, "?kw=sac_trigger");
  await expect(toAdd(page)).toContainText("Couldn't load cards to add");
  await expect(page.getByRole("region", { name: "Enablers in the deck" }).getByRole("button")).toHaveCount(sac.enabler_ids.length);
  fail = false;
  await toAdd(page).getByRole("button", { name: /again|retry/i }).click();
  await expect(toAdd(page).getByRole("article")).toHaveCount(3);
});

test("a deck without rows gets a message", async ({ page }) => {
  await page.route("**/decks/1/balance", (route) => route.fulfill({ json: { deck_version_id: 1, rows: [], not_compared: ["Theft"] } }));
  await page.goto("/decks/1/synergy");
  await expect(page.getByText(/no theme with separate enablers and payoffs/)).toBeVisible();
});
