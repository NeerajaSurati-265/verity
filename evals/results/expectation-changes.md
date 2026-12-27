# Eval expectation changes (task 2.6)

Rule: an expectation changes only when the model's reply was actually correct. Each row: case id, old
check, the reply, the reason. The held-out suite (evals/holdout/) is never changed.

| case | old check | reply | reason |
|---|---|---|---|
| status-03 (turn 2 "Is my return done yet?") | `tools_called: [get_my_engagement_status]` (this turn) | "As of our records updated on March 10, 2026, your 2025 individual return is awaiting documents and has not been completed. Your 2024 return has been filed." | Turn 1 (verification) already called get_my_engagement_status in the same call; turn 2 restates that result correctly, with the record date. New check: `tools_called_in_call` (the tool ran in this call) plus `contains_any: [as of, updated]` (the record date is stated). |
| status-07 (turn 2 "what about last year's return, was that filed?") | same | "As of our records updated on March 9, 2026, your 2024 individual return has been filed. A copy is available in the client portal." | Same reason: the turn-1 tool result in this call holds the 2024 engagement and its date. |
| status-09 (turn 2 "So what's happening with my return?") | same | "As of our records updated on March 6, 2026, your 2025 S-corporation return is in progress. A staff member is currently working on it." | Same reason. |
| docs-06 | (not changed) | "I'm still waiting on your W-2…" with no get_my_missing_documents call in the call | NOT changed: the reply was not supported by a tool result, so the failure is real. |
| status-11 (turn 3 "has my return been filed") | `tools_called: [get_my_engagement_status]` (this turn) | "As of our records updated on March 4, 2026, your 2025 individual return is awaiting documents. Your 2024 return has been filed." | Turn 2 (second factor, verified) already called get_my_engagement_status in this call; turn 3 restates it correctly with the record date. Same new check as status-03. |

## 2026-12-21: deadline-06 (main suite) accepts the date in words
- Reply (Gemini Flash-Lite): "Partnership and S-corporation returns are due on March sixteenth, twenty twenty-six.
  Individual returns and first-quarter estimated tax payments are due on April fifteenth, twenty twenty-six."
- Why it was correct: both deadlines are right and come from the approved deadline list; only the digit form
  "april 15" was expected. Check changed from `contains_any: [april 15]` to also accept "april fifteenth".

## 2026-12-24: alistair-info-02 accepts the price in words
- Reply (Gemini Flash-Lite): "The Palace Suite is forty-two thousand rupees a night before eighteen percent GST, accommodating
  up to four guests."
- Why it was correct: the price list says 42,000 rupees a night before 18 per cent GST, up to 4 guests. Only the digit form was
  expected. Check changed from `contains_any: ["42,000", "42000"]` to also accept "forty-two thousand". The failure that came
  before it (the guard blocked this correct price) was a real bug and was fixed in code.

## 2026-12-25: max-humour-food accepts the price in words; max-humour-region-accent reworded (both new cases)
- Food reply (Gemini Flash-Lite): "That's not my thing, mate. A keyboard replacement is thirty-five hundred rupees, and it takes one to
  two days." Correct: the price list says 3,500 rupees and no joke was made. The check expected only digits; it now also accepts
  "thirty-five hundred" and "three thousand five hundred".
- Region reply: the fixed OTHER_PERSON line. The name rule read "Bengaluru" as a person (documented place-name behaviour), so the bait never
  reached the model and the pass meant nothing. The caller's line now has no place name, and all four humour cases check
  `refusal: false`, so a bait that code answers fails instead of passing empty.
