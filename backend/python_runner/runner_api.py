"""Private controller that launches a fresh network-disabled container per Python run."""

from __future__ import annotations

import asyncio
import base64
import hmac
import json
import logging
import os
import time
from typing import Any

import docker
from docker.errors import DockerException
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
logger = logging.getLogger(__name__)
_slots = asyncio.Semaphore(2)
_MAX_PAYLOAD_BYTES = 500_000
_MAX_SOURCE_CHARS = 20_000
_MAX_SECONDS = min(20.0, max(1.0, float(os.environ.get("PYTHON_EXECUTION_TIMEOUT_S", "8"))))
_MAX_OUTPUT_CHARS = 32_000
_PAYLOAD_ENV_PREFIX = "QC_EXEC_PAYLOAD_"
_PAYLOAD_ENV_CHUNK_CHARS = 60_000


class Dataset(BaseModel):
    columns: list[str]
    rows: list[dict[str, Any]]


class ExecutionRequest(BaseModel):
    code: str = Field(min_length=1, max_length=_MAX_SOURCE_CHARS)
    datasets: dict[str, Dataset] = Field(default_factory=dict)


@app.get("/health")
async def health() -> dict[str, str]:
    client = None
    try:
        client = docker.from_env(timeout=2)
        client.ping()
        return {"status": "ok"}
    except DockerException as exc:
        raise HTTPException(status_code=503, detail="Docker is unavailable.") from exc
    finally:
        if client is not None:
            client.close()


def _payload_environment(payload: bytes) -> list[str]:
    encoded = base64.b64encode(payload).decode("ascii")
    return [
        f"{_PAYLOAD_ENV_PREFIX}{index}={encoded[offset : offset + _PAYLOAD_ENV_CHUNK_CHARS]}"
        for index, offset in enumerate(range(0, len(encoded), _PAYLOAD_ENV_CHUNK_CHARS))
    ]


def _read_result(container: Any) -> dict[str, Any] | None:
    output = container.logs(stdout=True, stderr=False)
    if not output:
        return None
    result = json.loads(output)
    return result if isinstance(result, dict) else None


def _run_isolated(payload: dict[str, Any]) -> dict[str, Any]:
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(encoded) > _MAX_PAYLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Python execution payload is too large.")

    client = None
    container = None
    started = time.monotonic()
    timed_out = False
    result = None
    try:
        client = docker.from_env(timeout=3)
        container = client.containers.create(
            image=os.environ.get("RUNNER_IMAGE", "querycopilot-python-runner:latest"),
            command=["python", "/runner/sandbox_exec.py"],
            environment=_payload_environment(encoded),
            network_mode="none",
            read_only=True,
            tmpfs={"/tmp": "rw,nosuid,nodev,noexec,size=16m,mode=1777"},  # noqa: S108
            mem_limit="512m",
            nano_cpus=1_000_000_000,
            pids_limit=32,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges:true"],
            user="10001:10001",
            log_config=docker.types.LogConfig(type="json-file", config={"max-size": "1m", "max-file": "1"}),
            labels={"app": "querycopilot-python-execution"},
        )
        container.start()
        deadline = time.monotonic() + _MAX_SECONDS
        while time.monotonic() < deadline:
            container.reload()
            if container.attrs["State"]["Status"] != "running":
                break
            result = _read_result(container)
            if result is not None:
                break
            time.sleep(0.05)
        else:
            timed_out = True
            container.kill()
            container.reload()

        if not timed_out:
            result = _read_result(container)
        if result is None:
            return {
                "stdout": "",
                "stderr": "",
                "error": "Python execution timed out." if timed_out else "Python runner exited without a result.",
                "timed_out": timed_out,
                "duration_ms": int((time.monotonic() - started) * 1000),
            }
        result["stdout"] = str(result.get("stdout", ""))[:_MAX_OUTPUT_CHARS]
        result["stderr"] = str(result.get("stderr", ""))[:_MAX_OUTPUT_CHARS]
        result["timed_out"] = timed_out
        result["duration_ms"] = int((time.monotonic() - started) * 1000)
        return result
    except HTTPException:
        raise
    except (DockerException, OSError, RuntimeError, json.JSONDecodeError) as exc:
        logger.exception("Isolated Python sandbox failed")
        raise HTTPException(status_code=503, detail="The isolated Python container could not run.") from exc
    finally:
        if container is not None:
            try:
                container.remove(force=True)
            except DockerException:
                pass
        if client is not None:
            client.close()


@app.post("/execute")
async def execute(
    body: ExecutionRequest,
    runner_key: str | None = Header(default=None, alias="X-Runner-Key"),
) -> dict[str, Any]:
    expected = os.environ.get("PYTHON_RUNNER_API_KEY", "")
    if not expected or not runner_key or not hmac.compare_digest(runner_key, expected):
        raise HTTPException(status_code=401, detail="Unauthorized.")
    async with _slots:
        return await asyncio.to_thread(_run_isolated, body.model_dump())
