"""Idempotent demo seed script for the AI Sales Operations Workflow Engine.

Creates (if not already present):
  - 1 sales_rep user:     rep@salesops.com / RepPass123!
  - 1 sales_manager user: manager@salesops.com / MgrPass123!
  - Active ScoringConfig (id=1)
  - 5 diverse sample leads spanning high-value (>= $25k), rep-approvable, NEW,
    stalled (>4h), and low-intent/FALLBACK_USED scenarios for immediate UI demos.

Usage:
    .venv\\Scripts\\python.exe -m scripts.seed_demo
"""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select

from app.auth.jwt_handler import hash_password
from app.database import async_session_factory
from app.engine.drafting import generate_draft_for_lead, queue_lead_for_approval
from app.engine.enrichment import enrich_lead, ingest_lead
from app.engine.scoring import get_or_create_scoring_config, score_lead
from app.llm.client import LLMCallResult, LLMClient
from app.models import Lead, User
from app.schemas import IntentExtractionResult, LeadIngestPayload


class _LowConfidenceDemoClient(LLMClient):
    """Triggers FALLBACK_USED deterministically for one demo lead so UI displays fallback state."""

    async def extract_intent(self, **kwargs) -> LLMCallResult[IntentExtractionResult]:
        return LLMCallResult(
            data=IntentExtractionResult(
                urgency_level="low",
                buying_timeline_days=240,
                primary_pain_point="early exploratory inquiry",
                intent_score=8.0,
                confidence=0.44,
                reasoning="Ambiguous note triggered deterministic confidence fallback.",
            ),
            latency_ms=11,
            token_count=85,
            cost_usd=Decimal("0.000000"),
            retries_used=0,
            provider="mock",
            model="mock",
        )


DEMO_LEADS: list[dict] = [
    {
        "payload": LeadIngestPayload(
            email="elena.vance@globalfin.com",
            full_name="Elena Vance",
            company_domain="globalfin.com",
            budget_tier="enterprise",
            pricing_page_visits=7,
            inquiry_notes="Urgent Q4 procurement review for enterprise CRM migration; budget approved and live demo requested.",
            deal_value_usd=Decimal("145000.00"),
        ),
        "run_workflow": True,
        "stalled_hours": 0,
        "force_fallback": False,
    },
    {
        "payload": LeadIngestPayload(
            email="marcus.thorne@veritasbank.com",
            full_name="Marcus Thorne",
            company_domain="veritasbank.com",
            budget_tier="enterprise",
            pricing_page_visits=5,
            inquiry_notes="Evaluating enterprise pricing and SSO security architecture for Q4 migration.",
            deal_value_usd=Decimal("68000.00"),
        ),
        "run_workflow": False,  # Stays in NEW so user can click 'Run Workflow' in the UI
        "stalled_hours": 0,
        "force_fallback": False,
    },
    {
        "payload": LeadIngestPayload(
            email="chloe.martin@brightpath.io",
            full_name="Chloe Martin",
            company_domain="brightpath.io",
            budget_tier="mid_market",
            pricing_page_visits=4,
            inquiry_notes="Need pricing and demo for Q4 sales workflow rollout across 40 reps.",
            deal_value_usd=Decimal("18500.00"),
        ),
        "run_workflow": True,  # Rep can edit & approve directly (< $25k)
        "stalled_hours": 0,
        "force_fallback": False,
    },
    {
        "payload": LeadIngestPayload(
            email="tessa.novak@foundryops.dev",
            full_name="Tessa Novak",
            company_domain="foundryops.dev",
            budget_tier="mid_market",
            pricing_page_visits=3,
            inquiry_notes="Requesting pricing and technical demo for automated outreach governance.",
            deal_value_usd=Decimal("28000.00"),
        ),
        "run_workflow": True,
        "stalled_hours": 6,  # Appears in Daily Digest -> Stalled in Approval (>4h)
        "force_fallback": False,
    },
    {
        "payload": LeadIngestPayload(
            email="alex.turner@solofreelance.net",
            full_name="Alex Turner",
            company_domain="solofreelance.net",
            budget_tier="unknown",
            pricing_page_visits=1,
            inquiry_notes="Just browsing pricing ideas for a solo consultancy next year.",
            deal_value_usd=Decimal("1500.00"),
        ),
        "run_workflow": True,  # Demonstrates Low Intent / Nurture + FALLBACK_USED badge
        "stalled_hours": 0,
        "force_fallback": True,
    },
]


async def _get_or_create_user(db, *, email: str, password: str, role: str) -> User:
    res = await db.execute(select(User).where(User.email == email))
    user = res.scalar_one_or_none()
    if user is not None:
        return user
    user = User(email=email, password_hash=hash_password(password), role=role)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def seed_demo_data() -> None:
    llm_client = LLMClient(provider="mock", max_retries=2)
    fallback_client = _LowConfidenceDemoClient(provider="mock", max_retries=2)

    async with async_session_factory() as db:
        rep = await _get_or_create_user(
            db,
            email="rep@salesops.com",
            password="RepPass123!",
            role="sales_rep",
        )
        manager = await _get_or_create_user(
            db,
            email="manager@salesops.com",
            password="MgrPass123!",
            role="sales_manager",
        )
        await get_or_create_scoring_config(db)

        created_leads = 0
        skipped_leads = 0

        for spec in DEMO_LEADS:
            payload: LeadIngestPayload = spec["payload"]
            existing = (
                await db.execute(select(Lead).where(Lead.email == str(payload.email).lower()))
            ).scalar_one_or_none()
            if existing is not None:
                skipped_leads += 1
                continue

            lead, _ = await ingest_lead(db, payload=payload, default_owner_id=rep.id)
            created_leads += 1

            if spec["run_workflow"]:
                run_id = uuid4()
                lead = await enrich_lead(db, lead=lead, run_id=run_id, actor_id=rep.id)
                client_for_score = fallback_client if spec["force_fallback"] else llm_client
                lead, _ = await score_lead(
                    db,
                    lead=lead,
                    run_id=run_id,
                    actor_id=rep.id,
                    llm_client=client_for_score,
                )
                lead, draft, _ = await generate_draft_for_lead(
                    db,
                    lead=lead,
                    run_id=run_id,
                    actor_id=rep.id,
                    llm_client=llm_client,
                )
                lead = await queue_lead_for_approval(
                    db, lead=lead, draft=draft, run_id=run_id, actor_id=rep.id
                )

                if spec["stalled_hours"] > 0:
                    lead.updated_at = datetime.now(timezone.utc) - timedelta(
                        hours=spec["stalled_hours"]
                    )
                    await db.commit()

        print(
            f"Demo seed complete: rep={rep.email}, manager={manager.email}, "
            f"leads_created={created_leads}, leads_existing={skipped_leads}"
        )


if __name__ == "__main__":
    asyncio.run(seed_demo_data())
