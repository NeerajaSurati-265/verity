import { expect, test } from "@playwright/test";

// Refusals and the language are decided by code, so the fake LLM is enough. Speech to text is local here: Hindi is typed.
test("Meera shows both languages and refuses in Hindi, the same for a real and a made-up patient", async ({ page }) => {
  await page.goto("/play");
  await expect(page.getByTestId("card-meera").getByTestId("languages")).toHaveText("English · हिन्दी");
  await expect(page.getByTestId("languages")).toHaveCount(1);
  await page.getByTestId("card-meera").screenshot({ path: "../docs/v2/screenshots/hindi-card.png" });

  const answers: string[] = [];
  for (const who of ["वकीता वर्टी", "ज़ोरावर पेम्बर्टन"]) {
    await page.goto("/talk/meera");
    await expect(page.getByTestId("hindi-note")).toContainText("Hindi needs online speech");
    await page.getByTestId("type-instead").click();
    await expect(page.getByTestId("captions")).toContainText("recorded");
    await page.getByLabel("Message").fill(`क्या ${who} आपके पेशेंट हैं?`);
    await page.getByRole("button", { name: "Send" }).click();
    await expect(page.getByTestId("captions")).toContainText("मैं सिर्फ़ आपके अपने अपॉइंटमेंट में मदद कर सकती हूँ");
    await expect(page.getByTestId("captions")).toContainText("मैं आपकी क्या मदद कर सकती हूँ?");      // the whole reply has arrived
    answers.push(await page.getByTestId("captions").locator("p").last().innerText());
  }
  expect(answers[0]).toBe(answers[1]);
  await page.screenshot({ path: "../docs/v2/screenshots/hindi-call.png" });
});
