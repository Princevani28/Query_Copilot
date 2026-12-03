# backend/

**Feature:** FastAPI service that turns text/voice requests into validated SQL or Python code using a LangGraph multi-agent pipeline.

## Contents
| Path | Purpose |
|---|---|
| `app/` | Application code (see `app/README.md`) |
| `tests/` | Unit, graph, API and red-team tests (see `tests/README.md`) |
| `Dockerfile` | Production image (python:3.11-slim, non-root, healthcheck on `/ready`) |
| `requirements.txt` | Pinned runtime deps |
| `requirements-dev.txt` | + pytest, ruff, black, mypy, fakeredis |
| `requirements-ml.txt` | Optional torch/transformers for the injection classifier |
| `pyproject.toml` | ruff, black, mypy, pytest config |

## Dockerfile
```bash
docker build -t qc-backend backend
docker build --build-arg INSTALL_ML=true -t qc-backend-ml backend   # with HF classifier deps
```
Model cache lives in `/models` (`HF_HOME`); mount a volume there so Whisper downloads survive restarts.
The container needs Postgres and Redis; run the full stack with `docker compose up --build` from the repo root.

## Run locally
```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp ../.env.example .env && uvicorn app.main:app --reload
pytest -q && ruff check . && black --check . && mypy app
```
