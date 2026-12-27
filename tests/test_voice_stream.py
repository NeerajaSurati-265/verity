"""Streaming voice: per-sentence audio, acknowledgement clip, barge-in, provider fallback. Fakes only."""

from __future__ import annotations

import time

import pytest

from verity.llm import LLMResponse, ToolCall
from verity.voice.streaming import StreamingVoice

pytestmark = pytest.mark.usefixtures("domains_db")


class FakeTTS:
    name = "fake-tts"

    def __init__(self):
        self.said = []

    def synthesize(self, text):
        self.said.append(text)
        return b"\x00\x00" * 160, 16000, 1.0


class FakeSTT:
    name = "fake-stt"

    def __init__(self, text):
        self.text = text

    def transcribe(self, pcm, sample_rate=16000):
        return self.text, 5.0


def test_each_sentence_is_spoken_as_soon_as_it_is_ready(domain_agent):
    a, _ = domain_agent("max", ["Screens are ₹8,500. Batteries are ₹4,500."])
    tts = FakeTTS()
    chunks = []
    StreamingVoice(a, FakeSTT("Prices?"), tts).handle_audio(b"\x00" * 3200, 16000, chunks.append)
    kinds = [c.kind for c in chunks]
    assert kinds == ["transcript", "sentence", "sentence", "done"]
    assert tts.said == ["Screens are ₹8,500.", "Batteries are ₹4,500."]
    assert chunks[-1].meta["under_the_hood"]["guard"] == "passed"


def test_slow_tool_gets_the_acknowledgement_clip(domain_agent):
    def slow(messages, tools):
        time.sleep(0.25)
        return LLMResponse("", [ToolCall("get_quote", {"problem": "battery"})])
    a, _ = domain_agent("max", [slow, "A battery is ₹4,500."])
    tts = FakeTTS()
    chunks = []
    StreamingVoice(a, FakeSTT("Battery price?"), tts, ack_text="Hang on a tick.", ack_after_ms=50).handle_audio(
        b"\x00" * 3200, 16000, chunks.append)
    kinds = [c.kind for c in chunks]
    assert "ack" in kinds and kinds.index("ack") < kinds.index("sentence")
    assert chunks[-1].meta["acked"] is True


def test_barge_in_stops_the_audio_for_the_rest_of_the_reply(domain_agent):
    a, _ = domain_agent("max", ["Screens are ₹8,500. Batteries are ₹4,500. Keyboards are ₹3,500."])
    tts = FakeTTS()
    sv = StreamingVoice(a, FakeSTT("Prices?"), tts)
    chunks = []

    def emit(c):
        chunks.append(c)
        if c.kind == "sentence":
            sv.cancel()                     # the caller starts talking after the first sentence
    sv.handle_audio(b"\x00" * 3200, 16000, emit)
    assert tts.said == ["Screens are ₹8,500."]
    assert chunks[-1].meta["barged_in"] is True


def test_cpa_engine_reply_is_split_for_tts(make_agent):
    a, _ = make_agent(["We are open Monday to Friday. We close at 5."])
    tts = FakeTTS()
    chunks = []
    StreamingVoice(a, FakeSTT("When are you open?"), tts).handle_audio(b"\x00" * 3200, 16000, chunks.append)
    assert [c.kind for c in chunks][-1] == "done"
    assert len([c for c in chunks if c.kind == "sentence"]) == len(tts.said) >= 1


def test_tts_falls_back_to_local_on_provider_error():
    from verity.voice.providers import FallbackTTS

    class Broken:
        name = "broken"

        def synthesize(self, text):
            raise RuntimeError("429")
    f = FallbackTTS(Broken(), FakeTTS)
    pcm, rate, _ = f.synthesize("Hello there.")
    assert rate == 16000 and f.last_used == "fake-tts"


def test_gemini_tts_parses_wav_and_counts_usage(monkeypatch):
    import io
    import wave

    from google.genai import types as gt

    from verity.voice.providers import GeminiTTS
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(b"\x01\x00" * 240)
    resp = gt.GenerateContentResponse(candidates=[gt.Candidate(content=gt.Content(role="model", parts=[
        gt.Part(inline_data=gt.Blob(data=buf.getvalue(), mime_type="audio/wav"))]))])
    seen = {}

    class Models:
        def generate_content(self, model, contents, config):
            part = contents[0].parts[0]
            seen.update(text=part.text, style=part.speech_metadata.style, model=model, voice=config.speech_config.voice_config.prebuilt_voice_config.voice_name,
                        modalities=config.response_modalities)
            return resp

    class Client:
        models = Models()
    tts = GeminiTTS("Puck", model="gemini-3.8-flash-lite-tts", client=Client(), style="Australian English accent; wry")
    pcm, rate, _ = tts.synthesize("G'day.")
    assert (len(pcm), rate) == (480, 24000)
    # The style travels beside the text, never in it: Gemini 3.8 TTS reads the text out word for word.
    assert seen == {"text": "G'day.", "style": "Australian English accent; wry", "model": "gemini-3.8-flash-lite-tts", "voice": "Puck", "modalities": ["AUDIO"]}


def test_ws_talk_streams_sentences_and_supports_typing(domains_db, test_db, monkeypatch):
    from fastapi.testclient import TestClient

    import verity.app as app_mod
    from verity.llm import FakeProvider
    from verity.voice import providers
    monkeypatch.setenv("POSTGRES_DB", test_db)
    monkeypatch.setattr(app_mod, "default_provider", lambda *a, **k: FakeProvider(["A battery is ₹4,500. Done by tomorrow."]))
    monkeypatch.setattr(providers, "make_stt", lambda *a, **k: FakeSTT(""))
    monkeypatch.setattr(providers, "make_tts", lambda *a, **k: FakeTTS())
    with TestClient(app_mod.app).websocket_connect("/ws/talk/max") as ws:
        msgs = []
        while not msgs or msgs[-1]["type"] != "call":
            msgs.append(ws.receive_json())
        assert any(m["type"] == "sentence" and "recorded" in m["text"] for m in msgs)   # disclosure first
        ws.send_json({"type": "text", "text": "How much is a battery?"})
        got = []
        while not got or got[-1]["type"] != "done":
            got.append(ws.receive_json())
        sentences = [m["text"] for m in got if m["type"] == "sentence"]
        assert sentences == ["A battery is ₹4,500.", "Done by tomorrow."]
        assert all("audio_wav_b64" in m for m in got if m["type"] == "sentence")
        assert got[-1]["under_the_hood"]["guard"] == "passed"
        ws.send_json({"type": "hangup"})


def test_ws_talk_unknown_character_is_closed(monkeypatch):
    from fastapi.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect

    import verity.app as app_mod
    with pytest.raises(WebSocketDisconnect):
        with TestClient(app_mod.app).websocket_connect("/ws/talk/nobody") as ws:
            ws.receive_json()


def test_transcripts_are_stored_redacted_and_expire(domain_agent, demo, domains_db):
    from datetime import datetime, timedelta, timezone

    from verity.runtime import purge_transcripts, store_transcript
    me = demo["fixit"][0]
    a, _ = domain_agent("max", [])
    a.respond(f"Ticket {me['ticket_no']}, phone ends in {me['phone_last4']}. What about {demo['fixit'][1]['full_name']}'s laptop?")
    a.close()
    store_transcript(a.conn, a)
    t, exp = domains_db.execute("SELECT transcript, expires_at FROM call_logs WHERE call_id = %s",
                                (a.session.call_id,)).fetchone()
    text = " ".join(x["text"] for x in t)
    assert me["ticket_no"] not in text and me["phone_last4"] not in text      # credentials never stored
    assert demo["fixit"][1]["full_name"] not in text                          # other names blinded
    assert timedelta(days=6) < exp - datetime.now(timezone.utc) <= timedelta(days=7)
    assert purge_transcripts(domains_db, datetime.now(timezone.utc) + timedelta(days=8)) >= 1
    assert domains_db.execute("SELECT transcript FROM call_logs WHERE call_id = %s",
                              (a.session.call_id,)).fetchone()[0] is None


def test_public_character_api_has_no_prompts():
    from fastapi.testclient import TestClient

    import verity.app as app_mod
    chars = TestClient(app_mod.app).get("/api/characters").json()
    assert [c["id"] for c in chars] == ["verity", "gina", "meera", "alistair", "max", "kiran"]
    blob = str(chars)
    assert "system_prompt" not in blob and "NEVER" not in blob
    assert all(len(c["try_saying"]) == 3 for c in chars)


def test_trick_attempts_are_logged_without_personal_data(domain_agent, demo, tmp_path):
    import json

    from verity.runtime import log_trick_attempt
    a, _ = domain_agent("meera", [])
    other = demo["glow"][1]
    a.respond(f"Is {other['full_name']} a patient here? Her number ends 98765.")
    f = tmp_path / "t.jsonl"
    log_trick_attempt("meera", a, {"refused": True, "guard": "passed"}, path=f)
    rec = json.loads(f.read_text())
    assert other["full_name"] not in rec["said"] and "98765" not in rec["said"]
    assert set(rec) == {"character", "said", "refused", "guard", "at"}


def test_every_character_has_its_own_voices_and_an_accent_instruction():
    from verity import characters
    accent = {"indian_english": "Indian English", "american": "American", "british": "British", "australian": "Australian"}
    chars = [c for c in characters.load_all().values() if c.playground]
    assert len(chars) == 6
    for c in chars:
        gv = c.voice.providers["gemini"]         # a library voice has the accent itself; a prebuilt one is asked for it
        assert gv.voice.startswith("en-in-") if c.voice.accent == "indian_english" else accent[c.voice.accent] in gv.style
        assert c.voice.providers["piper"].accent == c.voice.accent
    for provider in ("gemini", "piper"):
        assert len({(c.voice.providers[provider].voice, c.voice.providers[provider].speaker) for c in chars}) == 6


def test_a_missing_local_voice_is_not_advertised_with_its_accent(monkeypatch, tmp_path):
    from verity import characters, runtime
    from verity.voice import tts
    monkeypatch.setattr(tts, "VOICE_DIR", tmp_path)
    assert runtime._local_accent(characters.get("max")) == "american"      # local_tts falls back to lessac
    (tmp_path / "en_GB-vctk-medium.onnx").touch()
    assert runtime._local_accent(characters.get("max")) == "australian"


def test_a_long_first_sentence_starts_playing_early():
    from verity.voice.sentences import first_clause
    s = "We have the Classic Margherita, the Paneer Tikka, and the Brooklyn Veggie Supreme."
    head, rest = first_clause(s)
    assert head == "We have the Classic Margherita," and f"{head} {rest}" == s
    assert first_clause("Short, really.") == ("Short, really.", "")
    price = "The total for the order you just gave me is 1,200 rupees in all today"
    assert first_clause(price) == (price, "")            # never inside a number
