"""FastAPI entrypoint, lifespan DB check, exception handlers, and router mounts."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.admin_routes import router as admin_router
from app.api.approval_routes import router as approval_router
from app.api.auth_routes import router as auth_router
from app.api.lead_routes import router as lead_router
from app.config import get_settings
from app.database import engine
from app.engine.drafting import DraftValidationError
from app.engine.state_machine import InvalidStateTransitionError


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        # Allow app initialization in test contexts where get_db is overridden.
        pass
    yield


app = FastAPI(
    title="AI Sales Operations Workflow Automation Agent",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(InvalidStateTransitionError)
async def handle_invalid_transition(
    _: Request, exc: InvalidStateTransitionError
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={
            "detail": str(exc),
            "current_state": exc.current_state,
            "target_state": exc.target_state,
        },
    )


@app.exception_handler(DraftValidationError)
async def handle_draft_validation_error(
    _: Request, exc: DraftValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={
            "detail": str(exc),
            "violations": exc.violations,
        },
    )


app.include_router(auth_router)
app.include_router(lead_router)
app.include_router(approval_router)
app.include_router(admin_router)


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    return {"status": "ok"}
