// One call in Chromium with a WAV file as the microphone (used by scripts/mic_check.py).
// It tests hands-free listening, so set HANDS_FREE to true in web/src/lib/flags.ts and rebuild first.
//   node web/scripts/mic_check.mjs <base url> <clip.wav> <seconds> [<type at s>] [<text>]
import { chromium } from "@playwright/test";
const [base, clip, seconds, typeAt, text] = process.argv.slice(2);
const browser = await chromium.launch({ args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
  `--use-file-for-fake-audio-capture=${clip}%noloop`, "--autoplay-policy=no-user-gesture-required"] });
const page = await browser.newPage();
// for the caller: which call this was, and when the clip began
page.on("websocket", (ws) => {
  ws.on("framereceived", (f) => { const m = String(f.payload).slice(0, 300); if (m.includes('"type":"call"') || m.includes('"type": "call"')) console.log("call", JSON.parse(String(f.payload)).call_id); });
  ws.on("framesent", (f) => { if (String(f.payload).startsWith('{"type":"mic"')) console.log("mic", Date.now() / 1000); });
});
await page.goto(`${base}/talk/gina`);
await page.getByRole("button", { name: "Start talking" }).click();
await page.getByLabel("Message").waitFor();
const t0 = Date.now();
if (typeAt) {
  await page.waitForTimeout(Number(typeAt) * 1000);
  await page.getByLabel("Message").fill(text);
  await page.getByRole("button", { name: "Send" }).click();
}
await page.waitForTimeout(Math.max(0, Number(seconds) * 1000 - (Date.now() - t0)));
await browser.close();
