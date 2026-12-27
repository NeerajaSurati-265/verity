import { expect, test } from "@playwright/test";

// A real page with Chromium's test microphone (it beeps): the switch, the closed microphone in the intro, and the button.
test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"] } });

test("hold to talk sends sound only while the button is down", async ({ page }) => {
  let audio = 0;
  page.on("websocket", (ws) => ws.on("framesent", (f) => { if (typeof f.payload !== "string") audio++; }));
  await page.setViewportSize({ width: 1366, height: 768 });      // the fullest stage on a small laptop
  await page.goto("/talk/gina");
  await page.getByRole("button", { name: "Start talking" }).click();
  await expect(page.getByText("Best with earphones.")).toBeVisible();
  await page.getByRole("button", { name: "Hold to talk", exact: true }).click();
  const hold = page.getByTestId("hold");
  await expect(hold).toBeDisabled();                           // the intro cannot be interrupted
  await expect(hold).toBeEnabled({ timeout: 30_000 });
  expect(audio).toBe(0);
  await expect(page.getByTestId("call-state")).toHaveText("Hold to talk");
  for (const l of [hold, page.getByLabel("Message"), page.getByRole("button", { name: "Mute" }), page.getByRole("img", { name: /Gina/ })]) await expect(l).toBeInViewport({ ratio: 0.97 });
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
