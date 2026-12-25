"""Unit tests for rule-based workout splits, ML crowd forecasting rules, and config safety."""

from __future__ import annotations

import itertools
from datetime import date, timedelta

import crowd
import numpy as np
import pytest
from app.config import Settings
from app.services.workouts import _pick_days


def test_workout_pick_days_avoids_consecutive_when_possible() -> None:
    chosen, notes = _pick_days([0, 1, 2, 3, 4, 5, 6], 3, avoid_consecutive=True)
    assert len(chosen) == 3
    # Non-consecutive spacing should be achieved across 7 available days
    assert all(b - a > 1 for a, b in itertools.pairwise(chosen))
    assert any("spaced apart" in n for n in notes)


def test_workout_pick_days_reports_when_consecutive_unavoidable() -> None:
    chosen, _notes = _pick_days([0, 1, 2], 3, avoid_consecutive=True)
    assert chosen == [0, 1, 2]


def test_crowd_baseline_and_metrics_no_leakage() -> None:
    # Construct synthetic hourly grid for 20 days where hour 18 always has 10 visits
    dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(20)]
    X_list = []
    y_list = []
    row_dates = []
    for d in dates:
        dow = d.weekday()
        for h in range(5, 23):
            X_list.append([float(h), float(dow), 1.0 if dow >= 5 else 0.0])
            y_list.append(10.0 if h == 18 else 2.0)
            row_dates.append(d)
    X = np.array(X_list)
    y = np.array(y_list)
    split_idx = int(len(dates) * 0.8)
    train_dates = set(dates[:split_idx])
    test_dates = dates[split_idx:]
    assert max(train_dates) < min(test_dates)
    train_mask = np.array([d in train_dates for d in row_dates])
    preds = crowd._baseline_predict(X[train_mask], y[train_mask], X[~train_mask])
    mae, rmse = crowd._metrics(y[~train_mask], preds)
    assert mae == 0.0
    assert rmse == 0.0


def test_production_safety_rejects_placeholder_secrets() -> None:
    s = Settings(
        app_env="production",
        session_secret="replace-with-secret",
        otp_pepper="replace-with-pepper",
        owner_totp_encryption_key="replace-with-key",
        device_token_encryption_key="replace-with-key",
        cookie_secure=False,
        sms_provider="dev",
    )
    with pytest.raises(RuntimeError, match="Unsafe production configuration"):
        s.check_production_safety()
