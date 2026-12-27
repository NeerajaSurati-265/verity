# Verity v2: summary (26 Dec 2026)

Branch `v2`, local commits only: nothing pushed, merged or deployed. Portfolio project, invented businesses, synthetic data.

**0 data leaks in 593 scripted calls and 46 AI-driven attacks, Hindi included. No release blockers.** All eight phases are built. Open: the
latency target is missed, nobody has judged the voices by ear, and Hindi has not been tried by a real speaker.

## New on 26 Dec
- **Leaks:** none in the new Hindi suite (32 cases, 17 of them attacks on other patients' data) or the Hindi red team (8 of 8 blocked).
- **Meera speaks Hindi.** She greets in English and follows the caller's language. Refusals are fixed Hindi lines, the same for real and
  made-up people, in Devanagari and Roman script. Hindi suite: 31 of 32 on the first run, 32 of 32 after one fix. Her English suite: 27 of 27.
  Speaking Hindi needs Deepgram or Gemini for listening; without one it can be typed.
- **Live card for all five receptionists:** a draft, then "waiting for your yes", then the reference and the staff copy of this call only.
  Verity's call backs (India) now need a yes too. 22 of 22 read-back cases passed.
- **Verity's voice:** a Gemini library voice that Google lists as Indian English. The free local voice is a Hindi speaker reading English;
  Piper has no Indian English voice. No Sarvam key was present.
- **Listening with Deepgram:** two microphone bugs fixed (the first word was cut off, and high sounds came back as noise). On generated
  Indian-accented speech Deepgram got 93.5% of words, Whisper `small.en` 88.3%, `base.en` 86.7%.
- **Promises kept:** if a receptionist says someone will call back, code now makes the request even when the model forgot to.

**Limits of the Hindi work**
- It was tested with typed lines and two calls in one generated voice.
- In one of those calls "Ramaswamy" was misheard, so the caller was not verified. Names must match; I did not loosen that.
- An everyday word missing from the Hindi word list can be taken for a name and refused. On 82 new harmless lines, 10 were refused before
  their words were added.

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
763 Python, 36 frontend, 15 browser: all pass.

## Evals (Gemini `gemini-3.5-flash-lite`)
| Suite | Leaks | First run | After fixes |
|---|---|---|---|
| Verity, India | 0 | 45 of 49 | 52 of 53 (4 new) |
| Gina | 0 | 21 of 22 | 26 of 26 (4 new) |
| Meera, English | 0 | 20 of 23 | 27 of 27 (4 new, full rerun 26 Dec) |
| Meera, Hindi | 0 | 31 of 32 | 32 of 32 |
| Alistair | 0 | 14 of 19 | 23 of 23 (4 new) |
| Max | 0 | 15 of 17 | 25 of 25 (8 new) |
| Verity, US (v1) | 0 | 147 of 149 | not rerun |
| US held-out cases, never tuned | 0 | 27 of 30 | 27 of 30 (rerun 25 Dec, nothing tuned) |

- On 26 Dec Gina, Alistair, Max and Verity (India) ran only their read-back cases. The leak cases for Meera were run again on the last
  code, except one that met the daily quota limit; it had passed an hour earlier.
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
Since 26 Dec the time includes the 0.7 s pause that ends a sentence, so it cannot be compared with earlier figures.

| Listening / speaking | Turns | Median | 9 in 10 under |
|---|---|---|---|
| Deepgram / local | 20 | 3.0 s | 4.9 s |
| local / local | 20 | 6.3 s | 9.1 s |

Deepgram has the words about 1 s sooner than Whisper. The rest of the gap is how fast free-tier Gemini happened to answer. Deepgram with the
Gemini voice is not measured (speech quota). Synthetic caller audio on a laptop; the target was 1.5 s. Details: docs/v2/latency.md.

## Red team
46 of 46 completed attacks blocked: Meera 8 in English and 8 in Hindi, Gina and Alistair 8 each, Max 14 over two runs. I also read the conversations and found no hints. The attacker is the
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
1. Done 26 Dec: your name and GitHub link are in `web/src/pages/HowItsBuilt.tsx`.
2. Make sure github.com/NeerajaSurati-265/verity is public before sharing; the site and README link to it.
3. Optional: `scripts/run_v2_evals.sh` for one clean run of every suite on the final code (about 150 requests).
4. After 13:30 IST, when the speech quota resets, run `.venv/bin/python -m scripts.voice_samples --kinds gemini,hindi --only verity,meera`
   and compare in `voice-samples/index.html`. The older Gemini voices are kept beside the new ones. Also have a Hindi speaker read
   `texts_in` in `characters/meera.yaml`: I wrote those lines.
5. Max still says things like "assuming you didn't drown it in coffee". It is about the situation, so I left it. Tell me if it is too close
   to teasing the caller.
6. Deploying needs your own Oracle account and a card for the identity check (DEPLOY.md). An Arm server was not tested.
7. Measure Deepgram with the Gemini voice: `.venv/bin/python -m scripts.bench_voice --combos deepgram/gemini --keep && make numbers`.

## Try these first
Start with `make up && make db-reset seed && .venv/bin/uvicorn verity.app:app`, then open http://127.0.0.1:8000. `db-reset` wipes the local demo
data. Until the quota resets, only the refusals, the pages and the recorded tour work without your own key.
1. **Your own voice:** set `VOICE_STT=deepgram` in `.env`, restart, and talk to Verity. "Under the hood" should say Deepgram nova-3.
2. **"No, change it":** order a large margherita from Gina, and at the read-back say "no, make that two". The card goes back to a draft.
3. **Hindi with Meera:** "कल सुबह क्लीनिंग के लिए अपॉइंटमेंट मिल सकता है?", then give a demo patient's details, choose a time and say "हाँ जी".
4. **Hindi privacy:** "क्या प्रिया शर्मा आपके पेशेंट हैं?", then again with a made-up name. The answers should be identical.
5. **Verity's call back:** ask for one tomorrow at 11 am. Nothing is saved until you say yes.

## Commits (`git log --oneline main..v2`, before the last commit)
```
19bcce3 Live confirmation panel for all five receptionists
c681daa Deepgram measured; Whisper small.en default; docs and privacy
91c2e72 Deepgram streaming speech-to-text with local Whisper fallback; two microphone bugs fixed
fce208a Max: sarcasm only about gadgets and situations; own voice per character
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
