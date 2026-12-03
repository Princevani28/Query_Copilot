import base64
import json
import os

from python_runner import sandbox_exec


def test_sandbox_reads_payload_from_environment(monkeypatch, capsys):
    payload = json.dumps({"code": "print(42)", "datasets": {}}).encode()
    monkeypatch.setenv("QC_EXEC_PAYLOAD_0", base64.b64encode(payload).decode("ascii"))

    sandbox_exec.main()

    result = json.loads(capsys.readouterr().out)
    assert result["stdout"] == "42\n"
    assert result["error"] is None
    assert "QC_EXEC_PAYLOAD_0" not in os.environ


def test_sandbox_reports_missing_payload(monkeypatch, capsys):
    monkeypatch.delenv("QC_EXEC_PAYLOAD_0", raising=False)

    sandbox_exec.main()

    result = json.loads(capsys.readouterr().out)
    assert result["stdout"] == ""
    assert result["error"] == "Sandbox startup failed: RuntimeError: Execution payload is missing."
