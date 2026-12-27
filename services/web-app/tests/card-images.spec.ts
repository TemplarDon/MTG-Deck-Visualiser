import { expect, test } from "@playwright/test";

const ID = "a471b306-4941-4e46-a0cb-d92895c16f8a";
const SVG = `<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"/>`;

test("a card picture we have no copy of is an empty answer, and the page gets it from Scryfall", async ({ page, request }) => {
  const picture = `grid/front/a/4/${ID}.webp?1783907750`;
  const res = await request.get(`/card-images/${picture}`);
  expect(res.status()).toBe(204);
  expect(res.headers()["cache-control"]).toBe("no-store");

  await page.route("https://cards.scryfall.io/**", (route) => route.fulfill({ contentType: "image/svg+xml", body: SVG }));
  await page.goto("/decks/1?view=cards");
  await expect(page.locator("[data-testid=card-face] img").first()).toBeVisible();
  await page.evaluate((src) => {
    const img = document.createElement("img");
    img.id = "probe";
    img.src = src;
    document.body.append(img);
  }, `/card-images/${picture}`);
  await expect(page.locator("#probe")).toHaveAttribute("src", `https://cards.scryfall.io/${picture}`);
  await expect.poll(() => page.locator("#probe").evaluate((e) => (e as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
});

test("only card pictures are answered", async ({ request }) => {
  for (const path of [
    "grid/front/a/4/..%2f..%2fpackage.json",
    `png/front/a/4/${ID}.png`,
    `grid/front/a/4/${ID}.webp?url=https://example.com`,
    "https:/example.com/x.webp",
  ]) {
    const res = await request.get(`/card-images/${path}`, { maxRedirects: 0 });
    expect(res.status(), path).toBe(404);
  }
});
