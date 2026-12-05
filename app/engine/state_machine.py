"""Explicit Finite-State Machine (FSM) with deterministic transition table & audit hooks."""

from datetime import datetime, timezone
from decimal import Decimal
import re
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import write_execution_log
from app.models import Lead, OutreachDraft

# RFC-5322 pragmatic email regex for guard assertion
EMAIL_REGEX = re.compile(
    r"^[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+$"
)

# Explicit deterministic transition table (Section 3)
ALLOWED_TRANSITIONS: dict[tuple[str, str], str] = {
    ("NEW", "ENRICHED"): "ENRICH_LEAD",
    ("ENRICHED", "SCORED"): "SCORE_LEAD",
    ("SCORED", "DRAFT_READY"): "GENERATE_DRAFT",
    ("DRAFT_READY", "PENDING_APPROVAL"): "QUEUE_APPROVAL",
    ("PENDING_APPROVAL", "EXECUTED"): "EXECUTE_OUTREACH",
    ("PENDING_APPROVAL", "REJECTED"): "REJECT_OUTREACH",
}


class InvalidStateTransitionError(Exception):
    """Raised when an illegal state transition or guard violation is attempted (HTTP 409)."""

    def __init__(self, message: str, *, current_state: str, target_state: str):
        super().__init__(message)
        self.current_state = current_state
        self.target_state = target_state


def _validate_transition_guards(
    *,
    lead: Lead,
    target_state: str,
    draft: OutreachDraft | None,
    playbook_rules: dict[str, Any] | None,
    rejection_reason: str | None,
    rbac_verified: bool,
    actor_id: UUID | None,
) -> None:
    if target_state == "ENRICHED":
        if not lead.email or not EMAIL_REGEX.match(lead.email):
            raise InvalidStateTransitionError(
                f"Guard failed for NEW -> ENRICHED: invalid email '{lead.email}'",
                current_state=lead.state,
                target_state=target_state,
            )
        if not lead.company_domain or not lead.company_domain.strip():
            raise InvalidStateTransitionError(
                "Guard failed for NEW -> ENRICHED: company_domain must be non-empty",
                current_state=lead.state,
                target_state=target_state,
            )

    elif target_state == "SCORED":
        breakdown = lead.score_breakdown or {}
        required_keys = {"budget_pts", "headcount_pts", "visits_pts", "intent_pts"}
        if not required_keys.issubset(breakdown.keys()):
            missing = sorted(required_keys - set(breakdown.keys()))
            raise InvalidStateTransitionError(
                f"Guard failed for ENRICHED -> SCORED: score_breakdown missing {missing}",
                current_state=lead.state,
                target_state=target_state,
            )
        if lead.total_score is None or not (0.0 <= float(lead.total_score) <= 100.0):
            raise InvalidStateTransitionError(
                f"Guard failed for ENRICHED -> SCORED: total_score {lead.total_score} out of [0, 100]",
                current_state=lead.state,
                target_state=target_state,
            )

    elif target_state == "DRAFT_READY":
        if draft is None:
            raise InvalidStateTransitionError(
                "Guard failed for SCORED -> DRAFT_READY: OutreachDraft is missing",
                current_state=lead.state,
                target_state=target_state,
            )
        max_words = int((playbook_rules or {}).get("max_word_count", 130))
        banned_claims = (playbook_rules or {}).get("banned_claims", [])
        word_count = len(draft.body.split())
        if word_count > max_words:
            raise InvalidStateTransitionError(
                f"Guard failed for SCORED -> DRAFT_READY: word count {word_count} exceeds {max_words}",
                current_state=lead.state,
                target_state=target_state,
            )
        combined_text = f"{draft.subject} {draft.body}".lower()
        for claim in banned_claims:
            if claim.lower() in combined_text:
                raise InvalidStateTransitionError(
                    f"Guard failed for SCORED -> DRAFT_READY: banned claim detected ('{claim}')",
                    current_state=lead.state,
                    target_state=target_state,
                )
        domain = (lead.company_domain or "").strip().lower()
        industry = (lead.industry or "").strip().lower()
        if (domain or industry) and not (
            (domain and domain in combined_text)
            or (industry and industry in combined_text)
        ):
            raise InvalidStateTransitionError(
                "Guard failed for SCORED -> DRAFT_READY: draft must reference company_domain or industry",
                current_state=lead.state,
                target_state=target_state,
            )

    elif target_state == "PENDING_APPROVAL":
        if draft is None or not draft.playbook_version:
            raise InvalidStateTransitionError(
                "Guard failed for DRAFT_READY -> PENDING_APPROVAL: draft must exist with playbook_version",
                current_state=lead.state,
                target_state=target_state,
            )
        expected_version = (playbook_rules or {}).get("version")
        if expected_version and draft.playbook_version != expected_version:
            raise InvalidStateTransitionError(
                f"Guard failed for DRAFT_READY -> PENDING_APPROVAL: draft playbook '{draft.playbook_version}' "
                f"does not match active '{expected_version}'",
                current_state=lead.state,
                target_state=target_state,
            )

    elif target_state == "EXECUTED":
        if actor_id is None or not rbac_verified:
            raise InvalidStateTransitionError(
                "Guard failed for PENDING_APPROVAL -> EXECUTED: authenticated human RBAC approval required",
                current_state=lead.state,
                target_state=target_state,
            )
        if draft is None:
            raise InvalidStateTransitionError(
                "Guard failed for PENDING_APPROVAL -> EXECUTED: OutreachDraft is required",
                current_state=lead.state,
                target_state=target_state,
            )

    elif target_state == "REJECTED":
        if actor_id is None or not rejection_reason or not rejection_reason.strip():
            raise InvalidStateTransitionError(
                "Guard failed for PENDING_APPROVAL -> REJECTED: authenticated human rejection with non-empty reason required",
                current_state=lead.state,
                target_state=target_state,
            )


async def transition_lead(
    db: AsyncSession,
    *,
    lead: Lead,
    target_state: str,
    run_id: UUID | None = None,
    actor_id: UUID | None = None,
    tool_input: dict[str, Any] | None = None,
    tool_output: dict[str, Any] | None = None,
    latency_ms: int = 0,
    token_count: int = 0,
    cost_usd: Decimal = Decimal("0.000000"),
    audit_status: str = "SUCCESS",
    draft: OutreachDraft | None = None,
    playbook_rules: dict[str, Any] | None = None,
    rejection_reason: str | None = None,
    rbac_verified: bool = False,
    mutate_crm: bool = False,
) -> Lead:
    """Execute a single explicit FSM transition, enforce guards, commit, and write audit log."""
    effective_run_id = run_id or uuid4()
    current_state = lead.state

    # Guard against any CRM mutation outside PENDING_APPROVAL -> EXECUTED
    if mutate_crm and (current_state != "PENDING_APPROVAL" or target_state != "EXECUTED"):
        error = InvalidStateTransitionError(
            f"Illegal CRM mutation attempted during {current_state} -> {target_state}",
            current_state=current_state,
            target_state=target_state,
        )
        await write_execution_log(
            db,
            run_id=effective_run_id,
            lead_id=lead.id,
            actor_id=actor_id,
            step_name="INVALID_TRANSITION",
            tool_input={"from": current_state, "to": target_state, "mutate_crm": True},
            tool_output={"error": str(error)},
            latency_ms=latency_ms,
            status="FAILED",
            commit=True,
        )
        raise error

    step_name = ALLOWED_TRANSITIONS.get((current_state, target_state))
    if step_name is None:
        error = InvalidStateTransitionError(
            f"Invalid state transition: {current_state} -> {target_state} is not allowed",
            current_state=current_state,
            target_state=target_state,
        )
        await write_execution_log(
            db,
            run_id=effective_run_id,
            lead_id=lead.id,
            actor_id=actor_id,
            step_name="INVALID_TRANSITION",
            tool_input={"from": current_state, "to": target_state},
            tool_output={"error": str(error)},
            latency_ms=latency_ms,
            status="FAILED",
            commit=True,
        )
        raise error

    if draft is None and target_state in ("DRAFT_READY", "PENDING_APPROVAL"):
        res = await db.execute(select(OutreachDraft).where(OutreachDraft.lead_id == lead.id))
        draft = res.scalar_one_or_none()

    try:
        _validate_transition_guards(
            lead=lead,
            target_state=target_state,
            draft=draft,
            playbook_rules=playbook_rules,
            rejection_reason=rejection_reason,
            rbac_verified=rbac_verified,
            actor_id=actor_id,
        )
    except InvalidStateTransitionError as exc:
        await write_execution_log(
            db,
            run_id=effective_run_id,
            lead_id=lead.id,
            actor_id=actor_id,
            step_name=step_name,
            tool_input=tool_input or {"from": current_state, "to": target_state},
            tool_output={"error": str(exc)},
            latency_ms=latency_ms,
            token_count=token_count,
            cost_usd=cost_usd,
            status="FAILED",
            commit=True,
        )
        raise

    # Apply state update & strict crm_synced invariant
    lead.state = target_state
    lead.updated_at = datetime.now(timezone.utc)
    if target_state == "EXECUTED":
        lead.crm_synced = True
    else:
        lead.crm_synced = False

    await write_execution_log(
        db,
        run_id=effective_run_id,
        lead_id=lead.id,
        actor_id=actor_id,
        step_name=step_name,
        tool_input=tool_input or {"from": current_state, "to": target_state},
        tool_output=tool_output or {"state": target_state, "crm_synced": lead.crm_synced},
        latency_ms=latency_ms,
        token_count=token_count,
        cost_usd=cost_usd,
        status=audit_status,
        commit=True,
    )
    await db.refresh(lead)
    return lead
