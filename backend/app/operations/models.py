"""Operational tables (platform migration 6)."""
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint

from app.core.database import Base
from app.platform.timeutil import utcnow


class Resource(Base):
    """A real response resource registered by an organisation (not the BLACKOUT simulation units)."""

    __tablename__ = "resources"
    __table_args__ = (UniqueConstraint("organisation_id", "name", name="uq_resource_name"),)
    id = Column(Integer, primary_key=True)
    organisation_id = Column(Integer, ForeignKey("organisations.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    kind = Column(String(30), nullable=False)  # engine / crew / aircraft / vehicle / drone / equipment / other
    call_sign = Column(String(60))
    status = Column(String(20), nullable=False, default="available")  # available / assigned / en_route / on_scene / out_of_service
    capacity_value = Column(Float)
    capacity_unit = Column(String(30))  # persons / litres / kg ... as declared
    speed_kmh = Column(Float)  # typical travel speed if known; used only for straight-line estimates
    latitude = Column(Float)
    longitude = Column(Float)
    location_updated_at = Column(DateTime)
    location_source = Column(String(30))  # manual / field_report / gps
    home_base = Column(String(120))
    notes = Column(Text)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class ResourceAssignment(Base):
    """A human decision assigning a resource to an incident. `recommendation_json` keeps the algorithmic suggestion the
    person saw, if any; it is context, not the decision."""

    __tablename__ = "resource_assignments"
    id = Column(Integer, primary_key=True)
    resource_id = Column(Integer, ForeignKey("resources.id"), nullable=False, index=True)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False, index=True)
    organisation_id = Column(Integer, nullable=False, index=True)
    status = Column(String(20), nullable=False, default="assigned")  # assigned / en_route / on_scene / released / cancelled
    assigned_by_user_id = Column(Integer, nullable=False)
    decision = Column(String(20), nullable=False, default="human")
    recommendation_json = Column(Text)
    note = Column(Text)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
    closed_at = Column(DateTime)


class Alert(Base):
    """De-duplicated alert. `dedupe_key` collapses repeated observations of the same thing into one alert whose
    `occurrences`/`last_seen_at` grow. organisation_id NULL = platform-wide (e.g. satellite detections, stale feeds)."""

    __tablename__ = "alerts"
    __table_args__ = (UniqueConstraint("dedupe_key", name="uq_alert_dedupe"),)
    id = Column(Integer, primary_key=True)
    dedupe_key = Column(String(200), nullable=False)
    type = Column(String(40), nullable=False, index=True)  # thermal_detection / data_staleness / model_failure / incident_status / incident_assignment / resource_assignment
    severity = Column(String(20), nullable=False)  # info / advisory / warning / critical
    source = Column(String(60), nullable=False)
    title = Column(String(200), nullable=False)
    message = Column(Text)
    verification = Column(String(30), nullable=False, default="not_applicable")  # unverified_observation / human_confirmed / system / not_applicable
    organisation_id = Column(Integer, index=True)
    target_user_id = Column(Integer, index=True)
    incident_id = Column(Integer, index=True)
    related_ref = Column(Text)  # JSON
    occurrences = Column(Integer, nullable=False, default=1)
    first_seen_at = Column(DateTime, default=utcnow, nullable=False, index=True)
    last_seen_at = Column(DateTime, default=utcnow, nullable=False, index=True)


class AlertReceipt(Base):
    __tablename__ = "alert_receipts"
    __table_args__ = (UniqueConstraint("alert_id", "user_id", name="uq_alert_receipt"),)
    id = Column(Integer, primary_key=True)
    alert_id = Column(Integer, ForeignKey("alerts.id"), nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    read_at = Column(DateTime)
    acknowledged_at = Column(DateTime)
    ack_note = Column(Text)


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"
    user_id = Column(Integer, primary_key=True)
    min_severity = Column(String(20), nullable=False, default="info")
    muted_types = Column(Text, nullable=False, default="[]")  # JSON list
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
