"""Standard response envelope for /api/intel.

The envelope standardises METADATA (what kind of information this is, where it came from, how fresh, how uncertain).
It never changes the engine's payload or merges different quantities into one meaning: `data` is the engine/service
output, `quantity` names exactly what the numbers mean.

kind:
  observation  a sensor/satellite measurement (e.g. FIRMS thermal anomaly) - unverified unless stated
  incident     an operator-declared incident (confirmed only by authorised personnel)
  prediction   a model output (probabilistic, with model version)
  simulation   a physics/ensemble simulation output (competition grid)
  environment  environmental conditions (observed or model-analysed, labelled per value)
  historical   archived observations
  registry / monitoring / catalog   platform metadata
"""
from __future__ import annotations

from typing import Any

from app.platform.timeutil import iso_z, utcnow

KINDS = {"observation", "incident", "prediction", "simulation", "environment", "historical", "registry", "monitoring", "catalog", "geo"}


def envelope(kind: str, product: str, data: Any, *, engine: str | None = None, model_version: str | None = None, quantity: str | None = None,
             data_as_of: str | None = None, freshness: str | dict | None = None, provenance: dict | None = None,
             uncertainty: dict | None = None, limitations: list[str] | None = None, prediction_record_id: int | None = None) -> dict:
    assert kind in KINDS, kind
    return {"kind": kind, "product": product, "engine": engine, "model_version": model_version, "quantity": quantity,
            "generated_at": iso_z(utcnow()), "data_as_of": data_as_of,
            "freshness": freshness if isinstance(freshness, dict) or freshness is None else {"freshness": freshness},
            "provenance": provenance or {}, "uncertainty": uncertainty or {}, "limitations": limitations or [],
            "prediction_record_id": prediction_record_id, "data": data}
