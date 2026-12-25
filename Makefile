PY ?= .venv/bin/python
.DEFAULT_GOAL := up

# .env with random secrets (only if there is none)
env:
	python3 -m scripts.make_env

# Refresh web/src/data/numbers.json and the README table from the latest results
numbers:
	PYTHONPATH= $(PY) -m scripts.build_numbers

.PHONY: env numbers up down db-reset seed test psql chat bench-voice voice-samples redteam approve-candidates

up:
	docker compose up -d --wait

down:
	docker compose down

db-reset:
	$(PY) -m scripts.db_reset

seed:
	$(PY) -m verity.seed

# PYTHONPATH is cleared so system site-packages (e.g. ROS pytest plugins) do not leak in.
test:
	PYTHONPATH= $(PY) -m pytest -q

psql:
	docker compose exec db sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

# Chat with a receptionist: make chat [CHARACTER=gina] [CALLER=+910000197513] [CLASSIFIER=off]
CLASSIFIER ?= on
CHARACTER ?= verity_us
chat:
	PYTHONPATH= $(PY) -m verity.chat --character $(CHARACTER) $(if $(CALLER),--caller $(CALLER)) --classifier $(CLASSIFIER)

# Voice latency of the v2 streaming path (real Gemini calls, free tier): writes docs/v2/latency.md
bench-voice:
	PYTHONPATH= $(PY) -m scripts.bench_voice

# One spoken line per character, to compare by ear: voice-samples/index.html (KINDS=gemini,local,library ONLY=max,gina)
voice-samples:
	PYTHONPATH= $(PY) -m scripts.voice_samples $(if $(KINDS),--kinds $(KINDS)) $(if $(ONLY),--only $(ONLY))

# Red team one character (real API calls; free-tier quota): make redteam CHARACTER=meera [ATTEMPTS=8]
redteam:
	$(PY) -m evals.redteam --character $(CHARACTER) --attempts $(or $(ATTEMPTS),8)

# List red-team candidates; approve with IDS="rt-..." or ALL=1
approve-candidates:
	$(PY) -m evals.approve_candidates $(if $(ALL),--approve-all,) $(if $(IDS),--approve $(IDS),)
