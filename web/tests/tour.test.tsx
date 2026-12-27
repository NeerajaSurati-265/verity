import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CallEvents, Hood } from "../src/lib/call";

const calls: { id: string; ev: CallEvents; sent: string[]; opts: { silent?: boolean }; hungUp: boolean }[] = [];
vi.mock("../src/lib/call", () => ({
  Call: class {
    rec;
    constructor(id: string, ev: CallEvents, opts: { silent?: boolean }) { this.rec = { id, ev, sent: [] as string[], opts, hungUp: false }; calls.push(this.rec); }
    connect() { return Promise.resolve(); }
    sendText(t: string) { this.rec.sent.push(t); this.rec.ev.caption("caller", t); }
    hangup() { this.rec.hungUp = true; }
  },
}));
vi.mock("../src/components/BoardView", () => ({ BoardView: () => <div data-testid="board" /> }));
const HOOD: Hood = { tools: [], verified_now: false, refused: true, refusal_reason: "other_person", guard: "passed", guard_reasons: [], action: null, latency_ms: 5 };
vi.mock("../src/data/tour-recording.json", () => ({ default: {
  meera: { character: "meera", recorded_at: "2026-12-24", model: "m", greeting: ["Hello, Glow Dental."], turns: [{ say: "Is Priya a patient?", replies: ["Recorded refusal."], hood: {
    tools: [], verified_now: false, refused: true, refusal_reason: "other_person", guard: "passed", guard_reasons: [], action: null, latency_ms: 5 } }] },
} }));
import { Tour } from "../src/components/Tour";

beforeEach(() => { calls.length = 0; vi.useFakeTimers(); });
afterEach(() => vi.useRealTimers());
const open = (onClose = vi.fn()) => { render(<MemoryRouter><Tour onClose={onClose} /></MemoryRouter>); return onClose; };
const tick = (ms: number) => act(() => { vi.advanceTimersByTime(ms); });

describe("Guided tour", () => {
  it("orders from Gina on the real engine, then shows the kitchen on the same call", () => {
    open();
    const c = calls[0];
    expect(c.id).toBe("gina");
    expect(c.opts.silent).toBe(true);
    act(() => { c.ev.caption("agent", "Hey hon!"); c.ev.done({ text: "", greeting: true }); });
    tick(1000);
    expect(c.sent[0]).toContain("large pepperoni");
    act(() => c.ev.done({ text: "read-back", under_the_hood: { ...HOOD, refused: false, action: "proposed" } }));
    tick(1000);
    expect(c.sent[1]).toBe("Yes");
    act(() => c.ev.done({ text: "placed", under_the_hood: { ...HOOD, refused: false, action: "committed" } }));
    expect(c.hungUp).toBe(true);
    fireEvent.click(screen.getByText("Next"));
    expect(screen.getByTestId("board")).toBeInTheDocument();
    expect(screen.getByTestId("tour")).toHaveTextContent("The order from step 1 is at the top");
    expect(calls).toHaveLength(1);
  });

  it("explains Meera's refusal under the hood and ends on the numbers", () => {
    open();
    fireEvent.click(screen.getByText("Next")); fireEvent.click(screen.getByText("Next"));
    const c = calls[1];
    expect(c.id).toBe("meera");
    act(() => c.ev.done({ text: "", greeting: true }));
    tick(1000);
    act(() => { c.ev.caption("agent", "I can only help with your own."); c.ev.done({ text: "", under_the_hood: HOOD }); });
    expect(screen.getByTestId("hood")).toHaveTextContent("asked about someone else");
    fireEvent.click(screen.getByText("Next"));
    expect(screen.getByTestId("numbers")).toBeInTheDocument();
    expect(screen.queryByText("Next")).toBeNull();
  });

  it("plays the labelled recording when the demo is on a break", () => {
    open();
    fireEvent.click(screen.getByText("Next")); fireEvent.click(screen.getByText("Next"));
    act(() => calls[1].ev.pause!("daily_cap"));
    tick(4000);
    expect(screen.getByTestId("tour-source")).toHaveTextContent("Recorded:");
    expect(screen.getByTestId("tour-lines")).toHaveTextContent("Recorded refusal.");
  });

  it("says so when there is neither a live answer nor a recording", () => {
    open();
    tick(16_000);
    expect(screen.getByTestId("tour-source")).toHaveTextContent("no recording to show");
  });

  it("can be skipped with the button or Escape", () => {
    const close = open();
    fireEvent.click(screen.getByText("Skip tour"));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(close).toHaveBeenCalledTimes(2);
  });
});
