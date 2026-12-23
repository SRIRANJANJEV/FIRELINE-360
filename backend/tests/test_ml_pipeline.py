import json

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from app.ml.features import FEATURE_COLUMNS, build_grid, cell_for_point, compute_features
from app.ml.inference_service import METADATA_FILE, MODEL_FILE, MLInferenceService
from app.services import heuristic_risk


def _daily(n=60, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2024-01-01", periods=n, freq="D")
    return pd.DataFrame({
        "t_max": rng.uniform(20, 35, n), "t_mean": rng.uniform(15, 25, n), "rh_min": rng.uniform(10, 60, n),
        "rh_mean": rng.uniform(30, 80, n), "precip": rng.choice([0, 0, 0, 5.0], n), "wind_max": rng.uniform(5, 30, n),
        "et0": rng.uniform(2, 6, n),
    }, index=idx)


def test_grid_and_cell_lookup():
    cells = build_grid((76.0, 11.0, 77.0, 12.0))
    assert len(cells) == 16
    assert cell_for_point(11.01, 76.01, (76.0, 11.0, 77.0, 12.0)) == "r0c0"
    assert cell_for_point(12.0, 77.0, (76.0, 11.0, 77.0, 12.0)) == "r3c3"
    assert cell_for_point(13.0, 76.5, (76.0, 11.0, 77.0, 12.0)) is None


def test_features_for_day_d_do_not_use_day_d_weather():
    cell = build_grid((76.0, 11.0, 77.0, 12.0))[0]
    daily = _daily()
    base = compute_features(daily, cell)
    target = daily.index[45]
    changed = daily.copy()
    changed.loc[target:, :] = changed.loc[target:, :] * 3 + 100  # perturb D and later
    after = compute_features(changed, cell)
    pd.testing.assert_series_equal(base.loc[target], after.loc[target])  # no leakage from D
    assert list(base.columns) == FEATURE_COLUMNS
    assert base.index.max() == daily.index.max() + pd.Timedelta(days=1)  # can score "tomorrow"


def test_inference_refuses_missing_or_unvalidated_models(tmp_path):
    svc = MLInferenceService(model_dir=tmp_path)
    assert not svc.available and "No trained model" in svc.load_error

    meta = {"validated": False, "feature_columns": FEATURE_COLUMNS, "model_version": "x"}
    (tmp_path / METADATA_FILE).write_text(json.dumps(meta))
    joblib.dump({"model": None, "feature_columns": FEATURE_COLUMNS}, tmp_path / MODEL_FILE)
    svc = MLInferenceService(model_dir=tmp_path)
    assert not svc.available and "acceptance gate" in svc.load_error

    meta.update(validated=True, feature_columns=["temperature"])
    (tmp_path / METADATA_FILE).write_text(json.dumps(meta))
    assert "schema" in MLInferenceService(model_dir=tmp_path).load_error


def test_inference_loads_validated_model_and_enforces_schema(tmp_path):
    cell = build_grid((76.0, 11.0, 77.0, 12.0))[0]
    X = compute_features(_daily(200), cell).dropna()
    y = (X["rh_min_lag1"] < 30).astype(int)
    model = LogisticRegression(max_iter=1000).fit(X.to_numpy(), y)
    joblib.dump({"model": model, "feature_columns": FEATURE_COLUMNS}, tmp_path / MODEL_FILE)
    (tmp_path / METADATA_FILE).write_text(json.dumps({"validated": True, "feature_columns": FEATURE_COLUMNS,
                                                      "model_version": "test", "decision_threshold": 0.5}))
    svc = MLInferenceService(model_dir=tmp_path)
    assert svc.available and svc.get_model_status()["validated"]
    p = svc.predict_frame(X.head(3))
    assert p.shape == (3,) and ((0 <= p) & (p <= 1)).all()


def test_heuristic_reports_missing_inputs_instead_of_guessing():
    r = heuristic_risk.assess(None, 40, 10, 0)
    assert r["available"] is False and r["risk_level"] is None
    assert heuristic_risk.assess(20, 80, 5, 12)["risk_level"] == "Low"
