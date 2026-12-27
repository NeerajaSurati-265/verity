# Phase 3: fast voice

Status: built and tested with fakes; latency benchmark script ready (`make bench-voice`), results in
`docs/v2/latency.md` once run (it makes real Gemini calls, so it runs after the eval runs to stay inside the
free-tier rate limit).

## Path
browser VAD (end of turn after 700 ms of quiet, barge-in on speech start; since 27 Dec 2026 only on real words, decided by `verity/voice/turn_gate.py`) -> WebSocket `/ws/talk/{character}`
-> STT -> engine (verification and scoping in code) -> LLM stream -> sentence splitter -> **output guard per
sentence** -> TTS per sentence -> audio chunk to the browser.

- A blocked sentence stops the stream; the character's safe line is spoken instead of the rest. Sentences
  before it passed the guard on their own.
- Tools run before any text of their round is spoken, so a sentence can only use values the guard already
  allows (tool results of this call, public facts).
- Acknowledgement clip: fixed text from the character file ("One sec, hon.") if no sentence is ready after
  700 ms (a tool call running).
- The CPA engine (Verity) keeps whole-reply processing (refusal routing, grounding check need the full text);
  its reply is split into sentences for TTS only.

## Providers (`verity/voice/providers.py`)
| | local | Gemini |
|---|---|---|
| STT | faster-whisper base.en (CPU) | generate_content with inline WAV (Flash-Lite) |
| TTS | Piper, one voice each: l2arctic TNI (Verity) and SVBI (Meera), amy (Gina), alan (Alistair), vctk p326 (Max) | gemini-3.8-flash-lite-tts, prebuilt voices Kore / Aoede / Leda / Charon / Puck, with a short accent and delivery instruction from each YAML |

Any provider error falls back to the local model for that call. Not built: Deepgram, ElevenLabs, Sarvam (no keys;
"Needs Neeraja"). Not used: Gemini Live (native audio would speak text the guard never saw; a text-only mode is
not documented; this key lists no Live model). 

## Accents (25 Dec)
Which accent each voice has, and how sure that is: [latency.md](latency.md), "Which accents are real". The style instruction is sent in
`speech_metadata.style`, beside the text, because Gemini 3.8 TTS reads the text itself out word for word. `make voice-samples` writes one line
per character to `voice-samples/index.html`; `KINDS=library` adds Google's voices with a stated accent.

The l2arctic voice's data is licensed CC BY-NC 4.0 (non-commercial), which suits this portfolio demo and not a paid product.
