"""Async test DB fixture and JWT token factories for sales_rep & sales_manager."""

from collections.abc import AsyncGenerator
import os

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.auth.jwt_handler import create_access_token, hash_password
from app.config import get_settings
from app.database import Base, get_db
from app.llm.client import LLMClient, set_llm_client
from app.main import app
from app.models import User

PG_IMMUTABLE_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION prevent_execution_logs_mutation()
RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'execution_logs is append-only: % operations are forbidden', TG_OP;
END;
$$ LANGUAGE plpgsql;
"""

PG_IMMUTABLE_TRIGGER_SQL = """
CREATE TRIGGER trg_execution_logs_immutable
BEFORE UPDATE OR DELETE ON execution_logs
FOR EACH ROW
EXECUTE FUNCTION prevent_execution_logs_mutation();
"""


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    test_db_url = os.getenv("TEST_DATABASE_URL") or "sqlite+aiosqlite:///:memory:"
    engine = create_async_engine(test_db_url, future=True)

    if test_db_url.startswith("sqlite"):

        @event.listens_for(engine.sync_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        if not test_db_url.startswith("sqlite"):
            await conn.execute(text(PG_IMMUTABLE_FUNCTION_SQL))
            await conn.execute(
                text("DROP TRIGGER IF EXISTS trg_execution_logs_immutable ON execution_logs;")
            )
            await conn.execute(text(PG_IMMUTABLE_TRIGGER_SQL))

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    async with session_factory() as session:
        yield session

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def seeded_users(db_session: AsyncSession) -> dict[str, User]:
    rep = User(
        email="rep1@salesops.com",
        password_hash=hash_password("RepPass123!"),
        role="sales_rep",
    )
    rep2 = User(
        email="rep2@salesops.com",
        password_hash=hash_password("RepPass123!"),
        role="sales_rep",
    )
    manager = User(
        email="manager@salesops.com",
        password_hash=hash_password("MgrPass123!"),
        role="sales_manager",
    )
    db_session.add_all([rep, rep2, manager])
    await db_session.commit()
    for user in (rep, rep2, manager):
        await db_session.refresh(user)
    return {"sales_rep": rep, "sales_rep_2": rep2, "sales_manager": manager}


@pytest.fixture
def token_factory():
    def _make_token(user: User) -> str:
        return create_access_token(
            user_id=user.id,
            email=user.email,
            role=user.role,
        )

    return _make_token


@pytest.fixture
def webhook_secret() -> str:
    return get_settings().webhook_secret


@pytest.fixture
def auth_headers(
    seeded_users: dict[str, User], token_factory, webhook_secret: str
) -> dict[str, dict[str, str]]:
    return {
        role_key: {
            "Authorization": f"Bearer {token_factory(user)}",
            "X-Webhook-Secret": webhook_secret,
        }
        for role_key, user in seeded_users.items()
    }


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    set_llm_client(LLMClient(provider="mock", max_retries=2))

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client

    app.dependency_overrides.clear()
    set_llm_client(None)
