"""When a foreign repository may open or merge a PR into main."""

from __future__ import annotations

from beachops.domain.prompts import is_protected_default_branch
from beachops.domain.security import ApprovalKind, RiskLevel
from beachops.services.risk_policy import RiskAssessment


def enforce_direct_branch_write(branch: str, *, self_improve: bool) -> bool:
    """False when a DO run on main/master should open a PR instead of writing it.

    BeachOps itself keeps the hard block. Other repositories start an isolated
    branch and a pull request.
    """
    if is_protected_default_branch(branch) and not self_improve:
        return False
    return True


def high_risk_blocks_dispatch(
    assessment: RiskAssessment,
    *,
    self_improve: bool,
) -> bool:
    """Merge into main stays blocked only for the BeachOps repository."""
    if assessment.blocked or assessment.level == RiskLevel.BLOCKED:
        return True
    if assessment.level != RiskLevel.HIGH:
        return False
    if assessment.approval_kind == ApprovalKind.MERGE and not self_improve:
        return False
    return True
