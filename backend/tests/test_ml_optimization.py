"""Regression tests for the v2 model-selection protocol, promotion safety and ML API integration."""
import json
import pickle
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression

from app.ml.calibration import PlattCalibratedModel
from app.ml.features import FEATURE_COLUMNS, build_grid
from app.ml.inference_service import METADATA_FILE, MODEL_FILE, QUANTITY, MLInferenceService
from app.ml.optimize import promote_candidate, select_config

FAM = {"lr": "logistic_regression", "hgb": "hist_gradient_boosting", "rf": "random_forest"}


def test_selection_picks_best_when_clearly_better():
    scores = {"lr": [0.20, 0.21, 0.19, 0.22], "rf": [0.30, 0.31, 0.29, 0.32]}
    assert select_config(scores, FAM)["chosen"] == "rf"


def test_selection_one_se_rule_prefers_simpler_equivalent():
    scores = {"rf": [0.300, 0.250, 0.350, 0.200], "hgb": [0.298, 0.252, 0.346, 0.199], "lr": [0.20, 0.15, 0.25, 0.10]}
    sel = select_config(scores, FAM)
    assert sel["best_by_mean"] == "rf"
    assert "hgb" in sel["equivalent_within_1se"] and "lr" not in sel["equivalent_within_1se"]
    assert sel["chosen"] == "hgb"


def test_selection_uses_only_the_scores_it_is_given():
    # The function has no access to test data: identical validation scores give identical choices.
    s = {"rf": [0.3, 0.2], "hgb": [0.1, 0.1]}
    assert select_config(s, FAM) == select_config(json.loads(json.dumps(s)), FAM)


def test_platt_calibrator_is_monotonic_and_picklable():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(400, 3)); y = (X[:, 0] + rng.normal(scale=0.5, size=400) > 1).astype(int)
    base = LogisticRegression().fit(X, y)
    a, b = PlattCalibratedModel.fit_params(base.predict_proba(X)[:, 1], y)
    m = pickle.loads(pickle.dumps(PlattCalibratedModel(base, a, b)))
    raw = np.linspace(0.01, 0.99, 50)
    assert np.all(np.diff(m.calibrate(raw)) > 0)
    p = m.predict_proba(X)
    assert p.shape == (400, 2) and np.allclose(p.sum(axis=1), 1)


def _write_bundle(d: Path, validated: bool, version: str):
    d.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": "dummy", "feature_columns": FEATURE_COLUMNS}, d / MODEL_FILE)
    (d / METADATA_FILE).write_text(json.dumps({"validated": validated, "model_version": version, "feature_columns": FEATURE_COLUMNS}))
    (d / "evaluation_report.json").write_text("{}")


def test_promotion_refuses_unvalidated_candidate_and_keeps_active(tmp_path):
    active, cand = tmp_path / "active", tmp_path / "cand"
    _write_bundle(active, True, "1.0.0"); _write_bundle(cand, False, "2.0.0")
    assert promote_candidate(cand, active) is False
    assert json.loads((active / METADATA_FILE).read_text())["model_version"] == "1.0.0"
    assert not (active / "archive").exists()


def test_promotion_archives_previous_before_replacing(tmp_path):
    active, cand = tmp_path / "active", tmp_path / "cand"
    _write_bundle(active, True, "1.0.0"); _write_bundle(cand, True, "2.0.0")
    old = (active / MODEL_FILE).read_bytes()
    assert promote_candidate(cand, active) is True
    assert json.loads((active / METADATA_FILE).read_text())["model_version"] == "2.0.0"
    assert (active / "archive" / "1.0.0" / MODEL_FILE).read_bytes() == old


class FakeWeather:
    """Open-Meteo daily payloads for every grid cell (synthetic, offline)."""

    def daily_recent(self, lats, lons, past_days=40, forecast_days=1):
        days = pd.date_range(end=pd.Timestamp(datetime.utcnow().date()), periods=past_days + 1, freq="D")
        out = []
        for i, _ in enumerate(lats):
            n = len(days)
            out.append({"daily": {"time": [d.date().isoformat() for d in days],
                                  "temperature_2m_max": [28.0 + i * 0.1] * n, "temperature_2m_mean": [21.0] * n,
                                  "relative_humidity_2m_min": [30.0] * n, "relative_humidity_2m_mean": [55.0] * n,
                                  "precipitation_sum": [0.0] * n, "wind_speed_10m_max": [15.0] * n,
                                  "et0_fao_evapotranspiration": [4.0] * n}})
        return out


@pytest.fixture
def ml_service(tmp_path):
    from app.ml.features import compute_features
    cell = build_grid((76.0, 11.0, 77.0, 12.0))[0]
    rng = np.random.default_rng(0)
    idx = pd.date_range("2024-01-01", periods=120, freq="D")
    daily = pd.DataFrame({"t_max": rng.uniform(20, 35, 120), "t_mean": 20.0, "rh_min": rng.uniform(10, 60, 120), "rh_mean": 50.0,
                          "precip": rng.choice([0, 5.0], 120), "wind_max": rng.uniform(5, 30, 120), "et0": rng.uniform(2, 6, 120)}, index=idx)
    X = compute_features(daily, cell).dropna()
    y = (X["rh_min_lag1"] < 30).astype(int)
    base = LogisticRegression(max_iter=1000).fit(X.to_numpy(), y)
    joblib.dump({"model": PlattCalibratedModel(base, 1.0, 0.0), "feature_columns": FEATURE_COLUMNS}, tmp_path / MODEL_FILE)
    (tmp_path / METADATA_FILE).write_text(json.dumps({"validated": True, "feature_columns": FEATURE_COLUMNS, "model_version": "t",
                                                       "decision_threshold": 0.5, "model_family": "logistic_regression"}))
    MLInferenceService._grid_cache = None
    svc = MLInferenceService(model_dir=tmp_path, weather_client=FakeWeather())
    yield svc
    MLInferenceService._grid_cache = None


def test_grid_and_point_forecast_label_the_quantity(ml_service):
    grid = ml_service.predict_grid()
    assert grid["available"] and grid["quantity"] == QUANTITY and "not a confirmed-wildfire" in grid["quantity_label"]
    assert len(grid["cells"]) == 16
    pt = ml_service.point_forecast(11.35, 76.80)  # Coonoor
    assert pt["available"] and pt["cell"]["cell_id"] == "r1c3" and pt["quantity"] == QUANTITY
    assert all(0 <= p["probability"] <= 1 for p in pt["cell"]["predictions"])


def test_point_outside_region_is_refused(ml_service):
    r = ml_service.point_forecast(13.0, 80.2)  # Chennai
    assert r["available"] is False and "outside" in r["reason"]


def test_single_reading_endpoint_never_returns_ml():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        r = c.post("/api/risk/predict", json={"temperature": 33, "humidity": 20, "wind_speed": 25, "precipitation": 0}).json()
        assert r["ml_prediction"] is None and r["heuristic_assessment"]["assessment_type"] == "heuristic"
        assert c.get("/api/risk/ml-forecast/point", params={"latitude": 11.35, "longitude": 76.8}).status_code == 200


ACTIVE = Path(__file__).resolve().parents[1] / "ml_models"


@pytest.mark.skipif(not (ACTIVE / METADATA_FILE).exists(), reason="no trained artifacts in this checkout")
def test_active_artifacts_are_validated_and_selection_preceded_test():
    md = json.loads((ACTIVE / METADATA_FILE).read_text())
    assert md["validated"] and md["acceptance_gate"]["passed"] and md["feature_columns"] == FEATURE_COLUMNS
    t, c = md["test_metrics"], md["climatology_test_metrics"]
    assert t["pr_auc"] >= 2 * t["base_rate"] and t["roc_auc"] >= 0.70 and t["pr_auc"] > c["pr_auc"]  # gate re-checked, unchanged
    sel = ACTIVE / "candidates" / md["model_version"] / "selection.json"
    if sel.exists():
        written = json.loads(sel.read_text())["written_at_utc"]
        assert written <= md["trained_at_utc"]  # selection recorded before the final fit / test evaluation
        assert json.loads(sel.read_text())["selection"]["chosen"] == md["model_name"]
