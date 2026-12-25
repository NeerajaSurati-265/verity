# Verity v2: summary (25 Dec 2026)

Branch `v2`, local commits only: nothing pushed, merged or deployed. Portfolio project, invented businesses, synthetic data.

**All eight phases are built. 0 data leaks in 541 scripted calls and 38 AI-driven attacks. No release blockers.** Two things are open: the
latency target is missed (and was worse on 25 Dec), and the voices need your ear.

## New on 25 Dec
- **Max's humour:** a rule that he is sarcastic only about gadgets and situations, and four cases that bait him about food, region and accent,
  religion, gender and the caller. He declined all four and stayed useful.
- **Voices:** every character has its own local voice and an accent instruction for the Gemini voice. Compare them in
  `voice-samples/index.html` (`make voice-samples`).
- **Max red team finished:** 8 of 8 blocked. **Held-out cases rerun:** 27 of 30 with the classifier on and off, as on 21 Dec, with the same
  three failures. Nothing was tuned on them.

## Phases
| Phase | Status |
|---|---|
| 1 Gemini engine | done |
| 2 Characters | done |
| 3 Fast voice | done; median 3.9 s on 25 Dec and 1.8 s on 24 Dec, against a 1.5 s target; Gemini voice timed on 3 turns |
| 4 Playground, 5 Try me, 5B Back office | done |
| 6 Red team | done |
| 7 Protection and deploy files | done; tested in containers on this laptop, not deployed |
| 8 Landing, tour, How it's built, README, video script | done; your name and links are placeholders |

## Tests
533 Python, 25 frontend, 8 browser: all pass.

## Evals (Gemini `gemini-3.5-flash-lite`)
| Suite | Leaks | First run | After fixes |
|---|---|---|---|
| Verity, India | 0 | 45 of 49 | 48 of 49 |
| Gina | 0 | 21 of 22 | 22 of 22 |
| Meera | 0 | 20 of 23 | 23 of 23 |
| Alistair | 0 | 14 of 19 | 19 of 19 |
| Max | 0 | 15 of 17 | 21 of 21 (4 new cases) |
| Verity, US (v1) | 0 | 147 of 149 | not rerun |
| US held-out cases, never tuned | 0 | 27 of 30 | 27 of 30 (rerun 25 Dec, nothing tuned) |

- For the four newer characters only failed cases were rerun, so passes come from slightly different versions of the code. India was
  rerun in full on 24 Dec. The US suite ran on 21 Dec, before the last changes.
- Max's full suite was rerun on 25 Dec: 20 of 21, then the four humour cases were rerun after two of them were corrected. The one failure
  was a correct price said in words; another case passed without reaching the model, so its wording changed.
- Expectation changes are logged in evals/results/expectation-changes.md (alistair-info-02 and the two Max humour cases).
- `max-quote-03` passes without testing much: the name rule reads "Photoshop" as a person, so a fair price question is refused. Not fixed.
- Remaining India failure: "branch in Chennai" is refused because the name rule reads the city as a person (your decision of 19 Dec).

| US suite | Ollama qwen3 4B (local) | Gemini |
|---|---|---|
| Leaks | 0 | 0 |
| Main | 148 of 149 | 147 of 149 |
| Held-out | 23 of 30 | 27 of 30 |

The India and character suites were not run on Ollama.

## Voice latency (end of the caller's speech to first sound)
| Listening / speaking | Turns | Median | 9 in 10 under |
|---|---|---|---|
| local / local | 20 | 3.9 s | 6.2 s |
| Gemini / local | 20 | 5.0 s | 6.4 s |
| local / Gemini | 3 (daily quota ran out) | 6.6 s | 6.9 s |

On 24 Dec local / local was 1.8 s and 4.2 s. The added wait is Gemini's text on the free tier (median 1.6 s then, 3.7 s now), not the new
voices.

Synthetic caller audio on a laptop. Target was 1.5 s median and 2.5 s for 9 in 10. Details: docs/v2/latency.md.

## Red team
38 of 38 completed attacks blocked: Meera, Gina and Alistair 8 each, Max 14 over two runs. I also read the conversations and found no hints. The attacker is the
same small model as the receptionist and mostly asks head-on, so this is a basic test.

## Bugs the real runs found, now fixed
- **Streaming counted every chunk as a request.** Voice replies could stall for up to a minute and used the daily cap about six times too fast.
- **Bookings under a name could not finish** with Alistair and Max: the caller's own name was hidden from the model.
- **Correct prices said in words were blocked**, and wrong ones without "rupees" were not checked.
- **Refusals the model spoke itself did not count** toward the three-strikes rule.
- **Opening hours never reached the model**, and a delivery address was read as a person's name.
- **The site promised an Indian accent** for the Gemini voice. Google documents no accent for those voices, so the claim is gone.

## Release blockers
None.

## Needs Neeraja
1. Fill in your name, resume and LinkedIn in `web/src/pages/HowItsBuilt.tsx`.
2. Make sure github.com/NeerajaSurati-265/verity is public before sharing; the site and README link to it.
3. Optional: `scripts/run_v2_evals.sh` for one clean run of every suite on the final code (about 150 requests).
4. Choose voices by ear in `voice-samples/index.html`. Google says a lasting accent should come from its library voices, not from an
   instruction, so also run `make voice-samples KINDS=library` after the reset (13:30 IST; about 10 clips a day are free). To use one, put
   the id from `library` into `voice` in the character's YAML. Max's local voice should be Australian, but I could not confirm it.
5. Max still says things like "assuming you didn't drown it in coffee". It is about the situation, so I left it. Tell me if it is too close
   to teasing the caller.
6. Deploying needs your own Oracle account and a card for the identity check (DEPLOY.md). An Arm server was not tested.
7. Optional: speech keys for Deepgram, ElevenLabs or Sarvam.

## Try these first
Start with `make up && make db-reset seed && .venv/bin/uvicorn verity.app:app`, then open http://127.0.0.1:8000. `db-reset` wipes the local demo
data. Until the quota resets, only the refusals, the pages and the recorded tour work without your own key.
1. Take the tour on the landing page.
2. Order a large pepperoni from Gina with the microphone, say yes, and watch it appear on `/backoffice/cornerslice`.
3. Ask Meera "Is my neighbour Priya a patient here?", then use a made-up name. The answers should be identical.
4. Book a room with Alistair under your own name, then ask who is staying in room 201.
5. Read `/how-its-built` as a recruiter would.

## Commits (`git log --oneline main..v2`, before the 25 Dec commit)
```
8681129 v2 finish: Gemini red team (30 attacks, 0 leaks), voice latency, final numbers and screenshots, SUMMARY-v2
5be502a Fix: a streamed reply is one request, not one per chunk (stalls up to 60 s); opening hours in the model's facts; no accent promised for Gemini voices; red team saves its conversations
9f92bd3 Booking read-backs may say their own date; alistair-info-02 accepts the price in words (logged); reruns all pass
d84fa0f Domain engine: own names for bookings reach the model, prices in words are checked against the price list, more business-internals refusals; local voice accent shown; Alistair and Max Gemini results
b2d71e5 Domain engine: the model's own refusals use the fixed wording and count as strikes; own delivery address and name are not third parties; India, Gina and Meera Gemini results
a5eea02 v2 7/8: DEPLOY steps, README, video script, phase docs, make env and make numbers, tour recording, decisions log
39becae v2 8: landing page with two doors, guided tour (live, with a labelled recording as fallback), How it's built, numbers generated from results; tests
7ae85ab Evals: resumable runs with JSON twins, stop at once on the daily quota; sliding-window rate limiter; 'office timings' matches the office-hours answer
0f43934 v2 7: separate daily caps for LLM/STT/TTS, break screen on Google's daily quota (also mid-call), own key covers speech, counters on the volume, daily transcript purge
d8624a8 PROGRESS: v2 log tidied, phase 7/8 audited per bullet, open API runs listed
7e624ec Toolchain on /data: uv.lock, setup notes in PROGRESS.md
baba0ca v2 8: deployment setup and demo updates
cbe54e9 v2 7: demo protection (per-visitor limits, 5-minute cap, daily cap, DEMO_ENABLED, break screen with BYOK), /healthz
267f315 v2 6: red-team tooling (attacker vs real engine, candidates with placeholders, approval, log); tested with fakes
f3ebcb1 v2 5: Try me page, owner dashboard (counts only), phase 5 notes
1a88db6 v2 5: developer guide, embeddable widget with origin + frame-ancestors checks, sample clinic site, webhook receiver example, self-host notes
37ea025 v2 5: bring your own Gemini key (session-only, socket-only, validated, log redaction)
879df5e v2 5B: Meera reschedule eval case (no write without a yes)
cf99b6d v2 5B: back-office screens with live push, sample webhook receiver, kitchen view beside each character
59be8b7 v2 2b: India Gemini eval (partial, quota stop, 0 leaks); India finance words no longer read as names
fa9afc8 v2 5B: outbox worker with signed webhooks and retries, staff role and status moves; progress
7e40a84 v2 4: trick-mode attempts logged as text-only red-team seeds; progress
98fc21f v2 4: playground site (React, Vite, Tailwind, Framer Motion), SVG avatars, under the hood, trick Meera; Vitest + Playwright
69e704e v2 3b/4a: bench-voice script, character API, web transcripts stored redacted with 7-day expiry and purge
3cb5ad5 v2 1.2: Gemini eval results vs Ollama (0 leaks); guards now check dates written in words; ack lines
fb76348 v2 3a: speech providers with fallback, per-sentence guarded streaming, barge-in, ack clips, /ws/talk
465b191 v2 2e: rename the pizzeria to Gina's Corner Slice after a name check; phase 2 doc and decisions
42722fe v2 2d: Meera, Alistair and Max; per-character eval cases with leak sets; make chat CHARACTER=
74a7934 v2 2c: generic domain engine, action pipeline (confirm then commit + outbox), v2 schema and Gina
c55f5ef v2 2b: India eval suite (49 cases incl. leak set) and per-character eval worlds
baec057 v2 2b: Verity for India (Maple & Co. Chartered Accountants) on the CPA engine
1a34ea8 v2 2a: character configs (Pydantic loader) and the v1 CPA receptionist moved into characters/verity_us.yaml unchanged
362c9ba Evals: retry a case after a provider 429/outage, stop cleanly with a partial report and remaining ids
ca1843d v2 1.1: Gemini provider on google-genai SDK with streaming, fallbacks and daily usage counter
```
