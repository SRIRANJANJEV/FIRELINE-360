"""Platform data model (existing engine tables fire_events, weather_observations, ingestion_runs are untouched).

Ownership: every user, incident and audit row belongs to an Organisation. Columns added after schema v3 are created
for existing databases by migration 4 (ALTER TABLE ... ADD COLUMN), and directly by create_all for new databases.
"""
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint

from app.core.database import Base
from app.platform.timeutil import utcnow


class SchemaMigration(Base):
    __tablename__ = "schema_migrations"
    version = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    applied_at = Column(DateTime, default=utcnow, nullable=False)


class Organisation(Base):
    __tablename__ = "organisations"
    id = Column(Integer, primary_key=True)
    slug = Column(String(60), unique=True, nullable=False, index=True)  # public organisation identifier
    name = Column(String(200), nullable=False)
    kind = Column(String(40), nullable=False, default="other")  # forestry / disaster_management / research / other
    created_at = Column(DateTime, default=utcnow, nullable=False)
    # v4
    status = Column(String(20), nullable=False, default="active")  # active / suspended
    contact_email = Column(String(254))
    region = Column(String(120))
    settings_json = Column(Text)  # organisation configuration (JSON object)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("email", name="uq_user_email"),)
    id = Column(Integer, primary_key=True)
    organisation_id = Column(Integer, ForeignKey("organisations.id"), nullable=False, index=True)
    email = Column(String(254), nullable=False)  # stored lower-case
    display_name = Column(String(200), nullable=False)
    role = Column(String(30), nullable=False, default="observer")
    is_active = Column(Integer, nullable=False, default=1)  # legacy flag kept in sync with status
    created_at = Column(DateTime, default=utcnow, nullable=False)
    # v4
    status = Column(String(20), nullable=False, default="pending")  # pending / active / deactivated
    password_hash = Column(String(255))
    failed_logins = Column(Integer, nullable=False, default=0)
    locked_until = Column(DateTime)
    last_login_at = Column(DateTime)
    password_changed_at = Column(DateTime)
    job_title = Column(String(120))
    phone = Column(String(40))
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class AuthSession(Base):
    """Server-side session. Only SHA-256 digests of the access and refresh tokens are stored."""

    __tablename__ = "auth_sessions"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    access_hash = Column(String(64), nullable=False, unique=True, index=True)
    refresh_hash = Column(String(64), nullable=False, unique=True, index=True)
    prev_refresh_hash = Column(String(64), index=True)  # for refresh-token reuse detection
    access_expires_at = Column(DateTime, nullable=False)
    refresh_expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    last_used_at = Column(DateTime)
    revoked_at = Column(DateTime)
    revoked_reason = Column(String(60))
    ip = Column(String(64))
    user_agent = Column(String(200))


class AuthToken(Base):
    """Single-use activation / password-reset tokens (digest only)."""

    __tablename__ = "auth_tokens"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    purpose = Column(String(20), nullable=False)  # activation / reset
    token_hash = Column(String(64), nullable=False, unique=True)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime)
    created_by_user_id = Column(Integer)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class Incident(Base):
    """An operator-declared incident. Satellite detections and model outputs are only ever EVIDENCE; they never create
    or confirm an incident automatically. Confirmation requires a person with the incidents.confirm permission."""

    __tablename__ = "incidents"
    id = Column(Integer, primary_key=True)
    organisation_id = Column(Integer, ForeignKey("organisations.id"), nullable=False, index=True)  # assigned organisation
    title = Column(String(200), nullable=False)
    status = Column(String(30), nullable=False, default="draft", index=True)
    severity = Column(String(20), nullable=False, default="unknown")
    latitude = Column(Float)
    longitude = Column(Float)
    description = Column(Text)
    source = Column(String(60), nullable=False, default="manual")  # detection source: manual / field_report / satellite_detection / engine_alert / public_report
    source_ref = Column(String(120))
    created_by = Column(String(120), nullable=False, default="unknown")  # display attribution
    created_at = Column(DateTime, default=utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    # v4
    public_id = Column(String(30), unique=True, index=True)  # INC-YYYY-NNNNNN
    location_name = Column(String(200))
    observation_time = Column(DateTime)  # when the phenomenon was observed (UTC), distinct from created_at
    created_by_user_id = Column(Integer, ForeignKey("users.id"))
    responsible_user_id = Column(Integer, ForeignKey("users.id"), index=True)
    confirmed_by_user_id = Column(Integer, ForeignKey("users.id"))
    confirmed_at = Column(DateTime)
    # v7: field verification, a separate axis from the lifecycle status. Records whether people on the ground have
    # verified the incident. Never set by satellite detections or models.
    verification_status = Column(String(20), nullable=False, default="unreviewed", index=True)
    verification_by_user_id = Column(Integer, ForeignKey("users.id"))
    verification_at = Column(DateTime)
    verification_basis = Column(Text)


class IncidentEvent(Base):
    """Append-only incident timeline: creation, status changes, notes, field observations, assignments, evidence."""

    __tablename__ = "incident_events"
    id = Column(Integer, primary_key=True)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False, index=True)
    kind = Column(String(30), nullable=False)
    from_status = Column(String(30))
    to_status = Column(String(30))
    note = Column(Text)
    actor = Column(String(120), nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    actor_user_id = Column(Integer)  # v4
    client_ref = Column(String(64), index=True)  # v6: idempotency key from offline/field clients


class IncidentEvidence(Base):
    __tablename__ = "incident_evidence"
    id = Column(Integer, primary_key=True)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False, index=True)
    kind = Column(String(30), nullable=False)  # satellite_detection / photo / document / link / model_output / field_observation
    reference = Column(String(500), nullable=False)
    description = Column(Text)
    observed_at = Column(DateTime)
    added_by_user_id = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class AuditLog(Base):
    """Append-only, hash-chained audit trail. UPDATE/DELETE are blocked by database triggers (migration 4)."""

    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True)
    at = Column(DateTime, default=utcnow, nullable=False, index=True)
    actor = Column(String(120), nullable=False)
    action = Column(String(60), nullable=False, index=True)
    entity = Column(String(60), nullable=False)
    entity_id = Column(String(60))
    request_id = Column(String(64))
    detail = Column(Text)
    # v4
    actor_user_id = Column(Integer, index=True)
    organisation_id = Column(Integer, index=True)
    ip = Column(String(64))
    outcome = Column(String(20), default="success")  # success / failure / denied
    prev_hash = Column(String(64))
    entry_hash = Column(String(64))


class PredictionRecord(Base):
    __tablename__ = "prediction_records"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=utcnow, nullable=False, index=True)
    engine = Column(String(40), nullable=False, index=True)
    model_version = Column(String(60), nullable=False)
    quantity = Column(String(80), nullable=False)
    subject = Column(String(120), nullable=False)
    input_hash = Column(String(64))
    output = Column(Text, nullable=False)
    request_id = Column(String(64))
    # v5: execution monitoring and reproducibility
    status = Column(String(20), default="ok")  # ok / partial / unavailable / failed
    duration_ms = Column(Float)
    error = Column(Text)
    missing_inputs = Column(Text)  # JSON
    input_freshness = Column(Text)  # JSON: data_as_of per input source
    artifact_sha256 = Column(String(64))
    registry_entry_id = Column(Integer)
    actor_user_id = Column(Integer)


class OllamaConfig(Base):
    """Persisted Ollama configuration (selected model, etc.). Single row, always ID=1."""
    __tablename__ = "ollama_config"
    id = Column(Integer, primary_key=True, default=1)
    selected_model = Column(String(200))  # The model name selected for the AI assistant
    selection_reason = Column(Text)  # Why this model was selected (manual/auto/previous)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
