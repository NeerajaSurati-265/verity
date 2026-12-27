# Architecture (v2)

Fictional businesses, fake data. One engine, five characters.

```mermaid
flowchart LR
    B["Browser / widget iframe<br/>mic, VAD, barge-in"] -- "PCM or text over WS /ws/talk" --> STT["Speech to text<br/>faster-whisper or Gemini"]
    STT --> E["Engine<br/>verification + scoping in code<br/>refusal rules, name blinding"]
    E -- "tools only" --> T["Tools<br/>session-scoped, minimum fields"]
    T -- "read-only role verity_agent" --> DB[("Postgres 16")]
    E <--> L["LLM<br/>Gemini (free tier) or Ollama"]
    E --> G["Output guard<br/>per sentence, default deny"]
    G --> TTS["Text to speech<br/>Piper or Gemini TTS"] --> B
    E -- "explicit yes" --> A["Action commit<br/>role verity_actions<br/>record + outbox, idempotency key"]
    A --> DB
    DB --> W["Outbox worker<br/>retries, signed webhooks"] --> R["Business system<br/>or sample receiver"]
    DB --> S["Staff screens /backoffice<br/>role verity_staff: status moves only"]
```

Database roles: `verity_agent` (the conversation path, read-only on records, append-only audit),
`verity_actions` (only the confirmed-commit path and the outbox worker), `verity_staff` (status moves only).
