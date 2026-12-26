import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

// Expected values come from the same mock file the mock API serves for /decks/1/suggestions.
type Card = { oracle_id: string; name: string; themes: string[] };
const data: {
  gaps: { title: string; reason: string; cards: Card[] }[];
  categories: { id: string; name: string; cards: Card[] }[];
  cuts: { oracle_id: string; name: string; reason: string }[];
} = JSON.parse(readFileSync(path.join(__dirname, "../mock/data/suggestions.json"), "utf8"));

const [gap] = data.gaps;
const [cut] = data.cuts;
const trial = (page: Page) => page.getByRole("complementary", { name: "Trial list" });
const tile = (page: Page, name: string) => page.getByRole("article", { name, exact: true }).first();

test.beforeEach(async ({ page }) => {
  await page.goto("/decks/1");
  await page.getByRole("navigation", { name: "This deck" }).getByRole("link", { name: "Suggestions" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Suggestions" })).toBeVisible();
});

test("the gaps say what is short and list cards to add", async ({ page }) => {
  const section = page.getByRole("region", { name: gap.title, exact: true });
  await expect(section.getByRole("heading", { name: gap.title })).toBeVisible();
  await expect(section).toContainText(gap.reason);
  await expect(section.getByRole("article")).toHaveCount(gap.cards.length);
  await expect(section.getByRole("article").first()).toContainText(gap.cards[0].name);
});

test("a category shows its own cards with the themes they support", async ({ page }) => {
  const removal = data.categories.find((c) => c.id === "removal")!;
  await page.getByRole("button", { name: "Removal", exact: true }).click();
  const section = page.getByRole("region", { name: "Removal", exact: true });
  await expect(section.getByRole("article")).toHaveCount(removal.cards.length);
  await expect(section.getByRole("article").first()).toContainText(removal.cards[0].themes.join(" · "));
  await expect(page.getByRole("region", { name: gap.title, exact: true })).toHaveCount(0);
});

test("cards to cut are a separate list, not tied to a card to add", async ({ page }) => {
  await page.getByRole("button", { name: "Cards to cut" }).click();
  const section = page.getByRole("region", { name: "Cards to cut" });
  await expect(section.getByRole("article")).toHaveCount(data.cuts.length);
  await expect(section.getByRole("article").first()).toContainText(cut.reason);
  // Cutting alone works: nothing has to be added for it.
  await tile(page, cut.name).getByRole("button").click();
  await expect(trial(page)).toContainText("Cut (1)");
  await expect(trial(page)).not.toContainText("Add (");
  await expect(trial(page)).toContainText("The deck has 99 cards");
});

test("the trial list shows before and after, copies the changes and survives a reload", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  const [first, second] = gap.cards;
  await tile(page, first.name).getByRole("button").click();
  await tile(page, second.name).getByRole("button").click();
  await page.getByRole("button", { name: "Cards to cut" }).click();
  await tile(page, cut.name).getByRole("button").click();

  const cards = trial(page).getByRole("row", { name: /^Cards \d/ });
  await expect(cards).toHaveText(/Cards100101/);
  await trial(page).getByRole("button", { name: "Copy the changes" }).click();
  await expect(trial(page).getByRole("status")).toContainText("Copied.");
  expect((await page.evaluate(() => navigator.clipboard.readText())).replace(/\r/g, "")).toBe(
    `Add:\n1 ${first.name}\n1 ${second.name}\n\nCut:\n1 ${cut.name}`,
  );

  await page.reload();
  await expect(trial(page)).toContainText("Add (2)");
  await trial(page).getByRole("button", { name: `Remove ${second.name} from the trial list` }).click();
  await expect(cards).toHaveText(/Cards100100/);
  await trial(page).getByRole("button", { name: "Clear" }).click();
  await expect(trial(page)).toContainText("Nothing here changes your deck.");
});

test("any deck card can be cut, but not the commander", async ({ page }) => {
  const pick = trial(page).getByLabel("Cut another card");
  await expect(pick.locator("option", { hasText: "Korvold" })).toHaveCount(0);
  await pick.selectOption({ index: 1 });
  await expect(trial(page)).toContainText("Cut (1)");
});

test("the page links to the commander on EDHREC and offers no AI controls", async ({ page }) => {
  await expect(page.getByRole("link", { name: /EDHREC/ })).toHaveAttribute("href", /^https:\/\/edhrec\.com\/route\/\?cc=Korvold/);
  await expect(page.locator("main").getByRole("button", { name: /\bAI\b/ })).toHaveCount(0);
});

test("a failed load says so and can be tried again", async ({ page }) => {
  await page.route("**/api/v1/decks/1/suggestions", (r) => r.fulfill({ status: 503, json: { error: { code: "service_unavailable", message: "The analysis service isn't answering." } } }));
  await page.reload();
  await expect(page.locator("main").getByRole("alert")).toContainText("The analysis service isn't answering.");
  await page.unroute("**/api/v1/decks/1/suggestions");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("region", { name: gap.title, exact: true })).toBeVisible();
});

test("the page does not scroll sideways at 375 px wide", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await tile(page, gap.cards[0].name).getByRole("button").click();
  await expect(trial(page)).toContainText("Add (1)");
  // The cards stay on top; the button jumps to the trial list below them.
  await page.getByRole("link", { name: "Trial list (1)" }).click();
  await expect(trial(page).getByRole("heading", { name: "Trial list" })).toBeInViewport();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});
