import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LanguageChip, speaksHindi } from "../src/components/Languages";

describe("language chip", () => {
  it("shows both languages, and marks the Hindi one for the browser", () => {
    render(<LanguageChip languages={["en", "hi"]} />);
    expect(screen.getByTestId("languages")).toHaveTextContent("English · हिन्दी");
    expect(screen.getByText(/हिन्दी/)).toHaveAttribute("lang", "hi");
  });
  it("is not shown for a character who speaks English only", () => {
    const { container } = render(<LanguageChip languages={["en"]} />);
    expect(container).toBeEmptyDOMElement();
    expect(speaksHindi(["en"])).toBe(false);
  });
});
