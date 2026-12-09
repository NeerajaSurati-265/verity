PY ?= .venv/bin/python

.PHONY: up down db-reset seed test psql chat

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

# Chat with the text agent: make chat CALLER=+19735550126 [CLASSIFIER=off]
CLASSIFIER ?= on
chat:
	PYTHONPATH= $(PY) -m verity.chat --caller $(CALLER) --classifier $(CLASSIFIER)
