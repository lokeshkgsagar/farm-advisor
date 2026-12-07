"""
Historical Karnataka APMC Agmarknet Backfill Script (2021-2026, 100% Real Data).

Fetches genuine multi-year daily mandi records from CEDA's official Agmarknet Data Portal API
(https://api.ceda.ashoka.edu.in/v1, documented at https://api.ceda.ashoka.edu.in/documentation/),
maps official Agmarknet commodity names to Farm Advisor catalog names via services.agmarknet,
filters clerical price outliers (>5x monthly median), aggregates daily records by
(commodity, state, year, month) into monthly average modal_price_inr, min_price_inr, and
max_price_inr, and relays/upserts them with source="ceda_agmarknet_historical" while
preserving any existing agmarknet_live rows.

Never generates synthetic or simulated prices.

Usage:
  py -3.12 backend/scripts/backfill_historical_agmarknet.py --dry-run
  py -3.12 backend/scripts/backfill_historical_agmarknet.py
  py -3.12 backend/scripts/backfill_historical_agmarknet.py --direct-db
  py -3.12 backend/scripts/backfill_historical_agmarknet.py --direct-db --skip-remote
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import re
import statistics
import sys
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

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

from commodity_catalog import find_catalog_entry  # noqa: E402
import config  # noqa: E402
from services import agmarknet  # noqa: E402

CEDA_BASE_URL = "https://api.ceda.ashoka.edu.in/v1"
CEDA_DOCS_URL = "https://api.ceda.ashoka.edu.in/documentation/"
DEFAULT_RENDER_INGEST_URL = "https://farm-advisor-1.onrender.com/api/markets/ingest-agmarknet"
DEFAULT_FROM_DATE = date(2021, 1, 1)
DEFAULT_TO_DATE = date(2026, 12, 6)
HISTORICAL_SOURCE = agmarknet.CEDA_HISTORICAL_SOURCE_DB_VALUE  # "ceda_agmarknet_historical"

CORE_AGMARKNET_COMMODITIES: Tuple[str, ...] = (
    "Arecanut",
    "Paddy(Dhan)(Common)",
    "Maize",
    "Tomato",
    "Onion",
    "Potato",
    "Banana",
    "Mango",
    "Ginger(Green)",
    "Pepper garbled",
    "Turmeric",
    "Coconut",
    "Pomegranate",
    "Grapes",
    "Papaya",
    "Cotton",
    "Groundnut",
)


def _normalize_token(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").strip().lower()).strip()


def _parse_positive_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        num = float(val)
        return num if num > 0 else None
    except (TypeError, ValueError):
        return None


def iter_date_chunks(
    from_date: date,
    to_date: date,
    chunk_years: int = 6,
) -> List[Tuple[date, date]]:
    """Split [from_date, to_date] into multi-year chunks (default 6y = single query within CEDA's 40 req/hr limit)."""
    if from_date > to_date:
        raise ValueError(f"from_date ({from_date}) must be <= to_date ({to_date})")
    step = max(1, int(chunk_years))
    chunks: List[Tuple[date, date]] = []
    yr = from_date.year
    while yr <= to_date.year:
        end_yr = min(to_date.year, yr + step - 1)
        c_start = from_date if yr == from_date.year else date(yr, 1, 1)
        c_end = to_date if end_yr == to_date.year else date(end_yr, 12, 31)
        if c_start <= c_end:
            chunks.append((c_start, c_end))
        yr = end_yr + 1
    return chunks


def iter_yearly_date_chunks(from_date: date, to_date: date) -> List[Tuple[date, date]]:
    """Backward-compatible helper returning 1-year date chunks."""
    return iter_date_chunks(from_date=from_date, to_date=to_date, chunk_years=1)


def _extract_ceda_data(payload: Any, fallback_key: str) -> List[Dict[str, Any]]:
    """Extract records from CEDA's verified `{"output": {"type": ..., "data": [...]}}` envelope."""
    if not isinstance(payload, dict):
        return []
    output = payload.get("output")
    if isinstance(output, dict) and isinstance(output.get("data"), list):
        return [row for row in output["data"] if isinstance(row, dict)]
    if isinstance(payload.get(fallback_key), list):
        return [row for row in payload[fallback_key] if isinstance(row, dict)]
    if isinstance(payload.get("data"), list):
        return [row for row in payload["data"] if isinstance(row, dict)]
    return []


def _get_commodity_id(item: Dict[str, Any]) -> Optional[int]:
    raw_id = item.get("commodity_id") if item.get("commodity_id") is not None else item.get("id")
    if raw_id is None:
        return None
    try:
        return int(raw_id)
    except (TypeError, ValueError):
        return None


def _get_commodity_name(item: Dict[str, Any]) -> str:
    return str(item.get("commodity_name") or item.get("name") or "").strip()


def match_ceda_commodity(
    target_name: str,
    ceda_commodities: Sequence[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """
    Match a target official Agmarknet commodity string to an item from
    GET /agmarknet/commodities (`{"commodity_id": int, "commodity_name": str}`).
    """
    target_low = (target_name or "").strip().lower()
    target_norm = _normalize_token(target_name)
    target_canon = agmarknet.resolve_canonical_commodity(target_name)

    def _normalized_result(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        cid = _get_commodity_id(item)
        cname = _get_commodity_name(item)
        if cid is None or not cname:
            return None
        return {**item, "commodity_id": cid, "commodity_name": cname, "id": cid, "name": cname}

    # 1. Exact case-insensitive match
    for item in ceda_commodities:
        cname = _get_commodity_name(item)
        if cname.lower() == target_low:
            return _normalized_result(item)

    # 2. Normalized alphanumeric match
    for item in ceda_commodities:
        cname = _get_commodity_name(item)
        if _normalize_token(cname) == target_norm:
            return _normalized_result(item)

    # 3. Prefix/word-boundary match avoiding mismatched qualifiers (e.g. Dry vs Green)
    target_head = target_norm.split()[0] if target_norm else ""
    for item in ceda_commodities:
        cname = _get_commodity_name(item)
        cnorm = _normalize_token(cname)
        if cnorm == target_head or cnorm.startswith(f"{target_head} "):
            if "dry" in cnorm and "green" in target_norm:
                continue
            if "tender" in cnorm and "tender" not in target_norm:
                continue
            return _normalized_result(item)

    # 4. Canonical Farm Advisor mapping match
    for item in ceda_commodities:
        cname = _get_commodity_name(item)
        if agmarknet.resolve_canonical_commodity(cname) == target_canon:
            if "dry" in cname.lower() and "green" in target_low:
                continue
            if "ungarbled" in cname.lower() and "garbled" in target_low and "ungarbled" not in target_low:
                continue
            return _normalized_result(item)

    return None


def match_ceda_state(
    state_name: str,
    geographies: Sequence[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """
    Locate state geography entry from CEDA GET /agmarknet/geographies.
    Supports both flat CEDA `output.data` rows (`census_state_id`, `census_state_name`,
    `census_district_id`, `census_district_name`) and nested `geographies` entries.
    """
    target_low = (state_name or "").strip().lower()
    target_norm = _normalize_token(state_name)

    def _collect_rows(exact: bool) -> List[Dict[str, Any]]:
        matched_rows: List[Dict[str, Any]] = []
        for geo in geographies:
            raw_name = str(geo.get("census_state_name") or geo.get("state_name") or "").strip()
            if not raw_name:
                continue
            if exact:
                if raw_name.lower() == target_low:
                    matched_rows.append(geo)
            else:
                gnorm = _normalize_token(raw_name)
                if gnorm == target_norm or (target_norm and target_norm in gnorm):
                    matched_rows.append(geo)
        return matched_rows

    rows = _collect_rows(exact=True) or _collect_rows(exact=False)
    if not rows:
        return None

    first = rows[0]
    raw_sid = first.get("census_state_id") if first.get("census_state_id") is not None else first.get("state_id")
    if raw_sid is None:
        return None
    sid = int(raw_sid)
    sname = str(first.get("census_state_name") or first.get("state_name") or state_name).strip()

    districts: List[Dict[str, Any]] = []
    seen_dids = set()
    for row in rows:
        if isinstance(row.get("districts"), list):
            for d in row["districts"]:
                did = d.get("census_district_id") if d.get("census_district_id") is not None else d.get("district_id")
                dname = str(d.get("census_district_name") or d.get("district_name") or "").strip()
                if did is not None and int(did) not in seen_dids:
                    seen_dids.add(int(did))
                    districts.append({"district_id": int(did), "district_name": dname})
        else:
            did = row.get("census_district_id") if row.get("census_district_id") is not None else row.get("district_id")
            dname = str(row.get("census_district_name") or row.get("district_name") or "").strip()
            if did is not None and int(did) not in seen_dids:
                seen_dids.add(int(did))
                districts.append({"district_id": int(did), "district_name": dname})

    return {
        "census_state_id": sid,
        "census_state_name": sname,
        "state_id": sid,
        "state_name": sname,
        "districts": districts,
    }


class CedaAgmarknetClient:
    """Thin HTTP client for CEDA's official Agmarknet Data Portal API v1."""

    def __init__(
        self,
        api_key: str,
        base_url: str = CEDA_BASE_URL,
        request_delay: float = 0.35,
        max_retries: int = 4,
        wait_on_rate_limit: bool = False,
    ) -> None:
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.request_delay = max(0.0, float(request_delay))
        self.max_retries = max(1, int(max_retries))
        self.wait_on_rate_limit = bool(wait_on_rate_limit)
        self.last_rate_limit: Dict[str, str] = {}
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "FarmAdvisor-AgmarknetBackfill/1.0",
        }
        timeout = httpx.Timeout(connect=10.0, read=45.0, write=15.0, pool=10.0)
        transport = agmarknet.build_ipv4_httpx_transport()
        client_kwargs: Dict[str, Any] = {"timeout": timeout, "headers": headers}
        if transport is not None:
            client_kwargs["transport"] = transport
        self._client = httpx.Client(**client_kwargs)

    def __enter__(self) -> "CedaAgmarknetClient":
        return self

    def __exit__(self, *args: Any) -> None:
        self._client.close()

    def _request_json(
        self,
        method: str,
        path: str,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries):
            try:
                if method == "GET":
                    resp = self._client.get(url)
                else:
                    resp = self._client.post(url, json=json_body or {})

                if resp.status_code == 401:
                    raise PermissionError(
                        f"CEDA API unauthorized (HTTP 401) at {path}. "
                        f"Verify CEDA_API_KEY (register via email OTP at {CEDA_DOCS_URL})."
                    )
                rl_remaining = resp.headers.get("ratelimit-remaining")
                rl_reset = resp.headers.get("ratelimit-reset") or resp.headers.get("retry-after")
                if rl_remaining is not None or rl_reset is not None:
                    self.last_rate_limit = {
                        "limit": resp.headers.get("ratelimit-limit", ""),
                        "remaining": rl_remaining or "",
                        "reset_seconds": rl_reset or "",
                    }
                if resp.status_code == 429:
                    retry_after = resp.headers.get("Retry-After") or resp.headers.get("ratelimit-reset")
                    wait_s = float(retry_after) if retry_after and retry_after.isdigit() else (1.5 * (2**attempt))
                    last_exc = RuntimeError(
                        f"HTTP 429 rate limit exceeded (policy={resp.headers.get('ratelimit-policy', 'unknown')}, "
                        f"retry_after={int(wait_s)}s)"
                    )
                    if wait_s > 65.0 and not self.wait_on_rate_limit:
                        raise RuntimeError(
                            f"CEDA API rate limit exhausted at {method} {path}: {last_exc}. "
                            f"Retry after ~{int(wait_s)}s (or pass --wait-on-rate-limit)."
                        )
                    time.sleep(wait_s if self.wait_on_rate_limit else min(wait_s, 30.0))
                    continue
                if resp.status_code in (500, 502, 503, 504):
                    last_exc = RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
                    time.sleep(min(1.5 * (2**attempt), 30.0))
                    continue

                resp.raise_for_status()
                payload = resp.json()
                if self.request_delay > 0:
                    time.sleep(self.request_delay)
                return payload if isinstance(payload, dict) else {}
            except PermissionError:
                raise
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = exc
                if attempt + 1 < self.max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                raise RuntimeError(f"CEDA API request failed for {method} {path}: {exc}") from exc

        raise RuntimeError(f"CEDA API exhausted retries for {method} {path}: {last_exc}")

    def list_commodities(self) -> List[Dict[str, Any]]:
        payload = self._request_json("GET", "/agmarknet/commodities")
        return _extract_ceda_data(payload, "commodities")

    def list_geographies(self) -> List[Dict[str, Any]]:
        payload = self._request_json("GET", "/agmarknet/geographies")
        return _extract_ceda_data(payload, "geographies")

    def fetch_prices(
        self,
        commodity_id: int,
        state_id: int,
        from_date: date,
        to_date: date,
        district_ids: Optional[List[int]] = None,
        market_ids: Optional[List[int]] = None,
    ) -> List[Dict[str, Any]]:
        body: Dict[str, Any] = {
            "commodity_id": int(commodity_id),
            "state_id": int(state_id),
            "from_date": from_date.isoformat(),
            "to_date": to_date.isoformat(),
        }
        if district_ids:
            body["district_id"] = [int(d) for d in district_ids]
        if market_ids:
            body["market_id"] = [int(m) for m in market_ids]

        payload = self._request_json("POST", "/agmarknet/prices", json_body=body)
        return _extract_ceda_data(payload, "data")

    def fetch_markets(
        self,
        commodity_id: int,
        state_id: int,
        district_id: int,
        indicator: str = "price",
    ) -> List[Dict[str, Any]]:
        body = {
            "commodity_id": int(commodity_id),
            "state_id": int(state_id),
            "district_id": int(district_id),
            "indicator": indicator,
        }
        payload = self._request_json("POST", "/agmarknet/markets", json_body=body)
        return _extract_ceda_data(payload, "data")


def fetch_data_gov_recent_records(
    api_key: str,
    state: str = "Karnataka",
    limit: int = 500,
) -> List[Dict[str, Any]]:
    """Fetch live daily per-mandi Karnataka APMC records from data.gov.in when DATA_GOV_API_KEY is set."""
    cleaned_key = (api_key or "").strip()
    if not cleaned_key:
        return []
    params = {
        "api-key": cleaned_key,
        "format": "json",
        "filters[state]": state,
        "limit": limit,
    }
    timeout = httpx.Timeout(connect=8.0, read=20.0, write=8.0, pool=8.0)
    transport = agmarknet.build_ipv4_httpx_transport()
    client_kwargs: Dict[str, Any] = {
        "timeout": timeout,
        "headers": agmarknet.AGMARKNET_REQUEST_HEADERS,
    }
    if transport is not None:
        client_kwargs["transport"] = transport
    try:
        with httpx.Client(**client_kwargs) as client:
            resp = client.get(agmarknet.DATA_GOV_URL, params=params)
            if resp.status_code != 200:
                return []
            payload = resp.json()
            if isinstance(payload, dict):
                return list(payload.get("records") or [])
    except Exception:
        return []
    return []


def aggregate_daily_records_to_monthly(
    raw_records: Iterable[Dict[str, Any]],
    commodity_label: str,
    state: str = "Karnataka",
    to_date: date = DEFAULT_TO_DATE,
    recent_cutoff_days: int = 60,
    district_id_to_name: Optional[Dict[int, str]] = None,
    market_id_to_name: Optional[Dict[int, str]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """
    Map official Agmarknet commodity name to Farm Advisor canonical name, filter clerical
    outliers (>5x median), preserve daily per-mandi rows within `recent_cutoff_days` of
    `to_date` (default 60 days so the last 30 days keep true daily & multi-APMC granularity),
    and aggregate older dates (>60 days old) by (commodity, state, year, month).

    Returns (combined_ingest_records, stats).
    """
    canonical = agmarknet.resolve_canonical_commodity(commodity_label)
    cat_entry = find_catalog_entry(canonical)
    if not cat_entry:
        return [], {
            "raw_count": 0,
            "valid_daily": 0,
            "outliers_dropped": 0,
            "recent_daily_output": 0,
            "months_output": 0,
        }

    canonical = cat_entry["name"]
    primary_market, primary_district, _ = agmarknet._primary_mandi_for(canonical, cat_entry)
    recent_cutoff = (to_date - timedelta(days=int(recent_cutoff_days))) if recent_cutoff_days > 0 else None

    older_buckets: Dict[Tuple[str, str, int, int], List[Dict[str, Any]]] = {}
    recent_rows: List[Dict[str, Any]] = []
    raw_count = 0
    valid_daily = 0

    for rec in raw_records:
        raw_count += 1
        if not isinstance(rec, dict):
            continue
        obs_date = agmarknet.parse_arrival_date(rec.get("date") or rec.get("arrival_date"))
        if obs_date is None and rec.get("year") and rec.get("month"):
            try:
                obs_date = date(int(rec["year"]), int(rec["month"]), 15)
            except (TypeError, ValueError):
                obs_date = None
        if obs_date is None:
            continue
        modal_p = _parse_positive_float(rec.get("modal_price"))
        if modal_p is None:
            continue
        min_p = _parse_positive_float(rec.get("min_price")) or modal_p
        max_p = _parse_positive_float(rec.get("max_price")) or modal_p
        if min_p > max_p:
            min_p, max_p = max_p, min_p

        rec_district = str(rec.get("district") or rec.get("district_name") or "").strip()
        if not rec_district and district_id_to_name and rec.get("census_district_id") is not None:
            rec_district = district_id_to_name.get(int(rec["census_district_id"]), "")
        rec_district = rec_district or primary_district

        rec_market = str(rec.get("market") or rec.get("market_name") or rec.get("apmc") or "").strip()
        if not rec_market and market_id_to_name and rec.get("market_id") is not None:
            rec_market = market_id_to_name.get(int(rec["market_id"]), "")
        if not rec_market:
            rec_market = f"{rec_district} APMC" if rec_district != primary_district else primary_market

        valid_daily += 1
        row_obj = {
            "date": obs_date,
            "market": rec_market,
            "district": rec_district,
            "modal": modal_p,
            "min": min_p,
            "max": max_p,
        }
        if recent_cutoff is not None and obs_date >= recent_cutoff:
            recent_rows.append(row_obj)
        else:
            key = (canonical, state, obs_date.year, obs_date.month)
            older_buckets.setdefault(key, []).append(row_obj)

    output_records: List[Dict[str, Any]] = []
    outliers_dropped = 0
    months_output = 0

    for (comm, st, yr, mo), rows in sorted(older_buckets.items()):
        modals = [r["modal"] for r in rows]
        med_modal = statistics.median(modals)
        upper_bound = 5.0 * med_modal
        if len(modals) >= 3:
            filtered = [r for r in rows if r["modal"] <= upper_bound]
            outliers_dropped += len(rows) - len(filtered)
        else:
            filtered = list(rows)

        if not filtered:
            continue

        avg_modal = round(sum(r["modal"] for r in filtered) / len(filtered), 1)
        valid_mins = [r["min"] for r in filtered if r["min"] <= upper_bound] or [avg_modal]
        valid_maxs = [r["max"] for r in filtered if r["max"] <= upper_bound] or [avg_modal]
        avg_min = round(sum(valid_mins) / len(valid_mins), 1)
        avg_max = round(sum(valid_maxs) / len(valid_maxs), 1)
        if avg_min > avg_max:
            avg_min, avg_max = avg_max, avg_min

        max_obs_date = max(r["date"] for r in filtered)
        if yr == to_date.year and mo == to_date.month:
            rep_date = min(date(yr, mo, 15), max_obs_date, to_date)
        else:
            rep_date = date(yr, mo, 15)

        months_output += 1
        output_records.append({
            "commodity": comm,
            "state": st,
            "market": primary_market,
            "district": primary_district,
            "arrival_date": rep_date.isoformat(),
            "min_price": avg_min,
            "max_price": avg_max,
            "modal_price": avg_modal,
            "daily_observations": len(filtered),
            "granularity": "monthly",
        })

    # Keep daily per-mandi rows for recent window (<= 60 days old) without collapsing to mid-month
    recent_daily_output = 0
    if recent_rows:
        r_modals = [r["modal"] for r in recent_rows]
        r_med = statistics.median(r_modals)
        r_upper = 5.0 * r_med
        if len(r_modals) >= 3:
            filtered_recent = [r for r in recent_rows if r["modal"] <= r_upper]
            outliers_dropped += len(recent_rows) - len(filtered_recent)
        else:
            filtered_recent = list(recent_rows)

        per_mandi_day: Dict[Tuple[str, date], Dict[str, Any]] = {}
        for r in filtered_recent:
            k = (r["market"], r["date"])
            prev = per_mandi_day.get(k)
            if prev is None:
                per_mandi_day[k] = {
                    "market": r["market"],
                    "district": r["district"],
                    "date": r["date"],
                    "min": r["min"],
                    "max": r["max"],
                    "modal_sum": r["modal"],
                    "count": 1,
                }
            else:
                prev["min"] = min(prev["min"], r["min"])
                prev["max"] = max(prev["max"], r["max"])
                prev["modal_sum"] += r["modal"]
                prev["count"] += 1

        for (_, obs_d), item in sorted(per_mandi_day.items(), key=lambda kv: (kv[0][1], kv[0][0])):
            recent_daily_output += 1
            output_records.append({
                "commodity": canonical,
                "state": state,
                "market": item["market"],
                "district": item["district"],
                "arrival_date": obs_d.isoformat(),
                "min_price": round(item["min"], 1),
                "max_price": round(item["max"], 1),
                "modal_price": round(item["modal_sum"] / item["count"], 1),
                "daily_observations": item["count"],
                "granularity": "daily",
            })

    stats = {
        "raw_count": raw_count,
        "valid_daily": valid_daily,
        "outliers_dropped": outliers_dropped,
        "recent_daily_output": recent_daily_output,
        "months_output": months_output,
    }
    return output_records, stats


def fetch_ceda_historical_monthly(
    client: CedaAgmarknetClient,
    commodities: Sequence[str] = CORE_AGMARKNET_COMMODITIES,
    state: str = "Karnataka",
    from_date: date = DEFAULT_FROM_DATE,
    to_date: date = DEFAULT_TO_DATE,
    by_district: bool = False,
    chunk_years: int = 6,
    recent_days: int = 30,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Fetch real 2021-2026 daily Agmarknet prices from CEDA.
    Preserves daily per-mandi rows for the recent window (<= 60 days from to_date, covering
    `recent_days`) and aggregates older historical dates (> 60 days old) into monthly averages.
    Defaults to 1 full-range request per commodity (chunk_years=6 -> ~19 requests total, within CEDA's 40/hr quota).
    """
    ceda_commodities = client.list_commodities()
    geographies = client.list_geographies()
    state_geo = match_ceda_state(state, geographies)
    if not state_geo:
        raise RuntimeError(f"State '{state}' not found in CEDA /agmarknet/geographies response.")

    state_id = int(state_geo["census_state_id"])
    districts = list(state_geo.get("districts") or [])
    district_ids = [int(d["district_id"]) for d in districts if d.get("district_id") is not None]
    district_id_to_name = {
        int(d["district_id"]): str(d["district_name"])
        for d in districts
        if d.get("district_id") is not None and d.get("district_name")
    }
    chunks = iter_date_chunks(from_date, to_date, chunk_years=chunk_years)
    recent_cutoff_days = 60 if recent_days > 0 else 0

    all_records: List[Dict[str, Any]] = []
    unmatched_commodities: List[str] = []
    per_commodity_stats: Dict[str, Dict[str, Any]] = {}

    for comm_name in commodities:
        matched = match_ceda_commodity(comm_name, ceda_commodities)
        if not matched:
            unmatched_commodities.append(comm_name)
            print(f"[WARN] Could not match commodity '{comm_name}' in CEDA /agmarknet/commodities", flush=True)
            continue

        ceda_id = int(matched["commodity_id"])
        ceda_label = str(matched["commodity_name"])
        raw_daily: List[Dict[str, Any]] = []

        for c_start, c_end in chunks:
            if by_district and district_ids:
                # Query districts in chunks of 10 so request payload stays compact
                for idx in range(0, len(district_ids), 10):
                    d_slice = district_ids[idx : idx + 10]
                    raw_daily.extend(
                        client.fetch_prices(
                            commodity_id=ceda_id,
                            state_id=state_id,
                            from_date=c_start,
                            to_date=c_end,
                            district_ids=d_slice,
                        )
                    )
            else:
                raw_daily.extend(
                    client.fetch_prices(
                        commodity_id=ceda_id,
                        state_id=state_id,
                        from_date=c_start,
                        to_date=c_end,
                    )
                )

        records_out, stats = aggregate_daily_records_to_monthly(
            raw_records=raw_daily,
            commodity_label=comm_name,
            state=state,
            to_date=to_date,
            recent_cutoff_days=recent_cutoff_days,
            district_id_to_name=district_id_to_name,
        )
        canonical = agmarknet.resolve_canonical_commodity(comm_name)
        per_commodity_stats[canonical] = {**stats, "ceda_id": ceda_id, "ceda_name": ceda_label}
        all_records.extend(records_out)
        print(
            f"  - {comm_name:22} (CEDA #{ceda_id} '{ceda_label}') -> {canonical:26} | "
            f"daily={stats['valid_daily']:5d} | outliers={stats['outliers_dropped']:3d} | "
            f"recent_daily={stats['recent_daily_output']:2d} | months={stats['months_output']:2d}",
            flush=True,
        )

    summary = {
        "state": state,
        "state_id": state_id,
        "from_date": from_date.isoformat(),
        "to_date": to_date.isoformat(),
        "recent_days": recent_days,
        "commodities_requested": len(commodities),
        "commodities_matched": len(per_commodity_stats),
        "unmatched_commodities": unmatched_commodities,
        "total_monthly_records": len(all_records),
        "recent_daily_records": sum(s["recent_daily_output"] for s in per_commodity_stats.values()),
        "older_monthly_records": sum(s["months_output"] for s in per_commodity_stats.values()),
        "per_commodity": per_commodity_stats,
    }
    return all_records, summary


def relay_records_to_backend(
    target_url: str,
    sync_key: str,
    records: List[Dict[str, Any]],
    state: str = "Karnataka",
    batch_size: int = 100,
) -> Dict[str, Any]:
    """POST monthly historical records in batches to /api/markets/ingest-agmarknet."""
    timeout = httpx.Timeout(connect=10.0, read=60.0, write=20.0, pool=10.0)
    headers = {
        "User-Agent": "FarmAdvisor-AgmarknetBackfill/1.0",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-Sync-Key": sync_key,
    }
    total_synced = 0
    commodities_updated = set()
    batches = [records[i : i + batch_size] for i in range(0, len(records), batch_size)]

    with httpx.Client(timeout=timeout, headers=headers) as client:
        for idx, batch in enumerate(batches, start=1):
            resp = client.post(
                target_url,
                json={
                    "state": state,
                    "source": HISTORICAL_SOURCE,
                    "upstream_source": "ceda_agmarknet",
                    "records": batch,
                },
            )
            resp.raise_for_status()
            res = resp.json()
            total_synced += int(res.get("synced_count") or 0)
            commodities_updated.update(res.get("commodities") or [])
            print(
                f"      Batch {idx}/{len(batches)} relayed: synced_count={res.get('synced_count')}, "
                f"commodities={len(res.get('commodities') or [])}"
            )

    return {
        "batches": len(batches),
        "synced_count": total_synced,
        "commodities_updated": len(commodities_updated),
        "commodities": sorted(commodities_updated),
    }


def upsert_records_direct_db(
    records: List[Dict[str, Any]],
    state: str = "Karnataka",
) -> Dict[str, Any]:
    """Upsert monthly historical records directly into configured DB (preserving existing agmarknet_live rows)."""
    import database  # noqa: E402

    db = database.SessionLocal()
    try:
        return agmarknet.ingest_agmarknet_records(
            db=db,
            records=records,
            state=state,
            key_configured=True,
            upstream_source="ceda_agmarknet",
            source=HISTORICAL_SOURCE,
            update_ticker=False,
        )
    finally:
        db.close()


def _parse_iso_date(raw: str) -> date:
    return datetime.strptime(raw.strip(), "%Y-%m-%d").date()


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Backfill genuine 2021-2026 Karnataka APMC monthly modal prices from CEDA Agmarknet API v1."
    )
    parser.add_argument("--state", default="Karnataka", help="Target state name (default: Karnataka)")
    parser.add_argument("--from-date", default=DEFAULT_FROM_DATE.isoformat(), help="Start date YYYY-MM-DD (default: 2021-01-01)")
    parser.add_argument("--to-date", default=DEFAULT_TO_DATE.isoformat(), help="End date YYYY-MM-DD (default: 2026-12-06)")
    parser.add_argument(
        "--commodities",
        nargs="+",
        default=list(CORE_AGMARKNET_COMMODITIES),
        help="Official Agmarknet commodity names to backfill",
    )
    parser.add_argument(
        "--ceda-api-key",
        default="",
        help="CEDA Data Portal Bearer API key (defaults to CEDA_API_KEY in backend/.env or environment)",
    )
    parser.add_argument(
        "--target-url",
        default=os.getenv("AGMARKNET_INGEST_URL", DEFAULT_RENDER_INGEST_URL),
        help=f"Backend ingest endpoint URL (default: {DEFAULT_RENDER_INGEST_URL})",
    )
    parser.add_argument(
        "--sync-key",
        default="",
        help="X-Sync-Key for backend ingest endpoint (defaults to ADMIN_SECRET_KEY or DATA_GOV_API_KEY)",
    )
    parser.add_argument("--direct-db", action="store_true", help="Upsert directly into DATABASE_URL from backend/.env")
    parser.add_argument("--skip-remote", action="store_true", help="Skip HTTP relay to Render (use with --direct-db)")
    parser.add_argument("--by-district", action="store_true", help="Query CEDA by district_id chunks instead of state aggregate")
    parser.add_argument("--recent-days", type=int, default=30, help="Recent day window to preserve at daily per-mandi granularity (default: 30)")
    parser.add_argument("--recent-only", action="store_true", help="Only fetch the --recent-days window (skips multi-year historical fetch)")
    parser.add_argument("--chunk-years", type=int, default=6, help="Years per CEDA /prices query (default: 6 to stay within 40 req/hr limit)")
    parser.add_argument("--wait-on-rate-limit", action="store_true", help="Sleep for CEDA Retry-After window when HTTP 429 occurs")
    parser.add_argument("--delay", type=float, default=0.35, help="Delay in seconds between CEDA requests (default: 0.35)")
    parser.add_argument("--batch-size", type=int, default=100, help="Records per remote POST batch (default: 100)")
    parser.add_argument("--save-json", default="", help="Optional file path to save aggregated monthly JSON records")
    parser.add_argument("--from-json", default="", help="Optional file path to load previously fetched aggregated monthly JSON")
    parser.add_argument("--dry-run", action="store_true", help="Fetch and aggregate real data without writing to DB or backend")
    args = parser.parse_args(argv)

    from_dt = _parse_iso_date(args.from_date)
    to_dt = _parse_iso_date(args.to_date)
    if args.recent_only and args.recent_days > 0:
        from_dt = max(from_dt, to_dt - timedelta(days=int(args.recent_days)))

    live_data_gov_records: List[Dict[str, Any]] = []
    if args.recent_days > 0 and not args.from_json:
        dg_key = (os.getenv("DATA_GOV_API_KEY") or getattr(config, "DATA_GOV_API_KEY", "") or "").strip()
        if dg_key:
            live_data_gov_records = fetch_data_gov_recent_records(api_key=dg_key, state=args.state, limit=500)
            if live_data_gov_records:
                print(f"[0/3] Fetched {len(live_data_gov_records)} live daily per-mandi records from data.gov.in.", flush=True)

    if args.from_json:
        cache_path = Path(args.from_json)
        monthly_records = json.loads(cache_path.read_text(encoding="utf-8"))
        print(f"[1/3] Loaded {len(monthly_records)} pre-fetched records from {cache_path}.")
    else:
        ceda_key = (args.ceda_api_key or os.getenv("CEDA_API_KEY") or getattr(config, "CEDA_API_KEY", "") or "").strip()
        if not ceda_key:
            print(
                "ERROR: CEDA_API_KEY is not set in backend/.env or environment (and --ceda-api-key was not passed).\n"
                f"Register via email OTP at {CEDA_DOCS_URL} to obtain your CEDA Data Portal API key.\n"
                "Refusing to generate synthetic prices — exiting.",
                file=sys.stderr,
            )
            return 1

        print(
            f"[1/3] Fetching genuine CEDA Agmarknet data ({from_dt} -> {to_dt}, recent_days={args.recent_days}) "
            f"for {len(args.commodities)} commodities in {args.state}...",
            flush=True,
        )
        with CedaAgmarknetClient(
            api_key=ceda_key,
            request_delay=args.delay,
            wait_on_rate_limit=args.wait_on_rate_limit,
        ) as client:
            monthly_records, summary = fetch_ceda_historical_monthly(
                client=client,
                commodities=args.commodities,
                state=args.state,
                from_date=from_dt,
                to_date=to_dt,
                by_district=args.by_district,
                chunk_years=args.chunk_years,
                recent_days=args.recent_days,
            )
        print(
            f"      Prepared {summary['total_monthly_records']} real records "
            f"(recent_daily={summary['recent_daily_records']}, older_monthly={summary['older_monthly_records']}) "
            f"across {summary['commodities_matched']}/{summary['commodities_requested']} commodities."
        )

    if args.save_json and monthly_records:
        out_path = Path(args.save_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(monthly_records, indent=2), encoding="utf-8")
        print(f"      Saved aggregated JSON to {out_path}")

    if not monthly_records:
        print("No real historical records returned by CEDA; nothing to ingest.")
        return 0

    if args.dry_run:
        if monthly_records:
            print(f"[DRY RUN] Sample CEDA record: {json.dumps(monthly_records[0])}")
        if live_data_gov_records:
            print(f"[DRY RUN] Sample data.gov.in live record: {json.dumps(live_data_gov_records[0])}")
        print(
            f"[DRY RUN] Ready for upsert: ceda_records={len(monthly_records)}, "
            f"data_gov_live_records={len(live_data_gov_records)}"
        )
        return 0

    if args.direct_db:
        if monthly_records:
            print(f"[2/3] Upserting {len(monthly_records)} CEDA historical/recent records directly into configured database...")
            db_res = upsert_records_direct_db(records=monthly_records, state=args.state)
            print(
                f"      Direct DB upsert OK: source={db_res.get('source')}, "
                f"synced_count={db_res.get('synced_count')}, "
                f"commodities_updated={db_res.get('commodities_updated')}"
            )
        if live_data_gov_records:
            import database  # noqa: E402

            db = database.SessionLocal()
            try:
                live_res = agmarknet.ingest_agmarknet_records(
                    db=db,
                    records=live_data_gov_records,
                    state=args.state,
                    key_configured=True,
                    upstream_source="data.gov.in",
                    source=agmarknet.LIVE_SOURCE_DB_VALUE,
                )
                print(
                    f"      Direct DB live data.gov.in upsert OK: synced_count={live_res.get('synced_count')}, "
                    f"commodities_updated={live_res.get('commodities_updated')}"
                )
            finally:
                db.close()

    if not args.skip_remote:
        sync_key = (
            args.sync_key
            or os.getenv("ADMIN_SECRET_KEY")
            or getattr(config, "ADMIN_SECRET_KEY", "")
            or os.getenv("DATA_GOV_API_KEY")
            or getattr(config, "DATA_GOV_API_KEY", "")
            or ""
        ).strip()
        if not sync_key:
            print(
                "ERROR: No X-Sync-Key available (set ADMIN_SECRET_KEY or DATA_GOV_API_KEY, or pass --sync-key).",
                file=sys.stderr,
            )
            return 1

        if monthly_records:
            print(f"[3/3] Relaying {len(monthly_records)} CEDA records to {args.target_url}...")
            remote_res = relay_records_to_backend(
                target_url=args.target_url,
                sync_key=sync_key,
                records=monthly_records,
                state=args.state,
                batch_size=args.batch_size,
            )
            print(
                f"      Remote relay OK: batches={remote_res['batches']}, "
                f"synced_count={remote_res['synced_count']}, "
                f"commodities_updated={remote_res['commodities_updated']}"
            )
        if live_data_gov_records:
            timeout = httpx.Timeout(connect=10.0, read=60.0, write=20.0, pool=10.0)
            headers = {
                "User-Agent": "FarmAdvisor-AgmarknetBackfill/1.0",
                "Accept": "application/json",
                "Content-Type": "application/json",
                "X-Sync-Key": sync_key,
            }
            with httpx.Client(timeout=timeout, headers=headers) as client:
                r_live = client.post(
                    args.target_url,
                    json={
                        "state": args.state,
                        "source": agmarknet.LIVE_SOURCE_DB_VALUE,
                        "upstream_source": "data.gov.in",
                        "records": live_data_gov_records,
                    },
                )
                r_live.raise_for_status()
                live_remote_res = r_live.json()
                print(
                    f"      Remote live data.gov.in relay OK: synced_count={live_remote_res.get('synced_count')}, "
                    f"commodities_updated={live_remote_res.get('commodities_updated')}"
                )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
