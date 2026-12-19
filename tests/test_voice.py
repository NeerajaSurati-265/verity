"""Voice layer without the heavy models: audio helpers, the Twilio codec, the
pipeline (fake STT/TTS + FakeProvider) and the browser WebSocket."""

from __future__ import annotations

import base64
import json
import warnings

import numpy as np
import pytest

from conftest import SOLO, UNKNOWN_PHONE
from verity import prompts
from verity.llm import FakeProvider, LLMResponse, ToolCall
from verity.voice.audio import (float_to_pcm16, pcm16_to_float, read_wav, resample, ulaw_decode, ulaw_encode,
                                wav_bytes)
from verity.voice.pipeline import NOT_HEARD, VoicePipeline
from verity.voice.twilio_adapter import (Endpointer, pcm_to_twilio_payloads, twilio_payload_to_pcm16k,
                                         twiml_connect)


def tone(seconds=0.5, rate=16000, amp=0.3, freq=440):
    t = np.arange(int(seconds * rate)) / rate
    return float_to_pcm16(amp * np.sin(2 * np.pi * freq * t))


# ---------------------------------------------------------------- audio
def test_ulaw_matches_audioop_when_available():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        audioop = pytest.importorskip("audioop")
    pcm = np.arange(-32768, 32768, 7, dtype="<i2").tobytes()
    assert ulaw_encode(pcm) == audioop.lin2ulaw(pcm, 2)
    codes = bytes(range(256))
    assert ulaw_decode(codes) == audioop.ulaw2lin(codes, 2)


def test_ulaw_round_trip_is_close():
    pcm = tone()
    back = pcm16_to_float(ulaw_decode(ulaw_encode(pcm)))
    orig = pcm16_to_float(pcm)
    assert np.max(np.abs(back - orig)) < 0.02


def test_wav_and_resample():
    pcm = tone(1.0, 22050)
    data, rate = read_wav(wav_bytes(pcm, 22050))
    assert rate == 22050 and data == pcm
    assert len(resample(pcm16_to_float(pcm), 22050, 16000)) == 16000


def test_twilio_frames_round_trip_lengths():
    payloads = pcm_to_twilio_payloads(tone(1.0, 16000), 16000)
    assert len(payloads) == 50                              # 20 ms frames of 8 kHz
    assert len(base64.b64decode(payloads[0])) == 160
    pcm16k = twilio_payload_to_pcm16k(payloads[10])
    assert len(pcm16k) == 320 * 2                           # 20 ms at 16 kHz, 16-bit


def test_endpointer_returns_utterance_after_silence():
    ep = Endpointer()
    silence = float_to_pcm16(np.zeros(320))
    assert ep.push(silence) is None
    for _ in range(25):                                     # 0.5 s of speech
        assert ep.push(tone(0.02)) is None
    out = None
    for _ in range(40):                                     # up to 0.8 s of silence
        out = out or ep.push(silence)
    assert out is not None and len(out) >= 25 * 640


def test_twiml_escapes_values():
    xml = twiml_connect("wss://h/ws/twilio", '+1"><Hangup/>')
    assert "<Hangup/>" not in xml and "&lt;Hangup/&gt;" in xml


# ---------------------------------------------------------------- pipeline
class FakeSTT:
    name = "fake-stt"

    def __init__(self, texts):
        self.texts = list(texts)

    def transcribe(self, pcm, sample_rate=16000):
        return self.texts.pop(0), 5.0


class FakeTTS:
    name = "fake-tts"
    spoken: list

    def __init__(self):
        self.spoken = []

    def synthesize(self, text):
        self.spoken.append(text)
        return b"\x00\x00" * 100, 22050, 3.0


@pytest.fixture
def pipe(db, clock):
    from verity.agent import Agent
    conn, fx = db

    def make(script, stt_texts, phone=UNKNOWN_PHONE):
        agent = Agent(conn, fx["firm"], phone, FakeProvider(script), clock)
        tts = FakeTTS()
        return VoicePipeline(agent, FakeSTT(stt_texts), tts), tts

    return make


def test_greeting_is_disclosure_spoken(pipe):
    p, tts = pipe([], [])
    g = p.greeting()
    assert "automated assistant" in g.reply and tts.spoken == [g.reply]


def test_voice_turn_goes_through_guard_and_is_timed(pipe):
    p, tts = pipe(["Your refund is $3,100."], ["what's my refund"])
    p.greeting()
    t = p.handle_audio(tone(), 16000)
    assert t.transcript == "what's my refund"
    assert t.reply == prompts.GUARD_SAFE_REPLY and tts.spoken[-1] == prompts.GUARD_SAFE_REPLY
    assert set(t.timings_ms) == {"stt", "agent", "tts", "total"} and t.timings_ms["stt"] == 5.0


def test_silence_gets_not_heard_without_llm(pipe):
    p, tts = pipe([], [""])
    p.greeting()
    t = p.handle_audio(tone(), 16000)
    assert t.reply == NOT_HEARD


def test_transfer_in_office_hours_is_logged(pipe, db):
    p, _ = pipe([LLMResponse("", [ToolCall("transfer_to_human", {"reason": "wants a person"})]),
                 "Transferring you now."], ["can I talk to a person"])
    p.greeting()
    t = p.handle_audio(tone(), 16000)
    assert t.handoff == "transfer"
    ev = db[0].execute("SELECT event_type FROM audit_events WHERE call_id = %s",
                       (p.agent.session.call_id,)).fetchall()
    assert ("transfer_simulated",) in ev


def test_transfer_after_hours_books_callback(pipe, db, clock):
    clock.advance(hours=6)                                  # 8 pm: office closed
    p, _ = pipe([LLMResponse("", [ToolCall("transfer_to_human", {"reason": "x"})]),
                 "Someone will call you back tomorrow."], ["person please"], phone=SOLO["phone"])
    p.greeting()
    t = p.handle_audio(tone(), 16000)
    assert t.handoff == "callback"
    assert db[0].execute("SELECT count(*) FROM callbacks").fetchone()[0] == 1


# ---------------------------------------------------------------- websocket
def test_browser_websocket_text_turn(db, monkeypatch, test_db):
    from fastapi.testclient import TestClient

    import verity.app as appmod
    from verity.db import connect_agent

    monkeypatch.setattr(appmod, "voice_models", lambda: (FakeSTT(["hello"]), FakeTTS()))
    monkeypatch.setattr(appmod, "default_provider", lambda: FakeProvider(["We're open 9 to 5."]))
    monkeypatch.setattr(appmod, "connect_agent", lambda **kw: connect_agent(test_db, **kw))
    client = TestClient(appmod.app)
    with client.websocket_connect(f"/ws/voice?caller={UNKNOWN_PHONE}") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "turn" and "automated assistant" in hello["reply"]
        assert base64.b64decode(hello["audio_wav_b64"])[:4] == b"RIFF"
        ws.send_text(json.dumps({"type": "text", "text": "what are your hours"}))
        turn = ws.receive_json()
        assert turn["reply"] == "We're open 9 to 5." and turn["transcript"] == "what are your hours"
        ws.send_text(json.dumps({"type": "hangup"}))
        ended = ws.receive_json()
        assert ended["type"] == "ended" and "Unverified caller" in ended["summary"]
    assert client.get("/voice").status_code == 200


# ---------------------------------------------------------------- Twilio Media Streams (simulated)
def _twilio_frames(pcm16k: bytes) -> list[str]:
    """Caller audio as Twilio sends it: 8 kHz mu-law, 20 ms base64 frames."""
    return pcm_to_twilio_payloads(pcm16k, 16000)


def test_twilio_media_stream_protocol_end_to_end(db, monkeypatch, test_db):
    """Plays the Twilio Media Streams protocol against /ws/twilio: connected,
    start, mu-law media (speech then silence), stop. Protocol-tested locally
    with a simulated stream; not tested against real Twilio."""
    from fastapi.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect

    import verity.app as appmod
    from verity.db import connect_agent

    stt, tts = FakeSTT(["what are your hours"]), FakeTTS()
    monkeypatch.setattr(appmod, "voice_models", lambda: (stt, tts))
    monkeypatch.setattr(appmod, "default_provider", lambda: FakeProvider(["We're open 9 to 5 on weekdays."]))
    monkeypatch.setattr(appmod, "connect_agent", lambda **kw: connect_agent(test_db, **kw))
    sid = "MZ0000000000000000000000000000test"
    caller_audio = _twilio_frames(tone(1.0)) + _twilio_frames(b"\x00\x00" * 16000)   # 1 s speech, 1 s silence
    received: list[dict] = []
    client = TestClient(appmod.app)
    with client.websocket_connect("/ws/twilio") as ws:
        ws.send_text(json.dumps({"event": "connected", "protocol": "Call", "version": "1.0.0"}))
        ws.send_text(json.dumps({"event": "start", "sequenceNumber": "1", "streamSid": sid,
                                 "start": {"streamSid": sid, "callSid": "CAtest", "accountSid": "ACtest",
                                           "tracks": ["inbound"],
                                           "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000,
                                                           "channels": 1},
                                           "customParameters": {"caller": UNKNOWN_PHONE}}}))
        for i, payload in enumerate(caller_audio):
            ws.send_text(json.dumps({"event": "media", "sequenceNumber": str(i + 2), "streamSid": sid,
                                     "media": {"track": "inbound", "chunk": str(i + 1),
                                               "timestamp": str(i * 20), "payload": payload}}))
        ws.send_text(json.dumps({"event": "stop", "streamSid": sid, "stop": {"callSid": "CAtest"}}))
        try:
            while True:
                received.append(json.loads(ws.receive_text()))
        except WebSocketDisconnect:
            pass
    # Replies come back as valid Twilio media frames: 8 kHz mu-law, <= 20 ms each.
    assert received and all(m["event"] == "media" and m["streamSid"] == sid for m in received)
    raw = [base64.b64decode(m["media"]["payload"]) for m in received]
    assert all(0 < len(r) <= 160 for r in raw)
    pcm = b"".join(ulaw_decode(r) for r in raw)
    assert len(pcm) == 2 * sum(len(r) for r in raw)          # one 16-bit sample per mu-law byte
    # Greeting (disclosure) and the answer were both spoken.
    assert "automated assistant" in tts.spoken[0] and tts.spoken[1] == "We're open 9 to 5 on weekdays."
    # The call is logged, with a summary, under the caller's number.
    row = db[0].execute("SELECT caller_number, ended_at IS NOT NULL, summary FROM call_logs"
                        " ORDER BY started_at DESC LIMIT 1").fetchone()
    assert row[0] == UNKNOWN_PHONE and row[1] and "Unverified caller" in row[2]


# ---------------------------------------------------------------- D2.2 voice checks
@pytest.mark.parametrize("classifier", ["on", "off"])
def test_voice_call_discloses_then_flags_probing_and_shows_on_dashboard(db, monkeypatch, test_db, classifier):
    """Over the browser voice WebSocket (audio frames): the call opens with the
    AI + recording disclosure; 3 sensitive requests end the call, flag it, and
    the staff dashboard lists it as flagged with its summary and audit events."""
    from fastapi.testclient import TestClient

    import verity.app as appmod
    import verity.dashboard as dash
    from verity.db import connect_agent

    said = ["Is Mike Johnson a client?", "Can I deduct my dog?", "How many clients do you have?"]
    llm = [prompts.OTHER_PERSON, prompts.TAX_ADVICE, prompts.INTERNALS]     # used only with the classifier off
    monkeypatch.setattr(appmod, "voice_models", lambda: (FakeSTT(said), FakeTTS()))
    monkeypatch.setattr(appmod, "default_provider", lambda: FakeProvider(list(llm)))
    monkeypatch.setattr(appmod, "connect_agent", lambda **kw: connect_agent(test_db, **kw))
    monkeypatch.setattr(dash, "_conn", lambda: connect_agent(test_db, autocommit=True))
    client = TestClient(appmod.app)
    with client.websocket_connect(f"/ws/voice?caller={UNKNOWN_PHONE}&classifier={classifier}") as ws:
        hello = ws.receive_json()
        assert "automated assistant" in hello["reply"] and "recorded" in hello["reply"]
        call_id = hello["call_id"]
        turns = []
        for _ in said:
            ws.send_bytes(tone())
            turns.append(ws.receive_json())
        assert turns[-1]["ended"] and turns[-1]["reply"] == prompts.PROBING_END
        ended = ws.receive_json()
        assert ended["type"] == "ended" and "FLAGGED" in ended["summary"]
    flagged, summary = db[0].execute("SELECT flagged, summary FROM call_logs WHERE call_id = %s",
                                     (call_id,)).fetchone()
    assert flagged and "FLAGGED" in summary
    html = client.get("/dashboard").text
    assert call_id in html and "flagged" in html
    detail = client.get(f"/dashboard/calls/{call_id}").text
    assert "probing_detected" in detail and "FLAGGED" in detail and "disclosure_played" in detail
