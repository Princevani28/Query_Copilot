.PHONY: up down dev infra install test lint fmt clean logs
COMPOSE ?= docker compose

up:            ## Everything in Docker (frontend + backend + Postgres + Redis) - ONE command
	$(COMPOSE) up --build

down:          ## Stop containers (add `-v` manually to also drop data volumes)
	$(COMPOSE) down

install:       ## Local (non-Docker) deps
	python3 -m venv .venv && . .venv/bin/activate && pip install -r backend/requirements-dev.txt honcho
	cd frontend && npm ci

infra:         ## Postgres + Redis + isolated Python runner in Docker
	$(COMPOSE) -f docker-compose.yml -f docker-compose.dev.yml up -d --wait postgres redis python-runner

dev: infra     ## Non-Docker alternative: infra in Docker, backend+frontend via honcho (one process manager)
	@test -d .venv || $(MAKE) install
	. .venv/bin/activate && honcho start

test:
	cd backend && python -m pytest -q

lint:
	cd backend && ruff check . && black --check . && mypy app

fmt:
	cd backend && ruff check . --fix && black .

logs:
	$(COMPOSE) logs -f backend

clean:
	$(COMPOSE) down -v
