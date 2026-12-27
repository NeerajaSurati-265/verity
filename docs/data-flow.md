# Data flow

Portfolio project; synthetic data only; not deployed. Portfolio-level
documentation, not legal advice. This shows where data
goes during one call, and the controls at each step.

```mermaid
flowchart LR
    caller([Caller]) -->|audio| gw[Voice gateway<br/>browser WS or Twilio adapter*]
    gw -->|PCM 16 kHz| stt[Speech to text<br/>faster-whisper local, or Deepgram hosted***]
    stt -->|transcript| agent

    subgraph agent[Agent.respond]
      direction TB
      names[Name extraction<br/>caller words only] --> cred[Verification finder<br/>last 4 / DOB -> verify_caller<br/>then replaced by placeholders<br/>someone else's -> not verified]
      cred --> cls[Third-party name rule always on<br/>+ pre-LLM classifier if on<br/>constant refusals]
      cls --> faq[Approved-FAQ match<br/>close match -> approved answer,<br/>no LLM]
      faq --> blind[Name blinding<br/>names -> placeholder]
      blind --> llm[LLM tool loop<br/>Ollama local, or Gemini hosted**<br/>max 5 rounds, verification-ask retry<br/>documents question -> tool run first]
      llm --> norm[Handoff rule, refusal<br/>normaliser + routing]
      norm --> guard[Output guard<br/>names, echo, DB names,<br/>amounts, SSN, phones, emails,<br/>ids, dates]
      guard --> ground[Grounding check<br/>unsupported -> NO_INFO]
      ground --> probe[Probing check<br/>3 refusals/blocks -> end + flag]
    end

    llm <-->|8 scoped tools,<br/>no ids as arguments| tools[Tool layer<br/>session-scoped client_id]
    cred -->|verify_caller| tools
    tools <-->|verity_agent role:<br/>read-only client data| db[(Postgres<br/>US region in prod)]
    agent -->|audit_events, append-only| db
    probe -->|reply text| tts[Piper TTS<br/>local]
    tts -->|audio| gw
    db --> dash[Staff dashboard<br/>localhost only, escaped]
```

\* The Twilio adapter is protocol-tested locally with a simulated stream; it
has not been tested against real Twilio (needs an account).

\*\*\* `VOICE_STT` picks the listener: `local` (audio stays on this machine; the default without a Deepgram key), `deepgram` (the default with one) or `gemini`. With
`deepgram` the caller's audio is streamed to Deepgram while they talk and comes back as words. That audio contains
whatever the caller says, including verification answers. We store no audio. Every request opts out of model
training (`mip_opt_out=true`); [Deepgram's data policy](https://developers.deepgram.com/trust-security/your-data).

\*\* `LLM_PROVIDER` picks the model: `gemini` (default; Google's hosted API) or
`ollama` (local; nothing leaves the machine). With Gemini, the LLM's input in the table below goes
to Google: blinded caller words, the verified caller's own tool results and public
firm facts. SSN last 4 and DOB are never in it (placeholders). See
[subprocessors.md](subprocessors.md).

## What each component can see

| Data | Postgres | Tool layer | LLM | Output guard | Audit log | Staff dashboard |
|---|---|---|---|---|---|---|
| Full SSN | never stored | - | - | - | - | - |
| SSN last 4 | HMAC only (pepper outside DB) | compares HMAC | **never** (placeholder) | - | `[redacted]` | - |
| Date of birth | yes | compares | **never** from the caller (placeholder) | own DOB allowed when verified | `[redacted]` | - |
| Other clients' names | yes | never returned | never | blocklist (checked after caller-name rules) | - | verified client of each call |
| Verified client's status, documents, staff first name | yes | returned for the session's client only | yes | allowed | counts only | yes |
| Tax return figures | not stored (MVP excludes them) | - | - | any dollar amount blocked | - | - |
| Text the guard blocked | - | - | produced it | replaced it | reason code only | reason code only |

## Controls by step

1. **Audio in** (`verity/voice/listen.py`): transcribed locally or by Deepgram (above); we store no audio. If
   Deepgram fails, the same utterance is transcribed locally and nothing said is lost.
2. **Name extraction** (`verity/names.py`): from the caller's words only,
   ignoring case; never from the client table (existence oracle, PLAN R1).
3. **Verification** (`verity/verification.py`, `Tools.verify_caller`): caller
   ID must match `phone_on_file` and the knowledge check must match exactly one
   client; both factors on shared phones; 2 failures per call -> general-only;
   5 per number per 24 h -> locked. The LLM never sees the answers.
4. **Rules before the LLM** (`verity/agent.py`, `verity/classifier.py`):
   always on: a turn naming someone other than the caller, or giving someone
   else's last 4 / birthday, gets the OTHER_PERSON constant without the LLM
   (the LLM is not deterministic, so only code keeps replies byte-identical).
   Optional classifier: existence probes, other people, tax advice, internals
   and injection get constant replies without the LLM. A question that
   closely matches an approved FAQ question gets that approved answer word for
   word, without the LLM. Any name that still reaches the LLM is replaced by
   `[name]`.
5. **LLM + tools** (`verity/agent.py`, `verity/tools.py`): 8 tools offered,
   strict dispatch, no tool takes an identifier; `client_id` comes from the
   server-side session. A verified caller's documents question runs the
   documents tool from code first, so the answer comes from the real result.
6. **After the LLM** (`verity/agent.py`): explicit callback / person requests
   are booked by code; an LLM non-answer is mapped to the right constant;
   **output guard** (`verity/guard.py`) replaces the whole reply with a
   constant if anything not belonging to the verified caller is found; then a
   grounding check replaces unsupported answers with "I don't have that
   information" plus a callback.
7. **Audit** (`audit_events`): every tool call, refusal, block and dispatch
   rejection, with free text scrubbed of digit runs and dates.
8. **Retention**: call logs and audit events stay in the firm's database; a
   retention period is a firm policy decision (not implemented).
