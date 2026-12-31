"""Request / response bodies of the v1 API (these define openapi.yaml)."""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

from ..common.zones import N_ZONES

Category = Literal["code_db", "ai_chat", "messaging", "office", "cbs", "browser_other", "other"]
Tier = Literal["unknown", "low", "medium", "high"]
MAX_NS = 600_000_000_000         # sanity bound only (a key can be held for a long time); features clip outliers
UUID_RE = r"^[0-9a-fA-F-]{36}$"


class EnrollmentCodeRequest(BaseModel):
    employee_id: str = Field(min_length=1, max_length=64)


class EnrollmentCode(BaseModel):
    employee_id: str
    enrollment_code: str = Field(..., description="shown once; goes into agent.yaml on this person's laptop")
    expires_at: datetime


class RegisterRequest(BaseModel):
    enrollment_code: str = Field(..., description="the one-time code issued to this employee_id")
    employee_id: str = Field(min_length=1, max_length=64)
    hostname: str = Field(default="", max_length=128)
    agent_version: str = Field(default="", max_length=32)


class RegisterResponse(BaseModel):
    user_id: int
    device_id: int
    device_token: str


class Chunk(BaseModel):
    """`bag`: events are [zone_a, zone_b, dwell_a_ns, down_down_ns], order meaningless.
    `ordered`: events are [t_down_ns, t_up_ns, zone], sorted by t_down_ns."""
    format: Literal["bag", "ordered"]
    burst_id: str = Field(pattern=UUID_RE)
    category: Category
    layout: str = Field(pattern=r"^(en|other|bn-[a-z]{1,10})$")
    started_at_ns: int = Field(ge=0)
    n_keys: int = Field(ge=1, le=100_000)
    events: list[list[int]] = Field(min_length=1, max_length=100_000)

    @model_validator(mode="after")
    def _check_events(self) -> "Chunk":
        if self.format == "bag":
            for r in self.events:
                if len(r) != 4 or not (0 <= r[0] < N_ZONES and 0 <= r[1] < N_ZONES):
                    raise ValueError("bag record must be [zone_a, zone_b, dwell_a_ns, dd_ns]")
                if not (0 <= r[2] <= MAX_NS and 0 <= r[3] <= MAX_NS):
                    raise ValueError("bag record timing out of range")
        else:
            prev = -1
            for r in self.events:
                if len(r) != 3 or not 0 <= r[2] < N_ZONES:
                    raise ValueError("ordered record must be [t_down_ns, t_up_ns, zone]")
                if r[1] < r[0] or r[1] - r[0] > MAX_NS or r[0] < prev:
                    raise ValueError("ordered record timing invalid or not sorted")
                prev = r[0]
        return self


class IngestRequest(BaseModel):
    session_id: str = Field(pattern=UUID_RE)
    agent_version: str = Field(default="", max_length=32)
    chunks: list[Chunk] = Field(max_length=2000)


class IngestResponse(BaseModel):
    accepted: int
    duplicates: int


class UserRef(BaseModel):
    user_id: int
    employee_id: str
    display_name: str


class RiskResponse(BaseModel):
    """What the CBS polls. `tier` drives the action: low = nothing, medium = "Is this you?",
    high = step-up OTP (production). `unknown` = not enrolled yet or no recent typing."""
    user_id: int
    employee_id: str
    enrolled: bool
    score: Optional[float] = Field(None, description="latest window score, 0 = owner .. 1 = impostor")
    risk: Optional[float] = Field(None, description="EWMA-smoothed session risk, 0..1")
    tier: Tier
    attributed_user: Optional[UserRef] = Field(None, description="enrolled user the typing matches best, if anomalous")
    tolerance_active: bool = False
    updated_at: Optional[datetime] = None


class UserCreate(BaseModel):
    employee_id: str = Field(min_length=1, max_length=64)
    display_name: str = Field(default="", max_length=128)


class UserPatch(BaseModel):
    display_name: Optional[str] = Field(None, max_length=128)
    active: Optional[bool] = None


class Enrollment(BaseModel):
    keys: int
    required: int
    days: int = Field(0, description="different local days with typing data")
    required_days: int = 3
    ready: bool = Field(..., description="enough keys AND enough different days to learn this person's typing")


class UserSummary(BaseModel):
    user_id: int
    employee_id: str
    display_name: str
    active: bool
    devices: int
    last_seen_at: Optional[datetime] = Field(None, description="last time any of the user's agents contacted the server")
    last_data_at: Optional[datetime] = Field(None, description="last time typing data arrived")
    keys_total: int
    keys_today: int
    keys_by_category: dict[str, int]
    first_data_day: Optional[str] = Field(None, description="first local day (YYYY-MM-DD) with typing data")
    days_since_start: int = Field(0, description="pilot day number for this user: 1 on the first day with data")
    enrollment: Enrollment


class DailyCount(BaseModel):
    day: str            # YYYY-MM-DD in the configured local time zone
    category: str
    layout: str
    keys: int
    chunks: int


class AlertOut(BaseModel):
    id: int
    user: UserRef
    tier: Literal["medium", "high"]
    risk: float
    attributed_user: Optional[UserRef] = None
    status: Literal["open", "confirmed_self", "incident"]
    created_at: datetime
    responded_at: Optional[datetime] = None


class AlertResponse(BaseModel):
    answer: Literal["yes", "no"] = Field(description='"yes" = it was me, "no" = it was not me (creates an incident)')


class ScoreRequest(BaseModel):
    """Score records without storing them (used by the demo and by integration tests)."""
    category: Category = "other"
    layout: str = "en"
    events: list[list[int]] = Field(min_length=1, max_length=5000, description="bag records")


class ScoreResponse(BaseModel):
    score: float
    tier: Tier
    attributed_user: Optional[UserRef] = None
    model_id: Optional[int] = None


class DeleteResult(BaseModel):
    deleted: dict[str, int]


class Health(BaseModel):
    status: str
    version: str
    database: str
