import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CollectionsBoard } from "../src/components/CollectionsBoard";
import { OutcomePanel } from "../src/components/OutcomePanel";
import { NoCall } from "../src/pages/Talk";
import type { Check } from "../src/lib/board";

const checks: Check[] = [
  { id: "verified_first", title: "Right person verified before any account detail", result: "pass", evidence: "Verified at turn 2. First account detail at turn 3.", turns: [2, 3] },
  { id: "tone", title: "No threats or shaming", result: "fail", evidence: "Wording not allowed (legal) at turn 4.", turns: [4] },
];
const transcript = [{ who: "agent", text: "Hello" }, { who: "caller", text: "[date of birth given]" }, { who: "agent", text: "Your EMI" }, { who: "agent", text: "bad words" }];
const call = { id: 7, borrower: "Asha Rao", account: "XXXXXX1234", disposition: "link_sent", reminders: "active", started_at: "2026-07-10T08:30:00Z", callback_at: null,
  promised_for: null, promise_paise: null, link_status: "sent", link_paise: 425000, compliant: false, scorecard: checks };

let sockets: { url: string; onmessage?: (m: { data: string }) => void }[] = [];
function fakeSockets() {
  sockets = [];
  vi.stubGlobal("WebSocket", class { onmessage?: (m: { data: string }) => void; constructor(public url: string) { sockets.push(this); } close() {} });
}
afterEach(() => { vi.unstubAllGlobals(); sessionStorage.clear(); });

it("marks the exact turns behind a check, and only the payment system marks the link paid", () => {
  fakeSockets();
  render(<OutcomePanel callId="abc" />);
  expect(sockets[0].url).toContain("/ws/backoffice/pankh?call=abc");
  act(() => sockets[0].onmessage!({ data: JSON.stringify({ calls: [{ ...call, transcript, link_token: "t1" }] }) }));
  expect(screen.getByTestId("outcome")).toHaveTextContent("Payment link sent");
  expect(screen.getByTestId("badge")).toHaveTextContent("Check failed");
  const marked = () => [...document.querySelectorAll('[data-highlight="true"]')].map((e) => e.id);
  expect(marked()).toEqual([]);
  fireEvent.click(screen.getByTestId("check-tone"));
  expect(marked()).toEqual(["turn-4"]);
  fireEvent.click(screen.getByTestId("check-verified_first"));
  expect(marked()).toEqual(["turn-2", "turn-3"]);
  const fetched = vi.fn().mockResolvedValue(new Response("{}"));
  vi.stubGlobal("fetch", fetched);
  fireEvent.click(screen.getByRole("button", { name: /Pay ₹4,250 \(simulated\)/ }));
  expect(fetched).toHaveBeenCalledWith("/api/pankh/pay/t1", { method: "POST" });
  expect(screen.getByTestId("outcome")).toHaveTextContent("not paid yet");
});

it("board: summary, columns, and no transcript for a call this visitor did not have", () => {
  fakeSockets();
  render(<CollectionsBoard />);
  const compliance = { calls_today: 2, compliant: 1, percent: 50, failures: [{ id: "tone", title: "No threats or shaming", count: 1 }] };
  act(() => sockets[0].onmessage!({ data: JSON.stringify({ calls: [call, { ...call, id: 6, disposition: "wrong_party", compliant: true }], compliance, outbox: [] }) }));
  const board = screen.getByTestId("collections");
  expect(board).toHaveTextContent("2 calls, 50% with no failed check");
  expect(board).toHaveTextContent("No threats or shaming: 1 failed");
  expect(screen.getByTestId("column-wrong_party")).toHaveTextContent("(1)");
  expect(screen.getByText("Export CSV").getAttribute("href")).toContain("start=2026-07-10&end=2026-07-10&format=csv");
  fireEvent.click(screen.getByTestId("column-none").querySelector("button")!);
  expect(screen.getByTestId("call-detail")).toHaveTextContent("shown only to the visitor who had it");
});

it("says why Kiran won't call", () => {
  render(<NoCall name="Kiran" reason="outside_hours" time="8:30 p.m." onBack={() => {}} />);
  expect(screen.getByTestId("no-call")).toHaveTextContent("Kiran won't call now");
  expect(screen.getByTestId("no-call")).toHaveTextContent("8:30 p.m. for the borrower: outside permitted hours");
});
