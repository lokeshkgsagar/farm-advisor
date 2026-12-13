"""
Bulk importer for Claude AI's executed KMV Areca Nut & Paddy CSV outputs
into Neon PostgreSQL (or local SQLite) without touching any other commodities.

Reads from backend/data/claude_outputs/:
  - kmv_clean_history.csv
  - kmv_forecasts_p10_p50_p90.csv

Supports:
  --dry-run   Validate CSV columns, date ranges, row counts, and p10 <= p50 <= p90
              without writing to the database or deleting cache files.
  --purge     Delete existing rows ONLY for Areca Nut and Paddy across all
              historical/daily/cached price tables and commodity_price_forecasts,
              plus any stale local model cache files for those two crops.

Usage:
  .\\backend\\.venv\\Scripts\\python.exe backend/scripts/import_claude_kmv_outputs.py --dry-run
  .\\backend\\.venv\\Scripts\\python.exe backend/scripts/import_claude_kmv_outputs.py --purge
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import date, datetime, timezone
import os
from pathlib import Path
import statistics
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import create_engine, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, sessionmaker

SCRIPT_PATH = Path(__file__).resolve()
BACKEND_DIR = SCRIPT_PATH.parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:
    from dotenv import load_dotenv

    load_dotenv(BACKEND_DIR / ".env")
except ImportError:
    pass

from commodity_catalog import PAN_INDIA_COMMODITIES, normalize_category  # noqa: E402
import database  # noqa: E402
import models  # noqa: E402
from services import agmarknet  # noqa: E402

DEFAULT_CLAUDE_DIR = BACKEND_DIR / "data" / "claude_outputs"
HISTORY_CSV_NAME = "kmv_clean_history.csv"
FORECASTS_CSV_NAME = "kmv_forecasts_p10_p50_p90.csv"
DEFAULT_BATCH_SIZE = 1000
TARGET_STATE = "Karnataka"

HISTORY_REQUIRED_COLUMNS: Tuple[str, ...] = (
    "commodity",
    "district",
    "market",
    "variety",
    "price_date",
    "min_price",
    "max_price",
    "modal_price",
    "arrivals",
    "unit",
)

FORECAST_REQUIRED_COLUMNS: Tuple[str, ...] = (
    "commodity",
    "district",
    "market",
    "variety",
    "horizon_days",
    "latest_rate_date",
    "latest_modal_price",
    "p10",
    "p50",
    "p90",
    "forecast_price",
    "mape",
    "interval_coverage",
    "price_percentile",
    "peak_months",
    "off_peak_months",
    "model_type",
    "trained_at",
)

VALID_HORIZONS = {15, 30, 90}

TARGET_CANONICAL_COMMODITIES: Tuple[str, ...] = (
    agmarknet.ARECA_NUT_COMMODITY_NAME,
    agmarknet.PADDY_COMMODITY_NAME,
)

PURGE_ARECA_NAMES: Tuple[str, ...] = (
    "Areca Nut",
    "Areca Nut (Chali)",
    "Areca Nut (Red)",
    "Arecanut",
    "Arecanut(Betelnut/Supari)",
)

PURGE_PADDY_NAMES: Tuple[str, ...] = (
    "Paddy (Fine)",
    "Paddy",
    "Paddy(Common)",
    "Paddy(Dhan)(Common)",
    "Paddy (Coarse)",
    "Paddy (Basmati)",
    "Paddy(Dhan)",
    "Paddy(Dhan)(Basmati)",
)

PURGE_COMMODITY_NAMES: Tuple[str, ...] = PURGE_ARECA_NAMES + PURGE_PADDY_NAMES

DEFAULT_MODEL_CACHE_DIRS: Tuple[Path, ...] = (
    BACKEND_DIR / ".cache" / "models",
    BACKEND_DIR / ".cache" / "forecasts",
    BACKEND_DIR / "data" / "models",
    BACKEND_DIR / "data" / "cache",
)

CACHE_PURGE_TOKENS: Tuple[str, ...] = ("areca", "paddy")


def _log(msg: str) -> None:
    print(msg, flush=True)


def canonicalize_target_commodity(raw_name: Any) -> str:
    """Resolve Areca Nut or Paddy CSV commodity names to Farm Advisor canonical DB names."""
    cleaned = str(raw_name or "").strip()
    low = cleaned.lower()
    if low in {"areca nut", "areca nut (chali)", "areca nut (red)", "arecanut", "arecanut(betelnut/supari)", "areca"}:
        return agmarknet.ARECA_NUT_COMMODITY_NAME
    if low in {"paddy", "paddy (fine)", "paddy(common)", "paddy(dhan)(common)", "paddy (coarse)", "paddy (basmati)"}:
        return agmarknet.PADDY_COMMODITY_NAME
    raise ValueError(
        f"Unexpected commodity '{cleaned}' in Claude KMV CSV; only Areca Nut and Paddy are allowed."
    )


def _parse_positive_float(raw_val: Any, field_name: str, line_num: int) -> float:
    s = str(raw_val or "").strip().replace(",", "")
    if not s:
        raise ValueError(f"Line {line_num}: missing required numeric field '{field_name}'")
    try:
        val = float(s)
    except ValueError as exc:
        raise ValueError(f"Line {line_num}: invalid float '{raw_val}' for '{field_name}'") from exc
    if val <= 0:
        raise ValueError(f"Line {line_num}: '{field_name}' must be > 0, got {val}")
    return val


def _parse_optional_positive_float(raw_val: Any) -> Optional[float]:
    s = str(raw_val or "").strip().replace(",", "")
    if not s or s.upper() in {"NR", "NA", "N/A", "NULL", "NONE", "-", "--"}:
        return None
    try:
        val = float(s)
        return val if val > 0 else None
    except ValueError:
        return None


def _parse_optional_float(raw_val: Any) -> Optional[float]:
    s = str(raw_val or "").strip().replace(",", "")
    if not s or s.upper() in {"NR", "NA", "N/A", "NULL", "NONE", "-", "--"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _parse_naive_utc_datetime(raw_ts: Any, fallback: Optional[datetime] = None) -> datetime:
    s = str(raw_ts or "").strip()
    if not s:
        return fallback or database.utc_now()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return fallback or database.utc_now()
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _validate_csv_columns(fieldnames: Optional[Sequence[str]], required: Tuple[str, ...], csv_path: Path) -> List[str]:
    if not fieldnames:
        raise ValueError(f"CSV file '{csv_path}' is empty or missing header row.")
    cols = [c.strip() for c in fieldnames if c is not None]
    missing = [col for col in required if col not in cols]
    if missing:
        raise ValueError(f"CSV '{csv_path}' is missing required columns: {missing}")
    return cols


def load_and_validate_history_csv(
    history_csv: Path,
) -> Tuple[List[Dict[str, Any]], Dict[Tuple[str, str, str], int], Dict[str, Any]]:
    """
    Parse and validate kmv_clean_history.csv, normalize canonical commodity/district/variety,
    and deduplicate on (commodity, state, market_name, arrival_date, variety).
    """
    if not history_csv.exists():
        raise FileNotFoundError(f"History CSV not found: {history_csv}")

    raw_rows_count = 0
    merged_duplicates = 0
    min_gt_max_swaps = 0
    blank_minmax_filled = 0

    deduped: Dict[Tuple[str, str, str, date, str], Dict[str, Any]] = {}
    raw_obs_counts: Dict[Tuple[str, str, str], int] = Counter()
    dates_by_comm: Dict[str, List[date]] = defaultdict(list)
    markets_by_comm: Dict[str, set] = defaultdict(set)
    varieties_by_comm: Dict[str, set] = defaultdict(set)
    districts_seen: set = set()

    with history_csv.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        cols = _validate_csv_columns(reader.fieldnames, HISTORY_REQUIRED_COLUMNS, history_csv)

        for line_num, row in enumerate(reader, start=2):
            raw_rows_count += 1
            canonical = canonicalize_target_commodity(row.get("commodity"))

            arr_date = agmarknet.parse_arrival_date(row.get("price_date"))
            if arr_date is None:
                raise ValueError(f"Line {line_num} in {history_csv.name}: invalid price_date {row.get('price_date')!r}")

            modal_p = _parse_positive_float(row.get("modal_price"), "modal_price", line_num)
            raw_min = _parse_optional_positive_float(row.get("min_price"))
            raw_max = _parse_optional_positive_float(row.get("max_price"))
            if raw_min is None or raw_max is None:
                blank_minmax_filled += 1
            min_p = raw_min if raw_min is not None else modal_p
            max_p = raw_max if raw_max is not None else modal_p
            if min_p > max_p:
                min_p, max_p = max_p, min_p
                min_gt_max_swaps += 1

            district = agmarknet.normalize_district(row.get("district"), fallback="Bengaluru Urban")
            market_name = agmarknet.normalize_market_name(row.get("market"), fallback="Karnataka APMC")
            norm_variety = agmarknet.normalize_variety(canonical, row.get("variety")) or ""
            arrivals_val = _parse_optional_float(row.get("arrivals"))
            arrivals_tonnes = round(max(0.0, arrivals_val), 2) if arrivals_val is not None else 0.0

            raw_obs_counts[(canonical, market_name, norm_variety)] += 1
            dates_by_comm[canonical].append(arr_date)
            markets_by_comm[canonical].add(market_name)
            varieties_by_comm[canonical].add(norm_variety or "(Untagged / General)")
            districts_seen.add(district)

            key = (canonical, TARGET_STATE, market_name, arr_date, norm_variety)
            existing = deduped.get(key)
            if existing is None:
                deduped[key] = {
                    "commodity": canonical,
                    "variety": norm_variety,
                    "market_name": market_name,
                    "district": district,
                    "state": TARGET_STATE,
                    "arrival_date": arr_date,
                    "year": arr_date.year,
                    "month": arr_date.month,
                    "modal_price_inr": round(modal_p, 1),
                    "min_price_inr": round(min_p, 1),
                    "max_price_inr": round(max_p, 1),
                    "arrivals_tonnes": arrivals_tonnes,
                    "_modal_sum": modal_p,
                    "_modal_cnt": 1,
                }
            else:
                merged_duplicates += 1
                existing["_modal_sum"] += modal_p
                existing["_modal_cnt"] += 1
                existing["modal_price_inr"] = round(existing["_modal_sum"] / existing["_modal_cnt"], 1)
                existing["min_price_inr"] = round(min(existing["min_price_inr"], min_p), 1)
                existing["max_price_inr"] = round(max(existing["max_price_inr"], max_p), 1)
                existing["arrivals_tonnes"] = round(existing["arrivals_tonnes"] + arrivals_tonnes, 2)

    if raw_rows_count == 0:
        raise ValueError(f"History CSV '{history_csv}' contains 0 data rows.")

    records = sorted(
        deduped.values(),
        key=lambda r: (r["commodity"], r["arrival_date"], r["market_name"], r["variety"]),
    )
    for rec in records:
        rec.pop("_modal_sum", None)
        rec.pop("_modal_cnt", None)

    comm_counts = Counter(r["commodity"] for r in records)
    date_ranges = {
        comm: {
            "min_date": min(ds).isoformat(),
            "max_date": max(ds).isoformat(),
        }
        for comm, ds in sorted(dates_by_comm.items())
    }
    all_dates = [d for ds in dates_by_comm.values() for d in ds]

    stats = {
        "file": str(history_csv),
        "columns": cols,
        "raw_rows": raw_rows_count,
        "deduped_rows": len(records),
        "merged_duplicates": merged_duplicates,
        "blank_minmax_filled": blank_minmax_filled,
        "min_gt_max_swaps": min_gt_max_swaps,
        "by_commodity": dict(sorted(comm_counts.items())),
        "date_ranges": date_ranges,
        "overall_date_range": {
            "min_date": min(all_dates).isoformat() if all_dates else None,
            "max_date": max(all_dates).isoformat() if all_dates else None,
        },
        "distinct_markets": {c: len(m) for c, m in sorted(markets_by_comm.items())},
        "distinct_varieties": {c: len(v) for c, v in sorted(varieties_by_comm.items())},
        "districts": sorted(districts_seen),
    }
    return records, dict(raw_obs_counts), stats


def load_and_validate_forecasts_csv(
    forecasts_csv: Path,
    obs_counts: Optional[Dict[Tuple[str, str, str], int]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Parse and validate kmv_forecasts_p10_p50_p90.csv, strictly enforcing p10 <= p50 <= p90.
    """
    if not forecasts_csv.exists():
        raise FileNotFoundError(f"Forecasts CSV not found: {forecasts_csv}")

    raw_rows_count = 0
    deduped: Dict[Tuple[str, str, str, int], Dict[str, Any]] = {}
    merged_duplicates = 0
    violations: List[str] = []
    rate_dates_by_comm: Dict[str, List[date]] = defaultdict(list)

    with forecasts_csv.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        cols = _validate_csv_columns(reader.fieldnames, FORECAST_REQUIRED_COLUMNS, forecasts_csv)

        for line_num, row in enumerate(reader, start=2):
            raw_rows_count += 1
            canonical = canonicalize_target_commodity(row.get("commodity"))

            try:
                horizon_days = int(str(row.get("horizon_days") or "").strip())
            except ValueError as exc:
                raise ValueError(f"Line {line_num} in {forecasts_csv.name}: invalid horizon_days {row.get('horizon_days')!r}") from exc
            if horizon_days not in VALID_HORIZONS:
                raise ValueError(f"Line {line_num} in {forecasts_csv.name}: unsupported horizon_days {horizon_days}")

            latest_rate_date = agmarknet.parse_arrival_date(row.get("latest_rate_date"))
            if latest_rate_date is None:
                raise ValueError(
                    f"Line {line_num} in {forecasts_csv.name}: invalid latest_rate_date {row.get('latest_rate_date')!r}"
                )

            anchor_price = _parse_positive_float(row.get("latest_modal_price"), "latest_modal_price", line_num)
            p10 = _parse_positive_float(row.get("p10"), "p10", line_num)
            p50 = _parse_positive_float(row.get("p50"), "p50", line_num)
            p90 = _parse_positive_float(row.get("p90"), "p90", line_num)
            if not (p10 <= p50 <= p90):
                violations.append(
                    f"line {line_num} ({canonical}/{row.get('market')}/{row.get('variety')} h={horizon_days}): "
                    f"p10={p10} p50={p50} p90={p90}"
                )

            mape_val = _parse_optional_float(row.get("mape"))
            cov_val = _parse_optional_float(row.get("interval_coverage"))
            model_type = str(row.get("model_type") or "ridge_seasonal").strip() or "ridge_seasonal"
            trained_at = _parse_naive_utc_datetime(row.get("trained_at"))

            market_name = agmarknet.normalize_market_name(row.get("market"), fallback="Karnataka APMC")
            raw_var = str(row.get("variety") or "").strip()
            norm_var = agmarknet.normalize_variety(canonical, raw_var) or ""
            obs_cnt = obs_counts.get((canonical, market_name, norm_var)) if obs_counts else None

            rate_dates_by_comm[canonical].append(latest_rate_date)

            key = (canonical, market_name, norm_var, horizon_days)
            exact_var_match = 1 if (norm_var and raw_var.lower() == norm_var.lower()) else 0
            priority = (exact_var_match, latest_rate_date, obs_cnt or 0)
            candidate = {
                "commodity": canonical,
                "state": TARGET_STATE,
                "market": market_name,
                "variety": norm_var,
                "horizon_days": horizon_days,
                "p10": round(p10, 2),
                "p50": round(p50, 2),
                "p90": round(p90, 2),
                "mape": round(mape_val, 2) if mape_val is not None else None,
                "interval_coverage": round(cov_val, 4) if cov_val is not None else None,
                "model_type": model_type,
                "observations_count": obs_cnt,
                "anchor_price": round(anchor_price, 2),
                "trained_at": trained_at,
                "_priority": priority,
            }
            prev = deduped.get(key)
            if prev is None:
                deduped[key] = candidate
            else:
                merged_duplicates += 1
                if priority > prev["_priority"]:
                    deduped[key] = candidate

    if raw_rows_count == 0:
        raise ValueError(f"Forecasts CSV '{forecasts_csv}' contains 0 data rows.")
    if violations:
        raise ValueError(
            f"Quantile monotonicity violation (p10 <= p50 <= p90 failed on {len(violations)} rows): "
            + "; ".join(violations[:5])
        )

    rows_out = sorted(
        deduped.values(),
        key=lambda r: (r["commodity"], r["market"], r["variety"], r["horizon_days"]),
    )
    for row in rows_out:
        row.pop("_priority", None)

    comm_counts = Counter(r["commodity"] for r in rows_out)
    model_counts = Counter(r["model_type"] for r in rows_out)
    horizon_counts = Counter(r["horizon_days"] for r in rows_out)
    latest_ranges = {
        comm: {"min_date": min(ds).isoformat(), "max_date": max(ds).isoformat()}
        for comm, ds in sorted(rate_dates_by_comm.items())
    }

    stats = {
        "file": str(forecasts_csv),
        "columns": cols,
        "raw_rows": raw_rows_count,
        "deduped_rows": len(rows_out),
        "merged_duplicates": merged_duplicates,
        "quantile_violations": 0,
        "by_commodity": dict(sorted(comm_counts.items())),
        "by_model_type": dict(sorted(model_counts.items())),
        "by_horizon": dict(sorted(horizon_counts.items())),
        "latest_rate_date_ranges": latest_ranges,
    }
    return rows_out, stats


def _purge_stale_model_cache_files(cache_dirs: Sequence[Path]) -> List[str]:
    """Delete stale local model cache files ONLY for Areca Nut and Paddy; preserve all others."""
    removed: List[str] = []
    for cache_dir in cache_dirs:
        if not cache_dir.exists() or not cache_dir.is_dir():
            continue
        for entry in sorted(cache_dir.iterdir()):
            if not entry.is_file():
                continue
            low_name = entry.name.lower()
            if any(tok in low_name for tok in CACHE_PURGE_TOKENS):
                entry.unlink()
                removed.append(str(entry))

    with agmarknet._FORECAST_CACHE_LOCK:
        agmarknet._FORECAST_CACHE["path"] = None
        agmarknet._FORECAST_CACHE["mtime"] = None
        agmarknet._FORECAST_CACHE["data"] = None

    return removed


def purge_target_crops(
    db: Session,
    cache_dirs: Optional[Sequence[Path]] = None,
) -> Dict[str, Any]:
    """
    Delete existing rows ONLY for Areca Nut and Paddy across all historical/summary price tables
    and commodity_price_forecasts, plus stale local model cache files for those two crops.
    Preserves all other commodities (e.g. Tomato, Onion, Black Pepper).
    """
    deleted_counts: Dict[str, int] = {}
    targets: Tuple[Tuple[str, Any, Any], ...] = (
        ("market_price_history", models.MarketPriceHistory, models.MarketPriceHistory.commodity),
        ("two_week_history", models.TwoWeekHistory, models.TwoWeekHistory.commodity_name),
        ("seasonal_historical_prices", models.SeasonalHistoricalPrice, models.SeasonalHistoricalPrice.commodity_name),
        ("mandi_prices", models.MandiPrice, models.MandiPrice.commodity_name),
        ("mandi_price_cache", models.MandiPriceCache, models.MandiPriceCache.commodity),
        ("commodity_price_forecasts", models.CommodityPriceForecast, models.CommodityPriceForecast.commodity),
    )

    for table_name, model_cls, col in targets:
        cnt = (
            db.query(model_cls)
            .filter(col.in_(PURGE_COMMODITY_NAMES))
            .delete(synchronize_session=False)
        )
        deleted_counts[table_name] = int(cnt or 0)

    db.commit()
    removed_cache_files = _purge_stale_model_cache_files(
        cache_dirs if cache_dirs is not None else DEFAULT_MODEL_CACHE_DIRS
    )
    return {
        "deleted_rows": deleted_counts,
        "removed_cache_files": removed_cache_files,
    }


def bulk_insert_history(
    db: Session,
    records: Sequence[Dict[str, Any]],
    batch_size: int = DEFAULT_BATCH_SIZE,
    now: Optional[datetime] = None,
) -> int:
    """Bulk-upsert clean history rows into market_price_history in batches of batch_size (default 1,000)."""
    if not records:
        return 0

    agmarknet.ensure_market_price_history_variety_column(db)
    dialect_name = db.bind.dialect.name if db.bind is not None else ""
    sync_ts = now or database.utc_now()
    eff_batch = max(1, int(batch_size))
    total_batches = (len(records) + eff_batch - 1) // eff_batch
    total_upserted = 0

    for batch_idx, start in enumerate(range(0, len(records), eff_batch), start=1):
        batch = records[start : start + eff_batch]
        payload_rows = [
            {
                "commodity": item["commodity"],
                "variety": item["variety"],
                "market_name": item["market_name"],
                "district": item["district"],
                "state": item["state"],
                "arrival_date": item["arrival_date"],
                "year": item["year"],
                "month": item["month"],
                "modal_price_inr": item["modal_price_inr"],
                "min_price_inr": item["min_price_inr"],
                "max_price_inr": item["max_price_inr"],
                "source": agmarknet.CSV_SOURCE_DB_VALUE,
                "recorded_at": sync_ts,
            }
            for item in batch
        ]

        try:
            if dialect_name in ("postgresql", "sqlite"):
                insert_fn = pg_insert if dialect_name == "postgresql" else sqlite_insert
                sql_chunk_size = 500 if dialect_name == "postgresql" else 70
                for i in range(0, len(payload_rows), sql_chunk_size):
                    chunk = payload_rows[i : i + sql_chunk_size]
                    stmt = insert_fn(models.MarketPriceHistory).values(chunk)
                    stmt = stmt.on_conflict_do_update(
                        index_elements=["commodity", "state", "market_name", "arrival_date", "variety"],
                        set_={
                            "district": stmt.excluded.district,
                            "year": stmt.excluded.year,
                            "month": stmt.excluded.month,
                            "modal_price_inr": stmt.excluded.modal_price_inr,
                            "min_price_inr": stmt.excluded.min_price_inr,
                            "max_price_inr": stmt.excluded.max_price_inr,
                            "source": stmt.excluded.source,
                            "recorded_at": stmt.excluded.recorded_at,
                        },
                    )
                    db.execute(stmt)
            else:
                for row_dict in payload_rows:
                    existing = (
                        db.query(models.MarketPriceHistory)
                        .filter(
                            models.MarketPriceHistory.commodity == row_dict["commodity"],
                            models.MarketPriceHistory.state == row_dict["state"],
                            models.MarketPriceHistory.market_name == row_dict["market_name"],
                            models.MarketPriceHistory.arrival_date == row_dict["arrival_date"],
                            models.MarketPriceHistory.variety == row_dict["variety"],
                        )
                        .first()
                    )
                    if existing is not None:
                        for field in (
                            "district",
                            "year",
                            "month",
                            "modal_price_inr",
                            "min_price_inr",
                            "max_price_inr",
                            "source",
                            "recorded_at",
                        ):
                            setattr(existing, field, row_dict[field])
                    else:
                        db.add(models.MarketPriceHistory(**row_dict))

            db.commit()
            total_upserted += len(payload_rows)
            _log(
                f"[History] Batch {batch_idx}/{total_batches}: committed {len(payload_rows):,} rows "
                f"({total_upserted:,}/{len(records):,})"
            )
        except Exception:
            db.rollback()
            raise

    return total_upserted


def _cluster_dominant_entries(entries: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Avoid cross-variety skew (e.g. Rashi vs Sippegotu) in ticker/daily summary snapshots."""
    if len(entries) < 2:
        return list(entries)
    distinct_vars = {e.get("variety") for e in entries if e.get("variety")}
    if len(distinct_vars) < 2:
        return list(entries)
    modals = [float(e["modal_price_inr"]) for e in entries if float(e["modal_price_inr"]) > 0]
    if not modals:
        return list(entries)
    med = float(statistics.median(modals))
    if med <= 0:
        return list(entries)
    clustered = [e for e in entries if (0.6 * med) <= float(e["modal_price_inr"]) <= (1.6 * med)]
    return clustered or list(entries)


def refresh_market_summaries(
    db: Session,
    records: Sequence[Dict[str, Any]],
    now: Optional[datetime] = None,
) -> Dict[str, int]:
    """
    Refresh two_week_history, seasonal_historical_prices, mandi_prices, mandi_price_cache,
    and commodities ticker rows ONLY for Areca Nut and Paddy (Fine) from imported December 2026 data.
    """
    if not records:
        return {}

    sync_ts = now or database.utc_now()
    by_comm: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for rec in records:
        by_comm[rec["commodity"]].append(rec)

    target_comms = sorted(by_comm.keys())
    dialect_name = db.bind.dialect.name if db.bind is not None else ""
    catalog_by_name = {item["name"]: item for item in PAN_INDIA_COMMODITIES}

    # Replace only Areca Nut & Paddy rows in summary tables
    db.query(models.TwoWeekHistory).filter(models.TwoWeekHistory.commodity_name.in_(PURGE_COMMODITY_NAMES)).delete(
        synchronize_session=False
    )
    db.query(models.SeasonalHistoricalPrice).filter(
        models.SeasonalHistoricalPrice.commodity_name.in_(PURGE_COMMODITY_NAMES)
    ).delete(synchronize_session=False)
    db.query(models.MandiPrice).filter(models.MandiPrice.commodity_name.in_(PURGE_COMMODITY_NAMES)).delete(
        synchronize_session=False
    )
    db.query(models.MandiPriceCache).filter(models.MandiPriceCache.commodity.in_(PURGE_COMMODITY_NAMES)).delete(
        synchronize_session=False
    )

    two_week_rows: List[Dict[str, Any]] = []
    seasonal_rows: List[Dict[str, Any]] = []
    mandi_rows: List[Dict[str, Any]] = []
    cache_rows: List[Dict[str, Any]] = []
    updated_tickers = 0

    for comm in target_comms:
        c_records = by_comm[comm]
        by_date: Dict[date, List[Dict[str, Any]]] = defaultdict(list)
        by_ym: Dict[Tuple[int, int], List[Dict[str, Any]]] = defaultdict(list)
        by_market_latest: Dict[str, Tuple[date, List[Dict[str, Any]]]] = {}

        for rec in c_records:
            d = rec["arrival_date"]
            by_date[d].append(rec)
            by_ym[(d.year, d.month)].append(rec)
            mkt = rec["market_name"]
            prev_pair = by_market_latest.get(mkt)
            if prev_pair is None or d > prev_pair[0]:
                by_market_latest[mkt] = (d, [rec])
            elif d == prev_pair[0]:
                prev_pair[1].append(rec)

        sorted_dates = sorted(by_date.keys())
        daily_series: List[Dict[str, Any]] = []
        for d in sorted_dates[-14:]:
            clustered = _cluster_dominant_entries(by_date[d])
            daily_series.append({
                "date": d,
                "min_price": round(min(r["min_price_inr"] for r in clustered), 1),
                "max_price": round(max(r["max_price_inr"] for r in clustered), 1),
                "modal_price": round(sum(r["modal_price_inr"] for r in clustered) / len(clustered), 1),
            })

        for offset, pt in enumerate(reversed(daily_series)):
            two_week_rows.append({
                "state": TARGET_STATE,
                "commodity_name": comm,
                "day_offset": offset,
                "date_str": pt["date"].isoformat(),
                "min_price": pt["min_price"],
                "max_price": pt["max_price"],
                "modal_price": pt["modal_price"],
            })

        # Monthly seasonal averages (2021-2026)
        month_buckets: Dict[int, List[float]] = defaultdict(list)
        ym_avgs: Dict[Tuple[int, int], float] = {}
        for (yr, mo), m_recs in sorted(by_ym.items()):
            avg_p = round(sum(r["modal_price_inr"] for r in m_recs) / len(m_recs), 1)
            ym_avgs[(yr, mo)] = avg_p
            month_buckets[mo].append(avg_p)

        overall_month_avg = {mo: sum(vals) / len(vals) for mo, vals in month_buckets.items() if vals}
        ranked_desc = sorted(overall_month_avg.keys(), key=lambda m: overall_month_avg[m], reverse=True)
        ranked_asc = sorted(overall_month_avg.keys(), key=lambda m: overall_month_avg[m])
        peak_mos = set(ranked_desc[:3])
        drop_mos = set(ranked_asc[:3])

        for (yr, mo), avg_p in sorted(ym_avgs.items()):
            m_name = agmarknet.MONTH_NAMES[mo - 1]
            is_peak = mo in peak_mos
            is_drop = mo in drop_mos and not is_peak
            seasonal_rows.append({
                "state": TARGET_STATE,
                "commodity_name": comm,
                "year": yr,
                "month": mo,
                "month_name": m_name,
                "avg_price": avg_p,
                "is_peak": is_peak,
                "is_drop": is_drop,
                "season_note": (
                    "Seasonal peak auction window"
                    if is_peak
                    else ("Seasonal off-peak / heavy arrivals" if is_drop else "Regular trading month")
                ),
            })

        # Latest per-mandi snapshot -> mandi_prices
        for mkt, (latest_d, m_recs) in sorted(by_market_latest.items()):
            clustered_m = _cluster_dominant_entries(m_recs)
            rep = max(clustered_m, key=lambda r: r["modal_price_inr"])
            total_arr = round(sum(float(r.get("arrivals_tonnes") or 0.0) for r in m_recs), 2)
            mandi_rows.append({
                "commodity_name": comm,
                "market_name": mkt,
                "district": rep["district"],
                "state": TARGET_STATE,
                "min_price": round(min(r["min_price_inr"] for r in clustered_m), 1),
                "max_price": round(max(r["max_price_inr"] for r in clustered_m), 1),
                "modal_price": round(sum(r["modal_price_inr"] for r in clustered_m) / len(clustered_m), 1),
                "arrivals_tonnes": total_arr,
                "recorded_date": latest_d.isoformat(),
            })

        # Latest state-wide snapshot -> commodities & mandi_price_cache
        latest_pt = daily_series[-1]
        prev_pt = daily_series[-2] if len(daily_series) >= 2 else latest_pt
        latest_d_all = sorted_dates[-1]
        latest_all_recs = _cluster_dominant_entries(by_date[latest_d_all])
        top_rep = max(latest_all_recs, key=lambda r: r["modal_price_inr"])

        cat_entry = catalog_by_name.get(comm) or {}
        norm_cat = normalize_category(cat_entry.get("category"), comm)
        unit_val = cat_entry.get("unit", "quintal")
        by_prods = cat_entry.get("by_products", [])

        cid = 10000 + (abs(hash(f"{TARGET_STATE}_{comm}")) % 90000)
        cache_rows.append({
            "state": TARGET_STATE,
            "commodity": comm,
            "commodity_id": cid,
            "category": norm_cat,
            "unit": unit_val,
            "district": top_rep["district"],
            "market": top_rep["market_name"],
            "min_price": latest_pt["min_price"],
            "max_price": latest_pt["max_price"],
            "modal_price": latest_pt["modal_price"],
            "previous_price": prev_pt["modal_price"],
            "by_products": by_prods,
            "source": "data_gov",
            "cached_at": sync_ts,
        })

        # Update master Commodity ticker row if present (or migrate legacy alias, or insert if cataloged)
        purge_set = PURGE_ARECA_NAMES if comm == agmarknet.ARECA_NUT_COMMODITY_NAME else PURGE_PADDY_NAMES
        comm_rows = db.query(models.Commodity).filter(models.Commodity.name.in_(purge_set)).all()
        canon_row = next((r for r in comm_rows if r.name == comm), None)
        if canon_row is None and comm_rows:
            canon_row = comm_rows[0]
            canon_row.name = comm
        for extra in comm_rows:
            if extra is not canon_row:
                db.delete(extra)

        if canon_row is not None:
            canon_row.previous_price = prev_pt["modal_price"]
            canon_row.current_price = latest_pt["modal_price"]
            canon_row.min_price = latest_pt["min_price"]
            canon_row.max_price = latest_pt["max_price"]
            canon_row.market = top_rep["market_name"]
            canon_row.state = TARGET_STATE
            canon_row.updated_at = sync_ts
            updated_tickers += 1
        elif cat_entry:
            db.add(
                models.Commodity(
                    name=comm,
                    name_kannada=cat_entry.get("name_kannada"),
                    name_hindi=cat_entry.get("name_hindi"),
                    category=norm_cat,
                    unit=unit_val,
                    current_price=latest_pt["modal_price"],
                    previous_price=prev_pt["modal_price"],
                    min_price=latest_pt["min_price"],
                    max_price=latest_pt["max_price"],
                    market=top_rep["market_name"],
                    state=TARGET_STATE,
                    by_products=by_prods,
                    updated_at=sync_ts,
                )
            )
            updated_tickers += 1

    agmarknet._bulk_insert_dicts(db, models.TwoWeekHistory, two_week_rows, dialect_name=dialect_name, sqlite_chunk_size=100)
    agmarknet._bulk_insert_dicts(
        db, models.SeasonalHistoricalPrice, seasonal_rows, dialect_name=dialect_name, sqlite_chunk_size=90
    )
    agmarknet._bulk_insert_dicts(db, models.MandiPrice, mandi_rows, dialect_name=dialect_name, sqlite_chunk_size=100)
    agmarknet._bulk_insert_dicts(db, models.MandiPriceCache, cache_rows, dialect_name=dialect_name, sqlite_chunk_size=65)
    db.commit()

    summary_counts = {
        "two_week_history": len(two_week_rows),
        "seasonal_historical_prices": len(seasonal_rows),
        "mandi_prices": len(mandi_rows),
        "mandi_price_cache": len(cache_rows),
        "commodities_updated": updated_tickers,
    }
    _log(
        "[Summaries] Refreshed Areca Nut & Paddy summaries: "
        f"two_week={summary_counts['two_week_history']}, "
        f"seasonal={summary_counts['seasonal_historical_prices']}, "
        f"mandis={summary_counts['mandi_prices']}, "
        f"cache={summary_counts['mandi_price_cache']}, "
        f"tickers={summary_counts['commodities_updated']}"
    )
    return summary_counts


def bulk_upsert_forecasts(
    db: Session,
    forecast_rows: Sequence[Dict[str, Any]],
    batch_size: int = DEFAULT_BATCH_SIZE,
    now: Optional[datetime] = None,
) -> int:
    """Bulk-upsert quantile forecasts into commodity_price_forecasts in batches."""
    if not forecast_rows:
        return 0

    bind = db.get_bind()
    if bind is not None:
        models.CommodityPriceForecast.__table__.create(bind=bind, checkfirst=True)

    dialect_name = bind.dialect.name if bind is not None else ""
    sync_ts = now or database.utc_now()
    eff_batch = max(1, int(batch_size))
    total_batches = (len(forecast_rows) + eff_batch - 1) // eff_batch
    total_upserted = 0

    for batch_idx, start in enumerate(range(0, len(forecast_rows), eff_batch), start=1):
        batch = forecast_rows[start : start + eff_batch]
        payload_rows = [
            {
                "commodity": row["commodity"],
                "state": row["state"],
                "market": row["market"],
                "variety": row["variety"],
                "horizon_days": row["horizon_days"],
                "p10": row["p10"],
                "p50": row["p50"],
                "p90": row["p90"],
                "mape": row["mape"],
                "interval_coverage": row["interval_coverage"],
                "model_type": row["model_type"],
                "observations_count": row["observations_count"],
                "anchor_price": row["anchor_price"],
                "trained_at": row["trained_at"],
                "updated_at": sync_ts,
            }
            for row in batch
        ]

        try:
            if dialect_name in ("postgresql", "sqlite"):
                insert_fn = pg_insert if dialect_name == "postgresql" else sqlite_insert
                sql_chunk_size = 500 if dialect_name == "postgresql" else 60
                for i in range(0, len(payload_rows), sql_chunk_size):
                    chunk = payload_rows[i : i + sql_chunk_size]
                    stmt = insert_fn(models.CommodityPriceForecast).values(chunk)
                    stmt = stmt.on_conflict_do_update(
                        index_elements=["commodity", "market", "variety", "horizon_days"],
                        set_={
                            "state": stmt.excluded.state,
                            "p10": stmt.excluded.p10,
                            "p50": stmt.excluded.p50,
                            "p90": stmt.excluded.p90,
                            "mape": stmt.excluded.mape,
                            "interval_coverage": stmt.excluded.interval_coverage,
                            "model_type": stmt.excluded.model_type,
                            "observations_count": stmt.excluded.observations_count,
                            "anchor_price": stmt.excluded.anchor_price,
                            "trained_at": stmt.excluded.trained_at,
                            "updated_at": stmt.excluded.updated_at,
                        },
                    )
                    db.execute(stmt)
            else:
                for row_dict in payload_rows:
                    existing = (
                        db.query(models.CommodityPriceForecast)
                        .filter(
                            models.CommodityPriceForecast.commodity == row_dict["commodity"],
                            models.CommodityPriceForecast.market == row_dict["market"],
                            models.CommodityPriceForecast.variety == row_dict["variety"],
                            models.CommodityPriceForecast.horizon_days == row_dict["horizon_days"],
                        )
                        .first()
                    )
                    if existing is not None:
                        for field in (
                            "state",
                            "p10",
                            "p50",
                            "p90",
                            "mape",
                            "interval_coverage",
                            "model_type",
                            "observations_count",
                            "anchor_price",
                            "trained_at",
                            "updated_at",
                        ):
                            setattr(existing, field, row_dict[field])
                    else:
                        db.add(models.CommodityPriceForecast(**row_dict))

            db.commit()
            total_upserted += len(payload_rows)
            _log(
                f"[Forecasts] Batch {batch_idx}/{total_batches}: upserted {len(payload_rows):,} rows "
                f"({total_upserted:,}/{len(forecast_rows):,})"
            )
        except Exception:
            db.rollback()
            raise

    return total_upserted


def verify_import_summary(db: Session) -> Dict[str, Any]:
    """Query DB post-import to verify counts, December 2026 dates, forecasts, and other commodities."""
    history_stats: Dict[str, Any] = {}
    for comm in TARGET_CANONICAL_COMMODITIES:
        cnt, min_d, max_d, max_rec = (
            db.query(
                func.count(models.MarketPriceHistory.id),
                func.min(models.MarketPriceHistory.arrival_date),
                func.max(models.MarketPriceHistory.arrival_date),
                func.max(models.MarketPriceHistory.recorded_at),
            )
            .filter(models.MarketPriceHistory.commodity == comm)
            .one()
        )
        history_stats[comm] = {
            "rows": int(cnt or 0),
            "min_date": min_d.isoformat() if min_d else None,
            "max_date": max_d.isoformat() if max_d else None,
            "last_synced_at": max_rec.isoformat() if max_rec else None,
        }

    forecast_stats: Dict[str, Any] = {}
    for comm in TARGET_CANONICAL_COMMODITIES:
        cnt, max_upd = (
            db.query(
                func.count(models.CommodityPriceForecast.id),
                func.max(models.CommodityPriceForecast.updated_at),
            )
            .filter(models.CommodityPriceForecast.commodity == comm)
            .one()
        )
        forecast_stats[comm] = {
            "rows": int(cnt or 0),
            "updated_at": max_upd.isoformat() if max_upd else None,
        }

    other_history_cnt = int(
        db.query(func.count(models.MarketPriceHistory.id))
        .filter(~models.MarketPriceHistory.commodity.in_(PURGE_COMMODITY_NAMES))
        .scalar()
        or 0
    )
    other_forecast_cnt = int(
        db.query(func.count(models.CommodityPriceForecast.id))
        .filter(~models.CommodityPriceForecast.commodity.in_(PURGE_COMMODITY_NAMES))
        .scalar()
        or 0
    )
    last_synced_candidates = [
        v["last_synced_at"] for v in history_stats.values() if v.get("last_synced_at")
    ]
    last_synced_at = max(last_synced_candidates) if last_synced_candidates else None

    return {
        "history": history_stats,
        "forecasts": forecast_stats,
        "other_commodities_history_rows": other_history_cnt,
        "other_commodities_forecast_rows": other_forecast_cnt,
        "last_synced_at": last_synced_at,
    }


def run_import(
    claude_dir: Path = DEFAULT_CLAUDE_DIR,
    history_csv: Optional[Path] = None,
    forecasts_csv: Optional[Path] = None,
    database_url: Optional[str] = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    dry_run: bool = False,
    purge: bool = False,
    cache_dirs: Optional[Sequence[Path]] = None,
) -> Dict[str, Any]:
    """Execute validation, optional purge, bulk history/summary import, and forecast upsert."""
    hist_path = Path(history_csv) if history_csv else Path(claude_dir) / HISTORY_CSV_NAME
    fc_path = Path(forecasts_csv) if forecasts_csv else Path(claude_dir) / FORECASTS_CSV_NAME

    _log(f"[KMV Importer] Validating history CSV: {hist_path}")
    history_records, obs_counts, history_validation = load_and_validate_history_csv(hist_path)
    _log(
        f"[KMV Importer] History valid: raw={history_validation['raw_rows']:,}, "
        f"deduped={history_validation['deduped_rows']:,}, "
        f"merged_dups={history_validation['merged_duplicates']:,}, "
        f"date_range={history_validation['overall_date_range']['min_date']} -> "
        f"{history_validation['overall_date_range']['max_date']}"
    )

    _log(f"[KMV Importer] Validating forecasts CSV: {fc_path}")
    forecast_records, forecast_validation = load_and_validate_forecasts_csv(fc_path, obs_counts=obs_counts)
    _log(
        f"[KMV Importer] Forecasts valid: raw={forecast_validation['raw_rows']:,}, "
        f"deduped={forecast_validation['deduped_rows']:,}, "
        f"quantile_violations={forecast_validation['quantile_violations']}, "
        f"models={forecast_validation['by_model_type']}"
    )

    if dry_run:
        _log("[KMV Importer] DRY RUN complete — no database writes or cache deletions performed.")
        return {
            "dry_run": True,
            "purge": bool(purge),
            "database_dialect": "dry_run",
            "history_validation": history_validation,
            "forecast_validation": forecast_validation,
            "purged": None,
            "history_inserted": 0,
            "forecasts_upserted": 0,
            "summaries": {},
            "verification": None,
        }

    raw_url = (database_url or os.getenv("DATABASE_URL") or "").strip()
    resolved_url = database.normalize_database_url(raw_url)
    engine = create_engine(resolved_url, **database.build_engine_kwargs(resolved_url))
    dialect_name = engine.dialect.name
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()
    now = database.utc_now()

    purge_result: Optional[Dict[str, Any]] = None
    try:
        _log(f"[KMV Importer] Connected to database (dialect={dialect_name})")
        if purge:
            _log("[KMV Importer] Purging existing Areca Nut & Paddy rows and stale model caches...")
            purge_result = purge_target_crops(db=db, cache_dirs=cache_dirs)
            _log(
                f"[KMV Importer] Purge complete: deleted_rows={purge_result['deleted_rows']}, "
                f"removed_cache_files={len(purge_result['removed_cache_files'])}"
            )

        history_inserted = bulk_insert_history(db=db, records=history_records, batch_size=batch_size, now=now)
        summaries = refresh_market_summaries(db=db, records=history_records, now=now)
        forecasts_upserted = bulk_upsert_forecasts(db=db, forecast_rows=forecast_records, batch_size=batch_size, now=now)
        verification = verify_import_summary(db=db)
    finally:
        db.close()
        engine.dispose()

    _log("=== Final Verification Summary ===")
    _log(f"  Database dialect             : {dialect_name}")
    _log(f"  last_synced_at               : {verification['last_synced_at']}")
    for comm in TARGET_CANONICAL_COMMODITIES:
        h = verification["history"][comm]
        f = verification["forecasts"][comm]
        _log(
            f"  {comm:14} -> history={h['rows']:,} ({h['min_date']} .. {h['max_date']}), "
            f"forecasts={f['rows']:,}"
        )
    _log(f"  Preserved other history rows : {verification['other_commodities_history_rows']:,}")
    _log(f"  Preserved other forecast rows: {verification['other_commodities_forecast_rows']:,}")

    return {
        "dry_run": False,
        "purge": bool(purge),
        "database_dialect": dialect_name,
        "history_validation": history_validation,
        "forecast_validation": forecast_validation,
        "purged": purge_result,
        "history_inserted": history_inserted,
        "forecasts_upserted": forecasts_upserted,
        "summaries": summaries,
        "verification": verification,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Load Claude AI's KMV Areca Nut & Paddy CSV outputs into PostgreSQL/SQLite."
    )
    parser.add_argument(
        "--claude-dir",
        default=str(DEFAULT_CLAUDE_DIR),
        help=f"Directory containing Claude output CSVs (default: {DEFAULT_CLAUDE_DIR})",
    )
    parser.add_argument("--history-csv", default="", help="Optional override path to kmv_clean_history.csv")
    parser.add_argument("--forecasts-csv", default="", help="Optional override path to kmv_forecasts_p10_p50_p90.csv")
    parser.add_argument("--database-url", default="", help="Override DATABASE_URL from backend/.env")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help=f"Rows per DB transaction batch (default: {DEFAULT_BATCH_SIZE})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate CSV columns, date ranges, row counts, and p10 <= p50 <= p90 without writing to DB",
    )
    parser.add_argument(
        "--purge",
        action="store_true",
        help="Delete existing rows ONLY for Areca Nut and Paddy across price/forecast tables and local crop caches",
    )
    args = parser.parse_args(argv)

    run_import(
        claude_dir=Path(args.claude_dir),
        history_csv=Path(args.history_csv) if args.history_csv else None,
        forecasts_csv=Path(args.forecasts_csv) if args.forecasts_csv else None,
        database_url=args.database_url or None,
        batch_size=args.batch_size,
        dry_run=args.dry_run,
        purge=args.purge,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
