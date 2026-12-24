# Phase 8: show it off

## Built
| Piece | Where |
|---|---|
| Landing page with two doors, Demo and Try me | `/`, `web/src/pages/Landing.tsx` |
| 60-second tour, offered on the first visit to `/` or `/play`, skippable at any point | `web/src/components/Tour.tsx`, `web/src/lib/tour.ts` |
| How it's built: diagram, leak prevention, results, latency, trade-offs, what's next | `/how-its-built` |
| Numbers for the site and README | `make numbers` -> `web/src/data/numbers.json` |
| README, video script | `README.md`, [demo-video-script.md](demo-video-script.md) |

- **The tour is live.** It sends preset lines to the real engine without sound. Meera's refusal needs no model call; Gina's order does. If
  the demo is on a break, busy or too slow (15 s without a word), it plays a recording of an earlier real call and says so.
  `python -m scripts.record_tour` makes the recording.
- **Numbers are never typed in.** A missing result is null and shows as "not measured yet". The score uses the newest result of each case,
  so rerunning a category replaces only its cases.
- **Your part:** the name, resume and LinkedIn placeholders at the bottom of `web/src/pages/HowItsBuilt.tsx`.

## Tests
web/tests/landing.test.tsx, web/tests/tour.test.tsx, tests/test_numbers.py, and two Playwright tests (tour end to end, no sideways
scrolling on a phone-sized screen).

## Resume bullet (numbers from `make numbers`, 24 Dec 2026)
> Built Verity, five AI voice receptionists on one Python/FastAPI engine (Gemini, Postgres, React) that verify callers in code before
> sharing any record: 0 data leaks in 537 scripted test calls and 30 AI-driven attacks, with a 1.8 s median voice response.

Portfolio project on synthetic data; say so if asked. Check the numbers again before using it.
