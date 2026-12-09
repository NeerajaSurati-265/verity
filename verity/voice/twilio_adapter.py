"""Twilio Media Streams adapter.

Status: protocol-tested locally with a simulated stream
(tests/test_voice.py::test_twilio_media_stream_protocol_end_to_end sends
connected / start / mu-law media / stop to /ws/twilio and checks the reply
frames and the call log); NOT tested against real Twilio. A real test needs a
Twilio account and number, a public HTTPS/WSS URL (e.g. a tunnel) for the
webhook and the stream, and X-Twilio-Signature validation.

Twilio sends 8 kHz G.711 mu-law audio in base64 JSON frames over a WebSocket
(events: connected, start, media, mark, stop). This adapter:
  * decodes mu-law to 16-bit PCM and resamples 8 kHz -> 16 kHz for Whisper;
  * finds the end of each caller utterance with a simple energy VAD
    (speech, then ENDPOINT_MS of silence);
  * runs the same VoicePipeline as the browser demo (so the same classifier,
    tools and output guard);
  * resamples the reply to 8 kHz, mu-law encodes it and sends it back as
    media frames.

What a real deployment would still need (not built):
  * validating the X-Twilio-Signature header on the webhook;
  * treating caller ID as untrusted (it can be spoofed; see CLAUDE.md R3);
  * barge-in (stop playback when the caller talks) and streaming TTS;
  * dialling the staff transfer number for a warm transfer (looked up here,
    never by the LLM).
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field

import numpy as np

from verity.voice.audio import float_to_pcm16, pcm16_to_float, resample, ulaw_decode, ulaw_encode

TWILIO_RATE = 8000
FRAME_MS = 20
ENDPOINT_MS = 700
SPEECH_RMS = 0.02
MAX_UTTERANCE_MS = 15000


def twilio_payload_to_pcm16k(payload_b64: str) -> bytes:
    pcm8k = ulaw_decode(base64.b64decode(payload_b64))
    return float_to_pcm16(resample(pcm16_to_float(pcm8k), TWILIO_RATE, 16000))


def pcm_to_twilio_payloads(pcm: bytes, rate: int, frame_ms: int = FRAME_MS) -> list[str]:
    x = resample(pcm16_to_float(pcm), rate, TWILIO_RATE)
    ulaw = ulaw_encode(float_to_pcm16(x))
    step = TWILIO_RATE * frame_ms // 1000
    return [base64.b64encode(ulaw[i:i + step]).decode() for i in range(0, len(ulaw), step)]


@dataclass
class Endpointer:
    """Collects 16 kHz PCM and returns a complete utterance after trailing silence."""
    buf: bytearray = field(default_factory=bytearray)
    speaking: bool = False
    silence_ms: int = 0

    def push(self, pcm16k: bytes) -> bytes | None:
        x = pcm16_to_float(pcm16k)
        rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
        ms = len(x) * 1000 // 16000
        if rms >= SPEECH_RMS:
            self.speaking, self.silence_ms = True, 0
        elif self.speaking:
            self.silence_ms += ms
        if self.speaking:
            self.buf += pcm16k
        too_long = len(self.buf) // 32 >= MAX_UTTERANCE_MS
        if self.speaking and (self.silence_ms >= ENDPOINT_MS or too_long):
            out = bytes(self.buf)
            self.buf.clear()
            self.speaking, self.silence_ms = False, 0
            return out
        return None


def twiml_connect(stream_url: str, caller: str) -> str:
    """TwiML for the voice webhook: open a bidirectional media stream."""
    from xml.sax.saxutils import quoteattr
    return ('<?xml version="1.0" encoding="UTF-8"?><Response><Connect>'
            f'<Stream url={quoteattr(stream_url)}><Parameter name="caller" value={quoteattr(caller)}/>'
            '</Stream></Connect></Response>')


def media_message(stream_sid: str, payload: str) -> str:
    return json.dumps({"event": "media", "streamSid": stream_sid, "media": {"payload": payload}})
