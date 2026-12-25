import { expect, test, type Page } from "@playwright/test";

// Every receptionist: draft -> read-back -> yes -> placed, with the fake LLM and the browser tests' own database.
const FLOWS = [
  { id: "gina", turns: ["A large margherita please", "Pickup please, I'm Ravi"], draft: "₹", status: "Placed", ref: /^GC|NP|CS/, staff: "Orders" },
  { id: "meera", turns: ["Anything free tomorrow morning?", "{intro} The first one for a cleaning."], draft: "11 July", status: "Booked", ref: /^GD-\d+/, staff: "Appointments" },
  { id: "alistair", turns: ["{intro} A pot of masala chai please."], draft: null, status: "Requested", ref: /^RQ-\d+/, staff: "Guest requests" },
  { id: "max", turns: ["How much for a cracked 15 inch screen?", "I'll drop it off tomorrow at 11, a Dell laptop. Name's Dev Malhotra."], draft: "₹8,500", status: "Booked", ref: /^FX-/, staff: "Repair tickets" },
  { id: "verity", turns: ["Can someone call me back about my GST notice tomorrow at 11 am?"], draft: null, status: "Requested", ref: /^CB-\d+/, staff: "Callbacks" },
];

async function say(page: Page, text: string, bubbles: number) {
  await page.getByLabel("Message").fill(text);
  await page.getByRole("button", { name: "Send" }).click();
  await expect.poll(() => page.getByTestId("captions").locator("p").count()).toBeGreaterThan(bubbles);
}

async function open(page: Page, id: string): Promise<string> {
  const all = await (await page.request.get("/api/characters")).json();
  const d = all.find((c: { id: string }) => c.id === id).demo_callers[0] ?? {};
  await page.goto(`/talk/${id}`);
  await page.getByTestId("type-instead").click();
  await expect(page.getByTestId("captions")).toContainText("recorded");
  if (d.booking_ref) return `Ref ${d.booking_ref}, phone ends in ${d.phone_last4}.`;
  return d.dob ? `This is ${d.full_name}, born ${d.dob.split("-").reverse().join("/")}, my phone ends in ${d.phone_last4}.` : "";
}

for (const f of FLOWS) {
  test(`${f.id}: nothing is placed before the yes, then the reference and the staff copy appear`, async ({ page }) => {
    const intro = await open(page, f.id);
    const panel = page.getByTestId("confirm-panel");
    for (const [i, t] of f.turns.entries()) {
      await say(page, t.replace("{intro}", intro), 1);
      if (i === 0 && f.draft) {
        await expect(panel).toHaveAttribute("data-state", "draft");
        await expect(panel).toContainText("Not placed yet");
        await expect(panel).toContainText(f.draft);
      }
    }
    await expect(panel).toHaveAttribute("data-state", "waiting");
    await expect(panel).toContainText("Waiting for your yes");
    await expect(page.getByTestId("staff-copy")).toHaveCount(0);
    await say(page, "Yes please", 1);
    await expect(panel).toHaveAttribute("data-state", "placed");
    await expect(panel).toContainText(f.status);
    await expect(page.getByTestId("card-ref")).toHaveText(f.ref);
    await expect(page.getByTestId("staff-copy")).toContainText(f.staff);
    await expect(page.getByTestId("staff-copy").getByRole("listitem")).toHaveCount(1);      // this call's record only
    await page.screenshot({ path: `../docs/v2/screenshots/panel-${f.id}.png`, fullPage: true });
  });
}

test("no, change it: the card goes back to a draft and nothing is placed; on a phone it is a bottom sheet", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page, "gina");
  const panel = page.getByTestId("confirm-panel");
  await say(page, "A large margherita please", 1);
  await say(page, "Pickup please, I'm Ravi", 1);
  await expect(panel).toHaveAttribute("data-state", "waiting");
  // It slides in: wait until it rests on the bottom edge.
  await expect.poll(async () => { const b = (await panel.boundingBox())!; return [b.x, Math.round(b.y + b.height)]; }).toEqual([0, 844]);
  await say(page, "No, make that two", 1);
  await expect(panel).toHaveAttribute("data-state", "draft");
  await expect(panel).toContainText("2 x");
  await expect(panel).toContainText("Not placed yet");
  await expect(page.getByTestId("card-ref")).toHaveCount(0);
  await page.screenshot({ path: "../docs/v2/screenshots/panel-phone.png" });
});
