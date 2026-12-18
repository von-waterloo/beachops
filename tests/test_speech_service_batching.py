from __future__ import annotations

from typing import AsyncIterator

import pytest

from beachops.services.speech_service import TTS_OUT_CHUNK_BYTES, chunk_pcm_stream


async def _aiter(chunks: list[bytes]) -> AsyncIterator[bytes]:
    for chunk in chunks:
        yield chunk


async def _collect(source: AsyncIterator[bytes]) -> list[bytes]:
    out: list[bytes] = []
    async for frame in source:
        out.append(frame)
    return out


@pytest.mark.asyncio
async def test_chunks_are_even_and_at_most_chunk_bytes() -> None:
    # 2.5 frames worth of bytes, delivered as awkward provider-sized pieces
    # (including an odd-byte piece that would split a PCM16 sample).
    total = TTS_OUT_CHUNK_BYTES * 2 + TTS_OUT_CHUNK_BYTES // 2 + 1
    payload = b"\x01\x02" * (total // 2) + b"\x03"
    pieces = [payload[:1023], payload[1023:4096], payload[4096:]]
    frames = await _collect(chunk_pcm_stream(_aiter(pieces)))

    # No frame may split a sample or exceed the configured size.
    assert all(len(f) % 2 == 0 for f in frames)
    assert all(len(f) <= TTS_OUT_CHUNK_BYTES for f in frames)
    # Full frames are exactly the target size.
    assert all(len(f) == TTS_OUT_CHUNK_BYTES for f in frames[:-1])
    # The lone odd byte is dropped (would otherwise click at the seam).
    assert sum(len(f) for f in frames) == total - 1


@pytest.mark.asyncio
async def test_flushes_even_tail_below_chunk_size() -> None:
    frames = await _collect(chunk_pcm_stream(_aiter([b"\x00" * 100])))
    assert frames == [b"\x00" * 100]


@pytest.mark.asyncio
async def test_empty_source_yields_nothing() -> None:
    frames = await _collect(chunk_pcm_stream(_aiter([])))
    assert frames == []


@pytest.mark.asyncio
async def test_odd_byte_only_is_dropped() -> None:
    frames = await _collect(chunk_pcm_stream(_aiter([b"\xff"])))
    assert frames == []


@pytest.mark.asyncio
async def test_custom_chunk_bytes_respected() -> None:
    # 2400 bytes = 50 ms PCM16 @ 24 kHz, requested as 1200-byte frames.
    frames = await _collect(
        chunk_pcm_stream(_aiter([b"\x10\x20" * 1200]), chunk_bytes=1_200)
    )
    assert [len(f) for f in frames] == [1_200, 1_200]
    assert all(len(f) % 2 == 0 for f in frames)
