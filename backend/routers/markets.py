"""
Commodity Market Analytics Router — 100% Real Agmarknet APMC Data.
Handles:
- Live Karnataka/State APMC batch sync from data.gov.in (POST /api/markets/sync-live)
- Admin-protected official Agmarknet CSV import (POST /api/markets/import-agmarknet-csv)
- Real recorded APMC price history & across-mandi live comparison (GET /api/markets/history & GET /api/markets/{commodity_name})
Zero synthetic or formula-based price curves.
"""
from collections import OrderedDict
import hmac
import logging
import os
import threading
import time
from typing import Optional, List, Dict, Any, Tuple, Union
from fastapi import APIRouter, Body, Depends, File, Form, Header, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

import database
from database import get_db, utc_now
import models
import config
import language_config
from market_i18n import (
    localize_by_products,
    localize_storage_text,
    to_short_lang,
    translate_commodity_name,
    translate_unit,
)
from location_service import resolve_state
from commodity_catalog import (
    EXPANDED_ALIASES,
    find_catalog_entry,
    normalize_category,
)
from routers.auth import require_role
from services import agmarknet

logger = logging.getLogger("markets")
router = APIRouter(prefix="/api/markets", tags=["markets"])

# Canonical commodity name aliases mapping
COMMODITY_ALIASES = dict(EXPANDED_ALIASES)

MARKET_ANALYTICS_CACHE_TTL_SECONDS = 600.0
MARKET_ANALYTICS_CACHE_MAXSIZE = 12
_MARKET_ANALYTICS_CACHE: "OrderedDict[Tuple[str, str, Optional[str], str], Tuple[float, Dict[str, Any]]]" = OrderedDict()
_MARKET_ANALYTICS_CACHE_LOCK = threading.Lock()


def _is_market_analytics_cache_enabled() -> bool:
    return not bool(os.getenv("PYTEST_CURRENT_TEST"))


def clear_market_analytics_cache() -> None:
    """Clear the in-memory GET /api/markets/{commodity} TTL cache (used on sync/ingest/import and tests)."""
    with _MARKET_ANALYTICS_CACHE_LOCK:
        _MARKET_ANALYTICS_CACHE.clear()


def _get_cached_market_analytics(
    cache_key: Tuple[str, str, Optional[str], str],
) -> Optional[Dict[str, Any]]:
    if not _is_market_analytics_cache_enabled():
        return None
    now = time.monotonic()
    with _MARKET_ANALYTICS_CACHE_LOCK:
        entry = _MARKET_ANALYTICS_CACHE.get(cache_key)
        if entry is None:
            return None
        expires_at, payload = entry
        if now >= expires_at:
            _MARKET_ANALYTICS_CACHE.pop(cache_key, None)
            return None
        _MARKET_ANALYTICS_CACHE.move_to_end(cache_key)
        return payload


def _set_cached_market_analytics(
    cache_key: Tuple[str, str, Optional[str], str],
    payload: Dict[str, Any],
) -> None:
    if not _is_market_analytics_cache_enabled():
        return
    now = time.monotonic()
    expires_at = now + MARKET_ANALYTICS_CACHE_TTL_SECONDS
    with _MARKET_ANALYTICS_CACHE_LOCK:
        if cache_key in _MARKET_ANALYTICS_CACHE:
            _MARKET_ANALYTICS_CACHE.move_to_end(cache_key)
        _MARKET_ANALYTICS_CACHE[cache_key] = (expires_at, payload)
        # Evict expired entries first, then oldest entries if over maxsize
        expired_keys = [k for k, (exp, _) in _MARKET_ANALYTICS_CACHE.items() if now >= exp]
        for k in expired_keys:
            _MARKET_ANALYTICS_CACHE.pop(k, None)
        while len(_MARKET_ANALYTICS_CACHE) > MARKET_ANALYTICS_CACHE_MAXSIZE:
            _MARKET_ANALYTICS_CACHE.popitem(last=False)


def _resolve_commodity_name(name: str) -> str:
    cleaned = name.strip().lower()
    if cleaned in COMMODITY_ALIASES:
        return COMMODITY_ALIASES[cleaned]
    return agmarknet.resolve_commodity_slug(name)


def _fetch_agmarknet_prices(commodity_name: str, state: str = "Karnataka", db: Optional[Session] = None) -> bool:
    """
    Read-path Neon PostgreSQL check: never trigger synchronous live data.gov.in or e-NAM
    network fetches during GET /api/markets/* user page loads.
    """
    created_local_db = False
    session = db
    if session is None:
        session = database.SessionLocal()
        created_local_db = True

    try:
        return agmarknet._latest_live_sync_at(db=session, state=state) is not None
    except Exception as e:
        logger.warning("[Agmarknet] Error checking Neon market rows for %s in %s: %s", commodity_name, state, e)
        return False
    finally:
        if created_local_db and session:
            try:
                session.close()
            except Exception:
                pass


class SyncDailyRequest(BaseModel):
    state: Optional[str] = "Karnataka"
    limit: int = 500
    records: Optional[List[Dict[str, Any]]] = None


@router.post("/sync-daily")
def sync_daily_agmarknet(
    payload: Optional[SyncDailyRequest] = Body(default=None),
    state: Optional[str] = Query("Karnataka", description="Indian state name"),
    limit: int = Query(500, ge=1, le=1000),
    compact: bool = Query(default=False, description="Return minimal <500B JSON payload for cron runners"),
    x_cron_secret: Optional[str] = Header(default=None, alias="X-Cron-Secret"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    cron_secret: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    """
    Secured daily cron trigger for Agmarknet 2.0 delta ingestion.
    Protected by CRON_SECRET via X-Cron-Secret header, Authorization: Bearer token, or cron_secret query param.
    """
    from routers import alerts as alerts_router

    alerts_router._verify_cron_secret(
        x_cron_secret=x_cron_secret,
        authorization=authorization,
        cron_secret_query=cron_secret,
    )
    req = payload or SyncDailyRequest()
    target_state = resolve_state(state=req.state or state or "Karnataka")
    eff_limit = max(1, min(int(req.limit or limit or 500), 1000))
    res = agmarknet.sync_daily_delta(
        db=db,
        state=target_state,
        limit=eff_limit,
        records=req.records,
    )
    clear_market_analytics_cache()
    logger.info(
        "[Agmarknet SyncDaily] state=%s ok=%s status=%s records_fetched=%d synced_count=%d commodities_updated=%d error=%s",
        target_state,
        bool(res.get("ok")),
        res.get("status"),
        int(res.get("records_fetched") or 0),
        int(res.get("synced_count") or 0),
        int(res.get("commodities_updated") or 0),
        res.get("error"),
    )
    if compact:
        raw_err = res.get("error")
        compact_err = (str(raw_err)[:160] if raw_err else None)
        return {
            "ok": bool(res.get("ok")),
            "status": str(res.get("status") or "unknown"),
            "records_fetched": int(res.get("records_fetched") or 0),
            "synced_count": int(res.get("synced_count") or 0),
            "commodities_updated": int(res.get("commodities_updated") or 0),
            "error": compact_err,
        }
    return res


@router.post("/sync-live")
def sync_live_agmarknet(
    state: Optional[str] = Query("Karnataka", description="Indian state name"),
    district: Optional[str] = Query(None, description="District name"),
    location_name: Optional[str] = Query(None, description="Location name"),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    limit: int = Query(500, ge=1, le=1000, description="Max Agmarknet records to fetch in batch"),
    db: Session = Depends(get_db),
):
    """
    Trigger a live batch sync from data.gov.in Agmarknet API (filters[state]=<state>&limit=500),
    upsert matched crops into MarketPriceHistory (source='agmarknet_live') and
    the live ticker cache, and return sync diagnostics.
    """
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)
    res = agmarknet.fetch_and_sync_agmarknet_prices(
        db=db,
        state=canonical_state,
        limit=limit,
    )
    clear_market_analytics_cache()
    return res


class AgmarknetIngestPayload(BaseModel):
    records: List[Dict[str, Any]]
    state: Optional[str] = "Karnataka"
    source: Optional[str] = None
    upstream_source: Optional[str] = None


def _verify_sync_key(x_sync_key: Optional[str]) -> None:
    """Require X-Sync-Key matching DATA_GOV_API_KEY or ADMIN_SECRET_KEY."""
    allowed_secrets = []
    for candidate in (
        getattr(config, "DATA_GOV_API_KEY", ""),
        os.getenv("DATA_GOV_API_KEY", ""),
        getattr(config, "ADMIN_SECRET_KEY", ""),
        os.getenv("ADMIN_SECRET_KEY", ""),
    ):
        cleaned = (candidate or "").strip()
        if cleaned and cleaned not in allowed_secrets:
            allowed_secrets.append(cleaned)

    if not allowed_secrets:
        raise HTTPException(
            status_code=503,
            detail="Neither DATA_GOV_API_KEY nor ADMIN_SECRET_KEY is configured on the server.",
        )

    provided = (x_sync_key or "").strip()
    if not provided or not any(hmac.compare_digest(provided, secret) for secret in allowed_secrets):
        raise HTTPException(status_code=403, detail="Invalid or missing X-Sync-Key header.")


@router.post("/ingest-agmarknet")
def ingest_agmarknet_payload(
    payload: Union[AgmarknetIngestPayload, List[Dict[str, Any]]] = Body(...),
    state: Optional[str] = Query("Karnataka", description="Default Indian state name"),
    source: Optional[str] = Query(None, description="Target MarketPriceHistory source tag"),
    x_sync_key: Optional[str] = Header(default=None, alias="X-Sync-Key"),
    db: Session = Depends(get_db),
):
    """
    Ingest a JSON payload of real Agmarknet records (from data.gov.in or CEDA Agmarknet backfill)
    from a relay/local sync script. Protected by X-Sync-Key matching DATA_GOV_API_KEY or ADMIN_SECRET_KEY.
    """
    _verify_sync_key(x_sync_key)
    if isinstance(payload, list):
        records = payload
        target_state = state or "Karnataka"
        target_source = source or agmarknet.LIVE_SOURCE_DB_VALUE
        target_upstream = "agmarknet_relay"
    else:
        records = payload.records
        target_state = payload.state or state or "Karnataka"
        target_source = payload.source or source or agmarknet.LIVE_SOURCE_DB_VALUE
        target_upstream = payload.upstream_source or "agmarknet_relay"

    if target_source not in agmarknet.REAL_SOURCES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid source '{target_source}'. Must be one of {agmarknet.REAL_SOURCES}.",
        )

    canonical_state = resolve_state(state=target_state)
    res = agmarknet.ingest_agmarknet_records(
        db=db,
        records=records,
        state=canonical_state,
        upstream_source=target_upstream,
        source=target_source,
    )
    clear_market_analytics_cache()
    return res


@router.post("/import-agmarknet-csv")
async def import_agmarknet_csv_endpoint(
    file: UploadFile = File(..., description="Official CSV exported from agmarknet.gov.in"),
    state: str = Form("Karnataka", description="Default state if not present in CSV"),
    db: Session = Depends(get_db),
    _current_admin: Dict[str, Any] = Depends(require_role("admin")),
):
    """
    Admin-only endpoint to import official multi-year CSV records downloaded from agmarknet.gov.in
    into MarketPriceHistory (source='agmarknet_official_csv') without synthetic generation.
    """
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=422, detail="Uploaded CSV file is empty.")
    try:
        text_content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text_content = raw.decode("latin-1")

    try:
        res = agmarknet.import_agmarknet_csv(db=db, csv_text=text_content, default_state=state)
        clear_market_analytics_cache()
        return res
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/history")
def get_market_history(
    commodity: str = Query(..., description="Commodity name or alias"),
    state: Optional[str] = Query("Karnataka", description="Indian state name"),
    district: Optional[str] = Query(None, description="District name"),
    location_name: Optional[str] = Query(None, description="Location name"),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    years: int = Query(6, ge=1, le=20),
    variety: Optional[str] = Query(None, description="Optional variety filter (e.g. Rashi Idi)"),
    market_name: Optional[str] = Query(None, description="Optional APMC mandi name for per-mandi history"),
    days: int = Query(30, ge=1, le=90, description="Day window when market_name is specified"),
    sync_live: Optional[bool] = Query(None, description="Force live Agmarknet sync (True), skip (False), or auto 6h TTL (None)"),
    db: Session = Depends(get_db),
):
    """
    Return 100% real recorded APMC observations from MarketPriceHistory
    (only rows with source in ('agmarknet_live', 'agmarknet_official_csv', 'ceda_agmarknet_historical')),
    supporting optional variety filtering and per-mandi 15/30-day drill-down.
    """
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)
    canonical_name = _resolve_commodity_name(commodity)
    if market_name and market_name.strip():
        return agmarknet.get_mandi_price_history(
            db=db,
            commodity_name=canonical_name,
            market_name=market_name.strip(),
            state=canonical_state,
            days=days,
            variety=variety,
        )
    return agmarknet.get_market_price_history_series(
        db=db,
        commodity_name=canonical_name,
        state=canonical_state,
        years=years,
        sync_live=sync_live,
        variety=variety,
    )


@router.get("/mandi-history")
def get_mandi_history_endpoint(
    commodity: str = Query(..., description="Commodity name or alias"),
    market_name: str = Query(..., description="APMC mandi / society name"),
    state: Optional[str] = Query("Karnataka", description="Indian state name"),
    district: Optional[str] = Query(None, description="District name"),
    location_name: Optional[str] = Query(None, description="Location name"),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    days: int = Query(30, ge=1, le=90, description="Number of daily observations (15 or 30)"),
    variety: Optional[str] = Query(None, description="Optional variety filter"),
    db: Session = Depends(get_db),
):
    """Return chronological 15-day or 30-day daily price series for a clicked APMC mandi."""
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)
    canonical_name = _resolve_commodity_name(commodity)
    return agmarknet.get_mandi_price_history(
        db=db,
        commodity_name=canonical_name,
        market_name=market_name,
        state=canonical_state,
        days=days,
        variety=variety,
    )


@router.get("/mandi-varieties")
def get_mandi_varieties_endpoint(
    commodity: str = Query("Areca Nut", description="Commodity name or alias"),
    market_name: str = Query(..., description="APMC mandi / society name"),
    state: Optional[str] = Query("Karnataka", description="Indian state name"),
    district: Optional[str] = Query(None, description="District name"),
    location_name: Optional[str] = Query(None, description="Location name"),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    db: Session = Depends(get_db),
):
    """Level 2 drill-down: return only valid varieties with recorded price data in the selected mandi."""
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)
    canonical_name = _resolve_commodity_name(commodity)
    return agmarknet.get_mandi_varieties(
        db=db,
        commodity_name=canonical_name,
        market_name=market_name,
        state=canonical_state,
    )


@router.get("/mandi-variety-analytics")
def get_mandi_variety_analytics_endpoint(
    commodity: str = Query("Areca Nut", description="Commodity name or alias"),
    market_name: str = Query(..., description="APMC mandi / society name"),
    variety: Optional[str] = Query(None, description="Variety name (e.g. Rashi Idi, Chali)"),
    state: Optional[str] = Query("Karnataka", description="Indian state name"),
    district: Optional[str] = Query(None, description="District name"),
    location_name: Optional[str] = Query(None, description="Location name"),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    language: Optional[str] = Query("en-IN", description="Language code"),
    lang: Optional[str] = Query(None, description="Language code alias"),
    db: Session = Depends(get_db),
):
    """Level 3 drill-down: return 1Y/6Y trend, forecast & advice, and 15/30-day history strictly for (mandi, variety)."""
    raw_lang = lang or language or "en-IN"
    norm_lang = language_config.normalize_language_code(raw_lang, default="en-IN")
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)
    canonical_name = _resolve_commodity_name(commodity)
    return agmarknet.get_mandi_variety_analytics(
        db=db,
        commodity_name=canonical_name,
        market_name=market_name,
        variety=variety,
        state=canonical_state,
        language=norm_lang,
    )


@router.get("/commodities/list")
def list_available_commodities(
    category: Optional[str] = Query(None, description="Category filter"),
    state: Optional[str] = Query(None, description="Indian state name"),
    district: Optional[str] = Query(None, description="District name"),
    location_name: Optional[str] = Query(None, description="Location name"),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    language: Optional[str] = Query(None, description="Language code"),
    lang: Optional[str] = Query(None, description="Language code alias"),
    db: Session = Depends(get_db)
):
    """Return all available commodities for market analytics in the resolved state."""
    req_lang = lang or language or "en-IN"
    short_lang = to_short_lang(req_lang, default="en")
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)
    norm_filter = normalize_category(category) if category and category != "all" else None

    if canonical_state != "Karnataka":
        from routers.commodities import _fetch_state_mandi_or_cache
        cached_items = _fetch_state_mandi_or_cache(canonical_state, district, db, lang=req_lang)
        if cached_items:
            if norm_filter:
                cached_items = [r for r in cached_items if r["category"] == norm_filter]
            return cached_items

    commodities = db.query(models.Commodity).all()
    res = []
    for c in commodities:
        canon_name = "Areca Nut" if c.name == "Areca Nut (Chali)" else c.name
        cat_entry = find_catalog_entry(canon_name)
        norm_cat = normalize_category(c.category, canon_name)
        if norm_filter and norm_cat != norm_filter:
            continue
        diff = c.current_price - c.previous_price
        pct = round((diff / c.previous_price) * 100, 2) if c.previous_price else 0
        trend = "up" if diff > 0 else ("down" if diff < 0 else "stable")
        unit_val = c.unit or (cat_entry.get("unit") if cat_entry else "quintal")
        raw_bps = c.by_products if c.by_products else (cat_entry.get("by_products", []) if cat_entry else [])
        res.append({
            "id": c.id,
            "name": canon_name,
            "slug": agmarknet._slugify(canon_name),
            "display_name": agmarknet.clean_crop_display_name(canon_name),
            "localized_name": translate_commodity_name(canon_name, short_lang),
            "display_localized_name": agmarknet.clean_crop_display_name(translate_commodity_name(canon_name, short_lang)),
            "name_kannada": c.name_kannada,
            "name_hindi": c.name_hindi,
            "category": norm_cat,
            "unit": unit_val,
            "unit_localized": translate_unit(unit_val, short_lang),
            "current_price": c.current_price,
            "previous_price": c.previous_price,
            "trend": trend,
            "change_pct": pct,
            "market": c.market,
            "state": "Karnataka",
            "by_products": localize_by_products(raw_bps, short_lang),
        })
    return res


def _require_catalog_commodity(commodity_slug: str) -> str:
    canonical_name = _resolve_commodity_name(commodity_slug)
    cat_entry = find_catalog_entry(canonical_name) or find_catalog_entry(commodity_slug)
    if not cat_entry:
        raise HTTPException(status_code=404, detail=f"Commodity '{commodity_slug}' not found.")
    return cat_entry["name"]


@router.get("/{commodity_slug}/mandis")
def get_commodity_mandis_endpoint(
    commodity_slug: str,
    state: Optional[str] = Query("Karnataka", description="Indian state name"),
    district: Optional[str] = Query(None, description="District name"),
    location_name: Optional[str] = Query(None, description="Location name"),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    variety: Optional[str] = Query(None, description="Optional variety filter"),
    db: Session = Depends(get_db),
):
    """Level 1 generalized endpoint: return cross-mandi rates for any commodity slug."""
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)
    canonical_name = _require_catalog_commodity(commodity_slug)
    return agmarknet.get_commodity_mandis_summary(
        db=db,
        commodity_name=canonical_name,
        state=canonical_state,
        variety=variety,
    )


@router.get("/{commodity_slug}/mandis/{mandi_slug}/varieties")
def get_commodity_mandi_varieties_endpoint(
    commodity_slug: str,
    mandi_slug: str,
    state: Optional[str] = Query("Karnataka", description="Indian state name"),
    district: Optional[str] = Query(None, description="District name"),
    location_name: Optional[str] = Query(None, description="Location name"),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    db: Session = Depends(get_db),
):
    """Level 2 generalized endpoint: return valid varieties with price data at the selected mandi."""
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)
    canonical_name = _require_catalog_commodity(commodity_slug)
    return agmarknet.get_mandi_varieties(
        db=db,
        commodity_name=canonical_name,
        market_name=mandi_slug,
        state=canonical_state,
    )


@router.get("/{commodity_slug}/mandis/{mandi_slug}/varieties/{variety_slug}")
def get_commodity_mandi_variety_detail_endpoint(
    commodity_slug: str,
    mandi_slug: str,
    variety_slug: str,
    state: Optional[str] = Query("Karnataka", description="Indian state name"),
    district: Optional[str] = Query(None, description="District name"),
    location_name: Optional[str] = Query(None, description="Location name"),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    language: Optional[str] = Query("en-IN", description="Language code"),
    lang: Optional[str] = Query(None, description="Language code alias"),
    db: Session = Depends(get_db),
):
    """Level 3 generalized endpoint: return 1Y/6Y trend, forecast & advice, and 15/30-day history strictly for (commodity, mandi, variety)."""
    raw_lang = lang or language or "en-IN"
    norm_lang = language_config.normalize_language_code(raw_lang, default="en-IN")
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)
    canonical_name = _require_catalog_commodity(commodity_slug)
    return agmarknet.get_mandi_variety_analytics(
        db=db,
        commodity_name=canonical_name,
        market_name=mandi_slug,
        variety=variety_slug,
        state=canonical_state,
        language=norm_lang,
    )


@router.get("/{commodity_name}")
def get_commodity_analytics(
    commodity_name: str,
    state: Optional[str] = Query(None, description="Indian state name"),
    district: Optional[str] = Query(None, description="District name"),
    location_name: Optional[str] = Query(None, description="Location name"),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    variety: Optional[str] = Query(None, description="Optional variety filter (e.g. Rashi Idi)"),
    language: Optional[str] = Query("kn-IN", description="Language code"),
    lang: Optional[str] = Query(None, description="Language code alias"),
    db: Session = Depends(get_db)
):
    """
    Returns 100% real Agmarknet commodity market analytics:
    1. Basic metadata & dynamically computed current modal rate / min-max spread
    2. Real cross-mandi selling price comparison across reporting APMCs for the latest recorded date
    3. Real recorded daily/monthly history stored in PostgreSQL (agmarknet_live / agmarknet_official_csv)
    4. Farmer selling advisory dynamically computed from the real fetched mandi records
    """
    raw_lang = lang or language or "kn-IN"
    norm_lang = language_config.normalize_language_code(raw_lang, default="en-IN")
    short_lang = to_short_lang(norm_lang, default="en")
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)
    canonical_name = _resolve_commodity_name(commodity_name)
    cat_entry = find_catalog_entry(canonical_name) or find_catalog_entry(commodity_name)
    if cat_entry:
        canonical_name = cat_entry["name"]

    normalized_variety = agmarknet.normalize_variety(canonical_name, variety)
    cache_key = (canonical_name, canonical_state, normalized_variety, short_lang)
    cached_payload = _get_cached_market_analytics(cache_key)
    if cached_payload is not None:
        return cached_payload

    # Check latest live sync timestamp once (read-path Neon PostgreSQL check)
    try:
        state_live_at = agmarknet._latest_live_sync_at(db=db, state=canonical_state)
    except Exception as e:
        logger.warning("[Agmarknet] Error checking Neon market rows for %s in %s: %s", canonical_name, canonical_state, e)
        state_live_at = None
    agmarknet_live = state_live_at is not None

    # Fetch commodity metadata (from models.Commodity, MandiPriceCache, or catalog)
    commodity_record = None
    if canonical_state == "Karnataka":
        commodity_record = db.query(models.Commodity).filter(
            (models.Commodity.name == canonical_name) |
            (models.Commodity.name.in_(agmarknet._commodity_db_names(canonical_name))) |
            (models.Commodity.name.ilike(f"%{commodity_name}%"))
        ).first()

    if commodity_record:
        rec_name = "Areca Nut" if commodity_record.name == "Areca Nut (Chali)" else commodity_record.name
        c_entry = find_catalog_entry(rec_name)
        commodity_dict = {
            "id": commodity_record.id,
            "name": rec_name,
            "name_kannada": commodity_record.name_kannada,
            "name_hindi": commodity_record.name_hindi,
            "category": normalize_category(commodity_record.category, commodity_record.name),
            "unit": commodity_record.unit or (c_entry.get("unit") if c_entry else "quintal"),
            "current_price": commodity_record.current_price,
            "previous_price": commodity_record.previous_price,
            "min_price": commodity_record.min_price,
            "max_price": commodity_record.max_price,
            "market": commodity_record.market,
            "state": canonical_state,
            "trend": "stable",
            "change_pct": 0.0,
            "by_products": commodity_record.by_products if commodity_record.by_products else (c_entry.get("by_products", []) if c_entry else []),
            "updated_at": commodity_record.updated_at.isoformat() if commodity_record.updated_at else utc_now().isoformat(),
        }
    elif cat_entry:
        commodity_dict = {
            "id": 20000 + abs(hash(cat_entry["name"])) % 80000,
            "name": cat_entry["name"],
            "name_kannada": cat_entry.get("name_kannada"),
            "name_hindi": cat_entry.get("name_hindi"),
            "category": cat_entry["category"],
            "unit": cat_entry["unit"],
            "current_price": None,
            "previous_price": None,
            "min_price": None,
            "max_price": None,
            "market": None,
            "state": canonical_state,
            "trend": "stable",
            "change_pct": 0.0,
            "by_products": cat_entry.get("by_products", []),
            "updated_at": utc_now().isoformat(),
        }
    else:
        raise HTTPException(status_code=404, detail=f"Commodity '{commodity_name}' not found.")

    active_crop_name = commodity_dict["name"]
    if not cat_entry:
        cat_entry = find_catalog_entry(active_crop_name)

    commodity_dict["display_name"] = agmarknet.clean_crop_display_name(active_crop_name)
    commodity_dict["slug"] = agmarknet._slugify(active_crop_name)
    commodity_dict["localized_name"] = translate_commodity_name(active_crop_name, short_lang)
    commodity_dict["unit_localized"] = translate_unit(commodity_dict.get("unit"), short_lang)
    commodity_dict["by_products"] = localize_by_products(commodity_dict.get("by_products", []), short_lang)

    # Fetch 100% real MarketPriceHistory data (reusing state_live_at and deferring forecast computation)
    history_bundle = agmarknet.get_market_price_history_series(
        db=db,
        commodity_name=active_crop_name,
        state=canonical_state,
        years=6,
        sync_live=False,
        variety=variety,
        state_live_at=state_live_at,
        include_forecast=False,
    )
    recorded_history = history_bundle["history"]
    daily_30d = history_bundle.get("daily_30d") or []
    monthly_history = history_bundle["monthly_history"]
    latest_mandis = history_bundle["latest_mandi_rates"]
    momentum_15d = history_bundle.get("momentum_15d") or {}
    has_real_data = bool(history_bundle.get("has_real_data"))
    has_live_sync = bool(history_bundle.get("has_live_sync") or agmarknet_live)

    # Compute Cross-Mandi Comparison, Top Regional Mandi, Modal Price, Min-Max Spread dynamically from real records
    cross_mandi_data: List[Dict[str, Any]] = []
    best_market: Optional[str] = None
    best_market_district: Optional[str] = None
    max_rate: Optional[float] = None
    state_avg_modal: Optional[float] = None
    state_min_price: Optional[float] = None
    state_max_price: Optional[float] = None
    min_max_spread: Optional[float] = None

    if latest_mandis:
        exact_mandis = [m for m in latest_mandis if not m.get("is_variety_fallback")] or latest_mandis
        # Avoid cross-variety spread inflation (e.g. Rashi ~52k vs Sippegotu ~14k across mandis) when no variety filter is set
        spread_mandis = exact_mandis
        if not history_bundle.get("selected_variety") and len(exact_mandis) >= 2:
            m_modals = sorted(m["modal_price"] for m in exact_mandis if m.get("modal_price"))
            if m_modals:
                med_m = m_modals[len(m_modals) // 2]
                if med_m > 0 and max(m_modals) / max(1.0, min(m_modals)) > 1.5:
                    clustered = [
                        m for m in exact_mandis
                        if (0.6 * med_m) <= m["modal_price"] <= (1.6 * med_m)
                    ]
                    if clustered:
                        spread_mandis = clustered
        state_avg_modal = round(sum(m["modal_price"] for m in spread_mandis) / len(spread_mandis), 1)
        state_min_price = round(min(m["min_price"] for m in spread_mandis), 1)
        state_max_price = round(max(m["max_price"] for m in spread_mandis), 1)
        min_max_spread = round(state_max_price - state_min_price, 1)

        top_m = exact_mandis[0]  # Already sorted by modal_price descending
        best_market = top_m["market_name"]
        best_market_district = top_m["district"]
        max_rate = top_m["modal_price"]

        for idx, m in enumerate(latest_mandis):
            diff_from_avg = round(m["modal_price"] - state_avg_modal, 1)
            diff_pct = round((diff_from_avg / state_avg_modal) * 100, 1) if state_avg_modal else 0.0
            cross_mandi_data.append({
                "market_name": m["market_name"],
                "district": m["district"],
                "state": m["state"],
                "arrival_date": m["arrival_date"],
                "min_price": m["min_price"],
                "max_price": m["max_price"],
                "modal_price": m["modal_price"],
                "variety": m.get("variety"),
                "is_variety_fallback": bool(m.get("is_variety_fallback")),
                "source": m["source"],
                "diff_from_base": diff_from_avg,
                "diff_pct": diff_pct,
                "is_highest": m["market_name"] == best_market and idx == 0,
            })

        # Sync commodity_dict metrics with the real fetched mandi records so summary cards never contradict the chart
        prev_modal = state_avg_modal
        if len(recorded_history) >= 2:
            prev_modal = recorded_history[-2]["modal_price_inr"]
        diff_modal = round(state_avg_modal - prev_modal, 1)
        pct_modal = round((diff_modal / prev_modal) * 100, 2) if prev_modal else 0.0
        trend_modal = "up" if diff_modal > 0 else ("down" if diff_modal < 0 else "stable")

        commodity_dict["current_price"] = state_avg_modal
        commodity_dict["previous_price"] = prev_modal
        commodity_dict["min_price"] = state_min_price
        commodity_dict["max_price"] = state_max_price
        commodity_dict["market"] = best_market
        commodity_dict["trend"] = trend_modal
        commodity_dict["change_pct"] = pct_modal
    else:
        # No real observations exist in DB yet for this commodity/state
        commodity_dict["current_price"] = None
        commodity_dict["previous_price"] = None
        commodity_dict["min_price"] = None
        commodity_dict["max_price"] = None
        commodity_dict["market"] = None
        commodity_dict["trend"] = "stable"
        commodity_dict["change_pct"] = 0.0

    # Real recorded daily observations (newest first, up to 14/30 recent daily dates)
    recent_source_pts = daily_30d if daily_30d else recorded_history
    two_week_data = [
        {
            "day_offset": idx,
            "date": pt["display_date"],
            "iso_date": pt["date"],
            "min_price": pt["min_price_inr"],
            "max_price": pt["max_price_inr"],
            "modal_price": pt["modal_price_inr"],
            "market_count": pt["market_count"],
            "source": pt["source"],
        }
        for idx, pt in enumerate(reversed(recent_source_pts[-14:]))
    ]

    # Dynamic Farmer Selling Advisory grounded strictly in the real fetched mandi records
    selling_advisory = _generate_real_selling_advice(
        name=active_crop_name,
        state=canonical_state,
        language=norm_lang,
        unit=commodity_dict.get("unit") or "quintal",
        cross_mandi_data=cross_mandi_data,
        recorded_history=recorded_history,
        monthly_history=monthly_history,
        best_mandi=best_market,
        best_mandi_district=best_market_district,
        highest_modal_price=max_rate,
        avg_modal_price=state_avg_modal,
        min_price=state_min_price,
        max_price=state_max_price,
        min_max_spread=min_max_spread,
        first_recorded_date=history_bundle.get("first_recorded_date"),
        latest_recorded_date=history_bundle.get("latest_recorded_date"),
        cat_entry=cat_entry,
    )

    unified_modals = (
        [float(pt["modal_price_inr"]) for pt in recorded_history]
        if len(recorded_history) >= 2
        else None
    )
    price_forecast = agmarknet.compute_commodity_price_forecast(
        commodity_name=active_crop_name,
        state=canonical_state,
        live_modal_price=state_avg_modal,
        live_min_price=state_min_price,
        live_max_price=state_max_price,
        latest_date_str=history_bundle.get("latest_recorded_date"),
        monthly_history=monthly_history,
        modal_series=unified_modals,
        language=norm_lang,
        unit=commodity_dict.get("unit") or "quintal",
        cat_entry=cat_entry,
        variety=history_bundle.get("selected_variety"),
    )

    response_payload = {
        "state": canonical_state,
        "language": norm_lang,
        "commodity": commodity_dict,
        "selected_variety": history_bundle.get("selected_variety"),
        "variety_fallback_used": bool(history_bundle.get("variety_fallback_used")),
        "available_varieties": history_bundle.get("available_varieties") or [],
        "by_products": commodity_dict.get("by_products", []),
        "cross_mandi_comparison": cross_mandi_data,
        "best_mandi": best_market,
        "best_mandi_district": best_market_district,
        "highest_modal_price": max_rate,
        "state_avg_modal_price": state_avg_modal,
        "state_min_price": state_min_price,
        "state_max_price": state_max_price,
        "min_max_spread": min_max_spread,
        "two_week_history": two_week_data,
        "daily_30d": daily_30d,
        "latest_mandis": latest_mandis,
        "momentum_15d": momentum_15d,
        "recorded_history": recorded_history,
        "monthly_history": monthly_history,
        "first_recorded_date": history_bundle.get("first_recorded_date"),
        "latest_recorded_date": history_bundle.get("latest_recorded_date"),
        "latest_rate_date": history_bundle.get("latest_rate_date"),
        "data_age_days": history_bundle.get("data_age_days"),
        "is_stale": bool(history_bundle.get("is_stale")),
        "stale_warning": history_bundle.get("stale_warning"),
        "recorded_dates_count": history_bundle.get("recorded_dates_count", 0),
        "tracking_notice": history_bundle.get("tracking_notice"),
        "selling_advisory": selling_advisory,
        "price_forecast": price_forecast,
        "forecast_15d": price_forecast.get("forecast_15d"),
        "forecast_30d": price_forecast.get("forecast_30d"),
        "forecast_90d": price_forecast.get("forecast_90d"),
        "seasonal_peak_months": price_forecast.get("seasonal_peak_months") or [],
        "historical_percentile": price_forecast.get("historical_percentile"),
        "hold_sell_advisory": price_forecast.get("hold_sell_advisory"),
        "has_real_data": has_real_data,
        "data_source": history_bundle.get("data_source"),
        "has_live_sync": has_live_sync,
        "last_synced_at": history_bundle.get("last_synced_at"),
        "api_status": {"data_gov": "live" if has_live_sync else "offline"},
    }
    _set_cached_market_analytics(cache_key, response_payload)
    return response_payload


def _generate_real_selling_advice(
    name: str,
    state: str,
    language: str,
    unit: str,
    cross_mandi_data: List[Dict[str, Any]],
    recorded_history: List[Dict[str, Any]],
    monthly_history: List[Dict[str, Any]],
    best_mandi: Optional[str],
    best_mandi_district: Optional[str],
    highest_modal_price: Optional[float],
    avg_modal_price: Optional[float],
    min_price: Optional[float],
    max_price: Optional[float],
    min_max_spread: Optional[float],
    first_recorded_date: Optional[str],
    latest_recorded_date: Optional[str],
    cat_entry: Optional[Dict[str, Any]] = None,
) -> dict:
    """Generate farmer selling advisory dynamically from real Agmarknet mandi records."""
    norm_lang = language_config.normalize_language_code(language, default="en-IN")
    short_lang = to_short_lang(norm_lang, default="en")
    loc_name = translate_commodity_name(name, short_lang)
    loc_unit = translate_unit(unit, short_lang)

    adv_meta = (cat_entry or {}).get("advisory", {})
    raw_storage = adv_meta.get("storage") or "Store dry, graded produce away from moisture before auction"
    loc_storage = localize_storage_text(raw_storage, short_lang)

    if not cross_mandi_data or highest_modal_price is None or avg_modal_price is None:
        return {
            "headline": f"Awaiting Live Agmarknet Rates for {loc_name}",
            "advice": (
                f"No verified Agmarknet observations have been recorded yet for {loc_name} in {state}. "
                f"Trigger a live data.gov.in sync or import official agmarknet.gov.in CSV history to compare APMC rates."
            ),
            "best_selling_window": "Awaiting Live Sync",
            "storage_feasibility": loc_storage,
        }

    mandi_count = len(cross_mandi_data)
    lowest_mandi = cross_mandi_data[-1]
    premium_vs_avg = round(highest_modal_price - avg_modal_price, 1)
    premium_vs_low = round(highest_modal_price - lowest_mandi["modal_price"], 1)
    dist_suffix = f" ({best_mandi_district})" if best_mandi_district else ""

    if mandi_count >= 2 and premium_vs_low > 0:
        headline = f"{best_mandi} Leads {state} at ₹{highest_modal_price:,.0f}/{loc_unit}"
        mandi_sentence = (
            f"Across {mandi_count} reporting {state} APMCs on {latest_recorded_date}, "
            f"{best_mandi}{dist_suffix} offers the highest modal rate at ₹{highest_modal_price:,.0f}/{loc_unit} "
            f"(₹{premium_vs_avg:,.0f} above the state average of ₹{avg_modal_price:,.0f} and "
            f"₹{premium_vs_low:,.0f} above {lowest_mandi['market_name']}). "
        )
    else:
        headline = f"Live Rate at {best_mandi}: ₹{highest_modal_price:,.0f}/{loc_unit}"
        mandi_sentence = (
            f"Latest Agmarknet record on {latest_recorded_date} at {best_mandi}{dist_suffix} shows "
            f"a modal rate of ₹{highest_modal_price:,.0f}/{loc_unit}. "
        )

    spread_sentence = (
        f"Real market spread ranges from ₹{min_price:,.0f} to ₹{max_price:,.0f}/{loc_unit} "
        f"(₹{min_max_spread:,.0f} spread). "
    )

    if len(recorded_history) >= 2:
        first_pt = recorded_history[0]
        last_pt = recorded_history[-1]
        delta = round(last_pt["modal_price_inr"] - first_pt["modal_price_inr"], 1)
        pct = round((delta / first_pt["modal_price_inr"]) * 100, 1) if first_pt["modal_price_inr"] else 0.0
        direction = "up" if delta > 0 else ("down" if delta < 0 else "flat")
        trend_sentence = (
            f"Across {len(recorded_history)} recorded dates ({first_recorded_date} to {latest_recorded_date}), "
            f"modal prices moved {direction} by {pct:+.1f}% (₹{delta:+,.0f}/{loc_unit})."
        )
        if len(monthly_history) >= 2:
            best_mo = max(monthly_history, key=lambda m: m["modal_price_inr"])
            best_window = f"{best_mo['label']} (₹{best_mo['modal_price_inr']:,.0f})"
        else:
            best_window = f"{best_mandi} · {latest_recorded_date}"
    else:
        trend_sentence = (
            f"Live Agmarknet tracking active since {first_recorded_date} — "
            "daily mandi prices are recorded automatically."
        )
        best_window = f"{best_mandi} ({latest_recorded_date})"

    advice_en = f"{mandi_sentence}{spread_sentence}{trend_sentence}".strip()

    # Concise localized summaries grounded in exact real figures
    if norm_lang == "kn-IN":
        headline_loc = f"{best_mandi} ನಲ್ಲಿ ಗರಿಷ್ಠ ದರ ₹{highest_modal_price:,.0f}/{loc_unit}"
        advice_loc = (
            f"{latest_recorded_date} ರಂದು {state} ನ {mandi_count} ಎಪಿಎಂಸಿ ಮಾರುಕಟ್ಟೆಗಳಲ್ಲಿ "
            f"{best_mandi}{dist_suffix} ಗರಿಷ್ಠ ಮಾದರಿ ದರ ₹{highest_modal_price:,.0f}/{loc_unit} ದಾಖಲಿಸಿದೆ "
            f"(ಸರಾಸರಿ ₹{avg_modal_price:,.0f}, ಕನಿಷ್ಠ-ಗರಿಷ್ಠ ವ್ಯತ್ಯಾಸ ₹{min_max_spread:,.0f}). "
            + (
                f"{first_recorded_date} ರಿಂದ ದಾಖಲಾದ ದರಗಳು {'ಏರಿಕೆ' if recorded_history[-1]['modal_price_inr'] >= recorded_history[0]['modal_price_inr'] else 'ಇಳಿಕೆ'} ತೋರಿಸಿವೆ."
                if len(recorded_history) >= 2
                else f"{first_recorded_date} ರಿಂದ ದೈನಂದಿನ ನೈಜ ಎಪಿಎಂಸಿ ದರಗಳನ್ನು ಸ್ವಯಂಚಾಲಿತವಾಗಿ ದಾಖಲಿಸಲಾಗುತ್ತಿದೆ."
            )
        )
    elif norm_lang == "hi-IN":
        headline_loc = f"{best_mandi} में सर्वाधिक भाव ₹{highest_modal_price:,.0f}/{loc_unit}"
        advice_loc = (
            f"{latest_recorded_date} को {state} की {mandi_count} एपीएमसी मंडियों में "
            f"{best_mandi}{dist_suffix} में सर्वाधिक मॉडल भाव ₹{highest_modal_price:,.0f}/{loc_unit} रहा "
            f"(औसत ₹{avg_modal_price:,.0f}, न्यूनतम-अधिकतम अंतर ₹{min_max_spread:,.0f})।"
        )
    else:
        headline_loc = headline
        advice_loc = advice_en

    return {
        "headline": headline_loc,
        "advice": advice_loc,
        "best_selling_window": best_window,
        "storage_feasibility": loc_storage,
    }
