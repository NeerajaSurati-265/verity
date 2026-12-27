"""FastAPI app (localhost only): browser voice demo, staff dashboard, and the
untested Twilio adapter routes.

    uvicorn verity.app:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from verity.agent import Agent
from verity.db import connect_agent, load_dotenv
from verity.llm import default_provider
from verity.session import normalize_phone
from verity.voice.audio import wav_bytes
from verity.byok import install_log_filter

install_log_filter()

STATIC = Path(__file__).resolve().parent / "static"



@asynccontextmanager
async def _lifespan(_app):
    from verity import production
    from verity.voice import debug_audio, debug_log
    load_dotenv()
    production.check_at_start()
    debug_audio.on_startup()
    debug_log.on_startup()
    if os.environ.get("VOICE_WARM_UP", "1") != "0":
        from verity.voice.providers import warm_up
        threading.Thread(target=warm_up, daemon=True, name="warm-up").start()
    yield


app = FastAPI(lifespan=_lifespan, title="Verity (portfolio demo, synthetic data)", docs_url="/developers/api", redoc_url=None,
              description="Fictional businesses, fake data. Not a production API.")
_models_lock = threading.Lock()
_models: dict = {}
_turn_lock = threading.Lock()       # one CPU: run one voice turn at a time


def _clock():
    """Seed clock (default) or real clock (VERITY_CLOCK=real)."""
    load_dotenv()
    if os.environ.get("VERITY_CLOCK", "seed") == "real":
        return lambda: datetime.now(timezone.utc)
    from verity.chat import seed_clock
    return seed_clock()


def voice_models():
    with _models_lock:
        if not _models:
            from verity.voice.stt import WhisperSTT
            from verity.voice.tts import PiperTTS
            _models["stt"] = WhisperSTT()
            _models["tts"] = PiperTTS()
        return _models["stt"], _models["tts"]


def _turn_json(turn) -> dict:
    return {"type": "turn", "transcript": turn.transcript, "reply": turn.reply,
            "audio_wav_b64": base64.b64encode(wav_bytes(turn.audio_pcm, turn.audio_rate)).decode(),
            "timings_ms": {k: round(v) for k, v in turn.timings_ms.items()},
            "ended": turn.ended, "handoff": turn.handoff}


WEB_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"


@app.get("/")
def index():
    """The landing page; without a web build (API-only checkout) the v1 microphone page."""
    return _spa() if (WEB_DIST / "index.html").exists() else RedirectResponse("/voice")


def _spa(frame_ancestors: str = "'self'"):
    """The playground (React, built into web/dist with `npm run build` in web/). Pages may be framed only
    by this site, except /embed/<widget id>, which allows the origins in the character file."""
    f = WEB_DIST / "index.html"
    if not f.exists():
        return HTMLResponse("<p>The playground is not built. Run: cd web && npm install && npm run build</p>", 503)
    return HTMLResponse(f.read_text(), headers={"Content-Security-Policy": f"frame-ancestors {frame_ancestors}"})


def _spa_page():
    return _spa()


for _route in ("/play", "/how-its-built", "/talk/{character_id}"):
    app.add_api_route(_route, _spa_page, methods=["GET"], response_class=HTMLResponse, include_in_schema=False)

if (WEB_DIST / "assets").exists():
    from fastapi.staticfiles import StaticFiles
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")


@app.get("/voice", response_class=HTMLResponse)
def voice_page():
    return (STATIC / "voice.html").read_text()


@app.websocket("/ws/voice")
async def ws_voice(ws: WebSocket):
    """Browser demo. Client sends binary frames (one utterance of 16 kHz mono
    16-bit PCM, push-to-talk) or JSON {"type": "text", "text": ...}."""
    from verity.voice.pipeline import VoicePipeline

    await ws.accept()
    caller = normalize_phone(ws.query_params.get("caller", ""))
    classifier = ws.query_params.get("classifier", "on") != "off"
    stt, tts = await run_in_threadpool(voice_models)
    conn = connect_agent(autocommit=True)
    firm_id = conn.execute("SELECT id FROM firms ORDER BY id LIMIT 1").fetchone()[0]
    agent = Agent(conn, firm_id, caller, default_provider(), _clock(), classifier=classifier)
    pipe = VoicePipeline(agent, stt, tts)
    try:
        greeting = await run_in_threadpool(pipe.greeting)
        await ws.send_json(_turn_json(greeting) | {"call_id": agent.session.call_id})
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break

            def run():
                with _turn_lock:
                    if msg.get("bytes"):
                        return pipe.handle_audio(msg["bytes"], 16000)
                    data = json.loads(msg.get("text") or "{}")
                    if data.get("type") == "hangup":
                        return None
                    return pipe.handle_text(str(data.get("text", ""))[:2000])

            turn = await run_in_threadpool(run)
            if turn is None:
                break
            await ws.send_json(_turn_json(turn))
            if turn.ended:
                break
    except WebSocketDisconnect:
        pass
    finally:
        summary = await run_in_threadpool(agent.close)
        try:
            await ws.send_json({"type": "ended", "summary": summary})
            await ws.close()
        except Exception:
            pass
        conn.close()


@app.middleware("http")
async def _api_rate_limit(request: Request, call_next):
    from verity import protection
    path = request.url.path
    if path.startswith("/api/") or path.startswith("/sample-receiver/"):
        who = protection.visitor({k.lower(): v for k, v in request.headers.items()},
                                 request.client.host if request.client else None)
        if not protection.allow_api(who, path):
            return Response('{"detail":"too many requests, please wait a minute"}', 429,
                            media_type="application/json", headers={"Retry-After": "60"})
    return await call_next(request)


@app.get("/healthz")
def healthz():
    """Liveness + database check for the container and the reverse proxy. No secrets, no counts."""
    from verity import protection
    try:
        with connect_agent(autocommit=True) as c:
            c.execute("SELECT 1")
        db = True
    except Exception:
        db = False
    return Response(json.dumps({"ok": db, "db": db, "demo_enabled": protection.demo_enabled()}),
                    200 if db else 503, media_type="application/json")


@app.post("/api/byok/check")
async def byok_check(request: Request):
    """Checks a visitor's Gemini or Deepgram key with one cheap call. The key is not stored or logged."""
    from verity.byok import validate, validate_deepgram
    try:
        body = await request.json()
        key, check = str(body.get("key", "")), validate_deepgram if body.get("provider") == "deepgram" else validate
    except Exception:
        key, check = "", validate
    return {"ok": await run_in_threadpool(check, key)}


@app.get("/api/speech")
def api_speech():
    """Who turns the caller's audio into text on this server, so the privacy line is always true."""
    from verity.voice.providers import stt_provider
    return {"stt": stt_provider()}


@app.get("/api/characters")
def api_characters():
    """Public facts about each playground character (no prompts, no internals)."""
    from verity.runtime import public_characters
    return public_characters()


def _simulated_time(ch, at: str | None):
    """?at=HH:MM (outbound characters only): the call is placed at that time today, so the permitted hours can be tried."""
    if not at or not ch.outbound:
        return None
    import re
    from zoneinfo import ZoneInfo
    from verity.runtime import clock_for
    m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", at)
    if not m:
        return None
    clock = clock_for(ch)
    now = clock().astimezone(ZoneInfo(ch.business.timezone))
    shift = now.replace(hour=int(m[1]), minute=int(m[2]), second=0, microsecond=0) - now
    return lambda: clock() + shift


@app.websocket("/ws/talk/{character_id}")
async def ws_talk(ws: WebSocket, character_id: str):
    """Streaming voice for any character (the playground). Client -> server: {"type": "speech_start"}, binary
    frames of 16 kHz mono 16-bit PCM while the caller talks, then {"type": "speech_end"} (or "speech_drop" for a
    click); {"type": "playback", "state": "start" | "end"} when it plays sound; a binary frame outside such a pair is one whole utterance; {"type": "text"},
    {"type": "barge_in"} (typed or pressed the button: stop speaking now), {"type": "hangup"}. Server -> client: interim (words so
    far), interrupt (the caller said something real: stop playing; verity/voice/turn_gate.py decides), transcript,
    ack, one "sentence" per spoken sentence (text + WAV audio), then "done" with timings and the
    under-the-hood facts. Every sentence passed the output guard before it was synthesised."""
    from verity import characters
    from verity.runtime import make_agent
    from verity.voice.providers import make_stt, make_tts
    from verity.voice import debug_audio, debug_log
    from verity.voice.listen import Listener
    from verity.voice.streaming import DEFAULT_ACK, StreamingVoice
    from verity.voice.turn_gate import HOLD_S, TurnGate, half_said

    await ws.accept()
    try:
        ch = characters.get(character_id)
    except Exception:
        await ws.close(code=4404)
        return
    from verity import protection
    who = protection.visitor({k.decode().lower(): v.decode() for k, v in ws.scope.get("headers", [])},
                             ws.client.host if ws.client else None)
    provider = default_provider()
    byok_ok, own_key, own_deepgram = False, None, None
    if ws.query_params.get("byok") == "1":
        # The visitor's own key arrives as the first message (never in the URL), before the greeting.
        from verity.byok import validate, validate_deepgram
        from verity.llm import GeminiProvider
        try:
            first = await asyncio.wait_for(ws.receive_json(), timeout=10)
        except Exception:
            first = {}
        key = str(first.get("key", "")) if first.get("type") == "byok" else ""
        byok_ok = bool(key) and await run_in_threadpool(validate, key)
        if byok_ok:
            own_key = key.strip()             # this call only: language model and Gemini speech
            provider = GeminiProvider(api_key=own_key)
        answer = {"type": "byok", "ok": byok_ok}
        dg = str(first.get("deepgram_key") or "") if first.get("type") == "byok" else ""
        if dg:
            answer["deepgram_ok"] = await run_in_threadpool(validate_deepgram, dg)
            own_deepgram = dg.strip() if answer["deepgram_ok"] else None
        del key, first, dg
        await ws.send_json(answer)
    reason = protection.break_reason(byok_ok) or (None if protection.allow_call(who) else "rate_limit")
    if reason:
        await ws.send_json({"type": "break", "reason": reason})
        await ws.close(code=4429 if reason == "rate_limit" else 4503)
        return
    caller = ws.query_params.get("caller") or None
    caller = normalize_phone(caller) if caller else None
    stt = await run_in_threadpool(make_stt, ws.query_params.get("stt"), own_key, own_deepgram, ch.languages, ch.keyterms)
    tts = await run_in_threadpool(make_tts, ch, ws.query_params.get("tts"), own_key)
    del own_key, own_deepgram
    conn = connect_agent(autocommit=True)
    try:
        agent = await run_in_threadpool(make_agent, conn, character_id, caller, provider, _simulated_time(ch, ws.query_params.get("at")), "web")
    except Exception as e:
        from verity.reminders import CallNotPermitted
        conn.close()
        if not isinstance(e, CallNotPermitted):
            raise
        await ws.send_json({"type": "no_call", "reason": e.reason, "local_time": e.local_time})      # Kiran does not dial
        await ws.close(code=1000)
        return
    gate = TurnGate()
    sv = StreamingVoice(agent, stt, tts, ack_text=ch.texts.get("ACK", DEFAULT_ACK))
    loop = asyncio.get_running_loop()
    out: asyncio.Queue = asyncio.Queue()

    trick = ws.query_params.get("trick") == "1"
    heard_audio = bytearray()                    # filled only with VOICE_DEBUG_SAVE_AUDIO=1

    def log(event: str, **facts) -> None:
        debug_log.write(agent.session.call_id, event, **facts)

    def emit(c):
        if c.kind == "transcript":
            log("turn", text=c.text)
            gate.new_reply()
        if c.kind in ("sentence", "ack") and c.text:
            gate.says(c.text)
        if c.kind == "done" and not c.meta.get("greeting"):
            log("turn_done", timings=c.meta.get("timings_ms"), stages=c.meta.get("stages_ms"), stopped=c.meta.get("barged_in"),
                heard_by=(c.meta.get("under_the_hood") or {}).get("heard_by"))
        msg = {"type": c.kind, "text": c.text, "at_ms": round(c.at_ms)} | c.meta
        if trick and c.kind == "done" and c.meta.get("under_the_hood"):
            from verity.runtime import log_trick_attempt
            log_trick_attempt(ch.id, agent, c.meta["under_the_hood"])
        if c.pcm:
            msg["audio_wav_b64"] = base64.b64encode(wav_bytes(c.pcm, c.rate)).decode()
        loop.call_soon_threadsafe(out.put_nowait, msg)
        if msg.get("quota_out"):              # the day's quota ran out during the call
            loop.call_soon_threadsafe(out.put_nowait, {
                "type": "break", "reason": "daily_cap" if getattr(agent.provider, "shared", True) else "own_key_quota"})

    async def sender():
        while True:
            msg = await out.get()
            if msg is None:
                return
            await ws.send_json(msg)

    send_task = asyncio.create_task(sender())
    turn_task: asyncio.Task | None = None
    turns: asyncio.Queue = asyncio.Queue()       # finished caller turns, from the listener's threads

    speaking = False                             # the browser hears the caller right now
    words_at = 0.0                               # when Deepgram last wrote something, or the caller began

    def finished(kind: str, value) -> None:
        loop.call_soon_threadsafe(turns.put_nowait, (kind, value, time.perf_counter()))

    def interim(text: str) -> None:
        loop.call_soon_threadsafe(words_so_far, text)

    def words_so_far(text: str) -> None:
        nonlocal words_at
        words_at = time.perf_counter()
        busy = bool(turn_task and not turn_task.done())
        sure = getattr(text, "confidence", None)
        v = gate.interim(text, sure, busy)
        log("interim", text=text, confidence=sure, decision=v.action, reason=v.reason, talking=gate.playing or None)
        if v.action == "interrupt":
            interrupt("deepgram_interim", text, sure)
        if v.action != "ignore":
            out.put_nowait({"type": "interim", "text": v.text})

    def interrupt(trigger: str, text: str, sure) -> None:
        if gate.playing or (turn_task and not turn_task.done()):
            log("interrupted" if gate.playing else "reply_dropped", trigger=trigger, text=text, confidence=sure, ms_in=gate.ms_in())
            sv.cancel()
            out.put_nowait({"type": "interrupt"})

    def fell_back(reason: str) -> None:
        log("fallback", reason=reason)
        sv.stt_fallback = reason
        if hasattr(stt, "use_fallback"):
            stt.use_fallback()
        loop.call_soon_threadsafe(out.put_nowait, {"type": "engine", "stt": "local"})

    listener = Listener(getattr(stt, "live", None) or stt, lambda t: finished("text", t), lambda pcm: finished("audio", pcm),
                        interim, fell_back)

    async def next_turn(timeout: float | None = None):
        """The next thing the caller really said: (words, how long writing them took, when they stopped, which engine)."""
        while True:
            kind, value, at = await asyncio.wait_for(turns.get(), timeout)
            stt_ms, engine = 0.0, getattr(listener.stt, "name", "?")
            if kind == "audio":
                if not value or not protection.allow_turn(who):
                    if value:
                        out.put_nowait({"type": "slow_down"})
                    continue
                pcm = value
                try:
                    value, stt_ms = await run_in_threadpool(sv.stt.transcribe, pcm, 16000)
                except Exception as e:                   # one lost utterance must not leave the call deaf
                    log("transcribe_failed", error=type(e).__name__)
                    value = ""
                engine = getattr(sv.stt, "last_used", getattr(sv.stt, "name", "?"))
            else:
                pcm = bytes(heard_audio)
            sure = getattr(value, "confidence", None)
            v = gate.final(value, sure)
            log("heard", engine=engine, text=value, confidence=sure, ended_by=getattr(value, "ended_by", None) or "nothing understood",
                decision=v.action, reason=v.reason, talking=gate.playing or None)
            if debug_audio.enabled():
                await run_in_threadpool(lambda: debug_audio.save(pcm, text=value, engine=engine, character=ch.id, confidence=sure))
            if v.action == "ignore":
                out.put_nowait({"type": "interim", "text": ""})
                if not gate.playing and not (turn_task and not turn_task.done()):
                    out.put_nowait({"type": "listening"})
                continue
            if v.wait_s:
                await asyncio.sleep(v.wait_s)
            if kind == "text" and not protection.allow_turn(who):
                out.put_nowait({"type": "slow_down"})
                continue
            interrupt("finished_words", v.text, sure)
            return v.text, stt_ms, at, engine

    async def run_turns():
        nonlocal turn_task
        while True:
            text, stt_ms, at, engine = await next_turn()
            while not gate.hold and half_said(text):         # "my date of birth is" ... wait for the rest and answer once
                try:
                    more, ms, at, engine = await next_turn(HOLD_S)
                except asyncio.TimeoutError:
                    if speaking and (listener.live is None or time.perf_counter() - words_at < 2.0):
                        continue                         # still talking
                    break
                if not more:
                    break
                text, stt_ms = f"{text} {more}", stt_ms + ms
                log("joined", text=text)
            if turn_task and not turn_task.done():
                sv.cancel()
                await turn_task
            turn_task = asyncio.create_task(run_in_threadpool(sv.handle_text, text, emit, at, stt_ms, engine))
    turns_task = asyncio.create_task(run_turns())

    async def time_cap():
        await asyncio.sleep(protection.max_call_seconds())
        out.put_nowait({"type": "break", "reason": "time_limit"})
        await asyncio.sleep(0.2)
        try:
            await ws.close(code=4408)
        except Exception:
            pass
    cap_task = asyncio.create_task(time_cap())
    try:
        threading.Thread(target=getattr(provider, "warm", lambda: None), daemon=True).start()
        await run_in_threadpool(sv.greeting, emit)
        await asyncio.sleep(0)          # let the greeting chunks reach the queue first
        out.put_nowait({"type": "call", "call_id": agent.session.call_id, "character": ch.id,
                        "stt": getattr(stt, "name", "?"), "tts": getattr(tts, "name", "?")})
        await run_in_threadpool(listener.connect)
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if msg.get("bytes") and listener.open:
                await run_in_threadpool(listener.feed, msg["bytes"])
                if debug_audio.enabled():
                    heard_audio.extend(msg["bytes"])
                continue
            if (msg.get("bytes") or '"text"' in (msg.get("text") or "")) and not protection.allow_turn(who):
                out.put_nowait({"type": "slow_down"})
                continue
            if msg.get("bytes"):
                if turn_task and not turn_task.done():
                    sv.cancel()
                    await turn_task
                turn_task = asyncio.create_task(run_in_threadpool(sv.handle_audio, msg["bytes"], 16000, emit))
                continue
            data = json.loads(msg.get("text") or "{}")
            kind = data.get("type")
            if kind == "speech_start":
                heard_audio.clear()
                hold = data.get("hold") is True
                log("speech_start", usual=data.get("usual"), hold=hold or None, talking=gate.playing or None)
                gate.speech_start(hold)
                speaking, words_at = True, time.perf_counter()
                await run_in_threadpool(listener.start, hold)
            elif kind == "speech_end":
                log("speech_end", ended_by="button" if gate.hold else "browser_pause", lost=data.get("lost"), clipped=data.get("clipped"))
                speaking = False
                await run_in_threadpool(listener.end)
            elif kind == "speech_drop":
                gate.speech_drop()
                speaking = False
                await run_in_threadpool(listener.drop)
            elif kind == "playback":
                gate.playback(data.get("state") == "start")
            elif kind == "intro_over":
                gate.intro = False
            elif kind == "mic":
                gate.intro = data.get("intro") is True
                log("mic", **{k: data.get(k) for k in ("rate", "echo", "noise", "gain", "meter", "browser")}, engine=getattr(stt, "name", "?"))
            elif kind == "barge_in":
                log("interrupted", trigger=str(data.get("trigger")), ms_in=data.get("ms_in"), level=data.get("level"))
                sv.cancel()
            elif kind == "hangup":
                break
            elif kind == "byok":
                # The visitor's own Gemini key: checked once, then held by this call's provider only.
                from verity.byok import validate
                from verity.llm import GeminiProvider
                key = str(data.get("key", ""))
                ok = await run_in_threadpool(validate, key)
                if ok:
                    agent.provider = GeminiProvider(api_key=key.strip())
                    if not getattr(stt, "live", None):      # a Deepgram call keeps its connection
                        sv.stt = await run_in_threadpool(make_stt, ws.query_params.get("stt"), key.strip(), None, ch.languages, ch.keyterms)
                    sv.tts = await run_in_threadpool(make_tts, ch, ws.query_params.get("tts"), key.strip())
                del key, data
                out.put_nowait({"type": "byok", "ok": ok})
            elif kind == "text":
                if turn_task and not turn_task.done():
                    sv.cancel()
                    await turn_task
                turn_task = asyncio.create_task(
                    run_in_threadpool(sv.handle_text, str(data.get("text", ""))[:2000], emit))
    except WebSocketDisconnect:
        pass
    finally:
        cap_task.cancel()
        turns_task.cancel()
        await run_in_threadpool(listener.close)
        if turn_task:
            try:
                await turn_task
            except Exception:
                pass
        await run_in_threadpool(agent.close)
        from verity.runtime import store_transcript
        await run_in_threadpool(store_transcript, conn, agent)
        out.put_nowait(None)
        try:
            await send_task
            await ws.close()
        except Exception:
            pass
        conn.close()


# ------------------------------------- Twilio (simulated-stream test only; never run against real Twilio)
@app.post("/twilio/voice")
async def twilio_voice(request: Request):
    """Voice webhook: answer with a media stream. Not tested against real
    Twilio. A real deployment must validate X-Twilio-Signature before
    trusting any field."""
    from verity.voice.twilio_adapter import twiml_connect

    form = await request.form()
    host = request.headers.get("host", "localhost")
    return Response(twiml_connect(f"wss://{host}/ws/twilio", str(form.get("From", ""))),
                    media_type="application/xml")


@app.websocket("/ws/twilio")
async def ws_twilio(ws: WebSocket):
    """Twilio Media Streams. Protocol-tested locally with a simulated stream;
    not tested against real Twilio. See verity/voice/twilio_adapter.py."""
    from verity.voice.pipeline import VoicePipeline
    from verity.voice.twilio_adapter import (Endpointer, media_message, pcm_to_twilio_payloads,
                                             twilio_payload_to_pcm16k)

    await ws.accept()
    stt, tts = await run_in_threadpool(voice_models)
    conn = connect_agent(autocommit=True)
    firm_id = conn.execute("SELECT id FROM firms ORDER BY id LIMIT 1").fetchone()[0]
    pipe, stream_sid, ep = None, None, Endpointer()
    try:
        while True:
            data = json.loads(await ws.receive_text())
            event = data.get("event")
            if event == "start":
                stream_sid = data["start"]["streamSid"]
                caller = data["start"].get("customParameters", {}).get("caller", "")
                agent = Agent(conn, firm_id, caller, default_provider(), _clock())
                pipe = VoicePipeline(agent, stt, tts)
                turn = await run_in_threadpool(pipe.greeting)
            elif event == "media" and pipe is not None:
                utt = ep.push(twilio_payload_to_pcm16k(data["media"]["payload"]))
                if utt is None:
                    continue
                turn = await run_in_threadpool(pipe.handle_audio, utt, 16000)
            elif event == "stop":
                break
            else:
                continue
            for payload in pcm_to_twilio_payloads(turn.audio_pcm, turn.audio_rate):
                await ws.send_text(media_message(stream_sid, payload))
            if turn.ended:
                break
    except WebSocketDisconnect:
        pass
    finally:
        if pipe is not None:
            await run_in_threadpool(pipe.agent.close)
        conn.close()
        # Close our side after Twilio's "stop" (or a hang-up by the agent);
        # without this the stream stayed open (found by the simulated-stream test).
        try:
            await ws.close()
        except Exception:
            pass


def _mount_dashboard() -> None:
    try:
        from verity.dashboard import router
    except ImportError:
        return
    app.include_router(router)


_mount_dashboard()

from verity.backoffice_routes import router as _backoffice_router  # noqa: E402

app.include_router(_backoffice_router)
for _route in ("/backoffice", "/backoffice/{slug}", "/developers", "/try-me", "/dashboard/glow",
               "/dashboard/cornerslice", "/dashboard/kensington", "/dashboard/fixit"):
    app.add_api_route(_route, _spa_page, methods=["GET"], response_class=HTMLResponse, include_in_schema=False)

from verity.developers_routes import router as _dev_router  # noqa: E402

app.include_router(_dev_router)
