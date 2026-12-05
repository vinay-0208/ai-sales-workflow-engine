"""End-of-day pipeline digest grouped by risk tier with exact next actions."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.rbac import get_high_value_threshold
from app.models import Lead
from app.schemas import DailyDigestResponse, DigestLeadItem


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _next_action_for_lead(
    lead: Lead, *, is_stalled: bool, high_value_threshold: Decimal
) -> str:
    deal_val = Decimal(str(lead.deal_value_usd))
    if is_stalled:
        if deal_val >= high_value_threshold:
            return "Escalate to sales_manager for immediate HITL approval (>4h stalled, high-value deal)"
        return "Prompt lead owner to approve or reject outreach draft (>4h stalled)"
    if lead.state == "PENDING_APPROVAL":
        if deal_val >= high_value_threshold:
            return f"Route to sales_manager approval queue (deal >= ${high_value_threshold:,.0f})"
        return "Review and approve outreach draft in HITL queue"
    if lead.state in ("NEW", "ENRICHED", "SCORED", "DRAFT_READY"):
        return "Trigger POST /leads/{id}/run to advance workflow to PENDING_APPROVAL"
    return "Enroll in low-touch automated nurture cadence"


def _to_digest_item(lead: Lead, *, next_action: str) -> DigestLeadItem:
    return DigestLeadItem(
        lead_id=lead.id,
        email=lead.email,
        full_name=lead.full_name,
        company_domain=lead.company_domain,
        state=lead.state,
        total_score=lead.total_score,
        deal_value_usd=Decimal(str(lead.deal_value_usd)),
        next_action=next_action,
    )


def _render_markdown(
    *,
    generated_at: datetime,
    high_priority: list[DigestLeadItem],
    stalled: list[DigestLeadItem],
    low_intent: list[DigestLeadItem],
) -> str:
    lines = [
        f"# Daily Sales Ops Pipeline Digest ({generated_at.strftime('%Y-%m-%d %H:%M UTC')})",
        "",
        f"## 1. High Priority / High Value ({len(high_priority)})",
    ]
    if not high_priority:
        lines.append("- None")
    else:
        for item in high_priority:
            score_str = f"{item.total_score:.1f}" if item.total_score is not None else "N/A"
            lines.append(
                f"- **{item.full_name}** (`{item.company_domain}`) | State: `{item.state}` | "
                f"Score: {score_str} | Deal: ${item.deal_value_usd:,.2f} -> _{item.next_action}_"
            )

    lines.extend(["", f"## 2. Stalled in Approval > 4h ({len(stalled)})"])
    if not stalled:
        lines.append("- None")
    else:
        for item in stalled:
            score_str = f"{item.total_score:.1f}" if item.total_score is not None else "N/A"
            lines.append(
                f"- **{item.full_name}** (`{item.company_domain}`) | Score: {score_str} | "
                f"Deal: ${item.deal_value_usd:,.2f} -> _{item.next_action}_"
            )

    lines.extend(["", f"## 3. Low Intent / Nurture ({len(low_intent)})"])
    if not low_intent:
        lines.append("- None")
    else:
        for item in low_intent:
            score_str = f"{item.total_score:.1f}" if item.total_score is not None else "N/A"
            lines.append(
                f"- **{item.full_name}** (`{item.company_domain}`) | State: `{item.state}` | "
                f"Score: {score_str} -> _{item.next_action}_"
            )

    return "\n".join(lines)


async def generate_daily_digest(
    db: AsyncSession,
    *,
    owner_id: UUID | None = None,
    now: datetime | None = None,
) -> DailyDigestResponse:
    current_time = now or datetime.now(timezone.utc)
    stalled_cutoff = current_time - timedelta(hours=4)
    high_value_threshold = await get_high_value_threshold(db)

    stmt = (
        select(Lead)
        .where(Lead.state.notin_(("EXECUTED", "REJECTED")))
        .order_by(Lead.total_score.desc().nullslast(), Lead.deal_value_usd.desc())
    )
    if owner_id is not None:
        stmt = stmt.where(Lead.owner_id == owner_id)

    res = await db.execute(stmt)
    active_leads = list(res.scalars().all())

    high_priority: list[DigestLeadItem] = []
    stalled: list[DigestLeadItem] = []
    low_intent: list[DigestLeadItem] = []

    for lead in active_leads:
        updated_utc = _ensure_utc(lead.updated_at) if lead.updated_at else current_time
        is_stalled = lead.state == "PENDING_APPROVAL" and updated_utc < stalled_cutoff
        is_high = (
            (lead.total_score is not None and lead.total_score >= 75.0)
            or Decimal(str(lead.deal_value_usd)) >= high_value_threshold
        )
        is_low = lead.total_score is not None and lead.total_score < 50.0

        if is_high:
            high_priority.append(
                _to_digest_item(
                    lead,
                    next_action=_next_action_for_lead(
                        lead,
                        is_stalled=is_stalled,
                        high_value_threshold=high_value_threshold,
                    ),
                )
            )
        if is_stalled:
            stalled.append(
                _to_digest_item(
                    lead,
                    next_action=_next_action_for_lead(
                        lead,
                        is_stalled=True,
                        high_value_threshold=high_value_threshold,
                    ),
                )
            )
        if is_low and not is_high:
            low_intent.append(
                _to_digest_item(lead, next_action="Enroll in low-touch automated nurture cadence")
            )

    markdown = _render_markdown(
        generated_at=current_time,
        high_priority=high_priority,
        stalled=stalled,
        low_intent=low_intent,
    )
    return DailyDigestResponse(
        generated_at=current_time,
        high_priority_high_value=high_priority,
        stalled_in_approval=stalled,
        low_intent_nurture=low_intent,
        markdown_digest=markdown,
    )
