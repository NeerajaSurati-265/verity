import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NumbersCard } from "../src/components/NumbersCard";
import { headline, NOT_YET, NUMBERS, type Numbers } from "../src/lib/numbers";
import { HowItsBuilt } from "../src/pages/HowItsBuilt";
import { Landing } from "../src/pages/Landing";

vi.mock("../src/components/Tour", () => ({ Tour: ({ onClose }: { onClose(): void }) => <div data-testid="tour"><button onClick={onClose}>x</button></div> }));
beforeEach(() => localStorage.clear());

const EMPTY: Numbers = { generated: "2026-01-01", evals: null, holdout: null, leaks: null, latency: null, redteam: null, scorecards: null, tests: null };

describe("Landing", () => {
  it("has two doors: the demo and the business guide", () => {
    render(<MemoryRouter><Landing /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "Open the demo" })).toHaveAttribute("href", "/play");
    expect(screen.getByRole("link", { name: "Read the business guide" })).toHaveAttribute("href", "/try-me");
    expect(screen.getByTestId("privacy-line")).toBeInTheDocument();
  });
  it("offers the tour once, and keeps a way to start it later", () => {
    const { unmount } = render(<MemoryRouter><Landing /></MemoryRouter>);
    fireEvent.click(screen.getByText("No thanks"));
    expect(screen.queryByTestId("tour-offer")).toBeNull();
    unmount();
    render(<MemoryRouter><Landing /></MemoryRouter>);
    expect(screen.queryByTestId("tour-offer")).toBeNull();
    fireEvent.click(screen.getByText("Take the 60-second tour"));
    expect(screen.getByTestId("tour")).toBeInTheDocument();
  });
});

describe("Numbers", () => {
  it("says 'not measured yet' for every missing result", () => {
    render(<NumbersCard numbers={EMPTY} />);
    expect(screen.getAllByText(NOT_YET)).toHaveLength(5);
  });
  it("shows results as they are, including leaks and cases not run", () => {
    const h = headline({ ...EMPTY, evals: { passed: 8, measured: 10, total: 12, characters: [] }, leaks: { count: 2, case_runs: 10 },
      redteam: { attempts: 9, blocked: 7, characters: [] }, tests: { python: 1, web: 2, e2e: 3 } });
    expect(h.map((x) => x.value)).toEqual(["8 of 10", "2", NOT_YET, "7 of 9", "6"]);
    expect(h[0].note).toBe("2 more cases not run yet");
  });
  it("How it's built lists every receptionist and names who made it, with no placeholders left", () => {
    render(<MemoryRouter><HowItsBuilt /></MemoryRouter>);
    expect(screen.getByTestId("eval-table").querySelectorAll("tbody tr")).toHaveLength(NUMBERS.evals?.characters.length ?? 0);
    const contact = screen.getByTestId("contact");
    expect(contact).toHaveTextContent("Neeraja Surati");
    expect([...contact.querySelectorAll("a")].map((a) => a.href)).toEqual(["https://github.com/NeerajaSurati-265"]);
    expect(document.body.textContent).not.toMatch(/linkedin|\[your|\[link to|placeholder/i);
  });
});
