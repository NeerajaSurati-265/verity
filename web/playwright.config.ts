import { defineConfig } from "@playwright/test";

// Runs against the real FastAPI app with the fake LLM and local Piper voice (no API calls).
// It makes and seeds its own database (verity_e2e), so the dev data is never written.
// All tests come from one address, so the per-visitor limits are raised here (tests/test_protection.py tests them). Needs `npm run build` done.
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  workers: 3,                         // six browsers and the voice models together filled a 16 GB laptop
  expect: { timeout: 15_000 },        // the first calls arrive while the server is still loading its voices
  use: { baseURL: "http://127.0.0.1:8765", viewport: { width: 1360, height: 900 } },
  webServer: {
    command: "cd .. && export POSTGRES_DB=verity_e2e DEMO_TURNS_PER_MINUTE=500 DEMO_CALLS_PER_HOUR=500 API_REQUESTS_PER_MINUTE=2000 DEMO_CALLERS_FILE=.cache/e2e_callers.json VERITY_CLOCK=seed FAKE_LLM_SCRIPT=web/e2e/fake_script.json LLM_PROVIDER=fake VOICE_TTS=local VOICE_STT=local PYTHONPATH= && .venv/bin/python -m scripts.e2e_db && .venv/bin/uvicorn verity.app:app --host 127.0.0.1 --port 8765",
    url: "http://127.0.0.1:8765/api/characters",
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
