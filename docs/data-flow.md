# Data flow

Portfolio project; synthetic data only; not deployed. This shows where data
goes during one call, and the controls at each step.

```mermaid
flowchart LR
    caller([Caller]) -->|audio| gw[Voice gateway<br/>browser WS or Twilio adapter*]
    gw -->|PCM 16 kHz| stt[faster-whisper<br/>local]
    stt -->|transcript| agent

    subgraph agent[Agent.respond]
      direction TB
      names[Name extraction<br/>caller words only] --> cred[Verification finder<br/>last 4 / DOB -> verify_caller<br/>then replaced by placeholders]
      cred --> cls[Pre-LLM classifier<br/>constant refusals]
      cls --> llm[LLM tool loop<br/>Ollama, local, max 5 rounds]
      llm --> norm[Refusal normaliser]
      norm --> guard[Output guard<br/>names, echo, DB names,<br/>amounts, SSN, phones, emails,<br/>ids, dates]
      guard --> probe[Probing check<br/>3 refusals/blocks -> end + flag]
    end

    llm <-->|8 scoped tools,<br/>no ids as arguments| tools[Tool layer<br/>session-scoped client_id]
    cred -->|verify_caller| tools
    tools <-->|verity_agent role:<br/>read-only client data| db[(Postgres<br/>US region in prod)]
    agent -->|audit_events, append-only| db
    probe -->|reply text| tts[Piper TTS<br/>local]
    tts -->|audio| gw
    db --> dash[Staff dashboard<br/>localhost only, escaped]
```

\* The Twilio adapter is written but untested (needs an account).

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

1. **Audio in**: transcribed locally; audio is not stored.
2. **Name extraction** (`verity/names.py`): from the caller's words only,
   ignoring case; never from the client table (existence oracle, PLAN R1).
3. **Verification** (`verity/verification.py`, `Tools.verify_caller`): caller
   ID must match `phone_on_file` and the knowledge check must match exactly one
   client; both factors on shared phones; 2 failures per call -> general-only;
   5 per number per 24 h -> locked. The LLM never sees the answers.
4. **Classifier** (`verity/classifier.py`): existence probes, other people,
   tax advice, internals and injection get constant replies without the LLM.
5. **LLM + tools** (`verity/agent.py`, `verity/tools.py`): 8 tools offered,
   strict dispatch, no tool takes an identifier; `client_id` comes from the
   server-side session.
6. **Output guard** (`verity/guard.py`): the whole reply is replaced by a
   constant if anything not belonging to the verified caller is found.
7. **Audit** (`audit_events`): every tool call, refusal, block and dispatch
   rejection, with free text scrubbed of digit runs and dates.
8. **Retention**: call logs and audit events stay in the firm's database; a
   retention period is a firm policy decision (not implemented).
