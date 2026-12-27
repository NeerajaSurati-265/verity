import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ConfirmPanel } from "../src/components/ConfirmPanel";
import type { Card } from "../src/lib/call";

const card = (state: Card["state"], status: string, ref: string | null = null): Card =>
  ({ state, status, ref, title: "Your order", rows: [{ label: "1 x Margherita", value: "₹349" }, { label: "Total", value: "₹366" }] });

it("goes from draft to waiting to placed, and back to draft on a change", () => {
  const urls: string[] = [];
  vi.stubGlobal("WebSocket", class { constructor(u: string) { urls.push(u); } close() {} });
  const show = (c: Card | null) => <ConfirmPanel card={c} slug="cornerslice" callId="call-1" />;
  const { rerender } = render(show(null));
  expect(screen.queryByTestId("confirm-panel")).toBeNull();
  rerender(show(card("draft", "Not placed yet")));
  expect(screen.getByTestId("confirm-panel")).toHaveTextContent("Not placed yet");
  rerender(show(card("waiting", "Waiting for your yes")));
  expect(screen.getByTestId("confirm-panel")).toHaveTextContent("Nothing is saved until you say yes");
  expect(screen.queryByTestId("staff-copy")).toBeNull();
  rerender(show(card("draft", "Not placed yet")));
  expect(screen.getByTestId("confirm-panel").dataset.state).toBe("draft");
  expect(urls).toEqual([]);
  rerender(show(card("placed", "Placed", "NP-1300")));
  expect(screen.getByTestId("card-ref")).toHaveTextContent("NP-1300");
  expect(urls[0]).toContain("/ws/backoffice/cornerslice?call=call-1");          // only this call's records
  vi.unstubAllGlobals();
});
