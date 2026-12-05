"""Admin configuration, append-only audit log queries, and daily digest routes."""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status as http_status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import write_execution_log
from app.auth.rbac import get_current_user, require_role
from app.database import get_db
from app.engine.digest import generate_daily_digest
from app.engine.scoring import get_or_create_scoring_config
from app.models import VALID_AUDIT_STATUSES, ExecutionLog, User
from app.schemas import (
    AuditLogPageResponse,
    DailyDigestResponse,
    ExecutionLogResponse,
    ScoringConfigResponse,
    ScoringWeightsUpdateRequest,
)

router = APIRouter(tags=["admin"])


@router.get("/admin/scoring-weights", response_model=ScoringConfigResponse)
async def get_scoring_weights(
    _: User = Depends(require_role("sales_manager")),
    db: AsyncSession = Depends(get_db),
) -> ScoringConfigResponse:
    cfg = await get_or_create_scoring_config(db)
    return ScoringConfigResponse.model_validate(cfg)


@router.put("/admin/scoring-weights", response_model=ScoringConfigResponse)
async def update_scoring_weights(
    payload: ScoringWeightsUpdateRequest,
    current_user: User = Depends(require_role("sales_manager")),
    db: AsyncSession = Depends(get_db),
) -> ScoringConfigResponse:
    cfg = await get_or_create_scoring_config(db)
    previous = {
        "weights": dict(cfg.weights),
        "confidence_threshold": cfg.confidence_threshold,
        "high_value_deal_usd": str(cfg.high_value_deal_usd),
    }

    cfg.weights = {
        "budget_multiplier": payload.budget_multiplier,
        "headcount_multiplier": payload.headcount_multiplier,
        "visits_multiplier": payload.visits_multiplier,
    }
    if payload.confidence_threshold is not None:
        cfg.confidence_threshold = payload.confidence_threshold
    if payload.high_value_deal_usd is not None:
        cfg.high_value_deal_usd = payload.high_value_deal_usd
    cfg.updated_by = current_user.id
    cfg.updated_at = datetime.now(timezone.utc)

    await write_execution_log(
        db,
        run_id=uuid4(),
        lead_id=None,
        actor_id=current_user.id,
        step_name="UPDATE_SCORING_WEIGHTS",
        tool_input=previous,
        tool_output={
            "weights": cfg.weights,
            "confidence_threshold": cfg.confidence_threshold,
            "high_value_deal_usd": str(cfg.high_value_deal_usd),
        },
        status="SUCCESS",
        commit=True,
    )
    await db.refresh(cfg)
    return ScoringConfigResponse.model_validate(cfg)


@router.get("/admin/audit-logs", response_model=AuditLogPageResponse)
async def get_audit_logs(
    lead_id: UUID | None = Query(default=None),
    run_id: UUID | None = Query(default=None),
    step_name: str | None = Query(default=None),
    status: str | None = Query(default=None),
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_role("sales_manager")),
    db: AsyncSession = Depends(get_db),
) -> AuditLogPageResponse:
    filters = []
    if lead_id is not None:
        filters.append(ExecutionLog.lead_id == lead_id)
    if run_id is not None:
        filters.append(ExecutionLog.run_id == run_id)
    if step_name is not None and step_name.strip():
        filters.append(ExecutionLog.step_name == step_name.strip())
    if status is not None:
        if status not in VALID_AUDIT_STATUSES:
            raise HTTPException(
                status_code=http_status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid audit status '{status}'. Must be one of {VALID_AUDIT_STATUSES}",
            )
        filters.append(ExecutionLog.status == status)
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(
            status_code=http_status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="start_date must be earlier than or equal to end_date",
        )
    if start_date is not None:
        filters.append(ExecutionLog.created_at >= start_date)
    if end_date is not None:
        filters.append(ExecutionLog.created_at <= end_date)

    count_stmt = select(func.count(ExecutionLog.id)).where(*filters)
    total = int((await db.execute(count_stmt)).scalar_one())

    items_stmt = (
        select(ExecutionLog)
        .where(*filters)
        .order_by(ExecutionLog.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await db.execute(items_stmt)).scalars().all()
    return AuditLogPageResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[ExecutionLogResponse.model_validate(row) for row in rows],
    )


@router.get("/reports/daily-digest", response_model=DailyDigestResponse)
async def get_daily_digest(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DailyDigestResponse:
    owner_filter = current_user.id if current_user.role == "sales_rep" else None
    return await generate_daily_digest(db, owner_id=owner_filter)
