"""
Agmarknet Live Sync & Official CSV Ingestion Service (100% Real Data).
- Fetches live daily Karnataka/Pan-India APMC prices from data.gov.in Agmarknet API in a single batch
  (filters[state]=Karnataka&limit=500) when DATA_GOV_API_KEY is configured.
- Maps official Agmarknet commodity strings (e.g. "Arecanut(Betelnut/Supari)", "Paddy(Dhan)(Common)")
  to Farm Advisor catalog names and stores each real mandi observation (commodity, market, district,
  arrival_date, min_price, max_price, modal_price, source="agmarknet_live") in MarketPriceHistory.
- Supports importing official multi-year CSV files downloaded from agmarknet.gov.in
  with source="agmarknet_official_csv".
- Never generates synthetic or formula-based price curves.
"""
from __future__ import annotations

from contextlib import contextmanager
import csv
import io
import json
import logging
import math
import os
from pathlib import Path
import re
import socket
import statistics
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

try:
    from zoneinfo import ZoneInfo

    IST_TZ = ZoneInfo("Asia/Kolkata")
except Exception:
    IST_TZ = timezone(timedelta(hours=5, minutes=30))

import httpx
from sqlalchemy import case, func, insert, or_, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

import config
import language_config
from location_service import KARNATAKA_DISTRICT_COORDS
from market_i18n import localize_storage_text, to_short_lang, translate_commodity_name, translate_unit
import models
from commodity_catalog import EXPANDED_ALIASES, find_catalog_entry, normalize_category
from database import utc_now

logger = logging.getLogger("agmarknet")

DATA_GOV_RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
_DEFAULT_DATA_GOV_BASE_URL = f"https://api.data.gov.in/resource/{DATA_GOV_RESOURCE_ID}"
DATA_GOV_BASE_URL = (
    os.getenv("DATA_GOV_BASE_URL", _DEFAULT_DATA_GOV_BASE_URL).strip()
    or _DEFAULT_DATA_GOV_BASE_URL
)
DATA_GOV_URL = DATA_GOV_BASE_URL
_INITIAL_DATA_GOV_BASE_URL = DATA_GOV_BASE_URL
ENAM_TRADE_DATA_URL = "https://enam.gov.in/web/Ajax_ctrl/trade_data_list"

NEON_FRESH_DAYS = 7
DATA_GOV_CIRCUIT_COOLDOWN_SECONDS = 30 * 60  # 30 minutes
_CIRCUIT_BREAKER_LOCK = threading.Lock()
_DATA_GOV_COOLDOWN_UNTIL_MONOTONIC: float = 0.0
_DATA_GOV_CIRCUIT_META: Dict[str, Any] = {
    "opened_at": None,
    "cooldown_until": None,
    "last_error": None,
}


def _get_data_gov_base_url() -> str:
    """Resolve data.gov.in base URL, honoring env overrides and test monkeypatches."""
    if DATA_GOV_BASE_URL != _INITIAL_DATA_GOV_BASE_URL:
        return (DATA_GOV_BASE_URL or _DEFAULT_DATA_GOV_BASE_URL).strip() or _DEFAULT_DATA_GOV_BASE_URL
    if DATA_GOV_URL != _INITIAL_DATA_GOV_BASE_URL:
        return (DATA_GOV_URL or _DEFAULT_DATA_GOV_BASE_URL).strip() or _DEFAULT_DATA_GOV_BASE_URL
    env_val = os.getenv("DATA_GOV_BASE_URL", "").strip()
    return env_val or DATA_GOV_BASE_URL or _DEFAULT_DATA_GOV_BASE_URL


def reset_data_gov_circuit_breaker() -> None:
    """Reset the in-memory api.data.gov.in circuit breaker state."""
    global _DATA_GOV_COOLDOWN_UNTIL_MONOTONIC
    with _CIRCUIT_BREAKER_LOCK:
        _DATA_GOV_COOLDOWN_UNTIL_MONOTONIC = 0.0
        _DATA_GOV_CIRCUIT_META["opened_at"] = None
        _DATA_GOV_CIRCUIT_META["cooldown_until"] = None
        _DATA_GOV_CIRCUIT_META["last_error"] = None


def is_data_gov_circuit_open() -> bool:
    """Return True when the 30-minute api.data.gov.in cooldown circuit breaker is active."""
    with _CIRCUIT_BREAKER_LOCK:
        return time.monotonic() < _DATA_GOV_COOLDOWN_UNTIL_MONOTONIC


def get_data_gov_circuit_status() -> Dict[str, Any]:
    """Return a snapshot of the api.data.gov.in circuit breaker state."""
    with _CIRCUIT_BREAKER_LOCK:
        now_mono = time.monotonic()
        remaining = max(0, int(_DATA_GOV_COOLDOWN_UNTIL_MONOTONIC - now_mono))
        is_open = now_mono < _DATA_GOV_COOLDOWN_UNTIL_MONOTONIC
        return {
            "open": is_open,
            "remaining_seconds": remaining if is_open else 0,
            "opened_at": _DATA_GOV_CIRCUIT_META.get("opened_at") if is_open else None,
            "cooldown_until": _DATA_GOV_CIRCUIT_META.get("cooldown_until") if is_open else None,
            "last_error": _DATA_GOV_CIRCUIT_META.get("last_error") if is_open else None,
        }


def activate_data_gov_circuit_breaker(
    reason: str = "",
    cooldown_seconds: Optional[int] = None,
) -> Dict[str, Any]:
    """Open the in-memory circuit breaker for 30 minutes after a data.gov.in network error."""
    global _DATA_GOV_COOLDOWN_UNTIL_MONOTONIC
    duration = max(
        1,
        int(cooldown_seconds if cooldown_seconds is not None else DATA_GOV_CIRCUIT_COOLDOWN_SECONDS),
    )
    now_dt = utc_now()
    cooldown_dt = now_dt + timedelta(seconds=duration)
    with _CIRCUIT_BREAKER_LOCK:
        now_mono = time.monotonic()
        was_open = now_mono < _DATA_GOV_COOLDOWN_UNTIL_MONOTONIC
        _DATA_GOV_COOLDOWN_UNTIL_MONOTONIC = now_mono + duration
        if not was_open:
            _DATA_GOV_CIRCUIT_META["opened_at"] = now_dt.isoformat()
        _DATA_GOV_CIRCUIT_META["cooldown_until"] = cooldown_dt.isoformat()
        _DATA_GOV_CIRCUIT_META["last_error"] = reason or "network error"
    if not was_open:
        logger.warning(
            "[Agmarknet CircuitBreaker] api.data.gov.in unreachable (%s); pausing auto-retries for %ds.",
            reason or "network error",
            duration,
        )
    return get_data_gov_circuit_status()

AGMARKNET_REQUEST_HEADERS: Dict[str, str] = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json",
}

_DNS_LOCK = threading.Lock()


def build_ipv4_httpx_transport() -> Optional[httpx.HTTPTransport]:
    """Return an httpx sync transport bound to 0.0.0.0 to force IPv4 routing (avoids IPv6 Errno 113 on Render)."""
    if hasattr(httpx, "HTTPTransport"):
        return httpx.HTTPTransport(local_address="0.0.0.0")
    return None


def build_ipv4_async_transport() -> Optional[httpx.AsyncHTTPTransport]:
    """Return an httpx async transport bound to 0.0.0.0 to force IPv4 routing."""
    if hasattr(httpx, "AsyncHTTPTransport"):
        return httpx.AsyncHTTPTransport(local_address="0.0.0.0")
    return None


@contextmanager
def _ipv4_only_socket_resolution() -> Iterator[None]:
    """Temporarily restrict socket.getaddrinfo to AF_INET (IPv4) so containers without IPv6 never fail with Errno 113."""
    with _DNS_LOCK:
        orig_getaddrinfo = socket.getaddrinfo

        def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
            target_family = socket.AF_INET if family in (0, socket.AF_UNSPEC) else family
            return orig_getaddrinfo(host, port, target_family, type, proto, flags)

        socket.getaddrinfo = _ipv4_getaddrinfo
        try:
            yield
        finally:
            socket.getaddrinfo = orig_getaddrinfo

LIVE_SOURCE_DB_VALUE = "agmarknet_live"
KRAMA_SOURCE_DB_VALUE = "krama_daily"
CSV_SOURCE_DB_VALUE = "agmarknet_official_csv"
CEDA_HISTORICAL_SOURCE_DB_VALUE = "ceda_agmarknet_historical"
LIVE_SOURCES: Tuple[str, ...] = (
    LIVE_SOURCE_DB_VALUE,
    KRAMA_SOURCE_DB_VALUE,
)
REAL_SOURCES: Tuple[str, ...] = (
    LIVE_SOURCE_DB_VALUE,
    KRAMA_SOURCE_DB_VALUE,
    CSV_SOURCE_DB_VALUE,
    CEDA_HISTORICAL_SOURCE_DB_VALUE,
)

LIVE_SOURCE_LABEL = "Live Agmarknet Synced"
KRAMA_SOURCE_LABEL = "Live KRAMA Karnataka APMC"
CSV_SOURCE_LABEL = "Agmarknet Official CSV"
CEDA_HISTORICAL_SOURCE_LABEL = "CEDA Agmarknet Historical"
NO_DATA_LABEL = "Awaiting Agmarknet Sync"
LIVE_SYNC_FRESH_HOURS = 6

MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

ARECA_NUT_COMMODITY_NAME = "Areca Nut"
ARECA_NUT_LEGACY_NAMES: Tuple[str, ...] = ("Areca Nut", "Areca Nut (Chali)")
PADDY_COMMODITY_NAME = "Paddy (Fine)"
PADDY_DB_NAMES: Tuple[str, ...] = (
    "Paddy (Fine)",
    "Paddy",
    "Paddy(Common)",
    "Paddy(Dhan)(Common)",
)
PADDY_MIN_PRICE_INR = 1200.0
PADDY_MAX_PRICE_INR = 4800.0
OUTLIER_MAX_RATIO = 3.5
OUTLIER_MIN_RATIO = 0.2
INVALID_VARIETY_TOKENS = {
    "all", "all varieties", "any", "none", "null", "nr", "na", "n/a", "-", "--",
    "api", "api/na", "unknown", "unspecified", "test", "general", "misc", "mixed",
    "other", "faq", "local", "desi",
}


def _slugify(text: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").strip().lower()).strip("-")


def format_ordinal(value: float | int) -> str:
    """Format an integer/float rank as a proper English ordinal (1st, 2nd, 3rd, 11th-13th, 92nd)."""
    n = int(round(float(value)))
    if 11 <= (n % 100) <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def get_ist_today() -> date:
    """Return the current calendar date in Asia/Kolkata (IST)."""
    return datetime.now(IST_TZ).date()


def compute_staleness_meta(
    latest_rate_date: Optional[date],
    today_ist: Optional[date] = None,
) -> Dict[str, Any]:
    """Compute data_age_days = (today_ist - latest_rate_date).days, is_stale (> 7 days), and warning string."""
    if latest_rate_date is None:
        return {
            "latest_rate_date": None,
            "data_age_days": None,
            "is_stale": False,
            "stale_warning": None,
        }
    ref_today = today_ist or get_ist_today()
    age_days = (ref_today - latest_rate_date).days
    is_stale = age_days > 7
    stale_warning = (
        f"Stale market data: latest recorded rate is from {latest_rate_date.strftime('%d %b %Y')} "
        f"({age_days} days old). Forecast horizons below are anchored to "
        f"{latest_rate_date.strftime('%d %b %Y')} and may not reflect current market conditions."
        if is_stale
        else None
    )
    return {
        "latest_rate_date": latest_rate_date.isoformat(),
        "data_age_days": age_days,
        "is_stale": is_stale,
        "stale_warning": stale_warning,
    }


def _classify_percentile_advisory(pct_rank: float) -> Tuple[str, str]:
    """
    Gate Hold vs. Sell advisory strictly by historical percentile:
    - >= 70: Favorable to Sell Now ('sell')
    - 40 <= p < 70: Neutral / Hold ('stagger_sell')
    - < 40: Wait / Unfavorable to Sell ('hold')
    """
    if pct_rank >= 70.0:
        return "sell", "Favorable to Sell Now"
    if pct_rank >= 40.0:
        return "stagger_sell", "Neutral / Hold"
    return "hold", "Wait / Unfavorable to Sell"


def clean_crop_display_name(name: Optional[str]) -> str:
    """Strip redundant parenthetical default variety suffixes for clean UI crop display."""
    cleaned = re.sub(r"\s*\([^)]*\)\s*", " ", str(name or "").strip())
    return re.sub(r"\s+", " ", cleaned).strip()


def _commodity_db_names(canonical: str) -> Tuple[str, ...]:
    """Return DB commodity names matching canonical (includes legacy Areca Nut (Chali) and Paddy aliases)."""
    if canonical == ARECA_NUT_COMMODITY_NAME:
        return ARECA_NUT_LEGACY_NAMES
    if canonical == PADDY_COMMODITY_NAME:
        return PADDY_DB_NAMES
    return (canonical,)


def is_valid_commodity_price_bounds(
    canonical: str,
    min_price: Optional[float] = None,
    modal_price: Optional[float] = None,
    max_price: Optional[float] = None,
) -> bool:
    """Enforce realistic per-quintal bounds for Paddy (₹1,200–₹4,800/q) and positive prices otherwise."""
    if modal_price is None or float(modal_price) <= 0:
        return False
    is_paddy = canonical in PADDY_DB_NAMES or "paddy" in str(canonical or "").lower()
    if not is_paddy:
        return True
    modal_val = float(modal_price)
    if modal_val < PADDY_MIN_PRICE_INR or modal_val > PADDY_MAX_PRICE_INR:
        return False
    if min_price is not None and float(min_price) < PADDY_MIN_PRICE_INR:
        return False
    if max_price is not None and float(max_price) > PADDY_MAX_PRICE_INR:
        return False
    return True


KARNATAKA_DISTRICT_ALIASES: Dict[str, str] = {
    "bangalore": "Bengaluru",
    "belgaum": "Belagavi",
    "bellary": "Ballari",
    "bijapur": "Vijayapura",
    "chamrajnagar": "Chamarajanagar",
    "chikmagalur": "Chikkamagaluru",
    "chickmagalur": "Chikkamagaluru",
    "gulbarga": "Kalaburagi",
    "kalburgi": "Kalaburagi",
    "hubli": "Dharwad",
    "hubballi": "Dharwad",
    "karwar(uttar kannad)": "Uttara Kannada",
    "madikeri(kodagu)": "Kodagu",
    "mangalore(dakshin kannad)": "Dakshina Kannada",
    "mysore": "Mysuru",
    "sagar": "Shivamogga",
    "sagara": "Shivamogga",
    "shimoga": "Shivamogga",
    "tumkur": "Tumakuru",
    "yadgiri": "Yadgir",
    "north kanara": "Uttara Kannada",
    "davangere": "Davanagere",
}

KARNATAKA_APMC_SPELLING_ALIASES: Dict[str, str] = {
    "sagara": "Sagar",
    "shimoga": "Shivamogga",
    "mysore": "Mysuru",
    "belgaum": "Belagavi",
    "gulbarga": "Kalaburagi",
    "kalburgi": "Kalaburagi",
    "hubli": "Hubballi",
    "bellary": "Ballari",
    "tumkur": "Tumakuru",
    "chickmagalur": "Chikkamagaluru",
    "chikmagalur": "Chikkamagaluru",
    "bangalore": "Bengaluru",
}


def normalize_market_name(raw_market: Optional[str], fallback: str = "Karnataka APMC") -> str:
    """Normalize Karnataka APMC market spelling aliases while preserving APMC/society suffixes."""
    cleaned = re.sub(r"\s+", " ", str(raw_market or "").strip())
    if not cleaned:
        return fallback
    # Replace whole-word alias tokens while preserving suffixes like 'APMC' or '/ APSCOS'
    def _repl(match: re.Match) -> str:
        tok = match.group(0)
        return KARNATAKA_APMC_SPELLING_ALIASES.get(tok.lower(), tok)

    normalized = re.sub(r"[A-Za-z]+", _repl, cleaned)
    return re.sub(r"\s+", " ", normalized).strip()


def normalize_district(raw_district: Optional[str], fallback: str = "Bengaluru Urban") -> str:
    """Normalize legacy Karnataka district spellings to canonical district names."""
    cleaned = re.sub(r"\s+", " ", str(raw_district or "").strip())
    if not cleaned:
        return fallback
    low = cleaned.lower()
    if low in KARNATAKA_DISTRICT_ALIASES:
        return KARNATAKA_DISTRICT_ALIASES[low]
    compact = re.sub(r"\s*\(\s*", "(", low)
    compact = re.sub(r"\s*\)\s*", ")", compact)
    return KARNATAKA_DISTRICT_ALIASES.get(compact, cleaned)


def _compute_trailing_1y_median(
    rows: Sequence[models.MarketPriceHistory],
) -> Optional[float]:
    """Compute the trailing 1-year median modal price across valid positive rows."""
    valid_pts: List[Tuple[date, float]] = []
    for r in rows:
        try:
            m_val = float(r.modal_price_inr)
        except (TypeError, ValueError):
            continue
        if m_val > 0 and r.arrival_date is not None:
            valid_pts.append((r.arrival_date, m_val))
    if len(valid_pts) < 3:
        return None
    max_d = max(d for d, _ in valid_pts)
    cutoff = max_d - timedelta(days=365)
    trailing_1y = [v for d, v in valid_pts if d >= cutoff]
    sample = trailing_1y if len(trailing_1y) >= 3 else [v for _, v in valid_pts]
    med = float(statistics.median(sample))
    return med if med > 0 else None


def _sanitize_commodity_prices(
    canonical: str,
    min_price: Optional[float],
    modal_price: Optional[float],
    max_price: Optional[float],
    ref_median: Optional[float] = None,
) -> Optional[Tuple[float, float, float]]:
    """
    Relative median-based outlier guard (flags/sanitizes spikes > 3.5x or < 0.2x of the
    commodity's trailing 1-year median) plus intraday clerical typo guard.
    Works across both high-value crops (Areca Nut, Pepper) and lower-value grains (Paddy, Maize).
    """
    if modal_price is None:
        return None
    modal_val = float(modal_price)
    if modal_val <= 0:
        return None

    is_paddy = canonical in PADDY_DB_NAMES or "paddy" in str(canonical or "").lower()
    if is_paddy and (modal_val < PADDY_MIN_PRICE_INR or modal_val > PADDY_MAX_PRICE_INR):
        return None

    if ref_median is not None and ref_median > 0:
        upper = ref_median * OUTLIER_MAX_RATIO
        lower = ref_median * OUTLIER_MIN_RATIO
        if modal_val > upper or modal_val < lower:
            return None
    else:
        upper = None
        lower = None

    min_val = float(min_price) if min_price is not None and float(min_price) > 0 else modal_val
    max_val = float(max_price) if max_price is not None and float(max_price) > 0 else modal_val

    if upper is not None and lower is not None:
        if min_val > upper or min_val < lower:
            min_val = modal_val
        if max_val > upper or max_val < lower:
            max_val = modal_val

    # Guard intraday clerical typos (e.g. missing/extra zero on min or max relative to modal)
    if max_val > modal_val * OUTLIER_MAX_RATIO:
        max_val = modal_val
    if min_val < modal_val * OUTLIER_MIN_RATIO or min_val > modal_val * OUTLIER_MAX_RATIO:
        min_val = modal_val

    if is_paddy and (min_val < PADDY_MIN_PRICE_INR or max_val > PADDY_MAX_PRICE_INR):
        return None

    if min_val > max_val:
        min_val, max_val = max_val, min_val
    return round(min_val, 1), round(modal_val, 1), round(max_val, 1)
ARECA_MALNAD_VARIETIES: Tuple[str, ...] = (
    "Rashi Idi",
    "Rashi Old",
    "Rashi New",
    "Handbette",
    "Kempgotu",
    "Chali",
    "Kalvara",
    "B.Gotu",
    "Sippegotu",
    "Sippegotu Old",
)

ARECA_VARIETY_ALIASES: Dict[str, str] = {
    "rashi idi": "Rashi Idi",
    "rashiidi": "Rashi Idi",
    "rashi-idi": "Rashi Idi",
    "idi": "Rashi Idi",
    "rashi idi / saraku": "Rashi Idi",
    "rashi old": "Rashi Old",
    "rashiold": "Rashi Old",
    "rashi-old": "Rashi Old",
    "old rashi": "Rashi Old",
    "hale rashi": "Rashi Old",
    "rashi (old)": "Rashi Old",
    "rashi new": "Rashi New",
    "rashinew": "Rashi New",
    "rashi-new": "Rashi New",
    "new rashi": "Rashi New",
    "hosa rashi": "Rashi New",
    "rashi (new)": "Rashi New",
    "rashi": "Rashi",
    "edi": "Rashi Idi",
    "handbette": "Handbette",
    "hand bette": "Handbette",
    "hand-bette": "Handbette",
    "hand bettu": "Handbette",
    "bette": "Handbette",
    "api bette": "Handbette",
    "kempgotu": "Kempgotu",
    "kempugotu": "Kempgotu",
    "kemp gotu": "Kempgotu",
    "kempu gotu": "Kempgotu",
    "red gotu": "Kempgotu",
    "chali": "Chali",
    "white chali": "Chali",
    "white supari": "Chali",
    "chali (white)": "Chali",
    "kalvara": "Kalvara",
    "kalwara": "Kalvara",
    "kalavara": "Kalvara",
    "b.gotu": "B.Gotu",
    "b gotu": "B.Gotu",
    "bgotu": "B.Gotu",
    "b-gotu": "B.Gotu",
    "b. gotu": "B.Gotu",
    "barik gotu": "B.Gotu",
    "bilegotu": "B.Gotu",
    "sippegotu old": "Sippegotu Old",
    "sippegotuold": "Sippegotu Old",
    "sippegotu-old": "Sippegotu Old",
    "sippe gotu old": "Sippegotu Old",
    "old sippegotu": "Sippegotu Old",
    "sippegotu (old)": "Sippegotu Old",
    "sippegotu": "Sippegotu",
    "sippe gotu": "Sippegotu",
    "sippe-gotu": "Sippegotu",
    "sippegottu": "Sippegotu",
    "cqca": "Koka",
    "koka": "Koka",
    "gorabalu": "Gorabalu",
    "saraku": "Saraku",
    "new variety": "New Variety",
    "old variety": "Old Variety",
}

ARECA_VARIETY_PARENT_MAP: Dict[str, str] = {
    "Rashi Old": "Rashi",
    "Rashi New": "Rashi",
    "Rashi Idi": "Rashi",
    "Old Variety": "Rashi",
    "New Variety": "Rashi",
    "Kalvara": "Chali",
    "Hosa Chali": "Chali",
    "Hale Chali": "Chali",
    "Sippegotu Old": "Sippegotu",
    "Tattibettee": "Handbette",
}

_CHECKED_VARIETY_ENGINES: set[int] = set()
_VARIETY_SCHEMA_LOCK = threading.Lock()


def ensure_market_price_history_variety_column(db: Session) -> None:
    """SQLite fallback: add nullable variety column if an older local DB lacks it."""
    bind = db.get_bind()
    if bind is None or bind.dialect.name != "sqlite":
        return
    eng_id = id(bind)
    if eng_id in _CHECKED_VARIETY_ENGINES:
        return
    with _VARIETY_SCHEMA_LOCK:
        if eng_id in _CHECKED_VARIETY_ENGINES:
            return
        try:
            res = db.execute(text("PRAGMA table_info(market_price_history)")).fetchall()
            cols = {row[1] for row in res}
            if cols and "variety" not in cols:
                db.execute(text("ALTER TABLE market_price_history ADD COLUMN variety VARCHAR(100)"))
                db.execute(
                    text("CREATE INDEX IF NOT EXISTS ix_market_price_history_variety ON market_price_history (variety)")
                )
                db.commit()
            _CHECKED_VARIETY_ENGINES.add(eng_id)
        except Exception as exc:
            logger.warning("[Agmarknet] SQLite variety column check skipped: %s", exc)


def normalize_areca_variety(raw_variety: Optional[str]) -> Optional[str]:
    """Normalize Karnataka/Malnad Areca Nut variety strings (never maps Pepper to Areca, rejects junk like 'api')."""
    if raw_variety is None:
        return None
    orig = re.sub(r"\s+", " ", str(raw_variety).strip())
    if not orig:
        return None
    low = orig.lower()
    if low in INVALID_VARIETY_TOKENS or low in {
        "arecanut", "areca", "areca nut", "areca nut (chali)", "betelnut", "supari", "arecanut(betelnut/supari)"
    }:
        return None
    if len(low) <= 1 or re.fullmatch(r"[\d\W_]+", low):
        return None
    if "pepper" in low:
        return None
    if low in ARECA_VARIETY_ALIASES:
        return ARECA_VARIETY_ALIASES[low]
    # Check multi-word / specific aliases before generic substrings (Sippegotu Old before Sippegotu)
    for alias in (
        "sippegotu old",
        "sippe gotu old",
        "rashi idi",
        "rashi old",
        "rashi new",
        "new variety",
        "old variety",
        "handbette",
        "hand bette",
        "kempgotu",
        "kempugotu",
        "kalvara",
        "b.gotu",
        "b gotu",
        "bilegotu",
        "gorabalu",
        "saraku",
        "sippegotu",
        "chali",
    ):
        if alias in low:
            return ARECA_VARIETY_ALIASES[alias]
    return orig[:100]


PADDY_VARIETY_ALIASES: Dict[str, str] = {
    "paddy": "Common Paddy",
    "common": "Common Paddy",
    "other": "Common Paddy",
    "paddy(common)": "Common Paddy",
    "paddy (common)": "Common Paddy",
    "common paddy": "Common Paddy",
    "paddy medium": "Paddy Medium",
    "medium": "Paddy Medium",
    "paddy rnr new": "RNR Paddy",
    "rnr paddy": "RNR Paddy",
    "rnr": "RNR Paddy",
    "paddy rnr old": "RNR Paddy (Old)",
    "rnr paddy (old)": "RNR Paddy (Old)",
    "sona": "Sona",
    "sona mahsuri": "Sona Masuri",
    "sona masuri": "Sona Masuri",
    "sona masoori": "Sona Masuri",
    "sona masuri (old)": "Sona Masuri (Old)",
    "sona masuri new": "Sona Masuri (New)",
    "paddy fine": "Paddy Fine",
    "fine": "Paddy Fine",
    "paddy dappa": "Paddy Dappa",
    "sanna bhatta": "Sanna Bhatta",
    "hassan dappa": "Hassan Dappa",
    "kaveri sona": "Kaveri Sona",
    "i.r. 64": "IR-64",
    "ir 64": "IR-64",
    "ir-64": "IR-64",
    "ir64": "IR-64",
    "i.r. 20": "IR-20",
    "ir 20": "IR-20",
    "ir-20": "IR-20",
    "i.r. 50": "IR-50",
    "ir 50": "IR-50",
    "ir-50": "IR-50",
    "jaya": "Jaya",
    "paddy coarse": "Paddy Coarse",
    "coarse": "Paddy Coarse",
    "putta - bhatta (white rice)": "Putta Bhatta",
    "putta - bhatta ( white rice)": "Putta Bhatta",
    "putta bhatta": "Putta Bhatta",
    "paddy jyoti": "Paddy Jyoti",
    "paddy malnad gidda": "Paddy Malnad Gidda",
    "rajahamsa": "Rajahamsa",
    "padma": "Padma",
    "hansa": "Hansa",
    "rajbhog": "Rajbhog",
    "1001": "1001",
}


def normalize_paddy_variety(raw_variety: Optional[str]) -> Optional[str]:
    """Normalize Karnataka Paddy variety strings (maps Common/Other/Paddy -> Common Paddy, rejects junk like 'api')."""
    if raw_variety is None:
        return None
    orig = re.sub(r"\s+", " ", str(raw_variety).strip())
    if not orig:
        return None
    low = orig.lower()
    compact = re.sub(r"\s*\(\s*", " (", low)
    compact = re.sub(r"\(\s+", "(", compact)
    compact = re.sub(r"\s+\)", ")", compact)

    if compact in PADDY_VARIETY_ALIASES:
        return PADDY_VARIETY_ALIASES[compact]
    if low in PADDY_VARIETY_ALIASES:
        return PADDY_VARIETY_ALIASES[low]
    if low in INVALID_VARIETY_TOKENS or len(low) <= 1:
        return None
    if not any(ch.isalnum() for ch in low):
        return None
    return orig[:100]


def normalize_variety(commodity: str, raw_variety: Optional[str]) -> Optional[str]:
    """Normalize commodity variety; uses Malnad catalog for Areca Nut, Paddy catalog for Paddy, and filters junk tokens."""
    if raw_variety is None:
        return None
    if commodity in ARECA_NUT_LEGACY_NAMES:
        return normalize_areca_variety(raw_variety)
    if commodity in PADDY_DB_NAMES or "paddy" in str(commodity or "").lower():
        return normalize_paddy_variety(raw_variety)
    cleaned = re.sub(r"\s+", " ", str(raw_variety).strip())
    low = cleaned.lower()
    if not cleaned or low in INVALID_VARIETY_TOKENS or len(low) <= 1:
        return None
    return cleaned[:100]

# Primary Karnataka APMC fallback metadata (only used if upstream record omits market/district)
PRIMARY_MANDI_META: Dict[str, Tuple[str, str]] = {
    "Areca Nut": ("Shivamogga APMC", "Shivamogga"),
    "Paddy (Fine)": ("Gangavathi APMC", "Koppal"),
    "Corn / Maize": ("Davanagere APMC", "Davanagere"),
    "Ginger (Fresh)": ("Hassan APMC", "Hassan"),
    "Tomato": ("Kolar APMC", "Kolar"),
    "Onion": ("Hubballi APMC", "Dharwad"),
    "Banana (Yelakki/Robusta)": ("Mysuru Bandipalya APMC", "Mysuru"),
    "Mango (Alphonso/Totapuri)": ("Srinivaspur APMC", "Kolar"),
    "Black Pepper": ("Sirsi APMC", "Uttara Kannada"),
    "Coconut (Copra)": ("Tiptur APMC", "Tumakuru"),
    "Coffee (Arabica/Robusta)": ("Chikkamagaluru Yard", "Chikkamagaluru"),
    "Tur (Arhar)": ("Kalaburagi APMC", "Kalaburagi"),
    "Ragi (Finger Millet)": ("Tumakuru APMC", "Tumakuru"),
    "Sugarcane": ("Mandya Sugar Zone", "Mandya"),
    "Cotton (Kapas)": ("Raichur APMC", "Raichur"),
    "Green/Dry Chilli": ("Byadgi APMC", "Haveri"),
    "Turmeric": ("Chamarajanagara APMC", "Chamarajanagara"),
    "Groundnut": ("Chitradurga APMC", "Chitradurga"),
}

# Exact normalized Agmarknet commodity strings -> canonical Farm Advisor catalog names
AGMARKNET_EXACT_ALIASES: Dict[str, str] = {
    "arecanut": "Areca Nut",
    "arecanut(betelnut/supari)": "Areca Nut",
    "betelnut": "Areca Nut",
    "supari": "Areca Nut",
    "paddy(dhan)": "Paddy (Fine)",
    "paddy(dhan)(common)": "Paddy (Fine)",
    "paddy(dhan)(basmati)": "Paddy (Fine)",
    "paddy(common)": "Paddy (Fine)",
    "paddy": "Paddy (Fine)",
    "maize": "Corn / Maize",
    "maize (corn)": "Corn / Maize",
    "corn": "Corn / Maize",
    "ginger(green)": "Ginger (Fresh)",
    "ginger(dry)": "Ginger (Fresh)",
    "ginger": "Ginger (Fresh)",
    "mango": "Mango (Alphonso/Totapuri)",
    "mango (raw-ripe)": "Mango (Alphonso/Totapuri)",
    "banana": "Banana (Yelakki/Robusta)",
    "banana - green": "Banana (Yelakki/Robusta)",
    "tomato": "Tomato",
    "onion": "Onion",
    "potato": "Potato",
    "pomegranate": "Pomegranate",
    "grapes": "Grapes",
    "papaya": "Papaya",
    "coconut": "Coconut (Copra)",
    "tender coconut": "Coconut (Copra)",
    "copra": "Coconut (Copra)",
    "turmeric": "Turmeric",
    "pepper garbled": "Black Pepper",
    "pepper ungarbled": "Black Pepper",
    "black pepper": "Black Pepper",
    "cotton": "Cotton (Kapas)",
    "groundnut": "Groundnut",
    "groundnut (split)": "Groundnut",
    "arhar (tur/red gram)(whole)": "Tur (Arhar)",
    "bengal gram(gram)(whole)": "Chana (Bengal Gram)",
    "soyabean": "Soybean",
    "soybean": "Soybean",
    "ragi (finger millet)": "Ragi (Finger Millet)",
    "jowar(sorghum)": "Jowar",
    "dry chillies": "Green/Dry Chilli",
    "green chilli": "Green/Dry Chilli",
    "bhindi(ladies finger)": "Okra (Bhindi)",
    "brinjal": "Brinjal",
    "cabbage": "Cabbage",
    "cauliflower": "Cauliflower",
    "sweet orange": "Sweet Orange (Mosambi)",
    "mosambi": "Sweet Orange (Mosambi)",
    "apple": "Apple",
    "wheat": "Wheat",
    "mustard": "Mustard",
    "coffee": "Coffee (Arabica/Robusta)",
    "sugarcane": "Sugarcane",
}

# Fallback fragment matching -> canonical catalog commodity names
AGMARKNET_COMMODITY_MAP: List[Tuple[str, str]] = [
    ("arecanut", "Areca Nut"),
    ("areca", "Areca Nut"),
    ("betelnut", "Areca Nut"),
    ("paddy", "Paddy (Fine)"),
    ("rice", "Paddy (Fine)"),
    ("maize", "Corn / Maize"),
    ("corn", "Corn / Maize"),
    ("ginger", "Ginger (Fresh)"),
    ("tomato", "Tomato"),
    ("onion", "Onion"),
    ("potato", "Potato"),
    ("pomegranate", "Pomegranate"),
    ("grape", "Grapes"),
    ("papaya", "Papaya"),
    ("banana", "Banana (Yelakki/Robusta)"),
    ("mango", "Mango (Alphonso/Totapuri)"),
    ("pepper", "Black Pepper"),
    ("coconut", "Coconut (Copra)"),
    ("copra", "Coconut (Copra)"),
    ("turmeric", "Turmeric"),
    ("cotton", "Cotton (Kapas)"),
    ("groundnut", "Groundnut"),
    ("coffee", "Coffee (Arabica/Robusta)"),
    ("ragi", "Ragi (Finger Millet)"),
    ("jowar", "Jowar"),
    ("tur", "Tur (Arhar)"),
    ("arhar", "Tur (Arhar)"),
    ("bengal gram", "Chana (Bengal Gram)"),
    ("chana", "Chana (Bengal Gram)"),
    ("sugarcane", "Sugarcane"),
    ("soybean", "Soybean"),
    ("soyabean", "Soybean"),
    ("chilli", "Green/Dry Chilli"),
    ("bhindi", "Okra (Bhindi)"),
    ("ladies finger", "Okra (Bhindi)"),
    ("okra", "Okra (Bhindi)"),
    ("brinjal", "Brinjal"),
    ("cabbage", "Cabbage"),
    ("cauliflower", "Cauliflower"),
    ("mosambi", "Sweet Orange (Mosambi)"),
    ("apple", "Apple"),
    ("wheat", "Wheat"),
    ("mustard", "Mustard"),
]


def is_real_source(source: Optional[str]) -> bool:
    return source in REAL_SOURCES


def is_live_source(source: Optional[str]) -> bool:
    return source in (LIVE_SOURCE_DB_VALUE, KRAMA_SOURCE_DB_VALUE, LIVE_SOURCE_LABEL)


def resolve_canonical_commodity(raw_name: str) -> str:
    cleaned = re.sub(r"\s+", " ", (raw_name or "").strip().lower())
    if not cleaned:
        return ""
    if cleaned in AGMARKNET_EXACT_ALIASES:
        return AGMARKNET_EXACT_ALIASES[cleaned]
    if cleaned in EXPANDED_ALIASES:
        return EXPANDED_ALIASES[cleaned]
    cat_entry = find_catalog_entry(raw_name)
    if cat_entry:
        return cat_entry["name"]
    for frag, canonical in AGMARKNET_COMMODITY_MAP:
        if frag in cleaned:
            return canonical
    return (raw_name or "").strip()


def _parse_price(raw_val: Any) -> Optional[float]:
    if raw_val is None:
        return None
    s = str(raw_val).strip().replace(",", "")
    if not s or s.upper() in {"NR", "NA", "N/A", "-", "--", "NULL", "NONE"}:
        return None
    try:
        val = float(s)
        return val if val > 0 else None
    except (TypeError, ValueError):
        return None


def _parse_raw_numeric_price(raw_val: Any) -> Tuple[Optional[float], bool]:
    """Return (parsed_float, was_explicitly_provided) preserving <= 0 values for strict validation."""
    if raw_val is None:
        return None, False
    s = str(raw_val).strip().replace(",", "")
    if not s or s.upper() in {"NR", "NA", "N/A", "-", "--", "NULL", "NONE"}:
        return None, False
    try:
        return float(s), True
    except (TypeError, ValueError):
        return None, True


def _compute_iqr_mad_bounds(values: Sequence[float]) -> Optional[Tuple[float, float]]:
    """
    Compute robust rolling IQR + MAD bounds for modal price outlier rejection per (commodity, variety).
    Returns None when fewer than 5 historical observations exist.
    """
    vals = sorted(float(v) for v in values if v is not None and float(v) > 0)
    if len(vals) < 5:
        return None

    med = float(statistics.median(vals))
    if med <= 0:
        return None

    mid = len(vals) // 2
    lower_half = vals[:mid]
    upper_half = vals[mid + (len(vals) % 2):]
    q1 = float(statistics.median(lower_half)) if lower_half else med
    q3 = float(statistics.median(upper_half)) if upper_half else med
    iqr = max(0.0, q3 - q1)

    abs_devs = [abs(x - med) for x in vals]
    mad = float(statistics.median(abs_devs))
    mad_scale = max(1.4826 * mad, med * 0.05)
    iqr_pad = max(3.0 * iqr, med * 0.15)

    lower = max(0.0, min(q1 - iqr_pad, med - 4.5 * mad_scale))
    upper = max(q3 + iqr_pad, med + 4.5 * mad_scale)

    ratio_lo = med * OUTLIER_MIN_RATIO
    ratio_hi = med * OUTLIER_MAX_RATIO
    eff_lo = max(lower, ratio_lo)
    eff_hi = min(upper, ratio_hi)
    if eff_lo >= eff_hi:
        return ratio_lo, ratio_hi
    return round(eff_lo, 2), round(eff_hi, 2)


def _filter_outliers_iqr_mad(
    db: Session,
    observations: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Flag and quarantine extreme modal price outliers using rolling IQR/MAD bounds per (commodity, variety).
    Returns (accepted_observations, quarantined_audit_rows).
    """
    if not observations:
        return [], []

    by_cv: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for obs in observations:
        cv_key = (obs["commodity"], obs.get("variety") or "")
        by_cv.setdefault(cv_key, []).append(obs)

    bounds_cache: Dict[Tuple[str, str], Optional[Tuple[float, float]]] = {}
    for comm, var_db in by_cv.keys():
        hist_rows = (
            db.query(models.MarketPriceHistory.modal_price_inr)
            .filter(
                models.MarketPriceHistory.commodity == comm,
                models.MarketPriceHistory.variety == var_db,
                models.MarketPriceHistory.source.in_(REAL_SOURCES),
                models.MarketPriceHistory.modal_price_inr > 0,
            )
            .order_by(models.MarketPriceHistory.arrival_date.desc())
            .limit(180)
            .all()
        )
        hist_vals = [float(r[0]) for r in hist_rows if r[0] is not None and float(r[0]) > 0]
        if len(hist_vals) < 5:
            batch_vals = [float(o["modal"]) for o in by_cv[(comm, var_db)] if float(o["modal"]) > 0]
            bounds = _compute_iqr_mad_bounds(hist_vals + batch_vals)
        else:
            bounds = _compute_iqr_mad_bounds(hist_vals)
        bounds_cache[(comm, var_db)] = bounds

    accepted: List[Dict[str, Any]] = []
    quarantined: List[Dict[str, Any]] = []
    for obs in observations:
        cv_key = (obs["commodity"], obs.get("variety") or "")
        bounds = bounds_cache.get(cv_key)
        if bounds is not None:
            lo, hi = bounds
            modal_val = float(obs["modal"])
            if modal_val < lo or modal_val > hi:
                reason = f"modal_price {modal_val} outside rolling IQR/MAD bounds [{lo}, {hi}]"
                logger.warning(
                    "[Agmarknet QualityGate] Quarantined outlier commodity=%s variety=%s market=%s date=%s: %s",
                    obs["commodity"],
                    obs.get("variety") or "",
                    obs["market"],
                    obs["arrival_date"].isoformat(),
                    reason,
                )
                quarantined.append({
                    "commodity": obs["commodity"],
                    "variety": obs.get("variety") or "",
                    "market": obs["market"],
                    "arrival_date": obs["arrival_date"].isoformat(),
                    "modal_price": modal_val,
                    "reason": reason,
                })
                continue
        accepted.append(obs)

    return accepted, quarantined


def parse_arrival_date(raw_date: Any, fallback: Optional[date] = None) -> Optional[date]:
    """Parse Agmarknet date strings (DD/MM/YYYY, YYYY-MM-DD, DD-Mon-YYYY, etc.) into a date."""
    if isinstance(raw_date, datetime):
        return raw_date.date()
    if isinstance(raw_date, date):
        return raw_date
    s = str(raw_date or "").strip()
    if not s:
        return fallback
    # Strip trailing time if present (e.g. "2026-12-07T00:00:00")
    s_clean = s.split("T")[0].strip()
    for fmt in (
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d-%b-%Y",
        "%d %b %Y",
        "%d-%B-%Y",
        "%d %B %Y",
        "%d/%m/%y",
        "%d-%m-%y",
        "%m/%d/%Y",
    ):
        try:
            return datetime.strptime(s_clean, fmt).date()
        except ValueError:
            continue
    return fallback


def _primary_mandi_for(commodity_name: str, cat_entry: Optional[Dict[str, Any]]) -> Tuple[str, str, str]:
    if commodity_name in PRIMARY_MANDI_META:
        mkt, dist = PRIMARY_MANDI_META[commodity_name]
        return mkt, dist, "Karnataka"
    if cat_entry:
        for rm in cat_entry.get("regional_markets", []):
            if rm.get("state") == "Karnataka":
                return rm["market"], rm["district"], "Karnataka"
        return cat_entry.get("market", "APMC Yeshwanthpur"), "Bengaluru Urban", cat_entry.get("state", "Karnataka")
    return "APMC Yeshwanthpur", "Bengaluru Urban", "Karnataka"


def purge_synthetic_market_price_history(db: Session) -> int:
    """
    Delete any synthetic/seeded rows from MarketPriceHistory (keeping only rows with
    source in ('agmarknet_live', 'agmarknet_official_csv')), and clear legacy synthetic tables.
    """
    deleted = (
        db.query(models.MarketPriceHistory)
        .filter(~models.MarketPriceHistory.source.in_(REAL_SOURCES))
        .delete(synchronize_session=False)
    )
    db.query(models.TwoWeekHistory).delete(synchronize_session=False)
    db.query(models.SeasonalHistoricalPrice).delete(synchronize_session=False)
    if deleted:
        logger.info("[Agmarknet] Purged %d synthetic MarketPriceHistory rows", deleted)
    db.commit()
    return int(deleted or 0)


def purge_invalid_paddy_price_rows(db: Session) -> int:
    """
    Delete out-of-bounds Karnataka Paddy rows (< ₹1,200 or > ₹4,800/q) from history and cache tables,
    and normalize legacy Paddy variety/district names in existing MarketPriceHistory rows.
    """
    deleted = (
        db.query(models.MarketPriceHistory)
        .filter(
            models.MarketPriceHistory.commodity.in_(PADDY_DB_NAMES),
            (
                (models.MarketPriceHistory.modal_price_inr < PADDY_MIN_PRICE_INR)
                | (models.MarketPriceHistory.modal_price_inr > PADDY_MAX_PRICE_INR)
                | (models.MarketPriceHistory.min_price_inr < PADDY_MIN_PRICE_INR)
                | (models.MarketPriceHistory.max_price_inr > PADDY_MAX_PRICE_INR)
            ),
        )
        .delete(synchronize_session=False)
    )
    db.query(models.MandiPriceCache).filter(
        models.MandiPriceCache.commodity.in_(PADDY_DB_NAMES),
        (
            (models.MandiPriceCache.modal_price < PADDY_MIN_PRICE_INR)
            | (models.MandiPriceCache.modal_price > PADDY_MAX_PRICE_INR)
            | (models.MandiPriceCache.min_price < PADDY_MIN_PRICE_INR)
            | (models.MandiPriceCache.max_price > PADDY_MAX_PRICE_INR)
        ),
    ).delete(synchronize_session=False)
    db.query(models.MandiPrice).filter(
        models.MandiPrice.commodity_name.in_(PADDY_DB_NAMES),
        (
            (models.MandiPrice.modal_price < PADDY_MIN_PRICE_INR)
            | (models.MandiPrice.modal_price > PADDY_MAX_PRICE_INR)
            | (models.MandiPrice.min_price < PADDY_MIN_PRICE_INR)
            | (models.MandiPrice.max_price > PADDY_MAX_PRICE_INR)
        ),
    ).delete(synchronize_session=False)
    db.flush()

    # Normalize existing Paddy variety & district spellings without violating unique index
    remaining_rows = (
        db.query(models.MarketPriceHistory)
        .filter(models.MarketPriceHistory.commodity.in_(PADDY_DB_NAMES))
        .all()
    )
    existing_keys = {
        (r.commodity, r.state, r.market_name, r.arrival_date, r.variety or "")
        for r in remaining_rows
    }
    for r in remaining_rows:
        norm_dist = normalize_district(r.district, fallback=r.district or "Bengaluru Urban")
        if norm_dist and r.district != norm_dist:
            r.district = norm_dist
        cur_var = r.variety or ""
        norm_var = normalize_paddy_variety(cur_var) or ""
        if cur_var != norm_var:
            target_key = (r.commodity, r.state, r.market_name, r.arrival_date, norm_var)
            if target_key in existing_keys:
                db.delete(r)
                deleted = int(deleted or 0) + 1
            else:
                existing_keys.discard((r.commodity, r.state, r.market_name, r.arrival_date, cur_var))
                r.variety = norm_var
                existing_keys.add(target_key)

    if deleted:
        logger.info("[Agmarknet] Purged %d out-of-bounds/duplicate Paddy MarketPriceHistory rows", deleted)
    db.commit()
    return int(deleted or 0)


def upsert_market_price_record(
    db: Session,
    commodity: str,
    modal_price_inr: float,
    min_price_inr: Optional[float] = None,
    max_price_inr: Optional[float] = None,
    market_name: Optional[str] = None,
    district: Optional[str] = None,
    state: str = "Karnataka",
    arrival_date: Optional[Any] = None,
    year: Optional[int] = None,
    month: Optional[int] = None,
    variety: Optional[str] = None,
    source: str = LIVE_SOURCE_DB_VALUE,
    commit: bool = True,
) -> models.MarketPriceHistory:
    """Upsert a verified real mandi observation into MarketPriceHistory keyed by (commodity, state, market_name, arrival_date)."""
    if source not in REAL_SOURCES:
        raise ValueError(f"Unsupported MarketPriceHistory source '{source}'; must be one of {REAL_SOURCES}")
    ensure_market_price_history_variety_column(db)

    canonical = resolve_canonical_commodity(commodity)
    norm_variety = normalize_variety(canonical, variety)
    cat_entry = find_catalog_entry(canonical)
    default_mkt, default_dist, _ = _primary_mandi_for(canonical, cat_entry)
    mkt = (market_name or default_mkt).strip()
    dist = normalize_district(district, fallback=default_dist)
    now = utc_now()

    parsed_date = parse_arrival_date(arrival_date)
    if parsed_date is None:
        if year and month:
            parsed_date = date(int(year), int(month), 15)
        else:
            parsed_date = now.date()

    yr = parsed_date.year
    mo = parsed_date.month
    modal_val = round(float(modal_price_inr), 1)
    min_val = round(float(min_price_inr if min_price_inr is not None and min_price_inr > 0 else modal_val), 1)
    max_val = round(float(max_price_inr if max_price_inr is not None and max_price_inr > 0 else modal_val), 1)
    if min_val > max_val:
        min_val, max_val = max_val, min_val

    var_db = norm_variety or ""

    existing = next(
        (
            obj
            for obj in db.new
            if isinstance(obj, models.MarketPriceHistory)
            and obj.commodity == canonical
            and obj.state == state
            and obj.market_name == mkt
            and obj.arrival_date == parsed_date
            and (obj.variety or "") == var_db
        ),
        None,
    )
    if existing is None:
        existing = (
            db.query(models.MarketPriceHistory)
            .filter(
                models.MarketPriceHistory.commodity == canonical,
                models.MarketPriceHistory.state == state,
                models.MarketPriceHistory.market_name == mkt,
                models.MarketPriceHistory.arrival_date == parsed_date,
                models.MarketPriceHistory.variety == var_db,
            )
            .first()
        )
    if existing:
        if existing.source == LIVE_SOURCE_DB_VALUE and source != LIVE_SOURCE_DB_VALUE:
            return existing
        existing.district = dist
        existing.year = yr
        existing.month = mo
        existing.variety = var_db
        existing.modal_price_inr = modal_val
        existing.min_price_inr = min_val
        existing.max_price_inr = max_val
        existing.source = source
        existing.recorded_at = now
        row = existing
    else:
        row = models.MarketPriceHistory(
            commodity=canonical,
            variety=var_db,
            market_name=mkt,
            district=dist,
            state=state,
            arrival_date=parsed_date,
            year=yr,
            month=mo,
            modal_price_inr=modal_val,
            min_price_inr=min_val,
            max_price_inr=max_val,
            source=source,
            recorded_at=now,
        )
        db.add(row)

    if commit:
        db.commit()
        db.refresh(row)
    return row


def _prefetch_existing_market_history(
    db: Session,
    deduped: Dict[Tuple[str, str, str, date], Dict[str, Any]],
    select_full_rows: bool = False,
) -> Dict[Tuple[str, str, str, date, str], Any]:
    """
    Prefetch existing MarketPriceHistory rows/sources for the batch's (commodity, state, arrival_date)
    keys in a single SELECT to avoid per-record queries during batch upsert.
    """
    triples = list({(item["commodity"], item["state"], item["arrival_date"]) for item in deduped.values()})
    if not triples:
        return {}

    if select_full_rows:
        query = db.query(models.MarketPriceHistory)
    else:
        query = db.query(
            models.MarketPriceHistory.commodity,
            models.MarketPriceHistory.state,
            models.MarketPriceHistory.market_name,
            models.MarketPriceHistory.arrival_date,
            models.MarketPriceHistory.variety,
            models.MarketPriceHistory.source,
        )

    if len(triples) <= 250:
        query = query.filter(
            tuple_(
                models.MarketPriceHistory.commodity,
                models.MarketPriceHistory.state,
                models.MarketPriceHistory.arrival_date,
            ).in_(triples)
        )
    else:
        commodities = sorted({t[0] for t in triples})
        states = sorted({t[1] for t in triples})
        arrival_dates = sorted({t[2] for t in triples})
        query = query.filter(
            models.MarketPriceHistory.commodity.in_(commodities),
            models.MarketPriceHistory.state.in_(states),
            models.MarketPriceHistory.arrival_date.in_(arrival_dates),
        )

    rows = query.all()
    if select_full_rows:
        return {(r.commodity, r.state, r.market_name, r.arrival_date, r.variety or ""): r for r in rows}
    return {(r[0], r[1], r[2], r[3], r[4] or ""): r[5] for r in rows}


def _bulk_insert_dicts(
    db: Session,
    model: Any,
    rows: List[Dict[str, Any]],
    dialect_name: str,
    sqlite_chunk_size: int = 75,
) -> None:
    """Insert multiple rows in chunked multi-row VALUES statements to avoid row-by-row INSERT round-trips."""
    if not rows:
        return
    chunk_size = 500 if dialect_name == "postgresql" else sqlite_chunk_size
    for i in range(0, len(rows), chunk_size):
        db.execute(insert(model).values(rows[i : i + chunk_size]))


def _bulk_update_rows_by_id(
    db: Session,
    model: Any,
    updates: List[Dict[str, Any]],
    columns: Tuple[str, ...],
    dialect_name: str,
) -> None:
    """Update multiple ORM rows by primary key `id` using chunked single-statement SQL CASE updates."""
    if not updates:
        return
    chunk_size = 300 if dialect_name == "postgresql" else 50
    for i in range(0, len(updates), chunk_size):
        chunk = updates[i : i + chunk_size]
        ids = [row["id"] for row in chunk]
        values_map = {
            col: case(
                *[(model.id == row["id"], row[col]) for row in chunk],
                else_=getattr(model, col),
            )
            for col in columns
        }
        stmt = (
            update(model)
            .where(model.id.in_(ids))
            .values(**values_map)
            .execution_options(synchronize_session=False)
        )
        db.execute(stmt)


def _deduplicate_and_upsert_observations(
    db: Session,
    observations: List[Dict[str, Any]],
    source: str,
    now: datetime,
    dedup_by_variety: bool = False,
) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """
    Deduplicate incoming mandi observations in memory by (commodity, state, market, arrival_date)
    (or including variety when dedup_by_variety=True),
    prefetch existing rows for the batch's (commodity, state, arrival_date) keys in a single SELECT,
    and perform a chunked multi-row ON CONFLICT DO UPDATE upsert (or prefetched ORM fallback)
    so multi-lot records on the same day never trigger UNIQUE constraint failures.
    Returns {state: {commodity: [entry, ...]}}.
    """
    deduped: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
    for obs in observations:
        obs_var = obs.get("variety")
        key: Tuple[Any, ...] = (
            (obs["commodity"], obs["state"], obs["market"], obs["arrival_date"], obs_var or "")
            if dedup_by_variety
            else (obs["commodity"], obs["state"], obs["market"], obs["arrival_date"])
        )
        obs_district = normalize_district(obs.get("district"))
        prev = deduped.get(key)
        if prev is None:
            deduped[key] = {
                "commodity": obs["commodity"],
                "variety": obs_var,
                "state": obs["state"],
                "market": obs["market"],
                "district": obs_district,
                "arrival_date": obs["arrival_date"],
                "min": obs["min"],
                "max": obs["max"],
                "modal_sum": obs["modal"],
                "modal_count": 1,
                "modal": obs["modal"],
            }
        else:
            prev["min"] = round(min(prev["min"], obs["min"]), 1)
            prev["max"] = round(max(prev["max"], obs["max"]), 1)
            prev["modal_sum"] += obs["modal"]
            prev["modal_count"] += 1
            prev["modal"] = round(prev["modal_sum"] / prev["modal_count"], 1)
            if obs_district and obs_district != "Bengaluru Urban":
                prev["district"] = obs_district
            if obs_var and (not prev.get("variety") or obs_var in ARECA_MALNAD_VARIETIES):
                prev["variety"] = obs_var

    if not deduped:
        return {}

    dialect_name = db.bind.dialect.name if db.bind is not None else ""
    use_dialect_upsert = dialect_name in ("sqlite", "postgresql")
    prefetched = _prefetch_existing_market_history(
        db=db,
        deduped=deduped,
        select_full_rows=not use_dialect_upsert,
    )

    # When ingesting historical/CSV data, preserve any existing live observations for the same
    # (commodity, state, market_name, arrival_date, variety) key.
    if source != LIVE_SOURCE_DB_VALUE and prefetched:
        if use_dialect_upsert:
            live_keys_5 = {k for k, existing_src in prefetched.items() if existing_src == LIVE_SOURCE_DB_VALUE}
        else:
            live_keys_5 = {k for k, existing_obj in prefetched.items() if existing_obj.source == LIVE_SOURCE_DB_VALUE}
        if live_keys_5:
            deduped = {
                k: v
                for k, v in deduped.items()
                if (v["commodity"], v["state"], v["market"], v["arrival_date"], v.get("variety") or "") not in live_keys_5
            }
        if not deduped:
            return {}

    upsert_rows = [
        {
            "commodity": item["commodity"],
            "variety": item.get("variety") or "",
            "market_name": item["market"],
            "district": item["district"],
            "state": item["state"],
            "arrival_date": item["arrival_date"],
            "year": item["arrival_date"].year,
            "month": item["arrival_date"].month,
            "modal_price_inr": item["modal"],
            "min_price_inr": item["min"],
            "max_price_inr": item["max"],
            "source": source,
            "recorded_at": now,
        }
        for item in deduped.values()
    ]

    if use_dialect_upsert:
        insert_fn = sqlite_insert if dialect_name == "sqlite" else pg_insert
        # 13 columns per row: keep SQLite under 999 bind params (70*13=910) while sending up to 500/stmt on Postgres
        chunk_size = 70 if dialect_name == "sqlite" else 500
        for i in range(0, len(upsert_rows), chunk_size):
            chunk = upsert_rows[i : i + chunk_size]
            stmt = insert_fn(models.MarketPriceHistory).values(chunk)
            conflict_kwargs: Dict[str, Any] = {
                "index_elements": ["commodity", "state", "market_name", "arrival_date", "variety"],
                "set_": {
                    "district": stmt.excluded.district,
                    "variety": stmt.excluded.variety,
                    "year": stmt.excluded.year,
                    "month": stmt.excluded.month,
                    "modal_price_inr": stmt.excluded.modal_price_inr,
                    "min_price_inr": stmt.excluded.min_price_inr,
                    "max_price_inr": stmt.excluded.max_price_inr,
                    "source": stmt.excluded.source,
                    "recorded_at": stmt.excluded.recorded_at,
                },
            }
            if source != LIVE_SOURCE_DB_VALUE:
                conflict_kwargs["where"] = (
                    models.MarketPriceHistory.source != LIVE_SOURCE_DB_VALUE
                )
            stmt = stmt.on_conflict_do_update(**conflict_kwargs)
            db.execute(stmt)
    else:
        new_rows: List[models.MarketPriceHistory] = []
        for item in deduped.values():
            key_5 = (item["commodity"], item["state"], item["market"], item["arrival_date"], item.get("variety") or "")
            existing = prefetched.get(key_5)
            if existing is not None:
                if existing.source == LIVE_SOURCE_DB_VALUE and source != LIVE_SOURCE_DB_VALUE:
                    continue
                existing.district = item["district"]
                existing.variety = item.get("variety") or ""
                existing.year = item["arrival_date"].year
                existing.month = item["arrival_date"].month
                existing.modal_price_inr = item["modal"]
                existing.min_price_inr = item["min"]
                existing.max_price_inr = item["max"]
                existing.source = source
                existing.recorded_at = now
            else:
                new_rows.append(
                    models.MarketPriceHistory(
                        commodity=item["commodity"],
                        variety=item.get("variety") or "",
                        market_name=item["market"],
                        district=item["district"],
                        state=item["state"],
                        arrival_date=item["arrival_date"],
                        year=item["arrival_date"].year,
                        month=item["arrival_date"].month,
                        modal_price_inr=item["modal"],
                        min_price_inr=item["min"],
                        max_price_inr=item["max"],
                        source=source,
                        recorded_at=now,
                    )
                )
        if new_rows:
            db.add_all(new_rows)

    aggregated_by_state: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    for item in deduped.values():
        aggregated_by_state.setdefault(item["state"], {}).setdefault(item["commodity"], []).append({
            "market": item["market"],
            "district": item["district"],
            "arrival_date": item["arrival_date"],
            "modal": item["modal"],
            "min": item["min"],
            "max": item["max"],
        })
    return aggregated_by_state


def _latest_live_sync_meta(
    db: Session,
    state: Optional[str] = None,
    commodities: Optional[Sequence[str]] = None,
) -> Tuple[Optional[datetime], Optional[str]]:
    """Return (recorded_at, source) for the newest live row (krama_daily or agmarknet_live)."""
    query = db.query(
        models.MarketPriceHistory.recorded_at,
        models.MarketPriceHistory.source,
    ).filter(
        models.MarketPriceHistory.source.in_(LIVE_SOURCES)
    )
    if state:
        query = query.filter(models.MarketPriceHistory.state == state)
    if commodities:
        query = query.filter(models.MarketPriceHistory.commodity.in_(tuple(commodities)))
    row = (
        query.order_by(
            models.MarketPriceHistory.arrival_date.desc(),
            models.MarketPriceHistory.recorded_at.desc(),
        )
        .first()
    )
    if not row:
        return None, None
    return row[0], row[1]


def _latest_live_sync_at(db: Session, state: Optional[str] = None) -> Optional[datetime]:
    rec_at, _src = _latest_live_sync_meta(db=db, state=state)
    return rec_at


def has_recent_neon_rows(
    db: Session,
    state: Optional[str] = None,
    days: int = NEON_FRESH_DAYS,
) -> bool:
    """Return True if MarketPriceHistory contains real rows within the last `days` days."""
    cutoff_date = get_ist_today() - timedelta(days=days)
    cutoff_dt = utc_now() - timedelta(days=days)
    query = db.query(models.MarketPriceHistory.id).filter(
        models.MarketPriceHistory.source.in_(REAL_SOURCES),
        (
            (models.MarketPriceHistory.arrival_date >= cutoff_date)
            | (
                (models.MarketPriceHistory.source.in_(LIVE_SOURCES))
                & (models.MarketPriceHistory.recorded_at >= cutoff_dt)
            )
        ),
    )
    if state:
        query = query.filter(models.MarketPriceHistory.state == state)
    return query.first() is not None


def _update_ticker_and_cache(
    db: Session,
    state: str,
    aggregated_live: Dict[str, List[Dict[str, Any]]],
    now: datetime,
) -> None:
    """Update MandiPrice, Commodity (Karnataka ticker), and MandiPriceCache from real synced observations using prefetched batch queries."""
    if not aggregated_live:
        return

    commodities = list(aggregated_live.keys())
    dialect_name = db.bind.dialect.name if db.bind is not None else ""

    existing_mandis: Dict[Tuple[str, str], models.MandiPrice] = {}
    for row in (
        db.query(models.MandiPrice)
        .filter(
            models.MandiPrice.state == state,
            models.MandiPrice.commodity_name.in_(commodities),
        )
        .all()
    ):
        existing_mandis.setdefault((row.commodity_name, row.market_name), row)

    existing_commodities: Dict[str, models.Commodity] = {}
    if state == "Karnataka":
        for row in (
            db.query(models.Commodity)
            .filter(models.Commodity.name.in_(commodities))
            .all()
        ):
            existing_commodities.setdefault(row.name, row)

    existing_caches: Dict[str, models.MandiPriceCache] = {}
    for row in (
        db.query(models.MandiPriceCache)
        .filter(
            models.MandiPriceCache.state == state,
            models.MandiPriceCache.commodity.in_(commodities),
        )
        .all()
    ):
        existing_caches.setdefault(row.commodity, row)

    new_mandis: List[Dict[str, Any]] = []
    mandi_updates: List[Dict[str, Any]] = []
    commodity_updates: List[Dict[str, Any]] = []
    new_caches: List[Dict[str, Any]] = []
    cache_updates: List[Dict[str, Any]] = []

    for canonical, entries in aggregated_live.items():
        # Use latest arrival_date observations for ticker/mandi snapshot
        max_date = max(e["arrival_date"] for e in entries)
        latest_entries = [e for e in entries if e["arrival_date"] == max_date]
        # Prevent cross-variety mixing (e.g. Rashi vs. Sippegotu) from skewing ticker averages/spreads
        distinct_vars = {e.get("variety") for e in latest_entries if e.get("variety")}
        snapshot_entries = latest_entries
        if len(distinct_vars) >= 2 and len(latest_entries) >= 2:
            med_modal = float(statistics.median([e["modal"] for e in latest_entries if e["modal"] > 0]))
            if med_modal > 0:
                clustered = [
                    e for e in latest_entries
                    if 0.6 * med_modal <= e["modal"] <= 1.6 * med_modal
                ]
                if clustered:
                    snapshot_entries = clustered
        avg_modal = round(sum(e["modal"] for e in snapshot_entries) / len(snapshot_entries), 1)
        min_rate = round(min(e["min"] for e in snapshot_entries), 1)
        max_rate = round(max(e["max"] for e in snapshot_entries), 1)
        top_rep = max(snapshot_entries, key=lambda x: x["modal"])

        cat_entry = find_catalog_entry(canonical)
        norm_cat = normalize_category(cat_entry.get("category") if cat_entry else None, canonical)
        unit_val = cat_entry.get("unit", "quintal") if cat_entry else "quintal"
        by_prods = cat_entry.get("by_products", []) if cat_entry else []

        for e in latest_entries:
            arrival_str = e["arrival_date"].isoformat()
            existing_mandi = existing_mandis.get((canonical, e["market"]))
            if existing_mandi is not None:
                if (
                    existing_mandi.district != e["district"]
                    or existing_mandi.min_price != e["min"]
                    or existing_mandi.max_price != e["max"]
                    or existing_mandi.modal_price != e["modal"]
                    or existing_mandi.recorded_date != arrival_str
                ):
                    mandi_updates.append({
                        "id": existing_mandi.id,
                        "district": e["district"],
                        "min_price": e["min"],
                        "max_price": e["max"],
                        "modal_price": e["modal"],
                        "recorded_date": arrival_str,
                    })
            else:
                new_mandis.append({
                    "commodity_name": canonical,
                    "market_name": e["market"],
                    "district": e["district"],
                    "state": state,
                    "min_price": e["min"],
                    "max_price": e["max"],
                    "modal_price": e["modal"],
                    "arrivals_tonnes": 0.0,
                    "recorded_date": arrival_str,
                })

        if state == "Karnataka":
            comm_row = existing_commodities.get(canonical)
            if comm_row is not None:
                new_prev = (
                    comm_row.current_price
                    if abs(comm_row.current_price - avg_modal) > 0.01
                    else comm_row.previous_price
                )
                commodity_updates.append({
                    "id": comm_row.id,
                    "previous_price": new_prev,
                    "current_price": avg_modal,
                    "min_price": min_rate,
                    "max_price": max_rate,
                    "market": top_rep["market"],
                    "updated_at": now,
                })

        cache_row = existing_caches.get(canonical)
        if cache_row is not None:
            new_prev = (
                cache_row.modal_price
                if abs(cache_row.modal_price - avg_modal) > 0.01
                else cache_row.previous_price
            )
            cache_updates.append({
                "id": cache_row.id,
                "previous_price": new_prev,
                "min_price": min_rate,
                "max_price": max_rate,
                "modal_price": avg_modal,
                "market": top_rep["market"],
                "district": top_rep["district"],
                "source": "data_gov",
                "cached_at": now,
            })
        else:
            cid = 10000 + (abs(hash(f"{state}_{canonical}")) % 90000)
            new_caches.append({
                "state": state,
                "commodity": canonical,
                "commodity_id": cid,
                "category": norm_cat,
                "unit": unit_val,
                "district": top_rep["district"],
                "market": top_rep["market"],
                "min_price": min_rate,
                "max_price": max_rate,
                "modal_price": avg_modal,
                "previous_price": avg_modal,
                "by_products": by_prods,
                "source": "data_gov",
                "cached_at": now,
            })

    _bulk_insert_dicts(
        db=db,
        model=models.MandiPrice,
        rows=new_mandis,
        dialect_name=dialect_name,
        sqlite_chunk_size=100,
    )
    _bulk_insert_dicts(
        db=db,
        model=models.MandiPriceCache,
        rows=new_caches,
        dialect_name=dialect_name,
        sqlite_chunk_size=65,
    )
    _bulk_update_rows_by_id(
        db=db,
        model=models.MandiPrice,
        updates=mandi_updates,
        columns=("district", "min_price", "max_price", "modal_price", "recorded_date"),
        dialect_name=dialect_name,
    )
    _bulk_update_rows_by_id(
        db=db,
        model=models.Commodity,
        updates=commodity_updates,
        columns=("previous_price", "current_price", "min_price", "max_price", "market", "updated_at"),
        dialect_name=dialect_name,
    )
    _bulk_update_rows_by_id(
        db=db,
        model=models.MandiPriceCache,
        updates=cache_updates,
        columns=("previous_price", "min_price", "max_price", "modal_price", "market", "district", "source", "cached_at"),
        dialect_name=dialect_name,
    )


def ingest_agmarknet_records(
    db: Session,
    records: List[Dict[str, Any]],
    state: str = "Karnataka",
    key_configured: Optional[bool] = None,
    upstream_source: str = "data.gov.in",
    source: str = LIVE_SOURCE_DB_VALUE,
    update_ticker: Optional[bool] = None,
    dedup_by_variety: bool = False,
) -> Dict[str, Any]:
    """
    Validate, normalize official Agmarknet/e-NAM/CEDA commodity names, district & APMC aliases,
    enforce non-positive/inverted price & rolling IQR/MAD outlier quality gate,
    and idempotently upsert into MarketPriceHistory + refresh ticker/commodity summaries.
    """
    if source not in REAL_SOURCES:
        raise ValueError(f"Unsupported MarketPriceHistory source '{source}'; must be one of {REAL_SOURCES}")
    ensure_market_price_history_variety_column(db)
    should_update_ticker = (source == LIVE_SOURCE_DB_VALUE) if update_ticker is None else bool(update_ticker)
    now = utc_now()
    effective_key_configured = config.has_data_gov() if key_configured is None else bool(key_configured)
    parsed_observations: List[Dict[str, Any]] = []
    rejected_rows: List[Dict[str, Any]] = []

    for rec in records or []:
        if not isinstance(rec, dict):
            continue
        raw_comm = str(rec.get("commodity") or rec.get("commodity_name") or "").strip()
        if not raw_comm:
            continue
        canonical = resolve_canonical_commodity(raw_comm)
        if not find_catalog_entry(canonical):
            continue

        modal_p, modal_provided = _parse_raw_numeric_price(rec.get("modal_price"))
        if modal_p is None or modal_p <= 0:
            rejected_rows.append({
                "commodity": canonical,
                "market": str(rec.get("market") or rec.get("apmc") or "").strip(),
                "reason": "non_positive_or_missing_modal_price",
            })
            logger.warning("[Agmarknet QualityGate] Rejected %s: non-positive/missing modal_price=%r", canonical, rec.get("modal_price"))
            continue

        raw_min_p, min_provided = _parse_raw_numeric_price(rec.get("min_price"))
        raw_max_p, max_provided = _parse_raw_numeric_price(rec.get("max_price"))
        if min_provided and (raw_min_p is None or raw_min_p <= 0):
            rejected_rows.append({
                "commodity": canonical,
                "market": str(rec.get("market") or rec.get("apmc") or "").strip(),
                "reason": "non_positive_min_price",
            })
            logger.warning("[Agmarknet QualityGate] Rejected %s: non-positive min_price=%r", canonical, rec.get("min_price"))
            continue
        if max_provided and (raw_max_p is None or raw_max_p <= 0):
            rejected_rows.append({
                "commodity": canonical,
                "market": str(rec.get("market") or rec.get("apmc") or "").strip(),
                "reason": "non_positive_max_price",
            })
            logger.warning("[Agmarknet QualityGate] Rejected %s: non-positive max_price=%r", canonical, rec.get("max_price"))
            continue

        min_p = raw_min_p if raw_min_p is not None else modal_p
        max_p = raw_max_p if raw_max_p is not None else modal_p
        if min_p > max_p:
            rejected_rows.append({
                "commodity": canonical,
                "market": str(rec.get("market") or rec.get("apmc") or "").strip(),
                "reason": f"inverted_prices_min_{min_p}_gt_max_{max_p}",
            })
            logger.warning("[Agmarknet QualityGate] Rejected %s: inverted prices min=%.2f > max=%.2f", canonical, min_p, max_p)
            continue

        if not is_valid_commodity_price_bounds(canonical, min_price=min_p, modal_price=modal_p, max_price=max_p):
            rejected_rows.append({
                "commodity": canonical,
                "market": str(rec.get("market") or rec.get("apmc") or "").strip(),
                "reason": "out_of_commodity_price_bounds",
            })
            continue

        rec_state = str(rec.get("state") or state).strip() or state
        raw_market = str(rec.get("market") or rec.get("apmc") or f"{rec_state} APMC").strip()
        market = normalize_market_name(raw_market, fallback=f"{rec_state} APMC")
        district = normalize_district(rec.get("district"), fallback="Bengaluru Urban")
        raw_date = rec.get("arrival_date") or rec.get("created_at") or rec.get("date")
        arr_date = parse_arrival_date(raw_date, fallback=now.date()) or now.date()
        raw_variety = rec.get("variety") or rec.get("variety_name")
        norm_variety = normalize_variety(canonical, raw_variety)
        if norm_variety is None and not raw_variety and canonical == ARECA_NUT_COMMODITY_NAME:
            inferred = normalize_areca_variety(raw_comm)
            if inferred in ARECA_MALNAD_VARIETIES:
                norm_variety = inferred

        parsed_observations.append({
            "commodity": canonical,
            "variety": norm_variety,
            "state": rec_state,
            "market": market,
            "district": district,
            "arrival_date": arr_date,
            "modal": modal_p,
            "min": min_p,
            "max": max_p,
        })

    parsed_observations, quarantined_rows = _filter_outliers_iqr_mad(db=db, observations=parsed_observations)

    if not parsed_observations:
        existing_last_sync = _latest_live_sync_at(db, state=state)
        return {
            "live": False,
            "status": "no_valid_records",
            "key_configured": effective_key_configured,
            "state": state,
            "upstream_source": upstream_source,
            "records_fetched": len(records or []),
            "commodities_updated": 0,
            "synced_count": 0,
            "rejected_count": len(rejected_rows),
            "quarantined_count": len(quarantined_rows),
            "dropped_rows": (rejected_rows + quarantined_rows)[:25],
            "commodities": [],
            "last_synced_at": existing_last_sync.isoformat() if existing_last_sync else None,
            "data_source": LIVE_SOURCE_LABEL if existing_last_sync else NO_DATA_LABEL,
            "error": "No valid catalog observations remained after quality gate",
        }

    synced_comms_set = set()
    synced_count = 0
    try:
        aggregated_by_state = _deduplicate_and_upsert_observations(
            db=db,
            observations=parsed_observations,
            source=source,
            now=now,
            dedup_by_variety=dedup_by_variety,
        )
        for st, agg in aggregated_by_state.items():
            if should_update_ticker:
                _update_ticker_and_cache(db=db, state=st, aggregated_live=agg, now=now)
            for comm, entries in agg.items():
                synced_comms_set.add(comm)
                synced_count += len(entries)
        db.commit()
    except Exception as exc:
        logger.warning("[Agmarknet Ingest] DB upsert failed gracefully (rolled back): %s", exc)
        try:
            db.rollback()
        except Exception:
            pass
        existing_last_sync = _latest_live_sync_at(db, state=state)
        return {
            "live": False,
            "status": "db_error",
            "key_configured": effective_key_configured,
            "state": state,
            "upstream_source": upstream_source,
            "records_fetched": len(records or []),
            "commodities_updated": 0,
            "synced_count": 0,
            "rejected_count": len(rejected_rows),
            "quarantined_count": len(quarantined_rows),
            "dropped_rows": (rejected_rows + quarantined_rows)[:25],
            "commodities": [],
            "last_synced_at": existing_last_sync.isoformat() if existing_last_sync else None,
            "data_source": LIVE_SOURCE_LABEL if existing_last_sync else NO_DATA_LABEL,
            "error": str(exc),
        }

    synced_comms = sorted(synced_comms_set)
    latest_sync = _latest_live_sync_at(db, state=state) or (now if synced_count > 0 else None)

    return {
        "live": synced_count > 0 and source == LIVE_SOURCE_DB_VALUE,
        "status": "synced" if synced_count > 0 else "empty_records",
        "key_configured": effective_key_configured,
        "state": state,
        "source": source,
        "upstream_source": upstream_source,
        "records_fetched": len(records or []),
        "commodities_updated": len(synced_comms),
        "synced_count": synced_count,
        "rejected_count": len(rejected_rows),
        "quarantined_count": len(quarantined_rows),
        "dropped_rows": (rejected_rows + quarantined_rows)[:25],
        "commodities": synced_comms,
        "last_synced_at": latest_sync.isoformat() if latest_sync else None,
        "data_source": (
            CEDA_HISTORICAL_SOURCE_LABEL
            if source == CEDA_HISTORICAL_SOURCE_DB_VALUE and synced_count > 0
            else (LIVE_SOURCE_LABEL if (synced_count > 0 or latest_sync) else NO_DATA_LABEL)
        ),
        "error": None if (synced_count > 0 or parsed_observations) else "No catalog commodities matched upstream records",
    }


def _fetch_enam_trade_data(
    state: str,
    timeout: httpx.Timeout,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """
    Server-side fallback: fetch public state APMC daily trade rates from enam.gov.in
    when api.data.gov.in is unreachable from cloud hosts.
    """
    today_str = utc_now().strftime("%Y-%m-%d")
    form_payload = {
        "language": "en",
        "stateName": state.upper(),
        "apmcName": "-- Select APMCs --",
        "commodityName": "-- Select Commodity --",
        "fromDate": today_str,
        "toDate": today_str,
    }
    headers = {
        **AGMARKNET_REQUEST_HEADERS,
        "X-Requested-With": "XMLHttpRequest",
        "Referer": "https://enam.gov.in/web/dashboard/trade-data",
    }
    transport = build_ipv4_httpx_transport()
    client_kwargs: Dict[str, Any] = {"timeout": timeout, "headers": headers}
    if transport is not None:
        client_kwargs["transport"] = transport

    try:
        with _ipv4_only_socket_resolution():
            with httpx.Client(**client_kwargs) as client:
                resp = client.post(ENAM_TRADE_DATA_URL, data=form_payload)
                if resp.status_code != 200:
                    return [], f"enam.gov.in HTTP {resp.status_code}"
                payload = resp.json()
    except Exception as exc:
        return [], str(exc)

    raw_rows = []
    if isinstance(payload, dict):
        raw_rows = payload.get("data") or payload.get("records") or []
    elif isinstance(payload, list):
        raw_rows = payload

    normalized: List[Dict[str, Any]] = []
    for item in raw_rows:
        if not isinstance(item, dict):
            continue
        apmc_name = str(item.get("apmc") or item.get("market") or "").strip()
        comm_name = str(item.get("commodity") or "").strip()
        if not comm_name:
            continue
        normalized.append({
            "state": str(item.get("state") or state).strip() or state,
            "district": normalize_district(item.get("district") or apmc_name, fallback="Bengaluru Urban"),
            "market": apmc_name or f"{state} APMC",
            "commodity": comm_name,
            "arrival_date": item.get("created_at") or item.get("date") or item.get("arrival_date") or today_str,
            "min_price": item.get("min_price"),
            "max_price": item.get("max_price"),
            "modal_price": item.get("modal_price"),
        })

    if not normalized:
        return [], "enam.gov.in returned 0 trade records"
    return normalized, None


def fetch_and_sync_agmarknet_prices(
    db: Session,
    commodity_name: Optional[str] = None,
    state: str = "Karnataka",
    limit: int = 500,
    dedup_by_variety: bool = False,
    bypass_circuit_breaker: bool = False,
) -> Dict[str, Any]:
    """
    Fetch recent state APMC mandi prices from data.gov.in Agmarknet API in a single batch
    (filters[state]=<state>&limit=500) over forced IPv4 transport. If data.gov.in is unreachable
    (ConnectError / OSError / No route to host), opens a 30-minute circuit breaker and falls back
    to public e-NAM trade data before failing cleanly.
    """
    key_configured = config.has_data_gov()
    existing_last_sync = _latest_live_sync_at(db, state=state)

    if not key_configured:
        return {
            "live": False,
            "status": "no_api_key",
            "key_configured": False,
            "state": state,
            "records_fetched": 0,
            "commodities_updated": 0,
            "synced_count": 0,
            "last_synced_at": existing_last_sync.isoformat() if existing_last_sync else None,
            "data_source": LIVE_SOURCE_LABEL if existing_last_sync else NO_DATA_LABEL,
            "error": "DATA_GOV_API_KEY not configured",
            "reason": "DATA_GOV_API_KEY not configured",
            "commodities": [],
        }

    if not bypass_circuit_breaker and is_data_gov_circuit_open():
        cb_status = get_data_gov_circuit_status()
        return {
            "live": False,
            "status": "upstream_blocked",
            "key_configured": True,
            "state": state,
            "records_fetched": 0,
            "commodities_updated": 0,
            "synced_count": 0,
            "last_synced_at": existing_last_sync.isoformat() if existing_last_sync else None,
            "data_source": LIVE_SOURCE_LABEL if existing_last_sync else NO_DATA_LABEL,
            "circuit_breaker_open": True,
            "cooldown_remaining_seconds": cb_status["remaining_seconds"],
            "cooldown_until": cb_status["cooldown_until"],
            "error": f"api.data.gov.in circuit breaker active ({cb_status['last_error'] or 'network error'})",
            "reason": "upstream_blocked",
            "commodities": [],
        }

    target_url = _get_data_gov_base_url()
    params: Dict[str, Any] = {
        "api-key": config.DATA_GOV_API_KEY,
        "format": "json",
        "filters[state]": state,
        "limit": limit,
    }
    timeout = httpx.Timeout(connect=5.0, read=12.0, write=5.0, pool=5.0)
    transport = build_ipv4_httpx_transport()
    client_kwargs: Dict[str, Any] = {
        "timeout": timeout,
        "headers": AGMARKNET_REQUEST_HEADERS,
    }
    if transport is not None:
        client_kwargs["transport"] = transport

    payload: Any = None
    network_error: Optional[str] = None
    was_circuit_open = is_data_gov_circuit_open()

    try:
        with _ipv4_only_socket_resolution():
            with httpx.Client(**client_kwargs) as client:
                resp = client.get(target_url, params=params)
                if resp.status_code != 200:
                    err_msg = f"data.gov.in HTTP {resp.status_code}"
                    try:
                        err_body = resp.json()
                        if isinstance(err_body, dict) and (err_body.get("message") or err_body.get("error")):
                            err_msg = f"{err_msg}: {err_body.get('message') or err_body.get('error')}"
                    except Exception:
                        pass
                    logger.warning("[Agmarknet Sync] Upstream error for state=%s: %s", state, err_msg)
                    return {
                        "live": False,
                        "status": "upstream_error",
                        "key_configured": True,
                        "state": state,
                        "records_fetched": 0,
                        "commodities_updated": 0,
                        "synced_count": 0,
                        "last_synced_at": existing_last_sync.isoformat() if existing_last_sync else None,
                        "data_source": LIVE_SOURCE_LABEL if existing_last_sync else NO_DATA_LABEL,
                        "error": err_msg,
                        "reason": err_msg,
                        "commodities": [],
                    }
                payload = resp.json()
                reset_data_gov_circuit_breaker()
    except (httpx.ConnectError, httpx.TransportError, OSError) as exc:
        network_error = str(exc)
        activate_data_gov_circuit_breaker(reason=network_error)
        if not was_circuit_open:
            logger.warning("[Agmarknet Sync] data.gov.in network error for state=%s (%s); trying e-NAM fallback", state, exc)
    except Exception as exc:
        logger.warning("[Agmarknet Sync] Fetch failed for state=%s: %s", state, exc)
        return {
            "live": False,
            "status": "error",
            "key_configured": True,
            "state": state,
            "records_fetched": 0,
            "commodities_updated": 0,
            "synced_count": 0,
            "last_synced_at": existing_last_sync.isoformat() if existing_last_sync else None,
            "data_source": LIVE_SOURCE_LABEL if existing_last_sync else NO_DATA_LABEL,
            "error": str(exc),
            "reason": str(exc),
            "commodities": [],
        }

    # Fallback to e-NAM if data.gov.in hit a transport/network error (e.g. [Errno 113] No route to host)
    if network_error is not None:
        enam_records, enam_err = _fetch_enam_trade_data(state=state, timeout=timeout)
        if enam_records:
            res = ingest_agmarknet_records(
                db=db,
                records=enam_records,
                state=state,
                key_configured=True,
                upstream_source="enam.gov.in",
                dedup_by_variety=dedup_by_variety,
            )
            res["fallback_used"] = True
            res["data_gov_error"] = network_error
            return res

        combined_err = f"data.gov.in unreachable ({network_error}); e-NAM fallback failed ({enam_err})"
        if not was_circuit_open:
            logger.warning("[Agmarknet Sync] All live sources failed for state=%s: %s", state, combined_err)
        cb_status = get_data_gov_circuit_status()
        return {
            "live": False,
            "status": "upstream_blocked",
            "key_configured": True,
            "state": state,
            "records_fetched": 0,
            "commodities_updated": 0,
            "synced_count": 0,
            "last_synced_at": existing_last_sync.isoformat() if existing_last_sync else None,
            "data_source": LIVE_SOURCE_LABEL if existing_last_sync else NO_DATA_LABEL,
            "circuit_breaker_open": cb_status["open"],
            "cooldown_remaining_seconds": cb_status["remaining_seconds"],
            "cooldown_until": cb_status["cooldown_until"],
            "error": combined_err,
            "reason": "upstream_blocked",
            "commodities": [],
        }

    if isinstance(payload, dict) and (payload.get("status") == "error" or payload.get("error")):
        err_msg = str(payload.get("message") or payload.get("error") or "Upstream Agmarknet error")
        return {
            "live": False,
            "status": "upstream_error",
            "key_configured": True,
            "state": state,
            "records_fetched": 0,
            "commodities_updated": 0,
            "synced_count": 0,
            "last_synced_at": existing_last_sync.isoformat() if existing_last_sync else None,
            "data_source": LIVE_SOURCE_LABEL if existing_last_sync else NO_DATA_LABEL,
            "error": err_msg,
            "reason": err_msg,
            "commodities": [],
        }

    records = (payload.get("records") or []) if isinstance(payload, dict) else []
    if not records:
        err_msg = (
            str(payload.get("message") or "No records returned by data.gov.in (key may be activating or market closed)")
            if isinstance(payload, dict)
            else "No records returned"
        )
        return {
            "live": False,
            "status": "empty_records",
            "key_configured": True,
            "state": state,
            "records_fetched": 0,
            "commodities_updated": 0,
            "synced_count": 0,
            "last_synced_at": existing_last_sync.isoformat() if existing_last_sync else None,
            "data_source": LIVE_SOURCE_LABEL if existing_last_sync else NO_DATA_LABEL,
            "error": err_msg,
            "reason": "empty_records",
            "commodities": [],
        }

    return ingest_agmarknet_records(
        db=db,
        records=records,
        state=state,
        key_configured=True,
        upstream_source="data.gov.in",
        dedup_by_variety=dedup_by_variety,
    )


def sync_daily_delta(
    db: Session,
    state: str = "Karnataka",
    limit: int = 500,
    records: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Idempotent Agmarknet 2.0 daily delta ingestion service:
    - Normalizes Karnataka district & APMC spelling aliases
    - Enforces data quality gate (rejects non-positive / inverted prices + quarantines IQR/MAD outliers)
    - Upserts idempotently on (commodity, state, market_name, arrival_date, variety)
    - Updates last_synced_at & refreshes cached commodity/ticker summaries.
    - When `records` is omitted, attempts a live fetch on demand and returns structured status
      (`synced` vs `upstream_blocked`) instead of crashing.
    """
    if records is not None:
        res = ingest_agmarknet_records(
            db=db,
            records=records,
            state=state,
            upstream_source="agmarknet_daily_delta",
            source=LIVE_SOURCE_DB_VALUE,
            update_ticker=True,
            dedup_by_variety=True,
        )
    else:
        try:
            res = fetch_and_sync_agmarknet_prices(
                db=db,
                state=state,
                limit=limit,
                dedup_by_variety=True,
                bypass_circuit_breaker=True,
            )
        except Exception as exc:
            logger.warning("[Agmarknet DailySync] Live fetch failed gracefully for state=%s: %s", state, exc)
            existing_last_sync = _latest_live_sync_at(db, state=state)
            is_net_err = isinstance(exc, (httpx.ConnectError, httpx.TransportError, OSError))
            if is_net_err:
                activate_data_gov_circuit_breaker(reason=str(exc))
            cb_status = get_data_gov_circuit_status()
            status_val = "upstream_blocked" if is_net_err else "error"
            res = {
                "live": False,
                "status": status_val,
                "key_configured": config.has_data_gov(),
                "state": state,
                "records_fetched": 0,
                "commodities_updated": 0,
                "synced_count": 0,
                "last_synced_at": existing_last_sync.isoformat() if existing_last_sync else None,
                "data_source": LIVE_SOURCE_LABEL if existing_last_sync else NO_DATA_LABEL,
                "circuit_breaker_open": cb_status["open"],
                "cooldown_remaining_seconds": cb_status["remaining_seconds"],
                "cooldown_until": cb_status["cooldown_until"],
                "error": str(exc),
                "reason": status_val,
                "commodities": [],
            }

    synced_ok = res.get("error") is None or res.get("synced_count", 0) > 0
    status_val = res.get("status") or ("synced" if synced_ok else "upstream_blocked")
    return {
        "ok": synced_ok,
        "status": status_val,
        **res,
    }


def _extract_csv_reader(csv_text: str) -> Tuple[Optional[csv.DictReader], List[str]]:
    """Locate the header row in an Agmarknet CSV export (handling optional preamble/blank lines)."""
    lines = [ln for ln in (csv_text or "").splitlines() if ln.strip()]
    if not lines:
        return None, []
    header_idx = 0
    for idx, ln in enumerate(lines[:10]):
        low = ln.lower()
        if "commodity" in low and ("modal" in low or "price" in low):
            header_idx = idx
            break
    sliced = "\n".join(lines[header_idx:])
    reader = csv.DictReader(io.StringIO(sliced))
    return reader, list(reader.fieldnames or [])


def _pick_csv_field(norm_row: Dict[str, str], candidates: Tuple[str, ...], contains: Tuple[str, ...] = ()) -> str:
    for key in candidates:
        if key in norm_row and norm_row[key]:
            return norm_row[key]
    if contains:
        for k, v in norm_row.items():
            if v and all(c in k for c in contains):
                return v
    return ""


def import_agmarknet_csv(
    db: Session,
    csv_text: str,
    default_state: str = "Karnataka",
) -> Dict[str, Any]:
    """
    Parse official multi-year CSV data downloaded from agmarknet.gov.in and upsert real observations
    into MarketPriceHistory with source='agmarknet_official_csv'.
    """
    ensure_market_price_history_variety_column(db)
    reader, fieldnames = _extract_csv_reader(csv_text)
    if not reader or not fieldnames:
        raise ValueError("CSV file is empty or missing headers")

    norm_headers = [h.strip().lower() for h in fieldnames if h]
    has_commodity = any("commodity" in h for h in norm_headers)
    has_modal = any("modal" in h for h in norm_headers)
    if not has_commodity or not has_modal:
        raise ValueError("CSV must contain Commodity and Modal Price columns from Agmarknet")

    now = utc_now()
    skipped_count = 0
    parsed_observations: List[Dict[str, Any]] = []
    dates_seen: List[date] = []

    for row in reader:
        norm_row = {
            re.sub(r"\s+", " ", str(k).strip().lower()): (str(v).strip() if v is not None else "")
            for k, v in row.items()
            if k is not None
        }
        raw_comm = _pick_csv_field(norm_row, ("commodity", "commodity name"), ("commodity",))
        if not raw_comm:
            skipped_count += 1
            continue

        canonical = resolve_canonical_commodity(raw_comm)
        if not canonical:
            skipped_count += 1
            continue

        raw_modal = _pick_csv_field(
            norm_row,
            ("modal price (rs./quintal)", "modal_price", "modal price", "modal"),
            ("modal",),
        )
        modal_p = _parse_price(raw_modal)
        if modal_p is None:
            skipped_count += 1
            continue

        raw_min = _pick_csv_field(
            norm_row,
            ("min price (rs./quintal)", "min_price", "min price", "min"),
            ("min", "price"),
        )
        raw_max = _pick_csv_field(
            norm_row,
            ("max price (rs./quintal)", "max_price", "max price", "max"),
            ("max", "price"),
        )
        min_p = _parse_price(raw_min) or modal_p
        max_p = _parse_price(raw_max) or modal_p
        if min_p > max_p:
            min_p, max_p = max_p, min_p
        if not is_valid_commodity_price_bounds(canonical, min_price=min_p, modal_price=modal_p, max_price=max_p):
            skipped_count += 1
            continue

        raw_date = _pick_csv_field(
            norm_row,
            ("arrival date", "arrival_date", "price date", "reported date", "date"),
            ("date",),
        )
        arr_date = parse_arrival_date(raw_date)
        if arr_date is None:
            skipped_count += 1
            continue

        row_state = _pick_csv_field(norm_row, ("state", "state name"), ("state",)) or default_state
        row_state = row_state.strip() or default_state
        market = _pick_csv_field(norm_row, ("market", "market name", "apmc"), ("market",)) or f"{row_state} APMC"
        district = normalize_district(
            _pick_csv_field(norm_row, ("district", "district name"), ("district",)),
            fallback="Bengaluru Urban",
        )
        raw_csv_var = _pick_csv_field(norm_row, ("variety", "variety name"), ("variety",))
        norm_csv_var = normalize_variety(canonical, raw_csv_var)

        parsed_observations.append({
            "commodity": canonical,
            "variety": norm_csv_var,
            "state": row_state,
            "market": market,
            "district": district,
            "arrival_date": arr_date,
            "modal": modal_p,
            "min": min_p,
            "max": max_p,
        })
        dates_seen.append(arr_date)

    imported_count = 0
    imported_comms = set()
    if parsed_observations:
        aggregated_by_state = _deduplicate_and_upsert_observations(
            db=db,
            observations=parsed_observations,
            source=CSV_SOURCE_DB_VALUE,
            now=now,
        )
        for st, agg in aggregated_by_state.items():
            _update_ticker_and_cache(db=db, state=st, aggregated_live=agg, now=now)
            for comm, entries in agg.items():
                imported_comms.add(comm)
                imported_count += len(entries)
        db.commit()

    return {
        "success": True,
        "source": CSV_SOURCE_DB_VALUE,
        "imported_count": imported_count,
        "skipped_count": skipped_count,
        "commodities_count": len(imported_comms),
        "commodities": sorted(imported_comms),
        "date_range": {
            "min_date": min(dates_seen).isoformat() if dates_seen else None,
            "max_date": max(dates_seen).isoformat() if dates_seen else None,
        },
    }


def sync_if_stale(
    db: Session,
    state: str = "Karnataka",
    max_age_hours: int = LIVE_SYNC_FRESH_HOURS,
    max_age_days: int = NEON_FRESH_DAYS,
) -> Dict[str, Any]:
    """
    Run batch Agmarknet sync only when:
    - DATA_GOV_API_KEY is configured,
    - Neon PostgreSQL has no real rows within the last `max_age_days` (default 7 days),
    - No agmarknet_live row exists within `max_age_hours`, and
    - The 30-minute api.data.gov.in circuit breaker is not active.
    """
    if not config.has_data_gov():
        return {"live": False, "key_configured": False, "skipped": True, "reason": "no_api_key"}

    latest_sync = _latest_live_sync_at(db, state=state)
    if has_recent_neon_rows(db, state=state, days=max_age_days):
        return {
            "live": latest_sync is not None,
            "key_configured": True,
            "skipped": True,
            "reason": "fresh_neon_cache",
            "last_synced_at": latest_sync.isoformat() if latest_sync else None,
        }

    if latest_sync and latest_sync >= utc_now() - timedelta(hours=max_age_hours):
        return {
            "live": True,
            "key_configured": True,
            "skipped": True,
            "reason": "fresh_cache",
            "last_synced_at": latest_sync.isoformat(),
        }

    if is_data_gov_circuit_open():
        cb_status = get_data_gov_circuit_status()
        return {
            "live": False,
            "status": "upstream_blocked",
            "key_configured": True,
            "skipped": True,
            "reason": "upstream_blocked",
            "circuit_breaker_open": True,
            "cooldown_remaining_seconds": cb_status["remaining_seconds"],
            "cooldown_until": cb_status["cooldown_until"],
            "last_synced_at": latest_sync.isoformat() if latest_sync else None,
        }

    return fetch_and_sync_agmarknet_prices(db=db, state=state, limit=500)


def _compute_momentum_15d(
    daily_30d: List[Dict[str, Any]],
    unit: str = "quintal",
) -> Dict[str, Any]:
    """
    Compute real 15-day price momentum (pct_change_15d, high_15d, low_15d) and a
    Sell vs. Hold insight from where today's modal price sits in the 15-30 day range.
    """
    if not daily_30d:
        return {
            "has_data": False,
            "days_15d": 0,
            "days_30d": 0,
            "latest_date": None,
            "latest_modal": None,
            "pct_change_15d": None,
            "high_15d": None,
            "low_15d": None,
            "spread_15d": None,
            "high_30d": None,
            "low_30d": None,
            "range_position_pct": None,
            "signal": "awaiting_data",
            "action_label": "Awaiting Daily Data",
            "insight": "Sync live Agmarknet daily prices to compute 15-day price momentum and Sell/Hold guidance.",
        }

    window_15d = daily_30d[-15:]
    latest_pt = window_15d[-1]
    first_15d = window_15d[0]
    latest_modal = round(float(latest_pt["modal_price_inr"]), 1)

    modals_15d = [float(p["modal_price_inr"]) for p in window_15d]
    modals_30d = [float(p["modal_price_inr"]) for p in daily_30d]
    high_15d = round(max(modals_15d), 1)
    low_15d = round(min(modals_15d), 1)
    spread_15d = round(high_15d - low_15d, 1)
    high_30d = round(max(modals_30d), 1)
    low_30d = round(min(modals_30d), 1)

    base_15d = float(first_15d["modal_price_inr"])
    pct_change_15d = round(((latest_modal - base_15d) / base_15d) * 100, 1) if (len(window_15d) >= 2 and base_15d > 0) else 0.0

    span_30d = high_30d - low_30d
    range_pos = round(((latest_modal - low_30d) / span_30d) * 100, 1) if span_30d > 0 else 50.0

    if len(daily_30d) < 2:
        signal = "tracking"
        action_label = "Building Daily Trend"
        insight = (
            f"Latest modal rate is ₹{latest_modal:,.0f}/{unit} on {latest_pt['date']}. "
            "Hold vs. Sell momentum activates once 2+ daily trading dates are recorded."
        )
    elif range_pos >= 75.0 or (pct_change_15d >= 3.0 and range_pos >= 65.0):
        signal = "sell"
        action_label = "Favorable to Sell"
        insight = (
            f"Today's modal price (₹{latest_modal:,.0f}/{unit}) is in the upper {range_pos:.0f}% of the "
            f"{len(daily_30d)}-day range (₹{low_30d:,.0f}–₹{high_30d:,.0f}) with {pct_change_15d:+.1f}% 15-day momentum — "
            "strong window to sell graded lots at top-paying APMCs."
        )
    elif range_pos <= 30.0 or (pct_change_15d <= -3.0 and range_pos <= 40.0):
        signal = "hold"
        action_label = "Hold if Storable"
        insight = (
            f"Today's modal price (₹{latest_modal:,.0f}/{unit}) is in the lower {range_pos:.0f}% of the "
            f"{len(daily_30d)}-day range (₹{low_30d:,.0f}–₹{high_30d:,.0f}) ({pct_change_15d:+.1f}% over 15D) — "
            "consider holding dry, storable produce for a market rebound."
        )
    else:
        signal = "neutral"
        action_label = "Sell Gradually / Watch"
        insight = (
            f"Today's modal price (₹{latest_modal:,.0f}/{unit}) sits mid-range ({range_pos:.0f}% of "
            f"₹{low_30d:,.0f}–₹{high_30d:,.0f}, {pct_change_15d:+.1f}% over 15D) — stagger sales to higher-bidding APMCs."
        )

    return {
        "has_data": True,
        "days_15d": len(window_15d),
        "days_30d": len(daily_30d),
        "latest_date": latest_pt["date"],
        "latest_modal": latest_modal,
        "pct_change_15d": pct_change_15d,
        "high_15d": high_15d,
        "low_15d": low_15d,
        "spread_15d": spread_15d,
        "high_30d": high_30d,
        "low_30d": low_30d,
        "range_position_pct": range_pos,
        "signal": signal,
        "action_label": action_label,
        "insight": insight,
    }


def _compute_available_varieties(
    canonical: str,
    rows: Sequence[models.MarketPriceHistory],
    ref_median: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Build variety breakdown summary (all 10 Malnad varieties for Areca Nut + any reported varieties)."""
    effective_median = ref_median if ref_median is not None else _compute_trailing_1y_median(rows)
    grouped: Dict[str, List[Tuple[models.MarketPriceHistory, Tuple[float, float, float]]]] = {}
    for r in rows:
        norm_v = normalize_variety(canonical, getattr(r, "variety", None))
        if not norm_v:
            continue
        sanitized = _sanitize_commodity_prices(
            canonical, r.min_price_inr, r.modal_price_inr, r.max_price_inr, ref_median=effective_median
        )
        if sanitized is None:
            continue
        grouped.setdefault(norm_v, []).append((r, sanitized))

    ordered_names: List[str] = []
    if canonical == ARECA_NUT_COMMODITY_NAME:
        ordered_names.extend(ARECA_MALNAD_VARIETIES)
    for name in sorted(grouped.keys()):
        if name not in ordered_names:
            ordered_names.append(name)

    out: List[Dict[str, Any]] = []
    for var_name in ordered_names:
        v_items = grouped.get(var_name) or []
        if not v_items:
            if canonical == ARECA_NUT_COMMODITY_NAME:
                out.append({
                    "variety": var_name,
                    "has_data": False,
                    "min_price": None,
                    "max_price": None,
                    "modal_price": None,
                    "latest_date": None,
                    "top_market": None,
                    "market_count": 0,
                    "observations_count": 0,
                })
            continue
        latest_d = max(r.arrival_date for r, _ in v_items)
        latest_items = [(r, prices) for r, prices in v_items if r.arrival_date == latest_d]
        modal_p = round(sum(prices[1] for _, prices in latest_items) / len(latest_items), 1)
        min_p = round(min(prices[0] for _, prices in latest_items), 1)
        max_p = round(max(prices[2] for _, prices in latest_items), 1)
        top_r, _ = max(latest_items, key=lambda item: item[1][1])
        out.append({
            "variety": var_name,
            "has_data": True,
            "min_price": min_p,
            "max_price": max_p,
            "modal_price": modal_p,
            "latest_date": latest_d.isoformat(),
            "top_market": top_r.market_name,
            "market_count": len({r.market_name for r, _ in latest_items}),
            "observations_count": len(v_items),
        })
    return out


def _clean_rows_with_sanitized_prices(
    canonical: str,
    raw_rows: Sequence[models.MarketPriceHistory],
    ref_median: Optional[float] = None,
) -> List[Tuple[models.MarketPriceHistory, Tuple[float, float, float]]]:
    """Filter out rows with invalid/outlier modal prices and sanitize extreme min/max spikes using relative 1Y median."""
    effective_median = ref_median if ref_median is not None else _compute_trailing_1y_median(raw_rows)
    cleaned: List[Tuple[models.MarketPriceHistory, Tuple[float, float, float]]] = []
    for r in raw_rows:
        sanitized = _sanitize_commodity_prices(
            canonical, r.min_price_inr, r.modal_price_inr, r.max_price_inr, ref_median=effective_median
        )
        if sanitized is not None:
            cleaned.append((r, sanitized))
    return cleaned


_UNSET: Any = object()


def _prefer_price_row(
    cand_is_live: bool,
    cand_recorded_at: Optional[datetime],
    prev_is_live: bool,
    prev_recorded_at: Optional[datetime],
) -> bool:
    """Prefer live sources over historical/CSV; break ties by newest recorded_at."""
    if cand_is_live != prev_is_live:
        return cand_is_live
    if cand_recorded_at and prev_recorded_at:
        return cand_recorded_at > prev_recorded_at
    return bool(cand_recorded_at) and not bool(prev_recorded_at)


def _sql_median_modal_price(
    db: Session,
    filters: Sequence[Any],
    max_d: date,
) -> Optional[float]:
    """Compute trailing 1-year median modal_price_inr in SQL (<=2 scalar rows fetched) on Postgres & SQLite."""
    cutoff_1y = max_d - timedelta(days=365)
    cnt_1y = (
        db.query(func.count(models.MarketPriceHistory.id))
        .filter(*filters, models.MarketPriceHistory.arrival_date >= cutoff_1y)
        .scalar()
    ) or 0
    if cnt_1y >= 3:
        med_filters = [*filters, models.MarketPriceHistory.arrival_date >= cutoff_1y]
        cnt = int(cnt_1y)
    else:
        total_cnt = (
            db.query(func.count(models.MarketPriceHistory.id))
            .filter(*filters)
            .scalar()
        ) or 0
        if total_cnt < 3:
            return None
        med_filters = list(filters)
        cnt = int(total_cnt)

    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "postgresql":
        val = (
            db.query(
                func.percentile_cont(0.5).within_group(
                    models.MarketPriceHistory.modal_price_inr
                )
            )
            .filter(*med_filters)
            .scalar()
        )
        return float(val) if val is not None and float(val) > 0 else None

    offset = (cnt - 1) // 2
    limit = 2 if cnt % 2 == 0 else 1
    mid_vals = [
        float(r[0])
        for r in (
            db.query(models.MarketPriceHistory.modal_price_inr)
            .filter(*med_filters)
            .order_by(models.MarketPriceHistory.modal_price_inr.asc())
            .offset(offset)
            .limit(limit)
            .all()
        )
        if r[0] is not None
    ]
    if not mid_vals:
        return None
    med = sum(mid_vals) / len(mid_vals)
    return float(med) if med > 0 else None


def _build_safe_price_exprs(ref_median: Optional[float]) -> Tuple[Any, Any]:
    """SQL CASE expressions matching _sanitize_commodity_prices min/max clerical typo guards."""
    col_min = models.MarketPriceHistory.min_price_inr
    col_modal = models.MarketPriceHistory.modal_price_inr
    col_max = models.MarketPriceHistory.max_price_inr

    min_cond = (
        (col_min > 0)
        & (col_min >= col_modal * OUTLIER_MIN_RATIO)
        & (col_min <= col_modal * OUTLIER_MAX_RATIO)
    )
    max_cond = (col_max > 0) & (col_max <= col_modal * OUTLIER_MAX_RATIO)
    if ref_median is not None and ref_median > 0:
        upper = ref_median * OUTLIER_MAX_RATIO
        lower = ref_median * OUTLIER_MIN_RATIO
        min_cond = min_cond & (col_min >= lower) & (col_min <= upper)
        max_cond = max_cond & (col_max >= lower) & (col_max <= upper)

    safe_min_expr = case((min_cond, col_min), else_=col_modal)
    safe_max_expr = case((max_cond, col_max), else_=col_modal)
    return safe_min_expr, safe_max_expr


def _live_label_for_source(source: Optional[str]) -> str:
    if source == KRAMA_SOURCE_DB_VALUE:
        return KRAMA_SOURCE_LABEL
    return LIVE_SOURCE_LABEL


def get_market_price_history_series(
    db: Session,
    commodity_name: str,
    state: str = "Karnataka",
    years: int = 6,
    sync_live: Optional[bool] = None,
    variety: Optional[str] = None,
    state_live_at: Any = _UNSET,
    include_forecast: bool = True,
) -> Dict[str, Any]:
    """
    Return 100% real recorded APMC price series and latest cross-mandi observations from
    MarketPriceHistory (source in ('agmarknet_live', 'krama_daily', 'agmarknet_official_csv', 'ceda_agmarknet_historical')).
    Supports optional `variety` filtering (e.g. Malnad Areca Nut varieties) with fallback to overall
    commodity rates for mandis that do not report sub-varieties.
    Never generates or seeds synthetic trajectories.

    Uses SQL GROUP BY arrival_date / (year, month) for historical series and SQL aggregates for
    variety metadata and trailing median outlier guards; only fetches a date-bounded recent window
    (latest_date - 45 days) for latest_mandis, available_varieties, and daily_30d.
    """
    ensure_market_price_history_variety_column(db)
    canonical = resolve_canonical_commodity(commodity_name)
    cat_entry = find_catalog_entry(canonical) or find_catalog_entry(commodity_name)
    if cat_entry:
        canonical = cat_entry["name"]

    if sync_live is True:
        fetch_and_sync_agmarknet_prices(db, state=state, limit=500)

    db_names = _commodity_db_names(canonical)
    base_filters: List[Any] = [
        models.MarketPriceHistory.commodity.in_(db_names),
        models.MarketPriceHistory.state == state,
        models.MarketPriceHistory.source.in_(REAL_SOURCES),
    ]
    is_paddy_comm = canonical in PADDY_DB_NAMES or "paddy" in str(canonical or "").lower()
    if is_paddy_comm:
        base_filters.extend([
            models.MarketPriceHistory.modal_price_inr >= PADDY_MIN_PRICE_INR,
            models.MarketPriceHistory.modal_price_inr <= PADDY_MAX_PRICE_INR,
            models.MarketPriceHistory.min_price_inr >= PADDY_MIN_PRICE_INR,
            models.MarketPriceHistory.max_price_inr <= PADDY_MAX_PRICE_INR,
        ])
    else:
        base_filters.append(models.MarketPriceHistory.modal_price_inr > 0)

    selected_variety = normalize_variety(canonical, variety)
    unit_val = cat_entry.get("unit", "quintal") if cat_entry else "quintal"

    # Query 1: single scalar MAX(arrival_date)
    max_date_val: Optional[date] = (
        db.query(func.max(models.MarketPriceHistory.arrival_date))
        .filter(*base_filters)
        .scalar()
    )

    if max_date_val is None:
        if state_live_at is _UNSET:
            resolved_state_live_at, state_live_source = _latest_live_sync_meta(db, state=state)
        else:
            resolved_state_live_at = state_live_at
            state_live_source = None
            if resolved_state_live_at is not None:
                _, state_live_source = _latest_live_sync_meta(db, state=state)

        has_live_sync = resolved_state_live_at is not None
        data_source_label = _live_label_for_source(state_live_source) if has_live_sync else NO_DATA_LABEL
        empty_varieties: List[Dict[str, Any]] = []
        if canonical == ARECA_NUT_COMMODITY_NAME:
            empty_varieties = [
                {
                    "variety": var_name,
                    "has_data": False,
                    "min_price": None,
                    "max_price": None,
                    "modal_price": None,
                    "latest_date": None,
                    "top_market": None,
                    "market_count": 0,
                    "observations_count": 0,
                }
                for var_name in ARECA_MALNAD_VARIETIES
            ]
        staleness = compute_staleness_meta(None)
        empty_fc = (
            compute_commodity_price_forecast(
                commodity_name=canonical,
                state=state,
                live_modal_price=None,
                live_min_price=None,
                live_max_price=None,
                latest_date_str=None,
                monthly_history=[],
                modal_series=None,
                unit=unit_val,
                cat_entry=cat_entry,
                variety=selected_variety,
            )
            if include_forecast
            else {}
        )
        return {
            "commodity": canonical,
            "state": state,
            "selected_variety": selected_variety,
            "variety_fallback_used": False,
            "available_varieties": empty_varieties,
            "market_name": None,
            "data_source": data_source_label,
            "has_live_sync": has_live_sync,
            "has_real_data": False,
            "last_synced_at": resolved_state_live_at.isoformat() if resolved_state_live_at else None,
            "first_recorded_date": None,
            "latest_recorded_date": None,
            "latest_rate_date": staleness["latest_rate_date"],
            "data_age_days": staleness["data_age_days"],
            "is_stale": staleness["is_stale"],
            "stale_warning": staleness["stale_warning"],
            "recorded_dates_count": 0,
            "tracking_notice": (
                f"No Agmarknet records synced yet for {canonical} in {state} — "
                "daily mandi prices are recorded automatically once synced."
            ),
            "latest_mandi_rates": [],
            "latest_mandis": [],
            "daily_30d": [],
            "momentum_15d": _compute_momentum_15d([], unit=unit_val),
            "history": [],
            "monthly_history": [],
            "price_forecast": empty_fc,
            "forecast_15d": empty_fc.get("forecast_15d"),
            "forecast_30d": empty_fc.get("forecast_30d"),
            "forecast_90d": empty_fc.get("forecast_90d"),
            "seasonal_peak_months": empty_fc.get("seasonal_peak_months") or [],
            "historical_percentile": empty_fc.get("historical_percentile"),
            "hold_sell_advisory": empty_fc.get("hold_sell_advisory"),
        }

    # Year window pushdown
    if years:
        min_date_bound = date(max_date_val.year - years + 1, 1, 1)
        window_filters: List[Any] = [
            *base_filters,
            models.MarketPriceHistory.arrival_date >= min_date_bound,
        ]
    else:
        window_filters = list(base_filters)

    # Query 2: SQL GROUP BY variety (typically 1-20 rows total, never full scan into Python)
    var_agg_rows = (
        db.query(
            models.MarketPriceHistory.variety,
            func.count(models.MarketPriceHistory.id),
            func.max(models.MarketPriceHistory.arrival_date),
            func.avg(models.MarketPriceHistory.modal_price_inr),
        )
        .filter(*window_filters)
        .group_by(models.MarketPriceHistory.variety)
        .all()
    )

    raw_vars_by_norm: Dict[str, List[str]] = {}
    var_raw_meta: Dict[Optional[str], Tuple[int, Optional[date], float]] = {}
    var_stats_by_norm: Dict[str, Tuple[int, date, float]] = {}
    var_cache: Dict[Optional[str], Optional[str]] = {}
    dist_cache: Dict[Optional[str], str] = {}

    for raw_v, cnt_v, max_d_v, avg_v in var_agg_rows:
        cnt_int = int(cnt_v or 0)
        avg_flt = float(avg_v or 0.0)
        var_raw_meta[raw_v] = (cnt_int, max_d_v, avg_flt)
        if raw_v in var_cache:
            norm_v = var_cache[raw_v]
        else:
            norm_v = normalize_variety(canonical, raw_v)
            var_cache[raw_v] = norm_v
        if norm_v is not None:
            raw_vars_by_norm.setdefault(norm_v, []).append(raw_v)
            if max_d_v is not None and avg_flt > 0:
                prev_stat = var_stats_by_norm.get(norm_v)
                if prev_stat is None:
                    var_stats_by_norm[norm_v] = (cnt_int, max_d_v, avg_flt * cnt_int)
                else:
                    var_stats_by_norm[norm_v] = (
                        prev_stat[0] + cnt_int,
                        max(prev_stat[1], max_d_v),
                        prev_stat[2] + avg_flt * cnt_int,
                    )

    matched_raw_vars = raw_vars_by_norm.get(selected_variety, []) if selected_variety else []
    variety_fallback_used = bool(selected_variety and not matched_raw_vars and var_agg_rows)

    stats_filters: List[Any] = list(window_filters)
    if selected_variety and matched_raw_vars:
        stats_filters.append(models.MarketPriceHistory.variety.in_(matched_raw_vars))
    elif len(var_stats_by_norm) >= 2:
        var_weighted_avgs = {
            k: (v_sum / v_cnt)
            for k, (v_cnt, _v_max_d, v_sum) in var_stats_by_norm.items()
            if v_cnt > 0 and v_sum > 0
        }
        if (
            len(var_weighted_avgs) >= 2
            and min(var_weighted_avgs.values()) > 0
            and (max(var_weighted_avgs.values()) / min(var_weighted_avgs.values())) > 1.5
        ):
            dom_var = max(
                var_weighted_avgs.keys(),
                key=lambda k: (var_stats_by_norm[k][0], var_stats_by_norm[k][1], var_weighted_avgs[k]),
            )
            dom_avg = var_weighted_avgs[dom_var]
            stats_filters.append(
                models.MarketPriceHistory.modal_price_inr.between(0.6 * dom_avg, 1.6 * dom_avg)
            )

    # Query 3: trailing 1-year median modal price computed in SQL (<= 2 scalar rows fetched)
    ref_median = _sql_median_modal_price(db, stats_filters, max_date_val)
    if ref_median is not None and ref_median > 0:
        stats_filters.append(
            models.MarketPriceHistory.modal_price_inr.between(
                ref_median * OUTLIER_MIN_RATIO,
                ref_median * OUTLIER_MAX_RATIO,
            )
        )
    safe_min_expr, safe_max_expr = _build_safe_price_exprs(ref_median)

    # Query 4: SQL GROUP BY arrival_date for daily history (~2,017 rows max instead of 73,444)
    daily_agg_rows = (
        db.query(
            models.MarketPriceHistory.arrival_date,
            func.avg(models.MarketPriceHistory.modal_price_inr),
            func.min(safe_min_expr),
            func.max(safe_max_expr),
            func.count(func.distinct(models.MarketPriceHistory.market_name)),
            func.max(case((models.MarketPriceHistory.source.in_(LIVE_SOURCES), 1), else_=0)),
            func.max(case((models.MarketPriceHistory.source == KRAMA_SOURCE_DB_VALUE, 1), else_=0)),
            func.max(case((models.MarketPriceHistory.source == LIVE_SOURCE_DB_VALUE, 1), else_=0)),
            func.max(case((models.MarketPriceHistory.source == CSV_SOURCE_DB_VALUE, 1), else_=0)),
            func.max(case((models.MarketPriceHistory.source == CEDA_HISTORICAL_SOURCE_DB_VALUE, 1), else_=0)),
            func.max(models.MarketPriceHistory.recorded_at),
        )
        .filter(*stats_filters)
        .group_by(models.MarketPriceHistory.arrival_date)
        .order_by(models.MarketPriceHistory.arrival_date.asc())
        .all()
    )

    # Query 5: SQL GROUP BY year, month for monthly_history (~72 rows max)
    monthly_agg_rows = (
        db.query(
            models.MarketPriceHistory.year,
            models.MarketPriceHistory.month,
            func.avg(models.MarketPriceHistory.modal_price_inr),
            func.min(safe_min_expr),
            func.max(safe_max_expr),
            func.count(models.MarketPriceHistory.id),
        )
        .filter(*stats_filters)
        .group_by(models.MarketPriceHistory.year, models.MarketPriceHistory.month)
        .order_by(
            models.MarketPriceHistory.year.asc(),
            models.MarketPriceHistory.month.asc(),
        )
        .all()
    )

    monthly_history: List[Dict[str, Any]] = []
    for yr, mo, m_avg, m_min, m_max, m_obs in monthly_agg_rows:
        yr_i = int(yr)
        mo_i = int(mo)
        m_name = MONTH_NAMES[mo_i - 1]
        min_v = float(m_min) if m_min is not None else float(m_avg or 0.0)
        max_v = float(m_max) if m_max is not None else float(m_avg or 0.0)
        if min_v > max_v:
            min_v, max_v = max_v, min_v
        monthly_history.append({
            "year": yr_i,
            "month": mo_i,
            "month_name": m_name,
            "label": f"{m_name} '{str(yr_i)[2:]}",
            "modal_price_inr": round(float(m_avg or 0.0), 1),
            "min_price_inr": round(min_v, 1),
            "max_price_inr": round(max_v, 1),
            "observations": int(m_obs or 0),
        })

    # Determine commodity latest live metadata (1 scalar row via index)
    has_commodity_live = any(bool(r[5]) for r in daily_agg_rows)
    has_csv_data = any(bool(r[8]) for r in daily_agg_rows)
    has_ceda_data = any(bool(r[9]) for r in daily_agg_rows)
    latest_recorded_at: Optional[datetime] = None
    for r in daily_agg_rows:
        rec = r[10]
        if rec and (latest_recorded_at is None or rec > latest_recorded_at):
            latest_recorded_at = rec

    commodity_latest_live_source: Optional[str] = None
    if has_commodity_live:
        _, commodity_latest_live_source = _latest_live_sync_meta(
            db=db,
            state=state,
            commodities=db_names,
        )

    sorted_dates: List[date] = [r[0] for r in daily_agg_rows]
    first_recorded_date = sorted_dates[0].isoformat() if sorted_dates else None
    latest_recorded_date = sorted_dates[-1].isoformat() if sorted_dates else None
    latest_d = sorted_dates[-1] if sorted_dates else None

    # Query 6: Date-bounded recent window (latest_date - 45 days) for latest_mandis,
    # latest_mandi_rates, top-market metadata on recent dates, and available_varieties latest stats.
    CleanRow = Tuple[date, str, str, Optional[str], float, float, float, str, Optional[datetime], bool]
    live_sources_set = set(LIVE_SOURCES)
    recent_clean_all: List[CleanRow] = []
    if latest_d is not None:
        recent_cutoff = latest_d - timedelta(days=45)
        older_var_clauses = [
            (models.MarketPriceHistory.variety == raw_v)
            & (models.MarketPriceHistory.arrival_date == v_max_d)
            for raw_v, (_cnt, v_max_d, _avg) in var_raw_meta.items()
            if v_max_d is not None and v_max_d < recent_cutoff
        ]
        if older_var_clauses:
            recent_date_filter = or_(
                models.MarketPriceHistory.arrival_date >= recent_cutoff,
                *older_var_clauses,
            )
        else:
            recent_date_filter = models.MarketPriceHistory.arrival_date >= recent_cutoff

        recent_tuples = (
            db.query(
                models.MarketPriceHistory.arrival_date,
                models.MarketPriceHistory.market_name,
                models.MarketPriceHistory.district,
                models.MarketPriceHistory.variety,
                models.MarketPriceHistory.min_price_inr,
                models.MarketPriceHistory.modal_price_inr,
                models.MarketPriceHistory.max_price_inr,
                models.MarketPriceHistory.source,
                models.MarketPriceHistory.recorded_at,
            )
            .filter(*window_filters, recent_date_filter)
            .all()
        )
        for row in recent_tuples:
            arr_d, mkt_name, raw_dist, raw_var, raw_min, raw_modal, raw_max, src, rec_at = row
            sanitized = _sanitize_commodity_prices(
                canonical, raw_min, raw_modal, raw_max, ref_median=ref_median
            )
            if sanitized is None:
                continue
            if raw_var in var_cache:
                norm_v = var_cache[raw_var]
            else:
                norm_v = normalize_variety(canonical, raw_var)
                var_cache[raw_v] = norm_v
            if raw_dist in dist_cache:
                dist_norm = dist_cache[raw_dist]
            else:
                dist_norm = normalize_district(raw_dist, fallback="")
                dist_cache[raw_dist] = dist_norm
            recent_clean_all.append((
                arr_d,
                mkt_name,
                dist_norm,
                norm_v,
                sanitized[0],
                sanitized[1],
                sanitized[2],
                src,
                rec_at,
                src in live_sources_set,
            ))

    # Build available_varieties using full-window SQL observation counts + latest-date stats from recent_clean_all
    recent_by_norm_var: Dict[str, List[CleanRow]] = {}
    for item in recent_clean_all:
        if item[3] is not None:
            recent_by_norm_var.setdefault(item[3], []).append(item)

    ordered_var_names: List[str] = []
    if canonical == ARECA_NUT_COMMODITY_NAME:
        ordered_var_names.extend(ARECA_MALNAD_VARIETIES)
    for name in sorted(set(raw_vars_by_norm.keys()) | set(recent_by_norm_var.keys())):
        if name not in ordered_var_names:
            ordered_var_names.append(name)

    available_varieties: List[Dict[str, Any]] = []
    for var_name in ordered_var_names:
        v_items = recent_by_norm_var.get(var_name) or []
        if not v_items:
            if canonical == ARECA_NUT_COMMODITY_NAME:
                available_varieties.append({
                    "variety": var_name,
                    "has_data": False,
                    "min_price": None,
                    "max_price": None,
                    "modal_price": None,
                    "latest_date": None,
                    "top_market": None,
                    "market_count": 0,
                    "observations_count": 0,
                })
            continue
        latest_d_v = max(item[0] for item in v_items)
        latest_items = [item for item in v_items if item[0] == latest_d_v]
        modal_p = round(sum(item[5] for item in latest_items) / len(latest_items), 1)
        min_p = round(min(item[4] for item in latest_items), 1)
        max_p = round(max(item[6] for item in latest_items), 1)
        top_item = max(latest_items, key=lambda item: item[5])
        full_cnt = sum(
            var_raw_meta.get(raw_v, (0, None, 0.0))[0]
            for raw_v in raw_vars_by_norm.get(var_name, [])
        ) or len(v_items)
        available_varieties.append({
            "variety": var_name,
            "has_data": True,
            "min_price": min_p,
            "max_price": max_p,
            "modal_price": modal_p,
            "latest_date": latest_d_v.isoformat(),
            "top_market": top_item[1],
            "market_count": len({item[1] for item in latest_items}),
            "observations_count": full_cnt,
        })

    # Recent top-market metadata per arrival_date (for recent history entries)
    top_mkt_by_date: Dict[date, CleanRow] = {}
    recent_stats_rows: List[CleanRow] = []
    fallback_mandi_latest: List[CleanRow] = []
    if selected_variety and not variety_fallback_used:
        matched_recent = recent_by_norm_var.get(selected_variety) or []
        recent_stats_rows = matched_recent
        matched_markets = {r[1] for r in matched_recent}
        markets_with_any_variety = {r[1] for r in recent_clean_all if r[3] is not None}
        untagged_by_market: Dict[str, CleanRow] = {}
        for r in recent_clean_all:
            if (
                r[3] is None
                and r[1] not in matched_markets
                and r[1] not in markets_with_any_variety
            ):
                prev_r = untagged_by_market.get(r[1])
                if prev_r is None or r[0] > prev_r[0] or (
                    r[0] == prev_r[0] and _prefer_price_row(r[9], r[8], prev_r[9], prev_r[8])
                ):
                    untagged_by_market[r[1]] = r
        fallback_mandi_latest = sorted(
            untagged_by_market.values(),
            key=lambda x: x[5],
            reverse=True,
        )
    else:
        recent_stats_rows = recent_clean_all
        if len(var_stats_by_norm) >= 2:
            var_weighted_avgs = {
                k: (v_sum / v_cnt)
                for k, (v_cnt, _v_max_d, v_sum) in var_stats_by_norm.items()
                if v_cnt > 0 and v_sum > 0
            }
            if (
                len(var_weighted_avgs) >= 2
                and min(var_weighted_avgs.values()) > 0
                and (max(var_weighted_avgs.values()) / min(var_weighted_avgs.values())) > 1.5
            ):
                dom_var = max(
                    var_weighted_avgs.keys(),
                    key=lambda k: (var_stats_by_norm[k][0], var_stats_by_norm[k][1], var_weighted_avgs[k]),
                )
                dom_avg = var_weighted_avgs[dom_var]
                low_b = 0.6 * dom_avg
                high_b = 1.6 * dom_avg
                clustered_recent = [r for r in recent_clean_all if low_b <= r[5] <= high_b]
                if clustered_recent:
                    recent_stats_rows = clustered_recent

    for r in recent_stats_rows:
        prev_t = top_mkt_by_date.get(r[0])
        if prev_t is None or r[5] > prev_t[5]:
            top_mkt_by_date[r[0]] = r

    # Build daily history list from SQL GROUP BY arrival_date rows (~2,017 dicts max)
    history: List[Dict[str, Any]] = []
    for d, modal_avg_raw, min_raw, max_raw, mkt_cnt, b_live, b_krama, b_agm_live, b_csv, _b_ceda, b_rec_at in daily_agg_rows:
        modal_avg = round(float(modal_avg_raw or 0.0), 1)
        min_val = round(float(min_raw if min_raw is not None else modal_avg), 1)
        max_val = round(float(max_raw if max_raw is not None else modal_avg), 1)
        if min_val > max_val:
            min_val, max_val = max_val, min_val
        m_name = MONTH_NAMES[d.month - 1]
        if b_krama and not b_agm_live:
            rep_source = KRAMA_SOURCE_DB_VALUE
        elif b_live:
            rep_source = commodity_latest_live_source or LIVE_SOURCE_DB_VALUE
        elif b_csv:
            rep_source = CSV_SOURCE_DB_VALUE
        else:
            rep_source = CEDA_HISTORICAL_SOURCE_DB_VALUE
        top_r = top_mkt_by_date.get(d)
        history.append({
            "date": d.isoformat(),
            "label": d.strftime("%d %b %y"),
            "short_label": d.strftime("%d %b"),
            "display_date": d.strftime("%d %b %Y"),
            "year": d.year,
            "month": d.month,
            "month_name": m_name,
            "modal_price_inr": modal_avg,
            "min_price_inr": min_val,
            "max_price_inr": max_val,
            "avg_price": modal_avg,
            "market_count": int(mkt_cnt or 0),
            "market_name": top_r[1] if top_r else None,
            "district": top_r[2] if top_r else "",
            "variety": top_r[3] if top_r else selected_variety,
            "source": rep_source,
            "recorded_at": (top_r[8].isoformat() if top_r and top_r[8] else (b_rec_at.isoformat() if b_rec_at else None)),
        })

    # Latest cross-mandi comparison from the 14-day window within recent_stats_rows
    latest_mandi_rates: List[Dict[str, Any]] = []
    if latest_d is not None:
        recent_window_start = latest_d - timedelta(days=14)
        market_latest_date: Dict[str, date] = {}
        market_latest_rows: Dict[str, List[CleanRow]] = {}
        for b in recent_stats_rows:
            if b[0] < recent_window_start:
                continue
            prev_d = market_latest_date.get(b[1])
            if prev_d is None or b[0] > prev_d:
                market_latest_date[b[1]] = b[0]
                market_latest_rows[b[1]] = [b]
            elif b[0] == prev_d:
                market_latest_rows[b[1]].append(b)

        aggregated_mandis: List[Dict[str, Any]] = []
        for mkt_name, m_rows in market_latest_rows.items():
            per_var: Dict[str, CleanRow] = {}
            for b in m_rows:
                v_key = b[3] or ""
                prev_b = per_var.get(v_key)
                if prev_b is None or _prefer_price_row(b[9], b[8], prev_b[9], prev_b[8]):
                    per_var[v_key] = b
            chosen_m = list(per_var.values())
            if not selected_variety and len(chosen_m) >= 2:
                m_modals = [x[5] for x in chosen_m]
                m_med = float(statistics.median(m_modals)) if m_modals else 0.0
                if m_med > 0 and max(m_modals) / max(1.0, min(m_modals)) > 1.5:
                    top_p = max(m_modals)
                    low_b = 0.6 * top_p
                    high_b = 1.6 * top_p
                    clustered_m = [x for x in chosen_m if low_b <= x[5] <= high_b]
                    if clustered_m:
                        chosen_m = clustered_m
            avg_m = round(sum(x[5] for x in chosen_m) / len(chosen_m), 1)
            min_m = round(min(x[4] for x in chosen_m), 1)
            max_m = round(max(x[6] for x in chosen_m), 1)
            rep = max(chosen_m, key=lambda x: x[5])
            valid_vars = sorted({x[3] for x in chosen_m if x[3]})
            live_m_rows = [x for x in chosen_m if x[9]]
            if live_m_rows:
                newest_live_m = max(live_m_rows, key=lambda x: (x[0], x[8] or datetime.min))
                mandi_source = newest_live_m[7]
            else:
                mandi_source = rep[7]
            aggregated_mandis.append({
                "market_name": mkt_name,
                "district": rep[2],
                "state": state,
                "arrival_date": rep[0].isoformat(),
                "min_price": min_m,
                "max_price": max_m,
                "modal_price": avg_m,
                "variety": valid_vars[0] if len(valid_vars) == 1 else (selected_variety or None),
                "varieties_count": len(valid_vars),
                "is_variety_fallback": bool(variety_fallback_used),
                "source": mandi_source,
            })

        latest_mandi_rates.extend(sorted(aggregated_mandis, key=lambda x: x["modal_price"], reverse=True))
        for fb in fallback_mandi_latest:
            latest_mandi_rates.append({
                "market_name": fb[1],
                "district": fb[2],
                "state": state,
                "arrival_date": fb[0].isoformat(),
                "min_price": fb[4],
                "max_price": fb[6],
                "modal_price": fb[5],
                "variety": None,
                "varieties_count": 0,
                "is_variety_fallback": True,
                "source": fb[7],
            })

    if state_live_at is _UNSET:
        resolved_state_live_at, state_live_source = _latest_live_sync_meta(db, state=state)
    else:
        resolved_state_live_at = state_live_at
        state_live_source = None
        if not has_commodity_live and resolved_state_live_at is not None and not has_csv_data and not has_ceda_data:
            _, state_live_source = _latest_live_sync_meta(db, state=state)

    has_live_sync = bool(has_commodity_live or resolved_state_live_at is not None)
    effective_synced_at = resolved_state_live_at or latest_recorded_at

    if has_commodity_live:
        data_source_label = _live_label_for_source(commodity_latest_live_source)
    elif resolved_state_live_at is not None and not has_csv_data and not has_ceda_data:
        data_source_label = _live_label_for_source(state_live_source)
    elif has_csv_data:
        data_source_label = CSV_SOURCE_LABEL
    elif has_ceda_data:
        data_source_label = CEDA_HISTORICAL_SOURCE_LABEL
    else:
        data_source_label = LIVE_SOURCE_LABEL if has_live_sync else NO_DATA_LABEL

    recorded_dates_count = len(sorted_dates)
    if recorded_dates_count == 0:
        tracking_notice = (
            f"No Agmarknet records synced yet for {canonical} in {state} — "
            "daily mandi prices are recorded automatically once synced."
        )
    elif variety_fallback_used and selected_variety:
        tracking_notice = (
            f"No separate '{selected_variety}' sub-variety rates recorded yet — "
            f"showing overall {canonical} APMC rates."
        )
    elif recorded_dates_count < 2:
        tracking_notice = (
            f"Live Agmarknet tracking active since {first_recorded_date} — "
            "daily mandi prices are recorded automatically"
        )
    else:
        tracking_notice = None

    exact_mandis = [m for m in latest_mandi_rates if not m.get("is_variety_fallback")] or latest_mandi_rates
    primary_market = exact_mandis[0]["market_name"] if exact_mandis else None

    # Recent daily series (last 30 recorded daily dates within 60 days of latest date)
    daily_30d: List[Dict[str, Any]] = []
    if latest_d is not None:
        daily_cutoff_iso = (latest_d - timedelta(days=60)).isoformat()
        daily_30d = [pt for pt in history if pt["date"] >= daily_cutoff_iso][-30:]

    momentum_15d = _compute_momentum_15d(daily_30d, unit=unit_val)

    anchor_modal = None
    anchor_min = None
    anchor_max = None
    if exact_mandis:
        anchor_modal = round(sum(m["modal_price"] for m in exact_mandis) / len(exact_mandis), 1)
        anchor_min = round(min(m["min_price"] for m in exact_mandis), 1)
        anchor_max = round(max(m["max_price"] for m in exact_mandis), 1)
    elif history:
        anchor_modal = float(history[-1]["modal_price_inr"])
        anchor_min = float(history[-1]["min_price_inr"])
        anchor_max = float(history[-1]["max_price_inr"])

    staleness = compute_staleness_meta(latest_d)
    if include_forecast:
        unified_modals = [float(pt["modal_price_inr"]) for pt in history] if len(history) >= 2 else None
        price_forecast = compute_commodity_price_forecast(
            commodity_name=canonical,
            state=state,
            live_modal_price=anchor_modal,
            live_min_price=anchor_min,
            live_max_price=anchor_max,
            latest_date_str=latest_recorded_date,
            monthly_history=monthly_history,
            modal_series=unified_modals,
            unit=unit_val,
            cat_entry=cat_entry,
            variety=selected_variety,
        )
    else:
        price_forecast = {}

    return {
        "commodity": canonical,
        "state": state,
        "selected_variety": selected_variety,
        "variety_fallback_used": variety_fallback_used,
        "available_varieties": available_varieties,
        "market_name": primary_market,
        "data_source": data_source_label,
        "has_live_sync": has_live_sync,
        "has_real_data": recorded_dates_count > 0,
        "last_synced_at": effective_synced_at.isoformat() if effective_synced_at else None,
        "first_recorded_date": first_recorded_date,
        "latest_recorded_date": latest_recorded_date,
        "latest_rate_date": staleness["latest_rate_date"],
        "data_age_days": staleness["data_age_days"],
        "is_stale": staleness["is_stale"],
        "stale_warning": staleness["stale_warning"],
        "recorded_dates_count": recorded_dates_count,
        "tracking_notice": tracking_notice,
        "latest_mandi_rates": latest_mandi_rates,
        "latest_mandis": latest_mandi_rates,
        "daily_30d": daily_30d,
        "momentum_15d": momentum_15d,
        "history": history,
        "monthly_history": monthly_history,
        "price_forecast": price_forecast,
        "forecast_15d": price_forecast.get("forecast_15d"),
        "forecast_30d": price_forecast.get("forecast_30d"),
        "forecast_90d": price_forecast.get("forecast_90d"),
        "seasonal_peak_months": price_forecast.get("seasonal_peak_months") or [],
        "historical_percentile": price_forecast.get("historical_percentile"),
        "hold_sell_advisory": price_forecast.get("hold_sell_advisory"),
    }


def get_mandi_price_history(
    db: Session,
    commodity_name: str,
    market_name: str,
    state: str = "Karnataka",
    days: int = 30,
    variety: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Return chronological 15-day or 30-day daily price history for a specific APMC mandi
    (optionally filtered by variety with fallback to all varieties at that mandi).
    """
    ensure_market_price_history_variety_column(db)
    canonical = resolve_canonical_commodity(commodity_name)
    cat_entry = find_catalog_entry(canonical) or find_catalog_entry(commodity_name)
    if cat_entry:
        canonical = cat_entry["name"]

    unit_val = cat_entry.get("unit", "quintal") if cat_entry else "quintal"
    selected_variety = normalize_variety(canonical, variety)
    target_mkt = (market_name or "").strip()

    raw_rows = (
        db.query(models.MarketPriceHistory)
        .filter(
            models.MarketPriceHistory.commodity.in_(_commodity_db_names(canonical)),
            models.MarketPriceHistory.state == state,
            models.MarketPriceHistory.market_name.ilike(target_mkt),
            models.MarketPriceHistory.source.in_(REAL_SOURCES),
        )
        .order_by(
            models.MarketPriceHistory.arrival_date.asc(),
            models.MarketPriceHistory.recorded_at.desc(),
        )
        .all()
    )
    cleaned_rows = _clean_rows_with_sanitized_prices(canonical, raw_rows)
    all_rows = [r for r, _ in cleaned_rows]
    price_map = {id(r): p for r, p in cleaned_rows}

    variety_fallback_used = False
    if selected_variety and all_rows:
        matched = [
            r for r in all_rows
            if normalize_variety(canonical, getattr(r, "variety", None)) == selected_variety
        ]
        if matched:
            rows = matched
        else:
            rows = all_rows
            variety_fallback_used = True
    else:
        rows = all_rows
        # When no variety filter is requested at a multi-variety mandi, avoid interleaving
        # disparate varieties (e.g. Rashi vs Sippegotu) in 15D High/Low calculations.
        var_buckets: Dict[str, List[models.MarketPriceHistory]] = {}
        for r in all_rows:
            nv = normalize_variety(canonical, getattr(r, "variety", None))
            if nv:
                var_buckets.setdefault(nv, []).append(r)
        if len(var_buckets) >= 2:
            var_meds = {
                k: float(statistics.median([price_map[id(x)][1] for x in v]))
                for k, v in var_buckets.items()
            }
            if min(var_meds.values()) > 0 and (max(var_meds.values()) / min(var_meds.values())) > 1.5:
                dom_var = max(
                    var_buckets.keys(),
                    key=lambda k: (len(var_buckets[k]), var_buckets[k][-1].arrival_date, var_meds[k]),
                )
                rows = var_buckets[dom_var]

    # Deduplicate by arrival_date (live source preferred)
    by_date: Dict[date, models.MarketPriceHistory] = {}
    for r in rows:
        prev = by_date.get(r.arrival_date)
        if prev is None or (r.source in LIVE_SOURCES and prev.source not in LIVE_SOURCES):
            by_date[r.arrival_date] = r

    sorted_dates = sorted(by_date.keys())
    if sorted_dates:
        max_d = sorted_dates[-1]
        cutoff = max_d - timedelta(days=max(int(days) + 15, 45))
        window_dates = [d for d in sorted_dates if d >= cutoff][-int(days):]
    else:
        window_dates = []

    series: List[Dict[str, Any]] = []
    for d in window_dates:
        rec = by_date[d]
        min_p, modal_p, max_p = price_map[id(rec)]
        series.append({
            "arrival_date": d.isoformat(),
            "date": d.isoformat(),
            "short_label": d.strftime("%d %b"),
            "display_date": d.strftime("%d %b %Y"),
            "min_price_inr": min_p,
            "max_price_inr": max_p,
            "modal_price_inr": modal_p,
            "variety": normalize_variety(canonical, getattr(rec, "variety", None)),
            "source": rec.source,
        })

    resolved_market = rows[-1].market_name if rows else target_mkt
    resolved_district = normalize_district(rows[-1].district, fallback="") if rows else ""
    mandi_momentum = _compute_momentum_15d(series[-30:], unit=unit_val)
    staleness = compute_staleness_meta(sorted_dates[-1] if sorted_dates else None)

    return {
        "commodity": canonical,
        "market_name": resolved_market,
        "district": resolved_district,
        "state": state,
        "selected_variety": selected_variety,
        "variety_fallback_used": variety_fallback_used,
        "days": int(days),
        "count": len(series),
        "first_date": series[0]["arrival_date"] if series else None,
        "latest_date": series[-1]["arrival_date"] if series else None,
        "latest_rate_date": staleness["latest_rate_date"],
        "data_age_days": staleness["data_age_days"],
        "is_stale": staleness["is_stale"],
        "stale_warning": staleness["stale_warning"],
        "latest_modal_inr": series[-1]["modal_price_inr"] if series else None,
        "momentum_15d": mandi_momentum,
        "history": series,
    }


FORECAST_ARTIFACT_PATH = Path(__file__).resolve().parent.parent / "data" / "trained_price_forecasts.json"
_FORECAST_CACHE: Dict[str, Any] = {"path": None, "mtime": None, "data": None}
_FORECAST_CACHE_LOCK = threading.Lock()

PERISHABLE_CROPS = {
    "Tomato",
    "Brinjal",
    "Okra (Bhindi)",
    "Cabbage",
    "Cauliflower",
    "Banana (Yelakki/Robusta)",
    "Mango (Alphonso/Totapuri)",
    "Papaya",
    "Grapes",
    "Sweet Orange (Mosambi)",
}
SEMI_STORABLE_CROPS = {"Onion", "Potato", "Ginger (Fresh)", "Pomegranate", "Apple"}


def load_trained_price_forecasts(
    path: Optional[Path] = None,
    force_reload: bool = False,
) -> Dict[str, Any]:
    """Load lightweight trained forecast JSON from disk with mtime caching (zero ML runtime overhead)."""
    target_path = Path(path) if path is not None else FORECAST_ARTIFACT_PATH
    empty_payload: Dict[str, Any] = {"commodities": {}, "by_state": {}}
    if not target_path.exists():
        return empty_payload

    try:
        stat_mtime = target_path.stat().st_mtime
    except OSError:
        return empty_payload

    with _FORECAST_CACHE_LOCK:
        if (
            not force_reload
            and _FORECAST_CACHE["data"] is not None
            and _FORECAST_CACHE["path"] == str(target_path)
            and _FORECAST_CACHE["mtime"] == stat_mtime
        ):
            return _FORECAST_CACHE["data"]

        try:
            loaded = json.loads(target_path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                loaded = empty_payload
        except (OSError, ValueError) as exc:
            logger.warning("[Forecast] Failed to read %s: %s", target_path, exc)
            loaded = empty_payload

        _FORECAST_CACHE["path"] = str(target_path)
        _FORECAST_CACHE["mtime"] = stat_mtime
        _FORECAST_CACHE["data"] = loaded
        return loaded


def _lookup_trained_entry(
    forecasts_data: Dict[str, Any],
    commodity_name: str,
    state: str,
    variety: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    entry, _ = _lookup_trained_entry_with_meta(
        forecasts_data=forecasts_data,
        commodity_name=commodity_name,
        state=state,
        variety=variety,
    )
    return entry


def _lookup_trained_entry_with_meta(
    forecasts_data: Dict[str, Any],
    commodity_name: str,
    state: str,
    variety: Optional[str] = None,
) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    norm_var = normalize_variety(commodity_name, variety) if variety else None
    meta: Dict[str, Any] = {
        "requested_variety": norm_var,
        "model_variety": None,
        "anchored_from_parent_variety": None,
        "is_parent_variety_fallback": False,
    }

    candidate_names = _commodity_db_names(commodity_name)

    if norm_var:
        v_by_state = forecasts_data.get("varieties_by_state") or {}
        st_comms = v_by_state.get(state) if isinstance(v_by_state, dict) else None
        var_map: Dict[str, Any] = {}
        for cname in candidate_names:
            st_vars = st_comms.get(cname) if isinstance(st_comms, dict) else None
            top_vars = (forecasts_data.get("varieties") or {}).get(cname)
            if isinstance(st_vars, dict) and st_vars:
                var_map = st_vars
                break
            if isinstance(top_vars, dict) and top_vars:
                var_map = top_vars
                break

        if norm_var in var_map and isinstance(var_map[norm_var], dict):
            meta["model_variety"] = norm_var
            return var_map[norm_var], meta

        if commodity_name == ARECA_NUT_COMMODITY_NAME:
            parent_var = ARECA_VARIETY_PARENT_MAP.get(norm_var)
            if parent_var and parent_var in var_map and isinstance(var_map[parent_var], dict):
                meta["model_variety"] = parent_var
                meta["anchored_from_parent_variety"] = parent_var
                meta["is_parent_variety_fallback"] = True
                return var_map[parent_var], meta

    by_state = forecasts_data.get("by_state") or {}
    if isinstance(by_state, dict):
        st_map = by_state.get(state)
        if isinstance(st_map, dict):
            for cname in candidate_names:
                if cname in st_map:
                    if norm_var:
                        meta["is_parent_variety_fallback"] = True
                    return st_map[cname], meta
    comms = forecasts_data.get("commodities") or {}
    if isinstance(comms, dict):
        for cname in candidate_names:
            if cname in comms:
                if norm_var:
                    meta["is_parent_variety_fallback"] = True
                return comms[cname], meta
    return None, meta


def _score_ridge_model(model_dict: Optional[Dict[str, Any]], features: Sequence[float]) -> Optional[float]:
    if not isinstance(model_dict, dict):
        return None
    means = model_dict.get("scaler_mean") or []
    scales = model_dict.get("scaler_scale") or []
    weights = model_dict.get("weights") or []
    if not (len(features) == len(means) == len(scales) == len(weights)) or not weights:
        return None
    score = float(model_dict.get("intercept") or 0.0)
    for val, mu, sc, w in zip(features, means, scales, weights):
        denom = float(sc) if abs(float(sc)) > 1e-9 else 1.0
        score += float(w) * ((float(val) - float(mu)) / denom)
    return float(score)


def _compute_historical_percentile(
    live_modal: float,
    model_entry: Dict[str, Any],
    monthly_history: Optional[Sequence[Dict[str, Any]]] = None,
    modal_series: Optional[Sequence[float]] = None,
) -> Optional[float]:
    if live_modal <= 0:
        return None

    clean_series = [float(v) for v in (modal_series or []) if v is not None and float(v) > 0]
    if clean_series:
        below_or_eq = sum(1 for v in clean_series if v <= live_modal)
        return round((below_or_eq / len(clean_series)) * 100.0, 1)

    modals = [
        float(m["modal_price_inr"])
        for m in (monthly_history or [])
        if m.get("modal_price_inr") is not None and float(m["modal_price_inr"]) > 0
    ]
    if len(modals) >= 2:
        below_or_eq = sum(1 for v in modals if v <= live_modal)
        return round((below_or_eq / len(modals)) * 100.0, 1)

    hist_stats = model_entry.get("historical_stats") or {}
    quantiles = hist_stats.get("quantiles") or {}
    pts: List[Tuple[float, float]] = []
    for k, v in quantiles.items():
        try:
            pts.append((float(k), float(v)))
        except (TypeError, ValueError):
            continue
    pts.sort(key=lambda item: item[0])

    if len(pts) >= 2:
        if live_modal <= pts[0][1]:
            return 0.0
        if live_modal >= pts[-1][1]:
            return 100.0
        for idx in range(len(pts) - 1):
            p0, v0 = pts[idx]
            p1, v1 = pts[idx + 1]
            if v0 <= live_modal <= v1:
                if abs(v1 - v0) < 1e-9:
                    return round((p0 + p1) / 2.0, 1)
                frac = (live_modal - v0) / (v1 - v0)
                return round(p0 + frac * (p1 - p0), 1)

    if modals:
        below_or_eq = sum(1 for v in modals if v <= live_modal)
        return round((below_or_eq / len(modals)) * 100.0, 1)
    return None


def _build_inference_features(
    live_modal: float,
    live_min: Optional[float],
    live_max: Optional[float],
    monthly_history: Optional[Sequence[Dict[str, Any]]],
    model_entry: Dict[str, Any],
    target_month: int,
) -> List[float]:
    hist_modals: List[float] = []
    for pt in monthly_history or []:
        val = pt.get("modal_price_inr")
        if val is not None and float(val) > 0:
            hist_modals.append(float(val))
    if len(hist_modals) < 12:
        for pt in model_entry.get("recent_monthly_history") or []:
            val = pt.get("modal_price")
            if val is not None and float(val) > 0:
                hist_modals.append(float(val))

    # Anchor lag_1 on today's live data.gov.in modal rate
    series = list(hist_modals[-11:]) + [float(live_modal)]

    def _lag(offset: int) -> float:
        idx = max(0, len(series) - 1 - offset)
        return float(series[idx])

    lag_1 = _lag(0)
    lag_2 = _lag(1)
    lag_3 = _lag(2)
    lag_6 = _lag(5)
    lag_12 = _lag(11)

    rolling_vol_3m = float(statistics.pstdev([lag_1, lag_2, lag_3])) if len(series) >= 2 else 0.0
    if live_min is not None and live_max is not None and live_max >= live_min and lag_1 > 0:
        spread_ratio = (float(live_max) - float(live_min)) / lag_1
    elif monthly_history:
        last_m = monthly_history[-1]
        m_min = float(last_m.get("min_price_inr") or lag_1)
        m_max = float(last_m.get("max_price_inr") or lag_1)
        spread_ratio = max(0.0, m_max - m_min) / lag_1 if lag_1 > 0 else 0.0
    else:
        spread_ratio = 0.0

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


def _build_horizon_projection(
    anchor_modal: float,
    anchor_date: date,
    horizon_days: int,
    expected_return: float,
    model_mape_pct: float,
    band_multiplier: float,
    is_stale: bool = False,
) -> Dict[str, Any]:
    target_dt = anchor_date + timedelta(days=horizon_days)
    pct_move = round(expected_return * 100.0, 1)
    predicted_modal = round(max(1.0, anchor_modal * (1.0 + pct_move / 100.0)), 1)
    mape_val = round(max(0.5, float(model_mape_pct)), 1)
    band_pct = min(45.0, max(mape_val, 2.0) * band_multiplier)
    low_inr = round(max(1.0, predicted_modal * (1.0 - band_pct / 100.0)), 1)
    high_inr = round(predicted_modal * (1.0 + band_pct / 100.0), 1)
    confidence_pct = round(max(0.0, min(99.9, 100.0 - mape_val)), 1)
    horizon_label = (
        f"+{horizon_days}d from {anchor_date.strftime('%d %b %Y')} ({target_dt.strftime('%d %b %Y')})"
        if is_stale
        else f"{horizon_days}-Day Forecast ({target_dt.strftime('%d %b %Y')})"
    )
    return {
        "horizon_days": horizon_days,
        "anchor_date": anchor_date.isoformat(),
        "target_date": target_dt.isoformat(),
        "target_month": MONTH_NAMES[target_dt.month - 1],
        "horizon_label": horizon_label,
        "is_stale": is_stale,
        "predicted_modal_inr": predicted_modal,
        "low_inr": low_inr,
        "high_inr": high_inr,
        "expected_change_pct": pct_move,
        "model_mape_pct": mape_val,
        "confidence_pct": confidence_pct,
    }


def _classify_perishability(canonical: str, cat_entry: Optional[Dict[str, Any]]) -> str:
    if canonical in PERISHABLE_CROPS:
        return "perishable"
    if canonical in SEMI_STORABLE_CROPS:
        return "semi_storable"
    cat = (cat_entry or {}).get("category") or ""
    if cat in ("vegetables", "fruits"):
        return "perishable"
    return "storable"


def _build_hold_sell_advisory(
    canonical: str,
    anchor_modal: float,
    anchor_date: date,
    forecast_15d: Dict[str, Any],
    forecast_30d: Dict[str, Any],
    forecast_90d: Dict[str, Any],
    seasonal_peak_months: List[str],
    seasonal_trough_months: List[str],
    historical_percentile: Optional[float],
    language: str,
    unit: str,
    cat_entry: Optional[Dict[str, Any]],
    staleness: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    norm_lang = language_config.normalize_language_code(language, default="en-IN")
    short_lang = to_short_lang(norm_lang, default="en")
    loc_name = translate_commodity_name(canonical, short_lang)
    loc_unit = translate_unit(unit, short_lang)

    adv_meta = (cat_entry or {}).get("advisory", {})
    raw_storage = adv_meta.get("storage") or "Store dry, graded produce away from moisture before auction"
    loc_storage = localize_storage_text(raw_storage, short_lang)

    chg_30 = float(forecast_30d["expected_change_pct"])
    chg_90 = float(forecast_90d["expected_change_pct"])
    pred_30 = float(forecast_30d["predicted_modal_inr"])
    conf_pct = float(forecast_30d["confidence_pct"])
    pct_rank = historical_percentile if historical_percentile is not None else 50.0
    pct_ordinal = format_ordinal(pct_rank)
    perishability = _classify_perishability(canonical, cat_entry)
    cur_month_name = MONTH_NAMES[anchor_date.month - 1]
    next_month_name = MONTH_NAMES[(anchor_date.month % 12)]
    upcoming_peak = next_month_name in seasonal_peak_months

    action, label_en = _classify_percentile_advisory(pct_rank)

    labels_en = {
        "sell": "Favorable to Sell Now",
        "stagger_sell": "Neutral / Hold",
        "hold": "Wait / Unfavorable to Sell",
    }
    labels_kn = {
        "sell": "ಮಾರಾಟಕ್ಕೆ ಉತ್ತಮ ಸಮಯ",
        "hold": "ಸಂಗ್ರಹಿಸಿ ಕಾಯಬಹುದು",
        "stagger_sell": "ಹಂತ ಹಂತವಾಗಿ ಮಾರಾಟ ಮಾಡಿ",
    }
    labels_hi = {
        "sell": "बेचने का अनुकूल समय",
        "hold": "भंडारण कर प्रतीक्षा करें",
        "stagger_sell": "चरणों में बिक्री करें",
    }

    stale_meta = staleness or {}
    is_stale = bool(stale_meta.get("is_stale"))
    stale_warning = stale_meta.get("stale_warning")

    peak_str = ", ".join(seasonal_peak_months) if seasonal_peak_months else cur_month_name
    rate_prefix = f"Latest recorded rate ({anchor_date.strftime('%d %b %Y')})" if is_stale else "Live rate"
    if action == "sell":
        rationale_en = (
            f"{rate_prefix} ₹{anchor_modal:,.0f}/{loc_unit} stands at the {pct_ordinal} historical percentile "
            f"with a 30-day projection of {chg_30:+.1f}% (₹{pred_30:,.0f}) anchored to {anchor_date.strftime('%d %b %Y')}. "
            f"Locking in current APMC bids is favorable."
        )
    elif action == "hold":
        storage_note = (
            " Use cold/ventilated storage as shelf life is limited."
            if perishability == "perishable"
            else " Store dry, graded lots to capture higher bids."
        )
        peak_note = f" Upcoming peak window ({peak_str}) supports upside." if (upcoming_peak or seasonal_peak_months) else ""
        rationale_en = (
            f"{rate_prefix} ₹{anchor_modal:,.0f}/{loc_unit} sits at the {pct_ordinal} historical percentile "
            f"(below the 40th percentile threshold — unfavorable to sell now). "
            f"30-day projection from {anchor_date.strftime('%d %b %Y')}: {chg_30:+.1f}% to ₹{pred_30:,.0f}/{loc_unit}.{peak_note}{storage_note}"
        )
    else:
        rationale_en = (
            f"{rate_prefix} ₹{anchor_modal:,.0f}/{loc_unit} is at the {pct_ordinal} historical percentile "
            f"(neutral mid-range, 40th–69th percentile) with a 30-day projection ({chg_30:+.1f}% -> ₹{pred_30:,.0f}) "
            f"anchored to {anchor_date.strftime('%d %b %Y')}. Hold or stagger sales toward {peak_str}."
        )

    if is_stale and stale_warning:
        rationale_en = f"{stale_warning} {rationale_en}"

    _month_map_kn = {
        "jan": "ಜನವರಿ", "january": "ಜನವರಿ",
        "feb": "ಫೆಬ್ರವರಿ", "february": "ಫೆಬ್ರವರಿ",
        "mar": "ಮಾರ್ಚ್", "march": "ಮಾರ್ಚ್",
        "apr": "ಏಪ್ರಿಲ್", "april": "ಏಪ್ರಿಲ್",
        "may": "ಮೇ",
        "jun": "ಜೂನ್", "june": "ಜೂನ್",
        "jul": "ಜುಲೈ", "july": "ಜುಲೈ",
        "aug": "ಆಗಸ್ಟ್", "august": "ಆಗಸ್ಟ್",
        "sep": "ಸೆಪ್ಟೆಂಬರ್", "sept": "ಸೆಪ್ಟೆಂಬರ್", "september": "ಸೆಪ್ಟೆಂಬರ್",
        "oct": "ಅಕ್ಟೋಬರ್", "october": "ಅಕ್ಟೋಬರ್",
        "nov": "ನವೆಂಬರ್", "november": "ನವೆಂಬರ್",
        "dec": "ಡಿಸೆಂಬರ್", "december": "ಡಿಸೆಂಬರ್",
    }
    _month_map_hi = {
        "jan": "जनवरी", "january": "जनवरी",
        "feb": "फरवरी", "february": "फरवरी",
        "mar": "मार्च", "march": "मार्च",
        "apr": "अप्रैल", "april": "अप्रैल",
        "may": "मई",
        "jun": "जून", "june": "जून",
        "jul": "जुलाई", "july": "जुलाई",
        "aug": "अगस्त", "august": "अगस्त",
        "sep": "सितंबर", "sept": "सितंबर", "september": "सितंबर",
        "oct": "अक्टूबर", "october": "अक्टूबर",
        "nov": "नवंबर", "november": "नवंबर",
        "dec": "दिसंबर", "december": "दिसंबर",
    }
    _peak_src = seasonal_peak_months if seasonal_peak_months else [cur_month_name]

    if norm_lang == "kn-IN":
        action_label = labels_kn[action]
        peak_str_loc = ", ".join(_month_map_kn.get(str(m).strip().lower(), str(m)) for m in _peak_src)
        rationale_loc = (
            f"{loc_name} ದರ ₹{anchor_modal:,.0f}/{loc_unit} (ಐತಿಹಾಸಿಕ {pct_rank:.0f}% ಮಟ್ಟ). "
            f"30 ದಿನಗಳ ಮುನ್ಸೂಚನೆ ({anchor_date.strftime('%d %b %Y')} ಆಧಾರಿತ): {chg_30:+.1f}% (₹{pred_30:,.0f}). ಉತ್ತಮ ಮಾರಾಟ ತಿಂಗಳುಗಳು: {peak_str_loc}."
        )
        if is_stale and stale_warning:
            rationale_loc = f"{stale_warning} {rationale_loc}"
    elif norm_lang == "hi-IN":
        action_label = labels_hi[action]
        peak_str_loc = ", ".join(_month_map_hi.get(str(m).strip().lower(), str(m)) for m in _peak_src)
        rationale_loc = (
            f"{loc_name} का भाव ₹{anchor_modal:,.0f}/{loc_unit} (ऐतिहासिक {pct_rank:.0f}वां पर्सेंटाइल) है। "
            f"30-दिन का अनुमान ({anchor_date.strftime('%d %b %Y')} आधारित): {chg_30:+.1f}% (₹{pred_30:,.0f})। प्रमुख बिक्री माह: {peak_str_loc}।"
        )
        if is_stale and stale_warning:
            rationale_loc = f"{stale_warning} {rationale_loc}"
    else:
        action_label = label_en or labels_en[action]
        rationale_loc = rationale_en

    reasons = [
        f"30-day model projection ({forecast_30d.get('horizon_label', f'+30d from {anchor_date.isoformat()}')}): ₹{pred_30:,.0f}/{loc_unit} ({chg_30:+.1f}%, confidence {conf_pct:.1f}%)",
        f"Current price sits at the {pct_ordinal} percentile of historical range",
        f"Best historical selling months: {peak_str}" + (f" (lowest typically in {', '.join(seasonal_trough_months)})" if seasonal_trough_months else ""),
    ]
    if is_stale and stale_warning:
        reasons.insert(0, stale_warning)

    return {
        "action": action,
        "action_label": action_label,
        "confidence_pct": conf_pct,
        "rationale": rationale_loc,
        "reasons": reasons,
        "best_selling_months": seasonal_peak_months,
        "seasonal_trough_months": seasonal_trough_months,
        "target_horizon_days": 30,
        "expected_30d_change_pct": round(chg_30, 1),
        "expected_90d_change_pct": round(chg_90, 1),
        "historical_percentile": round(pct_rank, 1),
        "historical_percentile_ordinal": pct_ordinal,
        "perishability": perishability,
        "storage_feasibility": loc_storage,
        "is_stale": is_stale,
        "data_age_days": stale_meta.get("data_age_days"),
        "stale_warning": stale_warning,
    }


def compute_commodity_price_forecast(
    commodity_name: str,
    state: str = "Karnataka",
    live_modal_price: Optional[float] = None,
    live_min_price: Optional[float] = None,
    live_max_price: Optional[float] = None,
    latest_date_str: Optional[str] = None,
    monthly_history: Optional[List[Dict[str, Any]]] = None,
    modal_series: Optional[Sequence[float]] = None,
    historical_percentile_override: Optional[float] = None,
    today_ist: Optional[date] = None,
    language: str = "en-IN",
    unit: str = "quintal",
    cat_entry: Optional[Dict[str, Any]] = None,
    forecasts_data: Optional[Dict[str, Any]] = None,
    forecast_path: Optional[Path] = None,
    variety: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Anchor pre-trained 6-year Ridge/seasonal percentage projections onto the commodity's
    (or selected variety's) latest live modal price and produce 15d/30d/90d forecasts + Hold vs. Sell Advisory.
    Sub-grades with <12 months anchor onto their mapped parent variety's trained model.
    """
    canonical = resolve_canonical_commodity(commodity_name)
    if cat_entry is None:
        cat_entry = find_catalog_entry(canonical) or find_catalog_entry(commodity_name)
    if cat_entry:
        canonical = cat_entry["name"]

    selected_variety = normalize_variety(canonical, variety) if variety else None

    empty_res: Dict[str, Any] = {
        "available": False,
        "commodity": canonical,
        "state": state,
        "variety": selected_variety,
        "model_variety": None,
        "anchored_from_parent_variety": None,
        "is_parent_variety_fallback": False,
        "latest_rate_date": None,
        "data_age_days": None,
        "is_stale": False,
        "stale_warning": None,
        "forecast_15d": None,
        "forecast_30d": None,
        "forecast_90d": None,
        "seasonal_peak_months": [],
        "seasonal_trough_months": [],
        "seasonal_indices": {},
        "seasonal_profile": [],
        "historical_percentile": None,
        "hold_sell_advisory": None,
        "projection_series": [],
    }

    if live_modal_price is None or float(live_modal_price) <= 0:
        return empty_res

    loaded = forecasts_data if forecasts_data is not None else load_trained_price_forecasts(path=forecast_path)
    model_entry, lookup_meta = _lookup_trained_entry_with_meta(
        loaded,
        canonical,
        state,
        variety=selected_variety,
    )
    if not model_entry:
        return empty_res

    anchor_modal = round(float(live_modal_price), 1)
    parsed_latest = parse_arrival_date(latest_date_str)
    anchor_date = parsed_latest or get_ist_today()
    staleness = compute_staleness_meta(parsed_latest, today_ist=today_ist)
    is_stale = bool(staleness["is_stale"])

    # When anchoring a sub-grade (e.g. Rashi Old, Kalvara) onto a parent variety model
    # (e.g. Rashi, Chali), align feature scale onto the parent model's price level so
    # grade price differences do not trigger spurious mean-reversion bias.
    is_parent_fallback = bool(lookup_meta.get("is_parent_variety_fallback"))
    parent_latest_modal = float(model_entry.get("latest_modal_inr") or 0.0)
    feat_modal = anchor_modal
    feat_min = live_min_price
    feat_max = live_max_price
    feat_history: Optional[Sequence[Dict[str, Any]]] = monthly_history
    if is_parent_fallback and parent_latest_modal > 0 and anchor_modal > 0:
        scale_to_parent = parent_latest_modal / anchor_modal
        feat_modal = parent_latest_modal
        feat_min = (float(live_min_price) * scale_to_parent) if live_min_price is not None else None
        feat_max = (float(live_max_price) * scale_to_parent) if live_max_price is not None else None
        if monthly_history and len(monthly_history) >= 2:
            feat_history = [
                {
                    **pt,
                    "modal_price_inr": float(pt["modal_price_inr"]) * scale_to_parent
                    if pt.get("modal_price_inr") is not None
                    else None,
                    "min_price_inr": float(pt["min_price_inr"]) * scale_to_parent
                    if pt.get("min_price_inr") is not None
                    else None,
                    "max_price_inr": float(pt["max_price_inr"]) * scale_to_parent
                    if pt.get("max_price_inr") is not None
                    else None,
                }
                for pt in monthly_history
            ]
        else:
            feat_history = None

    models_map = model_entry.get("models") or {}
    metrics_map = model_entry.get("metrics") or {}
    defaults_pct = model_entry.get("default_projections_pct") or {}

    m30_metrics = metrics_map.get("horizon_30d") or {}
    m90_metrics = metrics_map.get("horizon_90d") or {}
    mape_30 = float(m30_metrics.get("mape_pct") or metrics_map.get("mape_pct") or 8.0)
    mape_90 = float(m90_metrics.get("mape_pct") or round(mape_30 * 1.35, 1))
    mape_15 = round(max(1.0, mape_30 * 0.75), 1)

    target_30_month = (anchor_date + timedelta(days=30)).month
    target_90_month = (anchor_date + timedelta(days=90)).month

    feat_30 = _build_inference_features(
        live_modal=feat_modal,
        live_min=feat_min,
        live_max=feat_max,
        monthly_history=feat_history,
        model_entry=model_entry,
        target_month=target_30_month,
    )
    ret_30 = _score_ridge_model(models_map.get("horizon_30d"), feat_30)
    if ret_30 is None:
        ret_30 = float(defaults_pct.get("30d") or 0.0) / 100.0
    ret_30 = max(-0.35, min(0.35, ret_30))

    feat_90 = _build_inference_features(
        live_modal=feat_modal,
        live_min=feat_min,
        live_max=feat_max,
        monthly_history=feat_history,
        model_entry=model_entry,
        target_month=target_90_month,
    )
    ret_90 = _score_ridge_model(models_map.get("horizon_90d"), feat_90)
    if ret_90 is None:
        if "90d" in defaults_pct:
            ret_90 = float(defaults_pct["90d"]) / 100.0
        else:
            s_idx = model_entry.get("seasonal_indices") or {}
            s_cur = float(s_idx.get(str(anchor_date.month), 1.0) or 1.0)
            s_90 = float(s_idx.get(str(target_90_month), 1.0) or 1.0)
            ret_90 = (s_90 / s_cur) - 1.0
    ret_90 = max(-0.45, min(0.45, ret_90))

    if models_map.get("horizon_30d"):
        ret_15 = max(-0.25, min(0.25, ret_30 * 0.5))
    else:
        ret_15 = max(-0.25, min(0.25, float(defaults_pct.get("15d") or (ret_30 * 50.0)) / 100.0))

    forecast_15d = _build_horizon_projection(
        anchor_modal=anchor_modal,
        anchor_date=anchor_date,
        horizon_days=15,
        expected_return=ret_15,
        model_mape_pct=mape_15,
        band_multiplier=0.75,
        is_stale=is_stale,
    )
    forecast_30d = _build_horizon_projection(
        anchor_modal=anchor_modal,
        anchor_date=anchor_date,
        horizon_days=30,
        expected_return=ret_30,
        model_mape_pct=mape_30,
        band_multiplier=1.0,
        is_stale=is_stale,
    )
    forecast_90d = _build_horizon_projection(
        anchor_modal=anchor_modal,
        anchor_date=anchor_date,
        horizon_days=90,
        expected_return=ret_90,
        model_mape_pct=mape_90,
        band_multiplier=1.35,
        is_stale=is_stale,
    )

    peak_months = list(model_entry.get("peak_months") or [])
    trough_months = list(model_entry.get("trough_months") or [])
    if historical_percentile_override is not None:
        hist_pct = round(float(historical_percentile_override), 1)
    elif modal_series:
        hist_pct = _compute_historical_percentile(
            live_modal=anchor_modal,
            model_entry=model_entry,
            monthly_history=monthly_history,
            modal_series=modal_series,
        )
    elif is_parent_fallback and len(monthly_history or []) >= 2:
        modals = [
            float(m["modal_price_inr"])
            for m in (monthly_history or [])
            if m.get("modal_price_inr") is not None and float(m["modal_price_inr"]) > 0
        ]
        hist_pct = round((sum(1 for v in modals if v <= anchor_modal) / len(modals)) * 100.0, 1) if modals else None
    else:
        hist_pct = _compute_historical_percentile(
            live_modal=feat_modal if is_parent_fallback else anchor_modal,
            model_entry=model_entry,
            monthly_history=feat_history if is_parent_fallback else monthly_history,
        )

    advisory = _build_hold_sell_advisory(
        canonical=canonical,
        anchor_modal=anchor_modal,
        anchor_date=anchor_date,
        forecast_15d=forecast_15d,
        forecast_30d=forecast_30d,
        forecast_90d=forecast_90d,
        seasonal_peak_months=peak_months,
        seasonal_trough_months=trough_months,
        historical_percentile=hist_pct,
        language=language,
        unit=unit,
        cat_entry=cat_entry,
        staleness=staleness,
    )

    projection_series = [
        {
            "date": anchor_date.isoformat(),
            "short_label": anchor_date.strftime("%d %b"),
            "display_date": anchor_date.strftime("%d %b %Y"),
            "forecast_modal_inr": anchor_modal,
            "forecast_low_inr": anchor_modal,
            "forecast_high_inr": anchor_modal,
            "horizon_days": 0,
            "is_forecast": True,
        },
        {
            "date": forecast_15d["target_date"],
            "short_label": date.fromisoformat(forecast_15d["target_date"]).strftime("%d %b"),
            "display_date": date.fromisoformat(forecast_15d["target_date"]).strftime("%d %b %Y"),
            "forecast_modal_inr": forecast_15d["predicted_modal_inr"],
            "forecast_low_inr": forecast_15d["low_inr"],
            "forecast_high_inr": forecast_15d["high_inr"],
            "horizon_days": 15,
            "is_forecast": True,
        },
        {
            "date": forecast_30d["target_date"],
            "short_label": date.fromisoformat(forecast_30d["target_date"]).strftime("%d %b"),
            "display_date": date.fromisoformat(forecast_30d["target_date"]).strftime("%d %b %Y"),
            "forecast_modal_inr": forecast_30d["predicted_modal_inr"],
            "forecast_low_inr": forecast_30d["low_inr"],
            "forecast_high_inr": forecast_30d["high_inr"],
            "horizon_days": 30,
            "is_forecast": True,
        },
    ]

    return {
        "available": True,
        "commodity": canonical,
        "state": state,
        "variety": selected_variety,
        "model_variety": lookup_meta.get("model_variety"),
        "anchored_from_parent_variety": lookup_meta.get("anchored_from_parent_variety"),
        "is_parent_variety_fallback": is_parent_fallback,
        "anchor_modal_inr": anchor_modal,
        "anchor_date": anchor_date.isoformat(),
        "latest_rate_date": staleness["latest_rate_date"],
        "data_age_days": staleness["data_age_days"],
        "is_stale": is_stale,
        "stale_warning": staleness["stale_warning"],
        "months_trained": int(model_entry.get("months_count") or 0),
        "trained_window": (
            f"{model_entry.get('first_month')} to {model_entry.get('latest_month')}"
            if model_entry.get("first_month") and model_entry.get("latest_month")
            else "2021-2026"
        ),
        "model_type": (models_map.get("horizon_30d") or {}).get("model_type", "Ridge"),
        "forecast_15d": forecast_15d,
        "forecast_30d": forecast_30d,
        "forecast_90d": forecast_90d,
        "seasonal_peak_months": peak_months,
        "seasonal_trough_months": trough_months,
        "seasonal_indices": model_entry.get("seasonal_indices") or {},
        "seasonal_profile": model_entry.get("seasonal_profile") or [],
        "historical_percentile": hist_pct,
        "historical_stats": model_entry.get("historical_stats") or {},
        "hold_sell_advisory": advisory,
        "projection_series": projection_series,
    }


def _dedupe_daily_rows(
    cleaned_rows: Sequence[Tuple[models.MarketPriceHistory, Tuple[float, float, float]]],
) -> List[Tuple[models.MarketPriceHistory, Tuple[float, float, float]]]:
    """Keep one sanitized observation per arrival_date (preferring agmarknet_live)."""
    by_date: Dict[date, Tuple[models.MarketPriceHistory, Tuple[float, float, float]]] = {}
    for row, prices in cleaned_rows:
        prev = by_date.get(row.arrival_date)
        if prev is None or (row.source in LIVE_SOURCES and prev[0].source not in LIVE_SOURCES):
            by_date[row.arrival_date] = (row, prices)
    return [by_date[d] for d in sorted(by_date.keys())]


def resolve_commodity_slug(slug_or_name: str) -> str:
    """Resolve URL slug (e.g. 'areca-nut', 'paddy', 'black-pepper') or display name to canonical catalog name."""
    raw = str(slug_or_name or "").strip()
    if not raw:
        return ""
    direct = resolve_canonical_commodity(raw)
    if find_catalog_entry(direct):
        return find_catalog_entry(direct)["name"]
    spaced = re.sub(r"[-_]+", " ", raw).strip()
    from_spaced = resolve_canonical_commodity(spaced)
    if find_catalog_entry(from_spaced):
        return find_catalog_entry(from_spaced)["name"]
    target_slug = _slugify(raw)
    from commodity_catalog import PAN_INDIA_COMMODITIES
    for item in PAN_INDIA_COMMODITIES:
        if _slugify(item["name"]) == target_slug or _slugify(clean_crop_display_name(item["name"])) == target_slug:
            return item["name"]
    return direct


def resolve_mandi_in_db(
    db: Session,
    canonical: str,
    state: str,
    mandi_slug_or_name: str,
) -> str:
    """Resolve a mandi name or URL slug (e.g. 'shivamogga-apmc' -> 'Shivamogga APMC') from DB records."""
    target = str(mandi_slug_or_name or "").strip()
    if not target:
        return ""
    distinct_markets = [
        row[0]
        for row in db.query(models.MarketPriceHistory.market_name)
        .filter(
            models.MarketPriceHistory.commodity.in_(_commodity_db_names(canonical)),
            models.MarketPriceHistory.state == state,
            models.MarketPriceHistory.source.in_(REAL_SOURCES),
        )
        .distinct()
        .all()
        if row[0]
    ]
    t_low = target.lower()
    for m in distinct_markets:
        if m.lower() == t_low:
            return m
    t_slug = _slugify(target)
    for m in distinct_markets:
        if _slugify(m) == t_slug:
            return m
    return target


def get_commodity_mandis_summary(
    db: Session,
    commodity_name: str,
    state: str = "Karnataka",
    variety: Optional[str] = None,
) -> Dict[str, Any]:
    """Level 1 endpoint helper: return cross-mandi comparison list and metadata for any commodity."""
    canonical = resolve_commodity_slug(commodity_name)
    cat_entry = find_catalog_entry(canonical)
    if cat_entry:
        canonical = cat_entry["name"]
    bundle = get_market_price_history_series(
        db=db,
        commodity_name=canonical,
        state=state,
        years=6,
        sync_live=False,
        variety=variety,
    )
    latest_mandis = bundle.get("latest_mandi_rates") or []
    exact_mandis = [m for m in latest_mandis if not m.get("is_variety_fallback")] or latest_mandis
    avg_modal = round(sum(m["modal_price"] for m in exact_mandis) / len(exact_mandis), 1) if exact_mandis else None
    best_mkt = exact_mandis[0]["market_name"] if exact_mandis else None
    mandis_out: List[Dict[str, Any]] = []
    for idx, m in enumerate(latest_mandis):
        diff_from_avg = round(m["modal_price"] - avg_modal, 1) if avg_modal is not None else 0.0
        diff_pct = round((diff_from_avg / avg_modal) * 100, 1) if avg_modal else 0.0
        mandis_out.append({
            **m,
            "market_slug": _slugify(m["market_name"]),
            "diff_from_base": diff_from_avg,
            "diff_pct": diff_pct,
            "is_highest": m["market_name"] == best_mkt and idx == 0,
        })
    return {
        "commodity": canonical,
        "commodity_slug": _slugify(canonical),
        "display_name": clean_crop_display_name(canonical),
        "state": state,
        "unit": cat_entry.get("unit", "quintal") if cat_entry else "quintal",
        "latest_recorded_date": bundle.get("latest_recorded_date"),
        "mandis_count": len(mandis_out),
        "mandis": mandis_out,
        "best_mandi": best_mkt,
        "state_avg_modal_price": avg_modal,
        "data_source": bundle.get("data_source"),
        "has_real_data": bool(bundle.get("has_real_data")),
        "tracking_notice": bundle.get("tracking_notice"),
    }


def get_mandi_varieties(
    db: Session,
    commodity_name: str,
    market_name: str,
    state: str = "Karnataka",
) -> Dict[str, Any]:
    """
    Level 2 endpoint helper: return only valid varieties that actually have recorded
    price data in the specified APMC mandi (filtering out junk strings like 'api').
    """
    ensure_market_price_history_variety_column(db)
    canonical = resolve_commodity_slug(commodity_name)
    cat_entry = find_catalog_entry(canonical) or find_catalog_entry(commodity_name)
    if cat_entry:
        canonical = cat_entry["name"]

    target_mkt = resolve_mandi_in_db(db, canonical, state, market_name)
    raw_rows = (
        db.query(models.MarketPriceHistory)
        .filter(
            models.MarketPriceHistory.commodity.in_(_commodity_db_names(canonical)),
            models.MarketPriceHistory.state == state,
            models.MarketPriceHistory.market_name.ilike(target_mkt),
            models.MarketPriceHistory.source.in_(REAL_SOURCES),
        )
        .order_by(
            models.MarketPriceHistory.arrival_date.asc(),
            models.MarketPriceHistory.recorded_at.desc(),
        )
        .all()
    )
    cleaned = _clean_rows_with_sanitized_prices(canonical, raw_rows)
    unit_val = cat_entry.get("unit", "quintal") if cat_entry else "quintal"
    if not cleaned:
        return {
            "commodity": canonical,
            "commodity_slug": _slugify(canonical),
            "display_name": clean_crop_display_name(canonical),
            "unit": unit_val,
            "market_name": target_mkt,
            "market_slug": _slugify(target_mkt),
            "district": "",
            "state": state,
            "latest_date": None,
            "varieties_count": 0,
            "varieties": [],
            "general_summary": None,
            "auto_skip_to_variety": None,
        }

    resolved_market = cleaned[-1][0].market_name
    resolved_district = normalize_district(cleaned[-1][0].district, fallback="")
    overall_latest_date = max(r.arrival_date for r, _ in cleaned)

    by_var: Dict[str, List[Tuple[models.MarketPriceHistory, Tuple[float, float, float]]]] = {}
    untagged_rows: List[Tuple[models.MarketPriceHistory, Tuple[float, float, float]]] = []
    for r, prices in cleaned:
        raw_v = getattr(r, "variety", None)
        raw_clean = str(raw_v or "").strip()
        norm_v = normalize_variety(canonical, raw_v)
        if norm_v:
            by_var.setdefault(norm_v, []).append((r, prices))
        elif not raw_clean:
            untagged_rows.append((r, prices))

    varieties_out: List[Dict[str, Any]] = []
    for var_name, v_items in by_var.items():
        deduped = _dedupe_daily_rows(v_items)
        latest_d = deduped[-1][0].arrival_date
        latest_prices = deduped[-1][1]
        varieties_out.append({
            "variety": var_name,
            "variety_slug": _slugify(var_name),
            "min_price": latest_prices[0],
            "modal_price": latest_prices[1],
            "max_price": latest_prices[2],
            "latest_date": latest_d.isoformat(),
            "observations_count": len(deduped),
        })

    varieties_out.sort(key=lambda x: (x["latest_date"], x["modal_price"]), reverse=True)

    general_summary = None
    if not varieties_out and untagged_rows:
        deduped_gen = _dedupe_daily_rows(untagged_rows)
        gen_latest_d = deduped_gen[-1][0].arrival_date
        gen_prices = deduped_gen[-1][1]
        general_summary = {
            "variety": "General",
            "variety_slug": "general",
            "min_price": gen_prices[0],
            "modal_price": gen_prices[1],
            "max_price": gen_prices[2],
            "latest_date": gen_latest_d.isoformat(),
            "observations_count": len(deduped_gen),
        }

    auto_skip_to = (
        varieties_out[0]["variety"]
        if len(varieties_out) == 1
        else ("General" if len(varieties_out) == 0 and general_summary is not None else None)
    )

    return {
        "commodity": canonical,
        "commodity_slug": _slugify(canonical),
        "display_name": clean_crop_display_name(canonical),
        "unit": unit_val,
        "market_name": resolved_market,
        "market_slug": _slugify(resolved_market),
        "district": resolved_district,
        "state": state,
        "latest_date": overall_latest_date.isoformat(),
        "varieties_count": len(varieties_out),
        "varieties": varieties_out,
        "general_summary": general_summary,
        "auto_skip_to_variety": auto_skip_to,
    }


def _compute_local_seasonal_peaks_and_troughs(
    monthly_series: Sequence[Dict[str, Any]],
) -> Tuple[List[str], List[str]]:
    """Compute peak selling months and off-peak months directly from a mandi+variety's monthly series."""
    by_month: Dict[int, List[float]] = {}
    for pt in monthly_series:
        mo = int(pt.get("month") or 0)
        val = pt.get("modal_price_inr")
        if 1 <= mo <= 12 and val is not None and float(val) > 0:
            by_month.setdefault(mo, []).append(float(val))
    if len(by_month) < 6:
        return [], []
    month_avgs = {mo: sum(vals) / len(vals) for mo, vals in by_month.items()}
    ranked_desc = sorted(month_avgs.keys(), key=lambda m: month_avgs[m], reverse=True)
    ranked_asc = sorted(month_avgs.keys(), key=lambda m: month_avgs[m])
    peak_months = [MONTH_NAMES[m - 1] for m in ranked_desc[:3]]
    trough_months = [MONTH_NAMES[m - 1] for m in ranked_asc[:3]]
    return peak_months, trough_months


def _load_precomputed_db_forecasts(
    db: Session,
    commodity: str,
    market: str,
    variety: Optional[str] = None,
) -> Dict[int, Dict[str, Any]]:
    """
    Read precomputed quantile forecasts from commodity_price_forecasts (zero ML imports).
    Matches exact (commodity, market, variety) first, returning a mapping keyed by horizon_days.
    Gracefully returns {} if the table is not yet migrated or has no rows for this series.
    """
    try:
        var_key = (variety or "").strip()
        rows = (
            db.query(models.CommodityPriceForecast)
            .filter(
                models.CommodityPriceForecast.commodity == commodity,
                models.CommodityPriceForecast.market.ilike(market),
                models.CommodityPriceForecast.variety == var_key,
            )
            .all()
        )
        if not rows and var_key:
            rows = (
                db.query(models.CommodityPriceForecast)
                .filter(
                    models.CommodityPriceForecast.commodity == commodity,
                    models.CommodityPriceForecast.market.ilike(market),
                    models.CommodityPriceForecast.variety.ilike(var_key),
                )
                .all()
            )
    except Exception:
        return {}

    by_horizon: Dict[int, Dict[str, Any]] = {}
    for r in rows:
        p10, p50, p90 = sorted([float(r.p10), float(r.p50), float(r.p90)])
        p10, p50, p90 = round(p10, 2), round(p50, 2), round(p90, 2)
        trained_iso = r.trained_at.isoformat() if r.trained_at else None
        mape_val = round(float(r.mape), 2) if r.mape is not None else None
        cov_val = round(float(r.interval_coverage), 4) if r.interval_coverage is not None else None
        by_horizon[int(r.horizon_days)] = {
            "horizon_days": int(r.horizon_days),
            "p10": p10,
            "p50": p50,
            "p90": p90,
            "low_inr": p10,
            "predicted_modal_inr": p50,
            "high_inr": p90,
            "forecast_price": p50,
            "expected_band": {"low": p10, "high": p90, "p10": p10, "p90": p90},
            "mape": mape_val,
            "model_mape_pct": mape_val if mape_val is not None else 8.0,
            "confidence_pct": round(max(0.0, min(99.9, 100.0 - (mape_val or 8.0))), 1),
            "interval_coverage": cov_val,
            "model_type": r.model_type or "ridge_seasonal",
            "observations_count": r.observations_count,
            "anchor_price": round(float(r.anchor_price), 2) if r.anchor_price is not None else None,
            "trained_at": trained_iso,
        }
    return by_horizon


def _apply_db_quantile_forecasts(
    price_forecast: Dict[str, Any],
    db_forecasts: Dict[int, Dict[str, Any]],
    anchor_modal: float,
    anchor_date: date,
) -> Dict[str, Any]:
    """Merge precomputed DB quantile rows into the Markets price_forecast response payload."""
    if not db_forecasts:
        # Still expose backward-compatible p10/p50/p90 aliases if JSON fallback is present
        for h in (15, 30, 90):
            f_obj = price_forecast.get(f"forecast_{h}d")
            if isinstance(f_obj, dict):
                low = float(f_obj.get("low_inr") or anchor_modal)
                mid = float(f_obj.get("predicted_modal_inr") or anchor_modal)
                high = float(f_obj.get("high_inr") or anchor_modal)
                low, mid, high = sorted([low, mid, high])
                f_obj.setdefault("p10", round(low, 2))
                f_obj.setdefault("p50", round(mid, 2))
                f_obj.setdefault("p90", round(high, 2))
                f_obj.setdefault("forecast_price", round(mid, 2))
                f_obj.setdefault("expected_band", {"low": round(low, 2), "high": round(high, 2), "p10": round(low, 2), "p90": round(high, 2)})
                f_obj.setdefault("mape", f_obj.get("model_mape_pct"))
        return price_forecast

    primary = db_forecasts.get(30) or db_forecasts.get(15) or db_forecasts.get(90) or next(iter(db_forecasts.values()))
    price_forecast["available"] = True
    price_forecast["source"] = "db_precomputed"
    price_forecast["model_type"] = primary["model_type"]
    price_forecast["trained_at"] = primary["trained_at"]
    price_forecast["interval_coverage"] = primary["interval_coverage"]
    price_forecast["p10"] = primary["p10"]
    price_forecast["p50"] = primary["p50"]
    price_forecast["p90"] = primary["p90"]
    price_forecast["forecast_price"] = primary["p50"]
    price_forecast["expected_band"] = primary["expected_band"]
    price_forecast["mape"] = primary["mape"]

    for h in (15, 30, 90):
        row = db_forecasts.get(h)
        if not row:
            continue
        target_dt = anchor_date + timedelta(days=h)
        pct_chg = round(((row["p50"] - anchor_modal) / anchor_modal) * 100.0, 2) if anchor_modal > 0 else 0.0
        merged = dict(price_forecast.get(f"forecast_{h}d") or {})
        merged.update(row)
        merged.update(
            {
                "anchor_date": anchor_date.isoformat(),
                "target_date": target_dt.isoformat(),
                "target_month": MONTH_NAMES[target_dt.month - 1],
                "horizon_label": f"{h}-Day Forecast ({target_dt.strftime('%d %b %Y')})",
                "expected_change_pct": pct_chg,
                "source": "db_precomputed",
            }
        )
        price_forecast[f"forecast_{h}d"] = merged

    return price_forecast


# Major Karnataka APMC/taluk coordinates for proximity ranking (falls back to location_service.KARNATAKA_DISTRICT_COORDS)
KARNATAKA_APMC_COORDS: Dict[str, Tuple[float, float]] = {
    "sagar": (14.1670, 75.0297),
    "sagara": (14.1670, 75.0297),
    "thirthahalli": (13.6880, 75.2428),
    "tirthahalli": (13.6880, 75.2428),
    "shikaripura": (14.2692, 75.3526),
    "shikaripur": (14.2692, 75.3526),
    "soraba": (14.3775, 75.0954),
    "sorab": (14.3775, 75.0954),
    "hosanagara": (13.9167, 75.0667),
    "hosanagar": (13.9167, 75.0667),
    "bhadravathi": (13.8485, 75.7050),
    "bhadravati": (13.8485, 75.7050),
    "honnali": (14.2426, 75.6472),
    "channagiri": (14.0226, 75.9255),
    "tarikere": (13.7086, 75.8147),
    "kadur": (13.5535, 76.0128),
    "birur": (13.6003, 75.9739),
    "koppa": (13.5378, 75.3627),
    "sringeri": (13.4170, 75.2528),
    "narasimharajapura": (13.6186, 75.5150),
    "nr pura": (13.6186, 75.5150),
    "balehonnur": (13.3504, 75.4651),
    "arsikere": (13.3143, 76.2562),
    "tiptur": (13.2571, 76.4777),
    "siddapur": (14.3422, 74.8899),
    "siddapura": (14.3422, 74.8899),
    "sirsi": (14.6196, 74.8354),
    "yellapur": (14.9628, 74.7124),
    "kumta": (14.4285, 74.4189),
    "mundgod": (14.9704, 75.0376),
    "byadgi": (14.6774, 75.4876),
    "ranebennur": (14.6203, 75.6279),
    "gangavathi": (15.4319, 76.5280),
    "gangavati": (15.4319, 76.5280),
    "koppal": (15.3547, 76.1548),
    "sindhanur": (15.7686, 76.7547),
    "manvi": (15.9977, 77.0499),
    "srinivaspur": (13.3374, 78.2102),
    "chintamani": (13.4017, 78.0551),
    "chikkaballapur": (13.4355, 77.7315),
    "yeshwanthpur": (13.0285, 77.5409),
    "kr market": (12.9634, 77.5772),
    "hubballi": (15.3647, 75.1240),
    "karkala": (13.2156, 74.9962),
    "puttur": (12.7687, 75.2071),
    "bantwal": (12.8899, 75.0352),
    "sulya": (12.5646, 75.3881),
    "sullia": (12.5646, 75.3881),
    "belthangady": (12.9896, 75.2804),
    "moodabidri": (13.0685, 74.9958),
    "chamarajanagar": (11.9261, 76.9437),
    "chamarajanagara": (11.9261, 76.9437),
}

# Neighboring Karnataka districts used only when APMC/district coordinates are unavailable
KARNATAKA_NEIGHBORING_DISTRICTS: Dict[str, Tuple[str, ...]] = {
    "Shivamogga": ("Davanagere", "Chikkamagaluru", "Uttara Kannada", "Haveri", "Udupi"),
    "Chikkamagaluru": ("Shivamogga", "Hassan", "Udupi", "Dakshina Kannada", "Chitradurga"),
    "Uttara Kannada": ("Shivamogga", "Haveri", "Dharwad", "Belagavi", "Udupi"),
    "Davanagere": ("Shivamogga", "Haveri", "Chitradurga", "Ballari"),
    "Haveri": ("Shivamogga", "Davanagere", "Dharwad", "Gadag", "Uttara Kannada"),
    "Udupi": ("Shivamogga", "Chikkamagaluru", "Dakshina Kannada", "Uttara Kannada"),
    "Dakshina Kannada": ("Udupi", "Chikkamagaluru", "Hassan", "Kodagu"),
    "Hassan": ("Chikkamagaluru", "Dakshina Kannada", "Kodagu", "Mysuru", "Mandya", "Tumakuru"),
    "Tumakuru": ("Hassan", "Chitradurga", "Mandya", "Bengaluru Urban", "Kolar"),
    "Koppal": ("Raichur", "Ballari", "Gadag", "Bagalkot"),
    "Raichur": ("Koppal", "Ballari", "Yadgir", "Kalaburagi"),
    "Dharwad": ("Haveri", "Gadag", "Belagavi", "Uttara Kannada"),
    "Belagavi": ("Dharwad", "Bagalkot", "Uttara Kannada"),
    "Mysuru": ("Mandya", "Hassan", "Kodagu", "Chamarajanagar"),
}


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometers between two lat/lon points."""
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _resolve_apmc_coords(market_name: Optional[str], district: Optional[str] = None) -> Optional[Tuple[float, float]]:
    """Resolve (lat, lon) for a Karnataka APMC using APMC-level towns first, then district HQ coords."""
    mkt_low = re.sub(r"[^a-z0-9\s]", " ", str(market_name or "").lower())
    mkt_low = re.sub(r"\s+", " ", mkt_low).strip()
    if mkt_low:
        for key, coords in sorted(KARNATAKA_APMC_COORDS.items(), key=lambda kv: len(kv[0]), reverse=True):
            if re.search(rf"\b{re.escape(key)}\b", mkt_low):
                return coords
        for key, val in sorted(KARNATAKA_DISTRICT_COORDS.items(), key=lambda kv: len(kv[0]), reverse=True):
            if re.search(rf"\b{re.escape(key)}\b", mkt_low):
                return (float(val[0]), float(val[1]))

    if district:
        norm_dist = normalize_district(district, fallback="")
        for candidate in (norm_dist.lower(), str(district).strip().lower()):
            if not candidate:
                continue
            if candidate in KARNATAKA_DISTRICT_COORDS:
                val = KARNATAKA_DISTRICT_COORDS[candidate]
                return (float(val[0]), float(val[1]))
            if candidate in KARNATAKA_APMC_COORDS:
                return KARNATAKA_APMC_COORDS[candidate]
    return None


def _variety_sql_candidates(canonical: str, selected_variety: str) -> List[str]:
    """Return lowercase raw variety strings that normalize to selected_variety for lightweight SQL filtering."""
    target_norm = normalize_variety(canonical, selected_variety) or selected_variety
    candidates = {selected_variety.strip().lower(), target_norm.strip().lower()}
    if canonical in ARECA_NUT_LEGACY_NAMES:
        for alias, norm in ARECA_VARIETY_ALIASES.items():
            if norm == target_norm:
                candidates.add(alias.strip().lower())
    elif canonical in PADDY_DB_NAMES or "paddy" in str(canonical or "").lower():
        for alias, norm in PADDY_VARIETY_ALIASES.items():
            if norm == target_norm:
                candidates.add(alias.strip().lower())
    return sorted(c for c in candidates if c)


def get_nearest_mandi_comparison(
    db: Session,
    commodity: str,
    current_market: str,
    current_district: Optional[str],
    variety: Optional[str],
    current_modal_price: float,
    state: str = "Karnataka",
    today_ist: Optional[date] = None,
) -> Optional[Dict[str, Any]]:
    """
    Lightweight SQL lookup for the closest neighbor APMC trading the SAME commodity and normalized variety.
    Uses a window-function subquery (1 row per APMC) so full historical tables are never loaded into RAM.
    Prefers quotes from the last 30 days and falls back to the latest available quote if older.
    """
    if not current_modal_price or float(current_modal_price) <= 0:
        return None

    canonical = resolve_commodity_slug(commodity)
    cat_entry = find_catalog_entry(canonical) or find_catalog_entry(commodity)
    if cat_entry:
        canonical = cat_entry["name"]

    cur_mkt_clean = str(current_market or "").strip()
    cur_dist_norm = normalize_district(current_district, fallback="") if current_district else ""
    var_clean = str(variety or "").strip()
    is_general = var_clean.lower() in {"", "general", "standard", "all", "untagged"}
    norm_var = None if is_general else (normalize_variety(canonical, var_clean) or var_clean)

    def _query_latest_per_apmc(min_date: Optional[date]) -> List[Any]:
        filters = [
            models.MarketPriceHistory.commodity.in_(_commodity_db_names(canonical)),
            models.MarketPriceHistory.state == state,
            models.MarketPriceHistory.source.in_(REAL_SOURCES),
            models.MarketPriceHistory.modal_price_inr > 0,
            func.lower(func.trim(models.MarketPriceHistory.market_name)) != cur_mkt_clean.lower(),
        ]
        if min_date is not None:
            filters.append(models.MarketPriceHistory.arrival_date >= min_date)
        if norm_var is not None:
            sql_vars = _variety_sql_candidates(canonical, norm_var)
            filters.append(func.lower(func.trim(models.MarketPriceHistory.variety)).in_(sql_vars))
        else:
            filters.append(
                or_(
                    models.MarketPriceHistory.variety.is_(None),
                    func.trim(models.MarketPriceHistory.variety) == "",
                )
            )

        rn = func.row_number().over(
            partition_by=func.lower(func.trim(models.MarketPriceHistory.market_name)),
            order_by=[
                models.MarketPriceHistory.arrival_date.desc(),
                models.MarketPriceHistory.recorded_at.desc(),
            ],
        ).label("rn")

        subq = (
            db.query(
                models.MarketPriceHistory.market_name.label("market_name"),
                models.MarketPriceHistory.district.label("district"),
                models.MarketPriceHistory.variety.label("variety"),
                models.MarketPriceHistory.modal_price_inr.label("modal_price_inr"),
                models.MarketPriceHistory.arrival_date.label("arrival_date"),
                rn,
            )
            .filter(*filters)
            .subquery()
        )
        return (
            db.query(
                subq.c.market_name,
                subq.c.district,
                subq.c.variety,
                subq.c.modal_price_inr,
                subq.c.arrival_date,
            )
            .filter(subq.c.rn == 1)
            .all()
        )

    ref_today = today_ist or get_ist_today()
    cutoff_30d = ref_today - timedelta(days=30)
    try:
        rows = _query_latest_per_apmc(min_date=cutoff_30d)
        if not rows:
            rows = _query_latest_per_apmc(min_date=None)
    except Exception as exc:
        logger.warning("[Agmarknet] Nearest mandi query failed for (%s, %s, %s): %s", canonical, cur_mkt_clean, norm_var, exc)
        return None

    if not rows:
        return None

    cur_coords = _resolve_apmc_coords(cur_mkt_clean, cur_dist_norm)
    neighbor_dists = set(KARNATAKA_NEIGHBORING_DISTRICTS.get(cur_dist_norm, ()))

    ranked_candidates: List[Tuple[Tuple[int, int, int], Dict[str, Any]]] = []
    for row in rows:
        cand_market = str(row.market_name or "").strip()
        if not cand_market or cand_market.lower() == cur_mkt_clean.lower():
            continue
        cand_var_norm = normalize_variety(canonical, row.variety)
        if norm_var is not None and cand_var_norm != norm_var:
            continue
        if norm_var is None and cand_var_norm is not None:
            continue
        try:
            cand_modal = float(row.modal_price_inr)
        except (TypeError, ValueError):
            continue
        if cand_modal <= 0 or not is_valid_commodity_price_bounds(canonical, modal_price=cand_modal):
            continue

        cand_dist_norm = normalize_district(row.district, fallback="") if row.district else ""
        cand_coords = _resolve_apmc_coords(cand_market, cand_dist_norm)
        dist_km: Optional[int] = None
        if cur_coords and cand_coords:
            dist_km = int(round(_haversine_km(cur_coords[0], cur_coords[1], cand_coords[0], cand_coords[1])))
            rank_key = (0, dist_km, -row.arrival_date.toordinal())
        elif cur_dist_norm and cand_dist_norm and cand_dist_norm == cur_dist_norm:
            rank_key = (1, 0, -row.arrival_date.toordinal())
        elif cand_dist_norm and cand_dist_norm in neighbor_dists:
            rank_key = (2, 0, -row.arrival_date.toordinal())
        else:
            rank_key = (3, 0, -row.arrival_date.toordinal())

        ranked_candidates.append((
            rank_key,
            {
                "neighbor_market": cand_market,
                "neighbor_district": cand_dist_norm or None,
                "distance_km": dist_km,
                "variety": norm_var or "General",
                "neighbor_modal_price": round(cand_modal, 2),
                "neighbor_rate_date": row.arrival_date.isoformat(),
                "rate_date_obj": row.arrival_date,
            },
        ))

    if not ranked_candidates:
        return None

    ranked_candidates.sort(key=lambda item: item[0])
    best = ranked_candidates[0][1]

    cur_modal_f = round(float(current_modal_price), 2)
    nbr_modal_f = float(best["neighbor_modal_price"])
    diff_rs = round(nbr_modal_f - cur_modal_f, 2)
    diff_pct = round((diff_rs / cur_modal_f) * 100.0, 1) if cur_modal_f > 0 else 0.0

    clean_crop = clean_crop_display_name(canonical)
    var_label = best["variety"]
    cur_short = re.sub(r"\s+APMC\b.*$", "", cur_mkt_clean, flags=re.IGNORECASE).strip() or cur_mkt_clean
    unit_en = cat_entry.get("unit", "quintal") if cat_entry else "quintal"
    unit_kn = translate_unit(unit_en, "kn")
    crop_kn = translate_commodity_name(canonical, "kn")
    date_disp = best["rate_date_obj"].strftime("%d %b %Y")
    dist_en = f", ~{best['distance_km']} km" if best["distance_km"] is not None else ""
    dist_kn = f", ಸುಮಾರು {best['distance_km']} ಕಿ.ಮೀ." if best["distance_km"] is not None else ""

    if diff_rs > 0:
        comparison_en = (
            f"Nearest mandi ({best['neighbor_market']}{dist_en}) is trading {clean_crop} ({var_label}) "
            f"at ₹{nbr_modal_f:,.0f}/{unit_en} (+₹{diff_rs:,.0f} / +{abs(diff_pct):.1f}% higher than "
            f"{cur_short} as of {date_disp})."
        )
        comparison_kn = (
            f"ಹತ್ತಿರದ ಮಂಡಿ ({best['neighbor_market']}{dist_kn}) ನಲ್ಲಿ {crop_kn} ({var_label}) ದರ "
            f"₹{nbr_modal_f:,.0f}/{unit_kn} ({cur_short} ಗಿಂತ +₹{diff_rs:,.0f} / +{abs(diff_pct):.1f}% ಹೆಚ್ಚು, ದಿನಾಂಕ {date_disp})."
        )
    elif diff_rs < 0:
        comparison_en = (
            f"Nearest mandi ({best['neighbor_market']}{dist_en}) is trading {clean_crop} ({var_label}) "
            f"at ₹{nbr_modal_f:,.0f}/{unit_en} (-₹{abs(diff_rs):,.0f} / -{abs(diff_pct):.1f}% lower than "
            f"{cur_short} as of {date_disp}) — selling locally is better."
        )
        comparison_kn = (
            f"ಹತ್ತಿರದ ಮಂಡಿ ({best['neighbor_market']}{dist_kn}) ನಲ್ಲಿ {crop_kn} ({var_label}) ದರ "
            f"₹{nbr_modal_f:,.0f}/{unit_kn} ({cur_short} ಗಿಂತ -₹{abs(diff_rs):,.0f} / -{abs(diff_pct):.1f}% ಕಡಿಮೆ, ದಿನಾಂಕ {date_disp}) — ಸ್ಥಳೀಯವಾಗಿ ಮಾರಾಟ ಮಾಡುವುದು ಉತ್ತಮ."
        )
    else:
        comparison_en = (
            f"Nearest mandi ({best['neighbor_market']}{dist_en}) is trading {clean_crop} ({var_label}) "
            f"at ₹{nbr_modal_f:,.0f}/{unit_en} (same as {cur_short} as of {date_disp})."
        )
        comparison_kn = (
            f"ಹತ್ತಿರದ ಮಂಡಿ ({best['neighbor_market']}{dist_kn}) ನಲ್ಲಿ {crop_kn} ({var_label}) ದರ "
            f"₹{nbr_modal_f:,.0f}/{unit_kn} ({cur_short} ದರಕ್ಕೆ ಸಮ, ದಿನಾಂಕ {date_disp})."
        )

    return {
        "neighbor_market": best["neighbor_market"],
        "neighbor_district": best["neighbor_district"],
        "distance_km": best["distance_km"],
        "variety": var_label,
        "neighbor_modal_price": nbr_modal_f,
        "neighbor_rate_date": best["neighbor_rate_date"],
        "current_modal_price": cur_modal_f,
        "price_diff_rs": diff_rs,
        "price_diff_pct": diff_pct,
        "comparison_en": comparison_en,
        "comparison_kn": comparison_kn,
    }


def get_mandi_variety_analytics(
    db: Session,
    commodity_name: str,
    market_name: str,
    variety: Optional[str] = None,
    state: str = "Karnataka",
    language: str = "en-IN",
    today_ist: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Level 3 endpoint helper: return analytics strictly scoped to (commodity, market_name, variety):
    - Today's / latest Min, Modal, Max rates
    - 1-Year historical trend series (relative 1Y-median outlier-sanitized)
    - 6-Year historical trend series (monthly averages, relative 1Y-median outlier-sanitized)
    - 15-30 Day Price Forecast & Seasonal Insight + Advice & Suggestion
    - Past 15 and 30 Days Price History table
    """
    ensure_market_price_history_variety_column(db)
    canonical = resolve_commodity_slug(commodity_name)
    cat_entry = find_catalog_entry(canonical) or find_catalog_entry(commodity_name)
    if cat_entry:
        canonical = cat_entry["name"]

    unit_val = cat_entry.get("unit", "quintal") if cat_entry else "quintal"
    norm_lang = language_config.normalize_language_code(language, default="en-IN")
    short_lang = to_short_lang(norm_lang, default="en")
    loc_unit = translate_unit(unit_val, short_lang)

    target_mkt = resolve_mandi_in_db(db, canonical, state, market_name)
    raw_var_req = (variety or "").strip()
    is_general_req = raw_var_req.lower() in {"", "general", "standard", "all", "untagged"}

    raw_rows = (
        db.query(models.MarketPriceHistory)
        .filter(
            models.MarketPriceHistory.commodity.in_(_commodity_db_names(canonical)),
            models.MarketPriceHistory.state == state,
            models.MarketPriceHistory.market_name.ilike(target_mkt),
            models.MarketPriceHistory.source.in_(REAL_SOURCES),
        )
        .order_by(
            models.MarketPriceHistory.arrival_date.asc(),
            models.MarketPriceHistory.recorded_at.desc(),
        )
        .all()
    )

    # Resolve variety slug against varieties present in this mandi
    selected_variety: Optional[str] = None
    if not is_general_req:
        norm_candidate = normalize_variety(canonical, raw_var_req)
        req_slug = _slugify(raw_var_req)
        present_vars = {
            v for v in (normalize_variety(canonical, getattr(r, "variety", None)) for r in raw_rows) if v
        }
        if norm_candidate and norm_candidate in present_vars:
            selected_variety = norm_candidate
        else:
            for pv in present_vars:
                if _slugify(pv) == req_slug:
                    selected_variety = pv
                    break
            if selected_variety is None:
                selected_variety = norm_candidate

    if selected_variety:
        scoped_raw = [
            r for r in raw_rows
            if normalize_variety(canonical, getattr(r, "variety", None)) == selected_variety
        ]
    elif raw_var_req.lower() in {"general", "standard", "untagged"}:
        scoped_raw = [
            r for r in raw_rows
            if not str(getattr(r, "variety", "") or "").strip()
        ]
    else:
        scoped_raw = [
            r for r in raw_rows
            if normalize_variety(canonical, getattr(r, "variety", None)) is not None
            or not str(getattr(r, "variety", "") or "").strip()
        ]

    # Compute trailing 1-year median scoped to this variety first, falling back to mandi/commodity median
    scoped_median = _compute_trailing_1y_median(scoped_raw) or _compute_trailing_1y_median(raw_rows)
    scoped = _clean_rows_with_sanitized_prices(canonical, scoped_raw, ref_median=scoped_median)
    deduped = _dedupe_daily_rows(scoped)

    if not deduped:
        return {
            "commodity": canonical,
            "commodity_slug": _slugify(canonical),
            "display_name": clean_crop_display_name(canonical),
            "market_name": target_mkt,
            "market_slug": _slugify(target_mkt),
            "district": "",
            "state": state,
            "variety": selected_variety or ("General" if raw_var_req else None),
            "variety_slug": _slugify(selected_variety or ("General" if raw_var_req else "")),
            "unit": unit_val,
            "unit_localized": loc_unit,
            "has_data": False,
            "latest_date": None,
            "latest_rate_date": None,
            "data_age_days": None,
            "is_stale": False,
            "stale_warning": None,
            "latest_rates": None,
            "momentum_15d": _compute_momentum_15d([], unit=unit_val),
            "high_15d": None,
            "low_15d": None,
            "spread_15d": None,
            "min_max_spread": None,
            "series_1y": [],
            "series_6y": [],
            "monthly_history_6y": [],
            "history_30d": [],
            "price_forecast": compute_commodity_price_forecast(
                commodity_name=canonical,
                state=state,
                live_modal_price=None,
                language=norm_lang,
                unit=unit_val,
                cat_entry=cat_entry,
                variety=selected_variety,
            ),
            "nearest_mandi_comparison": None,
            "advice_suggestion": None,
        }

    resolved_market = deduped[-1][0].market_name
    resolved_district = normalize_district(deduped[-1][0].district, fallback="")
    latest_date_obj = deduped[-1][0].arrival_date
    latest_prices = deduped[-1][1]

    # Scope to 6-year window anchored on latest_date_obj
    min_year_6y = latest_date_obj.year - 5
    rows_6y = [(r, p) for r, p in deduped if r.arrival_date.year >= min_year_6y]
    cutoff_1y = latest_date_obj - timedelta(days=365)
    rows_1y = [(r, p) for r, p in deduped if r.arrival_date >= cutoff_1y]

    def _to_daily_point(rec: models.MarketPriceHistory, prices: Tuple[float, float, float]) -> Dict[str, Any]:
        d = rec.arrival_date
        return {
            "date": d.isoformat(),
            "arrival_date": d.isoformat(),
            "label": d.strftime("%d %b %y"),
            "short_label": d.strftime("%d %b"),
            "display_date": d.strftime("%d %b %Y"),
            "min_price_inr": prices[0],
            "modal_price_inr": prices[1],
            "max_price_inr": prices[2],
            "variety": normalize_variety(canonical, getattr(rec, "variety", None)),
            "source": rec.source,
        }

    series_1y = [_to_daily_point(r, p) for r, p in rows_1y]

    by_ym: Dict[Tuple[int, int], List[Tuple[float, float, float]]] = {}
    for r, p in rows_6y:
        by_ym.setdefault((r.arrival_date.year, r.arrival_date.month), []).append(p)

    monthly_history_6y: List[Dict[str, Any]] = []
    for (yr, mo) in sorted(by_ym.keys()):
        pts = by_ym[(yr, mo)]
        m_name = MONTH_NAMES[mo - 1]
        monthly_history_6y.append({
            "year": yr,
            "month": mo,
            "month_name": m_name,
            "label": f"{m_name} '{str(yr)[2:]}",
            "display_date": f"{m_name} {yr}",
            "min_price_inr": round(min(x[0] for x in pts), 1),
            "modal_price_inr": round(sum(x[1] for x in pts) / len(pts), 1),
            "max_price_inr": round(max(x[2] for x in pts), 1),
            "observations": len(pts),
        })

    # For 6-year chart: use monthly series when >= 2 months exist, else daily 6Y points
    series_6y = (
        monthly_history_6y
        if len(monthly_history_6y) >= 2
        else [_to_daily_point(r, p) for r, p in rows_6y]
    )

    # Past 15 and 30 days history (chronological, up to latest 30 observations)
    history_30d = [_to_daily_point(r, p) for r, p in deduped[-30:]]
    momentum_15d = _compute_momentum_15d(history_30d, unit=unit_val)
    staleness = compute_staleness_meta(latest_date_obj, today_ist=today_ist)

    # Single unified source for historical percentile: this (commodity, market, variety) modal price series
    modals_6y = [p[1] for _, p in rows_6y]
    all_scoped_modals = modals_6y if modals_6y else [p[1] for _, p in deduped]
    if all_scoped_modals:
        below_or_eq = sum(1 for v in all_scoped_modals if v <= latest_prices[1])
        local_pct: Optional[float] = round((below_or_eq / len(all_scoped_modals)) * 100.0, 1)
    else:
        local_pct = None

    price_forecast = compute_commodity_price_forecast(
        commodity_name=canonical,
        state=state,
        live_modal_price=latest_prices[1],
        live_min_price=latest_prices[0],
        live_max_price=latest_prices[2],
        latest_date_str=latest_date_obj.isoformat(),
        monthly_history=monthly_history_6y,
        modal_series=all_scoped_modals,
        historical_percentile_override=local_pct,
        today_ist=today_ist,
        language=norm_lang,
        unit=unit_val,
        cat_entry=cat_entry,
        variety=selected_variety,
    )
    db_forecasts = _load_precomputed_db_forecasts(
        db=db,
        commodity=canonical,
        market=resolved_market,
        variety=selected_variety,
    )
    price_forecast = _apply_db_quantile_forecasts(
        price_forecast=price_forecast,
        db_forecasts=db_forecasts,
        anchor_modal=latest_prices[1],
        anchor_date=latest_date_obj,
    )

    # Refine peak/trough months strictly from this mandi+variety's own history when sufficient
    local_peaks, local_troughs = _compute_local_seasonal_peaks_and_troughs(monthly_history_6y)
    cat_seasonal = (cat_entry or {}).get("seasonal") or {}
    cat_peaks = [MONTH_NAMES[m - 1] for m in (cat_seasonal.get("peak_months") or []) if 1 <= m <= 12]
    cat_troughs = [MONTH_NAMES[m - 1] for m in (cat_seasonal.get("drop_months") or []) if 1 <= m <= 12]

    peak_months = local_peaks or (price_forecast.get("seasonal_peak_months") or []) or cat_peaks
    trough_months = local_troughs or (price_forecast.get("seasonal_trough_months") or []) or cat_troughs

    if price_forecast.get("available"):
        price_forecast["seasonal_peak_months"] = peak_months
        price_forecast["seasonal_trough_months"] = trough_months
        if local_pct is not None:
            price_forecast["historical_percentile"] = local_pct
        # Rebuild Hold vs. Sell Advisory strictly from the final (Quantile ML) forecasts & peak_months
        f15_final = price_forecast.get("forecast_15d")
        f30_final = price_forecast.get("forecast_30d")
        f90_final = price_forecast.get("forecast_90d")
        if isinstance(f15_final, dict) and isinstance(f30_final, dict) and isinstance(f90_final, dict):
            price_forecast["hold_sell_advisory"] = _build_hold_sell_advisory(
                canonical=canonical,
                anchor_modal=latest_prices[1],
                anchor_date=latest_date_obj,
                forecast_15d=f15_final,
                forecast_30d=f30_final,
                forecast_90d=f90_final,
                seasonal_peak_months=peak_months,
                seasonal_trough_months=trough_months,
                historical_percentile=local_pct if local_pct is not None else price_forecast.get("historical_percentile"),
                language=norm_lang,
                unit=unit_val,
                cat_entry=cat_entry,
                staleness=staleness,
            )
        elif isinstance(price_forecast.get("hold_sell_advisory"), dict):
            if local_pct is not None:
                price_forecast["hold_sell_advisory"]["historical_percentile"] = local_pct
                price_forecast["hold_sell_advisory"]["historical_percentile_ordinal"] = format_ordinal(local_pct)
            price_forecast["hold_sell_advisory"]["best_selling_months"] = peak_months
            price_forecast["hold_sell_advisory"]["seasonal_trough_months"] = trough_months

    # 1-Year & 6-Year summary stats for Advice & Suggestion
    modals_1y = [pt["modal_price_inr"] for pt in series_1y]
    one_year_stats = {
        "low_inr": round(min(modals_1y), 1) if modals_1y else None,
        "avg_inr": round(sum(modals_1y) / len(modals_1y), 1) if modals_1y else None,
        "high_inr": round(max(modals_1y), 1) if modals_1y else None,
        "change_pct": (
            round(((modals_1y[-1] - modals_1y[0]) / modals_1y[0]) * 100.0, 1)
            if len(modals_1y) >= 2 and modals_1y[0] > 0
            else 0.0
        ),
        "observations": len(modals_1y),
    }
    six_year_stats = {
        "low_inr": round(min(modals_6y), 1) if modals_6y else None,
        "avg_inr": round(sum(modals_6y) / len(modals_6y), 1) if modals_6y else None,
        "high_inr": round(max(modals_6y), 1) if modals_6y else None,
        "change_pct": (
            round(((modals_6y[-1] - modals_6y[0]) / modals_6y[0]) * 100.0, 1)
            if len(modals_6y) >= 2 and modals_6y[0] > 0
            else 0.0
        ),
        "months_count": len(monthly_history_6y),
        "observations": len(modals_6y),
    }

    advisory_obj = price_forecast.get("hold_sell_advisory") or {}
    pct_val = local_pct if local_pct is not None else 50.0
    pct_ordinal = format_ordinal(pct_val)
    f30_data = price_forecast.get("forecast_30d") or {}
    f30_chg = f30_data.get("expected_change_pct")
    f30_pred = f30_data.get("predicted_modal_inr")
    clean_crop = clean_crop_display_name(canonical)

    if advisory_obj.get("action") and advisory_obj.get("action_label"):
        rec_action = advisory_obj["action"]
        rec_label = advisory_obj["action_label"]
    else:
        rec_action, rec_label = _classify_percentile_advisory(pct_val)

    var_label = selected_variety or "General"
    peak_str = ", ".join(peak_months) if peak_months else "Seasonal Peak"
    trough_str = ", ".join(trough_months) if trough_months else "Harvest Glut"
    cur_modal = latest_prices[1]

    if rec_action == "sell":
        summary_text = (
            f"{clean_crop} ({var_label}) at {resolved_market} is trading at ₹{cur_modal:,.0f}/{loc_unit} "
            f"({pct_ordinal} percentile of its historical range). "
            f"With peak selling months typically in {peak_str} and off-peak lows in {trough_str}, "
            f"current rates offer a strong window to sell graded stock."
        )
    elif rec_action == "hold":
        summary_text = (
            f"{clean_crop} ({var_label}) at {resolved_market} is currently at ₹{cur_modal:,.0f}/{loc_unit} "
            f"({pct_ordinal} percentile — below the 40th percentile threshold near off-peak levels of {trough_str}). "
            f"Wait or hold storable lots toward peak months ({peak_str}) to capture stronger auction bids."
        )
    else:
        summary_text = (
            f"{clean_crop} ({var_label}) at {resolved_market} is trading at ₹{cur_modal:,.0f}/{loc_unit} "
            f"({pct_ordinal} percentile — neutral mid-range). Hold or stagger sales toward peak months ({peak_str}), "
            f"avoiding off-peak dips ({trough_str})."
        )

    if f30_pred is not None and f30_chg is not None:
        horizon_desc = f"30-day outlook (from {latest_date_obj.strftime('%d %b %Y')})" if staleness["is_stale"] else "30-day model outlook"
        summary_text += f" {horizon_desc}: ₹{f30_pred:,.0f}/{loc_unit} ({f30_chg:+.1f}%)."
    if staleness["is_stale"] and staleness["stale_warning"]:
        summary_text = f"{staleness['stale_warning']} {summary_text}"

    bullets: List[str] = []
    if staleness["is_stale"] and staleness["stale_warning"]:
        bullets.append(staleness["stale_warning"])
    if one_year_stats["low_inr"] is not None and one_year_stats["high_inr"] is not None:
        bullets.append(
            f"1-Year Range ({one_year_stats['observations']} days): ₹{one_year_stats['low_inr']:,.0f} – "
            f"₹{one_year_stats['high_inr']:,.0f}/{loc_unit} ({one_year_stats['change_pct']:+.1f}% net trend)."
        )
    if six_year_stats["low_inr"] is not None and six_year_stats["high_inr"] is not None:
        bullets.append(
            f"6-Year Range ({six_year_stats['months_count']} months): ₹{six_year_stats['low_inr']:,.0f} – "
            f"₹{six_year_stats['high_inr']:,.0f}/{loc_unit} (avg ₹{six_year_stats['avg_inr']:,.0f})."
        )
    bullets.append(f"Peak Selling Months: {peak_str} · Off-Peak Months: {trough_str}.")
    bullets.append(f"Current Price Percentile: {pct_ordinal} percentile in {resolved_market} ({var_label}).")

    advice_suggestion = {
        "recommendation": rec_action,
        "action_label": rec_label,
        "summary": summary_text,
        "peak_selling_months": peak_months,
        "off_peak_months": trough_months,
        "current_price_percentile": local_pct,
        "current_price_percentile_ordinal": pct_ordinal,
        "is_stale": staleness["is_stale"],
        "data_age_days": staleness["data_age_days"],
        "stale_warning": staleness["stale_warning"],
        "one_year_stats": one_year_stats,
        "six_year_stats": six_year_stats,
        "bullets": bullets,
    }

    variety_spread = round(latest_prices[2] - latest_prices[0], 1)

    nearest_mandi_comparison = get_nearest_mandi_comparison(
        db=db,
        commodity=canonical,
        current_market=resolved_market,
        current_district=resolved_district,
        variety=selected_variety,
        current_modal_price=latest_prices[1],
        state=state,
        today_ist=today_ist,
    )

    return {
        "commodity": canonical,
        "commodity_slug": _slugify(canonical),
        "display_name": clean_crop,
        "market_name": resolved_market,
        "market_slug": _slugify(resolved_market),
        "district": resolved_district,
        "state": state,
        "variety": var_label,
        "variety_slug": _slugify(var_label),
        "unit": unit_val,
        "unit_localized": loc_unit,
        "has_data": True,
        "latest_date": latest_date_obj.isoformat(),
        "latest_rate_date": staleness["latest_rate_date"],
        "data_age_days": staleness["data_age_days"],
        "is_stale": staleness["is_stale"],
        "stale_warning": staleness["stale_warning"],
        "latest_rates": {
            "arrival_date": latest_date_obj.isoformat(),
            "display_date": latest_date_obj.strftime("%d %b %Y"),
            "min_price": latest_prices[0],
            "modal_price": latest_prices[1],
            "max_price": latest_prices[2],
            "source": deduped[-1][0].source,
        },
        "momentum_15d": momentum_15d,
        "high_15d": momentum_15d.get("high_15d"),
        "low_15d": momentum_15d.get("low_15d"),
        "spread_15d": momentum_15d.get("spread_15d"),
        "min_max_spread": variety_spread,
        "series_1y": series_1y,
        "series_6y": series_6y,
        "monthly_history_6y": monthly_history_6y,
        "history_30d": history_30d,
        "price_forecast": price_forecast,
        "p10": price_forecast.get("p10"),
        "p50": price_forecast.get("p50"),
        "p90": price_forecast.get("p90"),
        "model_type": price_forecast.get("model_type"),
        "trained_at": price_forecast.get("trained_at"),
        "interval_coverage": price_forecast.get("interval_coverage"),
        "expected_band": price_forecast.get("expected_band"),
        "forecast_price": price_forecast.get("forecast_price"),
        "mape": price_forecast.get("mape"),
        "nearest_mandi_comparison": nearest_mandi_comparison,
        "advice_suggestion": advice_suggestion,
    }
