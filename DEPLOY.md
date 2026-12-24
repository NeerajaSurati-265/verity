# Deploying the Verity playground (research only: nothing is deployed)

Fictional businesses, fake data. This page compares free places the demo could run. Nothing was signed up for,
no card was added and no deploy was made. Prices and limits change often: **check each provider's own page
before relying on a number**. Research date: 21 Dec 2026.

## What the app needs
- One container (`Dockerfile`): FastAPI + the built web site. It needs **long-lived WebSockets** (a call
  lasts up to 5 minutes, `DEMO_MAX_CALL_SECONDS`).
- Postgres 16.
- Memory: with the local speech models (faster-whisper `base.en` + Piper) plan on **about 1.5 to 2 GB**. On a
  512 MB instance, set `VOICE_STT=gemini VOICE_TTS=gemini` so speech also uses the Gemini key and its
  free-tier quota (`GEMINI_DAILY_CAP` keeps the demo inside it; visitors can bring their own key).
- Secrets only as environment variables: `SSN_PEPPER`, `GEMINI_API_KEY`, `WEBHOOK_SECRET`, `POSTGRES_*`.

## Options

| | Oracle Cloud Always Free VM | Render free web service | Google Cloud Run |
|---|---|---|---|
| Fit | Best: runs `compose.prod.yml` as is (app, worker, Postgres, Caddy) | Demo only, with Gemini speech | Good with an outside Postgres |
| Free compute | Ampere A1: 2 OCPUs and 12 GB in total across A1 instances (per current docs) | 750 instance hours per workspace per month; 512 MB RAM | Monthly free allowance of vCPU-seconds, GiB-seconds and 2 million requests (request-based billing) |
| Sleeps when idle? | No, but idle VMs can be reclaimed (low CPU, network and memory over 7 days) | Yes, after 15 minutes without traffic; about 1 minute to wake | Scales to zero; a cold start before the first call |
| WebSockets | Yes (Caddy proxies them) | Yes | Yes, bounded by the request timeout (check the current maximum) |
| Database | Postgres container on the VM (included in the compose file) | Needs a database; check Render's current free Postgres terms | Needs one (Cloud SQL is not free; or a free Postgres host) |
| Card needed? | **Yes**, for identity verification (a temporary hold, no charge per Oracle's FAQ) | No, per Render | **Yes**, a billing account |
| Watch out for | Free A1 capacity can be hard to get in some regions; home region only | Local files are lost on spin-down (the demo-callers file is rebuilt at start) | Pay-as-you-go beyond the free allowance: set a budget alert |

Also checked: **Fly.io** now asks for a card for ongoing use (a small monthly allowance after adding one).
**Koyeb**'s free instance is 512 MB and reports disagree on whether a card is needed. Neither was preferred
over the three above.

## Recommended path
1. **Oracle Always Free VM** if a card for verification is acceptable: install Docker, copy the repo and
   `.env`, point a domain at the VM, then `DOMAIN=demo.example.com docker compose -f compose.prod.yml up -d --build`.
   Caddy gets the HTTPS certificate. Open ports 80 and 443 in the VM's security list.
2. **Render** if no card: create a Docker web service from the repo, set the env vars plus
   `VOICE_STT=gemini VOICE_TTS=gemini`, give it a Postgres URL (`POSTGRES_HOST` and friends), and accept the
   15-minute sleep. Run the outbox worker only if webhooks matter (the staff screens work without it).

## Before you make it public
- `DEMO_ENABLED=1`, `GEMINI_DAILY_CAP` set below the free limit, `TRUST_PROXY=1` only behind your own proxy.
- A long random `SSN_PEPPER` and `WEBHOOK_SECRET`; never commit `.env`.
- `/healthz` for the platform's health check; a daily `python -m verity.runtime purge` (7-day transcripts).
- The free Gemini tier may use prompts to improve Google's products. Fine for this fake data; not for real
  customers (see `docs/self-host.md`).

## Sources
- Render FAQ (spin-down, wake time): https://render.com/docs/faq
- Render: platforms with a free tier (512 MB, 750 hours): https://render.com/articles/platforms-with-a-real-free-tier-for-developers-in-2026
- Render: do apps sleep: https://render.com/articles/do-render-apps-sleep-or-have-cold-starts
- Oracle Always Free resources: https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm
- Oracle Free Tier: https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm
- Oracle Free Tier FAQ (card verification): https://www.oracle.com/cloud/free/faq/
- Cloud Run pricing: https://cloud.google.com/run/pricing
- Google Cloud free features: https://docs.cloud.google.com/free/docs/free-cloud-features
- Overviews used only as pointers (not as the source of a number): https://snapdeploy.dev/state-of-free-hosting,
  https://www.srvrlss.io/provider/koyeb/
