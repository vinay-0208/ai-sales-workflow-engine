"""Append-only audit writer for the immutable execution_logs table."""

from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ExecutionLog


async def write_execution_log(
    db: AsyncSession,
    *,
    step_name: str,
    status: str,
    run_id: UUID | None = None,
    lead_id: UUID | None = None,
    actor_id: UUID | None = None,
    tool_input: dict[str, Any] | None = None,
    tool_output: dict[str, Any] | None = None,
    latency_ms: int = 0,
    token_count: int = 0,
    cost_usd: Decimal = Decimal("0.000000"),
    commit: bool = False,
) -> ExecutionLog:
    """Insert a single immutable audit row into execution_logs.

    This module intentionally provides INSERT-only semantics.
    No UPDATE or DELETE helpers exist for execution_logs.
    """
    entry = ExecutionLog(
        run_id=run_id or uuid4(),
        lead_id=lead_id,
        actor_id=actor_id,
        step_name=step_name,
        tool_input=tool_input or {},
        tool_output=tool_output or {},
        latency_ms=max(0, int(latency_ms)),
        token_count=max(0, int(token_count)),
        cost_usd=cost_usd,
        status=status,
    )
    db.add(entry)
    await db.flush()
    if commit:
        await db.commit()
    return entry
