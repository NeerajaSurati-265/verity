"""Speech providers behind two small interfaces (STT, TTS in pipeline.py), chosen per character with
automatic fallback to the local models.

  STT: local   faster-whisper on CPU (no data leaves the machine)
       deepgram  Deepgram Nova-3, streamed while the caller talks (verity/voice/listen.py, deepgram_live.py)
       gemini  Gemini audio understanding (models.generate_content with inline audio)
  TTS: local   Piper (the character's piper voice)
       gemini  Gemini TTS (models.generate_content, response_modalities AUDIO, a prebuilt or library voice). The accent and
               delivery instruction goes in the part's speech_metadata.style: the text itself is read out word for word

Not built (no key on this machine; see PROGRESS.md "Needs Neeraja"): ElevenLabs, Sarvam.
Not used: Gemini Live. Its native-audio output would speak model text that never passed the output
guard, and a text-only response mode is not documented; this key also lists no Live model.

Every provider is only ever given text that already passed the guard (TTS) or caller audio (STT).
"""

from __future__ import annotations

import io
import logging
import os
import time
import wave
from typing import Callable

from verity import hindi, production, usage
from verity.voice.audio import pcm16_to_float, resample

log = logging.getLogger("verity.voice")

GEMINI_TTS_MODEL = "gemini-3.8-flash-lite-tts"
GEMINI_STT_MODEL = "gemini-3.5-flash-lite"
STT_PROMPT_HINDI = ("Transcribe this phone caller's speech exactly, as plain text. The caller speaks English, Hindi or a mix. Write Hindi "
                    "words in Devanagari and English words in English; never translate. Write numbers as digits. Output only the "
                    "transcript, nothing else. If there is no speech, output nothing.")
STT_PROMPT = ("Transcribe this phone caller's speech exactly, in English, as plain text. "
              "Write numbers as digits. Output only the transcript, nothing else. If there is no speech, output nothing.")


def _client(api_key: str | None):
    from google import genai
    key = api_key or production.gemini_key()
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    return genai.Client(api_key=key, http_options={"api_version": "v1beta", "timeout": 30_000})


def _wav_bytes(pcm: bytes, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def _pcm_from_audio(data: bytes, mime: str) -> tuple[bytes, int]:
    """Gemini TTS returns 24 kHz 16-bit mono PCM; some responses wrap it in a WAV header."""
    if data[:4] == b"RIFF":
        with wave.open(io.BytesIO(data)) as w:
            return w.readframes(w.getnframes()), w.getframerate()
    rate = 24000
    for part in (mime or "").split(";"):
        if part.strip().startswith("rate="):
            rate = int(part.split("=")[1])
    return data, rate


def _generate(p, counter: str, **kw):
    """generate_content; a per-day 429 on the shared key is remembered so the demo stops asking today."""
    if p.shared and usage.exhausted(counter):
        raise RuntimeError(f"{counter}: today's quota is used up")
    usage.count(counter, shared=p.shared)
    try:
        return p._c.models.generate_content(**kw)
    except Exception as e:
        if p.shared and usage.is_daily_quota_error(e):
            usage.mark_exhausted(counter)
        raise


class GeminiTTS:
    def __init__(self, voice: str, model: str | None = None, api_key: str | None = None, client=None, style: str = ""):
        self.voice, self.style = voice, style
        self.model = model or os.environ.get("GEMINI_TTS_MODEL", GEMINI_TTS_MODEL)
        self.name = f"gemini-tts:{self.model}:{voice}"
        self.shared = api_key is None
        self._c = client or _client(api_key)

    def synthesize(self, text: str) -> tuple[bytes, int, float]:
        from google.genai import types as t
        t0 = time.perf_counter()
        part = t.Part(text=text, speech_metadata=t.SpeechMetadata(style=self.style) if self.style else None)
        r = _generate(self, "gemini_tts",
            model=self.model, contents=[t.Content(role="user", parts=[part])],
            config=t.GenerateContentConfig(response_modalities=["AUDIO"], speech_config=t.SpeechConfig(
                voice_config=t.VoiceConfig(prebuilt_voice_config=t.PrebuiltVoiceConfig(voice_name=self.voice)))))
        part = r.candidates[0].content.parts[0].inline_data
        pcm, rate = _pcm_from_audio(part.data, part.mime_type)
        return pcm, rate, (time.perf_counter() - t0) * 1000


class GeminiSTT:
    def __init__(self, model: str | None = None, api_key: str | None = None, client=None, languages=("en",)):
        self.model = model or os.environ.get("GEMINI_STT_MODEL", GEMINI_STT_MODEL)
        self.prompt = STT_PROMPT_HINDI if "hi" in languages else STT_PROMPT
        self.name = f"gemini-stt:{self.model}"
        self.shared = api_key is None
        self._c = client or _client(api_key)

    def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> tuple[str, float]:
        from google.genai import types as t
        t0 = time.perf_counter()
        if len(pcm) < sample_rate // 5:        # under 0.1 s
            return "", (time.perf_counter() - t0) * 1000
        audio = resample(pcm16_to_float(pcm), sample_rate, 16000)
        import numpy as np
        pcm16 = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        r = _generate(self, "gemini_stt",
            model=self.model,
            contents=[t.Part.from_bytes(data=_wav_bytes(pcm16, 16000), mime_type="audio/wav"), self.prompt],
            config=t.GenerateContentConfig(temperature=0, max_output_tokens=200))
        return (r.text or "").strip(), (time.perf_counter() - t0) * 1000


DEEPGRAM_MODEL = "nova-3"
DEEPGRAM_LANGUAGE = "en-IN"
DEEPGRAM_HOST = "api.eu.deepgram.com"   # nearest documented region to India: 0.18 s to connect, 0.27 s to the global (US) one
END_OF_SPEECH_MS = 500           # silence that ends a turn (the docs suggest 300 to 500 when speakers pause mid-thought). 300 cut real
                                 # callers off. Dictated numbers and half sentences wait longer: deepgram_live.unfinished


class DeepgramSTT:
    """Deepgram Nova-3. `open_live` streams one call; `transcribe` sends one finished recording (benchmarks, checks).

    Not `smart_format`: it rewrites every date in US order, also with en-IN ("third August 1988" became 08/03/1988,
    "three, eight, nineteen eighty eight" became 381988), so a caller with the right date of birth would fail.
    `numerals` keeps the words as said.

    A character who also speaks Hindi uses language "multi": it hears English and Hindi in one call, writes Hindi in Devanagari
    and marks the language of every utterance. Its numbers stay words in Hindi; verity/hindi.py reads them.

    `mip_opt_out` is always on: without it Deepgram may keep the audio to improve its models
    (https://developers.deepgram.com/trust-security/your-data)."""

    def __init__(self, model: str | None = None, language: str | None = None, api_key: str | None = None, client=None,
                 keyterms: tuple[str, ...] | list[str] = ()):
        self.keyterms = list(keyterms)             # the business's own public words, spelled as they should be written
        self.model = model or os.environ.get("DEEPGRAM_MODEL") or DEEPGRAM_MODEL
        self.language = language or os.environ.get("DEEPGRAM_LANGUAGE") or DEEPGRAM_LANGUAGE
        self.name = f"deepgram:{self.model}:{self.language}"
        self.shared = api_key is None
        if client is None:
            key = api_key or os.environ.get("DEEPGRAM_API_KEY", "")
            if not key:
                raise RuntimeError("DEEPGRAM_API_KEY is not set")
            from deepgram import DeepgramClient
            from deepgram.environment import DeepgramClientEnvironment
            h = os.environ.get("DEEPGRAM_HOST") or DEEPGRAM_HOST
            client = DeepgramClient(api_key=key, timeout=15, max_retries=0, environment=DeepgramClientEnvironment(
                base=f"https://{h}", production=f"wss://{h}", agent=f"wss://{h}", agent_rest=f"https://{h}"))
        self._c = client

    def live_params(self) -> dict:
        # `extra` options are strings on the socket's query line.
        return dict(model=self.model, language=self.language, encoding="linear16", sample_rate="16000", channels="1",
                    numerals="true", punctuate="true", interim_results="true", endpointing=str(END_OF_SPEECH_MS),
                    utterance_end_ms="1000", mip_opt_out="true", **self._terms())

    def _terms(self) -> dict:
        return {"keyterm": self.keyterms} if self.keyterms else {}

    def open_live(self, on_event: Callable[[str, str], None], on_error: Callable[[str], None]):
        from verity.voice.deepgram_live import DeepgramLive
        return DeepgramLive(self._c, self.live_params(), on_event, on_error).open()

    def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> tuple[str, float]:
        t0 = time.perf_counter()
        if len(pcm) < sample_rate // 5:        # under 0.1 s
            return "", (time.perf_counter() - t0) * 1000
        if self.shared and usage.remaining("deepgram") == 0:
            raise RuntimeError("deepgram: today's seconds are used up")
        r = self._c.listen.v1.media.transcribe_file(request=_wav_bytes(pcm, sample_rate), model=self.model,
                                                    language=self.language, numerals=True, punctuate=True,
                                                    mip_opt_out=True, **self._terms())
        usage.add_seconds("deepgram", len(pcm) / 2 / sample_rate, self.shared)
        alts = r.results.channels[0].alternatives
        return (alts[0].transcript if alts else "").strip(), (time.perf_counter() - t0) * 1000


class ByScriptTTS:
    """Two local voices: one for Hindi (Devanagari), one for everything else."""

    def __init__(self, main, hindi_voice: Callable):
        self.main, self._hindi_voice = main, hindi_voice
        self.name = self.last_used = main.name

    def synthesize(self, text: str):
        tts = self._hindi_voice() if hindi.DEVANAGARI.search(text) else self.main
        self.last_used = tts.name
        return tts.synthesize(text)


class FallbackTTS:
    """Try the primary TTS; on any error use the fallback (and say so in `last_used`)."""

    def __init__(self, primary, fallback_factory: Callable):
        self.primary, self._fallback_factory, self._fallback = primary, fallback_factory, None
        self.name = primary.name
        self.last_used = primary.name

    def synthesize(self, text: str):
        try:
            out = self.primary.synthesize(text)
            self.last_used = self.primary.name
            return out
        except Exception:
            if self._fallback is None:
                self._fallback = self._fallback_factory()
            out = self._fallback.synthesize(text)
            self.last_used = getattr(self._fallback, "last_used", self._fallback.name)
            return out


class FallbackSTT:
    _stuck = False

    def __init__(self, primary, fallback_factory: Callable):
        self.primary, self._fallback_factory, self._fallback = primary, fallback_factory, None
        self.name = primary.name
        self.last_used = primary.name

    @property
    def live(self):
        """The streaming engine behind this, if it has one."""
        return self.primary if hasattr(self.primary, "open_live") else None

    def use_fallback(self) -> None:
        """The streaming connection failed: the rest of this call is transcribed locally."""
        self._stuck = True

    def transcribe(self, pcm: bytes, sample_rate: int = 16000):
        try:
            if self._stuck:
                raise RuntimeError("using the fallback for this call")
            out = self.primary.transcribe(pcm, sample_rate)
            self.last_used = self.primary.name
            return out
        except Exception:
            if self._fallback is None:
                self._fallback = self._fallback_factory()
            self.last_used = self._fallback.name
            return self._fallback.transcribe(pcm, sample_rate)


_LOCAL: dict[str, object] = {}


def local_tts(voice: str, speaker: str = ""):
    from verity.voice.tts import PiperTTS
    key = f"{voice}#{speaker}" if speaker else voice
    if key not in _LOCAL:
        try:
            _LOCAL[key] = PiperTTS(voice, speaker)
        except FileNotFoundError:
            _LOCAL[key] = _LOCAL.get("en_US-lessac-medium") or PiperTTS("en_US-lessac-medium")
    return _LOCAL[key]


class LocalWords:
    """The shared Whisper model, listening for one character's own words."""

    def __init__(self, stt, keyterms):
        self._stt, self._keyterms, self.name = stt, tuple(keyterms), stt.name

    def transcribe(self, pcm: bytes, sample_rate: int = 16000):
        return self._stt.transcribe(pcm, sample_rate, self._keyterms)


def local_stt():
    from verity.voice.stt import WhisperSTT
    if "whisper" not in _LOCAL:
        _LOCAL["whisper"] = WhisperSTT()
    return _LOCAL["whisper"]


def make_tts(character, provider: str | None = None, api_key: str | None = None):
    """The character's TTS: `provider` or VOICE_TTS (local | gemini), falling back to local Piper."""
    name = provider or os.environ.get("VOICE_TTS", "local")
    pv = character.voice.providers.get("piper")
    piper = (pv.voice, pv.speaker) if pv else ("en_US-lessac-medium", "")
    hv = character.voice.providers.get("piper_hi")

    def local():
        main = local_tts(*piper)
        return ByScriptTTS(main, lambda: local_tts(hv.voice, hv.speaker)) if hv else main
    if name == "gemini" and "gemini" in character.voice.providers:
        try:
            gv = character.voice.providers["gemini"]
            return FallbackTTS(GeminiTTS(gv.voice, api_key=api_key, style=gv.style), local)
        except RuntimeError:
            pass
    return local()


def warm_up() -> None:
    """At server start: load what the first caller would otherwise wait for. Whisper only when it is the engine in use; with
    Deepgram it is loaded if a call falls back to it."""
    from verity import characters
    try:
        for ch in characters.characters().values():
            if ch.playground:
                make_tts(ch, "local").synthesize(ch.texts.get("ACK") or "One moment.")
        if stt_provider() == "local":
            local_stt()
    except Exception as e:                       # e.g. no speech models in an API-only checkout
        log.warning("speech models not warmed: %s", type(e).__name__)


def stt_provider() -> str:
    """The configured speech-to-text, or local when its key is missing."""
    name = (os.environ.get("VOICE_STT") or production.default_stt()).strip().lower()
    key = {"deepgram": os.environ.get("DEEPGRAM_API_KEY"), "gemini": production.gemini_key()}.get(name)
    return name if key else "local"


def make_stt(provider: str | None = None, api_key: str | None = None, deepgram_key: str | None = None,
             languages: tuple[str, ...] | list[str] = ("en",), keyterms: tuple[str, ...] | list[str] = ()):
    """The call's speech-to-text: `provider` or VOICE_STT (local | deepgram | gemini). A visitor's own Deepgram key
    selects Deepgram for that call. No key, or any error later: local Whisper."""
    name = "deepgram" if deepgram_key else provider or os.environ.get("VOICE_STT") or production.default_stt()
    local = (lambda: LocalWords(local_stt(), keyterms)) if keyterms else local_stt
    if name == "deepgram":
        try:
            return FallbackSTT(DeepgramSTT(api_key=deepgram_key, language="multi" if "hi" in languages else None, keyterms=keyterms), local)
        except RuntimeError:
            log.warning("VOICE_STT=deepgram but DEEPGRAM_API_KEY is not set: using local Whisper")
    if name == "gemini":
        try:
            return FallbackSTT(GeminiSTT(api_key=api_key, languages=languages), local)
        except RuntimeError:
            pass
    return local()
