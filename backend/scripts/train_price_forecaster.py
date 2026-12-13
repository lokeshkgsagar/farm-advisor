"""
Offline 6-Year Commodity Price Forecasting & Seasonal Decomposition Trainer.

Connects to DATABASE_URL from backend/.env (Neon PostgreSQL in production or local SQLite),
loads genuine 2021-2026 MarketPriceHistory records grouped by (state, commodity, year, month),
computes 12-month moving-average seasonal indices, peak/trough selling months, and lagged
time-series features, evaluates regularized Ridge & GradientBoosting regressors with
TimeSeriesSplit walk-forward cross-validation, and exports lightweight model weights +
metrics to backend/data/trained_price_forecasts.json.

Render serves live predictions directly from that JSON with zero scikit-learn memory overhead.

Usage:
  .\\backend\\.venv\\Scripts\\python.exe backend/scripts/train_price_forecaster.py
  .\\backend\\.venv\\Scripts\\python.exe backend/scripts/train_price_forecaster.py --state Karnataka
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from sklearn.ensemble import GradientBoostingRegressor, HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.model_selection import TimeSeriesSplit
from sklearn.preprocessing import StandardScaler
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

try:
    import lightgbm as lgb  # type: ignore

    HAS_LIGHTGBM = True
except ImportError:
    lgb = None
    HAS_LIGHTGBM = False

SCRIPT_PATH = Path(__file__).resolve()
BACKEND_DIR = SCRIPT_PATH.parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:
    from dotenv import load_dotenv

    load_dotenv(BACKEND_DIR / ".env")
except ImportError:
    pass

import database  # noqa: E402
import models  # noqa: E402
from services import agmarknet  # noqa: E402

DEFAULT_OUTPUT_PATH = BACKEND_DIR / "data" / "trained_price_forecasts.json"
MIN_HISTORY_MONTHS = 12
QUANTILE_MIN_OBSERVATIONS = 60
QUANTILES: Tuple[float, float, float] = (0.10, 0.50, 0.90)
FORECAST_HORIZONS_DAYS: Tuple[int, int, int] = (15, 30, 90)
DEFAULT_MIN_YEAR = 2021
DEFAULT_MAX_YEAR = 2026
RIDGE_ALPHA_CANDIDATES: Tuple[float, ...] = (1.0, 5.0, 10.0, 25.0, 50.0, 100.0)
FEATURE_NAMES: Tuple[str, ...] = (
    "lag_1",
    "lag_2",
    "lag_3",
    "lag_6",
    "lag_12",
    "rolling_volatility_3m",
    "min_max_spread_ratio",
    "month_sin",
    "month_cos",
)
DAILY_FEATURE_NAMES: Tuple[str, ...] = (
    "lag_1d",
    "lag_7d",
    "lag_14d",
    "lag_30d",
    "rolling_mean_7d",
    "rolling_std_7d",
    "rolling_mean_30d",
    "rolling_std_30d",
    "doy_sin",
    "doy_cos",
    "month_sin",
    "month_cos",
    "arrival_quantity",
)


def _month_label(month_num: int) -> str:
    idx = max(1, min(12, int(month_num))) - 1
    return agmarknet.MONTH_NAMES[idx]


def _ym_index(year: int, month: int) -> int:
    return int(year) * 12 + (int(month) - 1)


def _ym_to_year_month(ym: int) -> Tuple[int, int]:
    return ym // 12, (ym % 12) + 1


def aggregate_monthly_series(rows: Sequence[Any]) -> List[Dict[str, Any]]:
    """
    Aggregate raw MarketPriceHistory rows into a chronologically sorted monthly series.
    Handles missing interior calendar months by linear interpolation (tagged is_real=False)
    while tracking real_month_count separately.
    """
    buckets: Dict[Tuple[int, int], List[Any]] = {}
    for row in rows:
        yr = int(getattr(row, "year", None) or row.arrival_date.year)
        mo = int(getattr(row, "month", None) or row.arrival_date.month)
        modal = float(row.modal_price_inr)
        if modal <= 0:
            continue
        buckets.setdefault((yr, mo), []).append(row)

    if not buckets:
        return []

    real_monthly: Dict[int, Dict[str, Any]] = {}
    for (yr, mo), m_rows in sorted(buckets.items()):
        modals = [float(r.modal_price_inr) for r in m_rows]
        mins = [float(r.min_price_inr) for r in m_rows if float(r.min_price_inr) > 0]
        maxs = [float(r.max_price_inr) for r in m_rows if float(r.max_price_inr) > 0]
        avg_modal = round(sum(modals) / len(modals), 2)
        min_val = round(min(mins) if mins else avg_modal, 2)
        max_val = round(max(maxs) if maxs else avg_modal, 2)
        if min_val > max_val:
            min_val, max_val = max_val, min_val
        ym = _ym_index(yr, mo)
        real_monthly[ym] = {
            "ym": ym,
            "year": yr,
            "month": mo,
            "modal_price": avg_modal,
            "min_price": min_val,
            "max_price": max_val,
            "observations": len(m_rows),
            "is_real": True,
        }

    if len(real_monthly) < 2:
        return [real_monthly[k] for k in sorted(real_monthly.keys())]

    sorted_yms = sorted(real_monthly.keys())
    min_ym, max_ym = sorted_yms[0], sorted_yms[-1]
    dense: List[Dict[str, Any]] = []

    for ym in range(min_ym, max_ym + 1):
        if ym in real_monthly:
            dense.append(real_monthly[ym])
            continue
        # Interpolate interior missing months between adjacent real observations
        prev_ym = max(k for k in sorted_yms if k < ym)
        next_ym = min(k for k in sorted_yms if k > ym)
        frac = (ym - prev_ym) / float(next_ym - prev_ym)
        p0, p1 = real_monthly[prev_ym], real_monthly[next_ym]
        yr, mo = _ym_to_year_month(ym)
        interp_modal = round(p0["modal_price"] + frac * (p1["modal_price"] - p0["modal_price"]), 2)
        interp_min = round(p0["min_price"] + frac * (p1["min_price"] - p0["min_price"]), 2)
        interp_max = round(p0["max_price"] + frac * (p1["max_price"] - p0["max_price"]), 2)
        dense.append({
            "ym": ym,
            "year": yr,
            "month": mo,
            "modal_price": interp_modal,
            "min_price": interp_min,
            "max_price": interp_max,
            "observations": 0,
            "is_real": False,
        })

    return dense


def compute_seasonal_indices(monthly_series: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Compute monthly seasonal index (ratio of each calendar month's modal price to the
    12-month moving average), plus peak selling months and trough months.
    """
    n = len(monthly_series)
    if n == 0:
        return {
            "seasonal_indices": {str(m): 1.0 for m in range(1, 13)},
            "seasonal_profile": [],
            "peak_months": [],
            "peak_month_numbers": [],
            "trough_months": [],
            "trough_month_numbers": [],
        }

    modals = np.array([float(pt["modal_price"]) for pt in monthly_series], dtype=float)
    ma_12 = np.zeros(n, dtype=float)
    win = min(12, n)
    half = win // 2
    for i in range(n):
        start = max(0, i - half)
        end = min(n, start + win)
        if end - start < win:
            start = max(0, end - win)
        ma_12[i] = float(np.mean(modals[start:end]))

    by_month_ratios: Dict[int, List[float]] = {m: [] for m in range(1, 13)}
    for i, pt in enumerate(monthly_series):
        if not pt.get("is_real", True):
            continue
        if ma_12[i] > 0:
            by_month_ratios[int(pt["month"])].append(float(pt["modal_price"]) / ma_12[i])

    raw_indices: Dict[int, float] = {}
    for m in range(1, 13):
        vals = by_month_ratios[m]
        raw_indices[m] = float(np.mean(vals)) if vals else 1.0

    mean_idx = float(np.mean(list(raw_indices.values()))) or 1.0
    norm_indices = {m: round(raw_indices[m] / mean_idx, 4) for m in range(1, 13)}

    ranked_desc = sorted(range(1, 13), key=lambda m: norm_indices[m], reverse=True)
    ranked_asc = sorted(range(1, 13), key=lambda m: norm_indices[m])

    peak_nums = ranked_desc[:3]
    trough_nums = ranked_asc[:3]

    seasonal_profile = [
        {
            "month": m,
            "month_name": _month_label(m),
            "seasonal_index": norm_indices[m],
            "observations": len(by_month_ratios[m]),
        }
        for m in range(1, 13)
    ]

    return {
        "seasonal_indices": {str(m): norm_indices[m] for m in range(1, 13)},
        "seasonal_profile": seasonal_profile,
        "peak_months": [_month_label(m) for m in peak_nums],
        "peak_month_numbers": peak_nums,
        "trough_months": [_month_label(m) for m in trough_nums],
        "trough_month_numbers": trough_nums,
    }


def _build_feature_vector(
    modals: Sequence[float],
    mins: Sequence[float],
    maxs: Sequence[float],
    origin_idx: int,
    target_month: int,
) -> List[float]:
    """
    Construct feature vector at origin_idx predicting target_month:
      lag_1, lag_2, lag_3, lag_6, lag_12, rolling_volatility_3m,
      min_max_spread_ratio, month_sin, month_cos.
    """
    def _lag(offset: int) -> float:
        idx = max(0, origin_idx - offset)
        return float(modals[idx])

    lag_1 = _lag(0)
    lag_2 = _lag(1)
    lag_3 = _lag(2)
    lag_6 = _lag(5)
    lag_12 = _lag(11)

    rolling_vol_3m = float(np.std([lag_1, lag_2, lag_3]))
    spread_ratio = (
        max(0.0, float(maxs[origin_idx]) - float(mins[origin_idx])) / lag_1
        if lag_1 > 0
        else 0.0
    )
    angle = 2.0 * math.pi * (float(target_month) / 12.0)
    return [
        lag_1,
        lag_2,
        lag_3,
        lag_6,
        lag_12,
        rolling_vol_3m,
        spread_ratio,
        math.sin(angle),
        math.cos(angle),
    ]


def build_supervised_dataset(
    monthly_series: Sequence[Dict[str, Any]],
    horizon_months: int = 1,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Build (X, y_return, base_modal, actual_target_modal) arrays for walk-forward training.
    y_return = (target_modal - base_modal) / base_modal so trained models produce
    scale-invariant percentage projections that anchor cleanly onto live data.gov.in prices.
    """
    n = len(monthly_series)
    modals = [float(pt["modal_price"]) for pt in monthly_series]
    mins = [float(pt["min_price"]) for pt in monthly_series]
    maxs = [float(pt["max_price"]) for pt in monthly_series]

    start_origin = 11 if n >= 24 else min(2, max(0, n - horizon_months - 2))
    X_rows: List[List[float]] = []
    y_ret: List[float] = []
    bases: List[float] = []
    actuals: List[float] = []

    for origin in range(start_origin, n - horizon_months):
        target_idx = origin + horizon_months
        if not monthly_series[target_idx].get("is_real", True):
            continue
        base_p = modals[origin]
        target_p = modals[target_idx]
        if base_p <= 0 or target_p <= 0:
            continue
        target_month = int(monthly_series[target_idx]["month"])
        feat = _build_feature_vector(modals, mins, maxs, origin, target_month)
        X_rows.append(feat)
        y_ret.append((target_p - base_p) / base_p)
        bases.append(base_p)
        actuals.append(target_p)

    if not X_rows:
        return (
            np.empty((0, len(FEATURE_NAMES)), dtype=float),
            np.empty((0,), dtype=float),
            np.empty((0,), dtype=float),
            np.empty((0,), dtype=float),
        )

    return (
        np.array(X_rows, dtype=float),
        np.array(y_ret, dtype=float),
        np.array(bases, dtype=float),
        np.array(actuals, dtype=float),
    )


def _evaluate_timeseries_cv(
    X: np.ndarray,
    y_ret: np.ndarray,
    bases: np.ndarray,
    actuals: np.ndarray,
) -> Dict[str, Any]:
    """
    Evaluate candidate Ridge alphas and GradientBoostingRegressor using sklearn's
    TimeSeriesSplit walk-forward CV, returning out-of-sample MAPE (%) and RMSE (INR).
    """
    n_samples = len(X)
    if n_samples < 4:
        return {
            "best_alpha": 10.0,
            "mape_pct": 12.0,
            "rmse_inr": 0.0,
            "n_splits": 0,
            "n_samples": n_samples,
            "gbr_mape_pct": None,
            "gbr_rmse_inr": None,
        }

    n_splits = min(5, max(2, n_samples // 4))
    if n_splits >= n_samples:
        n_splits = max(2, n_samples - 1)
    tscv = TimeSeriesSplit(n_splits=n_splits)

    best_alpha = 10.0
    best_mape = float("inf")
    best_rmse = float("inf")

    for alpha in RIDGE_ALPHA_CANDIDATES:
        fold_actuals: List[float] = []
        fold_preds: List[float] = []
        for train_idx, test_idx in tscv.split(X):
            scaler = StandardScaler()
            X_tr = scaler.fit_transform(X[train_idx])
            X_te = scaler.transform(X[test_idx])
            model = Ridge(alpha=alpha)
            model.fit(X_tr, y_ret[train_idx])
            r_pred = np.clip(model.predict(X_te), -0.45, 0.45)
            p_pred = bases[test_idx] * (1.0 + r_pred)
            fold_actuals.extend(actuals[test_idx].tolist())
            fold_preds.extend(p_pred.tolist())

        arr_act = np.array(fold_actuals, dtype=float)
        arr_pred = np.array(fold_preds, dtype=float)
        mape = float(np.mean(np.abs(arr_act - arr_pred) / np.maximum(arr_act, 1e-6)) * 100.0)
        rmse = float(np.sqrt(np.mean((arr_act - arr_pred) ** 2)))
        if mape < best_mape:
            best_mape = mape
            best_rmse = rmse
            best_alpha = float(alpha)

    # Walk-forward GradientBoosting benchmark
    gbr_actuals: List[float] = []
    gbr_preds: List[float] = []
    for train_idx, test_idx in tscv.split(X):
        gbr = GradientBoostingRegressor(
            n_estimators=60,
            max_depth=2,
            learning_rate=0.06,
            subsample=0.85,
            random_state=42,
        )
        gbr.fit(X[train_idx], y_ret[train_idx])
        r_pred = np.clip(gbr.predict(X[test_idx]), -0.45, 0.45)
        p_pred = bases[test_idx] * (1.0 + r_pred)
        gbr_actuals.extend(actuals[test_idx].tolist())
        gbr_preds.extend(p_pred.tolist())

    arr_g_act = np.array(gbr_actuals, dtype=float)
    arr_g_pred = np.array(gbr_preds, dtype=float)
    gbr_mape = float(np.mean(np.abs(arr_g_act - arr_g_pred) / np.maximum(arr_g_act, 1e-6)) * 100.0)
    gbr_rmse = float(np.sqrt(np.mean((arr_g_act - arr_g_pred) ** 2)))

    return {
        "best_alpha": best_alpha,
        "mape_pct": round(best_mape, 2),
        "rmse_inr": round(best_rmse, 2),
        "n_splits": int(n_splits),
        "n_samples": int(n_samples),
        "gbr_mape_pct": round(gbr_mape, 2),
        "gbr_rmse_inr": round(gbr_rmse, 2),
    }


def _fit_ridge_export(
    X: np.ndarray,
    y_ret: np.ndarray,
    alpha: float,
) -> Optional[Dict[str, Any]]:
    if len(X) < 3:
        return None
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)
    # Guard zero-variance columns so runtime division never hits 0
    scales = [float(s) if abs(float(s)) > 1e-9 else 1.0 for s in scaler.scale_]
    model = Ridge(alpha=alpha)
    model.fit(X_scaled, y_ret)
    return {
        "model_type": "Ridge",
        "alpha": float(alpha),
        "feature_names": list(FEATURE_NAMES),
        "scaler_mean": [round(float(v), 6) for v in scaler.mean_],
        "scaler_scale": [round(s, 6) for s in scales],
        "weights": [round(float(w), 6) for w in model.coef_],
        "intercept": round(float(model.intercept_), 6),
    }


def _predict_ridge_dict(model_dict: Dict[str, Any], features: Sequence[float]) -> float:
    means = model_dict["scaler_mean"]
    scales = model_dict["scaler_scale"]
    weights = model_dict["weights"]
    intercept = float(model_dict["intercept"])
    score = intercept
    for val, mu, sc, w in zip(features, means, scales, weights):
        denom = sc if abs(sc) > 1e-9 else 1.0
        score += float(w) * ((float(val) - float(mu)) / denom)
    return float(score)


# ---------------------------------------------------------------------------
# Sprint 3B: Per-(commodity, market, variety) Quantile Forecasting (P10/P50/P90)
# ---------------------------------------------------------------------------


def enforce_monotonic_quantiles(p10: float, p50: float, p90: float) -> Tuple[float, float, float]:
    """Ensure non-negative prices and strict monotonic ordering: p10 <= p50 <= p90."""
    vals = sorted([max(0.01, float(p10)), max(0.01, float(p50)), max(0.01, float(p90))])
    return round(vals[0], 2), round(vals[1], 2), round(vals[2], 2)


def _create_quantile_regressor(quantile: float, n_samples: int) -> Any:
    """Create LightGBM quantile regressor when installed, else sklearn HistGradientBoostingRegressor."""
    q = float(quantile)
    if HAS_LIGHTGBM and lgb is not None:
        return lgb.LGBMRegressor(
            objective="quantile",
            alpha=q,
            n_estimators=80,
            learning_rate=0.05,
            num_leaves=min(15, max(4, n_samples // 6)),
            min_child_samples=max(3, min(10, n_samples // 10)),
            subsample=0.85,
            random_state=42,
            verbose=-1,
        )
    return HistGradientBoostingRegressor(
        loss="quantile",
        quantile=q,
        max_iter=80,
        learning_rate=0.05,
        max_depth=3,
        min_samples_leaf=max(3, min(10, n_samples // 10)),
        random_state=42,
    )


def _extract_arrival_quantity(row: Any) -> float:
    """Read optional arrival quantity/volume attribute from row, defaulting to 0.0 when unavailable."""
    for attr in ("arrival_quantity", "arrival_qty", "arrivals", "quantity", "volume"):
        val = getattr(row, attr, None)
        if val is not None:
            try:
                fval = float(val)
                if math.isfinite(fval) and fval >= 0.0:
                    return fval
            except (TypeError, ValueError):
                continue
    if isinstance(row, dict):
        for attr in ("arrival_quantity", "arrival_qty", "arrivals", "quantity", "volume"):
            val = row.get(attr)
            if val is not None:
                try:
                    fval = float(val)
                    if math.isfinite(fval) and fval >= 0.0:
                        return fval
                except (TypeError, ValueError):
                    continue
    return 0.0


def extract_daily_observations(rows: Sequence[Any]) -> List[Dict[str, Any]]:
    """
    Normalize raw MarketPriceHistory rows (ORM objects or dicts) into sorted daily observations
    with modal/min/max prices and optional arrival quantity.
    """
    by_date: Dict[Any, List[Dict[str, Any]]] = {}
    for row in rows:
        if isinstance(row, dict):
            dt = row.get("arrival_date")
            modal = row.get("modal_price_inr", row.get("modal_price", 0.0))
            min_p = row.get("min_price_inr", row.get("min_price", modal))
            max_p = row.get("max_price_inr", row.get("max_price", modal))
        else:
            dt = getattr(row, "arrival_date", None)
            modal = getattr(row, "modal_price_inr", 0.0)
            min_p = getattr(row, "min_price_inr", modal)
            max_p = getattr(row, "max_price_inr", modal)
        if dt is None:
            continue
        try:
            modal_f = float(modal)
            if not math.isfinite(modal_f) or modal_f <= 0:
                continue
            min_f = float(min_p) if min_p is not None and float(min_p) > 0 else modal_f
            max_f = float(max_p) if max_p is not None and float(max_p) > 0 else modal_f
        except (TypeError, ValueError):
            continue
        qty = _extract_arrival_quantity(row)
        by_date.setdefault(dt, []).append(
            {
                "modal_price": modal_f,
                "min_price": min(min_f, max_f),
                "max_price": max(min_f, max_f),
                "arrival_quantity": qty,
            }
        )

    observations: List[Dict[str, Any]] = []
    for dt in sorted(by_date.keys()):
        bucket = by_date[dt]
        avg_modal = sum(b["modal_price"] for b in bucket) / len(bucket)
        avg_min = sum(b["min_price"] for b in bucket) / len(bucket)
        avg_max = sum(b["max_price"] for b in bucket) / len(bucket)
        sum_qty = sum(b["arrival_quantity"] for b in bucket)
        observations.append(
            {
                "arrival_date": dt,
                "modal_price": round(avg_modal, 2),
                "min_price": round(avg_min, 2),
                "max_price": round(avg_max, 2),
                "arrival_quantity": round(sum_qty, 2),
                "year": int(dt.year),
                "month": int(dt.month),
                "day_of_year": int(dt.timetuple().tm_yday),
            }
        )
    return observations


def build_daily_quantile_features(
    observations: Sequence[Dict[str, Any]],
    origin_idx: int,
    target_date: Optional[Any] = None,
) -> List[float]:
    """
    Build daily feature vector at origin_idx:
      - modal price lags (1d, 7d, 14d, 30d)
      - rolling mean & std volatility (7d, 30d)
      - cyclical calendar features (sin/cos of day-of-year and month)
      - arrival quantity (0.0 when unavailable)
    """
    def _lag(days_back: int) -> float:
        idx = max(0, origin_idx - days_back)
        return float(observations[idx]["modal_price"])

    lag_1d = _lag(0)
    lag_7d = _lag(6)
    lag_14d = _lag(13)
    lag_30d = _lag(29)

    w7_start = max(0, origin_idx - 6)
    w7 = [float(observations[i]["modal_price"]) for i in range(w7_start, origin_idx + 1)]
    w30_start = max(0, origin_idx - 29)
    w30 = [float(observations[i]["modal_price"]) for i in range(w30_start, origin_idx + 1)]

    mean_7d = float(np.mean(w7))
    std_7d = float(np.std(w7)) if len(w7) > 1 else 0.0
    mean_30d = float(np.mean(w30))
    std_30d = float(np.std(w30)) if len(w30) > 1 else 0.0

    dt = target_date if target_date is not None else observations[origin_idx]["arrival_date"]
    doy = float(dt.timetuple().tm_yday)
    month = float(dt.month)
    doy_angle = 2.0 * math.pi * (doy / 365.25)
    month_angle = 2.0 * math.pi * (month / 12.0)

    arrival_qty = float(observations[origin_idx].get("arrival_quantity") or 0.0)
    return [
        lag_1d,
        lag_7d,
        lag_14d,
        lag_30d,
        mean_7d,
        std_7d,
        mean_30d,
        std_30d,
        math.sin(doy_angle),
        math.cos(doy_angle),
        math.sin(month_angle),
        math.cos(month_angle),
        arrival_qty,
    ]


def build_daily_supervised_dataset(
    observations: Sequence[Dict[str, Any]],
    horizon_days: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """
    Build supervised (X, y_return, base_modal, actual_target, effective_step) for a target horizon.
    Uses exact calendar-step matching when sufficient samples exist; otherwise adapts step size
    proportionally so 60-120 observation series still produce valid walk-forward training data.
    """
    n = len(observations)
    if n < 10:
        return (
            np.empty((0, len(DAILY_FEATURE_NAMES)), dtype=float),
            np.empty((0,), dtype=float),
            np.empty((0,), dtype=float),
            np.empty((0,), dtype=float),
            1,
        )

    # Estimate typical spacing in calendar days between consecutive observations
    if n >= 2:
        total_span = max(1, (observations[-1]["arrival_date"] - observations[0]["arrival_date"]).days)
        avg_gap = max(1.0, total_span / float(n - 1))
    else:
        avg_gap = 1.0

    raw_step = max(1, int(round(horizon_days / avg_gap)))
    max_step = max(1, n - 25)
    effective_step = min(raw_step, max_step)
    start_origin = min(29, max(0, n - effective_step - 20))

    X_rows: List[List[float]] = []
    y_ret: List[float] = []
    bases: List[float] = []
    actuals: List[float] = []

    for origin in range(start_origin, n - effective_step):
        target_idx = origin + effective_step
        base_p = float(observations[origin]["modal_price"])
        target_p = float(observations[target_idx]["modal_price"])
        if base_p <= 0 or target_p <= 0:
            continue
        target_dt = observations[target_idx]["arrival_date"]
        X_rows.append(build_daily_quantile_features(observations, origin, target_date=target_dt))
        y_ret.append((target_p - base_p) / base_p)
        bases.append(base_p)
        actuals.append(target_p)

    if not X_rows:
        return (
            np.empty((0, len(DAILY_FEATURE_NAMES)), dtype=float),
            np.empty((0,), dtype=float),
            np.empty((0,), dtype=float),
            np.empty((0,), dtype=float),
            effective_step,
        )

    return (
        np.array(X_rows, dtype=float),
        np.array(y_ret, dtype=float),
        np.array(bases, dtype=float),
        np.array(actuals, dtype=float),
        effective_step,
    )


def _train_quantile_gbdt_horizon(
    observations: Sequence[Dict[str, Any]],
    horizon_days: int,
    anchor_modal: float,
) -> Dict[str, Any]:
    """Train P10/P50/P90 quantile GBDT regressors for one horizon with walk-forward validation."""
    from datetime import timedelta

    X, y_ret, bases, actuals, eff_step = build_daily_supervised_dataset(observations, horizon_days)
    n_samples = len(X)
    last_idx = len(observations) - 1
    target_dt = observations[last_idx]["arrival_date"] + timedelta(days=horizon_days)
    latest_feat = np.array(
        [build_daily_quantile_features(observations, last_idx, target_date=target_dt)],
        dtype=float,
    )

    if n_samples < 8:
        # Defensive fallback if filtered dataset is tiny
        std_ret = float(np.std([o["modal_price"] for o in observations[-14:]])) / max(anchor_modal, 1.0)
        p10, p50, p90 = enforce_monotonic_quantiles(
            anchor_modal * (1.0 - max(0.05, std_ret * 1.28)),
            anchor_modal,
            anchor_modal * (1.0 + max(0.05, std_ret * 1.28)),
        )
        return {
            "horizon_days": int(horizon_days),
            "p10": p10,
            "p50": p50,
            "p90": p90,
            "mape": 10.0,
            "interval_coverage": 0.80,
            "model_type": "quantile_gbdt",
            "effective_step": int(eff_step),
            "observations_count": len(observations),
            "anchor_price": round(float(anchor_modal), 2),
        }

    # Walk-forward validation for MAPE and 80% interval coverage (p10 <= actual <= p90)
    n_splits = min(4, max(2, n_samples // 10))
    if n_splits >= n_samples:
        n_splits = 2
    tscv = TimeSeriesSplit(n_splits=n_splits)

    val_actuals: List[float] = []
    val_p50: List[float] = []
    val_covered: List[float] = []
    for train_idx, test_idx in tscv.split(X):
        if len(train_idx) < 5:
            continue
        q_preds: Dict[float, np.ndarray] = {}
        for q in QUANTILES:
            model = _create_quantile_regressor(q, len(train_idx))
            model.fit(X[train_idx], y_ret[train_idx])
            q_preds[q] = np.clip(model.predict(X[test_idx]), -0.45, 0.45)

        for i_local, orig_idx in enumerate(test_idx):
            base_p = float(bases[orig_idx])
            act_p = float(actuals[orig_idx])
            p10_v, p50_v, p90_v = enforce_monotonic_quantiles(
                base_p * (1.0 + float(q_preds[0.10][i_local])),
                base_p * (1.0 + float(q_preds[0.50][i_local])),
                base_p * (1.0 + float(q_preds[0.90][i_local])),
            )
            val_actuals.append(act_p)
            val_p50.append(p50_v)
            val_covered.append(1.0 if p10_v <= act_p <= p90_v else 0.0)

    if val_actuals:
        arr_act = np.array(val_actuals, dtype=float)
        arr_pred = np.array(val_p50, dtype=float)
        mape = float(np.mean(np.abs(arr_act - arr_pred) / np.maximum(arr_act, 1e-6)) * 100.0)
        coverage = float(np.mean(val_covered))
    else:
        mape = 10.0
        coverage = 0.80

    # Fit final quantile models on full supervised dataset
    final_preds: Dict[float, float] = {}
    for q in QUANTILES:
        model = _create_quantile_regressor(q, n_samples)
        model.fit(X, y_ret)
        final_preds[q] = float(np.clip(model.predict(latest_feat)[0], -0.45, 0.45))

    p10, p50, p90 = enforce_monotonic_quantiles(
        anchor_modal * (1.0 + final_preds[0.10]),
        anchor_modal * (1.0 + final_preds[0.50]),
        anchor_modal * (1.0 + final_preds[0.90]),
    )

    return {
        "horizon_days": int(horizon_days),
        "p10": p10,
        "p50": p50,
        "p90": p90,
        "mape": round(mape, 2),
        "interval_coverage": round(coverage, 4),
        "model_type": "quantile_gbdt",
        "backend": "lightgbm" if HAS_LIGHTGBM else "sklearn_hist_gbr",
        "effective_step": int(eff_step),
        "observations_count": len(observations),
        "anchor_price": round(float(anchor_modal), 2),
    }


def _train_ridge_seasonal_fallback(
    observations: Sequence[Dict[str, Any]],
    horizon_days: int,
    anchor_modal: float,
) -> Dict[str, Any]:
    """
    Graceful fallback for shorter series (< 60 observations):
    Ridge regression on observation lags + seasonal decomposition ratio, emitting
    calibrated monotonic P10/P50/P90 intervals tagged model_type='ridge_seasonal'.
    """
    from datetime import timedelta

    modals = np.array([float(o["modal_price"]) for o in observations], dtype=float)
    n = len(modals)
    rel_vol = float(np.std(np.diff(modals) / np.maximum(modals[:-1], 1e-6))) if n >= 2 else 0.05
    rel_vol = max(0.02, min(0.25, rel_vol))

    # Seasonal month ratio (fallback to 1.0 when sparse)
    by_month: Dict[int, List[float]] = {}
    for o in observations:
        by_month.setdefault(int(o["month"]), []).append(float(o["modal_price"]))
    overall_mean = float(np.mean(modals)) if n > 0 else anchor_modal
    last_dt = observations[-1]["arrival_date"]
    target_dt = last_dt + timedelta(days=horizon_days)
    cur_ratio = (float(np.mean(by_month[last_dt.month])) / overall_mean) if last_dt.month in by_month and overall_mean > 0 else 1.0
    tgt_ratio = (float(np.mean(by_month[target_dt.month])) / overall_mean) if target_dt.month in by_month and overall_mean > 0 else cur_ratio
    seasonal_ret = (tgt_ratio / cur_ratio) - 1.0 if cur_ratio > 0 else 0.0

    # Ridge trend return when we have enough points
    ridge_ret = 0.0
    mape = round(min(35.0, max(3.5, rel_vol * 100.0 * math.sqrt(horizon_days / 30.0))), 2)
    if n >= 8:
        X_rows: List[List[float]] = []
        y_ret: List[float] = []
        step = min(max(1, horizon_days // 15), max(1, n - 5))
        for i in range(2, n - step):
            m_ang = 2.0 * math.pi * (observations[i + step]["month"] / 12.0)
            X_rows.append([modals[i], modals[i - 1], modals[i - 2], math.sin(m_ang), math.cos(m_ang)])
            y_ret.append((modals[i + step] - modals[i]) / max(modals[i], 1e-6))
        if len(X_rows) >= 4:
            X_arr = np.array(X_rows, dtype=float)
            y_arr = np.array(y_ret, dtype=float)
            scaler = StandardScaler()
            X_sc = scaler.fit_transform(X_arr)
            model = Ridge(alpha=10.0)
            model.fit(X_sc, y_arr)
            t_ang = 2.0 * math.pi * (target_dt.month / 12.0)
            feat_last = scaler.transform(
                np.array([[modals[-1], modals[-2], modals[-3], math.sin(t_ang), math.cos(t_ang)]], dtype=float)
            )
            ridge_ret = float(np.clip(model.predict(feat_last)[0], -0.30, 0.30))

    blended_ret = max(-0.35, min(0.35, 0.6 * ridge_ret + 0.4 * seasonal_ret))
    p50_raw = anchor_modal * (1.0 + blended_ret)
    # 80% normal z-score ~ 1.2816 scaled by horizon uncertainty
    horizon_scale = math.sqrt(max(horizon_days, 1) / 30.0)
    half_band_pct = min(0.45, max(0.03, 1.2816 * rel_vol * horizon_scale))
    p10, p50, p90 = enforce_monotonic_quantiles(
        p50_raw * (1.0 - half_band_pct),
        p50_raw,
        p50_raw * (1.0 + half_band_pct),
    )

    return {
        "horizon_days": int(horizon_days),
        "p10": p10,
        "p50": p50,
        "p90": p90,
        "mape": mape,
        "interval_coverage": 0.80,
        "model_type": "ridge_seasonal",
        "observations_count": n,
        "anchor_price": round(float(anchor_modal), 2),
    }


def train_series_quantile_forecasts(
    commodity: str,
    market: str,
    variety: str,
    rows: Sequence[Any],
    state: str = "Karnataka",
    horizons: Sequence[int] = FORECAST_HORIZONS_DAYS,
    trained_at: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """
    Train P10/P50/P90 forecasts for one (commodity, market, variety) series across horizons.
    - >= 60 valid daily observations: quantile GBDT (model_type='quantile_gbdt')
    - < 60 valid daily observations: Ridge + seasonal fallback (model_type='ridge_seasonal')
    """
    obs = extract_daily_observations(rows)
    if not obs:
        return []

    anchor_modal = float(obs[-1]["modal_price"])
    ts = trained_at or datetime.now(timezone.utc)
    use_gbdt = len(obs) >= QUANTILE_MIN_OBSERVATIONS

    results: List[Dict[str, Any]] = []
    for h in horizons:
        h_int = int(h)
        if use_gbdt:
            pred = _train_quantile_gbdt_horizon(obs, h_int, anchor_modal)
        else:
            pred = _train_ridge_seasonal_fallback(obs, h_int, anchor_modal)
        pred.update(
            {
                "commodity": str(commodity),
                "state": str(state or "Karnataka"),
                "market": str(market or ""),
                "variety": str(variety or ""),
                "trained_at": ts,
            }
        )
        results.append(pred)
    return results


def upsert_commodity_price_forecasts(db: Any, forecast_rows: Sequence[Dict[str, Any]]) -> int:
    """
    Idempotently upsert precomputed forecast rows into commodity_price_forecasts
    keyed by (commodity, market, variety, horizon_days). Works on PostgreSQL and SQLite.
    """
    if not forecast_rows:
        return 0
    upserted = 0
    for row in forecast_rows:
        commodity = str(row["commodity"])
        market = str(row.get("market") or "")
        variety = str(row.get("variety") or "")
        horizon_days = int(row["horizon_days"])
        p10, p50, p90 = enforce_monotonic_quantiles(row["p10"], row["p50"], row["p90"])
        trained_at = row.get("trained_at") or datetime.now(timezone.utc)
        if isinstance(trained_at, str):
            try:
                trained_at = datetime.fromisoformat(trained_at)
            except ValueError:
                trained_at = datetime.now(timezone.utc)

        existing = (
            db.query(models.CommodityPriceForecast)
            .filter(
                models.CommodityPriceForecast.commodity == commodity,
                models.CommodityPriceForecast.market == market,
                models.CommodityPriceForecast.variety == variety,
                models.CommodityPriceForecast.horizon_days == horizon_days,
            )
            .first()
        )
        if existing is None:
            existing = models.CommodityPriceForecast(
                commodity=commodity,
                state=str(row.get("state") or "Karnataka"),
                market=market,
                variety=variety,
                horizon_days=horizon_days,
                p10=p10,
                p50=p50,
                p90=p90,
                mape=float(row["mape"]) if row.get("mape") is not None else None,
                interval_coverage=float(row["interval_coverage"]) if row.get("interval_coverage") is not None else None,
                model_type=str(row.get("model_type") or "ridge_seasonal"),
                observations_count=int(row["observations_count"]) if row.get("observations_count") is not None else None,
                anchor_price=float(row["anchor_price"]) if row.get("anchor_price") is not None else None,
                trained_at=trained_at,
                updated_at=datetime.now(timezone.utc),
            )
            db.add(existing)
        else:
            existing.state = str(row.get("state") or existing.state or "Karnataka")
            existing.p10 = p10
            existing.p50 = p50
            existing.p90 = p90
            existing.mape = float(row["mape"]) if row.get("mape") is not None else None
            existing.interval_coverage = float(row["interval_coverage"]) if row.get("interval_coverage") is not None else None
            existing.model_type = str(row.get("model_type") or "ridge_seasonal")
            existing.observations_count = int(row["observations_count"]) if row.get("observations_count") is not None else None
            existing.anchor_price = float(row["anchor_price"]) if row.get("anchor_price") is not None else None
            existing.trained_at = trained_at
            existing.updated_at = datetime.now(timezone.utc)
        upserted += 1

    db.commit()
    return upserted


def train_commodity_model(
    commodity: str,
    state: str,
    rows: Sequence[Any],
    min_months: int = MIN_HISTORY_MONTHS,
    variety: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Train seasonal + Ridge forecasting weights for one (commodity, state[, variety]) series.
    Returns None when real observed months < min_months.
    """
    monthly_series = aggregate_monthly_series(rows)
    real_months = [pt for pt in monthly_series if pt.get("is_real", True)]
    if len(real_months) < min_months:
        return None

    seasonal = compute_seasonal_indices(monthly_series)

    # Horizon 1 month (30-day) & Horizon 3 months (90-day)
    X1, y1, b1, a1 = build_supervised_dataset(monthly_series, horizon_months=1)
    if len(X1) < 3:
        return None
    cv_1m = _evaluate_timeseries_cv(X1, y1, b1, a1)
    ridge_1m = _fit_ridge_export(X1, y1, alpha=cv_1m["best_alpha"])

    X3, y3, b3, a3 = build_supervised_dataset(monthly_series, horizon_months=3)
    if len(X3) >= 4:
        cv_3m = _evaluate_timeseries_cv(X3, y3, b3, a3)
        ridge_3m = _fit_ridge_export(X3, y3, alpha=cv_3m["best_alpha"])
    else:
        cv_3m = {
            "best_alpha": cv_1m["best_alpha"],
            "mape_pct": round(cv_1m["mape_pct"] * 1.35, 2),
            "rmse_inr": round(cv_1m["rmse_inr"] * 1.35, 2),
            "n_splits": 0,
            "n_samples": int(len(X3)),
            "gbr_mape_pct": None,
            "gbr_rmse_inr": None,
        }
        ridge_3m = None

    modals = [float(pt["modal_price"]) for pt in monthly_series]
    mins = [float(pt["min_price"]) for pt in monthly_series]
    maxs = [float(pt["max_price"]) for pt in monthly_series]
    last_idx = len(monthly_series) - 1
    last_pt = monthly_series[last_idx]
    cur_month = int(last_pt["month"])
    next_1m_month = (cur_month % 12) + 1
    next_3m_month = ((cur_month + 2) % 12) + 1

    feat_1m = _build_feature_vector(modals, mins, maxs, last_idx, next_1m_month)
    raw_ret_30d = _predict_ridge_dict(ridge_1m, feat_1m) if ridge_1m else 0.0
    raw_ret_30d = max(-0.35, min(0.35, raw_ret_30d))

    if ridge_3m:
        feat_3m = _build_feature_vector(modals, mins, maxs, last_idx, next_3m_month)
        raw_ret_90d = _predict_ridge_dict(ridge_3m, feat_3m)
    else:
        s_cur = seasonal["seasonal_indices"].get(str(cur_month), 1.0) or 1.0
        s_3m = seasonal["seasonal_indices"].get(str(next_3m_month), 1.0) or 1.0
        raw_ret_90d = (s_3m / s_cur) - 1.0
    raw_ret_90d = max(-0.45, min(0.45, raw_ret_90d))
    raw_ret_15d = max(-0.25, min(0.25, raw_ret_30d * 0.5))

    real_modals_sorted = sorted(float(pt["modal_price"]) for pt in real_months)
    quantiles = {
        str(p): round(float(np.percentile(real_modals_sorted, p)), 2)
        for p in range(0, 101, 5)
    }

    return {
        "commodity": commodity,
        "variety": variety,
        "state": state,
        "months_count": len(real_months),
        "dense_months_count": len(monthly_series),
        "first_month": f"{real_months[0]['year']:04d}-{real_months[0]['month']:02d}",
        "latest_month": f"{real_months[-1]['year']:04d}-{real_months[-1]['month']:02d}",
        "latest_modal_inr": round(float(real_months[-1]["modal_price"]), 2),
        "recent_monthly_history": [
            {
                "year": int(pt["year"]),
                "month": int(pt["month"]),
                "modal_price": round(float(pt["modal_price"]), 2),
                "min_price": round(float(pt["min_price"]), 2),
                "max_price": round(float(pt["max_price"]), 2),
            }
            for pt in monthly_series[-12:]
        ],
        "seasonal_indices": seasonal["seasonal_indices"],
        "seasonal_profile": seasonal["seasonal_profile"],
        "peak_months": seasonal["peak_months"],
        "peak_month_numbers": seasonal["peak_month_numbers"],
        "trough_months": seasonal["trough_months"],
        "trough_month_numbers": seasonal["trough_month_numbers"],
        "historical_stats": {
            "min_modal_inr": round(real_modals_sorted[0], 2),
            "median_modal_inr": round(float(np.median(real_modals_sorted)), 2),
            "max_modal_inr": round(real_modals_sorted[-1], 2),
            "mean_modal_inr": round(float(np.mean(real_modals_sorted)), 2),
            "quantiles": quantiles,
            "sample_count": len(real_modals_sorted),
        },
        "metrics": {
            "horizon_30d": cv_1m,
            "horizon_90d": cv_3m,
            "mape_pct": cv_1m["mape_pct"],
            "rmse_inr": cv_1m["rmse_inr"],
        },
        "models": {
            "horizon_30d": ridge_1m,
            "horizon_90d": ridge_3m,
        },
        "default_projections_pct": {
            "15d": round(raw_ret_15d * 100.0, 2),
            "30d": round(raw_ret_30d * 100.0, 2),
            "90d": round(raw_ret_90d * 100.0, 2),
        },
    }


def train_all_from_session(
    db: Any,
    state: Optional[str] = None,
    min_year: int = DEFAULT_MIN_YEAR,
    max_year: int = DEFAULT_MAX_YEAR,
    min_months: int = MIN_HISTORY_MONTHS,
) -> Dict[str, Any]:
    """Load real MarketPriceHistory rows from SQLAlchemy session and train all eligible commodities & varieties."""
    query = db.query(models.MarketPriceHistory).filter(
        models.MarketPriceHistory.source.in_(agmarknet.REAL_SOURCES),
        models.MarketPriceHistory.year >= int(min_year),
        models.MarketPriceHistory.year <= int(max_year),
    )
    if state and state.strip().upper() != "ALL":
        query = query.filter(models.MarketPriceHistory.state == state.strip())

    rows = query.order_by(
        models.MarketPriceHistory.state.asc(),
        models.MarketPriceHistory.commodity.asc(),
        models.MarketPriceHistory.arrival_date.asc(),
    ).all()

    grouped: Dict[Tuple[str, str], List[Any]] = {}
    grouped_varieties: Dict[Tuple[str, str, str], List[Any]] = {}
    for r in rows:
        canon_comm = agmarknet.resolve_canonical_commodity(r.commodity)
        if not agmarknet.is_valid_commodity_price_bounds(
            canon_comm,
            min_price=getattr(r, "min_price_inr", None),
            modal_price=getattr(r, "modal_price_inr", None),
            max_price=getattr(r, "max_price_inr", None),
        ):
            continue
        grouped.setdefault((r.state, canon_comm), []).append(r)
        norm_var = agmarknet.normalize_variety(canon_comm, getattr(r, "variety", None))
        if norm_var:
            grouped_varieties.setdefault((r.state, canon_comm, norm_var), []).append(r)

    by_state: Dict[str, Dict[str, Any]] = {}
    primary_commodities: Dict[str, Any] = {}
    skipped: List[Dict[str, Any]] = []

    for (st, comm), group_rows in sorted(grouped.items()):
        result = train_commodity_model(
            commodity=comm,
            state=st,
            rows=group_rows,
            min_months=min_months,
            variety=None,
        )
        if result is None:
            distinct_months = len({(int(r.year), int(r.month)) for r in group_rows})
            skipped.append({"state": st, "commodity": comm, "months_count": distinct_months})
            continue
        by_state.setdefault(st, {})[comm] = result
        existing = primary_commodities.get(comm)
        if existing is None or st == "Karnataka" or (
            existing.get("state") != "Karnataka" and result["months_count"] > existing["months_count"]
        ):
            primary_commodities[comm] = result

    varieties_by_state: Dict[str, Dict[str, Dict[str, Any]]] = {}
    primary_varieties: Dict[str, Dict[str, Any]] = {}
    skipped_varieties: List[Dict[str, Any]] = []

    for (st, comm, var_name), v_rows in sorted(grouped_varieties.items()):
        v_result = train_commodity_model(
            commodity=comm,
            state=st,
            rows=v_rows,
            min_months=min_months,
            variety=var_name,
        )
        if v_result is None:
            distinct_months = len({(int(r.year), int(r.month)) for r in v_rows})
            latest_row = max(v_rows, key=lambda r: r.arrival_date)
            parent_var = (
                agmarknet.ARECA_VARIETY_PARENT_MAP.get(var_name)
                if comm == agmarknet.ARECA_NUT_COMMODITY_NAME
                else None
            )
            skipped_varieties.append({
                "state": st,
                "commodity": comm,
                "variety": var_name,
                "months_count": distinct_months,
                "latest_modal_inr": round(float(latest_row.modal_price_inr), 2),
                "mapped_parent_variety": parent_var,
            })
            continue
        varieties_by_state.setdefault(st, {}).setdefault(comm, {})[var_name] = v_result
        comm_prim = primary_varieties.setdefault(comm, {})
        existing_v = comm_prim.get(var_name)
        if existing_v is None or st == "Karnataka" or (
            existing_v.get("state") != "Karnataka" and v_result["months_count"] > existing_v["months_count"]
        ):
            comm_prim[var_name] = v_result

    return {
        "schema_version": "1.1",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "source_window": f"{min_year}-{max_year}",
        "min_history_months": int(min_months),
        "total_rows_loaded": len(rows),
        "commodities_trained": len(primary_commodities),
        "commodities_skipped": len(skipped),
        "varieties_trained": sum(len(v) for v in primary_varieties.values()),
        "varieties_skipped": len(skipped_varieties),
        "skipped": skipped,
        "skipped_varieties": skipped_varieties,
        "variety_parent_map": dict(agmarknet.ARECA_VARIETY_PARENT_MAP),
        "commodities": primary_commodities,
        "by_state": by_state,
        "varieties": primary_varieties,
        "varieties_by_state": varieties_by_state,
    }


def _merge_forecast_artifacts(
    existing: Dict[str, Any],
    fresh: Dict[str, Any],
) -> Dict[str, Any]:
    """Merge freshly trained commodities/varieties into an existing forecast JSON without dropping longer series."""
    merged_commodities = dict(existing.get("commodities") or {})
    for comm, entry in (fresh.get("commodities") or {}).items():
        prev = merged_commodities.get(comm)
        if prev is None or int(entry.get("months_count") or 0) >= int(prev.get("months_count") or 0):
            merged_commodities[comm] = entry

    merged_by_state = {
        st: dict(cmap)
        for st, cmap in (existing.get("by_state") or {}).items()
        if isinstance(cmap, dict)
    }
    for st, cmap in (fresh.get("by_state") or {}).items():
        if not isinstance(cmap, dict):
            continue
        target_map = merged_by_state.setdefault(st, {})
        for comm, entry in cmap.items():
            prev = target_map.get(comm)
            if prev is None or int(entry.get("months_count") or 0) >= int(prev.get("months_count") or 0):
                target_map[comm] = entry

    merged_varieties = {
        comm: dict(vmap)
        for comm, vmap in (existing.get("varieties") or {}).items()
        if isinstance(vmap, dict)
    }
    for comm, vmap in (fresh.get("varieties") or {}).items():
        if not isinstance(vmap, dict):
            continue
        # Replace stale variety map for freshly trained commodities so renamed/normalized varieties don't duplicate
        merged_varieties[comm] = dict(vmap)

    merged_v_by_state = {
        st: {comm: dict(vmap) for comm, vmap in cmap.items() if isinstance(vmap, dict)}
        for st, cmap in (existing.get("varieties_by_state") or {}).items()
        if isinstance(cmap, dict)
    }
    for st, cmap in (fresh.get("varieties_by_state") or {}).items():
        if not isinstance(cmap, dict):
            continue
        st_target = merged_v_by_state.setdefault(st, {})
        for comm, vmap in cmap.items():
            if not isinstance(vmap, dict):
                continue
            st_target[comm] = dict(vmap)

    existing_skipped = {
        (s.get("state"), s.get("commodity")): s
        for s in (existing.get("skipped") or [])
        if isinstance(s, dict)
    }
    for s in (fresh.get("skipped") or []):
        if isinstance(s, dict) and s.get("commodity") not in merged_commodities:
            existing_skipped[(s.get("state"), s.get("commodity"))] = s
    merged_skipped = [
        v for (_, comm), v in sorted(existing_skipped.items())
        if comm not in merged_commodities
    ]

    existing_skipped_vars = {
        (s.get("state"), s.get("commodity"), s.get("variety")): s
        for s in (existing.get("skipped_varieties") or [])
        if isinstance(s, dict)
    }
    for s in (fresh.get("skipped_varieties") or []):
        if isinstance(s, dict):
            existing_skipped_vars[(s.get("state"), s.get("commodity"), s.get("variety"))] = s
    merged_skipped_vars = [
        v for (_, comm, var), v in sorted(existing_skipped_vars.items())
        if var not in (merged_varieties.get(comm) or {})
    ]

    return {
        **existing,
        **fresh,
        "commodities_trained": len(merged_commodities),
        "commodities_skipped": len(merged_skipped),
        "varieties_trained": sum(len(v) for v in merged_varieties.values()),
        "varieties_skipped": len(merged_skipped_vars),
        "skipped": merged_skipped,
        "skipped_varieties": merged_skipped_vars,
        "commodities": merged_commodities,
        "by_state": merged_by_state,
        "varieties": merged_varieties,
        "varieties_by_state": merged_v_by_state,
    }


def train_and_persist_quantile_forecasts(
    db: Any,
    state: Optional[str] = None,
    min_year: int = DEFAULT_MIN_YEAR,
    max_year: int = DEFAULT_MAX_YEAR,
) -> Dict[str, Any]:
    """
    Load real MarketPriceHistory rows grouped by (commodity, market_name, variety),
    train P10/P50/P90 quantile forecasts (GBDT >= 60 obs, Ridge+seasonal < 60 obs),
    and upsert into commodity_price_forecasts.
    """
    query = db.query(models.MarketPriceHistory).filter(
        models.MarketPriceHistory.source.in_(agmarknet.REAL_SOURCES),
        models.MarketPriceHistory.year >= int(min_year),
        models.MarketPriceHistory.year <= int(max_year),
    )
    if state and state.strip().upper() != "ALL":
        query = query.filter(models.MarketPriceHistory.state == state.strip())

    rows = query.order_by(
        models.MarketPriceHistory.commodity.asc(),
        models.MarketPriceHistory.market_name.asc(),
        models.MarketPriceHistory.arrival_date.asc(),
    ).all()

    grouped: Dict[Tuple[str, str, str, str], List[Any]] = {}
    for r in rows:
        canon_comm = agmarknet.resolve_canonical_commodity(r.commodity)
        if not agmarknet.is_valid_commodity_price_bounds(
            canon_comm,
            min_price=getattr(r, "min_price_inr", None),
            modal_price=getattr(r, "modal_price_inr", None),
            max_price=getattr(r, "max_price_inr", None),
        ):
            continue
        norm_var = agmarknet.normalize_variety(canon_comm, getattr(r, "variety", None)) or ""
        market_name = str(getattr(r, "market_name", "") or "").strip()
        grouped.setdefault((canon_comm, market_name, norm_var, str(r.state)), []).append(r)

    trained_at = datetime.now(timezone.utc)
    all_rows: List[Dict[str, Any]] = []
    gbdt_series = 0
    ridge_series = 0
    for (comm, market_name, norm_var, st), g_rows in sorted(grouped.items()):
        series_preds = train_series_quantile_forecasts(
            commodity=comm,
            market=market_name,
            variety=norm_var,
            rows=g_rows,
            state=st,
            trained_at=trained_at,
        )
        if not series_preds:
            continue
        if series_preds[0]["model_type"] == "quantile_gbdt":
            gbdt_series += 1
        else:
            ridge_series += 1
        all_rows.extend(series_preds)

    # Ensure table exists when running against a fresh SQLite DB without Alembic
    bind = db.get_bind()
    if bind is not None:
        models.CommodityPriceForecast.__table__.create(bind=bind, checkfirst=True)
    upserted = upsert_commodity_price_forecasts(db, all_rows)
    return {
        "series_trained": gbdt_series + ridge_series,
        "quantile_gbdt_series": gbdt_series,
        "ridge_seasonal_series": ridge_series,
        "rows_upserted": upserted,
    }


def run_training_pipeline(
    database_url: Optional[str] = None,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    state: Optional[str] = None,
    min_year: int = DEFAULT_MIN_YEAR,
    max_year: int = DEFAULT_MAX_YEAR,
    min_months: int = MIN_HISTORY_MONTHS,
    merge_existing: bool = False,
) -> Dict[str, Any]:
    """Connect to DATABASE_URL, train per-commodity models, upsert quantile forecasts, and export JSON."""
    raw_url = (database_url or os.getenv("DATABASE_URL") or "").strip()
    resolved_url = database.normalize_database_url(raw_url)
    engine = create_engine(resolved_url, **database.build_engine_kwargs(resolved_url))
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    db = SessionLocal()
    try:
        artifact = train_all_from_session(
            db=db,
            state=state,
            min_year=min_year,
            max_year=max_year,
            min_months=min_months,
        )
        quantile_summary = train_and_persist_quantile_forecasts(
            db=db,
            state=state,
            min_year=min_year,
            max_year=max_year,
        )
    finally:
        db.close()
        engine.dispose()

    artifact["quantile_forecasts"] = quantile_summary
    artifact["database_dialect"] = engine.dialect.name
    artifact["database_url_configured"] = bool(raw_url)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if merge_existing and out.exists():
        try:
            existing = json.loads(out.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                artifact = _merge_forecast_artifacts(existing, artifact)
        except (OSError, ValueError):
            pass
    out.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    return artifact


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Train offline commodity price forecasters from 2021-2026 MarketPriceHistory."
    )
    parser.add_argument("--database-url", default="", help="Override DATABASE_URL from backend/.env")
    parser.add_argument("--state", default="ALL", help="Filter by state name or ALL (default: ALL)")
    parser.add_argument("--min-year", type=int, default=DEFAULT_MIN_YEAR)
    parser.add_argument("--max-year", type=int, default=DEFAULT_MAX_YEAR)
    parser.add_argument("--min-months", type=int, default=MIN_HISTORY_MONTHS)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH))
    parser.add_argument(
        "--merge-existing",
        action="store_true",
        help="Merge newly trained commodities/varieties into existing output JSON instead of overwriting missing crops",
    )
    args = parser.parse_args(argv)

    artifact = run_training_pipeline(
        database_url=args.database_url or None,
        output_path=Path(args.output),
        state=args.state,
        min_year=args.min_year,
        max_year=args.max_year,
        min_months=args.min_months,
        merge_existing=args.merge_existing,
    )
    print(
        f"[Forecaster] Dialect={artifact['database_dialect']} | "
        f"rows={artifact['total_rows_loaded']} | "
        f"commodities_trained={artifact['commodities_trained']} | "
        f"varieties_trained={artifact.get('varieties_trained', 0)} | "
        f"skipped={artifact['commodities_skipped']} -> {args.output}"
    )
    for comm, entry in sorted(artifact.get("commodities", {}).items()):
        m = entry["metrics"]
        p = entry["default_projections_pct"]
        print(
            f"  - {comm:26} ({entry['state']}, {entry['months_count']}m) | "
            f"MAPE={m['mape_pct']:.2f}% | RMSE=₹{m['rmse_inr']:,.0f} | "
            f"Peak={','.join(entry['peak_months'])} | "
            f"15d={p['15d']:+.1f}% 30d={p['30d']:+.1f}% 90d={p['90d']:+.1f}%"
        )
    for comm, var_map in sorted(artifact.get("varieties", {}).items()):
        print(f"  [Varieties: {comm}]")
        for var_name, entry in sorted(var_map.items()):
            m = entry["metrics"]
            p = entry["default_projections_pct"]
            print(
                f"    * {var_name:22} ({entry['state']}, {entry['months_count']}m) | "
                f"MAPE={m['mape_pct']:.2f}% | RMSE=₹{m['rmse_inr']:,.0f} | "
                f"Peak={','.join(entry['peak_months'])} | "
                f"15d={p['15d']:+.1f}% 30d={p['30d']:+.1f}% 90d={p['90d']:+.1f}%"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
