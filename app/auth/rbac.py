"""FastAPI RBAC dependencies: get_current_user, require_role, check_deal_threshold."""

from collections.abc import Callable
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import write_execution_log
from app.auth.jwt_handler import TokenError, decode_access_token
from app.config import get_settings
from app.database import get_db
from app.models import Lead, ScoringConfig, User

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = UUID(payload["sub"])
    except (TokenError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_role(*allowed_roles: str) -> Callable:
    async def _dependency(
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> User:
        if current_user.role not in allowed_roles:
            await write_execution_log(
                db,
                run_id=uuid4(),
                lead_id=None,
                actor_id=current_user.id,
                step_name="RBAC_ROLE_CHECK",
                tool_input={
                    "required_roles": list(allowed_roles),
                    "actual_role": current_user.role,
                },
                tool_output={"allowed": False, "reason": "Insufficient role permissions"},
                status="BLOCKED_RBAC",
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient role permissions for this endpoint",
            )
        return current_user

    return _dependency


async def check_lead_ownership(
    *,
    lead: Lead,
    current_user: User,
    db: AsyncSession,
    step_name: str,
    run_id: UUID | None = None,
) -> None:
    """Allow sales_manager across all leads; restrict sales_rep to owned leads."""
    if current_user.role == "sales_manager":
        return
    if lead.owner_id != current_user.id:
        await write_execution_log(
            db,
            run_id=run_id or uuid4(),
            lead_id=lead.id,
            actor_id=current_user.id,
            step_name=step_name,
            tool_input={"lead_owner_id": str(lead.owner_id), "actor_role": current_user.role},
            tool_output={"allowed": False, "reason": "Lead belongs to another owner"},
            status="BLOCKED_RBAC",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: sales_rep can only access owned leads",
        )


async def get_high_value_threshold(db: AsyncSession) -> Decimal:
    result = await db.execute(select(ScoringConfig).where(ScoringConfig.id == 1))
    cfg = result.scalar_one_or_none()
    if cfg is not None:
        return Decimal(str(cfg.high_value_deal_usd))
    return get_settings().default_high_value_deal_usd


async def check_deal_threshold(
    *,
    lead: Lead,
    current_user: User,
    db: AsyncSession,
    run_id: UUID | None = None,
) -> None:
    """Enforce ownership and deal-value approval gate for POST /leads/{id}/approve."""
    if current_user.role == "sales_manager":
        return

    await check_lead_ownership(
        lead=lead,
        current_user=current_user,
        db=db,
        step_name="APPROVE_OUTREACH_RBAC",
        run_id=run_id,
    )

    threshold = await get_high_value_threshold(db)
    deal_value = Decimal(str(lead.deal_value_usd))
    if deal_value >= threshold:
        detail = f"Manager approval required for deals ≥ ${threshold:,.0f}"
        await write_execution_log(
            db,
            run_id=run_id or uuid4(),
            lead_id=lead.id,
            actor_id=current_user.id,
            step_name="APPROVE_OUTREACH_RBAC",
            tool_input={
                "deal_value_usd": str(deal_value),
                "threshold_usd": str(threshold),
                "actor_role": current_user.role,
            },
            tool_output={"allowed": False, "reason": detail},
            status="BLOCKED_RBAC",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
        )
