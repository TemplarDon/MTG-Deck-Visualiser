import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

// Expected values come from the same mock file the mock API serves for /decks/1.
type MockCard = { name: string; score: number; badges: string[]; tags: { keyword: string }[]; group: string };
type MockDeck = {
  name: string;
  analysis: {
    stats: { total_cards: number };
    bracket: { estimate: number };
    power: { score: number };
    cards: MockCard[];
    keywords: { id: string; name: string }[];
  };
};

const deck: MockDeck = JSON.parse(readFileSync(path.join(__dirname, "../mock/data/deck-1.json"), "utf8"));
const analysis = deck.analysis;

test("summary tiles show the card total, the bracket and the power score", async ({ page }) => {
  await page.goto("/decks/1");
  await expect(page.getByRole("heading", { level: 1, name: deck.name })).toBeVisible();
  await expect(page.getByTestId("tile-cards")).toContainText(`${analysis.stats.total_cards} / 100`);
  await expect(page.getByTestId("tile-bracket")).toContainText(`B${analysis.bracket.estimate}`);
  await expect(page.getByTestId("tile-power")).toContainText(analysis.power.score.toFixed(1));
});

test("the deck shows its themes as shares, with the rest on demand", async ({ page }) => {
  await page.goto("/decks/1");
  const themes = page.getByTestId("deck-themes");
  await expect(themes.locator("summary")).toContainText("Aristocrats 40%");
  await themes.locator("summary").click();
  await expect(themes.getByRole("row", { name: /Graveyard 10% 8/ })).toBeVisible();
});

test("changing the target bracket saves it and the bracket tile says it is over", async ({ page }) => {
  await page.goto("/decks/1");
  const target = page.getByRole("button", { name: "Bracket 2, Battlecruiser" });
  const [request] = await Promise.all([
    page.waitForRequest((r) => r.method() === "PUT" && r.url().includes("/api/v1/decks/1/intent")),
    target.click(),
  ]);
  expect(request.postDataJSON()).toMatchObject({ target_bracket: 2 });
  await expect(target).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("tile-bracket")).toContainText(
    `You aim for 2 · ${analysis.bracket.estimate - 2} over`,
  );
});

test("selecting a card with a Game Changer badge opens the side panel with its synergy score", async ({ page }) => {
  await page.goto("/decks/1");
  const card = analysis.cards.find((c) => c.badges.includes("GC")) ?? analysis.cards[0];
  const stacks = page.getByRole("region", { name: "Cards" });
  // Piled cards show only their top strip, so click there.
  await stacks.getByRole("button", { name: card.name }).click({ position: { x: 40, y: 12 } });

  const side = page.getByRole("complementary", { name: "Side panel" });
  await expect(side.getByRole("heading", { level: 2, name: card.name })).toBeVisible();
  await expect(side.getByTestId("synergy-score")).toHaveText(String(card.score));
});

test("grouping by keyword changes the stack headings", async ({ page }) => {
  await page.goto("/decks/1");
  const stacks = page.getByRole("region", { name: "Cards" });
  await expect(stacks.getByRole("heading", { level: 3, name: "Creature", exact: true })).toBeVisible();

  const tagged = analysis.cards.find((c) => c.tags.length > 0 && c.group !== "Commander");
  const keyword = analysis.keywords.find((k) => k.id === tagged?.tags[0].keyword);
  expect(keyword).toBeDefined();

  await page.getByRole("group", { name: "Group by" }).getByRole("button", { name: "Keyword", exact: true }).click();
  await expect(stacks.getByRole("heading", { level: 3, name: keyword?.name ?? "", exact: true })).toBeVisible();
  await expect(stacks.getByRole("heading", { level: 3, name: "Creature", exact: true })).toHaveCount(0);
});

test("the page has no horizontal scroll at 375 px wide", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await page.goto("/decks/1");
  await expect(page.getByRole("heading", { level: 1, name: deck.name })).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});

test("the view switch shows full card images with alt text and keeps the stack headings and card panel", async ({ page }) => {
  await page.goto("/decks/1?view=list");
  const stacks = page.getByRole("region", { name: "Cards" });
  await expect(page.getByRole("button", { name: "List", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(stacks.locator("[data-testid=card-face]")).toHaveCount(0);

  await page.getByRole("button", { name: "Cards", exact: true }).click();
  await expect(page).toHaveURL(/view=cards/);
  const faces = stacks.locator("[data-testid=card-face]");
  await expect(faces.first()).toBeVisible();
  const withImage = stacks.locator("[data-testid=card-face] img");
  expect(await withImage.count()).toBeGreaterThan(0);
  for (const alt of await withImage.evaluateAll((els) => els.map((e) => e.getAttribute("alt")))) {
    expect(alt).toBeTruthy();
  }
  const first = withImage.first();
  await expect(first).toHaveAttribute("loading", /eager|lazy/);
  await expect(first).toHaveAttribute("width", "488");

  // Same stack headings.
  await expect(stacks.getByRole("heading", { level: 3, name: "Creature", exact: true })).toBeVisible();

  // Clicking a card opens the side panel.
  const name = await first.getAttribute("alt");
  await stacks.getByRole("button", { name: name!, exact: false }).first().click({ position: { x: 40, y: 12 } });
  await expect(page.getByRole("complementary", { name: "Side panel" }).getByRole("heading", { level: 2 })).toBeVisible();

  // Size choice is remembered; the view survives a reload through the URL.
  await page.getByRole("button", { name: /Card size L/ }).click();
  await page.reload();
  await expect(page.getByRole("button", { name: "Cards", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("button", { name: /Card size L/ })).toHaveAttribute("aria-pressed", "true");
});

test("a card image that fails to load is replaced by a name tile", async ({ page }) => {
  await page.route("https://cards.scryfall.io/**", (route) => route.abort());
  await page.goto("/decks/1?view=cards");
  const stacks = page.getByRole("region", { name: "Cards" });
  await expect(stacks.locator("[data-testid=card-fallback]").first()).toBeVisible();
});

test("with reduced motion the numbers show at once and nothing animates", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/decks/1");
  await expect(page.getByTestId("tile-power")).toBeVisible();
  expect(await page.getByTestId("tile-power").innerText()).toContain(analysis.power.score.toFixed(1));
  expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
});

test("an infinite combo carries an Infinite badge in the bracket check", async ({ page }) => {
  await page.goto("/decks/1");
  const side = page.getByRole("complementary", { name: "Side panel" });
  await expect(side.getByText("∞ Infinite", { exact: true }).first()).toBeVisible();
});

test("maybeboard and sideboard cards are listed apart and left out of the counts", async ({ page }) => {
  const cards = analysis.cards as (MockCard & { board: string; qty: number })[];
  const aside = cards.filter((c) => c.board === "maybe");
  const counted = cards.filter((c) => c.board !== "maybe").reduce((n, c) => n + c.qty, 0);
  await page.goto("/decks/1?view=list");

  await expect(page.getByTestId("tile-cards")).toContainText(`${counted} / 100`);
  const apart = page.getByTestId("aside-cards");
  await expect(apart.getByRole("heading", { level: 3, name: "Maybeboard and sideboard" })).toBeVisible();
  for (const c of aside) {
    await expect(apart.getByRole("button", { name: c.name })).toBeVisible();
    // Only there: not in the deck's own type stacks as well.
    await expect(page.getByRole("region", { name: "Cards" }).getByRole("button", { name: c.name })).toHaveCount(1);
  }

  await expect(apart).not.toContainText("Synergy ");

  await apart.getByRole("button", { name: aside[0].name }).click();
  const panel = page.getByRole("complementary", { name: "Side panel" });
  await expect(panel.getByText("not part of the deck")).toBeVisible();
  await expect(panel.getByTestId("synergy-score")).toHaveCount(0);
  await expect(panel.getByRole("link", { name: /Focus graph/ })).toHaveCount(0);
});

test("the commander has its own section and is in no other stack", async ({ page }) => {
  await page.goto("/decks/1");
  const commander = analysis.cards.find((c) => c.group === "Commander")!;
  await expect(page.getByTestId("commander-section").getByRole("button", { name: commander.name })).toBeVisible();
  await expect(page.getByRole("region", { name: "Cards" }).getByRole("button", { name: commander.name })).toHaveCount(1);
});

test("a stack collapses, stays collapsed after a reload, and opens from the stack list", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await page.goto("/decks/1");
  const stacks = page.getByRole("region", { name: "Cards" });
  const toggle = stacks.getByRole("heading", { level: 3, name: "Creature", exact: true }).getByRole("button");
  const cards = page.locator("#stack-Creature [data-testid=card-tile]");
  await expect(cards.first()).toBeVisible();

  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await expect(cards).toHaveCount(0);
  await page.reload();
  await expect(toggle).toHaveAttribute("aria-expanded", "false");

  const list = page.getByRole("navigation", { name: "Stacks" });
  await list.getByRole("button", { name: /^Creature/ }).click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");

  await list.getByRole("button", { name: "Collapse all" }).click();
  // Left: the commander, and the set-aside cards in their own section below.
  const aside = (analysis.cards as (MockCard & { board: string })[]).filter((c) => c.board === "maybe").length;
  await expect(stacks.locator("[data-testid=card-tile]")).toHaveCount(1 + aside);
  await list.getByRole("button", { name: "Expand all" }).click();
  await expect(cards.first()).toBeVisible();
});

test("hovering a piled card slides the cards below it out of the way", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await page.goto("/decks/1");
  const cards = page.locator("#stack-Creature [data-testid=card-tile]");
  const top = async (i: number) => (await cards.nth(i).boundingBox())!.y;
  const height = (await cards.first().boundingBox())!.height;
  // Piled: the second card starts well inside the first.
  expect((await top(1)) - (await top(0))).toBeLessThan(height / 4);
  await cards.first().hover({ position: { x: 40, y: 12 } });
  await expect.poll(async () => (await top(1)) - (await top(0))).toBeGreaterThan(height * 0.95);
});

test("cards can be grouped by the source site's categories", async ({ page }) => {
  await page.route("**/api/v1/decks/1", async (route) => {
    const body = await (await route.fetch()).json();
    body.analysis.cards.forEach((c: { categories?: string[] }, i: number) => {
      if (i % 2 === 0) c.categories = ["Ramp", "Other category"];
    });
    await route.fulfill({ json: body });
  });
  await page.goto("/decks/1");
  const stacks = page.getByRole("region", { name: "Cards" });
  await page.getByRole("group", { name: "Group by" }).getByRole("button", { name: "Category" }).click();
  await expect(stacks.getByRole("heading", { level: 3, name: "Ramp", exact: true })).toBeVisible();
  await expect(stacks.getByRole("heading", { level: 3, name: "No category", exact: true })).toBeVisible();
});
