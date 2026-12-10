"""
Batch Flat CSV Importer for 13-District Karnataka Areca Nut (data.gov.in schema).

Reads all .csv files in backend/data/agmarknet_arecanut/ (or --path), parses DD/MM/YYYY
dates and flat data.gov.in columns (Arrival_Date, Commodity, District, Grade, Market,
Min_Price, Max_Price, Modal_Price, State, Variety), skips null / NR / <= 0 prices,
normalizes Commodity -> "Areca Nut (Chali)", normalizes Areca Nut Variety & legacy Karnataka
district spellings, deduplicates across all files by
(commodity, normalized_variety, market_name, arrival_date), and upserts into MarketPriceHistory
in fast batched transactions (default 1,000 rows per batch).

Usage:
  .\\backend\\.venv\\Scripts\\python.exe backend/scripts/import_agmarknet_arecanut_csvs.py
  .\\backend\\.venv\\Scripts\\python.exe backend/scripts/import_agmarknet_arecanut_csvs.py --dry-run
  .\\backend\\.venv\\Scripts\\python.exe backend/scripts/import_agmarknet_arecanut_csvs.py --path backend/data/agmarknet_arecanut --batch-size 1000
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import date, datetime
import os
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import create_engine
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

import database  # noqa: E402
import models  # noqa: E402
from services import agmarknet  # noqa: E402

DEFAULT_CSV_DIR = BACKEND_DIR / "data" / "agmarknet_arecanut"
DEFAULT_BATCH_SIZE = 1000

DISTRICT_ALIASES: Dict[str, str] = agmarknet.KARNATAKA_DISTRICT_ALIASES


def normalize_district(raw_district: Optional[str], fallback: str = "Bengaluru Urban") -> str:
    """Normalize legacy Karnataka district spellings to canonical district names."""
    return agmarknet.normalize_district(raw_district, fallback=fallback)


def _normalize_row_keys(row: Dict[str, Any]) -> Dict[str, str]:
    return {
        re.sub(r"\s+", " ", str(k).strip().lower()): (str(v).strip() if v is not None else "")
        for k, v in row.items()
        if k is not None
    }


def _pick_field(norm_row: Dict[str, str], *keys: str) -> str:
    for key in keys:
        val = norm_row.get(key)
        if val:
            return val
    return ""


def _parse_flat_ddmmyyyy(raw_date: Any) -> Optional[date]:
    s = str(raw_date or "").strip()
    if not s:
        return None
    try:
        return datetime.strptime(s, "%d/%m/%Y").date()
    except ValueError:
        return agmarknet.parse_arrival_date(s)


def _iter_csv_files(target: Path) -> List[Path]:
    if not target.exists():
        raise FileNotFoundError(f"CSV path does not exist: {target}")
    if target.is_file():
        return [target]
    files = sorted(p for p in target.glob("*.csv") if p.is_file())
    if not files:
        raise FileNotFoundError(f"No .csv files found in {target}")
    return files


def _read_csv_dict_rows(csv_path: Path) -> List[Dict[str, str]]:
    raw_bytes = csv_path.read_bytes()
    try:
        text_content = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        text_content = raw_bytes.decode("latin-1")
    reader = csv.DictReader(text_content.splitlines())
    return list(reader)


def load_and_deduplicate_csvs(
    target_path: Path = DEFAULT_CSV_DIR,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Read all flat data.gov.in CSVs in target_path, normalize commodity/variety/district,
    filter invalid/NR/<=0 prices, and deduplicate by
    (commodity, normalized_variety, market_name, arrival_date).
    """
    files = _iter_csv_files(Path(target_path))

    total_rows_read = 0
    duplicates_skipped = 0
    invalid_skipped = 0
    deduped: Dict[Tuple[str, str, str, str, date], Dict[str, Any]] = {}
    db_keys_seen: Dict[Tuple[str, str, str, date, str], Tuple[str, str, str, str, date]] = {}

    for csv_file in files:
        for raw_row in _read_csv_dict_rows(csv_file):
            total_rows_read += 1
            norm_row = _normalize_row_keys(raw_row)

            raw_comm = _pick_field(norm_row, "commodity", "commodity_name", "commodity name")
            if not raw_comm:
                invalid_skipped += 1
                continue
            canonical_comm = agmarknet.resolve_canonical_commodity(raw_comm)
            if not canonical_comm:
                invalid_skipped += 1
                continue

            arr_date = _parse_flat_ddmmyyyy(
                _pick_field(norm_row, "arrival_date", "arrival date", "date")
            )
            if arr_date is None:
                invalid_skipped += 1
                continue

            modal_p = agmarknet._parse_price(
                _pick_field(norm_row, "modal_price", "modal price", "modal price (rs./quintal)")
            )
            if modal_p is None:
                invalid_skipped += 1
                continue

            min_p = agmarknet._parse_price(
                _pick_field(norm_row, "min_price", "min price", "min price (rs./quintal)")
            ) or modal_p
            max_p = agmarknet._parse_price(
                _pick_field(norm_row, "max_price", "max price", "max price (rs./quintal)")
            ) or modal_p
            if min_p > max_p:
                min_p, max_p = max_p, min_p
            if not agmarknet.is_valid_commodity_price_bounds(
                canonical_comm,
                min_price=min_p,
                modal_price=modal_p,
                max_price=max_p,
            ):
                invalid_skipped += 1
                continue

            state = _pick_field(norm_row, "state", "state name") or "Karnataka"
            market_name = _pick_field(norm_row, "market", "market name", "apmc")
            if not market_name:
                invalid_skipped += 1
                continue

            district = normalize_district(_pick_field(norm_row, "district", "district name"))
            raw_variety = _pick_field(norm_row, "variety", "variety name")
            norm_variety = agmarknet.normalize_variety(canonical_comm, raw_variety)
            var_key = norm_variety or ""

            dedup_key = (district, market_name, canonical_comm, var_key, arr_date)
            db_key = (canonical_comm, state, market_name, arr_date, var_key)
            existing_key = dedup_key if dedup_key in deduped else db_keys_seen.get(db_key)
            candidate = {
                "commodity": canonical_comm,
                "variety": var_key,
                "market_name": market_name,
                "district": district,
                "state": state,
                "arrival_date": arr_date,
                "year": arr_date.year,
                "month": arr_date.month,
                "modal_price_inr": round(float(modal_p), 1),
                "min_price_inr": round(float(min_p), 1),
                "max_price_inr": round(float(max_p), 1),
            }
            if existing_key is not None:
                duplicates_skipped += 1
                prev = deduped[existing_key]
                # Keep latest non-null modal_price and preserve safe min/max bounds
                prev["min_price_inr"] = round(min(prev["min_price_inr"], candidate["min_price_inr"]), 1)
                prev["max_price_inr"] = round(max(prev["max_price_inr"], candidate["max_price_inr"]), 1)
                prev["modal_price_inr"] = candidate["modal_price_inr"]
                continue

            deduped[dedup_key] = candidate
            db_keys_seen[db_key] = dedup_key

    records = sorted(
        deduped.values(),
        key=lambda r: (r["arrival_date"], r["market_name"], r["variety"]),
    )

    markets = sorted({r["market_name"] for r in records})
    districts = sorted({r["district"] for r in records})
    dates = [r["arrival_date"] for r in records]
    variety_counts = dict(
        sorted(
            Counter(r["variety"] or "(Untagged / General)" for r in records).items(),
            key=lambda kv: (-kv[1], kv[0]),
        )
    )

    stats = {
        "files_processed": len(files),
        "total_rows_read": total_rows_read,
        "unique_rows": len(records),
        "duplicates_skipped": duplicates_skipped,
        "invalid_skipped": invalid_skipped,
        "distinct_markets": len(markets),
        "distinct_districts": len(districts),
        "districts": districts,
        "date_range": {
            "min_date": min(dates).isoformat() if dates else None,
            "max_date": max(dates).isoformat() if dates else None,
        },
        "variety_counts": variety_counts,
    }
    return records, stats


def upsert_arecanut_batches(
    db: Session,
    records: Sequence[Dict[str, Any]],
    batch_size: int = DEFAULT_BATCH_SIZE,
    source: str = agmarknet.CSV_SOURCE_DB_VALUE,
) -> int:
    """Upsert deduplicated records into MarketPriceHistory in fast batched transactions."""
    if not records:
        return 0
    if source not in agmarknet.REAL_SOURCES:
        raise ValueError(f"Unsupported source '{source}'; must be one of {agmarknet.REAL_SOURCES}")

    agmarknet.ensure_market_price_history_variety_column(db)
    dialect_name = db.bind.dialect.name if db.bind is not None else ""
    now = database.utc_now()
    tx_batch_size = max(1, int(batch_size))
    total_upserted = 0

    for start in range(0, len(records), tx_batch_size):
        tx_batch = records[start : start + tx_batch_size]
        payload_rows = [
            {
                "commodity": item["commodity"],
                "variety": item.get("variety") or "",
                "market_name": item["market_name"],
                "district": item["district"],
                "state": item["state"],
                "arrival_date": item["arrival_date"],
                "year": item["year"],
                "month": item["month"],
                "modal_price_inr": item["modal_price_inr"],
                "min_price_inr": item["min_price_inr"],
                "max_price_inr": item["max_price_inr"],
                "source": source,
                "recorded_at": now,
            }
            for item in tx_batch
        ]

        try:
            if dialect_name in ("postgresql", "sqlite"):
                insert_fn = pg_insert if dialect_name == "postgresql" else sqlite_insert
                sql_chunk_size = 500 if dialect_name == "postgresql" else 70
                for i in range(0, len(payload_rows), sql_chunk_size):
                    chunk = payload_rows[i : i + sql_chunk_size]
                    stmt = insert_fn(models.MarketPriceHistory).values(chunk)
                    conflict_kwargs: Dict[str, Any] = {
                        "index_elements": ["commodity", "state", "market_name", "arrival_date", "variety"],
                        "set_": {
                            "district": stmt.excluded.district,
                            "year": stmt.excluded.year,
                            "month": stmt.excluded.month,
                            "modal_price_inr": stmt.excluded.modal_price_inr,
                            "min_price_inr": stmt.excluded.min_price_inr,
                            "max_price_inr": stmt.excluded.max_price_inr,
                            "source": stmt.excluded.source,
                            "recorded_at": stmt.excluded.recorded_at,
                        },
                    }
                    if source != agmarknet.LIVE_SOURCE_DB_VALUE:
                        conflict_kwargs["where"] = (
                            models.MarketPriceHistory.source != agmarknet.LIVE_SOURCE_DB_VALUE
                        )
                    db.execute(stmt.on_conflict_do_update(**conflict_kwargs))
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
                        if (
                            existing.source == agmarknet.LIVE_SOURCE_DB_VALUE
                            and source != agmarknet.LIVE_SOURCE_DB_VALUE
                        ):
                            continue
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
        except Exception:
            db.rollback()
            raise

    return total_upserted


def import_arecanut_csv_directory(
    path: Path = DEFAULT_CSV_DIR,
    database_url: Optional[str] = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    dry_run: bool = False,
    source: str = agmarknet.CSV_SOURCE_DB_VALUE,
) -> Dict[str, Any]:
    """Parse, normalize, deduplicate, and batch-upsert Areca Nut CSVs into MarketPriceHistory."""
    records, stats = load_and_deduplicate_csvs(target_path=Path(path))
    imported_count = 0
    dialect_name = "dry_run"

    if not dry_run and records:
        raw_url = (database_url or os.getenv("DATABASE_URL") or "").strip()
        resolved_url = database.normalize_database_url(raw_url)
        engine = create_engine(resolved_url, **database.build_engine_kwargs(resolved_url))
        dialect_name = engine.dialect.name
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db = SessionLocal()
        try:
            imported_count = upsert_arecanut_batches(
                db=db,
                records=records,
                batch_size=batch_size,
                source=source,
            )
        finally:
            db.close()
            engine.dispose()

    return {
        **stats,
        "total_rows_imported": imported_count if not dry_run else 0,
        "batch_size": int(batch_size),
        "database_dialect": dialect_name,
        "dry_run": bool(dry_run),
        "source": source,
    }


upsert_market_batches = upsert_arecanut_batches
import_csv_directory = import_arecanut_csv_directory


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Batch import 13-district Karnataka Areca Nut CSVs into MarketPriceHistory."
    )
    parser.add_argument(
        "--path",
        default=str(DEFAULT_CSV_DIR),
        help=f"Directory of flat CSV files or single CSV file (default: {DEFAULT_CSV_DIR})",
    )
    parser.add_argument("--database-url", default="", help="Override DATABASE_URL from backend/.env")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help=f"Rows per DB transaction batch (default: {DEFAULT_BATCH_SIZE})",
    )
    parser.add_argument("--dry-run", action="store_true", help="Parse and print summary without DB writes")
    args = parser.parse_args(argv)

    summary = import_arecanut_csv_directory(
        path=Path(args.path),
        database_url=args.database_url or None,
        batch_size=args.batch_size,
        dry_run=args.dry_run,
    )

    dr = summary["date_range"]
    print(
        f"[Areca CSV Importer] files={summary['files_processed']} | "
        f"dialect={summary['database_dialect']} | dry_run={summary['dry_run']}"
    )
    print(
        f"  Total rows read    : {summary['total_rows_read']}\n"
        f"  Total rows imported: {summary['total_rows_imported']}\n"
        f"  Unique rows parsed : {summary['unique_rows']}\n"
        f"  Duplicates skipped : {summary['duplicates_skipped']}\n"
        f"  Invalid skipped    : {summary['invalid_skipped']}\n"
        f"  Distinct markets   : {summary['distinct_markets']}\n"
        f"  Distinct districts : {summary['distinct_districts']} ({', '.join(summary['districts'])})\n"
        f"  Date range         : {dr['min_date']} -> {dr['max_date']}"
    )
    print("  Row count per variety:")
    for var_name, cnt in summary["variety_counts"].items():
        print(f"    - {var_name:22}: {cnt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
