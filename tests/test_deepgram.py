"""Deepgram speech-to-text: streaming, fallback, cap, keys. Fakes only: nothing here reaches Deepgram."""

import json
import logging
import threading
import time
from types import SimpleNamespace as NS

import pytest

from tests.test_voice_stream import FakeSTT, FakeTTS
from verity import byok, usage
from verity.voice import debug_audio, listen, providers
from verity.voice.deepgram_live import DeepgramFailure, DeepgramLive, TurnAssembler, failure_reason
from verity.voice.listen import Listener

DG_KEY = "0123456789abcdef" * 2 + "01234567"
SECOND = b"\x01\x00" * 16000


def results(text, final=False, speech_final=False, flushed=False):
    return NS(type="Results", is_final=final, speech_final=speech_final, from_finalize=flushed,
              channel=NS(alternatives=[NS(transcript=text)]))


# ------------------------------------------------------------------ turning messages into turns
def test_turns_end_on_speech_final():
    t = TurnAssembler()
    assert t.feed(results("how much")) == [("interim", "how much")]
    assert t.feed(results("How much is", final=True)) == [("interim", "How much is")]
    assert t.feed(results("a battery")) == [("interim", "How much is a battery")]
    assert t.feed(results("a battery?", final=True, speech_final=True)) == [("final", "How much is a battery?")]
    assert t.feed(NS(type="UtteranceEnd")) == []          # already delivered


def test_turns_end_on_utterance_end_when_noise_hides_the_pause():
    t = TurnAssembler()
    t.feed(results("Hello there.", final=True))
    assert t.feed(NS(type="UtteranceEnd")) == [("final", "Hello there.")]


def test_finalize_answers_even_without_words():
    t = TurnAssembler()
    assert t.feed(results("", final=True, flushed=True)) == [("flushed", "")]
    t.feed(results("Yes", final=True))
    assert t.feed(results("", final=True, flushed=True)) == [("final", "Yes"), ("flushed", "")]
    assert t.feed(NS(type="Metadata")) == []


# ------------------------------------------------------------------ the real SDK client on a fake socket
class Socket:
    """Stands in for websockets' sync connection, underneath the real deepgram-sdk."""

    def __init__(self, replies=()):
        self.sent, self.replies, self.hang_up = [], list(replies), threading.Event()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.hang_up.set()

    def send(self, data):
        self.sent.append(data)
        if isinstance(data, str) and json.loads(data)["type"] == "CloseStream":
            self.hang_up.set()

    def __iter__(self):
        yield from self.replies
        self.hang_up.wait(5)


def test_live_uses_the_sdk_correctly(monkeypatch):
    import deepgram.listen.v1.client as sdk
    msg = json.dumps({"type": "Results", "channel_index": [0, 1], "duration": 1.0, "start": 0.0, "is_final": True,
                      "speech_final": True, "metadata": {}, "channel": {"alternatives": [
                          {"transcript": "Hello.", "confidence": 0.9, "words": []}]}})
    sock, seen = Socket([msg]), {}

    def connect(url, additional_headers):
        seen.update(url=url, headers=additional_headers)
        return sock
    monkeypatch.setattr(sdk.websockets_sync_client, "connect", connect)
    monkeypatch.delenv("DEEPGRAM_MODEL", raising=False)
    monkeypatch.delenv("DEEPGRAM_LANGUAGE", raising=False)
    got, errors = [], []
    live = providers.DeepgramSTT(api_key=DG_KEY, keyterms=["Paneer Tikka", "EMI"]).open_live(lambda k, t: got.append((k, t)), errors.append)
    live.send(SECOND)
    live.finalize()
    live._send("send_keep_alive")
    for _ in range(100):
        if got:
            break
        time.sleep(0.01)
    live.close()
    assert got == [("final", "Hello.")] and errors == []
    for part in ("model=nova-3", "language=en-IN", "encoding=linear16", "sample_rate=16000", "numerals=true", "punctuate=true",
                 "interim_results=true", "endpointing=500", "keyterm=Paneer", "keyterm=EMI", "utterance_end_ms=1000", "mip_opt_out=true"):
        assert part in seen["url"]
    assert "smart_format" not in seen["url"]       # it writes dates in US order
    assert DG_KEY not in seen["url"] and DG_KEY in seen["headers"]["Authorization"]
    assert sock.sent[0] == SECOND
    assert [json.loads(x)["type"] for x in sock.sent[1:]] == ["Finalize", "KeepAlive", "CloseStream"]


def test_a_refused_connection_gives_a_fixed_reason():
    class Refused(Exception):
        status_code = 401

    class Client:
        listen = NS(v1=NS(connect=lambda **k: (_ for _ in ()).throw(Refused("Token " + DG_KEY))))
    with pytest.raises(DeepgramFailure) as e:
        DeepgramLive(Client(), {}, lambda *a: None, lambda r: None).open()
    assert e.value.reason == "invalid_key" and DG_KEY not in str(e.value)


@pytest.mark.parametrize("status,reason", [(401, "invalid_key"), (402, "no_credit"), (429, "rate_limit"), (500, "error")])
def test_failure_reasons(status, reason):
    e = RuntimeError()
    e.status_code = status
    assert failure_reason(e) == reason


# ------------------------------------------------------------------ the listener
class Live:
    def __init__(self, on_event, on_error):
        self.event, self.error = on_event, on_error
        self.sent, self.finalized, self.closed = [], 0, False

    def send(self, pcm):
        self.sent.append(pcm)

    def finalize(self):
        self.finalized += 1

    def close(self):
        self.closed = True


class StreamSTT:
    name, shared = "deepgram:fake", True

    def __init__(self, fail: str | None = None):
        self.fail, self.lives = fail, []

    def open_live(self, on_event, on_error):
        if self.fail:
            raise DeepgramFailure(self.fail)
        self.lives.append(Live(on_event, on_error))
        return self.lives[-1]


def make(stt):
    got = []
    ln = Listener(stt, lambda t: got.append(("text", t)), lambda pcm: got.append(("audio", pcm)),
                  lambda t: got.append(("interim", t)), lambda r: got.append(("fallback", r)))
    return ln, got


def test_streaming_forwards_audio_at_once_and_answers_before_speech_end():
    ln, got = make(StreamSTT())
    ln.start()
    ln.feed(b"ab")
    live = ln.live
    assert live.sent == [b"ab"]                     # not held back until the end
    live.event("interim", "how")
    live.event("final", "How much?")
    ln.end()
    live.event("flushed", "")                       # nothing more: no second, empty turn
    assert got == [("interim", "how"), ("text", "How much?")]


def test_silence_or_noise_asks_the_caller_again_once():
    ln, got = make(StreamSTT())
    ln.start(); ln.feed(b"ab"); ln.end()
    ln.live.event("flushed", "")
    assert got == [("text", "")]


def test_a_click_is_forgotten_but_a_short_yes_counts():
    ln, got = make(StreamSTT())
    ln.start(); ln.feed(b"ab"); ln.drop()
    ln.live.event("flushed", "")
    assert got == []
    ln.start(); ln.feed(b"ab"); ln.drop()
    ln.live.event("final", "Yes.")
    assert got == [("text", "Yes.")]


def test_failure_in_the_middle_loses_no_words(caplog):
    ln, got = make(StreamSTT())
    ln.start(); ln.feed(b"ab")
    with caplog.at_level(logging.WARNING):
        ln.live.error("no_credit")
    ln.feed(b"cd"); ln.end()
    assert got == [("fallback", "no_credit"), ("audio", b"abcd")]     # Whisper gets the whole utterance
    ln.start(); ln.feed(b"ef"); ln.end()
    assert got[-1] == ("audio", b"ef") and len(ln.stt.lives) == 1       # local for the rest of the call
    assert "no_credit" in caplog.text


def test_no_answer_after_speech_end_falls_back(monkeypatch):
    monkeypatch.setattr(listen, "FINAL_TIMEOUT_S", 0.05)
    ln, got = make(StreamSTT())
    ln.start(); ln.feed(b"ab"); ln.end()
    time.sleep(0.3)
    assert got == [("fallback", "timeout"), ("audio", b"ab")]


def test_connection_refused_falls_back():
    ln, got = make(StreamSTT(fail="invalid_key"))
    ln.start(); ln.feed(b"ab"); ln.end()
    assert got == [("fallback", "invalid_key"), ("audio", b"ab")]


def test_local_stt_gets_the_whole_utterance_at_the_end():
    ln, got = make(FakeSTT(""))
    ln.start(); ln.feed(b"ab"); ln.feed(b"cd")
    assert got == []
    ln.end()
    assert got == [("audio", b"abcd")]


# ------------------------------------------------------------------ the daily cap in seconds
def test_seconds_are_counted_and_capped(monkeypatch, tmp_path):
    monkeypatch.setenv("USAGE_DISABLED", "0")
    monkeypatch.setenv("USAGE_FILE", str(tmp_path / "usage.json"))
    monkeypatch.setenv("DEEPGRAM_DAILY_SECONDS_CAP", "3")
    ln, got = make(StreamSTT())
    ln.start(); ln.feed(SECOND); ln.feed(SECOND); ln.end()
    ln.live.event("final", "ok")
    assert usage.used("deepgram") == 2 and usage.remaining("deepgram") == 1
    ln.start(); ln.feed(SECOND); ln.end(); ln.close()
    assert usage.remaining("deepgram") == 0
    ln2, got2 = make(StreamSTT())
    ln2.start(); ln2.feed(b"ab"); ln2.end()
    assert got2 == [("fallback", "daily_cap"), ("audio", b"ab")] and ln2.stt.lives == []


def test_a_visitors_own_key_does_not_spend_the_shared_seconds(monkeypatch, tmp_path):
    monkeypatch.setenv("USAGE_DISABLED", "0")
    monkeypatch.setenv("USAGE_FILE", str(tmp_path / "usage.json"))
    stt = StreamSTT()
    stt.shared = False
    ln, _ = make(stt)
    ln.start(); ln.feed(SECOND); ln.end(); ln.close()
    assert usage.used("deepgram") == 0


# ------------------------------------------------------------------ choosing the backend, keys
def test_deepgram_is_the_default_with_a_key_and_local_without(monkeypatch):
    local = FakeSTT("")
    monkeypatch.setattr(providers, "local_stt", lambda: local)
    monkeypatch.delenv("VOICE_STT", raising=False)
    monkeypatch.setenv("DEEPGRAM_API_KEY", "")
    assert providers.make_stt() is local and providers.stt_provider() == "local"
    monkeypatch.setenv("DEEPGRAM_API_KEY", DG_KEY)
    assert providers.make_stt().live.name.startswith("deepgram:") and providers.stt_provider() == "deepgram"
    monkeypatch.setenv("DEEPGRAM_API_KEY", "")
    monkeypatch.setenv("VOICE_STT", "deepgram")
    assert providers.make_stt() is local


def test_a_visitor_key_selects_deepgram_for_that_call(monkeypatch):
    monkeypatch.setenv("VOICE_STT", "local")
    stt = providers.make_stt(None, None, DG_KEY)
    assert stt.live.name.startswith("deepgram:") and stt.live.shared is False


def test_prerecorded_uses_the_same_model_and_opts_out(monkeypatch):
    seen = {}

    def transcribe_file(**k):
        seen.update(k)
        return NS(results=NS(channels=[NS(alternatives=[NS(transcript="Hello.")])]))
    client = NS(listen=NS(v1=NS(media=NS(transcribe_file=transcribe_file))))
    assert providers.DeepgramSTT(client=client, language="en-IN").transcribe(SECOND)[0] == "Hello."
    assert seen["mip_opt_out"] is True and seen["model"] == "nova-3" and seen["request"][:4] == b"RIFF"


def test_deepgram_key_is_redacted_everywhere():
    assert DG_KEY not in byok.redact(f"key {DG_KEY}")
    assert DG_KEY not in byok.redact("{'Authorization': 'Token " + DG_KEY + "'}")
    assert "secret123" not in byok.redact("Authorization: Token secret123")


def test_log_filter_covers_deepgram_loggers(caplog):
    byok.install_log_filter()
    for name in ("deepgram", "verity.voice", "websockets.client"):
        with caplog.at_level(logging.INFO, logger=name):
            logging.getLogger(name).info("connect %s", {"deepgram_key": DG_KEY})
    assert DG_KEY not in caplog.text and "[key]" in caplog.text


def test_validate_deepgram(monkeypatch):
    import deepgram
    calls = []

    class Client:
        def __init__(self, api_key, timeout, max_retries):
            self.manage = NS(v1=NS(projects=NS(list=lambda: calls.append(api_key))))
    monkeypatch.setattr(deepgram, "DeepgramClient", Client)
    assert byok.validate_deepgram("nope") is False and calls == []
    assert byok.validate_deepgram(DG_KEY) is True and calls == [DG_KEY]


# ------------------------------------------------------------------ debug recordings
def test_debug_audio_is_off_by_default_keeps_thirty_and_is_wiped(monkeypatch, tmp_path):
    monkeypatch.setattr(debug_audio, "DIR", tmp_path / "debug-audio")
    monkeypatch.delenv("VOICE_DEBUG_SAVE_AUDIO", raising=False)
    debug_audio.save(SECOND)
    assert not debug_audio.DIR.exists()
    monkeypatch.setenv("VOICE_DEBUG_SAVE_AUDIO", "1")
    for _ in range(32):
        debug_audio.save(SECOND, text="hello")
    assert len(list(debug_audio.DIR.glob("*.wav"))) == 30
    assert '"text": "hello"' in (debug_audio.DIR / "heard.jsonl").read_text()
    debug_audio.on_startup()
    assert debug_audio.DIR.exists()                  # still on: keep them
    monkeypatch.setenv("VOICE_DEBUG_SAVE_AUDIO", "0")
    debug_audio.on_startup()
    assert not debug_audio.DIR.exists()


# ------------------------------------------------------------------ the whole call
@pytest.fixture
def app_client(domains_db, test_db, monkeypatch):
    from fastapi.testclient import TestClient

    import verity.app as app_mod
    from verity.llm import FakeProvider
    monkeypatch.setenv("POSTGRES_DB", test_db)
    monkeypatch.setattr(app_mod, "default_provider", lambda *a, **k: FakeProvider(["A battery is ₹4,500."] * 3))
    monkeypatch.setattr(providers, "make_tts", lambda *a, **k: FakeTTS())
    return TestClient(app_mod.app)


def until(ws, kind):
    got = []
    while not got or got[-1]["type"] != kind:
        got.append(ws.receive_json())
    return got


class TalkingLive(Live):
    """Answers a finalize the way Deepgram does."""
    dead = False

    def send(self, pcm):
        super().send(pcm)
        self.event("interim", "how much is")

    def finalize(self):
        self.error("error") if self.dead else (self.event("final", "How much is a battery?"), self.event("flushed", ""))


@pytest.mark.parametrize("dead", [False, True])
def test_call_with_streaming_captions_and_fallback(app_client, monkeypatch, dead):
    class STT(StreamSTT):
        def open_live(self, on_event, on_error):
            live = TalkingLive(on_event, on_error)
            live.dead = dead
            return live
    local = FakeSTT("How much is a battery")
    local.name = "faster-whisper:fake"
    monkeypatch.setattr(providers, "make_stt", lambda *a, **k: providers.FallbackSTT(STT(), lambda: local))
    with app_client.websocket_connect("/ws/talk/max") as ws:
        until(ws, "call")
        ws.send_json({"type": "speech_start"})
        ws.send_bytes(SECOND)
        assert until(ws, "interim")[-1]["text"] == "how much is"
        ws.send_json({"type": "speech_end"})
        got = until(ws, "done")
        assert next(m for m in got if m["type"] == "transcript")["text"].startswith("How much is a battery")
        assert [m["text"] for m in got if m["type"] == "sentence"] == ["A battery is ₹4,500."]
        hood = got[-1]["under_the_hood"]
        assert hood["guard"] == "passed"
        assert hood["heard_by"] == ("faster-whisper:fake" if dead else "deepgram:fake")
        assert hood["stt_fallback"] == ("error" if dead else None)
        ws.send_json({"type": "hangup"})


def test_byok_with_a_deepgram_key(app_client, monkeypatch, domains_db):
    got = []
    monkeypatch.setattr(byok, "validate_deepgram", lambda k: k == DG_KEY)
    monkeypatch.setattr(providers, "make_stt", lambda p=None, k=None, dg=None, langs=None, terms=None: got.append(dg) or FakeSTT(""))
    with app_client.websocket_connect("/ws/talk/max?byok=1") as ws:
        ws.send_json({"type": "byok", "deepgram_key": DG_KEY})
        assert ws.receive_json() == {"type": "byok", "ok": False, "deepgram_ok": True}
        ws.send_json({"type": "hangup"})
    assert got == [DG_KEY]
    stored = domains_db.execute("SELECT coalesce(string_agg(l::text, ''), '') || (SELECT coalesce(string_agg(a::text, ''), '')"
                                " FROM audit_events a) FROM call_logs l").fetchone()[0]
    assert DG_KEY not in stored


# ------------------------------------------------------------------ server-side resampling
def test_server_downsampling_removes_sound_above_the_new_limit():
    import numpy as np

    from verity.voice.audio import resample
    t = np.arange(48000) / 48000
    speech, hiss = 0.5 * np.sin(2 * np.pi * 1000 * t), 0.5 * np.sin(2 * np.pi * 12000 * t)
    rms = lambda x: float(np.sqrt(np.mean(x[200:-200] ** 2)))
    out = resample(speech.astype(np.float32), 48000, 16000)
    assert len(out) == 16000 and abs(rms(out) - 0.3536) < 0.02
    assert rms(resample(hiss.astype(np.float32), 48000, 16000)) < 0.01


# ------------------------------------------------------------------ a short pause must not cut the caller off
@pytest.mark.parametrize("text", ["My date of birth is", "third of August", "my last four are 7 5", "a large margherita and", "um",
                                  "Yes.", "yes please", "No.", "haan ji", "हाँ जी", "मेरी"])
def test_an_unfinished_turn_waits_for_the_longer_pause(text):
    t = TurnAssembler()
    assert [k for k, _ in t.feed(results(text, final=True, speech_final=True))] == ["interim"]
    assert t.feed(NS(type="UtteranceEnd")) == [("final", text)]


@pytest.mark.parametrize("text", ["What time do you close tonight?", "Can I get two?", "I want a large margherita.", "Yes, book it.",
                                  "My name is Dev Malhotra.", "कल सुबह क्लीनिंग के लिए अपॉइंटमेंट मिल सकता है?"])
def test_a_whole_sentence_is_answered_at_once(text):
    assert TurnAssembler().feed(results(text, final=True, speech_final=True)) == [("final", text)]


def test_yes_then_a_change_is_one_turn():
    t = TurnAssembler()
    t.feed(results("Yes.", final=True, speech_final=True))
    assert t.feed(results("Actually, make that two pizzas.", final=True, speech_final=True)) == [
        ("final", "Yes. Actually, make that two pizzas.")]


def test_the_region_is_configurable(monkeypatch):
    monkeypatch.setenv("DEEPGRAM_HOST", "api.us.deepgram.com")
    env = providers.DeepgramSTT(api_key=DG_KEY)._c._client_wrapper.get_environment()
    assert (env.base, env.production) == ("https://api.us.deepgram.com", "wss://api.us.deepgram.com")


# ------------------------------------------------------------------ hold to talk: one turn from press to release
def test_a_held_button_waits_for_the_release_however_long_the_pauses():
    ln, got = make(StreamSTT())
    ln.start(whole=True); ln.feed(b"ab")
    ln.live.event("final", "My date of birth is")
    ln.live.event("final", "third of August.")
    assert got == []
    ln.end()
    ln.live.event("flushed", "")
    assert got == [("text", "My date of birth is third of August.")]


def test_a_failure_while_the_button_is_held_keeps_all_the_audio():
    ln, got = make(StreamSTT())
    ln.start(whole=True); ln.feed(b"ab")
    ln.live.event("final", "My date")
    ln.feed(b"cd"); ln.live.error("error"); ln.end()
    assert got == [("fallback", "error"), ("audio", b"abcd")]


def test_no_answer_to_a_needless_finalize_is_not_a_failure(monkeypatch):
    """Deepgram does not promise an answer when nothing is left to write; the call must not change to Whisper for that."""
    monkeypatch.setattr(listen, "FINAL_TIMEOUT_S", 0.05)
    ln, got = make(StreamSTT())
    ln.start(); ln.feed(b"ab"); ln.live.event("final", "How much?"); ln.end()
    time.sleep(0.2)
    assert got == [("text", "How much?")] and ln.live is not None


# ------------------------------------------------------------------ the rules inside a real call
class Quiet(Live):
    def finalize(self):
        self.event("flushed", "")


@pytest.fixture
def call(app_client, monkeypatch):
    from verity.voice.deepgram_live import Words

    class STT(StreamSTT):
        def open_live(self, on_event, on_error):
            self.lives.append(Quiet(on_event, on_error))
            return self.lives[-1]
    stt = STT()
    monkeypatch.setattr(providers, "make_stt", lambda *a, **k: providers.FallbackSTT(stt, lambda: FakeSTT("")))
    with app_client.websocket_connect("/ws/talk/max") as ws:
        until(ws, "call")
        ws.send_json({"type": "text", "text": "How much is a battery?"})
        until(ws, "done")
        ws.send_json({"type": "playback", "state": "start"})
        ws.send_json({"type": "speech_start"})
        ws.send_bytes(b"ab")
        for _ in range(100):
            if stt.lives and stt.lives[0].sent:
                break
            time.sleep(0.02)
        time.sleep(1.6)                          # past the protected start of the reply
        yield ws, lambda kind, text, sure: stt.lives[0].event(kind, Words.of(text, sure))
        ws.send_json({"type": "hangup"})


def test_only_real_words_stop_her_in_a_call(call):
    ws, say = call
    say("interim", "hmm", 0.99)                   # one word
    say("interim", "a battery is", 0.99)          # her own words
    say("interim", "put the kettle on", 0.3)      # doubtful
    say("interim", "sorry, one question", 0.95)
    first = ws.receive_json()
    assert first["type"] == "interrupt"           # nothing before it: no caption, no stop
    assert ws.receive_json() == {"type": "interim", "text": "sorry, one question"}


def test_noise_is_not_shown_and_asks_nothing_of_the_agent(call):
    ws, say = call
    say("final", "yes", 0.99)                     # while she is talking: not an answer
    assert ws.receive_json() == {"type": "interim", "text": ""}
    ws.send_json({"type": "text", "text": "Thanks"})
    assert [m["text"] for m in until(ws, "done") if m["type"] == "transcript"] == ["Thanks"]
