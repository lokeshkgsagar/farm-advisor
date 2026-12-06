"""
One-command local Agmarknet sync relay script.

Reads DATA_GOV_API_KEY from backend/.env, fetches real daily Karnataka APMC records
directly from https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070
over your Indian ISP network, and relays them to Render's
POST /api/markets/ingest-agmarknet endpoint (and/or directly into the configured DB
when --direct-db is passed).

Usage:
  py -3.12 backend/scripts/sync_agmarknet_local.py
  py -3.12 backend/scripts/sync_agmarknet_local.py --direct-db
  py -3.12 backend/scripts/sync_agmarknet_local.py --target-url http://127.0.0.1:8000/api/markets/ingest-agmarknet
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
from typing import Any, Dict, List

import httpx

SCRIPT_PATH = Path(__file__).resolve()
BACKEND_DIR = SCRIPT_PATH.parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:
    from dotenv import load_dotenv
    load_dotenv(BACKEND_DIR / ".env")
except ImportError:
    pass

import config  # noqa: E402
from services import agmarknet  # noqa: E402

DEFAULT_RENDER_INGEST_URL = "https://farm-advisor-1.onrender.com/api/markets/ingest-agmarknet"


def fetch_data_gov_records(api_key: str, state: str = "Karnataka", limit: int = 500) -> List[Dict[str, Any]]:
    params = {
        "api-key": api_key,
        "format": "json",
        "limit": limit,
        "filters[state]": state,
    }
    timeout = httpx.Timeout(connect=10.0, read=25.0, write=10.0, pool=10.0)
    transport = agmarknet.build_ipv4_httpx_transport()
    kwargs: Dict[str, Any] = {
        "timeout": timeout,
        "headers": agmarknet.AGMARKNET_REQUEST_HEADERS,
    }
    if transport is not None:
        kwargs["transport"] = transport

    with httpx.Client(**kwargs) as client:
        resp = client.get(agmarknet.DATA_GOV_URL, params=params)
        resp.raise_for_status()
        payload = resp.json()

    if isinstance(payload, dict) and (payload.get("status") == "error" or payload.get("error")):
        raise RuntimeError(str(payload.get("message") or payload.get("error") or "data.gov.in error"))

    records = (payload.get("records") or []) if isinstance(payload, dict) else []
    return list(records)


def post_records_to_backend(
    target_url: str,
    sync_key: str,
    records: List[Dict[str, Any]],
    state: str = "Karnataka",
) -> Dict[str, Any]:
    timeout = httpx.Timeout(connect=10.0, read=30.0, write=15.0, pool=10.0)
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-Sync-Key": sync_key,
    }
    with httpx.Client(timeout=timeout, headers=headers) as client:
        resp = client.post(target_url, json={"state": state, "records": records})
        resp.raise_for_status()
        return resp.json()


def sync_direct_to_db(records: List[Dict[str, Any]], state: str = "Karnataka") -> Dict[str, Any]:
    import database  # noqa: E402

    db = database.SessionLocal()
    try:
        return agmarknet.ingest_agmarknet_records(
            db=db,
            records=records,
            state=state,
            key_configured=True,
            upstream_source="local_direct_db",
        )
    finally:
        db.close()


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch live Agmarknet records locally and relay to Farm Advisor.")
    parser.add_argument("--state", default="Karnataka", help="State filter for data.gov.in (default: Karnataka)")
    parser.add_argument("--limit", type=int, default=500, help="Max records to fetch (default: 500)")
    parser.add_argument(
        "--target-url",
        default=os.getenv("AGMARKNET_INGEST_URL", DEFAULT_RENDER_INGEST_URL),
        help=f"Backend ingest endpoint URL (default: {DEFAULT_RENDER_INGEST_URL})",
    )
    parser.add_argument("--direct-db", action="store_true", help="Also ingest directly into DATABASE_URL from backend/.env")
    parser.add_argument("--skip-remote", action="store_true", help="Skip HTTP relay (use with --direct-db)")
    parser.add_argument("--dry-run", action="store_true", help="Fetch from data.gov.in and print count without writing")
    args = parser.parse_args(argv)

    api_key = (os.getenv("DATA_GOV_API_KEY") or getattr(config, "DATA_GOV_API_KEY", "") or "").strip()
    if not api_key:
        print("ERROR: DATA_GOV_API_KEY is not set in backend/.env or environment.", file=sys.stderr)
        return 1

    sync_key = (os.getenv("ADMIN_SECRET_KEY") or getattr(config, "ADMIN_SECRET_KEY", "") or api_key).strip()

    print(f"[1/3] Fetching up to {args.limit} {args.state} records from data.gov.in...")
    records = fetch_data_gov_records(api_key=api_key, state=args.state, limit=args.limit)
    print(f"      Fetched {len(records)} raw records from data.gov.in.")

    if not records:
        print("No records returned by data.gov.in; exiting.")
        return 0

    if args.dry_run:
        sample = records[0]
        print(f"[DRY RUN] Sample record: {sample.get('commodity')} @ {sample.get('market')} ({sample.get('arrival_date')}) = {sample.get('modal_price')}")
        return 0

    if args.direct_db:
        print("[2/3] Ingesting records directly into configured database...")
        db_res = sync_direct_to_db(records=records, state=args.state)
        print(
            f"      Direct DB sync: synced_count={db_res.get('synced_count')}, "
            f"commodities_updated={db_res.get('commodities_updated')}"
        )

    if not args.skip_remote:
        print(f"[3/3] Relaying {len(records)} records to {args.target_url}...")
        remote_res = post_records_to_backend(
            target_url=args.target_url,
            sync_key=sync_key,
            records=records,
            state=args.state,
        )
        print(
            f"      Remote ingest OK: live={remote_res.get('live')}, "
            f"synced_count={remote_res.get('synced_count')}, "
            f"commodities_updated={remote_res.get('commodities_updated')}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
