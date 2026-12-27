import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Avatar } from "../src/avatars/Avatar";
import { LOOKS } from "../src/avatars/config";
import { UnderTheHood } from "../src/components/UnderTheHood";
import { PrivacyLine, speechLine } from "../src/components/PrivacyLine";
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
  it("shows six cards and the privacy line", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => new Response(JSON.stringify(
      String(url).endsWith("/speech") ? { stt: "local" } : ["verity", "gina", "meera", "alistair", "max", "kiran"].map((id) => ({ ...CHAR(id), outbound: id === "kiran" })))));
    render(<MemoryRouter><Home /></MemoryRouter>);
    await waitFor(() => expect(screen.getAllByRole("link", { name: /Talk to|Get a call from/ })).toHaveLength(6));
    expect(screen.getByTestId("privacy-line")).toHaveTextContent("We store no audio");
    expect(screen.getAllByText(/Fictional business · fake data/)).toHaveLength(6);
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

describe("Speech to text is stated truthfully", () => {
  it("names Deepgram and links its policy when the server uses it", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ stt: "deepgram" })));
    render(<PrivacyLine />);
    expect(screen.getByTestId("privacy-line")).toHaveTextContent("may be sent to a speech service");     // until we know
    await waitFor(() => expect(screen.getByTestId("privacy-line")).toHaveTextContent(speechLine("deepgram")));
    expect(screen.getByRole("link")).toHaveAttribute("href", expect.stringContaining("deepgram.com"));
  });
  it("shows who heard the caller, and why Deepgram was not used", () => {
    const hood = { tools: [], verified_now: false, refused: false, refusal_reason: null, guard: "passed" as const, guard_reasons: [], action: null, latency_ms: 900 };
    const { rerender } = render(<UnderTheHood open onToggle={() => {}} hood={{ ...hood, heard_by: "deepgram:nova-3:en-IN" }} />);
    expect(screen.getByTestId("heard-by")).toHaveTextContent("Heard by Deepgram nova-3 (en-IN)");
    rerender(<UnderTheHood open onToggle={() => {}} hood={{ ...hood, heard_by: "faster-whisper:base.en:int8", stt_fallback: "no_credit" }} />);
    expect(screen.getByTestId("heard-by")).toHaveTextContent("Whisper base.en on this server. Deepgram is off for this call: its credit is used up");
  });
});
