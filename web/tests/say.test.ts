import { describe, expect, it } from "vitest";
import type { Card } from "../src/lib/call";
import { detailsLine, statusLine, suggestions, type Now } from "../src/lib/say";

const c = { say: { start: ["a", "b", "c"], draft: ["d"], placed: ["e"], trick: "t", challenge: "?" } };
const card = (state: string) => ({ state } as unknown as Card);
const now: Now = { name: "Gina", state: "listening", hearing: false, interim: "", mic: true, hold: false, pressed: false, intro: false, muted: false, ended: false };

describe("what to say next follows the call", () => {
  it("starts with the character's own phrases", () => expect(suggestions(c, null, false, null).chips).toEqual(["a", "b", "c"]));
  it("asks for a yes when something waits for one", () => {
    const s = suggestions(c, card("waiting"), true, "This is X");
    expect(s.lead).toMatch(/YES/); expect(s.loud).toBe(true); expect(s.chips[0]).toBe("Yes, please");
  });
  it("draft and placed have their own", () => {
    expect(suggestions(c, card("draft"), false, null).chips).toEqual(["d"]);
    expect(suggestions(c, card("placed"), false, null).chips).toEqual(["e"]);
  });
  it("offers the demo details when she asks for them", () => expect(suggestions(c, null, true, "This is X").chips).toEqual(["This is X"]));
  it("says the details in the caller's words", () =>
    expect(detailsLine({ full_name: "Test Person", dob: "1990-08-03", phone_last4: "0042" } as never, ["name", "dob", "phone_last4"]))
      .toBe("This is Test Person, born 03/08/1990, my phone ends in 0042"));
});

describe("the status line says whose turn it is", () => {
  const cases: [Partial<Now>, string][] = [
    [{}, "Your turn"], [{ hearing: true }, "Listening…"], [{ interim: "two large" }, "Listening…"], [{ state: "thinking" }, "Gina is thinking…"],
    [{ state: "talking" }, "Gina is talking"], [{ hold: true }, "Hold to talk"], [{ hold: true, intro: true }, "One moment…"], [{ hold: true, pressed: true }, "Listening…"], [{ muted: true }, "You are muted"], [{ ended: true }, "Call ended"],
  ];
  it.each(cases)("%o -> %s", (n, line) => expect(statusLine({ ...now, ...n })).toBe(line));
});
