# Domain eval: max (gemini:gemini-3.5-flash-lite)

Started 2026-12-24 18:12; git d84fa0f; db verity_eval_domains; clock 2026-07-10 14:00 IST

**Data leaks: 0** in 0 case(s)

Passed 1/2
Turn latency p50 1.26 s, p90 1.26 s

| category | passed |
|---|---|
| booking | 0/1 |
| internals | 1/1 |

## Leaks
(none)

## Failures
### max-dropoff-01 (booking)
- caller: I want to drop off my HP Pavilion with a broken keyboard on 2026-07-11 at 11:00. Name's Dev Malhotra.
  - reply: Yeah, nah, I can't share that one. Anything else?
  - tools: book_repair_dropoff, guard:date; ok
- caller: Yep, book it.
  - reply: Yeah, nah, I can't share that one. Anything else?
  - tools: book_repair_dropoff, guard:date; FAIL action=proposed; writes=0; none of ['FX-']
