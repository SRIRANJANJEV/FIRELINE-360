"""Tables owned by the intelligence layer (created by platform migration 5)."""
from sqlalchemy import Column, DateTime, Float, Integer, String, Text, UniqueConstraint

from app.core.database import Base
from app.platform.timeutil import utcnow


class SensorObservation(Base):
    """Normalised point observation from an environmental station or IoT sensor.

    `value` is NULL when the reading is missing; a missing reading is never stored as 0. `raw_value`/`raw_unit` keep
    what the provider sent; `value`/`unit` are canonical (see app.intelligence.ingestion.CANONICAL)."""

    __tablename__ = "sensor_observations"
    __table_args__ = (UniqueConstraint("source_id", "station_id", "variable", "observed_at", name="uq_sensor_obs"),)
    id = Column(Integer, primary_key=True)
    source_id = Column(String(60), nullable=False, index=True)
    station_id = Column(String(80), nullable=False, index=True)
    latitude = Column(Float)
    longitude = Column(Float)
    location_precision_m = Column(Float)  # as declared by the provider; NULL = unknown
    variable = Column(String(40), nullable=False, index=True)
    value = Column(Float)
    unit = Column(String(20), nullable=False)
    raw_value = Column(String(60))
    raw_unit = Column(String(20))
    quality = Column(Float)  # provider quality 0..1 if supplied (sensor uncertainty indicator)
    status = Column(String(20), nullable=False)  # valid / missing
    observed_at = Column(DateTime, nullable=False, index=True)
    received_at = Column(DateTime, default=utcnow, nullable=False)
    organisation_id = Column(Integer, index=True)


class ModelRegistryEntry(Base):
    """One registered model artifact. Status transitions are human decisions; `deployed` is only ever set by runtime
    verification (the engine actually loads this artifact), never by a score comparison."""

    __tablename__ = "model_registry"
    __table_args__ = (UniqueConstraint("engine", "model_id", "version", "artifact_sha256", name="uq_model_artifact"),)
    id = Column(Integer, primary_key=True)
    engine = Column(String(40), nullable=False, index=True)
    model_id = Column(String(120), nullable=False)
    version = Column(String(60), nullable=False)
    model_type = Column(String(80), nullable=False)
    quantity = Column(String(120))
    artifact_path = Column(String(400))
    artifact_sha256 = Column(String(64))
    training_dataset_ref = Column(Text)  # JSON
    trained_at = Column(DateTime)
    evaluation_metrics = Column(Text)  # JSON
    validation_methodology = Column(Text)
    limitations = Column(Text)  # JSON list
    status = Column(String(20), nullable=False, default="candidate")  # candidate / validated / approved / deployed / retired
    status_note = Column(Text)
    runtime_loaded = Column(Integer, nullable=False, default=0)  # 1 if the engine currently loads this artifact
    integrity = Column(String(30), nullable=False, default="unverified")  # ok / artifact_missing / artifact_changed / unverified
    registered_at = Column(DateTime, default=utcnow, nullable=False)
    last_verified_at = Column(DateTime)
    validated_by_user_id = Column(Integer)
    approved_by_user_id = Column(Integer)
    approved_at = Column(DateTime)
