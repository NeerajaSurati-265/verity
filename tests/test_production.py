"""The public server's settings: demo key, defaults, no audio saving, and a refusal to start when unsafe."""

import pytest

from verity import production
from verity.llm import GeminiProvider
from verity.voice import debug_audio, debug_log, providers


@pytest.fixture
def env(monkeypatch):
    for k in ("APP_ENV", "GEMINI_API_KEY", "GEMINI_API_KEY_DEMO", "VOICE_STT", "DEEPGRAM_API_KEY", "GEMINI_DAILY_CAP", "GEMINI_STT_DAILY_CAP",
              "GEMINI_TTS_DAILY_CAP", "DEEPGRAM_DAILY_SECONDS_CAP", "DEMO_MAX_CALL_SECONDS", "DEMO_CALLS_PER_HOUR",
              "DEMO_TURNS_PER_MINUTE", "USAGE_DISABLED", "VOICE_DEBUG_SAVE_AUDIO"):
        monkeypatch.setenv(k, "")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    for k in ("SSN_PEPPER", "WEBHOOK_SECRET", "POSTGRES_PASSWORD"):
        monkeypatch.setenv(k, "x" * 32)
    return monkeypatch


def test_the_demo_key_is_used_in_production_only(env):
    env.setenv("GEMINI_API_KEY", "dev-key")
    env.setenv("GEMINI_API_KEY_DEMO", "demo-key")
    assert production.gemini_key() == "dev-key" == GeminiProvider()._key
    env.setenv("APP_ENV", "production")
    assert production.gemini_key() == "demo-key" == GeminiProvider()._key
    assert GeminiProvider(api_key="visitor")._key == "visitor"
    env.setenv("GEMINI_API_KEY_DEMO", "")
    assert production.gemini_key() == "dev-key"


def test_deepgram_listens_wherever_it_has_a_key(env):
    env.setenv("DEEPGRAM_API_KEY", "k")
    assert providers.stt_provider() == "deepgram"
    env.setenv("APP_ENV", "production")
    assert providers.stt_provider() == "deepgram"
    env.setenv("DEEPGRAM_API_KEY", "")
    assert providers.stt_provider() == "local"


def test_audio_is_never_saved_in_production(env, tmp_path):
    env.setattr(debug_audio, "DIR", tmp_path / "audio")
    env.setenv("VOICE_DEBUG_SAVE_AUDIO", "1")
    debug_audio.save(b"\0\0" * 100)
    assert len(list(debug_audio.DIR.glob("*.wav"))) == 1
    env.setenv("APP_ENV", "production")
    debug_audio.save(b"\0\0" * 100)
    assert len(list(debug_audio.DIR.glob("*.wav"))) == 1
    debug_audio.on_startup()
    assert not debug_audio.DIR.exists()


@pytest.mark.parametrize("name,value,word", [
    ("WEBHOOK_SECRET", "", "WEBHOOK_SECRET"), ("SSN_PEPPER", "short", "SSN_PEPPER"), ("POSTGRES_PASSWORD", "change-me", "POSTGRES_PASSWORD"),
    ("GEMINI_DAILY_CAP", "0", "gemini"), ("DEEPGRAM_DAILY_SECONDS_CAP", "0", "deepgram"), ("DEMO_MAX_CALL_SECONDS", "999999", "SECONDS"),
    ("DEMO_CALLS_PER_HOUR", "-1", "per-visitor"), ("LLM_PROVIDER", "fake", "fake")])
def test_unsafe_settings_stop_the_start(env, name, value, word):
    env.setenv("APP_ENV", "production")
    production.check_at_start()                      # the defaults are safe
    env.setenv(name, value)
    with pytest.raises(SystemExit) as e:
        production.check_at_start()
    assert word in str(e.value) and "x" * 32 not in str(e.value)
    env.setenv("APP_ENV", "")
    production.check_at_start()                      # development is left alone


def test_the_debug_log_is_off_by_default_impossible_in_production_and_hides_digits(env, tmp_path):
    env.setattr(debug_log, "FILE", tmp_path / "voice.jsonl")
    env.setenv("VOICE_DEBUG_LOG", "")
    debug_log.write("call_abcdef", "heard", text="hello")
    assert not debug_log.FILE.exists()
    env.setenv("VOICE_DEBUG_LOG", "1")
    debug_log.write("call_abcdef", "heard", text="my last four are 7 5 4 3, born three eight nineteen eighty eight")
    line = debug_log.FILE.read_text()
    assert "my last four are" in line and "7 5" not in line and "eighty" not in line
    env.setenv("APP_ENV", "production")
    assert not debug_log.enabled()
    debug_log.on_startup()
    assert not debug_log.FILE.exists()
