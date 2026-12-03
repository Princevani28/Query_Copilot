"""faster-whisper speech-to-text (lazy model load; blocking inference runs in a worker thread)."""

from __future__ import annotations

import asyncio
import threading
from typing import Any

from app.config import Settings


class TranscriptionError(Exception):
    """Audio could not be transcribed (too long, unreadable, empty)."""


class Transcriber:
    """Configurable model size, device and VAD filter."""

    def __init__(self, s: Settings) -> None:
        self.s = s
        self._model: Any = None
        self._lock = threading.Lock()

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                self._model = WhisperModel(
                    self.s.whisper_model_size, device=self.s.whisper_device, compute_type=self.s.whisper_compute_type
                )
        return self._model

    def transcribe_sync(self, path: str) -> str:
        model = self._load()
        language = self.s.whisper_language
        if language and language.strip().lower() == "auto":
            language = None
        try:
            segments, info = model.transcribe(path, vad_filter=self.s.whisper_vad_filter, beam_size=3, language=language)
            if info.duration > self.s.max_audio_seconds:
                raise TranscriptionError(f"Audio is longer than {self.s.max_audio_seconds} seconds.")
            text = " ".join(seg.text.strip() for seg in segments).strip()
        except TranscriptionError:
            raise
        except Exception as e:  # noqa: BLE001 - decoder errors on corrupt audio
            raise TranscriptionError("Could not read the audio file.") from e
        if not text:
            raise TranscriptionError("No speech detected.")
        return text

    async def transcribe(self, path: str) -> str:
        return await asyncio.to_thread(self.transcribe_sync, path)
