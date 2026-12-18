from types import SimpleNamespace
from uuid import uuid4

import pytest

from beachops.domain.models import AgentSlot, RepoConfig, UserMode
from beachops.domain.prompts import build_prompt, is_protected_default_branch
from beachops.domain.security import JobStatus
from beachops.services.agent_slots import RunContext
from beachops.services.durable_dispatch import dispatch_prompt
from beachops.services.pr_access import enforce_direct_branch_write
from beachops.services.repository_policy import RepositoryPolicyService
from beachops.services.risk_policy import RiskPolicy

_BEACHOPS = "https://github.com/acme/beachops"
_APP = "https://github.com/acme/ai-contentmaker"


class _Jobs:
    def __init__(self) -> None:
        self.created: list[dict] = []

    async def create(self, actor_id: int, **kwargs: object) -> SimpleNamespace:
        self.created.append(kwargs)
        return SimpleNamespace(id=uuid4(), actor_id=actor_id, **kwargs)


class _Arq:
    def __init__(self) -> None:
        self.enqueued: list[tuple] = []

    async def enqueue_job(self, *args: object, **kwargs: object) -> None:
        self.enqueued.append(args)


def _app(url: str) -> SimpleNamespace:
    jobs = _Jobs()
    arq = _Arq()
    return SimpleNamespace(
        jobs=jobs,
        arq=arq,
        repository_policy=RepositoryPolicyService.from_json("{}"),
        risk_policy=RiskPolicy(),
        settings=SimpleNamespace(
            is_self_improve_repo=lambda repository_url: repository_url == _BEACHOPS
        ),
        payload_crypto=SimpleNamespace(encrypt_json=lambda body: "cipher"),
    )


def _run(url: str, branch: str) -> RunContext:
    return RunContext(
        slot=AgentSlot(
            id=1,
            tg_user_id=7,
            label="work",
            cursor_agent_id=None,
            repo_id=1,
            active_run_id=None,
            is_active=True,
        ),
        repo=RepoConfig(
            id=1,
            tg_user_id=7,
            alias="app",
            github_url=url,
            default_branch=branch,
            is_active=True,
        ),
    )


@pytest.mark.asyncio
async def test_foreign_main_do_is_enqueued_for_auto_pr() -> None:
    app = _app(_APP)
    result = await dispatch_prompt(
        app,  # type: ignore[arg-type]
        actor_id=7,
        prompt="поправь кнопку",
        mode=UserMode.DO,
        run_context=_run(_APP, "main"),
    )

    assert result.enqueued
    assert app.jobs.created[-1]["status"] == JobStatus.QUEUED
    assert enforce_direct_branch_write("main", self_improve=False) is False
    assert is_protected_default_branch("main")


@pytest.mark.asyncio
async def test_foreign_explicit_merge_is_enqueued() -> None:
    app = _app(_APP)
    result = await dispatch_prompt(
        app,  # type: ignore[arg-type]
        actor_id=7,
        prompt="Please merge the PR to main after tests",
        mode=UserMode.DO,
        run_context=_run(_APP, "dev"),
    )

    assert result.enqueued


def test_open_pr_prompt_does_not_tell_agent_to_merge() -> None:
    text = build_prompt("открой PR в main", UserMode.DO, default_branch="dev")
    assert "gh pr create" in text
    assert "сам не принимай" in text


@pytest.mark.asyncio
async def test_russian_merge_is_enqueued_for_foreign_repo_only() -> None:
    foreign = await dispatch_prompt(
        _app(_APP),  # type: ignore[arg-type]
        actor_id=7,
        prompt="Прими PR в main",
        mode=UserMode.DO,
        run_context=_run(_APP, "dev"),
    )
    beachops = await dispatch_prompt(
        _app(_BEACHOPS),  # type: ignore[arg-type]
        actor_id=7,
        prompt="Прими PR в main",
        mode=UserMode.DO,
        run_context=_run(_BEACHOPS, "dev"),
    )

    assert foreign.enqueued
    assert not beachops.enqueued


@pytest.mark.asyncio
async def test_beachops_merge_and_main_write_stay_blocked() -> None:
    merge = await dispatch_prompt(
        _app(_BEACHOPS),  # type: ignore[arg-type]
        actor_id=7,
        prompt="Please merge the PR to main after tests",
        mode=UserMode.DO,
        run_context=_run(_BEACHOPS, "dev"),
    )
    direct = await dispatch_prompt(
        _app(_BEACHOPS),  # type: ignore[arg-type]
        actor_id=7,
        prompt="поправь кнопку",
        mode=UserMode.DO,
        run_context=_run(_BEACHOPS, "main"),
    )

    assert not merge.enqueued
    assert not direct.enqueued


@pytest.mark.asyncio
async def test_negated_merge_stays_a_normal_change() -> None:
    app = _app(_APP)
    result = await dispatch_prompt(
        app,  # type: ignore[arg-type]
        actor_id=7,
        prompt="Поменяй цвет. Деплой не делай. Без merge в main.",
        mode=UserMode.DO,
        run_context=_run(_APP, "dev"),
    )

    assert result.enqueued
    assert app.jobs.created[-1]["status"] == JobStatus.QUEUED


@pytest.mark.asyncio
async def test_force_push_stays_blocked_for_foreign_repo() -> None:
    result = await dispatch_prompt(
        _app(_APP),  # type: ignore[arg-type]
        actor_id=7,
        prompt="git push --force origin main",
        mode=UserMode.DO,
        run_context=_run(_APP, "dev"),
    )

    assert not result.enqueued
