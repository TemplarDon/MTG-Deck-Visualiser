import { expect, test, type Page } from "@playwright/test";

// Card pictures come from Scryfall; answer them locally so the flip does not depend on the network.
const PIXEL = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
  "base64",
);

async function stubImages(page: Page) {
  await page.route(/scryfall\.(io|com)/, (route) => route.fulfill({ contentType: "image/png", body: PIXEL }));
}

/** True when the card's flipping part has no rotation left, so the face is towards the reader. */
const faceUp = (page: Page) =>
  page.getByTestId("commander-reveal").evaluate((el) => {
    const t = getComputedStyle(el.firstElementChild as Element).transform;
    return t === "none" || new DOMMatrixReadOnly(t).m11 > 0.99;
  });

test("opening a deck turns the commander face up and lights the identity glow", async ({ page }) => {
  await stubImages(page);
  await page.goto("/decks/1");
  await expect(page.getByTestId("commander-reveal")).toHaveAttribute("data-revealed", "true");
  await expect.poll(() => faceUp(page)).toBe(true);
  const glow = page.getByTestId("identity-glow");
  await expect(glow).toBeAttached();
  expect(await glow.getAttribute("style")).toContain("--mana-b-bg");
});

test("with reduced motion the commander is face up without flipping", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await stubImages(page);
  await page.goto("/decks/1");
  await expect(page.getByTestId("commander-reveal")).toBeVisible();
  expect(await faceUp(page)).toBe(true);
  await expect(page.getByTestId("identity-glow")).toBeAttached();
});
