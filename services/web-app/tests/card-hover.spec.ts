import { expect, test } from "@playwright/test";

// A 1x1 picture stands in for Scryfall, so the tests need no network.
const PIXEL = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==", "base64");

test.beforeEach(async ({ page }) => {
  await page.route("https://cards.scryfall.io/**", (route) => route.fulfill({ contentType: "image/png", body: PIXEL }));
});

test("hovering a card name pops up the full card, and leaving or Escape closes it", async ({ page }) => {
  await page.goto("/decks/1/synergy?view=focus");
  const popup = page.getByTestId("card-preview");
  const linked = page.locator("button[data-card]").first();
  await linked.hover();
  await expect(popup.locator("img")).toBeVisible();
  await page.mouse.move(2, 2);
  await expect(popup).toHaveCount(0);
  await linked.hover();
  await expect(popup).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(popup).toHaveCount(0);
});

test("a card picture tilts under the mouse", async ({ page }) => {
  await page.goto("/decks/1");
  const face = page.getByTestId("card-face").first();
  await face.hover({ position: { x: 20, y: 20 } });
  await expect(face.locator("..")).toHaveAttribute("data-tilt", "on");
  await expect.poll(() => face.evaluate((el) => getComputedStyle(el).transform)).toContain("matrix3d");
  await expect(page.getByTestId("card-preview")).toHaveCount(0);
});

test("with reduced motion a card picture stays still", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/decks/1");
  const face = page.getByTestId("card-face").first();
  await face.hover({ position: { x: 20, y: 20 } });
  await expect(face.locator("..")).not.toHaveAttribute("data-tilt", "on");
  expect(await face.evaluate((el) => getComputedStyle(el).transform)).toBe("none");
});
