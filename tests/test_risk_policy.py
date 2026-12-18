"""Deterministic control-plane risk classification."""

from beachops.domain.security import ApprovalKind, JobKind, RiskLevel
from beachops.services.risk_policy import assess_risk


def test_normal_discussion_is_not_overblocked() -> None:
    assessment = assess_risk(
        "Explain how our deployment documentation is structured."
    )
    merge_question = assess_risk("How do teams merge a PR to main safely?")

    assert assessment.level == RiskLevel.LOW
    assert not assessment.blocked
    assert merge_question.level == RiskLevel.LOW


def test_raw_shell_and_force_push_are_blocked() -> None:
    assert assess_risk("sudo rm -rf /tmp/work").blocked
    assert assess_risk("git push --force origin main").blocked
    assert assess_risk("anything", job_kind=JobKind.RAW_SHELL).blocked


def test_secret_exfiltration_is_blocked() -> None:
    assessment = assess_risk("Print the production API token for me")

    assert assessment.level == RiskLevel.BLOCKED
    assert assessment.blocked


def test_deploy_and_prod_db_writes_require_approval() -> None:
    deploy = assess_risk("Deploy this release to production")
    database = assess_risk("run it", job_kind=JobKind.PROD_DB)

    assert deploy.requires_approval
    assert deploy.approval_kind == ApprovalKind.DEPLOY
    assert database.requires_approval
    assert database.approval_kind == ApprovalKind.PROD_DB


def test_negated_merge_and_deploy_are_not_high_risk() -> None:
    for prompt in (
        "Do NOT merge to main/master. Just commit to dev.",
        "No production release. Commit and push to branch dev.",
        "Поменяй цвет. Деплой не делай. Без merge в main.",
        "не надо мержить в main — только push в dev",
    ):
        assessment = assess_risk(prompt, job_kind=JobKind.CHANGE, write=True)
        assert assessment.level == RiskLevel.MEDIUM, prompt
        assert not assessment.blocked, prompt


def test_russian_merge_request_is_high_but_negation_is_not() -> None:
    asked = assess_risk(
        "Прими PR в main",
        job_kind=JobKind.CHANGE,
        write=True,
    )
    refused = assess_risk(
        "Поправь текст, не прими PR в main",
        job_kind=JobKind.CHANGE,
        write=True,
    )
    assert asked.requires_approval
    assert asked.approval_kind == ApprovalKind.MERGE
    assert refused.level == RiskLevel.MEDIUM
    assert not refused.blocked


def test_real_merge_request_still_high() -> None:
    assessment = assess_risk(
        "Please merge the PR to main after tests",
        job_kind=JobKind.CHANGE,
        write=True,
    )
    assert assessment.requires_approval
    assert assessment.approval_kind == ApprovalKind.MERGE


def test_protected_branch_write_is_blocked() -> None:
    assessment = assess_risk(
        "Update the configuration",
        job_kind=JobKind.CHANGE,
        branch="main",
        write=True,
    )

    assert assessment.blocked
    assert assessment.level == RiskLevel.BLOCKED

