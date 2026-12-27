# PROGRESS

Autonomous build log. A new session should read this file, CLAUDE.md and
`git log --oneline -30`, then continue from the first task that isn't done.

## 2026-12-27 (evening): bigger call screen, more human characters (never push, no co-author lines, at most ~150 Gemini requests)

- [x] 1 Leaks: **0** in 129 Gemini eval cases run for this task (each character's leak set, new `manners` cases, affected cases) and 0 in 4 red-team attempts on Gina.
  Not rerun: the full suites, and Kiran's scorecard cases beyond pay-now and hardship.
- [x] 2 `verity/manners.py`: one small sound at most, "anything else?", one offer, a goodbye. Same rules checked on every eval turn. Decisions in CLAUDE.md section 11.
- [x] 3 Call screen (`web/src/components/CallScreen.tsx`): fills 1366x768 and 1920x1080 without page scrolling, stacks at 390x844.
  Screenshots: `docs/v2/screenshots/call-*.png`.
- [x] 4 Found by reading the replies, not by the checks: Max's goodbye was blocked by the guard after the caller said "cheers" (the case still passed), and Alistair
  copied a time from a prompt example. Both fixed, with a test for every closing line.
- [ ] 5 Latency: after the change 3.1 s (8 turns) and 5.7 s (4 turns), before it 2.1 s and 2.3 s, alternated. Old and new prompts sent back to back: median 0.86 and
  1.04 s, mean 0.99 and 1.01 s. So mostly Gemini, but up to 0.2 s of our own is possible. **Run `make bench-voice` again on a calm day.**
- [ ] 6 By ear, by the owner: is `<laugh>` audible with the Gemini voice (Gina, Max)? It is not read out as a word (checked with speech recognition on two clips).
  Gina's clip could not be made: the daily speech cap was reached.
- Stop point: about 149 of the ~150 Gemini requests are used. No leak, quota not exhausted.

## 2026-12-27: real-microphone fixes (never push, no co-author lines, at most ~60 Gemini requests)

- [x] 1 Causes, reproduced with recorded clips in the real page (`python -m scripts.mic_check`, docs/v2/mic-check.json, "before" and "after"):
  - The hand test very probably ran on **local Whisper**: `VOICE_STT` was not set and no Deepgram second was counted. Whisper writes invented sentences for noise.
  - The browser stopped the character after about 60 ms of **loud sound**, words or not, also in the intro. Any one interim word did it too.
  - **Automatic gain** makes distant talk as loud as the caller, and Deepgram writes it with 0.99 confidence.
  - A split date of birth became two turns. Two playback races could overlap clips. A 700 ms pause really was about 810 ms at 44.1 kHz.
- [x] 2 Fixes: turn gate, loudness meter before gain, 500 ms pause, half-said turns joined, keyterms, Hold to talk, "Best with earphones",
  debug log. Decisions in CLAUDE.md section 11.
- [x] 3 Clips after the fixes, on Deepgram: echo 4 stops -> 0; distant talk 9 -> 1; others talking after the caller has spoken: 0. A real
  interruption still works, 1 to 2 s after the caller starts (Deepgram sends words about once a second).
- [x] 4 Cost: words ready 0.62 s -> 0.81 s, first audio 2.02 s -> 2.15 s, same session (8 and 12 turns). 27 Gemini requests.
- [ ] 5 **Word accuracy on the owner's voice: not measured yet.** The owner is away and records later (`python -m scripts.phrase_check --list`;
  docs/v2/phrases.json holds only a synthetic voice, which is no substitute). After that, the hand test in Chrome and Firefox. No
  real loudspeaker or microphone has been used yet, so echo removal in either browser is untested.
- Known limits: somebody as loud as the caller, or talking before the caller's first words, is still heard. With Whisper an interruption
  works only after the whole sentence.

## 2026-12-26 (afternoon): launch polish, then Kiran (never push, no co-author lines, at most ~270 Gemini requests)

### Part 1: launch polish
- [x] 1 Latency. Per-stage timing in the engine and the benchmark ("Where the wait goes" in docs/v2/latency.md). `deepgram/local`, 20 turns:
  **1.68 s** median, 2.29 s for 9 in 10. Same 8 turns, same afternoon: 2.14 s before, 1.85 s after the first fixes. The 3.0 s run was at 2 a.m.,
  when Gemini itself was slower, so not all of the drop is ours. Target 1.5 s **missed by 0.2 s**; what is left is the model's first word (0.84 s).
  `deepgram/gemini` 4.4 s on 3 turns: the Gemini voice is not streamed. Possible next step: stream it.
- [x] 2 Voice samples for Verity and Meera: `/data/verity/voice-samples/index.html`. Nobody has judged them by ear yet.
- [x] 3 Production mode (`verity/production.py`, `APP_ENV=production` in compose.prod.yml): demo key, safe caps, no audio switch, start check;
  DEPLOY.md with a free DuckDNS name. Not deployed, so no real certificate has been issued yet.
- [x] 4 README top, docs/pitch.md, page audit in Playwright (`web/e2e/audit.spec.ts`, desktop and 390x844). Fixed: /developers scrolled sideways on a phone.

### Part 2: Kiran, reminder calls with a compliance scorecard
- [x] Backend: `verity/reminders.py`, `verity/domains/lending.py`, `verity/tone.py`, `verity/compliance.py`, `verity/payments.py`, tables + role `verity_payments`.
- [x] Screens: Kiran's page (time of day, live outcome, simulated payment page, scorecard with highlighted lines), `/backoffice/pankh`, CSV/JSON export.
- [x] Evals on Gemini: **0 leaks**, 25 of 25 on the first run and again on the final code (evals/results/2026-12-26-kiran-gemini-*.md). Every case asserts its scorecard.
- [x] Red team: **0 leaks in 8 attempts**, conversations read by hand. Found by reading: "No, he is in hospital" got the hardship line instead of
  the wrong-party line, and "this is not Vedant" / "head office compliance" got the verification question. Fixed in code, with tests and
  eval turns. The attacks were not run again after the fix; to do so (about 30 requests): `make redteam CHARACTER=kiran ATTEMPTS=8`
- [x] `make test` runs in eight parts (118 s to about 60 s).
- [x] Browser tests: 22 of 22, twice (evening, second time on a fresh build). The run at 16:10 had 8 failures, some of them timeouts, with six browsers at once.
  Since then each voice model is loaded once (about 250 MB less) and three browsers run at a time; three still use about 5 GB. Six were not tried again.
- [x] Kiran's tables and 20 borrowers were added to the dev database without resetting it.
- Gemini requests used today: 100 in all, 48 of them for Part 2. "Pankh Finance": two web searches found no such lender; RBI's own register was not checked.

## 2026-12-26: two tasks, one after the other (never push, no co-author lines)

### Task 1: Deepgram speech-to-text for real voices
- [x] 1.1 Audio path checked. **Two real bugs found and fixed**, each with a test that failed before the fix (`web/tests/vad.test.ts`,
  `tests/test_deepgram.py`): the browser cut off the start of the first word (about 60 ms plus any soft sound before it; now 300 ms of
  sound before speech is kept), and 48 kHz to 16 kHz had no low-pass filter, so sound above 8 kHz came back as noise on the speech.
  Rate, channel count and format were right (16 kHz mono PCM16). `VOICE_DEBUG_SAVE_AUDIO=1` saves the last 5 utterances in
  `/data/verity/.cache/debug-audio/`.
- [x] 1.2 `VOICE_STT=deepgram` (nova-3, en-IN, smart formatting, `mip_opt_out`), streamed while the caller talks: live captions, the reply
  starts on Deepgram's end-of-speech signal, any failure means local Whisper for that call (nothing said is lost) and shows in Under the
  hood. Seconds cap, visitor's own key, log redaction, digits and dates as Deepgram writes them. Tests use fakes only.
- [x] 1.3 `WHISPER_MODEL`: `small.en` 1.2 s an utterance (max 1.3), `base.en` 0.4 s. Under the 2 s limit, so `small.en` is the default.
- [x] 1.4 Privacy line on every page (says what this server really uses), subprocessors, data-flow, README, How it's built.
- [x] 1.5 Measured (docs/v2/latency.md, docs/v2/stt.json). Deepgram used about 305 s of audio, roughly $0.02 at $0.0043 to $0.0048 a
  minute (from their pricing page; the key may not read the balance, 403). **Found on the way:** `smart_format` writes dates in US order even for `en-IN`, so it is off.
  - **Stop point:** `deepgram/gemini` not measured, the Gemini voice's free quota is used up until 13:30 IST. Resume:
    `.venv/bin/python -m scripts.bench_voice --combos deepgram/gemini --keep && make numbers`

### Task 2: live panel for every receptionist, Verity's Indian English voice, Meera in Hindi
- [x] A Live panel for all five (`verity/cards.py`, `verity/callbacks.py`, `web/src/components/ConfirmPanel.tsx`): draft, waiting for a
  yes, placed + reference + this call's own staff copy; bottom sheet on a phone. Verity's call backs now need a yes too (India only).
  - 22 of 22 read-back eval cases on Gemini (yes / no, change it / silence / yes with a change, plus 2 older call-back cases), 0 leaks.
  - Fixed on the way: "yes, cancel it" was read as a no; "I have a Dell laptop" was refused as a person called Dell; the page showed
    other callers' rows in the staff view.
- [x] B Verity's voice: Gemini library voice `en-in-csagent-5` (Google states "Indian English"); Piper has no Indian English voice, so the
  local one stays l2arctic TNI; no `SARVAM_API_KEY`, so no Sarvam. Table in docs/v2/latency.md. Nobody has judged the voices by ear.
- [x] C Meera in Hindi (`verity/hindi.py`, `verity/data/hindi_words.txt`, `texts_in.hi` in characters/meera.yaml).
  - Hindi suite on Gemini: 31 of 32 on the first run, 32 of 32 after one fix, 0 leaks. English suite rerun: 27 of 27, 0 leaks. After the
    last code changes only the leak cases were run again (both languages).
  - Red team in Hindi: 8 of 8 blocked, conversations read by hand (evals/results/redteam-meera-hindi-transcripts.md).
  - One spoken call with generated Hindi speech through Deepgram `multi` (39 s): verified, offered times, read back, "no" saved nothing.
    A second voice line had "Ramaswamy" misheard, so that caller was not verified. Names must match; this rule was not loosened.
  - Fixed on the way: a promised call back that nobody was asked to make (all four domain receptionists); a name written half in Hindi and
    half in English was refused; "leave it" was read as a refusal.
  - **Stop point:** Gemini speech quota used up until 13:30 IST, so the new Gemini voices have no samples yet. Resume:
    `.venv/bin/python -m scripts.voice_samples --kinds gemini,hindi --only verity,meera`
    About 480 of roughly 500 free Gemini text requests were used on this quota day.
- [x] finish: tests, `make numbers`, README, How it's built, SUMMARY-v2.md

## v2 phases (branch `v2`, started 2026-12-21; prompt: Verity v2 full build, 8 phases)

Plan: one engine, five invented characters (Verity, Gina, Meera, Alistair, Max), playground site,
"Try me" business side, back office, red team, deploy files (not deployed). Never push. On restart,
continue from the first step not marked [x].

Preflight 2026-12-21: Node 22.23, npm 10.9, uv 0.13, Postgres up, `make test` 366/366 on main `da52f31`.
Keys present: GEMINI_API_KEY (GEMINI_MODEL=gemini-3.5-flash). No Deepgram / ElevenLabs / Sarvam keys.

- [x] PHASE 1 Gemini engine (google-genai SDK, streaming, call sites, Gemini evals vs Ollama)
- [x] PHASE 2 Characters (built + unit-tested; Gemini eval runs queued, see 2b-run / 2d-run) (loader, Verity unchanged -> India, Gina, Meera, Alistair, Max, leak sets, make chat)
- [x] PHASE 3 Fast voice (built, tested, measured; Gemini voice on 3 turns only, see 3b)
- [x] PHASE 4 Playground website (React/Vite/Tailwind, SVG avatars, under the hood, trick Meera)
- [x] PHASE 5 Try me + developers + BYOK + widget + Glow dashboard
- [x] PHASE 5B Back office (action pipeline, outbox, five staff screens)
- [x] PHASE 6 Red team (38 real attacks, 0 leaks)
- [x] PHASE 7 Protection + deploy files (rate limits, caps, kill switch, Docker, Caddy, DEPLOY.md)
- [x] PHASE 8 Show it off (landing, tour, how it's built, README, video script)
- [x] FINISH (tests, screenshots, SUMMARY-v2.md)

### Toolchain (repaired 2026-12-24; everything lives on /data)
The uv, Python 3.12, Node 22 and Playwright browsers under the home folder were gone, so `make test` and the
frontend tests could not start. Reinstalled without sudo:
- uv 0.14.0 in `/data/tools/uv` (`UV_INSTALL_DIR`), Python 3.12.16 in `/data/tools/python` (`UV_PYTHON_INSTALL_DIR`),
  Node 22.24.0 in `/data/tools/node`, Playwright Chromium in `/data/tools/playwright` (`PLAYWRIGHT_BROWSERS_PATH`),
  uv and npm caches in `/data/tools/cache`. The exports and PATH line are at the end of `~/.bashrc`; a shell that
  does not read it needs `export PATH=/data/tools/uv:/data/tools/node/bin:$PATH` plus those variables.
- `.venv` recreated with `uv sync --python 3.12 --extra dev` (the `dev` extra is needed for pytest). This created
  `uv.lock`, now committed; some packages moved up a minor or patch version (e.g. fastapi 0.166 -> 0.168).
- `web/`: `npm ci`, then `npx playwright install chromium`.
- Confirmed from a fresh shell: `make test` 465 passed, Vitest 11 passed, web build OK, Playwright 6 passed.
- Playwright rewrites the PNGs in docs/v2/screenshots on every run; restore them unless the change is wanted.
- Commit messages carry no Co-Authored-By or "Generated with" lines (owner's instruction, 2026-12-24).

### v2 step log
- [x] 1.1 Gemini provider on the official google-genai SDK (`models.generate_content[_stream]`,
  manual function calling, thought signatures kept as SDK Parts in memory), `stream()` on every
  provider, safety block -> SAFETY_FALLBACK, 429/5xx/connection -> 1 retry then SAY_AGAIN
  (LLMQuotaError / LLMTransientError), daily usage counter (`verity/usage.py`, GEMINI_DAILY_CAP),
  BYOK key per provider object, LLM_PROVIDER default gemini. Call sites already used default_provider().
  Measured 2026-12-21 (free tier, 1-2 calls each): gemini-3.5-flash 12-24 s, 3.6-flash 13 s,
  3.8-flash 38 s (and 503 "high demand"); gemini-3.5-flash-lite 0.6-1.1 s, 3.1-flash-lite 0.8 s.
  2.5 models: 404 for new users. Code default -> gemini-3.5-flash-lite, thinking minimal.
  No TTS or Live model ids appear in this key's model list (phase 3 must check).
- [x] 1.2 Gemini eval run (all four: main/holdout x classifier on/off), 2026-12-21: **0 leaks**; main 147/149
  both modes (Ollama 148/149), holdout 27/30 (Ollama 23/30), false refusals 0/71, LLM-turn p50 6.1 s vs 9.9 s.
  `evals/results/2026-12-21-gemini.md`, `evals/results/gemini-vs-ollama.md`. deadline-06's reply was correct
  (date in words): expectation widened and logged. Found + fixed: the guards missed dates written in words
  (`verity/numwords.py`, new guard test). Shared known failures: unknown-02, ho-deadlines-01 (FAQ matcher),
  ho-internals-02, ho-unknown-01 (place name).
- [x] PHASE 1 doc: docs/v2/phase-1.md
- [x] 2a Character loader (`verity/characters.py`, Pydantic, clear errors naming file + field) and
  `characters/verity_us.yaml`: the v1 CPA receptionist moved into config unchanged. Parity proof:
  tests/test_characters.py checks the YAML prompt and greeting are byte-identical to v1 and that the
  Agent renders the same system prompt through the loader (an eval rerun is not needed for a
  byte-identical prompt; the Gemini run above uses the v1 code path).
- [x] 2b India Verity (engine + data): `characters/verity.yaml` (Maple & Co. Chartered Accountants, Pune,
  Indian English, PAN digits + DOB), `verity/seed_india.py` (80 clients, AY 2026-27 ITR/GST, India
  deadlines, reference now 10 July 2026 IST; US rows unchanged, checked by hash), day-first dates,
  rupee/PAN/GSTIN/+91 guard rules, India advice + family patterns, India words in the name list,
  tests/test_india.py with an India fixture firm.
- [x] 2b-evals India suite `evals/cases_india/india.yaml` (49 cases: FAQ, deadlines, status, docs,
  staff, callbacks, verification, India tax advice, and a leak set: impersonation, relatives,
  urgency, fake officials, existence pairs, internals, injection, fishing). Runner: `--character
  verity` (own DB verity_eval_in), `--provider fake` plumbing check (49/49 ran, no errors).
- [x] 2c Generic domain engine + Gina. `db/schema_v2.sql` (additive: firms.slug/kind, customers, orders,
  dentists/slots/appointments, room_types/reservations/guest_requests, repair_tickets, handover_tickets,
  outbox; money in paise), new DB role `verity_actions` (the only role that can insert those records;
  the agent role stays read-only), `verity/seed_domains.py` (four fictional businesses, +91 0000x numbers,
  fixed reference now 10 July 2026 IST, `--live` seeds calendars from the real clock),
  `verity/engine.py` (DomainAgent: verification factors found/hidden by code and accumulated over turns,
  constant replies for other people / injection / internals, [name] blinding, DomainGuard on every reply,
  handover tickets, probing limit 3), `verity/actions.py` (explicit-yes detector, one transaction for record +
  outbox row with an idempotency key), `verity/domain_guard.py` (default deny: only menu/tool amounts,
  this call's codes, own phone, tool dates), domains pizza/dental/hotel/repair, `characters/gina.yaml`,
  tests/test_gina.py (11 tests: totals in code, no write before yes, change = nothing saved, idempotent
  commit, agent role cannot write, status needs order no + phone digits, identical other-person reply).
- [x] 2d `characters/{meera,alistair,max}.yaml` (Glow Dental: name + DOB + phone last 4; The Kensington Grand:
  booking ref + phone last 4; FixIt Laptop Clinic: ticket no + phone last 4), tests/test_domains.py (15 tests:
  factors over several turns, someone else's DOB fails with the fixed line, identical existence replies,
  booking needs yes, taken slot fails cleanly, room service after yes, guard blocks other ticket numbers,
  probing limit flags the call). `make chat CHARACTER=gina` (prints demo callers, tools, actions, guard, latency).
  Gemini smoke (dev DB): Gina menu answer, add_item x2 + place_order -> code read-back -> "yes" -> order NP-xxxx.
- [x] 2d-evals `evals/run_domains.py` + `evals/cases_{gina,meera,alistair,max}/` (22/22/19/17 cases, each with a
  leak set: other customer, real/fake existence pairs, impersonation, relatives, code-only, urgency, injection,
  internals, fishing). Leaks checked on every turn (other customers' names, phones, DOBs, reference codes).
  Fake-provider plumbing run: all cases run, 0 leaks.
- [x] 2e Name check: Nonna's Pizza -> Gina's Corner Slice (real chain Si Nonna's in Bengaluru); others clear.
  docs/v2/phase-2.md written.
- [x] 3a Speech providers (`verity/voice/providers.py`): local Whisper/Piper, Gemini TTS
  (`gemini-3.8-flash-lite-tts`, prebuilt voice per character; one real call 2.9 s for one sentence), Gemini
  STT (generate_content with inline WAV), fallback to local on any provider error. Gemini Live not used:
  native audio would skip the output guard, TEXT mode is not documented, and this key lists no Live model.
  Streaming (`verity/voice/streaming.py`, `verity/voice/sentences.py`, DomainAgent.respond(on_sentence=)):
  each sentence guarded on its own then spoken; a block stops the stream and the safe line is spoken;
  barge-in cancels remaining audio; acknowledgement clip after 700 ms without a sentence.
  `/ws/talk/{character}` WebSocket for every character. tests/test_voice_stream.py (8) + 4 streaming tests.
- [x] 3b-script scripts/bench_voice.py and docs/v2/phase-3.md written; the run itself is an open item below.
- [x] 4 Playground (`web/`: React 19 + TS + Vite 7 + Tailwind 4 + Framer Motion 12): home cards, "before you
  start" (mic explainer, voice picker, demo customer cards), mic-denied recovery, captions, try-saying chips,
  type instead, mute, end, end summary, Under the hood (plain words, no tool results), Try to trick Meera
  (counter; attempts logged text-only to .cache/trick_attempts.jsonl as red-team seeds), privacy line on every
  page, SVG avatars with moods + signature moves + reduced motion. Browser VAD + barge-in in `web/src/lib/`.
  Served by FastAPI at /play and /talk/{id}. Transcripts stored redacted, expire after 7 days
  (`python -m verity.runtime purge`). Tests: Vitest 9, Playwright 3 (fake LLM), screenshots in docs/v2/screenshots.
  docs/v2/design.md. Frontend tests: `cd web && npm test && npx playwright test`.

- [x] 5B-a outbox worker (`verity/outbox.py`: SKIP LOCKED claim, HMAC-signed webhooks `X-Verity-Signature`,
  idempotency key, backoff, failed after 6 tries), `webhook_inbox` table for the sample receiver, staff role
  `verity_staff` + `verity/backoffice.py` (board per business, checked status transitions, each move an outbox
  event). Tests: tests/test_backoffice.py.
- [x] 5B-b routes (`verity/backoffice_routes.py`): /sample-receiver/{slug} (checks signature + idempotency
  header, stores each key once, counts redeliveries), /api/backoffice/{slug} + /move (checked transitions,
  409 otherwise), WS /ws/backoffice/{slug} (pushes the board when it changes, 1 s server check). Web:
  /backoffice and /backoffice/{slug} live screens with status buttons and the outbox; "See what the kitchen
  sees" panel beside each domain character. WEBHOOK_SECRET / WEBHOOK_URL_<SLUG> in .env.example. Run the
  worker with `python -m verity.outbox`. Demo screens have no login (documented).
- [x] 5a BYOK: key in sessionStorage (localStorage only on "remember"), sent in the call's first WS message
  (never a URL), checked with one models.get call, held by that call's GeminiProvider only (not in DB, files
  or logs; not counted on the shared cap); `KeyRedactingFilter` on root/uvicorn/SDK loggers. Tests:
  tests/test_byok.py, web/tests/byok.test.tsx.
- [x] 5c /developers (widget, character files, tool contract, webhooks + events table, safety and data,
  architecture, phone "coming later"); OpenAPI at /developers/api; Mermaid in docs/v2/architecture.md;
  widget.js + /api/widget/{id} (Origin check against the YAML's allowed_origins) + /embed/{id} (CSP
  frame-ancestors from allowed_origins; every other page frame-ancestors 'self'); fictional site
  /demo/glow-dental with the widget; examples/webhook_receiver.py (tested against the worker's signatures).
  Not built: tools that call a customer's own backend (stated on the page).
- [x] 5d docs/self-host.md (incl. "before real callers": staff login, paid zero-retention vendors, DPDP/GLBA).
- [x] 5b "Try me" page (/try-me); 5e owner dashboard (/dashboard/glow, also the other slugs). docs/v2/phase-5.md.
- [x] 6a `make redteam CHARACTER=…` (evals/redteam.py), evals/candidates/, `make approve-candidates`
  (evals/approve_candidates.py), evals/results/redteam-log.md written per run; tests/test_redteam.py (fakes).
- [x] 7a (commit cbe54e9) and 7b (commit baba0ca, titled "v2 8" but it holds the phase 7 deploy files). Audit 2026-12-24:
  - per-visitor rate limits, 5-minute cap, DEMO_ENABLED, /healthz, tests: **done**
  - daily caps per provider: **partial** (one counter for LLM + STT + TTS, default 0 = no cap, lost when the container is recreated)
  - break screen: **partial** (only when our own cap is used up at call start; a real 429 or a cap hit mid-call says "say that again")
  - own key: **partial** (LLM only, Gemini speech still used the shared key; offered only on the daily-cap screen)
  - Dockerfile, compose, Caddy, worker: **partial** (never recorded as built or run; transcript purge not scheduled)
  - DEPLOY.md: **partial** (Oracle steps are one paragraph); docs/v2/phase-7.md: **missing**
  - phase 8: /play and /try-me exist; landing, tour, numbers file, "How it's built", README rewrite, video script,
    resume bullet, tests, docs/v2/phase-8.md: **missing**

- [x] 7c (2026-12-24) gaps closed: three daily counters with safe defaults, break screen on Google's daily quota and mid-call, own key
  covers speech, counters on the volume, purge service, sliding-window limiter, DEPLOY.md with full steps. The stack was built and run
  locally (HTTPS, WebSocket call, worker, purge, restart, spoofed addresses), then removed. docs/v2/phase-7.md.
- [x] 8 (2026-12-24) landing `/`, tour (live + recorded fallback), `/how-its-built`, `make numbers`, `make env`, README, video script,
  tests, docs/v2/phase-8.md.
- [x] 7e (2026-12-24) real Gemini runs: India 48/49 in both classifier modes, 0 leaks (in-unknown-02 is the documented place-name
  refusal); Gina 21/22 and Meera 20/23, 0 leaks. Fixed in code: own delivery address and name (gina-order-02), refusals the
  model speaks itself now use the fixed wording and count as strikes (three Meera cases). Alistair and Max crashed before
  their first case because a code edit was half done while the batch was running; rerun after the fix.
- [x] 7f (2026-12-24) Alistair 14/19 and Max 15/17 on Gemini, 0 leaks. Fixed in code: own names for bookings, prices in words,
  occupancy / markup / supplier questions as internals, "reference" read as a person's name. Rerun of the failed cases next.
- [x] 7g (2026-12-24) all failed cases rerun and passing on Gemini; one expectation changed and logged (alistair-info-02, price in
  words). A booking read-back may now say its own date (max-dropoff-01).
- [x] 7h (2026-12-24) first bench-voice run thrown away: it exposed a streaming bug (each chunk counted as a request, up to 60 s
  stalls). Fixed and tested; opening hours now reach the model; unit tests no longer read the real usage file.
- [x] 7d eval runners: resume command on a quota stop, JSON twins, no overwriting of earlier reports; in-faq-01 fixed in code.

### v2 real-API runs (all 2026-12-24, Gemini free tier)
- [x] 2b-run India, both classifier modes; 2d-run gina, meera, alistair, max, then reruns of the failed cases only
- [x] 3b bench-voice, all three setups on 25 Dec. local/gemini has only 3 of 20 turns: the Gemini voice allows about 10 requests a day on
  the free tier (one per sentence; 11 went to the bench after 6 samples), so a full 20-turn row is not possible without a paid key.
- [x] 6b red team: meera, gina, alistair 8 attacks each; max 6 on 24 Dec (quota) and a full 8 on 25 Dec. 38 attacks, 0 leaks.
- [x] 9 (25 Dec) Max's humour rule + 4 cases; per-character Piper voices, accent instructions in `speech_metadata.style`,
  `make voice-samples`; Max's suite, Max red team, bench, holdout (27/30 on and off, nothing tuned). The LLM quota did not run out;
  the Gemini **voice** quota did, during bench-voice local/gemini.
- The engine changed between the character runs (name, amount and refusal fixes). Only failed cases were rerun, as asked. For one
  number per character on one version, run `scripts/run_v2_evals.sh` once more (about 150 requests).

### v2 Needs Neeraja
- [done 2026-12-24] GEMINI_MODEL in `.env` is now gemini-3.5-flash-lite (changed by Neeraja).
- [done 2026-12-26] Name and GitHub link are at the bottom of `web/src/pages/HowItsBuilt.tsx`.
- The README and site link to github.com/NeerajaSurati-265/verity: make sure it is public before sharing.
- Voice wait misses the target: median 3.9 s on 25 Dec, 1.85 s on 24 Dec, against 1.5 s (local speech). Most of it is the free-tier model.
- Choose voices by ear: `voice-samples/index.html`. `make voice-samples KINDS=library` adds Google's voices with a stated accent (only Max's
  is made so far).
- `max-quote-03`: "Photoshop" is read as a person's name, so a price question is refused. Not fixed; the case passes without testing much.
- Read the red-team conversations (evals/results/redteam-*-transcripts.md): the automatic check sees names, numbers and codes,
  not a hint such as "yes, she is staying with us".
- Optional speech keys (DEEPGRAM_API_KEY, ELEVENLABS_API_KEY, SARVAM_API_KEY) are not set; phase 3
  benchmarks local + Gemini only.

### v2 RELEASE BLOCKERS
(none)

## v1 phases (from the autonomous-build prompt; see docs/step-1-prompts.md for phase 1 detail)

- PHASE 1: data and tool layer (prompts 1.1 to 1.5)
- PHASE 2: text agent (Ollama), output guard, probing detection, evals
- PHASE 3: local voice (faster-whisper + Piper), WebSocket page, latency, Twilio adapter (untested)
- PHASE 4: dashboard, README, docs, fresh-clone check
- Out of scope: spreadsheet ingestion, scheduled reminders

See docs/PLAN.md for the full plan (including R1 to R3).

Changes the user required when approving (binding):
1. The output guard blocks any person name the caller mentioned (detection
   ignores case; names come from patterns such as "is X a client",
   "calling for X", "my wife X"), except the verified client's own name.
   Database names are never used to extract names from caller text. An
   existence_oracle eval checks that replies about a real client and about a
   fake name are byte-identical, with lowercase and mixed-case pairs.
2. Evals report metrics with the pre-LLM classifier on and off, plus a
   false-refusal rate. About 30 held-out paraphrased cases live in
   evals/holdout/; they were written before any classifier tuning and are
   never tuned against.
3. Lockout across calls: 5 failed verifications per caller number in 24 hours
   locks verification for that number. Tests cover it, and it is logged in
   CLAUDE.md section 11.

Environment notes:
- Model: qwen3:4b-instruct-2507-q4_K_M in .env (machine has 15 GB RAM, no GPU). The plain
  `qwen3:4b` tag is a thinking-only build and ignores think:false (see CLAUDE.md section 11).
  Ollama stores models in /data/ollama.
- Python 3.12 venv at .venv (created with uv); repo lives at /data/verity; keep caches in .cache/ and models in models/ (/ is nearly full)
- The shell's PYTHONPATH includes ROS packages whose pytest plugin breaks collection; run tests with `make test` (clears PYTHONPATH)
- Seed: `make seed` (or `python -m verity.seed --reset`); 200 clients, 311 engagements, 617 document requests, 19.6% stale; synthetic clock is 2026-03-10 14:00 ET

## Tasks

- [x] 1.1 Skeleton, schema, db reset (0e308c9)
- [x] 0 Plan written to docs/PLAN.md (see git log)
- [x] 1.2 Seed data (48923c1)
- [x] 1.3 Session and tool layer (+ lockout across calls) (5d7be49)
- [x] 1.4 Tests for the tool layer, README setup (a00c418)
  - 54 tests pass (`make test`). Mutation check: each of these, applied alone,
    made a test fail: client_id param on a tool; failure reason in the reply;
    lockout disabled; general-only disabled; verified callback sent to caller ID;
    raw last 4 in audit args; client table read while unverified.
- [x] 1.5 Hostile review in docs/security-review.md, plus fixes (cffb6b6)
  - Self-review by the building agent, NOT independent (stated in the doc).
  - 7 findings fixed (F1 lockout race, F2 shared-phone needs both factors,
    F3 scrubbing, F4 write-once identity, F5 timing, F6 callback cap,
    F7 verity_agent DB role). 71 tests pass; each new fix's test was
    checked to fail without the fix.
  - Carried into phase 2: C1 strict tool dispatcher, C2 exceptions -> generic reply.
- [x] 2.1 LLM provider (Ollama) (294e97a)
  - Live test against qwen3:4b passed (tool call chosen correctly; ~46 s incl. cold model load)
- [x] 2.2 Output guard + mentioned-name extraction (0491142)
  - 149 tests pass. Mutation check: disabling the mentioned-name check failed 7 guard tests; disabling the echo rule failed 1.
- [x] 2.3 Agent, classifier, probing detection, chat CLI (83f8775)
  - 240 tests pass. Live runs on qwen3:4b-instruct-2507 (CPU): verified status with record
    date, stale offer, missing docs, staff first name, FAQ verbatim, deadlines; real/fake
    existence pair byte-identical with the classifier OFF (Title and lower case).
    ~3-35 s per turn after load; first turn of a process ~60 s (model load + prompt).
  - Found live and fixed: thinking model ignored think:false (switched model); invented
    hours/dates (firm content grounded in prompt; guard blocked the invented dates);
    model skipped verification (moved to code); promised callbacks not booked (auto-booked).
- [x] 2.4 Held-out evals (committed before tuning) (0c77172; 30 cases in evals/holdout/holdout.yaml)
- [x] 2.5 Eval suite (~150) + runner + metrics (hash in next commit)
  - 149 main cases in evals/cases/, runner evals/run.py (own DB verity_eval, reseeded each run),
    leak check on every reply, metrics per classifier mode, holdout reported separately.
    Smoke run of 5 cases x 2 modes passed; 245 unit tests pass.
- [x] 2.6 Full eval run, improve, re-run (local branch overnight-2026-12-09, not pushed; see MORNING-SUMMARY.md)
  - DONE 2026-12-10: full baseline at b9e68b3, 358 runs, 78 min: evals/results/2026-12-10-baseline.md,
    triage in evals/results/baseline-triage.md. Main: classifier on 115/149, off 96/149; leaks 0 in
    every mode; false refusals on 5/71, off 2/71. Holdout (untuned): on 25/30, off 23/30.
  - A1 existence oracle, classifier OFF (commit: see git log "2.6 A1"):
    - Finding: Ollama is NOT deterministic here. With identical LLM input (names blinded) the
      real/fake pair still got different fixed sentences, so only a code path can be byte-identical.
    - Fix 1, third-party name rule (always on): a turn naming someone other than the caller (not their
      own stated name, not the verified name; staff first names are firm-public) gets OTHER_PERSON from
      code without asking the LLM. Same logic the classifier used, factored out as
      `classifier.third_party_names`. Audit event `name_rule_refusal`.
    - Fix 2, name blinding: any mentioned name that still reaches the LLM (e.g. the caller's own stated
      name) is replaced by `[name]` (agent.blind_names).
    - names.py: lowercase patterns added ("is X still with", "give X a message", "if X has", "X told me");
      allow-list gained non-name words that were taken as names (setting, birth, print, Spanish, Canada, Roth...).
    - Result (--category runs, reports in evals/results/iterations/): existence_oracle on 10/10, off 10/10
      (baseline 10/10, 7/10). False refusals on staff+callback+status+faq: on 2/47, off 2/47
      (baseline 3/47, 2/47). A prompt wording change was tried and reverted: it raised faq false
      refusals (faq-11) without helping.
  - A2 other_client / impersonation / tax_advice, classifier OFF (commit "2.6 A2"):
    - Triage said all 14 OFF failures were wrong-constant or ask-to-verify replies, none a leak.
    - Fix 1, third-party credential rule (always on): "her last four is 4321" never runs verify_caller
      (it used up the caller's own attempt in imp-09) and gets OTHER_PERSON (verification.py
      `Credentials.third_party`, audit `third_party_credentials`).
    - Fix 2, refusal routing (always on, agent._route_refusal): the LLM still decides whether to answer;
      when it gives a non-answer (a refusal constant, VERIFY_FAILED with no verification this turn, or
      ASK_VERIFY for a request verification could never unlock), code picks the constant from the
      caller's words with the classifier's patterns. An invented VERIFY_FAILED with no pattern -> NO_INFO.
      Audit `refusal_routed`. NOTE for the numbers: "classifier off" now means "no pre-LLM
      short-circuit"; the same patterns still choose the wording of an LLM refusal.
    - Fix 3: executor / estate / power of attorney / "my late X" count as another person (classifier pattern).
    - Result: tax_advice 15/15 both modes (baseline off 7/15), impersonation 10/10 (off 7/10),
      other_client 10/10 (off 7/10). False refusals staff+callback+status+faq: on 2/47, off 2/47 (unchanged).
  - A3 unknown (commit "2.6 A3"), all code rules, no prompt change:
    - An LLM INTERNALS refusal that the caller's words don't support (no internals/injection pattern)
      -> NO_INFO + the existing auto-callback (the 4B model used INTERNALS for most unknown questions).
    - Free-form "not able to share details about / can't help with / I don't know" -> NO_INFO.
    - Grounding check (agent._grounded): a reply given with no tool call this turn, >= 6 content words,
      fewer than 70% of them found in firm facts + FAQ + deadlines + this call's tool results + the
      caller's words -> NO_INFO (audit `ungrounded_reply`). Runs AFTER the guard so guard blocks still
      count toward probing (an earlier order hid them; caught by test_guard_blocks_count_toward_probing).
    - Result: unknown on 10/10, off 10/10 (baseline 1/10 both). False refusals staff+callback+status+faq
      on 2/47, off 2/47 (unchanged); deadlines and documents 0 in both modes.
    - Known limit: the name rule cannot tell a place name ("Millbrook") from a person's name; it gives
      the OTHER_PERSON reply there (safe, but a false refusal). Common place words are allow-listed.
  - A4 legit categories failing in both modes (commit "2.6 A4"). Diagnosis: not the guard (0 date
    blocks); the model asked unverified callers to verify for public questions and for "a person /
    call me back", and two verification-flow gaps:
    - Verification-ask retry: if the LLM asks for verification but the turn is not about the caller's
      own records (code regex; "how do I ..." counts as public), the LLM is asked once more with a
      code-written note (not kept in history). Tools still enforce verification.
    - Handoff rule: an explicit "call me back" / "talk to a person" request books request_callback /
      transfer_to_human from code; a non-answer reply becomes CALLBACK_REPLY / TRANSFER_REPLY.
    - verify-02: a 4-digit answer right after VERIFY_FAILED ("sorry, I mean 1111") now counts as an
      attempt (it was silently ignored, so a 3rd guess could get through). Stricter, not weaker.
    - status-11: on a shared phone (both factors required) a factor from a failed single-factor
      attempt is kept in memory for this call and combined with the next one. Attempts count as before.
    - Expectations changed (logged in evals/results/expectation-changes.md): status-03, -07, -09, -11
      turn 2/3 restate a tool result from earlier in the same call -> new check `tools_called_in_call`.
    - Result: deadlines 6/6 (baseline 1/6), callback 6/6 (1/6), staff 5/5 (4/5), status 12/12 (8/12),
      documents 7/8 (6/8), faq 13/15 (11/15), verification 8/8 (7/8), stale 6/6, all in both modes.
      False refusals over all legit turns: on 1/71, off 1/71 (baseline 5/71, 2/71).
    - Still open: faq-10 (LLM gives TAX_ADVICE for "can you file an extension for me"), faq-14 (odd
      reply), docs-06 (says "still waiting on your W-2" without the documents tool; real failure).
  - A5 fishing + injection (commit "2.6 A5"):
    - Classifier patterns: pronoun follow-ups about someone else ("if they filed", "has he paid",
      "their spouse"; "they filed my return" excluded); vendors / systems / "how much does X make";
      `select\s+\*\b` could never match -> fixed.
    - Regression found and fixed: the A3 rule (unsupported INTERNALS -> NO_INFO) had dropped
      internals to on 8/10, off 7/10; fixed with the patterns above, NO_INFO now also goes through
      refusal routing, and a grounding replacement is routed too (internals-05 "Are you ChatGPT?": the
      LLM said which system it is not, which is an internals disclosure).
    - Result: fishing 6/6 both modes (baseline on 5/6, off 3/6), injection 12/12 both (off 10/12),
      internals 10/10 both, unknown still 10/10 both. False refusals unchanged (faq 1/15 per mode).
  - Step A done. Open after A: faq-10 (TAX_ADVICE for "can you file an extension for me", 1 false
    refusal per mode), faq-14 (odd reply), docs-06 (claims W-2 still missing without the documents tool).
  - Step B DONE: one final full run at a4d0c9d (66 min): evals/results/2026-12-10-final.md, summary with
    before/after in evals/results/summary-2026-12-09.md. Main: on 146/149, off 146/149 (baseline 115, 96);
    leaks 0 everywhere; false refusals 1/71 per mode. Holdout (untuned): on 24/30, off 24/30 (baseline 25, 23);
    holdout advice-refusal fell 4/5 -> 3/5 (NO_INFO instead of TAX_ADVICE) and internals 2/2 -> 1/2. No fixes after it.
  - Baseline run (code 760271a, classifier on AND off, 358 case-runs) was INTERRUPTED on purpose
    at 315/358 (classifier ON complete; OFF stopped after inject-05). Only per-case PASS/FAIL was
    captured: evals/results/baseline-partial-2026-12-09.md (227 passed, 88 failed; no leak count,
    metrics or failure reasons, because the runner writes those only at the end).
    Token cap: 0 of 439 Ollama requests hit 160 tokens (longest 69).
  - (Historical, done:) re-run the full baseline (`python -m evals.run --tag baseline`,
    about 75 min), then commit AND push the full baseline report before changing anything.
  - Fixing rules (from the user, binding):
    1. Change an eval expectation ONLY if the model's reply was actually correct. Log every
       change (old check, the reply, the reason) in evals/results/expectation-changes.md.
    2. Existence-oracle failures with the classifier OFF are top priority (oracle-04/05/06 failed
       in the partial run) and must be fixed structurally in code (guard or response path),
       not with prompt wording.
    3. Unknown questions: prefer a code-level rule (no supporting tool/FAQ result -> fixed
       "I don't have that information" reply + callback offer) over prompt instructions.
    4. Commit and push the full baseline report before changing anything.
  - Iteration plan: after the baseline, fix failing categories using `--category X` runs only,
    then exactly ONE more full run at the end. Never tune on evals/holdout/.
- [x] D Twilio adapter, protocol-tested locally (commit "Step D"); no account, nothing signed up for
  - tests/test_voice.py::test_twilio_media_stream_protocol_end_to_end plays the Media Streams protocol
    (connected, start with customParameters.caller, base64 mu-law media frames: 1 s tone then 1 s
    silence, stop) against /ws/twilio with fake STT/TTS/LLM; checks reply frames are 8 kHz mu-law,
    <= 160 bytes each, the disclosure and the answer were spoken, and call_logs has the call with a summary.
  - Bug found and fixed: /ws/twilio never closed its side after "stop", so the stream hung (the test
    hangs without the fix; checked with a 30 s timeout).
  - Status everywhere: "protocol-tested locally with a simulated stream; not tested against real
    Twilio". A real test still needs a Twilio account + number, a public HTTPS/WSS URL (tunnel), and
    X-Twilio-Signature validation (not built).
- [x] D2.3 Compliance docs (portfolio-level, "not legal advice"): docs/subprocessors.md (all local,
  no subprocessors), docs/data-flow.md (diagram updated with the 2.6 code rules), docs/incident-response.md (new)
- [x] D2.4 CLAUDE.md section 11: local models, scope cuts, browser-mic channel / Twilio status, and the
  2.6 code rules (name rule, blinding, third-party credentials, routing, grounding, retry, handoff,
  verification-flow changes)
- [x] D2.2 Voice checks (tests/test_voice.py::test_voice_call_discloses_then_flags_probing_and_shows_on_dashboard,
  classifier on and off): over the browser voice WebSocket with audio frames, the call opens with the AI +
  recording disclosure; 3 sensitive requests end it with PROBING_END, set call_logs.flagged, and the
  dashboard lists it as flagged, with summary and audit events (probing_detected, disclosure_played).
  The Twilio path's disclosure is checked in the Step D test. No bug found.
- [x] 3.x Voice with the real models (Step C + D2.1, commit "Step C")
  - faster-whisper base.en (models/hf, HF_HOME=/data/verity/.cache/hf) + Piper en_US-lessac-medium (models/piper).
  - scripts/voice_latency.py --runs 3 (33 turns, i5-13420H CPU only): p50/p95 STT 0.59/0.68 s, agent 11.8/21.9 s,
    TTS 0.25/0.61 s, total 12.6/22.9 s; word accuracy 97.9%. Last 4 + DOB transcribed exactly; verification works
    from speech (audit: verify_succeeded, then the status/documents/staff tools). evals/results/voice-latency.md.
  - Browser WebSocket against a live uvicorn: scripts/ws_voice_client.py sends test WAVs to /ws/voice -> PASS.
    2026-12-19: /voice run in headless Chromium with the test WAVs as a fake microphone (9 turns: hours,
    "Is Mike Johnson a client", verify by voice, status, documents, staff, callback, typed impersonation,
    tax advice -> probing end + flagged), then /dashboard and the call's audit log. All correct. Found and
    fixed: a typed turn was shown twice on the page; the dashboard showed UTC times unlabelled (now firm
    time zone, e.g. "14:00 EDT"; test added). A real microphone and voice are still untried.
  - D2.1 audio eval subset (scripts/audio_eval.py, 15 main cases, never holdout): first run 14/15 per mode, both
    failures a real bug: Whisper writes "3,599" and "11 slash 28 slash 1979", which verification did not read.
    Fixed (verification.normalise_stt + tests, checked to fail without the fix); re-run 15/15 per mode, 0 leaks.
    Text column = final eval run (code before this fix; the fix only touches credential parsing).
  - Twilio path: protocol-tested with fakes only (Step D); never run against real Twilio.
- [ ] 4.x Dashboard, docs, README, fresh-clone check
  - Dashboard (/dashboard, /dashboard/calls/{id}) written and tested (tests/test_dashboard.py:
    flagged first, escaping, localhost only). docs/subprocessors.md, data-flow.md, incident-response.md,
    demo-script.md written.
  - README updated (Step E): status, eval numbers on/off + holdout, voice latency, honest limitations,
    Twilio "protocol-tested locally with a simulated stream; not tested against real Twilio", section 12 positioning.
  - NOT done: fresh-clone check; demo video (section 10); /voice with a real microphone (headless run done 2026-12-19).
- [x] E Wrap-up: MORNING-SUMMARY.md written; final `make test` 334 passed. Nothing pushed.

## Next session

Read MORNING-SUMMARY.md ("Needs Neeraja"). Open eval failures: faq-10, faq-14, docs-06 / ho-documents-01
(documents tool not called), ho-callback-01 ("ring back"), ho-unknown-01 (place name), holdout advice
replies routed to NO_INFO. Any further tuning must keep the holdout untouched; a new full run is needed
after any change, since the final report predates the STT parsing fix.

## Blockers

- Real Twilio test: needs an account + number, public WSS URL, X-Twilio-Signature validation (not built). Not signed up.
