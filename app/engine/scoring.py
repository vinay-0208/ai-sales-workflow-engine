"""Workflow 2: Hybrid Lead Scoring (deterministic rules + LLM intent + deterministic fallback)."""

from decimal import Decimal
import re
import time
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.engine.state_machine import transition_lead
from app.llm.client import LLMClient, LLMClientError, get_llm_client
from app.models import Lead, ScoringConfig

BUDGET_POINTS: dict[str, float] = {
    "enterprise": 25.0,
    "mid_market": 15.0,
    "smb": 8.0,
    "unknown": 0.0,
}

FALLBACK_INTENT_KEYWORDS: tuple[str, ...] = (
    "pricing",
    "enterprise",
    "migration",
    "demo",
    "urgent",
    "q4",
    "procurement",
)


async def get_or_create_scoring_config(db: AsyncSession) -> ScoringConfig:
    res = await db.execute(select(ScoringConfig).where(ScoringConfig.id == 1))
    cfg = res.scalar_one_or_none()
    if cfg is not None:
        return cfg

    settings = get_settings()
    cfg = ScoringConfig(
        id=1,
        weights=dict(settings.default_weights),
        confidence_threshold=settings.default_confidence_threshold,
        high_value_deal_usd=settings.default_high_value_deal_usd,
    )
    db.add(cfg)
    await db.commit()
    await db.refresh(cfg)
    return cfg


def compute_deterministic_points(
    lead: Lead, weights: dict[str, float]
) -> dict[str, float]:
    budget_mult = float(weights.get("budget_multiplier", 1.0))
    headcount_mult = float(weights.get("headcount_multiplier", 1.0))
    visits_mult = float(weights.get("visits_multiplier", 1.0))

    budget_base = BUDGET_POINTS.get((lead.budget_tier or "unknown").lower(), 0.0)
    budget_pts = round(budget_base * budget_mult, 2)

    size = lead.company_size or 0
    if size >= 500:
        headcount_base = 20.0
    elif size >= 100:
        headcount_base = 14.0
    elif size >= 20:
        headcount_base = 8.0
    else:
        headcount_base = 3.0
    headcount_pts = round(headcount_base * headcount_mult, 2)

    visits_base = float(min(max(lead.pricing_page_visits or 0, 0) * 3, 15))
    visits_pts = round(visits_base * visits_mult, 2)

    return {
        "budget_pts": budget_pts,
        "headcount_pts": headcount_pts,
        "visits_pts": visits_pts,
    }


def compute_deterministic_keyword_fallback(
    inquiry_notes: str,
) -> tuple[float, float, list[str], str]:
    """Deterministic keyword fallback: +6.0 per distinct match up to 30.0, confidence=1.0."""
    notes_lower = (inquiry_notes or "").lower()
    matched: list[str] = []
    for token in FALLBACK_INTENT_KEYWORDS:
        if re.search(rf"\b{re.escape(token)}\b", notes_lower):
            matched.append(token)
    score = round(min(len(matched) * 6.0, 30.0), 2)
    rationale = (
        f"Deterministic keyword fallback matched {len(matched)} high-intent token(s): "
        f"{', '.join(matched) if matched else 'none'}."
    )
    return score, 1.0, matched, rationale


async def score_lead(
    db: AsyncSession,
    *,
    lead: Lead,
    run_id: UUID,
    actor_id: UUID | None = None,
    llm_client: LLMClient | None = None,
) -> tuple[Lead, dict[str, Any]]:
    """Compute hybrid lead score and transition ENRICHED -> SCORED."""
    start = time.perf_counter()
    cfg = await get_or_create_scoring_config(db)
    det = compute_deterministic_points(lead, cfg.weights)
    client = llm_client or get_llm_client()

    token_count = 0
    cost_usd = Decimal("0.000000")
    first_attempt_passed = True
    retries_used = 0
    audit_status = "SUCCESS"
    llm_latency_ms = 0
    fallback_reason: str | None = None

    intent_pts: float
    confidence: float
    source: str
    rationale: str
    primary_pain_point = "sales operations workflow optimization"

    try:
        llm_res = await client.extract_intent(
            inquiry_notes=lead.inquiry_notes,
            company_domain=lead.company_domain,
            budget_tier=lead.budget_tier,
            pricing_page_visits=lead.pricing_page_visits,
        )
        token_count = llm_res.token_count
        cost_usd = llm_res.cost_usd
        retries_used = llm_res.retries_used
        first_attempt_passed = llm_res.first_attempt_passed
        llm_latency_ms = llm_res.latency_ms

        if llm_res.data.confidence < cfg.confidence_threshold:
            fb_score, fb_conf, matched, fb_rationale = compute_deterministic_keyword_fallback(
                lead.inquiry_notes
            )
            intent_pts = fb_score
            confidence = fb_conf
            source = "fallback"
            fallback_reason = "low_confidence"
            rationale = (
                f"LLM confidence {llm_res.data.confidence:.2f} < threshold "
                f"{cfg.confidence_threshold:.2f}; {fb_rationale}"
            )
            primary_pain_point = (
                f"high-intent inquiry ({', '.join(matched[:2])})"
                if matched
                else llm_res.data.primary_pain_point
            )
            audit_status = "FALLBACK_USED"
        else:
            intent_pts = round(float(llm_res.data.intent_score), 2)
            confidence = round(float(llm_res.data.confidence), 4)
            source = "llm"
            rationale = llm_res.data.reasoning
            primary_pain_point = llm_res.data.primary_pain_point
            audit_status = "RETRY_RECOVERED" if retries_used > 0 else "SUCCESS"
    except LLMClientError as exc:
        fb_score, fb_conf, matched, fb_rationale = compute_deterministic_keyword_fallback(
            lead.inquiry_notes
        )
        intent_pts = fb_score
        confidence = fb_conf
        source = "fallback"
        fallback_reason = "llm_error"
        llm_latency_ms = exc.latency_ms
        rationale = f"LLM error ({exc}); {fb_rationale}"
        primary_pain_point = (
            f"high-intent inquiry ({', '.join(matched[:2])})"
            if matched
            else "sales operations workflow optimization"
        )
        audit_status = "FALLBACK_USED"
        first_attempt_passed = False
        retries_used = exc.retries_used

    raw_total = det["budget_pts"] + det["headcount_pts"] + det["visits_pts"] + intent_pts
    total_score = round(min(max(raw_total, 0.0), 100.0), 2)

    breakdown: dict[str, Any] = {
        "budget_pts": det["budget_pts"],
        "headcount_pts": det["headcount_pts"],
        "visits_pts": det["visits_pts"],
        "intent_pts": intent_pts,
        "source": source,
        "rationale": rationale,
        "confidence": confidence,
        "primary_pain_point": primary_pain_point,
    }

    lead.total_score = total_score
    lead.score_breakdown = breakdown

    latency_ms = int((time.perf_counter() - start) * 1000)
    updated_lead = await transition_lead(
        db,
        lead=lead,
        target_state="SCORED",
        run_id=run_id,
        actor_id=actor_id,
        tool_input={
            "budget_tier": lead.budget_tier,
            "company_size": lead.company_size,
            "pricing_page_visits": lead.pricing_page_visits,
            "confidence_threshold": cfg.confidence_threshold,
        },
        tool_output={
            "total_score": total_score,
            "score_breakdown": breakdown,
            "retries_used": retries_used,
        },
        latency_ms=latency_ms,
        token_count=token_count,
        cost_usd=cost_usd,
        audit_status=audit_status,
    )
    telemetry = {
        "first_attempt_passed": first_attempt_passed,
        "retries_used": retries_used,
        "audit_status": audit_status,
        "latency_ms": latency_ms,
        "llm_latency_ms": llm_latency_ms,
        "fallback_reason": fallback_reason,
    }
    return updated_lead, telemetry
