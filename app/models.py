import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

# Compiles to JSONB on PostgreSQL and JSON on SQLite for seamless async test runs.
JSONBType = JSON().with_variant(JSONB(), "postgresql")

VALID_ROLES = ("sales_rep", "sales_manager")
VALID_LEAD_STATES = (
    "NEW",
    "ENRICHED",
    "SCORED",
    "DRAFT_READY",
    "PENDING_APPROVAL",
    "EXECUTED",
    "REJECTED",
)
VALID_AUDIT_STATUSES = (
    "SUCCESS",
    "RETRY_RECOVERED",
    "FALLBACK_USED",
    "FAILED",
    "BLOCKED_RBAC",
)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('sales_rep', 'sales_manager')",
            name="ck_users_role",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    leads: Mapped[list["Lead"]] = relationship(back_populates="owner")


class Lead(Base):
    __tablename__ = "leads"
    __table_args__ = (
        Index("ix_leads_state_owner_id", "state", "owner_id"),
        CheckConstraint(
            "state IN ('NEW', 'ENRICHED', 'SCORED', 'DRAFT_READY', "
            "'PENDING_APPROVAL', 'EXECUTED', 'REJECTED')",
            name="ck_leads_state",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    company_domain: Mapped[str] = mapped_column(String(255), nullable=False)
    company_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    industry: Mapped[str | None] = mapped_column(String(100), nullable=True)
    budget_tier: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    pricing_page_visits: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    inquiry_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="NEW")
    total_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_breakdown: Mapped[dict[str, Any] | None] = mapped_column(
        JSONBType, nullable=True
    )
    deal_value_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    crm_synced: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    owner: Mapped["User"] = relationship(back_populates="leads")
    outreach_draft: Mapped["OutreachDraft | None"] = relationship(
        back_populates="lead",
        uselist=False,
        cascade="all, delete-orphan",
    )
    execution_logs: Mapped[list["ExecutionLog"]] = relationship(back_populates="lead")


class ScoringConfig(Base):
    __tablename__ = "scoring_configs"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_scoring_configs_single_row"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    weights: Mapped[dict[str, float]] = mapped_column(JSONBType, nullable=False)
    confidence_threshold: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.70
    )
    high_value_deal_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("25000.00")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class OutreachDraft(Base):
    __tablename__ = "outreach_drafts"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("leads.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    playbook_version: Mapped[str] = mapped_column(String(32), nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False)
    edited_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    lead: Mapped["Lead"] = relationship(back_populates="outreach_draft")


class ExecutionLog(Base):
    """Append-only immutable audit log table. Never expose UPDATE or DELETE."""

    __tablename__ = "execution_logs"
    __table_args__ = (
        Index("ix_execution_logs_lead_id_created_at", "lead_id", "created_at"),
        CheckConstraint(
            "status IN ('SUCCESS', 'RETRY_RECOVERED', 'FALLBACK_USED', 'FAILED', 'BLOCKED_RBAC')",
            name="ck_execution_logs_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), index=True, nullable=False
    )
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("leads.id"), nullable=True
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    step_name: Mapped[str] = mapped_column(String(64), nullable=False)
    tool_input: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, nullable=False, default=dict
    )
    tool_output: Mapped[dict[str, Any]] = mapped_column(
        JSONBType, nullable=False, default=dict
    )
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), nullable=False, default=Decimal("0.000000")
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    lead: Mapped["Lead | None"] = relationship(back_populates="execution_logs")
