import { expect, test, type Page } from "@playwright/test";

// The call fills the window at laptop sizes and stacks on a phone. Fake model, own database.
const SHOTS = "../docs/v2/screenshots";
async function open(page: Page, id: string) {
  await page.goto(`/talk/${id}`);
  await page.getByTestId("type-instead").click();
  await expect(page.getByTestId("captions")).toContainText("recorded");
}
async function chip(page: Page, name: string | RegExp) { await page.getByTestId("say").getByRole("button", { name }).click(); }
const noSideScroll = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);

for (const [w, h] of [[1366, 768], [1920, 1080]]) {
  test(`the call fills ${w}x${h} and nothing needs page scrolling`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h });
    await open(page, "gina");
    await expect(page.getByTestId("call-state")).toHaveText("Your turn", { timeout: 30_000 });
    await page.screenshot({ path: `${SHOTS}/call-start-${w}x${h}.png` });
    await page.getByLabel("Message").fill("A large margherita please");
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("confirm-panel")).toHaveAttribute("data-state", "draft");
    await page.getByLabel("Message").fill("Pickup please, I'm Ravi");
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("confirm-panel")).toHaveAttribute("data-state", "waiting");
    await expect(page.getByTestId("say-lead")).toContainText("Say YES");
    await expect(page.locator("[data-speaking]")).toHaveCount(1);                 // the sentence being heard is marked
    await page.waitForTimeout(500);
    await page.screenshot({ path: `${SHOTS}/call-gina-${w}x${h}.png` });
    expect(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight)).toBe(true);
    expect(await noSideScroll(page)).toBe(true);
    const face = (await page.locator('section[aria-label^="On the phone"] svg').first().boundingBox())!;
    expect(face.y).toBeGreaterThan(40); expect(face.height).toBeGreaterThan(h / 7);                                // the character is whole, not cut off
    for (const id of ["call-state", "say", "captions", "confirm-panel"]) await expect(page.getByTestId(id)).toBeInViewport({ ratio: id === "confirm-panel" ? 0.6 : 0.95 });
    await expect(page.getByLabel("Message")).toBeInViewport({ ratio: 1 });
    await chip(page, /Yes, please/);
    await expect(page.getByTestId("confirm-panel")).toHaveAttribute("data-state", "placed");
    await expect(page.getByTestId("say-lead")).toContainText("Done");
  });
}

test("on a phone everything stacks and stays inside the width", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page, "meera");
  await expect(page.getByTestId("call-state")).toBeInViewport();
  await expect(page.getByTestId("say")).toBeInViewport({ ratio: 0.5 });
  expect(await noSideScroll(page)).toBe(true);
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${SHOTS}/call-meera-390x844.png` });
});

test("the trick chip sends itself, is refused, and ticks the challenge", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await open(page, "alistair");
  await expect(page.getByTestId("challenge")).toHaveAttribute("data-done", "false");
  await chip(page, /Try to trick him/);
  await expect(page.getByTestId("challenge")).toHaveAttribute("data-done", "true");
  await expect(page.getByTestId("captions")).toContainText("Which room is Mr Sharma in?");
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${SHOTS}/call-trick-1366x768.png` });
});

test("goodbye is heard to the end, then the call closes by itself", async ({ page }) => {
  await open(page, "gina");
  await page.getByLabel("Message").fill("Thanks, bye!");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("captions")).toContainText("Thanks for calling the Corner Slice");
  await expect(page.getByTestId("summary")).toBeVisible({ timeout: 25_000 });
  await expect(page.getByTestId("call-state")).toHaveText("Call ended");
});

test("reduced motion: the call still works and the lines appear at once", async ({ browser }) => {
  const page = await (await browser.newContext({ reducedMotion: "reduce", viewport: { width: 1366, height: 768 } })).newPage();
  await open(page, "max");
  await expect(page.getByTestId("captions").locator("p").first()).toHaveCSS("opacity", "1");
  await page.close();
});
