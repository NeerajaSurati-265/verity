"""Small audio helpers: WAV encode/decode, resampling, G.711 mu-law."""

from __future__ import annotations

import io
import wave

import numpy as np


def pcm16_to_float(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0


def float_to_pcm16(x: np.ndarray) -> bytes:
    return (np.clip(x, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()


def resample(x: np.ndarray, src: int, dst: int) -> np.ndarray:
    """Linear-interpolation resampler. Going down, a low-pass filter runs first: without it, sound above the new
    rate's limit folds back into the speech range as noise."""
    if src == dst or len(x) == 0:
        return x.astype(np.float32)
    if dst < src and len(x) > 1:
        t = np.arange(-32, 33)
        fc = 0.45 * dst / src
        h = 2 * fc * np.sinc(2 * fc * t) * np.hamming(len(t))
        x = np.convolve(x, h / h.sum(), mode="full")[32:-32]
    n = int(round(len(x) * dst / src))
    t = np.linspace(0, len(x) - 1, n)
    return np.interp(t, np.arange(len(x)), x).astype(np.float32)


def wav_bytes(pcm: bytes, sample_rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm)
    return buf.getvalue()


def read_wav(data: bytes) -> tuple[bytes, int]:
    """Mono 16-bit PCM and sample rate from WAV bytes (stereo is down-mixed)."""
    with wave.open(io.BytesIO(data), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("only 16-bit WAV is supported")
        frames = w.readframes(w.getnframes())
        rate, ch = w.getframerate(), w.getnchannels()
    if ch > 1:
        x = np.frombuffer(frames, dtype="<i2").reshape(-1, ch).mean(axis=1).astype("<i2")
        frames = x.tobytes()
    return frames, rate


# ---------------------------------------------------------------- G.711 mu-law
_BIAS = 0x84


def _encode_table() -> np.ndarray:
    """Sun/ITU G.711 reference encoder (as in CPython's audioop): 16-bit
    samples are first shifted to 14 bits, then segment-encoded."""
    seg_end = (0x3F, 0x7F, 0xFF, 0x1FF, 0x3FF, 0x7FF, 0xFFF, 0x1FFF)
    table = np.zeros(65536, dtype=np.uint8)
    for i in range(65536):
        v = (i - 32768) >> 2
        if v < 0:
            v, mask = -v, 0x7F
        else:
            mask = 0xFF
        v = min(v, 8159) + (_BIAS >> 2)
        seg = next((k for k, end in enumerate(seg_end) if v <= end), 8)
        if seg >= 8:
            table[i] = 0x7F ^ mask
        else:
            table[i] = ((seg << 4) | ((v >> (seg + 1)) & 0x0F)) ^ mask
    return table


def _decode_table() -> np.ndarray:
    table = np.zeros(256, dtype=np.int16)
    for b in range(256):
        u = ~b & 0xFF
        sign, exp, mant = u & 0x80, (u >> 4) & 0x07, u & 0x0F
        s = ((mant << 3) + _BIAS) << exp
        s -= _BIAS
        table[b] = -s if sign else s
    return table


_ENC = _encode_table()
_DEC = _decode_table()


def ulaw_encode(pcm: bytes) -> bytes:
    x = np.frombuffer(pcm, dtype="<i2").astype(np.int32) + 32768
    return _ENC[x].tobytes()


def ulaw_decode(data: bytes) -> bytes:
    return _DEC[np.frombuffer(data, dtype=np.uint8)].astype("<i2").tobytes()
