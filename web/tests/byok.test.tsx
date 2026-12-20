import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ByokPanel } from "../src/components/ByokPanel";
import { getKey, removeKey } from "../src/lib/byok";

const KEY = "AIza" + "x".repeat(35);
afterEach(() => { removeKey(); vi.restoreAllMocks(); });

describe("BYOK", () => {
  it("keeps the key in sessionStorage only and removes it", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ ok: true })));
    render(<ByokPanel />);
    fireEvent.click(screen.getByText("Use my own Gemini API key"));
    fireEvent.change(screen.getByLabelText("Gemini API key"), { target: { value: KEY } });
    fireEvent.click(screen.getByText("Save key"));
    await waitFor(() => expect(screen.getByText("Remove my key")).toBeInTheDocument());
    expect(sessionStorage.getItem("verity.byok")).toBe(KEY);
    expect(localStorage.getItem("verity.byok")).toBeNull();
    fireEvent.click(screen.getByText("Remove my key"));
    expect(getKey()).toBeNull();
  });
  it("rejects a malformed key without sending it", async () => {
    const f = vi.spyOn(globalThis, "fetch");
    render(<ByokPanel />);
    fireEvent.click(screen.getByText("Use my own Gemini API key"));
    fireEvent.change(screen.getByLabelText("Gemini API key"), { target: { value: "sk-nope" } });
    fireEvent.click(screen.getByText("Save key"));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("doesn't look like"));
    expect(f).not.toHaveBeenCalled();
  });
});
