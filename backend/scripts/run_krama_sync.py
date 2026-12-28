import argparse
import asyncio
import json
import sys
from datetime import date
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import SessionLocal
from services.krama_sync_service import sync_krama_daily


async def main() -> None:
    parser = argparse.ArgumentParser(description="Daily Karnataka KRAMA -> Neon PostgreSQL sync")
    parser.add_argument("--date", help="Target date YYYY-MM-DD (defaults to today IST)")
    parser.add_argument("--commodity", help="Filter by DB commodity name (e.g. 'Areca Nut')")
    parser.add_argument("--max-varieties", type=int, default=None, help="Limit varieties for testing")
    parser.add_argument("--delay", type=float, default=0.25, help="Delay between requests in seconds")
    parser.add_argument("--concurrency", type=int, default=4, help="Max concurrent KRAMA requests")
    parser.add_argument("--direct", action="store_true", help="Fetch krama.karnataka.gov.in directly")
    parser.add_argument("--dry-run", action="store_true", help="Parse and preview without writing to DB")
    args = parser.parse_args()

    target_date = date.fromisoformat(args.date) if args.date else None
    summary = await sync_krama_daily(
        session_factory=SessionLocal,
        target_date=target_date,
        delay_sec=args.delay,
        concurrency=args.concurrency,
        max_varieties=args.max_varieties,
        commodity_filter=args.commodity,
        use_relay=not args.direct,
        dry_run=args.dry_run,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)
    if not summary["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
