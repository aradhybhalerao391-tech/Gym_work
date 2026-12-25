"""Crowd forecasting: baseline first, then tree models; strict time-based evaluation.

No fabricated accuracy: every metric comes from a hold-out future window. When
history is insufficient the caller gets an explicit INSUFFICIENT_DATA result.

Feature vector (order is contract with saved artifacts): [hour, weekday, is_weekend].
Target: count of VERIFIED check-ins for an IST business date + IST check-in hour
across the fixed opening-hour range. Self-reported attendance is never used.
"""

from __future__ import annotations

import math
import re
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, TypeVar

import joblib
import numpy as np
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

# Resolve the api/app/timeutil module path relative to this file.
# crowd.py is at backend/ml/crowd.py, timeutil.py is at backend/api/app/timeutil.py
_PROJECT_ROOT = Path(__file__).resolve().parents[1]  # backend directory
_API_APP_DIR = _PROJECT_ROOT / "api" / "app"
if _API_APP_DIR.is_dir():
    sys.path.insert(0, str(_PROJECT_ROOT / "api"))
from app.config import get_settings  # noqa: E402
from app.timeutil import ist_today, to_ist, utcnow  # noqa: E402
from rg_db.models import Attendance, CrowdModel, CrowdPrediction  # noqa: E402

MIN_HOUR = 5
MAX_HOUR = 22
INTERVAL_Z = 1.2816  # ~80% prediction interval
MAX_ARTIFACT_BYTES = 50 * 1024 * 1024
_ARTIFACT_NAME_RE = r"^[A-Za-z0-9._-]+\.joblib$"

_T = TypeVar("_T")


class BaselineHourAverage:
    """Transparent fallback model: mean verified visits per hour, clipped at zero."""

    def __init__(self, hour_means: dict[int, float], fallback: float) -> None:
        self.hour_means = {int(k): float(v) for k, v in hour_means.items()}
        self.fallback = float(fallback)
        self.n_features_in_ = 3

    def predict(self, X: np.ndarray) -> np.ndarray:
        arr = np.asarray(X, dtype=float)
        return np.array([self.hour_means.get(int(round(row[0])), self.fallback) for row in arr], dtype=float)


def _ml_dir() -> Path:
    root = Path(__file__).resolve().parents[2]
    path = root / ".local" / "ml"
    return path


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _run_with_timeout(fn: Callable[[], _T], default: _T, timeout_seconds: float) -> _T:
    """Bound ML inference time; any failure degrades to the safe default."""
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rg-ml")
    future = executor.submit(fn)
    try:
        return future.result(timeout=max(0.1, timeout_seconds))
    except (FutureTimeoutError, Exception):
        future.cancel()
        return default
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


# ---------------------------------------------------------------------------
# Evaluation helpers (pure functions; unit tested directly)
# ---------------------------------------------------------------------------


def _baseline_predict(X_train: np.ndarray, y_train: np.ndarray, X_test: np.ndarray) -> np.ndarray:
    """Average target by hour from training rows only (no leakage from test rows)."""
    X_tr = np.asarray(X_train, dtype=float)
    y_tr = np.asarray(y_train, dtype=float)
    X_te = np.asarray(X_test, dtype=float)
    global_mean = float(np.mean(y_tr)) if y_tr.size else 0.0
    by_hour: dict[int, float] = {}
    if X_tr.size:
        hours = np.rint(X_tr[:, 0]).astype(int)
        for hour in np.unique(hours):
            mask = hours == hour
            by_hour[int(hour)] = float(np.mean(y_tr[mask]))
    if X_te.size == 0:
        return np.array([], dtype=float)
    test_hours = np.rint(X_te[:, 0]).astype(int)
    return np.maximum(0.0, np.array([by_hour.get(int(h), global_mean) for h in test_hours], dtype=float))


def _metrics(y_true: np.ndarray, preds: np.ndarray) -> tuple[float, float]:
    y = np.asarray(y_true, dtype=float)
    p = np.asarray(preds, dtype=float)
    if y.size == 0:
        return 0.0, 0.0
    diff = y - p
    mae = float(np.mean(np.abs(diff)))
    rmse = float(np.sqrt(np.mean(np.square(diff))))
    return round(mae, 4), round(rmse, 4)


# ---------------------------------------------------------------------------
# Data loading and sufficiency
# ---------------------------------------------------------------------------


def _verified_rows(db: Session, start: date | None = None, end: date | None = None) -> list[Attendance]:
    stmt = select(Attendance).where(Attendance.status == "VERIFIED")
    if start is not None:
        stmt = stmt.where(Attendance.business_date >= start)
    if end is not None:
        stmt = stmt.where(Attendance.business_date <= end)
    return list(db.scalars(stmt).all())


def data_sufficiency(db: Session, min_weeks: int, min_records: int) -> dict[str, Any]:
    first_date, last_date, count = db.execute(
        select(
            func.min(Attendance.business_date),
            func.max(Attendance.business_date),
            func.count(),
        ).where(Attendance.status == "VERIFIED")
    ).one()
    records = int(count or 0)
    weeks = 0
    if first_date is not None and last_date is not None and records > 0:
        span_days = (last_date - first_date).days + 1
        weeks = max(1, span_days // 7)
    return {
        "sufficient": bool(records >= int(min_records) and weeks >= int(min_weeks)),
        "available": {
            "weeks": int(weeks),
            "records": records,
            "first_date": first_date.isoformat() if first_date is not None else None,
            "last_date": last_date.isoformat() if last_date is not None else None,
        },
        "required": {"weeks": int(min_weeks), "records": int(min_records)},
    }


def _build_grid(rows: list[Attendance], start: date, end: date) -> tuple[list[date], np.ndarray, np.ndarray]:
    counts: dict[date, dict[int, int]] = {}
    for row in rows:
        if row.checked_in_at is None:
            continue
        hour = to_ist(row.checked_in_at).hour
        if hour < MIN_HOUR or hour > MAX_HOUR:
            continue
        bucket = counts.setdefault(row.business_date, {})
        bucket[hour] = bucket.get(hour, 0) + 1

    dates: list[date] = []
    current = start
    while current <= end:
        dates.append(current)
        current += timedelta(days=1)

    features: list[list[float]] = []
    targets: list[float] = []
    for d in dates:
        dow = d.weekday()
        is_weekend = 1.0 if dow >= 5 else 0.0
        day_counts = counts.get(d, {})
        for hour in range(MIN_HOUR, MAX_HOUR + 1):
            features.append([float(hour), float(dow), is_weekend])
            targets.append(float(day_counts.get(hour, 0)))
    return dates, np.asarray(features, dtype=float), np.asarray(targets, dtype=float)


# ---------------------------------------------------------------------------
# Training and artifact persistence
# ---------------------------------------------------------------------------


def _artifact_filename(model: CrowdModel) -> str:
    metrics = model.metrics if isinstance(model.metrics, dict) else {}
    name = str(metrics.get("artifact") or f"{model.version}.joblib")
    if Path(name).name != name or not re.fullmatch(_ARTIFACT_NAME_RE, name):
        return f"{model.version}.joblib"
    return name


def _load_artifact(model: CrowdModel) -> dict[str, Any] | None:
    filename = _artifact_filename(model)
    path = _ml_dir() / filename
    try:
        if not path.is_file() or path.stat().st_size > MAX_ARTIFACT_BYTES:
            return None
    except OSError:
        return None
    timeout = float(get_settings().ml_inference_timeout_seconds)
    payload = _run_with_timeout(lambda: joblib.load(path), None, max(timeout, 5.0))
    if not isinstance(payload, dict):
        return None
    estimator = payload.get("model")
    if estimator is None or not hasattr(estimator, "predict"):
        return None
    if int(getattr(estimator, "n_features_in_", 3)) != 3:
        return None
    hours = payload.get("hours")
    if not isinstance(hours, (list, tuple)) or len(hours) != 2:
        return None
    try:
        low, high = int(hours[0]), int(hours[1])
    except (TypeError, ValueError):
        return None
    if not (0 <= low <= high <= 23):
        return None
    residual_std = _as_float(payload.get("residual_std"), -1.0)
    if residual_std < 0:
        return None
    return {"model": estimator, "hours": (low, high), "residual_std": residual_std}


def _to_decimal(value: float) -> Decimal:
    return Decimal(f"{max(0.0, value):.3f}")


def load_active_model(db: Session) -> CrowdModel | None:
    return db.scalar(
        select(CrowdModel)
        .where(CrowdModel.active.is_(True))
        .order_by(CrowdModel.trained_at.desc())
        .limit(1)
    )


def train_crowd_model(db: Session, min_weeks: int, min_records: int) -> dict[str, Any]:
    suff = data_sufficiency(db, min_weeks, min_records)
    if not suff["sufficient"]:
        return {"status": "INSUFFICIENT_DATA", **suff}

    first = date.fromisoformat(suff["available"]["first_date"])
    last = date.fromisoformat(suff["available"]["last_date"])
    # Cap training window to the most recent 365 days for bounded work.
    bounded_start = max(first, ist_today() - timedelta(days=365))
    rows = _verified_rows(db, bounded_start, last)
    dates, X, y = _build_grid(rows, bounded_start, last)
    if len(dates) < 2 or len(y) < 2:
        return {"status": "INSUFFICIENT_DATA", **suff}

    split_idx = max(1, min(len(dates) - 1, int(len(dates) * 0.8)))
    train_dates = dates[:split_idx]
    test_dates = dates[split_idx:]
    train_set = set(train_dates)
    train_mask = np.array([d in train_set for d in dates for _ in range(MAX_HOUR - MIN_HOUR + 1)], dtype=bool)
    X_train, y_train = X[train_mask], y[train_mask]
    X_test, y_test = X[~train_mask], y[~train_mask]
    if X_train.shape[0] == 0 or X_test.shape[0] == 0:
        return {"status": "INSUFFICIENT_DATA", **suff}

    baseline_preds = _baseline_predict(X_train, y_train, X_test)
    baseline_mae, baseline_rmse = _metrics(y_test, baseline_preds)

    from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor

    candidates: dict[str, dict[str, float]] = {}
    fitted: dict[str, Any] = {}
    candidate_models: dict[str, Any] = {
        "random_forest": RandomForestRegressor(n_estimators=120, random_state=42, n_jobs=1),
        "hist_gradient_boosting": HistGradientBoostingRegressor(max_iter=250, random_state=42),
    }
    for name, estimator in candidate_models.items():
        estimator.fit(X_train, y_train)
        preds = np.maximum(0.0, np.asarray(estimator.predict(X_test), dtype=float))
        mae, rmse = _metrics(y_test, preds)
        candidates[name] = {"mae": mae, "rmse": rmse}
        fitted[name] = (estimator, preds)

    # Transparent baseline competes on equal footing with the tree candidates.
    options: list[tuple[float, float, str]] = [
        (baseline_mae, baseline_rmse, "baseline_hour_average"),
        *((candidates[name]["mae"], candidates[name]["rmse"], name) for name in candidates),
    ]
    selected_mae, selected_rmse, selected = min(options, key=lambda row: (row[0], row[1], row[2]))

    if selected == "baseline_hour_average":
        hours = np.rint(X_train[:, 0]).astype(int)
        hour_means = {
            int(h): float(np.mean(y_train[hours == h]))
            for h in np.unique(hours)
        }
        estimator: Any = BaselineHourAverage(hour_means, float(np.mean(y_train)) if y_train.size else 0.0)
        selected_preds = baseline_preds
    else:
        estimator, selected_preds = fitted[selected]

    residuals = np.asarray(y_test, dtype=float) - np.asarray(selected_preds, dtype=float)
    residual_std = float(np.std(residuals)) if residuals.size else 0.0
    if not math.isfinite(residual_std):
        residual_std = 0.0

    now = utcnow()
    version = f"crowd-{now.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    artifact_name = f"{version}.joblib"
    metrics_payload: dict[str, Any] = {
        "artifact": artifact_name,
        "baseline": {"mae": baseline_mae, "rmse": baseline_rmse},
        "selected": selected,
        "candidates": {name: dict(values) for name, values in sorted(candidates.items())},
        "hour_range": [MIN_HOUR, MAX_HOUR],
        "test_dates": [test_dates[0].isoformat(), test_dates[-1].isoformat()],
        "train_dates": [train_dates[0].isoformat(), train_dates[-1].isoformat()],
        "residual_std": round(residual_std, 4),
        "test_samples": int(y_test.size),
        "min_test_date": test_dates[0].isoformat(),
        "train_samples": int(y_train.size),
        "max_train_date": train_dates[-1].isoformat(),
    }

    model = CrowdModel(
        version=version,
        algorithm=selected,
        trained_at=now,
        training_start=bounded_start,
        training_end=last,
        sample_count=int(y.size),
        mae=Decimal(f"{selected_mae:.4f}"),
        rmse=Decimal(f"{selected_rmse:.4f}"),
        baseline_mae=Decimal(f"{baseline_mae:.4f}"),
        active=True,
        metrics=metrics_payload,
    )
    db.execute(update(CrowdModel).where(CrowdModel.active.is_(True)).values(active=False))
    db.add(model)
    db.flush()

    ml_dir = _ml_dir()
    ml_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = ml_dir / artifact_name
    tmp_path = ml_dir / f".{artifact_name}.{uuid.uuid4().hex[:6]}.tmp"
    payload = {"model": estimator, "residual_std": residual_std, "hours": [MIN_HOUR, MAX_HOUR]}
    joblib.dump(payload, tmp_path)
    tmp_path.replace(artifact_path)

    return {"status": "TRAINED", "model": model, "metrics": metrics_payload}


# ---------------------------------------------------------------------------
# Inference
# ---------------------------------------------------------------------------


def _model_predict(model: Any, X: np.ndarray) -> np.ndarray | None:
    timeout = float(get_settings().ml_inference_timeout_seconds)
    try:
        if not np.all(np.isfinite(X)):
            return None
        preds = _run_with_timeout(lambda: model.predict(X), None, timeout)
        if preds is None:
            return None
        arr = np.asarray(preds, dtype=float).reshape(-1)
        if arr.size != X.shape[0] or not np.all(np.isfinite(arr)):
            return None
        return arr
    except Exception:
        return None


def predict_date(db: Session, model: CrowdModel, target: date) -> list[CrowdPrediction]:
    model_id = model.id
    existing = list(
        db.scalars(
            select(CrowdPrediction)
            .where(CrowdPrediction.model_id == model_id, CrowdPrediction.target_date == target)
            .order_by(CrowdPrediction.hour)
        ).all()
    )
    if existing:
        return existing

    artifact = _load_artifact(model)
    if artifact is None:
        return []
    low, high = artifact["hours"]
    dow = target.weekday()
    is_weekend = 1.0 if dow >= 5 else 0.0
    hours = list(range(low, high + 1))
    X = np.asarray([[float(h), float(dow), is_weekend] for h in hours], dtype=float)
    preds = _model_predict(artifact["model"], X)
    if preds is None:
        return []
    preds = np.maximum(0.0, preds)
    residual_std = float(artifact["residual_std"])
    half_width = INTERVAL_Z * residual_std
    rows = [
        CrowdPrediction(
            model_id=model_id,
            target_date=target,
            hour=hour,
            predicted=_to_decimal(float(pred)),
            lower=_to_decimal(float(pred) - half_width),
            upper=_to_decimal(float(pred) + half_width),
        )
        for hour, pred in zip(hours, preds, strict=True)
    ]
    db.add_all(rows)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return list(
            db.scalars(
                select(CrowdPrediction)
                .where(CrowdPrediction.model_id == model_id, CrowdPrediction.target_date == target)
                .order_by(CrowdPrediction.hour)
            ).all()
        )
    return rows


def history_totals(db: Session, days: int = 30) -> list[dict[str, Any]]:
    end = ist_today()
    start = end - timedelta(days=max(1, int(days)) - 1)
    rows = db.execute(
        select(Attendance.business_date, func.count())
        .where(
            Attendance.status == "VERIFIED",
            Attendance.business_date >= start,
            Attendance.business_date <= end,
        )
        .group_by(Attendance.business_date)
        .order_by(Attendance.business_date)
    ).all()
    return [{"date": d.isoformat(), "verified": int(c)} for d, c in rows]
