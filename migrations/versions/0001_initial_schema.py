"""Initial PostgreSQL schema for AI Sales Operations Workflow Engine.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-02 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.CheckConstraint(
            "role IN ('sales_rep', 'sales_manager')",
            name="ck_users_role",
        ),
    )

    op.create_table(
        "leads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=160), nullable=False),
        sa.Column("company_domain", sa.String(length=255), nullable=False),
        sa.Column("company_size", sa.Integer(), nullable=True),
        sa.Column("industry", sa.String(length=100), nullable=True),
        sa.Column("budget_tier", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("pricing_page_visits", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("inquiry_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("state", sa.String(length=32), nullable=False, server_default="NEW"),
        sa.Column("total_score", sa.Float(), nullable=True),
        sa.Column("score_breakdown", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("deal_value_usd", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("crm_synced", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("email", name="uq_leads_email"),
        sa.CheckConstraint(
            "state IN ('NEW', 'ENRICHED', 'SCORED', 'DRAFT_READY', "
            "'PENDING_APPROVAL', 'EXECUTED', 'REJECTED')",
            name="ck_leads_state",
        ),
    )
    op.create_index("ix_leads_state_owner_id", "leads", ["state", "owner_id"])

    op.create_table(
        "scoring_configs",
        sa.Column("id", sa.Integer(), primary_key=True, server_default="1", nullable=False),
        sa.Column("weights", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("confidence_threshold", sa.Float(), nullable=False, server_default="0.70"),
        sa.Column(
            "high_value_deal_usd",
            sa.Numeric(12, 2),
            nullable=False,
            server_default="25000.00",
        ),
        sa.Column(
            "updated_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id = 1", name="ck_scoring_configs_single_row"),
    )

    op.create_table(
        "outreach_drafts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("leads.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("playbook_version", sa.String(length=32), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("word_count", sa.Integer(), nullable=False),
        sa.Column(
            "edited_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column(
            "approved_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("lead_id", name="uq_outreach_drafts_lead_id"),
    )

    op.create_table(
        "execution_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("leads.id"),
            nullable=True,
        ),
        sa.Column(
            "actor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column("step_name", sa.String(length=64), nullable=False),
        sa.Column("tool_input", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("tool_output", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("token_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Numeric(10, 6), nullable=False, server_default="0.000000"),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('SUCCESS', 'RETRY_RECOVERED', 'FALLBACK_USED', 'FAILED', 'BLOCKED_RBAC')",
            name="ck_execution_logs_status",
        ),
    )
    op.create_index("ix_execution_logs_run_id", "execution_logs", ["run_id"])
    op.create_index(
        "ix_execution_logs_lead_id_created_at",
        "execution_logs",
        ["lead_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_execution_logs_lead_id_created_at", table_name="execution_logs")
    op.drop_index("ix_execution_logs_run_id", table_name="execution_logs")
    op.drop_table("execution_logs")
    op.drop_table("outreach_drafts")
    op.drop_table("scoring_configs")
    op.drop_index("ix_leads_state_owner_id", table_name="leads")
    op.drop_table("leads")
    op.drop_table("users")
