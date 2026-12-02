from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


# ---------------------------------------------------------------------------
# Strict Pydantic Contracts for LLM Structured Outputs (Section 4)
# ---------------------------------------------------------------------------
class IntentExtractionResult(BaseModel):
    urgency_level: Literal["low", "medium", "high"]
    buying_timeline_days: int = Field(ge=1, le=365)
    primary_pain_point: str = Field(min_length=5, max_length=200)
    intent_score: float = Field(ge=0.0, le=40.0)
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str = Field(min_length=10, max_length=300)


class OutreachDraftOutput(BaseModel):
    subject: str = Field(min_length=5, max_length=120)
    body: str = Field(min_length=30, max_length=1500)
    referenced_pain_point: str


# ---------------------------------------------------------------------------
# Auth DTOs
# ---------------------------------------------------------------------------
class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    role: Literal["sales_rep", "sales_manager"]


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    role: Literal["sales_rep", "sales_manager"]
    created_at: datetime


# ---------------------------------------------------------------------------
# Lead Ingestion & Read DTOs
# ---------------------------------------------------------------------------
class LeadIngestPayload(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=160)
    company_domain: str = Field(min_length=1, max_length=255)
    budget_tier: Literal["enterprise", "mid_market", "smb", "unknown"] = "unknown"
    pricing_page_visits: int = Field(default=0, ge=0)
    inquiry_notes: str = Field(default="")
    deal_value_usd: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    owner_id: UUID | None = None

    @field_validator("company_domain")
    @classmethod
    def normalize_domain(cls, value: str) -> str:
        cleaned = value.strip().lower()
        for prefix in ("https://", "http://", "www."):
            if cleaned.startswith(prefix):
                cleaned = cleaned[len(prefix) :]
        cleaned = cleaned.split("/")[0].strip()
        if not cleaned or "." not in cleaned:
            raise ValueError("company_domain must be a valid domain")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class LeadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    email: str
    full_name: str
    company_domain: str
    company_size: int | None = None
    industry: str | None = None
    budget_tier: str
    pricing_page_visits: int
    inquiry_notes: str
    state: str
    total_score: float | None = None
    score_breakdown: dict[str, Any] | None = None
    deal_value_usd: Decimal
    crm_synced: bool
    created_at: datetime
    updated_at: datetime


class LeadDetailResponse(LeadResponse):
    outreach_draft: "OutreachDraftResponse | None" = None


class LeadIngestResult(BaseModel):
    lead: LeadResponse
    deduplicated: bool = False


class CsvIngestSummary(BaseModel):
    created_count: int
    deduplicated_count: int
    failed_rows: list[dict[str, Any]] = Field(default_factory=list)
    results: list[LeadIngestResult]


class WorkflowRunResponse(BaseModel):
    run_id: UUID
    lead: LeadResponse
    draft: "OutreachDraftResponse | None" = None
    steps_executed: list[str]


# ---------------------------------------------------------------------------
# Outreach Draft & HITL Approval DTOs
# ---------------------------------------------------------------------------
class OutreachDraftResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    lead_id: UUID
    playbook_version: str
    subject: str
    body: str
    word_count: int
    edited_by: UUID | None = None
    approved_by: UUID | None = None
    approved_at: datetime | None = None


class DraftUpdateRequest(BaseModel):
    subject: str | None = Field(default=None, min_length=5, max_length=200)
    body: str | None = Field(default=None, min_length=10, max_length=3000)


class ApproveLeadResponse(BaseModel):
    run_id: UUID
    lead: LeadResponse
    draft: OutreachDraftResponse
    crm_dispatch: dict[str, Any]


class RejectLeadRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class RejectLeadResponse(BaseModel):
    run_id: UUID
    lead: LeadResponse
    rejection_reason: str


# ---------------------------------------------------------------------------
# Admin & Daily Digest DTOs
# ---------------------------------------------------------------------------
class ScoringWeightsUpdateRequest(BaseModel):
    budget_multiplier: float = Field(ge=0.0, le=3.0)
    headcount_multiplier: float = Field(ge=0.0, le=3.0)
    visits_multiplier: float = Field(ge=0.0, le=3.0)
    confidence_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    high_value_deal_usd: Decimal | None = Field(default=None, ge=Decimal("0.00"))


class ScoringConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    weights: dict[str, float]
    confidence_threshold: float
    high_value_deal_usd: Decimal
    updated_by: UUID | None = None
    updated_at: datetime


class ExecutionLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    run_id: UUID
    lead_id: UUID | None = None
    actor_id: UUID | None = None
    step_name: str
    tool_input: dict[str, Any]
    tool_output: dict[str, Any]
    latency_ms: int
    token_count: int
    cost_usd: Decimal
    status: str
    created_at: datetime


class AuditLogPageResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[ExecutionLogResponse]


class DigestLeadItem(BaseModel):
    lead_id: UUID
    email: str
    full_name: str
    company_domain: str
    state: str
    total_score: float | None = None
    deal_value_usd: Decimal
    next_action: str


class DailyDigestResponse(BaseModel):
    generated_at: datetime
    high_priority_high_value: list[DigestLeadItem]
    stalled_in_approval: list[DigestLeadItem]
    low_intent_nurture: list[DigestLeadItem]
    markdown_digest: str
