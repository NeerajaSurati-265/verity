import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const flag = vi.hoisted(() => ({ on: false }));
vi.mock("../src/lib/flags", () => ({ get HANDS_FREE() { return flag.on; } }));
// The page with a stand-in for the call: what mode it is in when it connects, and what the button does to it.
const calls = vi.hoisted(() => [] as any[]);
vi.mock("../src/lib/call", () => ({ Call: class {
  mode = "free"; pressed = false; muted = false; atConnect = ""; log: string[] = [];
  constructor(_id: string, public ev: any) { calls.push(this); }
  async connect() { this.atConnect = this.mode; }
  async startMic() { this.ev.state("listening"); }
  press() { this.pressed = true; this.log.push("press"); }
  release(tap = false) { this.pressed = false; this.log.push(tap ? "tap" : "release"); }
  setMode(m: string) { this.mode = m; } hangup() {} sendText() {}
} }));
import { Talk } from "../src/pages/Talk";

// jsdom has no PointerEvent
vi.stubGlobal("PointerEvent", class extends MouseEvent { pointerId: number; constructor(t: string, o: PointerEventInit = {}) { super(t, o); this.pointerId = o.pointerId ?? 0; } });

const gina = { id: "gina", name: "Gina", tagline: "t", personality: "p", business: { name: "Shop", kind: "x", city: "Pune", fictional_note: "Fictional.", slug: "s" },
  theme: { primary: "#111111", accent: "#222222", background: "#ffffff", ink: "#000000" }, avatar: "gina", try_saying: [], voice: { gender: "female", accent: "american", alternatives: [] },
  verification: { factors: [] }, handover: [], demo_callers: [], languages: ["en"], say: { start: ["a"], draft: [], placed: [], trick: "t", challenge: "c" } };

const begin = async (embedded = false, start = "Start voice call") => {
  render(<MemoryRouter><Talk idOverride="gina" embedded={embedded} /></MemoryRouter>);
  fireEvent.click(await screen.findByRole("button", { name: start }));
  await screen.findByTestId("call-screen");
  return calls.at(-1);
};
beforeEach(() => {
  flag.on = false; calls.length = 0;
  vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => new Response(JSON.stringify(String(u).endsWith("/speech") ? { stt: "local" } : [gina])));
});
afterEach(() => { vi.restoreAllMocks(); });

it.each([false, true])("a call is hold to talk from the first moment, with no way to hands-free (embedded: %s)", async (embedded) => {
  const c = await begin(embedded);
  expect(c.atConnect).toBe("hold");
  expect(screen.getByTestId("hold")).toBeDisabled();                       // she is introducing herself
  act(() => c.ev.intro(false));
  expect(screen.getByTestId("hold")).toHaveTextContent("Hold to talk");
  act(() => { for (let n = 1; n < 5; n++) c.ev.accidents(n); });
  expect(screen.queryByTestId("offer-hold")).toBeNull();
  for (const name of ["Hands-free", "Mute"]) expect(screen.queryByRole("button", { name })).toBeNull();
});

it("a very short tap is dropped with a hint; a real press is sent and clears it", async () => {
  const now = vi.spyOn(performance, "now");
  const c = await begin();
  act(() => c.ev.intro(false));
  const b = screen.getByTestId("hold");
  now.mockReturnValue(1000); fireEvent.pointerDown(b, { pointerId: 1 });
  now.mockReturnValue(1200); fireEvent.pointerUp(b, { pointerId: 1 });
  expect(c.log).toEqual(["press", "tap"]);
  expect(screen.getByTestId("tap-hint")).toHaveTextContent("Hold the button while you speak");
  now.mockReturnValue(2000); fireEvent.pointerDown(b, { pointerId: 2 });
  expect(screen.queryByTestId("tap-hint")).toBeNull();
  expect(b).toHaveTextContent("release to send");
  now.mockReturnValue(3000); fireEvent.pointerUp(b, { pointerId: 2 });
  expect(c.log.slice(2)).toEqual(["press", "release"]);
  expect(screen.queryByTestId("tap-hint")).toBeNull();
});

it("sliding off releases; a second finger and the right button do nothing", async () => {
  const c = await begin();
  act(() => c.ev.intro(false));
  const b = screen.getByTestId("hold");
  fireEvent.pointerDown(b, { pointerId: 1, button: 2 });
  expect(c.log).toEqual([]);
  fireEvent.pointerDown(b, { pointerId: 1 });
  fireEvent.pointerUp(b, { pointerId: 9 });
  fireEvent.pointerMove(b, { pointerId: 1, clientX: 5, clientY: 5 });      // trembles
  expect(c.pressed).toBe(true);
  fireEvent.pointerMove(b, { pointerId: 1, clientX: 0, clientY: 200 });
  expect(c.pressed).toBe(false);
});

it("with HANDS_FREE on everything is as before: hands-free first, the switch, the offer and Mute", async () => {
  flag.on = true;
  const c = await begin(false, "Start talking");
  expect(c.atConnect).toBe("free");
  expect(screen.queryByTestId("hold")).toBeNull();
  expect(screen.getByRole("button", { name: "Mute" })).toBeInTheDocument();
  act(() => { c.ev.intro(false); c.ev.accidents(2); });
  expect(screen.getByTestId("offer-hold")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Switch" }));
  await waitFor(() => expect(c.mode).toBe("hold"));
  expect(screen.getByTestId("hold")).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "Hands-free" }));
  expect(c.mode).toBe("free");
});
