import { expect, test, type Page } from "@playwright/test";

// A real page with Chromium's test microphone (it beeps): the closed microphone in the intro, and the button.
test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"] } });

test("hold to talk sends sound only while the button is down", async ({ page }) => {
  let audio = 0;
  page.on("websocket", (ws) => ws.on("framesent", (f) => { if (typeof f.payload !== "string") audio++; }));
  await page.setViewportSize({ width: 1366, height: 768 });      // the fullest stage on a small laptop
  await page.goto("/talk/gina");
  await page.getByRole("button", { name: "Start voice call" }).click();
  await expect(page.getByText("Best with earphones.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Hands-free" })).toHaveCount(0);
  const hold = page.getByTestId("hold");
  await expect(hold).toBeDisabled();                           // the intro cannot be interrupted
  await expect(hold).toBeEnabled({ timeout: 30_000 });
  expect(audio).toBe(0);
  await expect(page.getByTestId("call-state")).toHaveText("Hold to talk");
  for (const l of [hold, page.getByLabel("Message"), page.getByRole("img", { name: /Gina/ })]) await expect(l).toBeInViewport({ ratio: 0.97 });
  await page.screenshot({ path: "../docs/v2/screenshots/call-hold-1366x768.png" });
  await page.waitForTimeout(1500);
  expect(audio).toBe(0);
  await hold.hover();
  await page.mouse.down();
  await expect(hold).toContainText("release to send");
  await page.waitForTimeout(600);
  await page.mouse.up();
  await page.waitForTimeout(200);                              // the last piece of the held sound is still on its way to this test
  expect(audio).toBeGreaterThan(5);
  const sent = audio;
  await page.waitForTimeout(800);
  expect(audio).toBe(sent);
  await page.getByRole("button", { name: "End call" }).focus();
  await page.locator("h1").click();
  await page.keyboard.down("Space");
  await page.waitForTimeout(400);
  await page.keyboard.up("Space");
  expect(audio).toBeGreaterThan(sent);
});

const countAudio = (page: Page) => {
  const n = { audio: 0, kinds: [] as string[] };
  page.on("websocket", (ws) => ws.on("framesent", (f) => { if (typeof f.payload === "string") n.kinds.push(JSON.parse(f.payload).type); else n.audio++; }));
  return n;
};

test.describe("on a phone", () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 844 } });

  test("press and hold by touch: sound only while held, sliding off releases, a tap gets a hint, the card never covers the button", async ({ page }) => {
    const sent = countAudio(page);
    await page.goto("/talk/gina");
    await page.getByRole("button", { name: "Start voice call" }).tap();
    const hold = page.getByTestId("hold");
    await expect(hold).toBeEnabled({ timeout: 30_000 });
    await expect(hold).toBeInViewport({ ratio: 1 });
    await page.waitForTimeout(500);
    expect(sent.audio).toBe(0);
    await page.screenshot({ path: "../docs/v2/screenshots/call-hold-390x844.png" });

    const cdp = await page.context().newCDPSession(page);
    const box = (await hold.boundingBox())!, x = box.x + box.width / 2, y = box.y + box.height / 2;
    const touch = (type: "touchStart" | "touchMove" | "touchEnd", at?: [number, number]) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: at ? [{ x: at[0], y: at[1] }] : [] });
    const quiet = async () => { await page.waitForTimeout(200); const n = sent.audio; await page.waitForTimeout(500); expect(sent.audio).toBe(n); return n; };

    await touch("touchStart", [x, y]);
    await expect(hold).toContainText("release to send");
    await page.waitForTimeout(1200);                             // longer than a long press
    await touch("touchMove", [x + 4, y - 6]);                    // a finger is never quite still
    await expect(hold).toContainText("release to send");
    expect(await page.evaluate(() => [getSelection()!.toString(), scrollY])).toEqual(["", 0]);
    await touch("touchEnd");
    await expect(hold).not.toContainText("release to send");
    const first = await quiet();
    expect(first).toBeGreaterThan(5);

    await touch("touchStart", [x, y]);
    await page.waitForTimeout(500);
    await touch("touchMove", [x, y - 150]);                      // slides off, still on the glass
    await expect(hold).not.toContainText("release to send");
    expect(await page.evaluate(() => scrollY)).toBe(0);
    expect(await quiet()).toBeGreaterThan(first);
    await touch("touchEnd");
    await expect(page.getByTestId("tap-hint")).toHaveCount(0);

    await touch("touchStart", [x, y]); await touch("touchEnd");
    await expect(page.getByTestId("tap-hint")).toHaveText("Hold the button while you speak");
    await expect(page.getByTestId("tap-hint")).toBeInViewport({ ratio: 1 });
    expect(sent.kinds.at(-1)).toBe("speech_drop");

    await page.getByLabel("Message").fill("A large margherita please");
    await page.keyboard.press("Enter");
    const panel = page.getByTestId("confirm-panel");
    await expect(panel).toHaveAttribute("data-state", "draft");
    await expect.poll(async () => { const p = (await panel.boundingBox())!, b = (await hold.boundingBox())!; return p.y + p.height <= b.y; }).toBe(true);
    await expect(hold).toBeInViewport({ ratio: 1 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: "../docs/v2/screenshots/call-hold-card-390x844.png" });
  });
});

test("the widget on another site is hold to talk too", async ({ page }) => {
  const sent = countAudio(page);
  await page.goto("/demo/glow-dental");
  await page.getByRole("button", { name: "Talk to Meera" }).click();
  const frame = page.frameLocator("iframe");
  await expect(frame.getByTestId("intro")).toContainText("hold the button and talk");
  await frame.getByRole("button", { name: "Start voice call" }).click();
  const hold = frame.getByTestId("hold");
  await expect(hold).toBeEnabled({ timeout: 30_000 });
  await expect(hold).toBeInViewport({ ratio: 1 });
  const [typing, bar] = [(await frame.getByLabel("Message").boundingBox())!, (await hold.boundingBox())!];
  expect(typing.y + typing.height).toBeLessThan(bar.y);          // the button does not cover the typing box
  await expect(frame.getByRole("button", { name: "Hands-free" })).toHaveCount(0);
  await page.waitForTimeout(500);
  expect(sent.audio).toBe(0);
  await hold.hover(); await page.mouse.down();
  await expect(hold).toContainText("release to send");
  await page.waitForTimeout(500);
  await page.mouse.up();
  expect(sent.audio).toBeGreaterThan(5);
  await page.screenshot({ path: "../docs/v2/screenshots/widget-hold.png" });
});
