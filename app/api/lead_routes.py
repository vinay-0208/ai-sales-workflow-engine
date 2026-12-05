"""Lead ingestion, listing, and FSM workflow execution routes."""

import csv
from decimal import Decimal, InvalidOperation
import hmac
import io
import re
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile, status
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import write_execution_log
from app.auth.rbac import check_lead_ownership, get_current_user
from app.config import get_settings
from app.database import get_db
from app.engine.drafting import generate_draft_for_lead, queue_lead_for_approval
from app.engine.enrichment import (
    IngestOwnershipError,
    InvalidOwnerError,
    enrich_lead,
    ingest_lead,
)
from app.engine.scoring import score_lead
from app.engine.state_machine import InvalidStateTransitionError
from app.models import VALID_LEAD_STATES, Lead, OutreachDraft, User
from app.schemas import (
    CsvIngestSummary,
    LeadDetailResponse,
    LeadIngestPayload,
    LeadIngestResult,
    LeadResponse,
    OutreachDraftResponse,
    WorkflowRunResponse,
)

router = APIRouter(prefix="/leads", tags=["leads"])

EXPECTED_CSV_COLUMNS = {
    "email",
    "full_name",
    "company_domain",
    "budget_tier",
    "pricing_page_visits",
    "inquiry_notes",
    "deal_value_usd",
}

CSV_FORMULA_PREFIX_RE = re.compile(r"^[\s\t\r]*[=+\-@]+")
MAX_CSV_BYTES = 5 * 1024 * 1024  # 5 MB upload cap


def sanitize_csv_string(value: str) -> str:
    """Strip leading spreadsheet formula injection characters (=, +, -, @)."""
    cleaned = value.strip()
    while cleaned and cleaned[0] in ("=", "+", "-", "@"):
        cleaned = CSV_FORMULA_PREFIX_RE.sub("", cleaned).strip()
    return cleaned


@router.post("/ingest/csv", response_model=CsvIngestSummary)
async def ingest_leads_csv(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CsvIngestSummary:
    raw_bytes = await file.read(MAX_CSV_BYTES + 1)
    if len(raw_bytes) > MAX_CSV_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="CSV file exceeds maximum allowed size of 5 MB",
        )
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file must be UTF-8 encoded",
        ) from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file is empty or missing header row",
        )
    missing_cols = EXPECTED_CSV_COLUMNS - {c.strip() for c in reader.fieldnames if c}
    if missing_cols:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"CSV missing required columns: {sorted(missing_cols)}",
        )

    created_count = 0
    deduplicated_count = 0
    failed_rows: list[dict] = []
    staged_leads: list[tuple[Lead, bool]] = []

    for row_num, raw_row in enumerate(reader, start=2):
        cleaned = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in raw_row.items() if k}
        try:
            payload = LeadIngestPayload(
                email=sanitize_csv_string(cleaned["email"]),
                full_name=sanitize_csv_string(cleaned["full_name"]),
                company_domain=sanitize_csv_string(cleaned["company_domain"]),
                budget_tier=sanitize_csv_string(cleaned.get("budget_tier") or "unknown") or "unknown",
                pricing_page_visits=int(cleaned.get("pricing_page_visits") or 0),
                inquiry_notes=sanitize_csv_string(cleaned.get("inquiry_notes") or ""),
                deal_value_usd=Decimal(cleaned.get("deal_value_usd") or "0.00"),
            )
            lead, deduplicated = await ingest_lead(
                db,
                payload=payload,
                default_owner_id=current_user.id,
                actor_role=current_user.role,
                commit=False,
            )
        except (ValidationError, ValueError, KeyError, InvalidOperation, IngestOwnershipError) as exc:
            failed_rows.append({"row": row_num, "error": str(exc)})
            continue

        if deduplicated:
            deduplicated_count += 1
        else:
            created_count += 1
        staged_leads.append((lead, deduplicated))

    await db.commit()
    results: list[LeadIngestResult] = []
    for lead, deduplicated in staged_leads:
        await db.refresh(lead)
        results.append(
            LeadIngestResult(
                lead=LeadResponse.model_validate(lead),
                deduplicated=deduplicated,
            )
        )

    return CsvIngestSummary(
        created_count=created_count,
        deduplicated_count=deduplicated_count,
        failed_rows=failed_rows,
        results=results,
    )


@router.post("/webhook", response_model=LeadIngestResult)
async def ingest_lead_webhook(
    payload: LeadIngestPayload,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    expected_secret = get_settings().webhook_secret
    if not x_webhook_secret or not hmac.compare_digest(x_webhook_secret, expected_secret):
        await write_execution_log(
            db,
            run_id=uuid4(),
            lead_id=None,
            actor_id=current_user.id,
            step_name="WEBHOOK_SECRET_CHECK",
            tool_input={"header_present": bool(x_webhook_secret)},
            tool_output={"allowed": False, "reason": "Missing or invalid X-Webhook-Secret header"},
            status="BLOCKED_RBAC",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid X-Webhook-Secret header",
        )

    try:
        lead, deduplicated = await ingest_lead(
            db,
            payload=payload,
            default_owner_id=current_user.id,
            actor_role=current_user.role,
        )
    except IngestOwnershipError as exc:
        await write_execution_log(
            db,
            run_id=uuid4(),
            lead_id=None,
            actor_id=current_user.id,
            step_name="WEBHOOK_INGEST_RBAC",
            tool_input={"email": str(payload.email), "owner_id": str(payload.owner_id) if payload.owner_id else None},
            tool_output={"allowed": False, "reason": str(exc)},
            status="BLOCKED_RBAC",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except InvalidOwnerError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    body = LeadIngestResult(
        lead=LeadResponse.model_validate(lead),
        deduplicated=deduplicated,
    )
    status_code = status.HTTP_200_OK if deduplicated else status.HTTP_201_CREATED
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


@router.get("", response_model=list[LeadResponse])
async def list_leads(
    state: str | None = Query(default=None),
    owner_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[LeadResponse]:
    stmt = select(Lead).order_by(Lead.created_at.desc())

    if current_user.role == "sales_rep":
        if owner_id is not None and owner_id != current_user.id:
            await write_execution_log(
                db,
                run_id=uuid4(),
                lead_id=None,
                actor_id=current_user.id,
                step_name="LIST_LEADS_RBAC",
                tool_input={"requested_owner_id": str(owner_id), "actor_role": current_user.role},
                tool_output={"allowed": False, "reason": "sales_rep cannot query another owner's leads"},
                status="BLOCKED_RBAC",
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="sales_rep cannot query another owner's leads",
            )
        stmt = stmt.where(Lead.owner_id == current_user.id)
    elif owner_id is not None:
        stmt = stmt.where(Lead.owner_id == owner_id)

    if state is not None:
        if state not in VALID_LEAD_STATES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid lead state '{state}'. Must be one of {VALID_LEAD_STATES}",
            )
        stmt = stmt.where(Lead.state == state)

    res = await db.execute(stmt)
    leads = res.scalars().all()
    return [LeadResponse.model_validate(item) for item in leads]


@router.get("/{lead_id}", response_model=LeadDetailResponse)
async def get_lead_detail(
    lead_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadDetailResponse:
    """Return a single lead with score_breakdown and latest outreach_draft, scoped by RBAC."""
    res = await db.execute(select(Lead).where(Lead.id == lead_id))
    lead = res.scalar_one_or_none()
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lead {lead_id} not found",
        )

    await check_lead_ownership(
        lead=lead,
        current_user=current_user,
        db=db,
        step_name="GET_LEAD_DETAIL_RBAC",
        run_id=uuid4(),
    )

    d_res = await db.execute(
        select(OutreachDraft).where(OutreachDraft.lead_id == lead.id)
    )
    draft = d_res.scalar_one_or_none()

    base = LeadResponse.model_validate(lead)
    return LeadDetailResponse(
        **base.model_dump(),
        outreach_draft=OutreachDraftResponse.model_validate(draft) if draft else None,
    )


@router.post("/{lead_id}/run", response_model=WorkflowRunResponse)
async def run_lead_workflow(
    lead_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkflowRunResponse:
    """Execute NEW -> ENRICHED -> SCORED -> DRAFT_READY -> PENDING_APPROVAL under one run_id,
    then halt unconditionally at PENDING_APPROVAL."""
    res = await db.execute(select(Lead).where(Lead.id == lead_id))
    lead = res.scalar_one_or_none()
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lead {lead_id} not found",
        )

    run_id = uuid4()
    await check_lead_ownership(
        lead=lead,
        current_user=current_user,
        db=db,
        step_name="RUN_WORKFLOW_RBAC",
        run_id=run_id,
    )

    if lead.state in ("EXECUTED", "REJECTED"):
        await write_execution_log(
            db,
            run_id=run_id,
            lead_id=lead.id,
            actor_id=current_user.id,
            step_name="INVALID_TRANSITION",
            tool_input={"from": lead.state, "to": "PENDING_APPROVAL"},
            tool_output={"error": f"Cannot run workflow on terminal lead state '{lead.state}'"},
            status="FAILED",
            commit=True,
        )
        raise InvalidStateTransitionError(
            f"Cannot run workflow on terminal lead state '{lead.state}'",
            current_state=lead.state,
            target_state="PENDING_APPROVAL",
        )

    steps_executed: list[str] = []
    draft: OutreachDraft | None = None

    if lead.state == "NEW":
        lead = await enrich_lead(db, lead=lead, run_id=run_id, actor_id=current_user.id)
        steps_executed.append("ENRICH_LEAD")

    if lead.state == "ENRICHED":
        lead, _ = await score_lead(db, lead=lead, run_id=run_id, actor_id=current_user.id)
        steps_executed.append("SCORE_LEAD")

    if lead.state == "SCORED":
        lead, draft, _ = await generate_draft_for_lead(
            db, lead=lead, run_id=run_id, actor_id=current_user.id
        )
        steps_executed.append("GENERATE_DRAFT")

    if lead.state == "DRAFT_READY":
        if draft is None:
            d_res = await db.execute(
                select(OutreachDraft).where(OutreachDraft.lead_id == lead.id)
            )
            draft = d_res.scalar_one_or_none()
        if draft is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot queue for approval without an outreach draft",
            )
        lead = await queue_lead_for_approval(
            db, lead=lead, draft=draft, run_id=run_id, actor_id=current_user.id
        )
        steps_executed.append("QUEUE_APPROVAL")

    # Unconditional halt at PENDING_APPROVAL (never auto-executes CRM mutation)
    if draft is None:
        d_res = await db.execute(
            select(OutreachDraft).where(OutreachDraft.lead_id == lead.id)
        )
        draft = d_res.scalar_one_or_none()

    return WorkflowRunResponse(
        run_id=run_id,
        lead=LeadResponse.model_validate(lead),
        draft=OutreachDraftResponse.model_validate(draft) if draft else None,
        steps_executed=steps_executed,
    )
