import pytest

from beachops.services.ops_ssh import (
    OpsSshError,
    OpsSshService,
    command_restarts_beachops,
    parse_ops_ssh_hosts,
)


def test_logs_beside_foreign_compose_are_allowed() -> None:
    assert not command_restarts_beachops(
        "docker logs --tail 100 tg-cursor-bot-api-1 && "
        "docker compose -p mt-dev up -d --force-recreate"
    )
    assert not command_restarts_beachops(
        "cd /home/const/tg-cursor-bot && docker compose -p mt-dev up -d"
    )


def test_logs_and_foreign_compose_are_allowed() -> None:
    assert not command_restarts_beachops(
        "docker logs --tail 100 tg-cursor-bot-api-1"
    )
    assert not command_restarts_beachops("docker ps")
    assert not command_restarts_beachops("docker start tg-cursor-bot-api-1")
    assert not command_restarts_beachops("docker inspect tg-cursor-bot-bot-1")
    assert not command_restarts_beachops(
        "docker compose -p mt-dev up -d --force-recreate"
    )
    assert not command_restarts_beachops("docker restart mt_backend_dev")


def test_beachops_recreate_and_stop_are_denied() -> None:
    assert command_restarts_beachops(
        "docker compose -p tg-cursor-bot up -d --force-recreate bot worker api"
    )
    assert command_restarts_beachops("docker stop tg-cursor-bot-api-1")
    assert command_restarts_beachops("docker stop --time 5 tg-cursor-bot-api-1")
    assert command_restarts_beachops("docker restart tg-cursor-bot-worker-1")
    assert command_restarts_beachops(
        "cd /home/const/tg-cursor-bot && docker compose up -d --force-recreate"
    )


@pytest.mark.asyncio
async def test_ssh_exec_rejects_before_connecting() -> None:
    ops = OpsSshService(
        hosts=parse_ops_ssh_hosts("eu=const@example.test"),
        key_path="/missing/test-key",
    )
    with pytest.raises(OpsSshError, match="BeachOps"):
        await ops.ssh_exec(
            "eu",
            "docker compose -p tg-cursor-bot up -d --force-recreate",
        )
