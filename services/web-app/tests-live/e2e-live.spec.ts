import { expect, test } from "@playwright/test";

// Real stack, real Archidekt deck (public Korvold list used throughout the build).
const DECK_URL = "https://archidekt.com/decks/29094880/korvold_land_sacrifice";

test("importing a real Archidekt link ends on the Deck page with a bracket and power", async ({ page }) => {
  await page.goto("/import");
  await page.getByRole("textbox").first().fill(DECK_URL);
  await page.getByRole("button", { name: /fetch deck/i }).click();
  await expect(page.getByText("Found on Archidekt")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: /visualise deck/i }).click();
  await expect(page).toHaveURL(/\/decks\/\d+$/, { timeout: 30_000 });
  await expect(page.getByTestId("tile-cards")).toContainText("100");
  await expect(page.getByTestId("tile-bracket")).toContainText(/B[1-5]/);
  await expect(page.getByTestId("tile-power")).toContainText("/ 10");
});

test("a Moxfield link is refused with a clear message", async ({ page }) => {
  await page.goto("/import");
  await page.getByRole("textbox").first().fill("https://moxfield.com/decks/abc123");
  await page.getByRole("button", { name: /fetch deck/i }).click();
  await expect(page.getByText("Moxfield links aren't supported yet", { exact: true })).toBeVisible();
});

test("My decks lists the imported deck, and its Synergy workspace loads all three views", async ({ page, request }) => {
  const list = await (await request.get("/api/v1/decks")).json();
  expect(list.decks.length).toBeGreaterThan(0);
  const deck = list.decks.find((d: { source_url: string | null }) => (d.source_url ?? "").includes("29094880")) ?? list.decks[0];
  const id = deck.id;
  await page.goto("/");
  await expect(page.getByText(deck.name).first()).toBeVisible();
  for (const view of ["balance", "themes", "focus"]) {
    await page.goto(`/decks/${id}/synergy?view=${view}`);
    await expect(page.getByRole("heading", { name: "Synergy" })).toBeVisible();
    await expect(page.getByText("Couldn't load this")).toHaveCount(0); // (Next's route announcer also has role=alert)
  }
});

test("re-importing the same link creates no new version", async ({ request }) => {
  const list = await (await request.get("/api/v1/decks")).json();
  const test = list.decks.find((d: { source_url: string | null }) => (d.source_url ?? "").includes("29094880"));
  const res = await request.post(`/api/v1/decks/${test.id}/reimport`);
  expect(res.status()).toBe(200);
  expect((await res.json()).changed).toBe(false);
});

test.afterAll(async ({ request }) => {
  // Remove the test deck so the owner's My decks list is left as it was.
  const list = await (await request.get("/api/v1/decks")).json();
  for (const d of list.decks) {
    if ((d.source_url ?? "").includes("29094880")) await request.delete(`/api/v1/decks/${d.id}`);
  }
});
