"""Validation schemas (request/response contracts) for platform endpoints. Times are serialised as ISO-8601 'Z'."""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from app.platform.timeutil import iso_z

Severity = Literal["unknown", "low", "moderate", "high", "extreme"]
Status = Literal["draft", "reported", "under_investigation", "confirmed", "active_response", "monitoring", "resolved", "archived"]
Source = Literal["manual", "field_report", "public_report", "satellite_detection", "engine_alert"]
Role = Literal["super_admin", "org_admin", "analyst", "field_operator", "observer"]
# Pragmatic email syntax check (no extra dependency); deliverability is never assumed.
EmailStr = Annotated[str, Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
EvidenceKind = Literal["satellite_detection", "photo", "document", "link", "model_output", "field_observation"]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    @field_serializer("*", when_used="json")
    def _dt(self, v):
        return iso_z(v) if isinstance(v, datetime) else v


# ---------------------------------------------------------------- auth ----------------------------------------------------------
class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    include_refresh_in_body: bool = False  # for non-browser API clients; browsers use the httpOnly cookie


class RefreshIn(BaseModel):
    refresh_token: str | None = Field(default=None, max_length=200)


class TokenPasswordIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=1, max_length=256)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class ProfileIn(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=200)
    job_title: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)


class RegisterIn(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=1, max_length=256)
    organisation_slug: str = Field(min_length=2, max_length=60)


class ForgotIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)


# ---------------------------------------------------------------- orgs / users ---------------------------------------------------
class OrgCreate(BaseModel):
    slug: str = Field(min_length=2, max_length=60, pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str = Field(min_length=2, max_length=200)
    kind: Literal["forestry", "disaster_management", "research", "other"] = "other"
    contact_email: EmailStr | None = None
    region: str | None = Field(default=None, max_length=120)


class OrgUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    contact_email: EmailStr | None = None
    region: str | None = Field(default=None, max_length=120)
    settings: dict | None = None


class OrgStatusIn(BaseModel):
    status: Literal["active", "suspended"]


class OrgOut(_Out):
    id: int
    slug: str
    name: str
    kind: str
    status: str | None
    contact_email: str | None
    region: str | None
    settings_json: str | None
    created_at: datetime
    updated_at: datetime | None


class UserCreate(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=2, max_length=200)
    role: Role = "observer"
    organisation_id: int | None = None  # super admin only; others create in their own organisation
    job_title: str | None = Field(default=None, max_length=120)


class RoleIn(BaseModel):
    role: Role


class UserStatusIn(BaseModel):
    status: Literal["active", "deactivated"]


class UserOut(_Out):
    id: int
    organisation_id: int
    email: str
    display_name: str
    role: str
    status: str | None
    job_title: str | None
    phone: str | None
    last_login_at: datetime | None
    locked_until: datetime | None
    created_at: datetime


class SessionOut(_Out):
    id: int
    created_at: datetime
    last_used_at: datetime | None
    access_expires_at: datetime
    refresh_expires_at: datetime
    revoked_at: datetime | None
    revoked_reason: str | None
    ip: str | None
    user_agent: str | None


# ---------------------------------------------------------------- incidents ------------------------------------------------------
class IncidentCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    status: Literal["draft", "reported"] = "draft"
    severity: Severity = "unknown"
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    location_name: str | None = Field(default=None, max_length=200)
    observation_time: datetime | None = None
    description: str | None = Field(default=None, max_length=5000)
    source: Source = "manual"
    source_ref: str | None = Field(default=None, max_length=120)
    organisation_id: int | None = None  # super admin only


class StatusChange(BaseModel):
    status: Status
    note: str | None = Field(default=None, max_length=2000)
    expected_status: Status | None = None  # optimistic concurrency for offline/field clients (409 if it changed)


class VerificationChange(BaseModel):
    status: Literal["unreviewed", "under_review", "field_verified", "not_verified"]
    note: str | None = Field(default=None, max_length=2000)
    expected_status: Literal["unreviewed", "under_review", "field_verified", "not_verified"] | None = None


class NoteIn(BaseModel):
    note: str = Field(min_length=1, max_length=2000)
    kind: Literal["note", "field_observation"] = "note"
    client_ref: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")  # idempotency key


class EvidenceIn(BaseModel):
    kind: EvidenceKind
    reference: str = Field(min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=2000)
    observed_at: datetime | None = None


class AssignIn(BaseModel):
    responsible_user_id: int | None


class ResourceIn(BaseModel):
    resource: str = Field(min_length=1, max_length=120)
    action: Literal["assigned", "en_route", "on_scene", "released"]
    note: str | None = Field(default=None, max_length=1000)


class IncidentEventOut(_Out):
    id: int
    kind: str
    from_status: str | None
    to_status: str | None
    note: str | None
    actor: str
    actor_user_id: int | None
    client_ref: str | None = None
    created_at: datetime


class EvidenceOut(_Out):
    id: int
    kind: str
    reference: str
    description: str | None
    observed_at: datetime | None
    added_by_user_id: int
    created_at: datetime


class IncidentOut(_Out):
    id: int
    public_id: str | None
    organisation_id: int
    title: str
    status: str
    severity: str
    latitude: float | None
    longitude: float | None
    location_name: str | None
    observation_time: datetime | None
    description: str | None
    source: str
    source_ref: str | None
    created_by: str
    created_by_user_id: int | None
    responsible_user_id: int | None
    confirmed_by_user_id: int | None
    confirmed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    verification_status: str = "unreviewed"
    verification_by_user_id: int | None = None
    verification_at: datetime | None = None
    verification_basis: str | None = None


class AuditOut(_Out):
    id: int
    at: datetime
    actor: str
    actor_user_id: int | None
    organisation_id: int | None
    action: str
    entity: str
    entity_id: str | None
    outcome: str | None
    ip: str | None
    request_id: str | None
    detail: str | None
