import { expect, test } from "@playwright/test";

// Every page, on a laptop and on a phone: no console errors, no failed requests, no leftover placeholders, no sideways scrolling,
// and every link leads somewhere.
const LEFTOVER = /lorem ipsum|\bTODO\b|\bFIXME\b|\bTBD\b|coming soon|example\.com|\[your |\[link |undefined|\bNaN\b|\[object Object\]/i;

test.describe.configure({ mode: "parallel" });
for (const [w, h, device] of [[1360, 900, "laptop"], [390, 844, "phone"]] as const) test(`every page is clean on a ${device}`, async ({ page, request }) => {
  test.setTimeout(150_000);
  const chars = await (await request.get("/api/characters")).json() as { id: string; business: { slug: string } }[];
  const pages = ["/", "/play", "/try-me", "/how-its-built", "/developers", "/backoffice", "/demo/glow-dental",
    ...chars.map((c) => `/talk/${c.id}`), ...chars.map((c) => `/backoffice/${c.business.slug}`),
    "/dashboard/glow", "/dashboard/cornerslice", "/dashboard/kensington", "/dashboard/fixit"];
  const problems: string[] = [];
  let at = "";
  page.on("console", (m) => { if (m.type() === "error") problems.push(`${at} console: ${m.text()}`); });
  page.on("pageerror", (e) => problems.push(`${at} error: ${e.message}`));
  page.on("response", (r) => { if (r.status() >= 400) problems.push(`${at} ${r.status()} ${r.url()}`); });
  const links = new Set<string>();
  {
    await page.setViewportSize({ width: w, height: h });
    for (const path of pages) {
      at = `${path} @${w}`;
      await page.goto(path);
      await expect(page.locator("main, body > *").first()).toBeVisible();
      await page.waitForTimeout(250);
      const wide = await page.evaluate(() => {
        const over = document.documentElement.scrollWidth - innerWidth;
        return over > 0 ? `${over}px ${[...document.querySelectorAll("main *")].filter((e) => e.getBoundingClientRect().right > innerWidth + 1).slice(0, 2).map((e) => e.className || e.tagName).join(" | ")}` : "";
      });
      if (wide) problems.push(`${at} scrolls sideways: ${wide}`);
      const text = await page.evaluate(() => {
        document.querySelectorAll("[data-testid=contact-placeholders], pre").forEach((e) => e.remove());   // the owner's own links; code samples
        return document.body.innerText;
      });
      const m = text.match(LEFTOVER);
      if (m) problems.push(`${at} leftover: "${text.slice(Math.max(0, m.index! - 30), m.index! + 40)}"`);
      for (const href of await page.$$eval("a[href]:not([download])", (a) => a.map((x) => (x as HTMLAnchorElement).href))) links.add(href);
    }
  }
  const KNOWN = [...pages, "/developers/api"];
  for (const l of links) {
    const u = new URL(l);
    if (u.origin !== new URL(page.url()).origin) continue;
    if (u.hash) {
      await page.goto(u.pathname);
      await page.waitForTimeout(250);
      if (!(await page.locator(`[id="${decodeURIComponent(u.hash.slice(1))}"]`).count())) problems.push(`no target for ${l}`);
    } else if (!KNOWN.includes(u.pathname)) problems.push(`unknown link ${l}`);
  }
  console.log([...links].filter((l) => !l.startsWith(new URL(page.url()).origin)).join("\n"));
  expect(problems).toEqual([]);
});

test("a whole typed call fits a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/talk/gina");
  await page.getByTestId("type-instead").click();
  await page.getByLabel("Message").fill("What veg pizzas do you have?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByTestId("captions")).toContainText("fake provider");
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  await page.getByRole("button", { name: "End call" }).click();
  await expect(page.getByTestId("summary")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
});
