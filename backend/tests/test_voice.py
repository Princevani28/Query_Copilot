import sys
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.services.voice import Transcriber


@pytest.mark.parametrize(("language", "expected_language"), [("en", "en"), ("auto", None), (None, None)])
def test_transcriber_language_setting(monkeypatch, language, expected_language):
    observed = {}

    class FakeWhisperModel:
        def __init__(self, model_size, *, device, compute_type):
            observed["model"] = (model_size, device, compute_type)

        def transcribe(self, path, **kwargs):
            observed["transcribe"] = kwargs
            return iter([SimpleNamespace(text="write a python code for prime number")]), SimpleNamespace(duration=2)

    monkeypatch.setitem(
        sys.modules,
        "faster_whisper",
        SimpleNamespace(WhisperModel=FakeWhisperModel),
    )
    settings = Settings(
        env="test",
        whisper_model_size="small",
        whisper_device="cpu",
        whisper_compute_type="int8",
        whisper_language=language,
    )

    assert Transcriber(settings).transcribe_sync("sample.wav") == "write a python code for prime number"
    assert observed["model"] == ("small", "cpu", "int8")
    assert observed["transcribe"]["language"] == expected_language
