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

# Chat with a receptionist: make chat [CHARACTER=gina] [CALLER=+910000197513] [CLASSIFIER=off]
CLASSIFIER ?= on
CHARACTER ?= verity_us
chat:
	PYTHONPATH= $(PY) -m verity.chat --character $(CHARACTER) $(if $(CALLER),--caller $(CALLER)) --classifier $(CLASSIFIER)
