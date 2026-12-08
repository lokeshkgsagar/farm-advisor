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
from pathlib import Path
import re
import socket
import statistics
import threading
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

import httpx
from sqlalchemy import case, insert, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

import config
import language_config
from market_i18n import localize_storage_text, to_short_lang, translate_commodity_name, translate_unit
import models
from commodity_catalog import EXPANDED_ALIASES, find_catalog_entry, normalize_category
from database import utc_now

logger = logging.getLogger("agmarknet")

DATA_GOV_RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
DATA_GOV_URL = f"https://api.data.gov.in/resource/{DATA_GOV_RESOURCE_ID}"
ENAM_TRADE_DATA_URL = "https://enam.gov.in/web/Ajax_ctrl/trade_data_list"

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
CSV_SOURCE_DB_VALUE = "agmarknet_official_csv"
CEDA_HISTORICAL_SOURCE_DB_VALUE = "ceda_agmarknet_historical"
REAL_SOURCES: Tuple[str, str, str] = (
    LIVE_SOURCE_DB_VALUE,
    CSV_SOURCE_DB_VALUE,
    CEDA_HISTORICAL_SOURCE_DB_VALUE,
)

LIVE_SOURCE_LABEL = "Live Agmarknet Synced"
CSV_SOURCE_LABEL = "Agmarknet Official CSV"
CEDA_HISTORICAL_SOURCE_LABEL = "CEDA Agmarknet Historical"
NO_DATA_LABEL = "Awaiting Agmarknet Sync"
LIVE_SYNC_FRESH_HOURS = 6

MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

ARECA_NUT_COMMODITY_NAME = "Areca Nut (Chali)"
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
    """Normalize Karnataka/Malnad Areca Nut variety strings (never maps Pepper to Areca)."""
    if raw_variety is None:
        return None
    orig = re.sub(r"\s+", " ", str(raw_variety).strip())
    if not orig:
        return None
    low = orig.lower()
    if low in {"all", "all varieties", "any", "none", "null", "nr", "na", "n/a", "-", "--", "arecanut", "areca", "areca nut", "areca nut (chali)", "betelnut", "supari", "arecanut(betelnut/supari)"}:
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
    if low in {"other", "faq", "local", "desi"}:
        return None
    return orig[:100]


def normalize_variety(commodity: str, raw_variety: Optional[str]) -> Optional[str]:
    """Normalize commodity variety; uses Malnad catalog for Areca Nut."""
    if raw_variety is None:
        return None
    if commodity == ARECA_NUT_COMMODITY_NAME:
        return normalize_areca_variety(raw_variety)
    cleaned = re.sub(r"\s+", " ", str(raw_variety).strip())
    if not cleaned or cleaned.lower() in {"all", "all varieties", "any", "none", "null", "nr", "na", "n/a", "-", "--"}:
        return None
    return cleaned[:100]

# Primary Karnataka APMC fallback metadata (only used if upstream record omits market/district)
PRIMARY_MANDI_META: Dict[str, Tuple[str, str]] = {
    "Areca Nut (Chali)": ("Shivamogga APMC", "Shivamogga"),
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
    "arecanut": "Areca Nut (Chali)",
    "arecanut(betelnut/supari)": "Areca Nut (Chali)",
    "betelnut": "Areca Nut (Chali)",
    "supari": "Areca Nut (Chali)",
    "paddy(dhan)": "Paddy (Fine)",
    "paddy(dhan)(common)": "Paddy (Fine)",
    "paddy(dhan)(basmati)": "Paddy (Fine)",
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
    ("arecanut", "Areca Nut (Chali)"),
    ("areca", "Areca Nut (Chali)"),
    ("betelnut", "Areca Nut (Chali)"),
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
    return source in (LIVE_SOURCE_DB_VALUE, LIVE_SOURCE_LABEL)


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
    dist = (district or default_dist).strip()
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
) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """
    Deduplicate incoming mandi observations in memory by (commodity, state, market, arrival_date),
    prefetch existing rows for the batch's (commodity, state, arrival_date) keys in a single SELECT,
    and perform a chunked multi-row ON CONFLICT DO UPDATE upsert (or prefetched ORM fallback)
    so multi-lot records on the same day never trigger UNIQUE constraint failures.
    Returns {state: {commodity: [entry, ...]}}.
    """
    deduped: Dict[Tuple[str, str, str, date], Dict[str, Any]] = {}
    for obs in observations:
        key = (obs["commodity"], obs["state"], obs["market"], obs["arrival_date"])
        obs_var = obs.get("variety")
        prev = deduped.get(key)
        if prev is None:
            deduped[key] = {
                "commodity": obs["commodity"],
                "variety": obs_var,
                "state": obs["state"],
                "market": obs["market"],
                "district": obs["district"],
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
            if obs["district"] and obs["district"] != "Bengaluru Urban":
                prev["district"] = obs["district"]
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


def _latest_live_sync_at(db: Session, state: Optional[str] = None) -> Optional[datetime]:
    query = db.query(models.MarketPriceHistory.recorded_at).filter(
        models.MarketPriceHistory.source == LIVE_SOURCE_DB_VALUE
    )
    if state:
        query = query.filter(models.MarketPriceHistory.state == state)
    row = query.order_by(models.MarketPriceHistory.recorded_at.desc()).first()
    return row[0] if row else None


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
        avg_modal = round(sum(e["modal"] for e in latest_entries) / len(latest_entries), 1)
        min_rate = round(min(e["min"] for e in latest_entries), 1)
        max_rate = round(max(e["max"] for e in latest_entries), 1)
        top_rep = max(latest_entries, key=lambda x: x["modal"])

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
) -> Dict[str, Any]:
    """
    Validate, normalize official Agmarknet/e-NAM/CEDA commodity names, deduplicate by
    (commodity, state, market_name, arrival_date), and safely upsert into MarketPriceHistory
    (preserving existing agmarknet_live rows when ingesting historical/CSV sources) +
    optional live ticker/cache updates.
    """
    if source not in REAL_SOURCES:
        raise ValueError(f"Unsupported MarketPriceHistory source '{source}'; must be one of {REAL_SOURCES}")
    ensure_market_price_history_variety_column(db)
    should_update_ticker = (source == LIVE_SOURCE_DB_VALUE) if update_ticker is None else bool(update_ticker)
    now = utc_now()
    effective_key_configured = config.has_data_gov() if key_configured is None else bool(key_configured)
    parsed_observations: List[Dict[str, Any]] = []

    for rec in records or []:
        if not isinstance(rec, dict):
            continue
        raw_comm = str(rec.get("commodity") or rec.get("commodity_name") or "").strip()
        if not raw_comm:
            continue
        canonical = resolve_canonical_commodity(raw_comm)
        if not find_catalog_entry(canonical):
            continue

        modal_p = _parse_price(rec.get("modal_price"))
        if modal_p is None:
            continue
        min_p = _parse_price(rec.get("min_price")) or modal_p
        max_p = _parse_price(rec.get("max_price")) or modal_p
        if min_p > max_p:
            min_p, max_p = max_p, min_p

        rec_state = str(rec.get("state") or state).strip() or state
        market = str(rec.get("market") or rec.get("apmc") or f"{rec_state} APMC").strip()
        district = str(rec.get("district") or "").strip() or "Bengaluru Urban"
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

    if not parsed_observations:
        existing_last_sync = _latest_live_sync_at(db, state=state)
        return {
            "live": False,
            "key_configured": effective_key_configured,
            "state": state,
            "upstream_source": upstream_source,
            "records_fetched": len(records or []),
            "commodities_updated": 0,
            "synced_count": 0,
            "commodities": [],
            "last_synced_at": existing_last_sync.isoformat() if existing_last_sync else None,
            "data_source": LIVE_SOURCE_LABEL if existing_last_sync else NO_DATA_LABEL,
            "error": "No catalog commodities matched upstream records",
        }

    synced_comms_set = set()
    synced_count = 0
    try:
        aggregated_by_state = _deduplicate_and_upsert_observations(
            db=db,
            observations=parsed_observations,
            source=source,
            now=now,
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
            "key_configured": effective_key_configured,
            "state": state,
            "upstream_source": upstream_source,
            "records_fetched": len(records or []),
            "commodities_updated": 0,
            "synced_count": 0,
            "commodities": [],
            "last_synced_at": existing_last_sync.isoformat() if existing_last_sync else None,
            "data_source": LIVE_SOURCE_LABEL if existing_last_sync else NO_DATA_LABEL,
            "error": str(exc),
        }

    synced_comms = sorted(synced_comms_set)
    latest_sync = _latest_live_sync_at(db, state=state) or (now if synced_count > 0 else None)

    return {
        "live": synced_count > 0 and source == LIVE_SOURCE_DB_VALUE,
        "key_configured": effective_key_configured,
        "state": state,
        "source": source,
        "upstream_source": upstream_source,
        "records_fetched": len(records or []),
        "commodities_updated": len(synced_comms),
        "synced_count": synced_count,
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
            "district": str(item.get("district") or apmc_name or "Bengaluru Urban").strip(),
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
) -> Dict[str, Any]:
    """
    Fetch recent state APMC mandi prices from data.gov.in Agmarknet API in a single batch
    (filters[state]=<state>&limit=500) over forced IPv4 transport. If data.gov.in is unreachable
    (ConnectError / OSError / No route to host), falls back to public e-NAM trade data before failing.
    """
    key_configured = config.has_data_gov()
    existing_last_sync = _latest_live_sync_at(db, state=state)

    if not key_configured:
        return {
            "live": False,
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

    try:
        with _ipv4_only_socket_resolution():
            with httpx.Client(**client_kwargs) as client:
                resp = client.get(DATA_GOV_URL, params=params)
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
    except (httpx.ConnectError, httpx.TransportError, OSError) as exc:
        network_error = str(exc)
        logger.warning("[Agmarknet Sync] data.gov.in network error for state=%s (%s); trying e-NAM fallback", state, exc)
    except Exception as exc:
        logger.warning("[Agmarknet Sync] Fetch failed for state=%s: %s", state, exc)
        return {
            "live": False,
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
            )
            res["fallback_used"] = True
            res["data_gov_error"] = network_error
            return res

        combined_err = f"data.gov.in unreachable ({network_error}); e-NAM fallback failed ({enam_err})"
        logger.warning("[Agmarknet Sync] All live sources failed for state=%s: %s", state, combined_err)
        return {
            "live": False,
            "key_configured": True,
            "state": state,
            "records_fetched": 0,
            "commodities_updated": 0,
            "synced_count": 0,
            "last_synced_at": existing_last_sync.isoformat() if existing_last_sync else None,
            "data_source": LIVE_SOURCE_LABEL if existing_last_sync else NO_DATA_LABEL,
            "error": combined_err,
            "reason": "upstream_unreachable",
            "commodities": [],
        }

    if isinstance(payload, dict) and (payload.get("status") == "error" or payload.get("error")):
        err_msg = str(payload.get("message") or payload.get("error") or "Upstream Agmarknet error")
        return {
            "live": False,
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
    )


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
        district = _pick_csv_field(norm_row, ("district", "district name"), ("district",)) or "Bengaluru Urban"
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
) -> Dict[str, Any]:
    """Run batch Agmarknet sync only when DATA_GOV_API_KEY is configured and no agmarknet_live row exists within max_age_hours."""
    if not config.has_data_gov():
        return {"live": False, "key_configured": False, "skipped": True, "reason": "no_api_key"}

    latest_sync = _latest_live_sync_at(db, state=state)
    if latest_sync and latest_sync >= utc_now() - timedelta(hours=max_age_hours):
        return {
            "live": True,
            "key_configured": True,
            "skipped": True,
            "reason": "fresh_cache",
            "last_synced_at": latest_sync.isoformat(),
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
) -> List[Dict[str, Any]]:
    """Build variety breakdown summary (all 10 Malnad varieties for Areca Nut + any reported varieties)."""
    grouped: Dict[str, List[models.MarketPriceHistory]] = {}
    for r in rows:
        norm_v = normalize_variety(canonical, getattr(r, "variety", None))
        if norm_v:
            grouped.setdefault(norm_v, []).append(r)

    ordered_names: List[str] = []
    if canonical == ARECA_NUT_COMMODITY_NAME:
        ordered_names.extend(ARECA_MALNAD_VARIETIES)
    for name in sorted(grouped.keys()):
        if name not in ordered_names:
            ordered_names.append(name)

    out: List[Dict[str, Any]] = []
    for var_name in ordered_names:
        v_rows = grouped.get(var_name) or []
        if not v_rows:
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
        latest_d = max(r.arrival_date for r in v_rows)
        latest_rows = [r for r in v_rows if r.arrival_date == latest_d]
        modal_p = round(sum(r.modal_price_inr for r in latest_rows) / len(latest_rows), 1)
        min_p = round(min(r.min_price_inr for r in latest_rows), 1)
        max_p = round(max(r.max_price_inr for r in latest_rows), 1)
        top_r = max(latest_rows, key=lambda r: r.modal_price_inr)
        out.append({
            "variety": var_name,
            "has_data": True,
            "min_price": min_p,
            "max_price": max_p,
            "modal_price": modal_p,
            "latest_date": latest_d.isoformat(),
            "top_market": top_r.market_name,
            "market_count": len({r.market_name for r in latest_rows}),
            "observations_count": len(v_rows),
        })
    return out


def get_market_price_history_series(
    db: Session,
    commodity_name: str,
    state: str = "Karnataka",
    years: int = 6,
    sync_live: Optional[bool] = None,
    variety: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Return 100% real recorded APMC price series and latest cross-mandi observations from
    MarketPriceHistory (only source in ('agmarknet_live', 'agmarknet_official_csv', 'ceda_agmarknet_historical')).
    Supports optional `variety` filtering (e.g. Malnad Areca Nut varieties) with fallback to overall
    commodity rates for mandis that do not report sub-varieties.
    Never generates or seeds synthetic trajectories.
    """
    ensure_market_price_history_variety_column(db)
    canonical = resolve_canonical_commodity(commodity_name)
    cat_entry = find_catalog_entry(canonical) or find_catalog_entry(commodity_name)
    if cat_entry:
        canonical = cat_entry["name"]

    if sync_live is True:
        fetch_and_sync_agmarknet_prices(db, state=state, limit=500)
    elif sync_live is None:
        sync_if_stale(db, state=state, max_age_hours=LIVE_SYNC_FRESH_HOURS)

    all_rows = (
        db.query(models.MarketPriceHistory)
        .filter(
            models.MarketPriceHistory.commodity == canonical,
            models.MarketPriceHistory.state == state,
            models.MarketPriceHistory.source.in_(REAL_SOURCES),
        )
        .order_by(
            models.MarketPriceHistory.arrival_date.asc(),
            models.MarketPriceHistory.recorded_at.desc(),
        )
        .all()
    )

    if all_rows and years:
        max_yr = max(r.arrival_date.year for r in all_rows)
        min_yr = max_yr - years + 1
        all_rows = [r for r in all_rows if r.arrival_date.year >= min_yr]

    available_varieties = _compute_available_varieties(canonical, all_rows)
    selected_variety = normalize_variety(canonical, variety)
    variety_fallback_used = False
    fallback_mandi_latest: List[models.MarketPriceHistory] = []

    if selected_variety:
        matched_rows = [
            r for r in all_rows
            if normalize_variety(canonical, getattr(r, "variety", None)) == selected_variety
        ]
        if matched_rows:
            rows = matched_rows
            matched_markets = {r.market_name for r in matched_rows}
            # Fallback for mandis that do not report sub-varieties (variety IS NULL)
            markets_with_any_variety = {
                r.market_name
                for r in all_rows
                if normalize_variety(canonical, getattr(r, "variety", None)) is not None
            }
            untagged_by_market: Dict[str, models.MarketPriceHistory] = {}
            for r in all_rows:
                if (
                    r.market_name not in matched_markets
                    and r.market_name not in markets_with_any_variety
                    and normalize_variety(canonical, getattr(r, "variety", None)) is None
                ):
                    prev_r = untagged_by_market.get(r.market_name)
                    if prev_r is None or r.arrival_date >= prev_r.arrival_date:
                        untagged_by_market[r.market_name] = r
            fallback_mandi_latest = sorted(
                untagged_by_market.values(),
                key=lambda x: x.modal_price_inr,
                reverse=True,
            )
        else:
            rows = all_rows
            variety_fallback_used = bool(all_rows)
    else:
        rows = all_rows

    # Group real observations by arrival_date
    by_date: Dict[date, List[models.MarketPriceHistory]] = {}
    for r in rows:
        by_date.setdefault(r.arrival_date, []).append(r)

    sorted_dates = sorted(by_date.keys())
    history: List[Dict[str, Any]] = []
    by_year_month: Dict[Tuple[int, int], List[models.MarketPriceHistory]] = {}
    has_commodity_live = False
    has_csv_data = False
    has_ceda_data = False
    latest_recorded_at: Optional[datetime] = None

    for d in sorted_dates:
        bucket = by_date[d]
        live_rows = [b for b in bucket if b.source == LIVE_SOURCE_DB_VALUE]
        if live_rows:
            has_commodity_live = True
        if any(b.source == CSV_SOURCE_DB_VALUE for b in bucket):
            has_csv_data = True
        if any(b.source == CEDA_HISTORICAL_SOURCE_DB_VALUE for b in bucket):
            has_ceda_data = True

        # Deduplicate per market_name on date (live preferred)
        per_market: Dict[str, models.MarketPriceHistory] = {}
        for b in bucket:
            existing_b = per_market.get(b.market_name)
            if existing_b is None or (b.source == LIVE_SOURCE_DB_VALUE and existing_b.source != LIVE_SOURCE_DB_VALUE):
                per_market[b.market_name] = b
        chosen = list(per_market.values())

        for b in chosen:
            by_year_month.setdefault((d.year, d.month), []).append(b)
            if latest_recorded_at is None or (b.recorded_at and b.recorded_at > latest_recorded_at):
                latest_recorded_at = b.recorded_at

        modal_avg = round(sum(b.modal_price_inr for b in chosen) / len(chosen), 1)
        min_val = round(min(b.min_price_inr for b in chosen), 1)
        max_val = round(max(b.max_price_inr for b in chosen), 1)
        top_mkt = max(chosen, key=lambda b: b.modal_price_inr)
        m_name = MONTH_NAMES[d.month - 1]
        rep_source = LIVE_SOURCE_DB_VALUE if live_rows else chosen[0].source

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
            "market_count": len(chosen),
            "market_name": top_mkt.market_name,
            "district": top_mkt.district,
            "variety": normalize_variety(canonical, getattr(top_mkt, "variety", None)),
            "source": rep_source,
            "recorded_at": top_mkt.recorded_at.isoformat() if top_mkt.recorded_at else None,
        })

    # Real monthly summary (ONLY months that exist in DB)
    monthly_history: List[Dict[str, Any]] = []
    for (yr, mo) in sorted(by_year_month.keys()):
        m_rows = by_year_month[(yr, mo)]
        m_name = MONTH_NAMES[mo - 1]
        monthly_history.append({
            "year": yr,
            "month": mo,
            "month_name": m_name,
            "label": f"{m_name} '{str(yr)[2:]}",
            "modal_price_inr": round(sum(r.modal_price_inr for r in m_rows) / len(m_rows), 1),
            "min_price_inr": round(min(r.min_price_inr for r in m_rows), 1),
            "max_price_inr": round(max(r.max_price_inr for r in m_rows), 1),
            "observations": len(m_rows),
        })

    # Latest date cross-mandi comparison directly from real DB observations
    latest_mandi_rates: List[Dict[str, Any]] = []
    first_recorded_date = sorted_dates[0].isoformat() if sorted_dates else None
    latest_recorded_date = sorted_dates[-1].isoformat() if sorted_dates else None

    if sorted_dates:
        latest_d = sorted_dates[-1]
        per_market_latest: Dict[str, models.MarketPriceHistory] = {}
        for b in by_date[latest_d]:
            existing_b = per_market_latest.get(b.market_name)
            if existing_b is None or (b.source == LIVE_SOURCE_DB_VALUE and existing_b.source != LIVE_SOURCE_DB_VALUE):
                per_market_latest[b.market_name] = b
        latest_list = sorted(per_market_latest.values(), key=lambda x: x.modal_price_inr, reverse=True)
        for item in latest_list:
            latest_mandi_rates.append({
                "market_name": item.market_name,
                "district": item.district,
                "state": item.state,
                "arrival_date": item.arrival_date.isoformat(),
                "min_price": round(item.min_price_inr, 1),
                "max_price": round(item.max_price_inr, 1),
                "modal_price": round(item.modal_price_inr, 1),
                "variety": normalize_variety(canonical, getattr(item, "variety", None)),
                "is_variety_fallback": bool(variety_fallback_used),
                "source": item.source,
            })
        for fb in fallback_mandi_latest:
            latest_mandi_rates.append({
                "market_name": fb.market_name,
                "district": fb.district,
                "state": fb.state,
                "arrival_date": fb.arrival_date.isoformat(),
                "min_price": round(fb.min_price_inr, 1),
                "max_price": round(fb.max_price_inr, 1),
                "modal_price": round(fb.modal_price_inr, 1),
                "variety": None,
                "is_variety_fallback": True,
                "source": fb.source,
            })

    state_live_at = _latest_live_sync_at(db, state=state)
    has_live_sync = bool(has_commodity_live or state_live_at is not None)
    effective_synced_at = state_live_at or latest_recorded_at

    if has_commodity_live or (state_live_at is not None and not has_csv_data and not has_ceda_data):
        data_source_label = LIVE_SOURCE_LABEL if has_live_sync else NO_DATA_LABEL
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
    unit_val = cat_entry.get("unit", "quintal") if cat_entry else "quintal"

    # Recent daily series (last 30 recorded daily dates within 60 days of latest date, excluding older monthly averages)
    daily_30d: List[Dict[str, Any]] = []
    if sorted_dates:
        latest_d = sorted_dates[-1]
        daily_cutoff = latest_d - timedelta(days=60)
        daily_30d = [
            pt
            for pt in history
            if date.fromisoformat(pt["date"]) >= daily_cutoff
        ][-30:]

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

    price_forecast = compute_commodity_price_forecast(
        commodity_name=canonical,
        state=state,
        live_modal_price=anchor_modal,
        live_min_price=anchor_min,
        live_max_price=anchor_max,
        latest_date_str=latest_recorded_date,
        monthly_history=monthly_history,
        unit=unit_val,
        cat_entry=cat_entry,
        variety=selected_variety,
    )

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

    all_rows = (
        db.query(models.MarketPriceHistory)
        .filter(
            models.MarketPriceHistory.commodity == canonical,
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

    # Deduplicate by arrival_date (live source preferred)
    by_date: Dict[date, models.MarketPriceHistory] = {}
    for r in rows:
        prev = by_date.get(r.arrival_date)
        if prev is None or (r.source == LIVE_SOURCE_DB_VALUE and prev.source != LIVE_SOURCE_DB_VALUE):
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
        series.append({
            "arrival_date": d.isoformat(),
            "date": d.isoformat(),
            "short_label": d.strftime("%d %b"),
            "display_date": d.strftime("%d %b %Y"),
            "min_price_inr": round(float(rec.min_price_inr), 1),
            "max_price_inr": round(float(rec.max_price_inr), 1),
            "modal_price_inr": round(float(rec.modal_price_inr), 1),
            "variety": normalize_variety(canonical, getattr(rec, "variety", None)),
            "source": rec.source,
        })

    resolved_market = rows[-1].market_name if rows else target_mkt
    resolved_district = rows[-1].district if rows else ""
    mandi_momentum = _compute_momentum_15d(series[-30:], unit=unit_val)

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

    if norm_var:
        v_by_state = forecasts_data.get("varieties_by_state") or {}
        st_comms = v_by_state.get(state) if isinstance(v_by_state, dict) else None
        st_vars = st_comms.get(commodity_name) if isinstance(st_comms, dict) else None
        top_vars = (forecasts_data.get("varieties") or {}).get(commodity_name)
        var_map = st_vars if isinstance(st_vars, dict) else (top_vars if isinstance(top_vars, dict) else {})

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
        if isinstance(st_map, dict) and commodity_name in st_map:
            if norm_var:
                meta["is_parent_variety_fallback"] = True
            return st_map[commodity_name], meta
    comms = forecasts_data.get("commodities") or {}
    if isinstance(comms, dict) and commodity_name in comms:
        if norm_var:
            meta["is_parent_variety_fallback"] = True
        return comms[commodity_name], meta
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
) -> Optional[float]:
    if live_modal <= 0:
        return None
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

    modals = [
        float(m["modal_price_inr"])
        for m in (monthly_history or [])
        if m.get("modal_price_inr") is not None and float(m["modal_price_inr"]) > 0
    ]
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
) -> Dict[str, Any]:
    target_dt = anchor_date + timedelta(days=horizon_days)
    pct_move = round(expected_return * 100.0, 1)
    predicted_modal = round(max(1.0, anchor_modal * (1.0 + pct_move / 100.0)), 1)
    mape_val = round(max(0.5, float(model_mape_pct)), 1)
    band_pct = min(45.0, max(mape_val, 2.0) * band_multiplier)
    low_inr = round(max(1.0, predicted_modal * (1.0 - band_pct / 100.0)), 1)
    high_inr = round(predicted_modal * (1.0 + band_pct / 100.0), 1)
    confidence_pct = round(max(0.0, min(99.9, 100.0 - mape_val)), 1)
    return {
        "horizon_days": horizon_days,
        "target_date": target_dt.isoformat(),
        "target_month": MONTH_NAMES[target_dt.month - 1],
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
    perishability = _classify_perishability(canonical, cat_entry)
    cur_month_name = MONTH_NAMES[anchor_date.month - 1]
    next_month_name = MONTH_NAMES[(anchor_date.month % 12)]
    upcoming_peak = next_month_name in seasonal_peak_months

    if pct_rank >= 75.0 and chg_30 <= 1.5:
        action = "sell"
    elif chg_30 <= -2.5:
        action = "sell"
    elif chg_30 >= 3.0 or (chg_90 >= 5.0 and chg_30 >= 1.5) or (pct_rank <= 35.0 and chg_30 > 0.5):
        action = "stagger_sell" if perishability == "perishable" and chg_30 < 6.0 else "hold"
    else:
        action = "stagger_sell"

    labels_en = {
        "sell": "Favorable to Sell Now",
        "hold": "Hold if Storable",
        "stagger_sell": "Sell Gradually / Stagger Lots",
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

    peak_str = ", ".join(seasonal_peak_months) if seasonal_peak_months else cur_month_name
    if action == "sell":
        rationale_en = (
            f"Live rate ₹{anchor_modal:,.0f}/{loc_unit} stands at the {pct_rank:.0f}th historical percentile "
            f"(2021–2026) with a 30-day projection of {chg_30:+.1f}% (₹{pred_30:,.0f}). "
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
            f"30-day forecast projects {chg_30:+.1f}% to ₹{pred_30:,.0f}/{loc_unit} "
            f"(90-day: {chg_90:+.1f}%) from the {pct_rank:.0f}th historical percentile.{peak_note}{storage_note}"
        )
    else:
        rationale_en = (
            f"Live rate ₹{anchor_modal:,.0f}/{loc_unit} is at the {pct_rank:.0f}th historical percentile "
            f"with a moderate 30-day projection ({chg_30:+.1f}% -> ₹{pred_30:,.0f}). "
            f"Sell part now at top APMCs and target {peak_str} for remaining stock."
        )

    if norm_lang == "kn-IN":
        action_label = labels_kn[action]
        rationale_loc = (
            f"{loc_name} ಪ್ರಸ್ತುತ ದರ ₹{anchor_modal:,.0f}/{loc_unit} (ಐತಿಹಾಸಿಕ {pct_rank:.0f}% ಮಟ್ಟ). "
            f"30 ದಿನಗಳ ಮುನ್ಸೂಚನೆ: {chg_30:+.1f}% (₹{pred_30:,.0f}). ಉತ್ತಮ ಮಾರಾಟ ತಿಂಗಳುಗಳು: {peak_str}."
        )
    elif norm_lang == "hi-IN":
        action_label = labels_hi[action]
        rationale_loc = (
            f"{loc_name} का वर्तमान भाव ₹{anchor_modal:,.0f}/{loc_unit} (ऐतिहासिक {pct_rank:.0f}वां पर्सेंटाइल) है। "
            f"30-दिन का अनुमान: {chg_30:+.1f}% (₹{pred_30:,.0f})। प्रमुख बिक्री माह: {peak_str}।"
        )
    else:
        action_label = labels_en[action]
        rationale_loc = rationale_en

    reasons = [
        f"30-day model projection: ₹{pred_30:,.0f}/{loc_unit} ({chg_30:+.1f}%, confidence {conf_pct:.1f}%)",
        f"Current price sits at the {pct_rank:.0f}th percentile of 2021–2026 history",
        f"Best historical selling months: {peak_str}" + (f" (lowest typically in {', '.join(seasonal_trough_months)})" if seasonal_trough_months else ""),
    ]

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
        "perishability": perishability,
        "storage_feasibility": loc_storage,
    }


def compute_commodity_price_forecast(
    commodity_name: str,
    state: str = "Karnataka",
    live_modal_price: Optional[float] = None,
    live_min_price: Optional[float] = None,
    live_max_price: Optional[float] = None,
    latest_date_str: Optional[str] = None,
    monthly_history: Optional[List[Dict[str, Any]]] = None,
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
    anchor_date = parse_arrival_date(latest_date_str) or utc_now().date()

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
    )
    forecast_30d = _build_horizon_projection(
        anchor_modal=anchor_modal,
        anchor_date=anchor_date,
        horizon_days=30,
        expected_return=ret_30,
        model_mape_pct=mape_30,
        band_multiplier=1.0,
    )
    forecast_90d = _build_horizon_projection(
        anchor_modal=anchor_modal,
        anchor_date=anchor_date,
        horizon_days=90,
        expected_return=ret_90,
        model_mape_pct=mape_90,
        band_multiplier=1.35,
    )

    peak_months = list(model_entry.get("peak_months") or [])
    trough_months = list(model_entry.get("trough_months") or [])
    if is_parent_fallback and len(monthly_history or []) >= 6:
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
