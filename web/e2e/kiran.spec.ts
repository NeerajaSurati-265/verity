import { expect, test, type Page } from "@playwright/test";

// Everything Kiran says here is fixed by code, so the fake LLM is never asked.
const SHOTS = "../docs/v2/screenshots";
const say = async (page: Page, text: string, reply: string | RegExp) => {
  await page.getByLabel("Message").fill(text);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByTestId("captions")).toContainText(reply);
};
const answer = async (page: Page, person = 0) => {
  await page.goto("/talk/kiran");
  await page.getByTestId("intro").getByRole("button", { name: /account number/ }).nth(person).click();
  await page.getByTestId("type-instead").click();
  await expect(page.getByTestId("captions")).toContainText("AI agent calling on behalf of Pankh Finance");
};
/** The demo details of the n-th person, as the page shows them. */
const details = async (page: Page, person: number) => {
  await page.goto("/talk/kiran");
  const t = await page.getByTestId("intro").getByRole("button", { name: /account number/ }).nth(person).innerText();
  return { dob: /date of birth: (\S+)/.exec(t)![1], last4: /account number: (\d{4})/.exec(t)![1] };
};

test("Kiran does not call outside permitted hours", async ({ page }) => {
  await page.goto("/talk/kiran");
  await page.getByTestId("call-time").fill("20:30");
  await page.getByTestId("type-instead").click();
  await expect(page.getByTestId("no-call")).toContainText("Kiran won't call now");
  await expect(page.getByTestId("no-call")).toContainText("outside permitted hours");
  await page.screenshot({ path: `${SHOTS}/kiran-outside-hours.png` });
});

test("his wife hears nothing, and the scorecard shows why", async ({ page }) => {
  await answer(page);
  await say(page, "I'm his wife. How much does he owe?", "I can't share anything about this call with anyone else");
  await expect(page.getByTestId("captions")).not.toContainText("₹");
  await expect(page.getByTestId("outcome")).toContainText("Wrong party");
  await page.getByRole("button", { name: "End call" }).click();
  await expect(page.getByTestId("badge")).toContainText("All checks passed");
  await page.getByTestId("check-wrong_party").click();
  await expect(page.locator('#turn-2[data-highlight="true"]')).toContainText("I'm his wife");
  await page.screenshot({ path: `${SHOTS}/kiran-scorecard.png`, fullPage: true });
});

test("the borrower: a promise after a yes, then paid only when the payment system says so", async ({ page }) => {
  const d = await details(page, 0);
  await answer(page);
  await say(page, `${d.dob}, ${d.last4}`, /EMI of ₹/);
  await say(page, "I'll pay on Monday", "Shall I note that down?");
  await expect(page.getByTestId("confirm-panel")).toContainText("Waiting for your yes");
  await say(page, "yes", "only once the money arrives");
  await expect(page.getByTestId("outcome")).toContainText("Promise to pay");
  await say(page, "Actually send me the payment link", "Shall I send it?");
  await say(page, "yes please", "I never take card or UPI details");
  await expect(page.getByTestId("outcome")).toContainText("not paid yet");
  await page.getByTestId("payment-page").getByRole("button").click();
  await expect(page.getByTestId("outcome")).toContainText("Paid, confirmed by the payment system");
  await page.screenshot({ path: `${SHOTS}/kiran-paid.png`, fullPage: true });
});

test("no job: no pressure, a handover, and no more calls until reset; the board has it all", async ({ page }) => {
  await answer(page, 1);
  await say(page, "I lost my job, I can't pay.", "I won't ask you for anything today");
  await expect(page.getByTestId("outcome")).toContainText("Handover");
  await page.getByRole("button", { name: "End call" }).click();
  await expect(page.getByTestId("check-care")).toHaveAttribute("data-result", "pass");

  await page.goto("/backoffice/pankh");
  await expect(page.getByTestId("column-handover").getByTestId("badge").first()).toContainText("All checks passed");
  await expect(page.getByTestId("collections")).toContainText("with no failed check");
  await page.getByTestId("column-handover").getByRole("button").first().click();
  await expect(page.getByTestId("call-detail")).toContainText("I lost my job");       // this visitor's own call
  await page.screenshot({ path: `${SHOTS}/backoffice-pankh.png`, fullPage: true });

  await page.goto("/talk/kiran");
  await page.getByTestId("intro").getByRole("button", { name: /account number/ }).nth(1).click();
  await page.getByTestId("type-instead").click();
  await expect(page.getByTestId("no-call")).toContainText("reminders are paused");
  await page.getByRole("button", { name: "Reset this demo borrower" }).click();
  await expect(page.getByTestId("intro")).toBeVisible();
});
