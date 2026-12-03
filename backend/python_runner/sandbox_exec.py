"""Small execution entry point used only inside a one-shot, network-disabled container."""

from __future__ import annotations

import contextlib
import base64
import io
import json
import os
import time
from typing import Any


class LimitedOutput(io.StringIO):
    def __init__(self, limit: int) -> None:
        super().__init__()
        self.limit = limit
        self.written = 0

    def write(self, value: str) -> int:
        length = len(value)
        remaining = self.limit - self.written
        if remaining > 0:
            super().write(value[:remaining])
            self.written += min(length, remaining)
        return length


def _run(source: str, datasets: dict[str, Any]) -> dict[str, Any]:
    if datasets:
        import pandas as pd
        import sqlalchemy

        def create_engine(*_args: Any, **_kwargs: Any) -> object:
            return object()

        def read_sql(query: Any, *_args: Any, **_kwargs: Any) -> pd.DataFrame:
            key = str(query).strip()
            dataset = datasets.get(key)
            if dataset is None:
                raise RuntimeError("This SQL query was not approved by the database access bridge.")
            return pd.DataFrame(dataset["rows"], columns=dataset["columns"])

        sqlalchemy.create_engine = create_engine
        pd.read_sql = read_sql
        pd.read_sql_query = read_sql
    output, errors = LimitedOutput(32_000), LimitedOutput(32_000)
    result: dict[str, Any] = {"stdout": "", "stderr": "", "error": None}
    started = time.monotonic()
    try:
        namespace = {"__name__": "__main__", "DATABASE_URL": "querycopilot://permission-checked-bridge"}
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            exec(compile(source, "<chat-python>", "exec"), namespace, namespace)  # noqa: S102
    except BaseException as exc:
        result["error"] = f"{type(exc).__name__}: {str(exc)[:800]}"
    result["stdout"] = output.getvalue()
    result["stderr"] = errors.getvalue()
    result["duration_ms"] = int((time.monotonic() - started) * 1000)
    return result


def main() -> None:
    try:
        parts = []
        index = 0
        while (part := os.environ.pop(f"QC_EXEC_PAYLOAD_{index}", None)) is not None:
            parts.append(part)
            index += 1
        if not parts:
            raise RuntimeError("Execution payload is missing.")
        payload = json.loads(base64.b64decode("".join(parts), validate=True))
        result = _run(payload["code"], payload.get("datasets", {}))
    except Exception as exc:
        result = {"stdout": "", "stderr": "", "error": f"Sandbox startup failed: {type(exc).__name__}: {str(exc)[:800]}"}

    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
