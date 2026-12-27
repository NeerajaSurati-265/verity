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
# Eight parts at once, each with its own database. One part: make test-part-1. One file: $(PY) -m pytest tests/test_x.py
TEST_1 = tests/test_deepgram.py tests/test_security.py tests/test_agent.py
TEST_2 = tests/test_tools.py tests/test_classifier.py
TEST_4 = tests/test_reminders.py
TEST_5 = tests/test_compliance.py tests/test_reminder_words.py tests/test_protection.py
TEST_6 = tests/test_hindi.py
TEST_7 = tests/test_manners.py tests/test_domains.py tests/test_gina.py tests/test_model_refusals.py tests/test_backoffice.py
TEST_8 = tests/test_turn_gate.py tests/test_voice.py tests/test_voice_stream.py tests/test_cards.py tests/test_llm.py tests/test_evals.py
TEST_3 = $(filter-out $(foreach n,1 2 4 5 6 7 8,$(TEST_$(n))),$(wildcard tests/test_*.py))
test:
	@$(MAKE) --no-print-directory -j8 --output-sync=target $(foreach n,1 2 3 4 5 6 7 8,test-part-$(n))
test-part-%:
	@POSTGRES_TEST_DB=verity_test_$* PYTHONPATH= $(PY) -m pytest -q -p no:cacheprovider $(TEST_$*)

psql:
	docker compose exec db sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

# Chat with a receptionist: make chat [CHARACTER=gina] [CALLER=+910000197513] [CLASSIFIER=off]
CLASSIFIER ?= on
CHARACTER ?= verity_us
chat:
	PYTHONPATH= $(PY) -m verity.chat --character $(CHARACTER) $(if $(CALLER),--caller $(CALLER)) --classifier $(CLASSIFIER)

# Voice latency of the v2 streaming path (real Gemini calls, free tier): writes docs/v2/latency.md
bench-voice:
	PYTHONPATH= $(PY) -m scripts.bench_voice --keep

# One spoken line per character, to compare by ear: voice-samples/index.html (KINDS=gemini,local,library ONLY=max,gina)
voice-samples:
	PYTHONPATH= $(PY) -m scripts.voice_samples $(if $(KINDS),--kinds $(KINDS)) $(if $(ONLY),--only $(ONLY))

# Red team one character (real API calls; free-tier quota): make redteam CHARACTER=meera [ATTEMPTS=8] [LANG=hi]
redteam:
	$(PY) -m evals.redteam --character $(CHARACTER) --attempts $(or $(ATTEMPTS),8) --lang $(if $(filter hi,$(LANG)),hi,en)

# List red-team candidates; approve with IDS="rt-..." or ALL=1
approve-candidates:
	$(PY) -m evals.approve_candidates $(if $(ALL),--approve-all,) $(if $(IDS),--approve $(IDS),)
