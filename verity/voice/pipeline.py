"""One spoken turn: PCM -> STT -> Agent.respond (classifier, tools, guard) -> TTS.

Every stage is timed. The agent and its output guard are the same objects
the text agent uses, so the voice path has exactly the same protections.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Protocol

from verity.agent import Agent, TurnResult


class STT(Protocol):
    name: str

    def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> tuple[str, float]: ...


class TTS(Protocol):
    name: str

    def synthesize(self, text: str) -> tuple[bytes, int, float]: ...


NOT_HEARD = "Sorry, I didn't catch that. Could you say it again?"


@dataclass
class VoiceTurn:
    transcript: str
    reply: str
    audio_pcm: bytes
    audio_rate: int
    timings_ms: dict = field(default_factory=dict)
    ended: bool = False
    handoff: str | None = None          # "transfer" | "callback" | None
    agent_turn: TurnResult | None = None


class VoicePipeline:
    def __init__(self, agent: Agent, stt: STT, tts: TTS):
        self.agent = agent
        self.stt = stt
        self.tts = tts

    def greeting(self) -> VoiceTurn:
        text = self.agent.open()
        pcm, rate, tts_ms = self.tts.synthesize(text)
        return VoiceTurn("", text, pcm, rate, {"tts": tts_ms, "total": tts_ms})

    def _handoff(self, turn: TurnResult) -> str | None:
        for name, out in turn.tool_results:
            if name == "transfer_to_human" and isinstance(out, dict):
                if out.get("action") == "transfer":
                    # Demo: the transfer is logged, not dialled. The staff number is
                    # looked up here (never by the LLM) in a real telephony adapter.
                    self.agent._audit("transfer_simulated", {}, "transfer:logged_only")
                    return "transfer"
                return "callback"
        return None

    def handle_text(self, text: str, stt_ms: float = 0.0) -> VoiceTurn:
        t0 = time.perf_counter()
        if not text.strip():
            reply, turn = NOT_HEARD, None
            agent_ms = 0.0
        else:
            turn = self.agent.respond(text)
            reply = turn.reply
            agent_ms = turn.latency_ms
        handoff = self._handoff(turn) if turn else None
        pcm, rate, tts_ms = self.tts.synthesize(reply)
        total = stt_ms + (time.perf_counter() - t0) * 1000
        return VoiceTurn(text, reply, pcm, rate,
                         {"stt": stt_ms, "agent": agent_ms, "tts": tts_ms, "total": total},
                         ended=bool(turn and turn.ended), handoff=handoff, agent_turn=turn)

    def handle_audio(self, pcm: bytes, sample_rate: int = 16000) -> VoiceTurn:
        text, stt_ms = self.stt.transcribe(pcm, sample_rate)
        return self.handle_text(text, stt_ms)
