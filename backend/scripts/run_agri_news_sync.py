import argparse
import asyncio
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import SessionLocal
from services.agri_news_service import (
    enrich_unenriched_articles_in_db,
    sync_agri_news_to_db,
    sync_central_agri_news_to_db,
)


async def main() -> None:
    parser = argparse.ArgumentParser(description="Daily Agri News RSS -> Neon PostgreSQL sync")
    parser.add_argument(
        "--state",
        default=None,
        help="Optional Indian state to sync alongside All India (omit to sync All India + core states)",
    )
    parser.add_argument(
        "--central-only",
        action="store_true",
        help="Sync only Central (All India) agricultural news",
    )
    parser.add_argument(
        "--enrich-only",
        action="store_true",
        help="Backfill Gemini farmer summaries and takeaways for un-enriched DB rows without fetching RSS feeds",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=250,
        help="Maximum un-enriched articles to backfill when --enrich-only is set (default: 250)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Fetch and simulate upsert/pruning without committing")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        if args.enrich_only:
            enriched = (
                0
                if args.dry_run
                else await enrich_unenriched_articles_in_db(
                    db=db,
                    limit=max(1, args.limit),
                    batch_size=10,
                )
            )
            summary = {
                "ok": True,
                "mode": "enrich_only",
                "limit": max(1, args.limit),
                "enriched": enriched,
                "dry_run": args.dry_run,
            }
            print(
                f"[AgriNewsEnrich] mode=enrich_only limit={summary['limit']} "
                f"enriched={summary['enriched']} dry_run={summary['dry_run']}",
                flush=True,
            )
            print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)
            return
        if args.central_only:
            summary = await sync_central_agri_news_to_db(db=db, dry_run=args.dry_run)
        else:
            target_state = args.state.strip() if args.state and args.state.strip() else None
            summary = await sync_agri_news_to_db(db=db, state=target_state, dry_run=args.dry_run)
    finally:
        db.close()

    print(
        f"[AgriNewsSync] state={summary['state']} fetched={summary['fetched']} "
        f"inserted={summary['inserted']} updated={summary['updated']} "
        f"pruned={summary['pruned']} topics={summary.get('topic_counts', {})} "
        f"dry_run={summary['dry_run']}",
        flush=True,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)
    if not summary.get("ok"):
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
