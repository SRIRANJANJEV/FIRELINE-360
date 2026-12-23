"""Platt (sigmoid) calibration wrapper fitted on out-of-fold predictions.

Kept in its own module so pickled model bundles can be loaded by the inference service.
"""
from __future__ import annotations

import numpy as np


def _logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


class PlattCalibratedModel:
    """Wraps a fitted binary classifier; maps its scores through sigmoid(a * logit(p) + b)."""

    def __init__(self, base_model, a: float, b: float):
        self.base_model = base_model
        self.a = float(a)
        self.b = float(b)

    @staticmethod
    def fit_params(raw_scores: np.ndarray, y: np.ndarray) -> tuple[float, float]:
        from sklearn.linear_model import LogisticRegression

        lr = LogisticRegression(C=1e6, max_iter=1000)
        lr.fit(_logit(np.asarray(raw_scores)).reshape(-1, 1), np.asarray(y))
        return float(lr.coef_[0, 0]), float(lr.intercept_[0])

    def calibrate(self, raw_scores: np.ndarray) -> np.ndarray:
        return 1.0 / (1.0 + np.exp(-(self.a * _logit(np.asarray(raw_scores)) + self.b)))

    def predict_proba(self, X) -> np.ndarray:
        p = self.calibrate(self.base_model.predict_proba(X)[:, 1])
        return np.column_stack([1 - p, p])
