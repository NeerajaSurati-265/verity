import { defineConfig } from "@playwright/test";

// Runs against the real FastAPI app with the fake LLM and local Piper voice (no API calls).
// Needs the dev database seeded (python -m verity.seed --reset) and `npm run build` done.
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  use: { baseURL: "http://127.0.0.1:8765", viewport: { width: 1360, height: 900 } },
  webServer: {
    command: "cd .. && LLM_PROVIDER=fake VOICE_TTS=local VOICE_STT=local PYTHONPATH= .venv/bin/uvicorn verity.app:app --host 127.0.0.1 --port 8765",
    url: "http://127.0.0.1:8765/api/characters",
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
