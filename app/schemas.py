from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Category(StrEnum):
    ACCESS = "access"
    NETWORK = "network"
    HARDWARE = "hardware"
    SOFTWARE = "software"
    EMAIL = "email"
    PRINTER = "printer"
    SECURITY = "security"
    OTHER = "other"


class Urgency(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Impact(StrEnum):
    SINGLE_USER = "single_user"
    TEAM = "team"
    DEPARTMENT = "department"
    COMPANY = "company"


class TicketStatus(StrEnum):
    NEW = "new"
    TRIAGED = "triaged"
    NEEDS_INFO = "needs_info"
    CLOSED = "closed"


class TriageSource(StrEnum):
    LLM = "llm"
    FALLBACK = "fallback"
    FAKE = "fake"


class TicketCreate(BaseModel):
    external_id: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=5, max_length=160)
    description: str = Field(default="", max_length=5000)
    requester_department: str | None = Field(default=None, max_length=100)

    @field_validator("external_id", "title", mode="before")
    @classmethod
    def strip_required_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("description", mode="before")
    @classmethod
    def strip_description(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("requester_department", mode="before")
    @classmethod
    def normalize_department(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value


class TriageOutput(BaseModel):
    category: Category
    urgency: Urgency
    impact: Impact
    confidence: float = Field(..., ge=0.0, le=1.0)
    possible_duplicate_of: UUID | None = None
    missing_information: list[str] = Field(default_factory=list, max_length=5)
    suggested_next_action: str = Field(..., min_length=10, max_length=300)
    draft_reply: str = Field(..., min_length=10, max_length=800)

    @field_validator("missing_information")
    @classmethod
    def clean_missing_information(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if isinstance(item, str) and item.strip()]
        if len(cleaned) > 5:
            raise ValueError("missing_information must contain at most 5 items")
        return cleaned

    def validate_duplicate_target(
        self,
        ticket_id: UUID,
        known_ticket_ids: set[UUID] | None = None,
    ) -> None:
        if self.possible_duplicate_of is None:
            return
        if self.possible_duplicate_of == ticket_id:
            raise ValueError("possible_duplicate_of cannot reference the same ticket")
        if known_ticket_ids is not None and self.possible_duplicate_of not in known_ticket_ids:
            raise ValueError("possible_duplicate_of references an unknown ticket")


class TriageRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    request_id: str
    ticket_id: UUID
    source: TriageSource
    model: str
    prompt_version: str
    latency_ms: int
    input_tokens: int | None
    output_tokens: int | None
    estimated_cost_usd: float
    fallback_reason: str | None
    category: Category
    urgency: Urgency
    impact: Impact
    confidence: float
    result: TriageOutput
    created_at: datetime


class TicketRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    external_id: str
    title: str
    description: str
    requester_department: str | None
    status: TicketStatus
    latest_category: Category | None
    latest_urgency: Urgency | None
    created_at: datetime
    updated_at: datetime


class TicketDetailRead(TicketRead):
    latest_triage: TriageRunRead | None = None


class TicketListResponse(BaseModel):
    items: list[TicketRead]
    total: int
    limit: int
    offset: int


class MetricsSummary(BaseModel):
    total_tickets: int
    total_triage_runs: int
    by_category: dict[str, int]
    by_urgency: dict[str, int]
    by_source: dict[str, int]
    average_latency_ms: float
    fallback_rate: float


class HealthResponse(BaseModel):
    status: str
    database: str
