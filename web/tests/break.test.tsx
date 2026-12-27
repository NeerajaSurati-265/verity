import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { removeKey } from "../src/lib/byok";
import { BreakScreen } from "../src/pages/Talk";

afterEach(() => { removeKey(); vi.restoreAllMocks(); });

describe("Break screen", () => {
  it("offers bring-your-own-key when the shared quota is used up, and goes back once a key is saved", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ ok: true })));
    const retry = vi.fn();
    render(<BreakScreen reason="daily_cap" name="Gina" onRetry={retry} />);
    expect(screen.getByTestId("break")).toHaveTextContent("Gina is taking a break");
    expect(screen.getByTestId("break")).toHaveTextContent("resets tomorrow");
    fireEvent.click(screen.getByText("Use my own Gemini API key"));
    fireEvent.change(screen.getByLabelText("Gemini API key"), { target: { value: "AIza" + "x".repeat(35) } });
    fireEvent.click(screen.getByText("Save key"));
    await waitFor(() => expect(retry).toHaveBeenCalled());
  });
  it.each([["disabled", "switched off"], ["rate_limit", "a lot of calls"], ["own_key_quota", "your own Gemini key"]])(
    "%s explains itself and does not ask for a key", (reason, words) => {
      render(<BreakScreen reason={reason} name="Max" onRetry={() => {}} />);
      expect(screen.getByTestId("break")).toHaveTextContent(words);
      expect(screen.queryByText("Use my own Gemini API key")).toBeNull();
    });
});
