# Phase 3: fast voice

Status: built and tested with fakes; latency benchmark script ready (`make bench-voice`), results in
`docs/v2/latency.md` once run (it makes real Gemini calls, so it runs after the eval runs to stay inside the
free-tier rate limit).

## Path
browser VAD (end of turn after 700 ms of quiet, barge-in on speech start) -> WebSocket `/ws/talk/{character}`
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
| TTS | Piper: lessac (Verity, Meera), amy (Gina), alan en_GB (Alistair), ryan (Max) | gemini-3.8-flash-lite-tts, prebuilt voices Kore / Aoede / Leda / Charon / Puck |

Any provider error falls back to the local model for that call. Not built: Deepgram, ElevenLabs, Sarvam (no keys;
"Needs Neeraja"). Not used: Gemini Live (native audio would speak text the guard never saw; a text-only mode is
not documented; this key lists no Live model). Piper has no Indian-English voice, and Gemini's
prebuilt voices have no documented accent, so no voice here is known to be Indian English (corrected 24 Dec).
