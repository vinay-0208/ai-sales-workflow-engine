"""Enforce append-only immutability on execution_logs via PostgreSQL trigger.

Revision ID: 0002_execution_logs_immutability
Revises: 0001_initial_schema
Create Date: 2026-12-02 00:10:00
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0002_execution_logs_immutability"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_execution_logs_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'execution_logs is append-only: % operations are forbidden', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_execution_logs_immutable
        BEFORE UPDATE OR DELETE ON execution_logs
        FOR EACH ROW
        EXECUTE FUNCTION prevent_execution_logs_mutation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_execution_logs_immutable ON execution_logs;"
    )
    op.execute("DROP FUNCTION IF EXISTS prevent_execution_logs_mutation();")
