"""HITL approval, rejection, and draft editing routes."""

from datetime import datetime, timezone
import time
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import write_execution_log
from app.auth.rbac import check_deal_threshold, check_lead_ownership, get_current_user
from app.database import get_db
from app.engine.drafting import load_playbook, validate_draft_content
from app.engine.state_machine import transition_lead
from app.models import Lead, OutreachDraft, User
from app.schemas import (
    ApproveLeadResponse,
    DraftUpdateRequest,
    LeadResponse,
    OutreachDraftResponse,
    RejectLeadRequest,
    RejectLeadResponse,
)

router = APIRouter(prefix="/leads", tags=["approvals"])


@router.patch("/{lead_id}/draft", response_model=OutreachDraftResponse)
async def edit_lead_draft(
    lead_id: UUID,
    payload: DraftUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OutreachDraftResponse:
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
        step_name="EDIT_DRAFT_RBAC",
        run_id=run_id,
    )

    if lead.state in ("EXECUTED", "REJECTED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot edit draft when lead is in terminal state '{lead.state}'",
        )

    if payload.subject is None and payload.body is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="At least one of 'subject' or 'body' must be provided",
        )

    d_res = await db.execute(
        select(OutreachDraft).where(OutreachDraft.lead_id == lead.id)
    )
    draft = d_res.scalar_one_or_none()
    if draft is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Outreach draft for lead {lead_id} not found",
        )

    new_subject = payload.subject if payload.subject is not None else draft.subject
    new_body = payload.body if payload.body is not None else draft.body

    playbook = load_playbook()
    banned_violations, other_violations = validate_draft_content(
        subject=new_subject,
        body=new_body,
        lead=lead,
        playbook=playbook,
    )
    if banned_violations or other_violations:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Draft edit violates playbook constraints: {banned_violations + other_violations}",
        )

    draft.subject = new_subject
    draft.body = new_body
    draft.word_count = len(new_body.split())
    draft.edited_by = current_user.id

    await write_execution_log(
        db,
        run_id=run_id,
        lead_id=lead.id,
        actor_id=current_user.id,
        step_name="EDIT_DRAFT",
        tool_input={"subject_updated": payload.subject is not None, "body_updated": payload.body is not None},
        tool_output={"word_count": draft.word_count, "edited_by": str(current_user.id)},
        status="SUCCESS",
        commit=True,
    )
    await db.refresh(draft)
    return OutreachDraftResponse.model_validate(draft)


@router.post("/{lead_id}/approve", response_model=ApproveLeadResponse)
async def approve_lead(
    lead_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ApproveLeadResponse:
    start = time.perf_counter()
    res = await db.execute(select(Lead).where(Lead.id == lead_id))
    lead = res.scalar_one_or_none()
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lead {lead_id} not found",
        )

    run_id = uuid4()
    await check_deal_threshold(
        lead=lead,
        current_user=current_user,
        db=db,
        run_id=run_id,
    )

    d_res = await db.execute(
        select(OutreachDraft).where(OutreachDraft.lead_id == lead.id)
    )
    draft = d_res.scalar_one_or_none()

    approved_at = datetime.now(timezone.utc)
    crm_dispatch = {
        "dispatched": True,
        "channel": "mock_email_and_crm_webhook",
        "recipient": lead.email,
        "subject": draft.subject if draft else "",
        "approved_by": str(current_user.id),
        "approved_at": approved_at.isoformat(),
    }

    if draft is not None and lead.state == "PENDING_APPROVAL":
        draft.approved_by = current_user.id
        draft.approved_at = approved_at

    latency_ms = int((time.perf_counter() - start) * 1000)
    updated_lead = await transition_lead(
        db,
        lead=lead,
        target_state="EXECUTED",
        run_id=run_id,
        actor_id=current_user.id,
        tool_input={"lead_id": str(lead.id), "deal_value_usd": str(lead.deal_value_usd)},
        tool_output=crm_dispatch,
        latency_ms=latency_ms,
        audit_status="SUCCESS",
        draft=draft,
        rbac_verified=True,
        mutate_crm=True,
    )

    assert draft is not None
    await db.refresh(draft)

    return ApproveLeadResponse(
        run_id=run_id,
        lead=LeadResponse.model_validate(updated_lead),
        draft=OutreachDraftResponse.model_validate(draft),
        crm_dispatch=crm_dispatch,
    )


@router.post("/{lead_id}/reject", response_model=RejectLeadResponse)
async def reject_lead(
    lead_id: UUID,
    payload: RejectLeadRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RejectLeadResponse:
    start = time.perf_counter()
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
        step_name="REJECT_OUTREACH_RBAC",
        run_id=run_id,
    )

    reason = payload.reason.strip()
    if not reason:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Rejection reason must be non-empty",
        )

    latency_ms = int((time.perf_counter() - start) * 1000)
    updated_lead = await transition_lead(
        db,
        lead=lead,
        target_state="REJECTED",
        run_id=run_id,
        actor_id=current_user.id,
        tool_input={"lead_id": str(lead.id), "reason": reason},
        tool_output={"crm_synced": False, "locked": True, "reason": reason},
        latency_ms=latency_ms,
        audit_status="SUCCESS",
        rejection_reason=reason,
    )

    return RejectLeadResponse(
        run_id=run_id,
        lead=LeadResponse.model_validate(updated_lead),
        rejection_reason=reason,
    )
