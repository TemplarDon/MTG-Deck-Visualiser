import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Request } from "@playwright/test";

// The mock API (mock/server.mjs) takes a re-check to queued at once and to ready about 2 s later.
// The page calls /api/v1 on its own server, which passes the call on to the mock, so match the path only.
const MOCK_API = "http://127.0.0.1:8100/api/v1";
const deck = JSON.parse(readFileSync(path.join(__dirname, "../mock/data/deck-1.json"), "utf8"));
const korvold = deck.analysis.cards.find((c: { name: string }) => c.name.startsWith("Korvold"));

/** A POST from the page to this API path. */
const postTo = (apiPath: string) => (req: Request) => req.method() === "POST" && new URL(req.url()).pathname === `/api/v1${apiPath}`;

test("Re-check with AI on a card asks for that card, shows the progress line, then clears it", async ({ page }) => {
  await page.goto(`/decks/1/cards/${korvold.oracle_id}`);
  await expect(page.getByRole("heading", { level: 1, name: korvold.name })).toBeVisible();

  const request = page.waitForRequest(postTo(`/decks/1/cards/${encodeURIComponent(korvold.oracle_id)}/ai-recheck`));
  await page.getByRole("button", { name: "Re-check with AI" }).click();
  await request;

  await expect(page.getByRole("status")).toContainText("AI is reading your cards… 0 of 92");
  // The mock finishes about 2 s later; the page notices on its next 5 s poll and drops the progress line.
  await expect(page.getByText(/AI is reading your cards/)).toHaveCount(0, { timeout: 15_000 });
});

test("Re-check all cards with AI asks first, then queues every card", async ({ page }) => {
  await page.goto("/decks/1");
  await expect(page.getByRole("region", { name: "AI summary" })).toBeVisible();

  await page.getByRole("button", { name: "Re-check all cards with AI" }).click();
  const dialog = page.getByRole("dialog", { name: "Re-check all cards with AI?" });
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("about 100 cards");

  const request = page.waitForRequest(postTo("/decks/1/ai-recheck"));
  await dialog.getByRole("button", { name: "Re-check all cards", exact: true }).click();
  await request;

  await expect(dialog).toBeHidden();
  await expect(page.getByText(/AI is reading your cards/)).toBeVisible();
});

test("Cancel on the confirmation sends nothing", async ({ page }) => {
  let sent = false;
  await page.route("**/api/v1/decks/1/ai-recheck", async (route) => {
    sent = true;
    await route.fulfill({ status: 202, json: { state: "queued", cards_total: 92, cards_done: 0 } });
  });
  await page.goto("/decks/1");
  await page.getByRole("button", { name: "Re-check all cards with AI" }).click();
  const dialog = page.getByRole("dialog", { name: "Re-check all cards with AI?" });
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).toBeHidden();
  expect(sent).toBe(false);
});

test("re-checking a card that is not in the deck is a 404", async ({ request }) => {
  const res = await request.post(`${MOCK_API}/decks/1/cards/00000000-0000-0000-0000-000000000000/ai-recheck`, {
    headers: { "Content-Type": "application/json" },
  });
  expect(res.status()).toBe(404);
});
