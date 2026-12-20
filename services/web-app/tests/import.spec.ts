import { expect, test, type Page } from "@playwright/test";

// The mock API decides the answer from the link text (see mock/server.mjs).

const deckLink = (page: Page) => page.getByRole("textbox", { name: "Deck link" });

test("an Archidekt link shows the preview with its card count and Game Changers", async ({ page }) => {
  await page.goto("/import");
  await deckLink(page).fill("https://archidekt.com/decks/29094880");
  await page.getByRole("button", { name: "Fetch deck" }).click();

  await expect(page.getByText("Found on Archidekt")).toBeVisible();
  await expect(page.getByText("Korvold Land Sacrifice")).toBeVisible();
  await expect(page.getByText("100 / 100")).toBeVisible();
  await expect(page.getByText(/4 Game Changers/).first()).toBeVisible();
});

test("a Moxfield link says the site isn't supported yet", async ({ page }) => {
  await page.goto("/import");
  await deckLink(page).fill("https://moxfield.com/decks/q8Xk2TashaWQ");
  await page.getByRole("button", { name: "Fetch deck" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Moxfield links aren't supported yet" })).toBeVisible();
});

test("an EDHREC link says it can't be imported", async ({ page }) => {
  await page.goto("/import");
  await deckLink(page).fill("https://edhrec.com/deckpreview/aB3x9");
  await page.getByRole("button", { name: "Fetch deck" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "EDHREC links can't be imported" })).toBeVisible();
});

test("a private deck says it must be made public", async ({ page }) => {
  await page.goto("/import");
  await deckLink(page).fill("https://archidekt.com/decks/private-123");
  await page.getByRole("button", { name: "Fetch deck" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "This deck is private or doesn't exist" })).toBeVisible();
});

test("a target below 4 on a list with Game Changers shows the Bracket 4 warning", async ({ page }) => {
  await page.goto("/import");
  await deckLink(page).fill("https://archidekt.com/decks/29094880");
  await page.getByRole("button", { name: "Fetch deck" }).click();
  await expect(page.getByText("Found on Archidekt")).toBeVisible();

  await page.getByRole("radio", { name: /Battlecruiser/ }).click();
  await expect(page.getByText(/puts it in Bracket 4/)).toBeVisible();
});

test("a link without a commander asks for one, and Visualise stays disabled until it is picked", async ({ page }) => {
  await page.goto("/import");
  await deckLink(page).fill("https://archidekt.com/decks/nocommander");
  await page.getByRole("button", { name: "Fetch deck" }).click();

  await expect(page.getByText("Which card is the commander?")).toBeVisible();
  const visualise = page.getByRole("button", { name: "Visualise deck →" });
  await expect(visualise).toBeDisabled();

  await page.getByRole("radio", { name: /Korvold, Fae-Cursed King/ }).check();
  await expect(visualise).toBeEnabled();
  await visualise.click();
  await page.waitForURL("**/decks/1");
});

test("the import page has no horizontal page scroll at 375 px", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/import");
  await expect(page.getByRole("heading", { name: "Bring in a Commander deck" })).toBeVisible();
  await deckLink(page).fill("https://archidekt.com/decks/29094880");
  await page.getByRole("button", { name: "Fetch deck" }).click();
  await expect(page.getByText("Found on Archidekt")).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

test("pasting a decklist shows the preview under the deck name the owner typed", async ({ page }) => {
  await page.goto("/import");
  await page.getByRole("tab", { name: "Paste or file" }).click();
  await page.getByLabel("Deck name (optional)").fill("My list");
  await page.getByLabel("Decklist").fill("Commander\n1x Korvold, Fae-Cursed King\n\nMainboard\n1x Sol Ring");
  await page.getByRole("button", { name: "Read list" }).click();

  await expect(page.getByText("Found in your list")).toBeVisible();
  await expect(page.getByText("My list", { exact: true })).toBeVisible();
  await expect(page.getByText("100 / 100")).toBeVisible();
});

test("choosing a CSV file fills the box and reads it", async ({ page }) => {
  await page.goto("/import");
  await page.getByRole("tab", { name: "Paste or file" }).click();
  await page.getByLabel("Choose file").setInputFiles({
    name: "deck.csv",
    mimeType: "text/csv",
    buffer: Buffer.from('1,"Korvold, Fae-Cursed King"\n1,"Sol Ring"\n'),
  });
  await expect(page.getByLabel("Decklist")).toHaveValue(/Sol Ring/);
  await page.getByRole("button", { name: "Read list" }).click();
  await expect(page.getByText("Found in your list")).toBeVisible();
});

test("a file over 100 KB is refused with a message and not read", async ({ page }) => {
  await page.goto("/import");
  await page.getByRole("tab", { name: "Paste or file" }).click();
  await page.getByLabel("Choose file").setInputFiles({
    name: "big.txt",
    mimeType: "text/plain",
    buffer: Buffer.alloc(101 * 1024, "a"),
  });
  await expect(page.getByRole("alert").filter({ hasText: "over 100 KB" })).toBeVisible();
  await expect(page.getByLabel("Decklist")).toHaveValue("");
});

test("a list with no card lines says so in the problem box", async ({ page }) => {
  await page.goto("/import");
  await page.getByRole("tab", { name: "Paste or file" }).click();
  await page.getByLabel("Decklist").fill("hello there");
  await page.getByRole("button", { name: "Read list" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "No cards found in this list" })).toBeVisible();
});
