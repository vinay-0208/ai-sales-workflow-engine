"""Workflow 1: Lead ingestion, deduplication, and 3-tier waterfall enrichment."""

from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path
import time
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.engine.state_machine import transition_lead
from app.models import Lead, User
from app.schemas import LeadIngestPayload


class IngestOwnershipError(Exception):
    """Raised when a sales_rep attempts to assign or mutate another owner's lead."""


class InvalidOwnerError(Exception):
    """Raised when payload.owner_id does not reference an existing user."""


@lru_cache
def _load_company_directory(path_str: str) -> dict[str, dict]:
    path = Path(path_str)
    if not path.is_absolute():
        path = Path.cwd() / path
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return {k.lower(): v for k, v in data.items()}


def _heuristic_enrichment(company_domain: str, budget_tier: str) -> tuple[int, str]:
    """Tier 3 heuristic fallback based on TLD and budget tier."""
    domain = company_domain.lower().strip()
    tld = domain.rsplit(".", 1)[-1] if "." in domain else ""

    budget_defaults: dict[str, tuple[int, str]] = {
        "enterprise": (500, "Enterprise Technology"),
        "mid_market": (200, "Mid-Market Software"),
        "smb": (35, "SMB Services"),
        "unknown": (15, "General Business"),
    }
    company_size, industry = budget_defaults.get(
        budget_tier.lower(), (15, "General Business")
    )

    tld_industry_overrides: dict[str, str] = {
        "edu": "Higher Education",
        "gov": "Public Sector",
        "org": "Non-Profit & Healthcare",
        "ai": "AI & Machine Learning",
        "io": "Cloud Software",
        "dev": "Developer Tools",
    }
    if tld in tld_industry_overrides:
        industry = tld_industry_overrides[tld]

    return company_size, industry


async def ingest_lead(
    db: AsyncSession,
    *,
    payload: LeadIngestPayload,
    default_owner_id: UUID,
    actor_role: str = "sales_manager",
    commit: bool = True,
) -> tuple[Lead, bool]:
    """Validate and insert a lead, or deduplicate on email if already present."""
    normalized_email = str(payload.email).strip().lower()
    existing_res = await db.execute(
        select(Lead).where(Lead.email == normalized_email)
    )
    existing = existing_res.scalar_one_or_none()

    if existing is not None:
        if actor_role == "sales_rep" and existing.owner_id != default_owner_id:
            raise IngestOwnershipError(
                "Access denied: sales_rep cannot mutate another owner's lead via deduplication"
            )
        increment = payload.pricing_page_visits if payload.pricing_page_visits > 0 else 1
        existing.pricing_page_visits = (existing.pricing_page_visits or 0) + increment
        if payload.inquiry_notes and payload.inquiry_notes.strip():
            ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            sep = "\n" if existing.inquiry_notes else ""
            existing.inquiry_notes = (
                f"{existing.inquiry_notes}{sep}[{ts}] {payload.inquiry_notes.strip()}"
            )
        existing.updated_at = datetime.now(timezone.utc)
        await db.flush()
        if commit:
            await db.commit()
            await db.refresh(existing)
        return existing, True

    target_owner_id = default_owner_id
    if payload.owner_id is not None and payload.owner_id != default_owner_id:
        if actor_role != "sales_manager":
            raise IngestOwnershipError(
                "Access denied: sales_rep cannot assign leads to another owner"
            )
        owner_exists = (
            await db.execute(select(User.id).where(User.id == payload.owner_id))
        ).scalar_one_or_none()
        if owner_exists is None:
            raise InvalidOwnerError(f"owner_id '{payload.owner_id}' does not exist")
        target_owner_id = payload.owner_id

    lead = Lead(
        owner_id=target_owner_id,
        email=normalized_email,
        full_name=payload.full_name.strip(),
        company_domain=payload.company_domain.strip().lower(),
        budget_tier=payload.budget_tier,
        pricing_page_visits=payload.pricing_page_visits,
        inquiry_notes=payload.inquiry_notes.strip(),
        deal_value_usd=payload.deal_value_usd,
        state="NEW",
        crm_synced=False,
    )
    db.add(lead)
    await db.flush()
    if commit:
        await db.commit()
        await db.refresh(lead)
    return lead, False


async def enrich_lead(
    db: AsyncSession,
    *,
    lead: Lead,
    run_id: UUID,
    actor_id: UUID | None = None,
) -> Lead:
    """Execute 3-tier waterfall enrichment and transition NEW -> ENRICHED."""
    start = time.perf_counter()
    domain = lead.company_domain.strip().lower()
    lead.company_domain = domain

    company_size: int | None = None
    industry: str | None = None
    waterfall_tier = "tier_3_heuristic"

    # Tier 1: Internal PostgreSQL domain cache from previously enriched leads
    cache_res = await db.execute(
        select(Lead.company_size, Lead.industry)
        .where(
            Lead.company_domain == domain,
            Lead.id != lead.id,
            Lead.company_size.is_not(None),
            Lead.industry.is_not(None),
        )
        .limit(1)
    )
    cached_row = cache_res.first()
    if cached_row is not None:
        company_size, industry = int(cached_row[0]), str(cached_row[1])
        waterfall_tier = "tier_1_db_cache"

    # Tier 2: Local deterministic domain-directory JSON lookup
    if company_size is None or industry is None:
        directory = _load_company_directory(get_settings().company_directory_path)
        entry = directory.get(domain)
        if entry is not None:
            company_size = int(entry["company_size"])
            industry = str(entry["industry"])
            waterfall_tier = "tier_2_directory_json"

    # Tier 3: Heuristic fallback based on TLD and budget tier
    if company_size is None or industry is None:
        company_size, industry = _heuristic_enrichment(domain, lead.budget_tier)
        waterfall_tier = "tier_3_heuristic"

    lead.company_size = company_size
    lead.industry = industry

    latency_ms = int((time.perf_counter() - start) * 1000)
    return await transition_lead(
        db,
        lead=lead,
        target_state="ENRICHED",
        run_id=run_id,
        actor_id=actor_id,
        tool_input={"email": lead.email, "company_domain": domain},
        tool_output={
            "waterfall_tier": waterfall_tier,
            "company_size": company_size,
            "industry": industry,
        },
        latency_ms=latency_ms,
        audit_status="SUCCESS",
    )
