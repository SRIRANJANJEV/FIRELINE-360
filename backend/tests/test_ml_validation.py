"""Regression guard for the served Nilgiris artifact (read-only; skipped if the artifact or dataset is absent):
the recorded held-out test metrics must be reproducible, and features rebuilt by the live inference code path from the
cached raw weather must equal the training table."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

BACKEND = Path(__file__).resolve().parents[1]
MODEL = BACKEND / "ml_models" / "wildfire_model.joblib"
META = BACKEND / "ml_models" / "wildfire_model_metadata.json"
DATASET = BACKEND / "data" / "processed" / "training_dataset.csv"
RAW = BACKEND / "data" / "raw" / "weather"

pytestmark = pytest.mark.skipif(not (MODEL.exists() and META.exists() and DATASET.exists()), reason="served artifact or dataset not present")


def test_recorded_test_metrics_reproduce_exactly():
    import joblib
    from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

    from app.ml.features import FEATURE_COLUMNS
    meta = json.loads(META.read_text())
    model = joblib.load(MODEL)["model"]
    df = pd.read_csv(DATASET).dropna(subset=FEATURE_COLUMNS + ["label"])
    test = df[df["date"] >= "2024-01-01"].sort_values(["date", "cell_id"])
    assert df[df["date"] <= "2023-12-31"]["date"].max() < test["date"].min()  # no split overlap
    p = model.predict_proba(test[FEATURE_COLUMNS].to_numpy())[:, 1]
    y = test["label"].to_numpy()
    rec = meta["test_metrics"]
    assert len(y) == rec["n"] and int(y.sum()) == rec["positives"]
    assert abs(average_precision_score(y, p) - rec["pr_auc"]) < 1e-9
    assert abs(roc_auc_score(y, p) - rec["roc_auc"]) < 1e-9
    assert abs(brier_score_loss(y, p) - rec["brier"]) < 1e-9


@pytest.mark.skipif(not RAW.exists(), reason="raw weather cache not present")
def test_live_feature_code_matches_training_table():
    from app.ml.features import FEATURE_COLUMNS, build_grid, compute_features, open_meteo_daily_to_frame
    df = pd.read_csv(DATASET)
    cell = next(c for c in build_grid((76.0, 11.0, 77.0, 12.0)) if c.cell_id == "r1c2")
    daily = pd.concat([open_meteo_daily_to_frame(json.loads(f.read_text())) for f in sorted(RAW.glob("r1c2_*.json"))]).sort_index()
    daily = daily[~daily.index.duplicated(keep="last")]
    feats = compute_features(daily, cell)
    rows = df[df["cell_id"] == "r1c2"].set_index(pd.to_datetime(df.loc[df["cell_id"] == "r1c2", "date"]))
    common = rows.index.intersection(feats.index)
    a = feats.loc[common, FEATURE_COLUMNS].to_numpy(dtype=float)
    b = rows.loc[common, FEATURE_COLUMNS].to_numpy(dtype=float)
    ok = ~(np.isnan(a) | np.isnan(b))
    assert ok.sum() > 50_000 and np.nanmax(np.abs(a - b)[ok]) < 1e-6
