"""Read-only engine registry: a stable interface between the platform and the two intelligence engines.

Adapters only READ engine status/metadata (model metadata, evaluation files, manifests). They never load training
code, change artifacts, alter feature order or re-run predictions.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any, Callable


@dataclass
class EngineDescriptor:
    key: str
    name: str
    domain: str
    status: str  # available / unavailable
    model_version: str | None
    quantities: list[str]
    validation: str
    limitations: list[str]
    api: list[str]
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _nilgiris() -> EngineDescriptor:
    from app.ml.inference_service import QUANTITY, get_ml_service

    st = get_ml_service().get_model_status()
    return EngineDescriptor(
        key="nilgiris", name="Nilgiris satellite-detection likelihood engine", domain="regional risk forecasting (Nilgiris, India)",
        status="available" if st.get("model_loaded") else "unavailable (heuristic indicator still served)",
        model_version=st.get("model_version"),
        quantities=[QUANTITY, "heuristic_fire_weather_indicator"],
        validation="Rolling-origin temporal validation on NASA FIRMS archive labels; acceptance gate (see docs/MODEL_EVALUATION.md).",
        limitations=["Predicts satellite thermal-detection probability, not confirmed fire.",
                     "Heuristic indicator is rule-based and separate from the ML model."],
        api=["/api/risk/ml-forecast", "/api/risk/ml-forecast/point", "/api/risk/predict"],
        detail={k: st.get(k) for k in ("validated", "model_family", "trained_at_utc", "prediction_mode", "reason_unavailable")},
    )


def _blackout() -> EngineDescriptor:
    from app.competition.blackout import data as D
    from app.core.config import BACKEND_DIR

    v2 = BACKEND_DIR / "competition_outputs" / "blackout_v2" / "evaluation.json"
    v1 = D.OUTPUT_DIR / "evaluation.json"
    ev2 = json.loads(v2.read_text()) if v2.exists() else None
    primary = "v2" if ev2 and ev2.get("decision", {}).get("adopt_v2") else ("v1" if v1.exists() else None)
    version = (f"v2-{ev2['pipeline_version']}" if primary == "v2" else
               f"v1-{json.loads(v1.read_text())['pipeline_version']}" if primary == "v1" else None)
    return EngineDescriptor(
        key="blackout", name="BLACKOUT wind-shift simulation engine (PS1 competition)", domain="64x64 grid fire-state estimation, spread simulation, unit allocation",
        status="available" if primary else "unavailable", model_version=version,
        quantities=["burning_now", "affected_now", "new_affected_3", "new_affected_6", "unit_allocation"],
        validation="CAL01 forward-chaining evaluation only; BLIND01/BLIND02 are unlabelled and unevaluated.",
        limitations=["Competition simulation data, not real fires.", "Resource metrics are predicted-risk coverage; containment is not measured."],
        api=["/api/blackout/status", "/api/blackout/scenarios", "/api/blackout/{scenario}/{cutoff}", "/api/blackout/benchmark", "/api/blackout/analysis"],
        detail={"primary_version": primary, "data_present": D.raw_present()},
    )


REGISTRY: dict[str, Callable[[], EngineDescriptor]] = {"nilgiris": _nilgiris, "blackout": _blackout}


def describe_all() -> list[dict]:
    out = []
    for key, fn in REGISTRY.items():
        try:
            out.append(fn().to_dict())
        except Exception as e:  # an engine failing to describe itself must not take the platform down
            out.append({"key": key, "status": "unavailable", "error": type(e).__name__})
    return out
