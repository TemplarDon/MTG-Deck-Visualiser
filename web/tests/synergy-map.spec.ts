import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";

// The mock's deck (real analysis of the Korvold sample). Read here so the tests follow the data, not a copy of it.
const deck = JSON.parse(readFileSync(join(__dirname, "..", "mock", "data", "deck-1.json"), "utf8"));
const analysis = deck.analysis;
const defs: { id: string; name: string; engine: boolean; definition: string }[] = analysis.keywords;
const map = analysis.keyword_map;
const inRule: { keyword: string; count: number; in_rule: boolean }[] = map.keywords.filter(
  (k: { in_rule: boolean }) => k.in_rule,
);
const looseRule: { keyword: string; count: number }[] = map.keywords.filter((k: { in_rule: boolean }) => !k.in_rule);
const defOf = (id: string) => defs.find((d) => d.id === id)!;
const nodeFor = (page: import("@playwright/test").Page, id: string) =>
  page.locator(`.react-flow__node[data-id="${id}"]`);

async function openMap(page: import("@playwright/test").Page) {
  await page.goto("/decks/1/synergy?view=map");
  await expect(page.getByRole("heading", { level: 1, name: "Synergy" })).toBeVisible();
  await expect(page.locator(".react-flow__node").first()).toBeVisible();
}

test("every in-rule keyword is a node showing its full name", async ({ page }) => {
  await openMap(page);
  for (const k of inRule) {
    const def = defOf(k.keyword);
    const node = nodeFor(page, k.keyword);
    await expect(node).toContainText(def.name);
    await expect(node).not.toContainText(/^[A-Z]{2}$/);
  }
});

test("clicking a keyword selects it, fades a non-neighbour and opens its definition", async ({ page }) => {
  await openMap(page);
  const id = "sac_trigger";
  await nodeFor(page, id).click();

  const neighbours = new Set<string>([id]);
  for (const p of map.pairs) {
    if (p.a === id) neighbours.add(p.b);
    if (p.b === id) neighbours.add(p.a);
  }
  const far = inRule.find((k) => !neighbours.has(k.keyword));
  expect(far, "the deck needs a keyword with no pairs to sac_trigger").toBeTruthy();
  await expect(nodeFor(page, far!.keyword)).toHaveClass(/is-faded/);
  await expect(nodeFor(page, id)).not.toHaveClass(/is-faded/);

  const panel = page.getByRole("complementary", { name: "Keyword details" });
  await expect(panel.getByText(defOf(id).name, { exact: true })).toBeVisible();
  await expect(panel.getByText(defOf(id).definition, { exact: true })).toBeVisible();
});

test("Enter on a focused keyword selects it, and empty canvas clears the highlight", async ({ page }) => {
  await openMap(page);
  const far = inRule.find((k) => k.keyword !== "sac_trigger" && !map.pairs.some(
    (p: { a: string; b: string }) => (p.a === "sac_trigger" && p.b === k.keyword) || (p.b === "sac_trigger" && p.a === k.keyword),
  ))!;
  await nodeFor(page, "sac_trigger").focus();
  await page.keyboard.press("Enter");
  await expect(nodeFor(page, far.keyword)).toHaveClass(/is-faded/);

  await page.locator(".react-flow__pane").click({ position: { x: 4, y: 4 } });
  await expect(nodeFor(page, far.keyword)).not.toHaveClass(/is-faded/);
});

test("clicking a pair's weight label opens the pair panel", async ({ page }) => {
  await openMap(page);
  await nodeFor(page, "sac_outlet").click();

  const pairIndex = map.pairs.findIndex((p: { a: string; b: string }) => p.a === "sac_outlet" || p.b === "sac_outlet");
  const pair = map.pairs[pairIndex];
  const a = defOf(pair.a).name;
  const b = defOf(pair.b).name;
  await page.getByRole("button", { name: `${a} and ${b}: ${pair.weight} card pairs`, exact: true }).click();

  const panel = page.getByRole("complementary", { name: "Keyword details" });
  await expect(panel.getByRole("group", { name: `${a} × ${b}` })).toBeVisible();
  await expect(panel.getByText(`${pair.weight} card pairs.`)).toBeVisible();
});

test("the not-in-a-rule line lists full keyword names", async ({ page }) => {
  await openMap(page);
  const line = page.locator("p", { hasText: "Not in a rule yet:" });
  await expect(line).toBeVisible();
  for (const k of looseRule) {
    await expect(line.getByRole("button", { name: `${defOf(k.keyword).name} · ${k.count}`, exact: true })).toBeVisible();
  }
});

test("the map fits 375 px wide without horizontal page scroll", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await openMap(page);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});
