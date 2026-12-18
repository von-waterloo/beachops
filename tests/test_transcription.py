"""Telegram STT: OpenAI first, local Whisper fallback on provider failure."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from beachops.config.settings import Settings
from beachops.services.transcription import TranscriptionService, openai_stt_unavailable


class _AuthError(Exception):
    status_code = 401


def test_openai_stt_unavailable_detects_auth_status() -> None:
    assert openai_stt_unavailable(_AuthError("bad key")) is True
    assert openai_stt_unavailable(ValueError("broken audio")) is False


def test_openai_api_key_strips_quotes_and_spaces() -> None:
    settings = Settings.model_validate(
        {
            "TG_BOT_TOKEN": "t",
            "CURSOR_API_KEY": "c",
            "OPENAI_API_KEY": '  "sk-test"  ',
            "OWNER_USER_IDS": "1",
        }
    )
    assert settings.openai_api_key == "sk-test"
    assert settings.transcribe_fallback == "auto"


@pytest.mark.asyncio
async def test_transcribe_uses_openai_when_available() -> None:
    service = TranscriptionService("k", "whisper-1", fallback="auto")
    service._client.audio.transcriptions.create = AsyncMock(
        return_value=SimpleNamespace(text="  привет  ")
    )
    service._transcribe_local = lambda audio, filename: "local"  # type: ignore[method-assign]

    text = await service.transcribe_bytes(b"ogg-bytes", filename="voice.ogg")

    assert text == "привет"
    service._client.audio.transcriptions.create.assert_awaited_once()


@pytest.mark.asyncio
async def test_transcribe_falls_back_when_openai_rejects_key() -> None:
    service = TranscriptionService("k", "whisper-1", fallback="auto")
    service._client.audio.transcriptions.create = AsyncMock(side_effect=_AuthError("401"))
    service._transcribe_local = lambda audio, filename: "локальный текст"  # type: ignore[method-assign]

    text = await service.transcribe_bytes(b"ogg-bytes", filename="voice.ogg")

    assert text == "локальный текст"


@pytest.mark.asyncio
async def test_transcribe_fallback_off_raises_openai_error() -> None:
    service = TranscriptionService("k", "whisper-1", fallback="off")
    service._client.audio.transcriptions.create = AsyncMock(side_effect=_AuthError("401"))
    service._transcribe_local = lambda audio, filename: "local"  # type: ignore[method-assign]

    with pytest.raises(_AuthError):
        await service.transcribe_bytes(b"ogg-bytes")


@pytest.mark.asyncio
async def test_transcribe_does_not_fallback_on_unexpected_error() -> None:
    service = TranscriptionService("k", "whisper-1", fallback="auto")
    service._client.audio.transcriptions.create = AsyncMock(
        side_effect=RuntimeError("bug")
    )
    called = {"local": False}

    def _local(audio: bytes, filename: str) -> str:
        called["local"] = True
        return "local"

    service._transcribe_local = _local  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="bug"):
        await service.transcribe_bytes(b"ogg-bytes")
    assert called["local"] is False
