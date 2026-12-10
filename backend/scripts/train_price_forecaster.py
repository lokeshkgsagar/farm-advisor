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
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.model_selection import TimeSeriesSplit
from sklearn.preprocessing import StandardScaler
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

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
        target_vmap = merged_varieties.setdefault(comm, {})
        for var_name, entry in vmap.items():
            prev = target_vmap.get(var_name)
            if prev is None or int(entry.get("months_count") or 0) >= int(prev.get("months_count") or 0):
                target_vmap[var_name] = entry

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
            comm_target = st_target.setdefault(comm, {})
            for var_name, entry in vmap.items():
                prev = comm_target.get(var_name)
                if prev is None or int(entry.get("months_count") or 0) >= int(prev.get("months_count") or 0):
                    comm_target[var_name] = entry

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


def run_training_pipeline(
    database_url: Optional[str] = None,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    state: Optional[str] = None,
    min_year: int = DEFAULT_MIN_YEAR,
    max_year: int = DEFAULT_MAX_YEAR,
    min_months: int = MIN_HISTORY_MONTHS,
    merge_existing: bool = False,
) -> Dict[str, Any]:
    """Connect to DATABASE_URL, train per-commodity models, and export JSON to output_path."""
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
    finally:
        db.close()
        engine.dispose()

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
