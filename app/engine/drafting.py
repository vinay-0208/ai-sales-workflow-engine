"""Workflow 3: Playbook-constrained outreach drafting with validator and repair retry."""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path
import re
import time
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import yaml

from app.audit import write_execution_log
from app.auth.rbac import get_high_value_threshold
from app.config import get_settings
from app.engine.state_machine import transition_lead
from app.llm.client import LLMClient, LLMClientError, get_llm_client
from app.models import Lead, OutreachDraft


class DraftValidationError(Exception):
    """Raised when an outreach draft violates non-negotiable playbook rules (e.g. banned claims)."""

    def __init__(self, message: str, *, violations: list[str]):
        super().__init__(message)
        self.violations = violations


@lru_cache
def load_playbook(path_str: str | None = None) -> dict[str, Any]:
    resolved = path_str or get_settings().playbook_path
    path = Path(resolved)
    if not path.is_absolute():
        path = Path.cwd() / path
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return {
        "version": str(data.get("version", "v1.0")),
        "tone": str(data.get("tone", "consultative, concise, peer-to-peer")),
        "max_word_count": int(data.get("max_word_count", 130)),
        "banned_claims": list(data.get("banned_claims", [])),
    }


def validate_draft_content(
    *,
    subject: str,
    body: str,
    lead: Lead,
    playbook: dict[str, Any],
) -> tuple[list[str], list[str]]:
    """Return (banned_claim_violations, other_violations)."""
    banned_violations: list[str] = []
    other_violations: list[str] = []

    max_words = int(playbook["max_word_count"])
    word_count = len(body.split())
    if word_count > max_words:
        other_violations.append(
            f"Word count {word_count} exceeds max_word_count ({max_words})"
        )

    combined_lower = f"{subject} {body}".lower()
    for claim in playbook.get("banned_claims", []):
        if claim.lower() in combined_lower:
            banned_violations.append(f"Banned claim detected: '{claim}'")

    domain = (lead.company_domain or "").strip().lower()
    industry = (lead.industry or "").strip().lower()
    domain_present = bool(domain and domain in combined_lower)
    industry_present = bool(industry and industry in combined_lower)
    if not (domain_present or industry_present):
        other_violations.append(
            f"Grounding check failed: neither company_domain ('{lead.company_domain}') "
            f"nor industry ('{lead.industry}') appears in the draft"
        )

    return banned_violations, other_violations


def sanitize_non_banned_violations(
    *,
    subject: str,
    body: str,
    lead: Lead,
    playbook: dict[str, Any],
) -> tuple[str, str]:
    """Deterministically enforce word-count cap and grounding when repair retry still fails."""
    max_words = int(playbook["max_word_count"])
    combined_lower = f"{subject} {body}".lower()
    domain = (lead.company_domain or "").strip()
    industry = (lead.industry or "").strip()

    if domain.lower() not in combined_lower and (not industry or industry.lower() not in combined_lower):
        prefix = f"Regarding {domain}: "
        body = f"{prefix}{body}"

    words = body.split()
    if len(words) > max_words:
        body = " ".join(words[:max_words])

    return subject.strip()[:200], body.strip()


def sanitize_banned_claims(text: str, banned_claims: list[str]) -> str:
    cleaned = text
    for claim in banned_claims:
        cleaned = re.sub(re.escape(claim), "", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _deterministic_fallback_draft(
    *,
    lead: Lead,
    pain_point: str,
    max_word_count: int,
) -> tuple[str, str]:
    first_name = lead.full_name.strip().split()[0] if lead.full_name.strip() else "there"
    industry_label = lead.industry or "your industry"
    subject = f"Workflow automation for {lead.company_domain}"[:120]
    body = (
        f"Hi {first_name}, I noticed your team at {lead.company_domain} ({industry_label}) "
        f"is exploring solutions around {pain_point}. We help revenue operations teams "
        f"automate enrichment, transparent lead scoring, and human-approved outreach with "
        f"full auditability. Would you be open to a brief 15-minute walkthrough this week?"
    )
    words = body.split()
    if len(words) > max_word_count:
        body = " ".join(words[:max_word_count])
    return subject, body


async def generate_draft_for_lead(
    db: AsyncSession,
    *,
    lead: Lead,
    run_id: UUID,
    actor_id: UUID | None = None,
    llm_client: LLMClient | None = None,
) -> tuple[Lead, OutreachDraft, dict[str, Any]]:
    """Generate playbook-constrained outreach draft and transition SCORED -> DRAFT_READY."""
    start = time.perf_counter()
    playbook = load_playbook()
    client = llm_client or get_llm_client()

    pain_point = (lead.score_breakdown or {}).get(
        "primary_pain_point", "sales operations workflow automation"
    )

    total_tokens = 0
    total_cost = Decimal("0.000000")
    first_attempt_passed = True
    audit_status = "SUCCESS"
    llm_latency_ms = 0
    retries_used = 0
    repair_triggered = False

    try:
        llm_res = await client.generate_draft(
            full_name=lead.full_name,
            company_domain=lead.company_domain,
            industry=lead.industry,
            pain_point=pain_point,
            playbook_tone=playbook["tone"],
            max_word_count=playbook["max_word_count"],
            banned_claims=playbook["banned_claims"],
        )
        total_tokens += llm_res.token_count
        total_cost += llm_res.cost_usd
        llm_latency_ms += llm_res.latency_ms
        retries_used += llm_res.retries_used
        if llm_res.retries_used > 0:
            first_attempt_passed = False
            audit_status = "RETRY_RECOVERED"
        subject = llm_res.data.subject
        body = llm_res.data.body
    except LLMClientError as exc:
        first_attempt_passed = False
        audit_status = "FALLBACK_USED"
        llm_latency_ms += exc.latency_ms
        retries_used += exc.retries_used
        subject, body = _deterministic_fallback_draft(
            lead=lead,
            pain_point=pain_point,
            max_word_count=playbook["max_word_count"],
        )

    banned_violations, other_violations = validate_draft_content(
        subject=subject,
        body=body,
        lead=lead,
        playbook=playbook,
    )
    all_violations = banned_violations + other_violations

    if all_violations:
        first_attempt_passed = False
        repair_triggered = True
        try:
            repair_res = await client.generate_draft(
                full_name=lead.full_name,
                company_domain=lead.company_domain,
                industry=lead.industry,
                pain_point=pain_point,
                playbook_tone=playbook["tone"],
                max_word_count=playbook["max_word_count"],
                banned_claims=playbook["banned_claims"],
                repair_feedback="; ".join(all_violations),
            )
            total_tokens += repair_res.token_count
            total_cost += repair_res.cost_usd
            llm_latency_ms += repair_res.latency_ms
            retries_used += repair_res.retries_used
            subject = repair_res.data.subject
            body = repair_res.data.body
        except LLMClientError as exc:
            llm_latency_ms += exc.latency_ms
            retries_used += exc.retries_used
            if banned_violations:
                latency_ms = int((time.perf_counter() - start) * 1000)
                await write_execution_log(
                    db,
                    run_id=run_id,
                    lead_id=lead.id,
                    actor_id=actor_id,
                    step_name="GENERATE_DRAFT",
                    tool_input={"playbook_version": playbook["version"]},
                    tool_output={"rejected": True, "violations": all_violations},
                    latency_ms=latency_ms,
                    token_count=total_tokens,
                    cost_usd=total_cost,
                    status="FAILED",
                    commit=True,
                )
                raise DraftValidationError(
                    f"Draft repair failed after banned claims: {banned_violations}",
                    violations=all_violations,
                )
            subject, body = _deterministic_fallback_draft(
                lead=lead,
                pain_point=pain_point,
                max_word_count=playbook["max_word_count"],
            )
            audit_status = "FALLBACK_USED"

        banned_after, other_after = validate_draft_content(
            subject=subject,
            body=body,
            lead=lead,
            playbook=playbook,
        )
        if banned_after:
            # Never allow drafts containing banned claims to reach DRAFT_READY.
            latency_ms = int((time.perf_counter() - start) * 1000)
            await write_execution_log(
                db,
                run_id=run_id,
                lead_id=lead.id,
                actor_id=actor_id,
                step_name="GENERATE_DRAFT",
                tool_input={"playbook_version": playbook["version"]},
                tool_output={
                    "rejected": True,
                    "violations": banned_after + other_after,
                },
                latency_ms=latency_ms,
                token_count=total_tokens,
                cost_usd=total_cost,
                status="FAILED",
                commit=True,
            )
            raise DraftValidationError(
                f"Draft rejected due to persistent banned claims: {banned_after}",
                violations=banned_after + other_after,
            )

        if other_after:
            subject, body = sanitize_non_banned_violations(
                subject=subject,
                body=body,
                lead=lead,
                playbook=playbook,
            )
            audit_status = "FALLBACK_USED"
        else:
            audit_status = "RETRY_RECOVERED"

    # Persist or replace OutreachDraft row
    existing_res = await db.execute(
        select(OutreachDraft).where(OutreachDraft.lead_id == lead.id)
    )
    draft = existing_res.scalar_one_or_none()
    word_count = len(body.split())
    if draft is None:
        draft = OutreachDraft(
            lead_id=lead.id,
            playbook_version=playbook["version"],
            subject=subject,
            body=body,
            word_count=word_count,
        )
        db.add(draft)
    else:
        draft.playbook_version = playbook["version"]
        draft.subject = subject
        draft.body = body
        draft.word_count = word_count
    await db.flush()

    latency_ms = int((time.perf_counter() - start) * 1000)
    updated_lead = await transition_lead(
        db,
        lead=lead,
        target_state="DRAFT_READY",
        run_id=run_id,
        actor_id=actor_id,
        tool_input={"playbook_version": playbook["version"], "pain_point": pain_point},
        tool_output={
            "draft_id": str(draft.id),
            "word_count": word_count,
            "playbook_version": draft.playbook_version,
        },
        latency_ms=latency_ms,
        token_count=total_tokens,
        cost_usd=total_cost,
        audit_status=audit_status,
        draft=draft,
        playbook_rules=playbook,
    )
    await db.refresh(draft)
    telemetry = {
        "first_attempt_passed": first_attempt_passed,
        "retries_used": retries_used,
        "repair_triggered": repair_triggered,
        "audit_status": audit_status,
        "latency_ms": latency_ms,
        "llm_latency_ms": llm_latency_ms,
    }
    return updated_lead, draft, telemetry


async def queue_lead_for_approval(
    db: AsyncSession,
    *,
    lead: Lead,
    draft: OutreachDraft,
    run_id: UUID,
    actor_id: UUID | None = None,
) -> Lead:
    """Transition DRAFT_READY -> PENDING_APPROVAL and halt unconditionally."""
    start = time.perf_counter()
    playbook = load_playbook()
    threshold = await get_high_value_threshold(db)
    latency_ms = int((time.perf_counter() - start) * 1000)
    return await transition_lead(
        db,
        lead=lead,
        target_state="PENDING_APPROVAL",
        run_id=run_id,
        actor_id=actor_id,
        tool_input={"draft_id": str(draft.id), "playbook_version": draft.playbook_version},
        tool_output={
            "queued": True,
            "requires_manager_approval": Decimal(str(lead.deal_value_usd)) >= threshold,
        },
        latency_ms=latency_ms,
        audit_status="SUCCESS",
        draft=draft,
        playbook_rules=playbook,
    )
