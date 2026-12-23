"""ML inference for FIRELINE 360.

Serves predictions ONLY when ml_models/ contains a model artifact whose metadata says it passed the
acceptance gate in app.ml.train (temporal hold-out test). Otherwise the API reports that no validated
model is available. The heuristic assessment lives in app.services.heuristic_risk and is never mixed
into ML outputs.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import joblib
import numpy as np
import pandas as pd

from app.core.config import settings
from app.ml.features import FEATURE_COLUMNS, build_grid, compute_features, open_meteo_daily_to_frame
from app.services.weather_service import OpenMeteoClient, WeatherUnavailable

logger = logging.getLogger(__name__)

QUANTITY = "satellite_thermal_detection_probability"
QUANTITY_LABEL = "Probability of a VIIRS satellite thermal-anomaly detection (not a confirmed-wildfire probability)"

MODEL_FILE = "wildfire_model.joblib"
METADATA_FILE = "wildfire_model_metadata.json"


class MLInferenceService:
    _instance_lock = threading.Lock()
    _grid_cache: Optional[tuple[float, dict[str, Any]]] = None

    def __init__(self, model_dir: Optional[Path] = None, weather_client: Optional[OpenMeteoClient] = None):
        self.model_dir = Path(model_dir) if model_dir else settings.resolved_ml_model_dir
        self.weather = weather_client or OpenMeteoClient()
        self.model = None
        self.metadata: Optional[dict[str, Any]] = None
        self.load_error: Optional[str] = None
        self._load()

    # ------------------------------------------------------------------ loading
    def _load(self) -> None:
        model_path = self.model_dir / MODEL_FILE
        meta_path = self.model_dir / METADATA_FILE
        if not model_path.exists() or not meta_path.exists():
            self.load_error = "No trained model artifact found (run: python -m app.ml.dataset_builder, then python -m app.ml.train)"
            return
        try:
            metadata = json.loads(meta_path.read_text())
        except (OSError, ValueError) as exc:
            self.load_error = f"Model metadata unreadable: {exc}"
            return
        self.metadata = metadata
        if metadata.get("feature_columns") != FEATURE_COLUMNS:
            self.load_error = "Model feature schema does not match the current feature pipeline; retrain required"
            return
        if not metadata.get("validated"):
            self.load_error = "Model artifact exists but did not pass the acceptance gate; it is not served"
            return
        try:
            bundle = joblib.load(model_path)
        except Exception as exc:  # corrupted/incompatible pickle
            self.load_error = f"Model artifact could not be loaded: {type(exc).__name__}"
            return
        if bundle.get("feature_columns") != FEATURE_COLUMNS:
            self.load_error = "Model bundle feature schema mismatch; retrain required"
            return
        self.model = bundle["model"]
        logger.info("Loaded validated ML model %s v%s", metadata.get("model_name"), metadata.get("model_version"))

    @property
    def available(self) -> bool:
        return self.model is not None

    # ------------------------------------------------------------------ status
    def get_model_status(self) -> dict[str, Any]:
        md = self.metadata or {}
        return {
            "model_loaded": self.available,
            "validated": bool(md.get("validated")) and self.available,
            "model_name": md.get("model_name"),
            "model_version": md.get("model_version"),
            "model_family": md.get("model_family"),
            "trained_at_utc": md.get("trained_at_utc"),
            "quantity": QUANTITY,
            "quantity_label": QUANTITY_LABEL,
            "selection_protocol": md.get("selection_protocol"),
            "decision_threshold_method": md.get("decision_threshold_method"),
            "target": md.get("target"),
            "decision_threshold": md.get("decision_threshold"),
            "test_metrics": md.get("test_metrics"),
            "climatology_test_metrics": md.get("climatology_test_metrics"),
            "acceptance_gate": md.get("acceptance_gate"),
            "known_limitations": md.get("known_limitations", []),
            "prediction_mode": "ml_and_heuristic" if self.available else "heuristic_only",
            "reason_unavailable": None if self.available else self.load_error,
            "model_dir": str(self.model_dir),
            "last_checked": datetime.utcnow().isoformat() + "Z",
        }

    # ------------------------------------------------------------------ predict
    def predict_frame(self, features: pd.DataFrame) -> np.ndarray:
        if not self.available:
            raise RuntimeError("No validated ML model loaded")
        missing = [c for c in FEATURE_COLUMNS if c not in features.columns]
        if missing:
            raise ValueError(f"Missing features: {missing}")
        X = features[FEATURE_COLUMNS]
        if X.isna().any().any():
            raise ValueError("Features contain missing values")
        return self.model.predict_proba(X.to_numpy())[:, 1]

    def predict_grid(self) -> dict[str, Any]:
        """Detection likelihood per grid cell for today and tomorrow (UTC) from live Open-Meteo data."""
        status = self.get_model_status()
        if not self.available:
            return {"available": False, "reason": self.load_error, "model": status, "cells": []}

        cached = MLInferenceService._grid_cache
        if cached and time.time() - cached[0] < 1800:
            return cached[1]

        cells = build_grid(settings.bbox_tuple)
        try:
            payloads = self.weather.daily_recent([c.lat_center for c in cells], [c.lon_center for c in cells], past_days=40, forecast_days=1)
        except WeatherUnavailable as exc:
            return {"available": False, "reason": f"Weather inputs unavailable: {exc}", "model": status, "cells": []}

        threshold = float(self.metadata.get("decision_threshold", 0.5))
        today = pd.Timestamp(datetime.utcnow().date())
        out_cells = []
        today_rows: list[pd.DataFrame] = []  # today's inputs, for input-distribution monitoring only
        for cell, payload in zip(cells, payloads):
            try:
                daily = open_meteo_daily_to_frame(payload)
                feats = compute_features(daily, cell)
            except ValueError as exc:
                out_cells.append({"cell_id": cell.cell_id, "error": str(exc)})
                continue
            entry: dict[str, Any] = {
                "cell_id": cell.cell_id,
                "lat_center": cell.lat_center,
                "lon_center": cell.lon_center,
                "bounds": {"south": cell.south, "west": cell.west, "north": cell.south + 0.25, "east": cell.west + 0.25},
                "predictions": [],
            }
            for target in (today, today + pd.Timedelta(days=1)):
                if target not in feats.index or feats.loc[[target]].isna().any().any():
                    entry["predictions"].append({"date": target.date().isoformat(), "probability": None, "note": "insufficient weather history"})
                    continue
                p = float(self.predict_frame(feats.loc[[target]])[0])
                if target == today:
                    today_rows.append(feats.loc[[target], FEATURE_COLUMNS])
                entry["predictions"].append({"date": target.date().isoformat(), "probability": p, "above_threshold": p >= threshold})
            out_cells.append(entry)

        result = {
            "available": True,
            "generated_at_utc": datetime.utcnow().isoformat() + "Z",
            "model": status,
            "threshold": threshold,
            "quantity": QUANTITY,
            "quantity_label": QUANTITY_LABEL,
            "interpretation": "Calibrated probability that VIIRS S-NPP detects >=1 nominal/high-confidence thermal anomaly in the cell that UTC day. Not a confirmed-wildfire probability.",
            "weather_source": "Open-Meteo forecast API (daily, past 40 days + today)",
            "cells": out_cells,
            "input_summary": None if not today_rows else {
                "date": today.date().isoformat(), "cells": len(today_rows),
                "feature_means": {k: round(float(v), 4) for k, v in pd.concat(today_rows)[FEATURE_COLUMNS].mean().items()}},
        }
        MLInferenceService._grid_cache = (time.time(), result)
        return result


    def point_forecast(self, latitude: float, longitude: float) -> dict[str, Any]:
        """Forecast for the 0.25° grid cell that contains a point (no interpolation between cells)."""
        from app.ml.features import cell_for_point

        cell_id = cell_for_point(latitude, longitude, settings.bbox_tuple)
        if cell_id is None:
            return {"available": False, "reason": f"Point is outside the modelled region {settings.region_bbox}", "cell": None}
        grid = self.predict_grid()
        if not grid.get("available"):
            return {"available": False, "reason": grid.get("reason"), "cell": cell_id}
        cell = next((c for c in grid["cells"] if c["cell_id"] == cell_id), None)
        return {
            "available": cell is not None and "predictions" in cell,
            "query": {"latitude": latitude, "longitude": longitude},
            "cell": cell,
            "threshold": grid["threshold"],
            "quantity": QUANTITY,
            "quantity_label": QUANTITY_LABEL,
            "note": "Value applies to the whole ~28 km grid cell, not the exact point.",
            "generated_at_utc": grid.get("generated_at_utc"),
            "model_version": grid["model"].get("model_version"),
        }


_service: Optional[MLInferenceService] = None


def get_ml_service(reload: bool = False) -> MLInferenceService:
    global _service
    with MLInferenceService._instance_lock:
        if _service is None or reload:
            _service = MLInferenceService()
            MLInferenceService._grid_cache = None
        return _service
