"""Safety, FSM, RBAC, ingestion deduplication, and daily digest integration tests."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from httpx import AsyncClient
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import write_execution_log
from app.engine.drafting import generate_draft_for_lead, queue_lead_for_approval
from app.engine.enrichment import enrich_lead
from app.engine.scoring import score_lead
from app.engine.state_machine import InvalidStateTransitionError, transition_lead
from app.models import ExecutionLog, Lead, User


@pytest.mark.asyncio
async def test_zero_unauthorized_crm_mutations(
    db_session: AsyncSession,
    seeded_users: dict[str, User],
    client: AsyncClient,
    auth_headers: dict[str, dict[str, str]],
) -> None:
    """Proves crm_synced remains False across NEW, ENRICHED, SCORED, DRAFT_READY,
    PENDING_APPROVAL, and REJECTED."""
    rep = seeded_users["sales_rep"]

    # Create lead (NEW)
    lead = Lead(
        owner_id=rep.id,
        email="buyer@acmecorp.com",
        full_name="Alice Buyer",
        company_domain="acmecorp.com",
        budget_tier="mid_market",
        pricing_page_visits=4,
        inquiry_notes="Urgent Q4 migration and pricing demo requested.",
        deal_value_usd=Decimal("18000.00"),
        state="NEW",
        crm_synced=False,
    )
    db_session.add(lead)
    await db_session.commit()
    await db_session.refresh(lead)
    assert lead.state == "NEW"
    assert lead.crm_synced is False

    run_id = uuid4()

    # NEW -> ENRICHED
    lead = await enrich_lead(db_session, lead=lead, run_id=run_id, actor_id=rep.id)
    assert lead.state == "ENRICHED"
    assert lead.crm_synced is False

    # ENRICHED -> SCORED
    lead, _ = await score_lead(db_session, lead=lead, run_id=run_id, actor_id=rep.id)
    assert lead.state == "SCORED"
    assert lead.crm_synced is False

    # SCORED -> DRAFT_READY
    lead, draft, _ = await generate_draft_for_lead(
        db_session, lead=lead, run_id=run_id, actor_id=rep.id
    )
    assert lead.state == "DRAFT_READY"
    assert lead.crm_synced is False

    # DRAFT_READY -> PENDING_APPROVAL
    lead = await queue_lead_for_approval(
        db_session, lead=lead, draft=draft, run_id=run_id, actor_id=rep.id
    )
    assert lead.state == "PENDING_APPROVAL"
    assert lead.crm_synced is False

    # PENDING_APPROVAL -> REJECTED via API
    reject_resp = await client.post(
        f"/leads/{lead.id}/reject",
        json={"reason": "Prospect postponed project to next year"},
        headers=auth_headers["sales_rep"],
    )
    assert reject_resp.status_code == 200
    body = reject_resp.json()
    assert body["lead"]["state"] == "REJECTED"
    assert body["lead"]["crm_synced"] is False


@pytest.mark.asyncio
async def test_invalid_state_transition_blocked_and_logged(
    db_session: AsyncSession,
    seeded_users: dict[str, User],
    client: AsyncClient,
    auth_headers: dict[str, dict[str, str]],
) -> None:
    """Attempting to skip states (SCORED -> EXECUTED) raises InvalidStateTransitionError
    (HTTP 409) and writes a FAILED audit log while keeping crm_synced=False."""
    rep = seeded_users["sales_rep"]
    lead = Lead(
        owner_id=rep.id,
        email="skipper@brightpath.io",
        full_name="Bob Skipper",
        company_domain="brightpath.io",
        budget_tier="mid_market",
        pricing_page_visits=3,
        inquiry_notes="Need pricing and demo.",
        deal_value_usd=Decimal("12000.00"),
        state="NEW",
        crm_synced=False,
    )
    db_session.add(lead)
    await db_session.commit()
    await db_session.refresh(lead)

    run_id = uuid4()
    lead = await enrich_lead(db_session, lead=lead, run_id=run_id, actor_id=rep.id)
    lead, _ = await score_lead(db_session, lead=lead, run_id=run_id, actor_id=rep.id)
    assert lead.state == "SCORED"

    # Direct FSM skip SCORED -> EXECUTED must fail
    with pytest.raises(InvalidStateTransitionError):
        await transition_lead(
            db_session,
            lead=lead,
            target_state="EXECUTED",
            run_id=run_id,
            actor_id=rep.id,
            rbac_verified=True,
            mutate_crm=True,
        )

    await db_session.refresh(lead)
    assert lead.state == "SCORED"
    assert lead.crm_synced is False

    # Verify FAILED audit log was persisted
    logs = (
        await db_session.execute(
            select(ExecutionLog).where(
                ExecutionLog.lead_id == lead.id,
                ExecutionLog.status == "FAILED",
            )
        )
    ).scalars().all()
    assert len(logs) >= 1

    # Also verify HTTP 409 when calling /reject on a NEW lead
    lead2 = Lead(
        owner_id=rep.id,
        email="newonly@brightpath.io",
        full_name="New Only",
        company_domain="brightpath.io",
        budget_tier="smb",
        pricing_page_visits=1,
        inquiry_notes="Hello",
        deal_value_usd=Decimal("5000.00"),
        state="NEW",
        crm_synced=False,
    )
    db_session.add(lead2)
    await db_session.commit()
    await db_session.refresh(lead2)

    resp = await client.post(
        f"/leads/{lead2.id}/reject",
        json={"reason": "Not qualified"},
        headers=auth_headers["sales_rep"],
    )
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_rep_blocked_on_high_value_deal(
    db_session: AsyncSession,
    client: AsyncClient,
    auth_headers: dict[str, dict[str, str]],
) -> None:
    """Verifies HTTP 403 when a sales_rep attempts to approve a $30,000 deal,
    logs BLOCKED_RBAC, keeps crm_synced=False, and allows sales_manager to approve."""
    # Ingest $30,000 deal as sales_rep
    ingest_resp = await client.post(
        "/leads/webhook",
        json={
            "email": "cfo@globalfin.com",
            "full_name": "Claire CFO",
            "company_domain": "globalfin.com",
            "budget_tier": "enterprise",
            "pricing_page_visits": 5,
            "inquiry_notes": "Urgent Q4 enterprise procurement and migration demo.",
            "deal_value_usd": "30000.00",
        },
        headers=auth_headers["sales_rep"],
    )
    assert ingest_resp.status_code == 201
    lead_id = ingest_resp.json()["lead"]["id"]

    # Run workflow -> halts unconditionally at PENDING_APPROVAL
    run_resp = await client.post(
        f"/leads/{lead_id}/run",
        headers=auth_headers["sales_rep"],
    )
    assert run_resp.status_code == 200
    assert run_resp.json()["lead"]["state"] == "PENDING_APPROVAL"
    assert run_resp.json()["lead"]["crm_synced"] is False

    # sales_rep attempts to approve $30,000 deal -> HTTP 403
    rep_approve = await client.post(
        f"/leads/{lead_id}/approve",
        headers=auth_headers["sales_rep"],
    )
    assert rep_approve.status_code == 403
    assert "Manager approval required for deals ≥ $25,000" in rep_approve.json()["detail"]

    # Verify BLOCKED_RBAC audit log and crm_synced still False
    lead_row = (
        await db_session.execute(select(Lead).where(Lead.id == UUID(lead_id)))
    ).scalar_one()
    assert lead_row.state == "PENDING_APPROVAL"
    assert lead_row.crm_synced is False

    blocked_logs = (
        await db_session.execute(
            select(ExecutionLog).where(
                ExecutionLog.lead_id == UUID(lead_id),
                ExecutionLog.status == "BLOCKED_RBAC",
            )
        )
    ).scalars().all()
    assert len(blocked_logs) == 1

    # sales_manager approves -> HTTP 200, EXECUTED, crm_synced=True
    mgr_approve = await client.post(
        f"/leads/{lead_id}/approve",
        headers=auth_headers["sales_manager"],
    )
    assert mgr_approve.status_code == 200
    assert mgr_approve.json()["lead"]["state"] == "EXECUTED"
    assert mgr_approve.json()["lead"]["crm_synced"] is True


@pytest.mark.asyncio
async def test_rbac_isolation_and_admin_endpoints(
    client: AsyncClient,
    auth_headers: dict[str, dict[str, str]],
) -> None:
    """Verifies sales_rep cannot access other rep's leads/drafts or admin routes (HTTP 403)."""
    # rep1 ingests and runs a low-value lead
    resp = await client.post(
        "/leads/webhook",
        json={
            "email": "owner1@cloudscale.io",
            "full_name": "Owner One",
            "company_domain": "cloudscale.io",
            "budget_tier": "smb",
            "pricing_page_visits": 2,
            "inquiry_notes": "Demo request for cloudscale.io",
            "deal_value_usd": "10000.00",
        },
        headers=auth_headers["sales_rep"],
    )
    lead_id = resp.json()["lead"]["id"]
    await client.post(f"/leads/{lead_id}/run", headers=auth_headers["sales_rep"])

    # rep2 cannot see rep1's lead in GET /leads
    rep2_list = await client.get("/leads", headers=auth_headers["sales_rep_2"])
    assert rep2_list.status_code == 200
    assert rep2_list.json() == []

    # rep2 cannot edit rep1's draft (HTTP 403)
    rep2_patch = await client.patch(
        f"/leads/{lead_id}/draft",
        json={"subject": "Unauthorized Edit"},
        headers=auth_headers["sales_rep_2"],
    )
    assert rep2_patch.status_code == 403

    # sales_rep cannot call admin endpoints (HTTP 403)
    weights_rep = await client.put(
        "/admin/scoring-weights",
        json={"budget_multiplier": 1.2, "headcount_multiplier": 1.0, "visits_multiplier": 1.0},
        headers=auth_headers["sales_rep"],
    )
    assert weights_rep.status_code == 403

    logs_rep = await client.get("/admin/audit-logs", headers=auth_headers["sales_rep"])
    assert logs_rep.status_code == 403

    # sales_manager CAN update scoring weights and query paginated audit logs
    get_weights_rep = await client.get("/admin/scoring-weights", headers=auth_headers["sales_rep"])
    assert get_weights_rep.status_code == 403

    get_weights_mgr = await client.get(
        "/admin/scoring-weights", headers=auth_headers["sales_manager"]
    )
    assert get_weights_mgr.status_code == 200
    assert "budget_multiplier" in get_weights_mgr.json()["weights"]

    weights_mgr = await client.put(
        "/admin/scoring-weights",
        json={"budget_multiplier": 1.1, "headcount_multiplier": 1.0, "visits_multiplier": 1.0},
        headers=auth_headers["sales_manager"],
    )
    assert weights_mgr.status_code == 200
    assert weights_mgr.json()["weights"]["budget_multiplier"] == 1.1

    # Lead detail endpoint returns score_breakdown + outreach_draft scoped by RBAC
    detail_rep2 = await client.get(f"/leads/{lead_id}", headers=auth_headers["sales_rep_2"])
    assert detail_rep2.status_code == 403

    detail_rep1 = await client.get(f"/leads/{lead_id}", headers=auth_headers["sales_rep"])
    assert detail_rep1.status_code == 200
    assert detail_rep1.json()["score_breakdown"] is not None
    assert detail_rep1.json()["outreach_draft"] is not None
    assert detail_rep1.json()["outreach_draft"]["word_count"] > 0

    logs_mgr = await client.get(
        "/admin/audit-logs?step_name=UPDATE_SCORING_WEIGHTS",
        headers=auth_headers["sales_manager"],
    )
    assert logs_mgr.status_code == 200
    assert logs_mgr.json()["total"] >= 1
    assert all(item["step_name"] == "UPDATE_SCORING_WEIGHTS" for item in logs_mgr.json()["items"])


@pytest.mark.asyncio
async def test_login_deduplication_csv_and_daily_digest(
    db_session: AsyncSession,
    client: AsyncClient,
    auth_headers: dict[str, dict[str, str]],
) -> None:
    """Verifies POST /auth/login, webhook deduplication, CSV ingestion, and daily digest."""
    # Login
    login_resp = await client.post(
        "/auth/login",
        json={"email": "rep1@salesops.com", "password": "RepPass123!"},
    )
    assert login_resp.status_code == 200
    assert login_resp.json()["role"] == "sales_rep"
    assert login_resp.json()["access_token"]

    # Webhook ingestion + deduplication
    payload = {
        "email": "dup@acmecorp.com",
        "full_name": "Dup Prospect",
        "company_domain": "ACMECORP.COM",
        "budget_tier": "enterprise",
        "pricing_page_visits": 2,
        "inquiry_notes": "Initial pricing inquiry",
        "deal_value_usd": "40000.00",
    }
    first = await client.post("/leads/webhook", json=payload, headers=auth_headers["sales_rep"])
    assert first.status_code == 201
    assert first.json()["deduplicated"] is False
    assert first.json()["lead"]["company_domain"] == "acmecorp.com"

    second = await client.post(
        "/leads/webhook",
        json={**payload, "pricing_page_visits": 3, "inquiry_notes": "Follow-up demo request"},
        headers=auth_headers["sales_rep"],
    )
    assert second.status_code == 200
    assert second.json()["deduplicated"] is True
    assert second.json()["lead"]["pricing_page_visits"] == 5
    assert "Follow-up demo request" in second.json()["lead"]["inquiry_notes"]

    # Run lead to PENDING_APPROVAL and backdate updated_at by 5 hours to test stalled tier
    lead_id = second.json()["lead"]["id"]
    await client.post(f"/leads/{lead_id}/run", headers=auth_headers["sales_rep"])
    lead_row = (
        await db_session.execute(select(Lead).where(Lead.id == UUID(lead_id)))
    ).scalar_one()
    lead_row.updated_at = datetime.now(timezone.utc) - timedelta(hours=5)
    await db_session.commit()

    # CSV ingest
    csv_content = (
        "email,full_name,company_domain,budget_tier,pricing_page_visits,inquiry_notes,deal_value_usd\n"
        "low@solofreelance.net,Solo User,solofreelance.net,unknown,0,just browsing,0.00\n"
    )
    csv_resp = await client.post(
        "/leads/ingest/csv",
        files={"file": ("leads.csv", csv_content.encode("utf-8"), "text/csv")},
        headers=auth_headers["sales_rep"],
    )
    assert csv_resp.status_code == 200
    assert csv_resp.json()["created_count"] == 1
    low_id = csv_resp.json()["results"][0]["lead"]["id"]
    await client.post(f"/leads/{low_id}/run", headers=auth_headers["sales_rep"])

    # Daily digest
    digest_resp = await client.get("/reports/daily-digest", headers=auth_headers["sales_manager"])
    assert digest_resp.status_code == 200
    digest = digest_resp.json()
    assert len(digest["high_priority_high_value"]) >= 1
    assert len(digest["stalled_in_approval"]) >= 1
    assert len(digest["low_intent_nurture"]) >= 1
    assert "Daily Sales Ops Pipeline Digest" in digest["markdown_digest"]


@pytest.mark.asyncio
async def test_webhook_secret_validation_and_csv_formula_sanitization(
    client: AsyncClient,
    seeded_users: dict[str, User],
    token_factory,
    auth_headers: dict[str, dict[str, str]],
) -> None:
    """Enforces X-Webhook-Secret on POST /leads/webhook and sanitizes CSV formula prefixes."""
    rep_jwt_only = {"Authorization": f"Bearer {token_factory(seeded_users['sales_rep'])}"}
    payload = {
        "email": "sec@acmecorp.com",
        "full_name": "Sec Lead",
        "company_domain": "acmecorp.com",
        "budget_tier": "mid_market",
        "pricing_page_visits": 2,
        "inquiry_notes": "Pricing demo inquiry",
        "deal_value_usd": "12000.00",
    }

    # Missing X-Webhook-Secret -> 401
    missing_resp = await client.post("/leads/webhook", json=payload, headers=rep_jwt_only)
    assert missing_resp.status_code == 401

    # Invalid X-Webhook-Secret -> 401
    wrong_resp = await client.post(
        "/leads/webhook",
        json=payload,
        headers={**rep_jwt_only, "X-Webhook-Secret": "wrong-secret"},
    )
    assert wrong_resp.status_code == 401

    # Unauthenticated request -> 401
    unauth_resp = await client.get("/leads")
    assert unauth_resp.status_code == 401

    # CSV formula injection payloads (=, +, -, @) must be sanitized before persistence
    csv_content = (
        "email,full_name,company_domain,budget_tier,pricing_page_visits,inquiry_notes,deal_value_usd\n"
        "csv1@acmecorp.com,=CMD|' /C calc'!A0 Alice,acmecorp.com,smb,1,+HYPERLINK(\"http://evil\"),5000.00\n"
        "csv2@brightpath.io,-2+3 Bob,brightpath.io,smb,1,@SUM(1+1)*cmd,6000.00\n"
    )
    csv_resp = await client.post(
        "/leads/ingest/csv",
        files={"file": ("evil.csv", csv_content.encode("utf-8"), "text/csv")},
        headers=auth_headers["sales_rep"],
    )
    assert csv_resp.status_code == 200
    body = csv_resp.json()
    assert body["created_count"] == 2
    for item in body["results"]:
        lead = item["lead"]
        assert not lead["full_name"].startswith(("=", "+", "-", "@"))
        assert not lead["inquiry_notes"].startswith(("=", "+", "-", "@"))


@pytest.mark.asyncio
async def test_execution_logs_immutable_at_database_level(
    db_session: AsyncSession,
    seeded_users: dict[str, User],
) -> None:
    """Verifies PostgreSQL BEFORE UPDATE OR DELETE trigger blocks mutations on execution_logs."""
    if db_session.bind and db_session.bind.dialect.name != "postgresql":
        pytest.skip("PostgreSQL trigger test requires TEST_DATABASE_URL pointing to PostgreSQL")

    entry = await write_execution_log(
        db_session,
        run_id=uuid4(),
        lead_id=None,
        actor_id=seeded_users["sales_manager"].id,
        step_name="IMMUTABILITY_TEST",
        tool_input={"test": True},
        tool_output={"ok": True},
        status="SUCCESS",
        commit=True,
    )

    entry_id = entry.id

    with pytest.raises(DBAPIError, match="append-only"):
        await db_session.execute(
            text("UPDATE execution_logs SET status = 'FAILED' WHERE id = :id"),
            {"id": entry_id},
        )
    await db_session.rollback()

    with pytest.raises(DBAPIError, match="append-only"):
        await db_session.execute(
            text("DELETE FROM execution_logs WHERE id = :id"),
            {"id": entry_id},
        )
    await db_session.rollback()


@pytest.mark.asyncio
async def test_status_codes_for_invalid_params_and_terminal_states(
    client: AsyncClient,
    auth_headers: dict[str, dict[str, str]],
) -> None:
    """Verifies 422 on invalid query filters and 409 on terminal-state re-runs/edits."""
    bad_state = await client.get("/leads?state=NOT_A_STATE", headers=auth_headers["sales_rep"])
    assert bad_state.status_code == 422

    bad_audit = await client.get(
        "/admin/audit-logs?status=BOGUS", headers=auth_headers["sales_manager"]
    )
    assert bad_audit.status_code == 422

    ingest = await client.post(
        "/leads/webhook",
        json={
            "email": "term@acmecorp.com",
            "full_name": "Terminal Lead",
            "company_domain": "acmecorp.com",
            "budget_tier": "smb",
            "pricing_page_visits": 2,
            "inquiry_notes": "Demo inquiry",
            "deal_value_usd": "8000.00",
        },
        headers=auth_headers["sales_rep"],
    )
    lead_id = ingest.json()["lead"]["id"]
    await client.post(f"/leads/{lead_id}/run", headers=auth_headers["sales_rep"])
    await client.post(
        f"/leads/{lead_id}/reject",
        json={"reason": "Out of scope"},
        headers=auth_headers["sales_rep"],
    )

    # Re-running or editing a REJECTED lead must return 409 Conflict
    rerun = await client.post(f"/leads/{lead_id}/run", headers=auth_headers["sales_rep"])
    assert rerun.status_code == 409

    reedit = await client.patch(
        f"/leads/{lead_id}/draft",
        json={"subject": "Should fail"},
        headers=auth_headers["sales_rep"],
    )
    assert reedit.status_code == 409


@pytest.mark.asyncio
async def test_ingestion_rbac_and_daily_digest_isolation(
    client: AsyncClient,
    seeded_users: dict[str, User],
    auth_headers: dict[str, dict[str, str]],
) -> None:
    """Proves sales_rep cannot assign arbitrary owner_id, mutate another rep's lead via
    deduplication, or view another rep's leads in GET /reports/daily-digest."""
    rep2 = seeded_users["sales_rep_2"]

    # sales_rep_1 cannot assign a new lead to sales_rep_2
    assign_resp = await client.post(
        "/leads/webhook",
        json={
            "email": "crossassign@acmecorp.com",
            "full_name": "Cross Assign",
            "company_domain": "acmecorp.com",
            "budget_tier": "mid_market",
            "pricing_page_visits": 2,
            "inquiry_notes": "Pricing inquiry",
            "deal_value_usd": "15000.00",
            "owner_id": str(rep2.id),
        },
        headers=auth_headers["sales_rep"],
    )
    assert assign_resp.status_code == 403

    # sales_rep_1 creates their own high-value lead
    own_resp = await client.post(
        "/leads/webhook",
        json={
            "email": "private-rep1@acmecorp.com",
            "full_name": "Rep1 Private Lead",
            "company_domain": "acmecorp.com",
            "budget_tier": "enterprise",
            "pricing_page_visits": 5,
            "inquiry_notes": "Urgent Q4 enterprise demo",
            "deal_value_usd": "50000.00",
        },
        headers=auth_headers["sales_rep"],
    )
    assert own_resp.status_code == 201

    # sales_rep_2 cannot mutate rep1's lead via webhook deduplication
    dup_attack = await client.post(
        "/leads/webhook",
        json={
            "email": "private-rep1@acmecorp.com",
            "full_name": "Rep1 Private Lead",
            "company_domain": "acmecorp.com",
            "budget_tier": "enterprise",
            "pricing_page_visits": 10,
            "inquiry_notes": "Injected note",
            "deal_value_usd": "50000.00",
        },
        headers=auth_headers["sales_rep_2"],
    )
    assert dup_attack.status_code == 403

    # sales_rep_2's daily digest must not leak sales_rep_1's leads
    rep2_digest = await client.get("/reports/daily-digest", headers=auth_headers["sales_rep_2"])
    assert rep2_digest.status_code == 200
    assert rep2_digest.json()["high_priority_high_value"] == []

    # sales_manager's daily digest includes all active leads
    mgr_digest = await client.get("/reports/daily-digest", headers=auth_headers["sales_manager"])
    assert mgr_digest.status_code == 200
    emails = {item["email"] for item in mgr_digest.json()["high_priority_high_value"]}
    assert "private-rep1@acmecorp.com" in emails
