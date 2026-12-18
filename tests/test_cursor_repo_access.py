"""Cursor GitHub catalog visibility for a pinned repository."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from beachops.services.cursor_health import (
    CursorHealthService,
    cached_repo_visible,
    repo_url_visible,
)
from beachops.services.ui_copy import repo_cursor_not_visible


def test_repo_url_visible_ignores_case_and_git_suffix() -> None:
    urls = ["https://github.com/Acme/App.git"]
    assert repo_url_visible(urls, "https://github.com/acme/app")
    assert repo_url_visible(urls, "https://github.com/acme/app/tree/dev")
    assert not repo_url_visible(urls, "https://github.com/acme/other")


def test_cached_repo_visible_is_unknown_without_catalog() -> None:
    assert cached_repo_visible(None, "https://github.com/acme/app") is None


def test_cached_repo_visible_false_for_empty_catalog() -> None:
    assert cached_repo_visible("[]", "https://github.com/acme/app") is False


def test_repo_cursor_not_visible_points_at_integrations() -> None:
    text = repo_cursor_not_visible("mt2")
    assert "mt2" in text
    assert "https://cursor.com/dashboard?tab=integrations" in text


class _Redis:
    def __init__(self, store: dict[str, str] | None = None) -> None:
        self.store = dict(store or {})

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, nx: bool = False, ex: int | None = None) -> bool:
        if nx and key in self.store:
            return False
        self.store[key] = value
        return True


@pytest.mark.asyncio
async def test_repository_visible_reads_cached_catalog() -> None:
    redis = _Redis(
        {
            "beachops:cursor:repos:mt": json.dumps(
                ["https://github.com/Acme/App.git"]
            )
        }
    )
    service = CursorHealthService(SimpleNamespace(redis=redis))
    assert await service.repository_visible("mt", "https://github.com/acme/app") is True
    assert await service.repository_visible("mt", "https://github.com/acme/other") is False


@pytest.mark.asyncio
async def test_repository_visible_unknown_when_fetch_leaves_no_cache() -> None:
    redis = _Redis()
    service = CursorHealthService(SimpleNamespace(redis=redis))

    async def _empty(token_key: str, *, force_refresh: bool = False) -> list[str]:
        return []

    service.list_repositories = _empty  # type: ignore[method-assign]
    assert (
        await service.repository_visible("mt", "https://github.com/acme/app") is None
    )
