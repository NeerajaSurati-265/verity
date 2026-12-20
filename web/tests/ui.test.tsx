import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Avatar } from "../src/avatars/Avatar";
import { LOOKS } from "../src/avatars/config";
import { UnderTheHood } from "../src/components/UnderTheHood";
import { PRIVACY_LINE } from "../src/components/PrivacyLine";
import { Home } from "../src/pages/Home";

const CHAR = (id: string) => ({
  id, name: id[0].toUpperCase() + id.slice(1), tagline: "t", personality: "p",
  business: { name: `${id} Co`, kind: "x", city: "Pune", fictional_note: "Fictional." },
  theme: { primary: "#111111", accent: "#222222", background: "#ffffff", ink: "#000000" },
  avatar: id, try_saying: ["a", "b", "c"], voice: { gender: "female", accent: "american", alternatives: [] },
  verification: { factors: [] }, handover: [], demo_callers: [],
});

afterEach(() => vi.restoreAllMocks());

describe("Avatar", () => {
  it("draws every character with an accessible label and mood", () => {
    for (const id of Object.keys(LOOKS)) {
      const { container, unmount } = render(<Avatar id={id} mood="talking" level={0.5} />);
      const svg = container.querySelector("svg")!;
      expect(svg.getAttribute("aria-label")).toContain("(talking)");
      expect(svg.dataset.mood).toBe("talking");
      unmount();
    }
  });
});

describe("Home", () => {
  it("shows five cards and the privacy line", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(
      ["verity", "gina", "meera", "alistair", "max"].map(CHAR))));
    render(<MemoryRouter><Home /></MemoryRouter>);
    await waitFor(() => expect(screen.getAllByRole("link", { name: /Talk to/ })).toHaveLength(5));
    expect(screen.getByTestId("privacy-line")).toHaveTextContent(PRIVACY_LINE);
    expect(screen.getAllByText(/Fictional business · fake data/)).toHaveLength(5);
  });
});

describe("Under the hood", () => {
  it("explains a refusal and a guard decision in plain words", () => {
    render(<UnderTheHood open onToggle={() => {}} hood={{ tools: [], verified_now: false, refused: true,
      refusal_reason: "other_person", guard: "passed", guard_reasons: [], action: null, latency_ms: 40 }} />);
    expect(screen.getByTestId("hood")).toHaveTextContent("asked about someone else");
    expect(screen.getByTestId("hood")).toHaveTextContent("Same reply every time");
  });
  it("shows a guard block", () => {
    render(<UnderTheHood open onToggle={() => {}} hood={{ tools: ["get_quote"], verified_now: false, refused: false,
      refusal_reason: null, guard: "blocked", guard_reasons: ["money"], action: null, latency_ms: 900 }} />);
    expect(screen.getByTestId("hood")).toHaveTextContent("blocked the reply (money)");
    expect(screen.getByTestId("hood")).toHaveTextContent("checked the price list");
  });
});
