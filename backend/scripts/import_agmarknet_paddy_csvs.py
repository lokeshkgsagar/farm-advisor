"""
Batch Flat CSV Importer for Karnataka Paddy(Common) CSVs (data.gov.in schema).

Reads all .csv files in backend/data/paddy/ (or --path), normalizes Commodity -> "Paddy (Fine)"
(displayed as "Paddy" in the Markets UI), normalizes legacy Karnataka district spellings via
agmarknet.KARNATAKA_DISTRICT_ALIASES, deduplicates by (district, market, commodity, variety, arrival_date),
and upserts into MarketPriceHistory in fast batched transactions.

Usage:
  .\\backend\\.venv\\Scripts\\python.exe backend/scripts/import_agmarknet_paddy_csvs.py
  .\\backend\\.venv\\Scripts\\python.exe backend/scripts/import_agmarknet_paddy_csvs.py --dry-run
  .\\backend\\.venv\\Scripts\\python.exe backend/scripts/import_agmarknet_paddy_csvs.py --database-url sqlite:///backend/farm_advisor.db
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
from typing import List, Optional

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
from scripts import import_agmarknet_arecanut_csvs as csv_importer  # noqa: E402
from services import agmarknet  # noqa: E402

DEFAULT_PADDY_CSV_DIR = BACKEND_DIR / "data" / "paddy"


def purge_out_of_bounds_paddy_rows(database_url: Optional[str] = None) -> int:
    """Purge existing Paddy rows outside ₹1,200–₹4,800/q from the configured database."""
    raw_url = (database_url or os.getenv("DATABASE_URL") or "").strip()
    resolved_url = database.normalize_database_url(raw_url)
    engine = create_engine(resolved_url, **database.build_engine_kwargs(resolved_url))
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()
    try:
        return agmarknet.purge_invalid_paddy_price_rows(db)
    finally:
        db.close()
        engine.dispose()


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Batch import Karnataka Paddy CSVs into MarketPriceHistory."
    )
    parser.add_argument(
        "--path",
        default=str(DEFAULT_PADDY_CSV_DIR),
        help=f"Directory of flat CSV files or single CSV file (default: {DEFAULT_PADDY_CSV_DIR})",
    )
    parser.add_argument("--database-url", default="", help="Override DATABASE_URL from backend/.env")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=csv_importer.DEFAULT_BATCH_SIZE,
        help=f"Rows per DB transaction batch (default: {csv_importer.DEFAULT_BATCH_SIZE})",
    )
    parser.add_argument("--dry-run", action="store_true", help="Parse and print summary without DB writes")
    args = parser.parse_args(argv)

    purged_count = 0
    if not args.dry_run:
        purged_count = purge_out_of_bounds_paddy_rows(database_url=args.database_url or None)

    summary = csv_importer.import_csv_directory(
        path=Path(args.path),
        database_url=args.database_url or None,
        batch_size=args.batch_size,
        dry_run=args.dry_run,
    )

    dr = summary["date_range"]
    print(
        f"[Paddy CSV Importer] files={summary['files_processed']} | "
        f"dialect={summary['database_dialect']} | dry_run={summary['dry_run']}"
    )
    print(
        f"  Purged invalid DB  : {purged_count}\n"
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
        print(f"    - {var_name:28}: {cnt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
