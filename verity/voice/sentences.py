"""Incremental sentence splitting for streamed replies (each sentence is guarded, then spoken)."""

from __future__ import annotations

import re

# A sentence ends at . ! ? followed by space, unless the dot is part of an abbreviation,
# a decimal number or a reference code. "a.m." / "p.m." / "Dr." / "Mr." / "No." do not end sentences.
_ABBR = re.compile(r"(?:\b(?:dr|mr|mrs|ms|st|no|vs|approx|incl)|\b[ap]\.m|\b[a-z]|डॉ|श्री)\.$", re.I)
_END = re.compile(r"[.!?।]+[\"')\]]*\s+")


class SentenceSplitter:
    def __init__(self, min_chars: int = 12):
        self.buf = ""
        self.min_chars = min_chars

    def feed(self, delta: str) -> list[str]:
        self.buf += delta
        out = []
        start = 0
        for m in _END.finditer(self.buf):
            cand = self.buf[start:m.end()].strip()
            head = self.buf[start:m.start() + 1].rstrip("!?") if self.buf[m.start()] == "." else ""
            if head and _ABBR.search(self.buf[max(start, m.start() - 6):m.start() + 1]):
                continue
            if len(cand) < self.min_chars:
                continue
            out.append(cand)
            start = m.end()
        self.buf = self.buf[start:]
        return out

    def flush(self) -> list[str]:
        rest, self.buf = self.buf.strip(), ""
        return [rest] if rest else []


def split_all(text: str) -> list[str]:
    s = SentenceSplitter()
    return s.feed(text + " ") + s.flush()
