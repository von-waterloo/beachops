"""OpenAI speech-to-text for Telegram voice messages."""

from __future__ import annotations

import asyncio
import logging
import tempfile
import threading
from io import BytesIO
from pathlib import Path

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    InternalServerError,
    PermissionDeniedError,
    RateLimitError,
)

from beachops.domain.voice_persona import BEACHOPS_STT_PROMPT

logger = logging.getLogger(__name__)

_OPENAI_UNAVAILABLE = (
    AuthenticationError,
    PermissionDeniedError,
    APIConnectionError,
    APITimeoutError,
    RateLimitError,
    InternalServerError,
)


def openai_stt_unavailable(exc: BaseException) -> bool:
    """True when OpenAI STT cannot run and a local fallback is appropriate."""
    if isinstance(exc, _OPENAI_UNAVAILABLE):
        return True
    if isinstance(exc, APIStatusError):
        status = getattr(exc, "status_code", None)
        return status in {401, 403, 408, 429, 500, 502, 503, 504}
    status = getattr(exc, "status_code", None)
    return status in {401, 403, 408, 429, 500, 502, 503, 504}


def default_local_transcribe_dir(configured: str | None = None) -> str | None:
    raw = (configured or "").strip()
    if raw:
        return raw
    data_root = Path("/data")
    if data_root.is_dir():
        return str(data_root / "models" / "whisper")
    return None


class TranscriptionService:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        prompt: str | None = None,
        fallback: str = "auto",
        local_model: str = "small",
        local_dir: str | None = None,
    ) -> None:
        self._client = AsyncOpenAI(api_key=api_key)
        self._model = model
        self._prompt = (prompt if prompt is not None else BEACHOPS_STT_PROMPT).strip()
        self._fallback = (fallback or "auto").strip().lower()
        self._local_model_name = (local_model or "small").strip() or "small"
        self._local_dir = default_local_transcribe_dir(local_dir)
        self._local_model = None
        self._local_lock = threading.Lock()

    async def transcribe_bytes(self, audio: bytes, filename: str = "voice.ogg") -> str:
        try:
            return await self._transcribe_openai(audio, filename)
        except Exception as exc:
            if self._fallback != "auto" or not openai_stt_unavailable(exc):
                raise
            logger.warning(
                "OpenAI transcription unavailable (%s); using local fallback",
                type(exc).__name__,
                extra={"action": "transcribe", "error_code": "openai_unavailable"},
            )
            try:
                return await asyncio.to_thread(self._transcribe_local, audio, filename)
            except Exception:
                logger.exception(
                    "Local transcription fallback failed",
                    extra={"action": "transcribe", "error_code": "local_fallback_failed"},
                )
                raise exc from None

    async def transcribe_file(self, path: Path) -> str:
        data = path.read_bytes()
        return await self.transcribe_bytes(data, filename=path.name)

    async def _transcribe_openai(self, audio: bytes, filename: str) -> str:
        buffer = BytesIO(audio)
        buffer.name = filename
        create_kwargs: dict = {
            "model": self._model,
            "file": buffer,
        }
        if self._prompt:
            create_kwargs["prompt"] = self._prompt
        response = await self._client.audio.transcriptions.create(**create_kwargs)
        text = (response.text or "").strip()
        self._log_transcript(len(audio), text, engine="openai")
        return text

    def _transcribe_local(self, audio: bytes, filename: str) -> str:
        model = self._get_local_model()
        suffix = Path(filename).suffix or ".ogg"
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(audio)
                tmp_path = Path(tmp.name)
            kwargs: dict = {"beam_size": 5, "vad_filter": True}
            if self._prompt:
                kwargs["initial_prompt"] = self._prompt
            segments, _info = model.transcribe(str(tmp_path), **kwargs)
            text = " ".join(
                segment.text.strip() for segment in segments if segment.text
            ).strip()
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
        self._log_transcript(len(audio), text, engine="local")
        return text

    def _get_local_model(self):
        if self._local_model is not None:
            return self._local_model
        with self._local_lock:
            if self._local_model is not None:
                return self._local_model
            from faster_whisper import WhisperModel

            load_kwargs: dict = {"device": "cpu", "compute_type": "int8"}
            if self._local_dir:
                Path(self._local_dir).mkdir(parents=True, exist_ok=True)
                load_kwargs["download_root"] = self._local_dir
            logger.info(
                "Loading local Whisper model %s",
                self._local_model_name,
                extra={"action": "transcribe", "engine": "local"},
            )
            self._local_model = WhisperModel(self._local_model_name, **load_kwargs)
            return self._local_model

    def _log_transcript(self, nbytes: int, text: str, *, engine: str) -> None:
        if text:
            logger.info(
                "Transcribed %d bytes -> %d chars (%s)",
                nbytes,
                len(text),
                engine,
                extra={"action": "transcribe", "engine": engine},
            )
        else:
            logger.warning(
                "Empty transcription for %d bytes (%s)",
                nbytes,
                engine,
                extra={
                    "action": "transcribe",
                    "engine": engine,
                    "error_code": "empty_transcript",
                },
            )
