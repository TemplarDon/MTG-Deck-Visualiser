import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";

// The mock's deck (real analysis of the Korvold sample). Read here so the tests follow the data, not a copy of it.
const deck = JSON.parse(readFileSync(join(__dirname, "..", "mock", "data", "deck-1.json"), "utf8"));
const analysis = deck.analysis;
const themes: { keyword: string; card_count: number; core_ids: string[]; bridge_ids: string[] }[] = analysis.themes.themes;
const keywordName = (id: string) => analysis.keywords.find((k: { id: string }) => k.id === id).name;
const cardById = (id: string) => analysis.cards.find((c: { oracle_id: string }) => c.oracle_id === id);
const cardId = (name: string) => analysis.cards.find((c: { name: string }) => c.name === name).oracle_id;

/** Escapes text for use inside a RegExp. */
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

type Partner = { id: string; keyword: string };

/** Linked cards of a card, each with the keyword that links it (edges are symmetric, so either end counts). */
function partnersOf(id: string): Partner[] {
  const out: Partner[] = [];
  for (const e of analysis.edges as { a: string; b: string; keyword_a: string; keyword_b: string }[]) {
    if (e.a !== id && e.b !== id) continue;
    out.push(e.a === id ? { id: e.b, keyword: e.keyword_a } : { id: e.a, keyword: e.keyword_b });
  }
  return out;
}

/** The first card with at least one partner outside one of its keyword groups, so a pill filter has something to remove. */
function cardWithTwoGroups(): { id: string; keyword: string; outside: string } {
  for (const c of analysis.cards as { oracle_id: string; board: string; group: string }[]) {
    if (c.board === "maybe" || c.group === "Land") continue;
    const partners = partnersOf(c.oracle_id);
    const keywords = [...new Set(partners.map((p) => p.keyword))];
    if (keywords.length < 2) continue;
    const keyword = keywords[0];
    const inKeyword = new Set(partners.filter((p) => p.keyword === keyword).map((p) => p.id));
    const outside = partners.find((p) => !inKeyword.has(p.id));
    if (outside) return { id: c.oracle_id, keyword, outside: outside.id };
  }
  throw new Error("the mock deck has no card with two keyword groups");
}

async function openView(page: import("@playwright/test").Page, query: string) {
  await page.goto(`/decks/1/synergy${query}`);
  await expect(page.getByRole("heading", { level: 1, name: "Synergy" })).toBeVisible();
}

/** The React Flow node wrapper that contains the button with this accessible name. */
const nodeFor = (page: import("@playwright/test").Page, name: string) =>
  page.locator(".react-flow__node").filter({ has: page.getByRole("button", { name, exact: true }) });

test.describe("Themes", () => {
  test("a hub per theme, named in full", async ({ page }) => {
    await openView(page, "?view=themes");
    for (const t of themes) {
      const name = keywordName(t.keyword);
      await expect(page.getByRole("button", { name: `${name}, ${t.card_count} cards`, exact: true })).toBeVisible();
    }
  });

  test("selecting a hub fades a card outside it and opens that theme's panel", async ({ page }) => {
    // Start with no theme selected so the whole graph is in view (a selected theme zooms in, and other hubs
    // can then sit outside the visible canvas).
    await openView(page, "?view=themes");
    const hub = themes.find((t) => t.keyword === "sac_outlet")!;
    const hubName = keywordName(hub.keyword);
    await page.getByRole("button", { name: `${hubName}, ${hub.card_count} cards`, exact: true }).click();
    await expect(page).toHaveURL(/kw=sac_outlet/);

    const inside = new Set([...hub.core_ids, ...hub.bridge_ids]);
    const outsideId = themes.flatMap((t) => t.core_ids).find((id) => !inside.has(id))!;
    const insideId = [...hub.core_ids, ...hub.bridge_ids][0];
    await expect(nodeFor(page, cardById(outsideId).name)).toHaveClass(/is-faded/);
    await expect(nodeFor(page, cardById(insideId).name)).not.toHaveClass(/is-faded/);

    const panel = page.getByRole("complementary", { name: "Theme details" });
    await expect(panel.getByRole("heading", { level: 2, name: hubName })).toBeVisible();
  });

  test("the theme canvas is a labelled figure", async ({ page }) => {
    await openView(page, "?view=themes");
    await expect(page.getByRole("figure", { name: "Theme map" })).toBeVisible();
  });
});

test.describe("Focus", () => {
  test("the centre card's full name is shown", async ({ page }) => {
    const name = "Mayhem Devil";
    await openView(page, `?view=focus&card=${cardId(name)}`);
    await expect(page.getByRole("img", { name: new RegExp(`^Centre card: ${esc(name)},`) })).toBeVisible();
    await expect(page.getByRole("heading", { level: 2, name })).toBeVisible();
  });

  test("clicking a linked card makes it the centre, and the old centre is still a linked card", async ({ page }) => {
    const centre = cardById(cardId("Mayhem Devil"));
    const partner = cardById(partnersOf(centre.oracle_id)[0].id);
    await openView(page, `?view=focus&card=${centre.oracle_id}`);

    await page.getByRole("button", { name: new RegExp(`^${esc(partner.name)}, synergy ${partner.score},`) }).click();
    await expect(page).toHaveURL(new RegExp(`card=${partner.oracle_id}`));
    await expect(page.getByRole("img", { name: new RegExp(`^Centre card: ${esc(partner.name)},`) })).toBeVisible();

    // Edges are symmetric, so the old centre links back to the new one and must appear on the ring.
    await expect(
      page.getByRole("button", { name: new RegExp(`^${esc(centre.name)}, synergy ${centre.score},`) }),
    ).toBeVisible();
  });

  test("a card with no links shows the zero-link state", async ({ page }) => {
    await openView(page, `?view=focus&card=${cardId("Elvish Mystic")}`);
    await expect(page.getByText("No synergy links", { exact: true })).toBeVisible();
  });

  test("a Linked through pill filters the ring to that group", async ({ page }) => {
    const { id, keyword, outside } = cardWithTwoGroups();
    const kwName = keywordName(keyword);
    await openView(page, `?view=focus&card=${id}`);

    // The pill reads "<keyword> <arrow> <partner keywords> <count>".
    const pill = page.locator("aside").getByRole("button", { name: new RegExp(`^${esc(kwName)}\\s*([→←+].*)?\\d+$`) });
    await pill.click();
    await expect(pill).toHaveAttribute("aria-pressed", "true");

    // The card linked only through another keyword leaves the ring (it fades out first, so allow a moment).
    const outsideCard = cardById(outside);
    await expect(page.getByRole("button", { name: new RegExp(`^${esc(outsideCard.name)}, synergy ${outsideCard.score},`) })).toHaveCount(0);
    const inGroup = partnersOf(id).find((p) => p.keyword === keyword)!;
    const member = cardById(inGroup.id);
    await expect(page.getByRole("button", { name: new RegExp(`^${esc(member.name)}, synergy ${member.score},`) })).toBeVisible();
  });
});

test("each new view fits 375 px wide without horizontal page scroll", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  for (const view of ["themes", "focus"]) {
    await openView(page, `?view=${view}`);
    await expect(page.locator(".react-flow").first()).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow, `${view} view overflows`).toBeLessThanOrEqual(0);
  }
});

test("Focus shows the centre card's insight and what each keyword links to", async ({ page }) => {
  const { id: centre, keyword } = cardWithTwoGroups();
  await openView(page, `?view=focus&card=${encodeURIComponent(centre)}`);
  // Insight in the side panel: the keyword tags section and a link to the full page.
  await expect(page.getByText("Keyword tags", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Full card insight →" })).toHaveAttribute(
    "href",
    `/decks/1/cards/${encodeURIComponent(centre)}`,
  );
  // The centre card lists its own keywords.
  await expect(page.getByLabel("Keywords on this card")).toBeVisible();
  // Each arc label names the partner keywords it pairs with (an arrow or + then names).
  const label = page.getByRole("button", { name: new RegExp(`^${esc(keywordName(keyword))} [→←+] .+, \\d+ cards$`) });
  await expect(label).toBeVisible();
});
