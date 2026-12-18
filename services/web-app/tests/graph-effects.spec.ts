import { expect, test } from "@playwright/test";

const CARD = "/decks/1/synergy?view=focus";

test("Focus ripples out along the centre card's links and lights up its partners", async ({ page }) => {
  await page.goto(CARD);
  await expect(page.locator(".react-flow__edge path.ripple-wave").first()).toBeAttached();
  await expect(page.locator(".react-flow__node.is-partner").first()).toBeVisible();
});

test("Themes shows a picked card's own links, and choosing a theme puts them away", async ({ page }) => {
  await page.goto("/decks/1/synergy?view=themes");
  await expect(page.getByRole("figure", { name: "Theme map" })).toBeVisible();
  await expect(page.locator('.react-flow__edge[data-id^="link:"]')).toHaveCount(0);

  const panel = page.getByRole("complementary", { name: "Theme details" });
  await panel.locator("button[data-card]").first().click();
  await expect(page.locator('.react-flow__edge[data-id^="link:"]').first()).toBeAttached();
  await expect(page.locator(".react-flow__node.is-partner").first()).toBeAttached();

  await page.getByRole("group", { name: "Themes" }).getByRole("button").nth(1).click();
  await expect(page.locator('.react-flow__edge[data-id^="link:"]')).toHaveCount(0);
});

test("reduced motion draws no ripple", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(CARD);
  await expect(page.locator(".react-flow__node.is-partner").first()).toBeVisible();
  await expect(page.locator(".react-flow__edge path.ripple-wave").first()).toBeHidden();
});

test("a card picture that has not arrived shows the card back behind it", async ({ page }) => {
  await page.route(/cards\.scryfall\.io/, () => {}); // never answers
  await page.goto("/decks/1");
  await expect(page.locator(".cardback").first()).toBeAttached();
  const background = await page.locator(".cardback").first().evaluate((el) => getComputedStyle(el).backgroundImage);
  expect(background).toContain("backs.scryfall.io");
});
