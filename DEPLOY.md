# Deploying the Verity playground (research only: nothing is deployed)

Fictional businesses, fake data. This page compares free places the demo could run. Nothing was signed up for,
no card was added and no deploy was made. Prices and limits change often: **check each provider's own page
before relying on a number**. Facts rechecked on the providers' own pages: 24 Dec 2026.

## What the app needs
- One container (`Dockerfile`): FastAPI + the built web site. It needs **long-lived WebSockets** (a call
  lasts up to 5 minutes, `DEMO_MAX_CALL_SECONDS`).
- Postgres 16.
- Memory: with the local speech models (faster-whisper `small.en` + Piper; `WHISPER_MODEL=base.en` needs less) plan on **about 1.5 to 2 GB**. On a
  512 MB instance, set `VOICE_TTS=gemini`; Google's free speech quota is about 15 replies a day, so expect typed replies after that.
- Secrets only as environment variables: `SSN_PEPPER`, `WEBHOOK_SECRET`, `POSTGRES_*`, `GEMINI_API_KEY_DEMO`, `DEEPGRAM_API_KEY`.

## What production mode does
`compose.prod.yml` sets `APP_ENV=production`. Then the server (`verity/production.py`):
- uses `GEMINI_API_KEY_DEMO` when it is set, else `GEMINI_API_KEY`. Google counts quota per project, so create the demo key in a
  **second** Google project; two keys from one project share one quota;
- listens with Deepgram, and with Whisper on the server when there is no key, at the daily cap (3600 seconds) or on any error;
- keeps the daily caps under the free limits (400 model replies, 10 Gemini speech replies), ends a conversation after 5 minutes, allows each
  visitor 12 conversations an hour and 20 turns a minute, and deletes transcripts after 7 days;
- never saves callers' audio, whatever `VOICE_DEBUG_SAVE_AUDIO` says;
- does not start if a secret is missing or a limit is switched off. Check first with `python -m verity.production` (it prints no secrets).

## Options

| | Oracle Cloud Always Free VM | Render free web service | Google Cloud Run |
|---|---|---|---|
| Fit | Best: runs `compose.prod.yml` as is | Short demo only, with Gemini speech | Possible, with an outside Postgres |
| Free compute | Arm (Ampere A1): 2 OCPUs and 12 GB memory in total. Also two AMD micro VMs with 1 GB each, too small for the speech models | 0.1 CPU, 512 MB memory, 750 hours a month per workspace | A monthly free allowance; pay as you go after it |
| Sleeps when idle? | No, but Oracle may reclaim an idle VM: over 7 days, CPU (95th percentile), network and memory all under 20% | Yes, after 15 minutes without traffic; about a minute to wake | Scales to zero, so the first call waits for a cold start |
| WebSockets | Yes, through Caddy | Yes; messages on an open connection count as traffic | Yes, up to the request timeout: 5 minutes by default, 60 at most. An open connection keeps the instance active (billed time) |
| Database | Postgres container on the VM | Free Postgres is 1 GB and **expires after 30 days** | None free; needs an outside Postgres |
| Card needed? | **Yes**, for identity checks. Oracle describes a temporary hold, not a charge; no prepaid or virtual cards | Not stated on the free-tier page | **Yes**, a billing account |
| Watch out for | Free Arm capacity is sometimes sold out in a region; free VMs must be in your home region, which you pick at sign-up | 0.1 CPU is too slow for local speech | Set a budget alert |

Also checked on 21 Dec 2026: **Fly.io** asks for a card for ongoing use, and **Koyeb**'s free instance is 512 MB.

**Pick:** the Oracle VM. It is the only one of the three that runs the whole stack for free without sleeping, and the
local speech models keep most of the Gemini quota for the conversation.

## Tested locally (24 Dec 2026)
`compose.prod.yml` was built and run on this laptop on spare ports with the fake model, then removed: HTTPS page, `/healthz`,
a full WebSocket conversation with audio, webhook worker, daily transcript purge, data kept after the app container was
recreated, and rate limits that a faked `X-Forwarded-For` header could not get around. The whole stack used about
540 MB of memory after one typed call (Whisper loads on the first spoken one); the image is 2.5 GB. **Not tested:** a real Arm
VM or a real domain certificate. Every Python package has an Arm build for 3.12 (checked with a dry-run install).

## Steps for the Oracle VM
1. **Account** (needs a card): sign up at oracle.com/cloud/free. Choose the home region carefully; it cannot be changed later.
   Mumbai or Hyderabad is closest for visitors in India.
2. **VM**: Compute > Instances > Create. Image **Ubuntu 24.04** (the aarch64 build), shape **VM.Standard.A1.Flex** with
   2 OCPUs and 12 GB, a public IPv4 address, your SSH key. Leave the boot volume at 50 GB (200 GB in total is free).
   If it says "out of capacity", try another availability domain or try again later.
3. **Open the web ports in the cloud**: Networking > Virtual Cloud Networks > your VCN > public subnet > Default Security List >
   Add Ingress Rules. Source `0.0.0.0/0`, TCP, destination ports `80,443`, stateless **off**. Never open 5432.
4. **Open them on the VM too** (Oracle's Ubuntu image blocks them in iptables):
   ```bash
   ssh ubuntu@VM_IP
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp -m multiport --dports 80,443 -j ACCEPT
   sudo netfilter-persistent save
   ```
5. **Docker** (supports arm64 on Ubuntu 24.04):
   ```bash
   curl -fsSL https://get.docker.com -o get-docker.sh && sudo sh get-docker.sh
   sudo usermod -aG docker ubuntu && exit      # log in again
   ```
6. **A name for HTTPS.** Browsers only allow the microphone over HTTPS, and a real certificate needs a public name. Caddy gets and renews
   the certificate by itself once the name points at the VM and ports 80 and 443 are open. Pick one:
   - **Your own domain:** add an `A` record, for example `demo.yourdomain.com`, with the value VM_IP.
   - **No domain, recommended: DuckDNS (free).** Sign in at https://www.duckdns.org, type a name under "domains", press **add domain**,
     put VM_IP in "current ip" and press **update ip**. Your name is `your-name.duckdns.org`.
   - **No sign-up at all: sslip.io (free).** Any name with your IP in it already points at your VM: for 203.0.113.7 use
     `203-0-113-7.sslip.io`. Everyone who uses sslip.io shares one weekly certificate limit at Let's Encrypt, so it can fail on a busy week;
     Caddy then tries ZeroSSL by itself. DuckDNS names each have their own limit.

   Check it before you go on: `getent hosts your-name.duckdns.org` must print VM_IP.
7. **Code and secrets**:
   ```bash
   git clone YOUR_REPO_URL verity && cd verity && git checkout v2
   cp .env.example .env && nano .env
   ```
   Set `POSTGRES_PASSWORD`, `SSN_PEPPER` and `WEBHOOK_SECRET` to three different `openssl rand -hex 32` values, `GEMINI_API_KEY_DEMO`
   and `DEEPGRAM_API_KEY`. Leave `VOICE_STT` empty, and the daily caps as they are unless AI Studio shows a different limit for your project.
8. **Start** (the first build takes a while):
   ```bash
   echo "DOMAIN=your-name.duckdns.org" >> .env
   docker compose -f compose.prod.yml up -d --build
   curl https://your-name.duckdns.org/healthz      # {"ok": true, "db": true, "demo_enabled": true}
   docker compose -f compose.prod.yml exec app python -m verity.production      # "Ready: caps, limits and secrets are set."
   docker compose -f compose.prod.yml logs caddy | grep "certificate obtained"
   ```
   If the certificate does not come: port 80 is closed (steps 3 and 4) or the name does not point at the VM (step 6).
9. **Try it**: take the tour, place an order with the microphone (the browser must show a padlock), then check `/backoffice/cornerslice`.
   "Under the hood" should say "Heard by Deepgram".
10. **Later**: update with `git pull && docker compose -f compose.prod.yml up -d --build`. To switch the demo off, set
    `DEMO_ENABLED=0` in `.env` and run `docker compose -f compose.prod.yml up -d`; visitors see "taking a break".

**Without a card (Render):** create a Docker web service from the repo and a free Postgres, set the same variables plus
`APP_ENV=production` and `VOICE_TTS=gemini`, and set the health check path to `/healthz`. Expect slow wake-ups, and the database to expire after 30 days.

## Before you make it public
- The back office and dashboards have **no login**. They hold fake data only, but any visitor can move an order's status.
- Gemini limits are per project and per model and reset at midnight Pacific (12:30 or 13:30 in India). The caps in `.env` count the
  language model and Gemini speech to text separately, although by default they use the same model: keep the two together under its limit.
- `TRUST_PROXY=1` (already set in the compose file) is only safe behind your own proxy.
- The free Gemini tier may use prompts to improve Google's products. Fine for this fake data, not for real
  customers (see `docs/self-host.md`).
- Fill in the placeholders at the bottom of `web/src/pages/HowItsBuilt.tsx`.

## Sources
- Oracle Always Free resources: https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm
- Oracle Free Tier FAQ (card check): https://www.oracle.com/cloud/free/faq/
- Oracle, opening ports on Ubuntu: https://docs.oracle.com/en-us/iaas/Content/developer/apache-on-ubuntu/01oci-ubuntu-apache-summary.htm
- Docker on Ubuntu: https://docs.docker.com/engine/install/ubuntu/
- Render free tier: https://render.com/docs/free
- Cloud Run WebSockets: https://docs.cloud.google.com/run/docs/triggering/websockets
- Cloud Run pricing: https://cloud.google.com/run/pricing
- Gemini rate limits: https://aistudio.google.com/docs/rate-limits
- DuckDNS: https://www.duckdns.org/faqs.jsp
- sslip.io: https://sslip.io
- Let's Encrypt limits (per registered domain): https://letsencrypt.org/docs/rate-limits/ and the list that gives DuckDNS names their own: https://publicsuffix.org
- Caddy automatic HTTPS: https://caddyserver.com/docs/automatic-https
