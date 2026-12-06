"""
Commodity Market Analytics & 6-Year Historical Trends Router — Pan-Indian APMC Multi-State.
Handles 14-day daily price history, cross-mandi APMC selling price comparisons,
and 6-year seasonal price trends (2021-2026) across Karnataka and other Indian states.
"""
import logging
import threading
import time
import random
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel

from database import get_db, SessionLocal, utc_now
import models
import config
import language_config
from market_i18n import (
    localize_by_products,
    localize_storage_text,
    to_short_lang,
    translate_commodity_name,
    translate_months_in_text,
    translate_unit,
)
from location_service import resolve_state
from commodity_catalog import (
    EXPANDED_ALIASES,
    find_catalog_entry,
    normalize_category,
)
from services import agmarknet

logger = logging.getLogger("markets")
router = APIRouter(prefix="/api/markets", tags=["markets"])

# Canonical commodity name aliases mapping
COMMODITY_ALIASES = dict(EXPANDED_ALIASES)


def _resolve_commodity_name(name: str) -> str:
    cleaned = name.strip().lower()
    return COMMODITY_ALIASES.get(cleaned, name.strip())


# Realistic regional mandis per state
STATE_REGIONAL_MANDIS: Dict[str, List[Dict[str, str]]] = {
    "Telangana": [
        {"market": "Bowenpally APMC", "district": "Hyderabad"},
        {"market": "Gaddiannaram APMC", "district": "Hyderabad"},
        {"market": "Enumamula APMC", "district": "Warangal"},
        {"market": "Nizamabad APMC", "district": "Nizamabad"},
        {"market": "Khammam APMC", "district": "Khammam"},
        {"market": "Suryapet APMC", "district": "Suryapet"},
        {"market": "Karimnagar APMC", "district": "Karimnagar"},
    ],
    "Maharashtra": [
        {"market": "Lasalgaon APMC", "district": "Nashik"},
        {"market": "Vashi APMC", "district": "Navi Mumbai"},
        {"market": "Latur APMC", "district": "Latur"},
        {"market": "Akola APMC", "district": "Akola"},
        {"market": "Pune Gultekdi APMC", "district": "Pune"},
        {"market": "Nagpur APMC", "district": "Nagpur"},
    ],
    "Tamil Nadu": [
        {"market": "Koyambedu Wholesale", "district": "Chennai"},
        {"market": "Pollachi Regulated Market", "district": "Coimbatore"},
        {"market": "Erode Agricultural Market", "district": "Erode"},
        {"market": "Thanjavur Yard", "district": "Thanjavur"},
        {"market": "Trichy Gandhi Market", "district": "Tiruchirappalli"},
        {"market": "Madurai Mattuthavani", "district": "Madurai"},
    ],
    "Andhra Pradesh": [
        {"market": "Guntur Mirchi Yard", "district": "Guntur"},
        {"market": "Tenali APMC", "district": "Guntur"},
        {"market": "Kurnool APMC", "district": "Kurnool"},
        {"market": "Ananthapur Market", "district": "Anantapur"},
        {"market": "Madanapalle Yard", "district": "Annamayya"},
        {"market": "Rajahmundry APMC", "district": "East Godavari"},
    ],
    "Punjab": [
        {"market": "Khanna Mandi", "district": "Ludhiana"},
        {"market": "Amritsar Grain Market", "district": "Amritsar"},
        {"market": "Bathinda Mandi", "district": "Bathinda"},
        {"market": "Patiala Grain Market", "district": "Patiala"},
        {"market": "Jalandhar APMC", "district": "Jalandhar"},
        {"market": "Hoshiarpur Mandi", "district": "Hoshiarpur"},
    ],
    "Uttar Pradesh": [
        {"market": "Lucknow Dubagga Mandi", "district": "Lucknow"},
        {"market": "Agra APMC", "district": "Agra"},
        {"market": "Kanpur Grain Market", "district": "Kanpur"},
        {"market": "Varanasi Mandi", "district": "Varanasi"},
        {"market": "Mathura APMC", "district": "Mathura"},
        {"market": "Muzaffarnagar Mandi", "district": "Muzaffarnagar"},
    ],
    "Gujarat": [
        {"market": "Rajkot APMC", "district": "Rajkot"},
        {"market": "Gondal APMC", "district": "Rajkot"},
        {"market": "Unjha APMC", "district": "Mehsana"},
        {"market": "Ahmedabad APMC", "district": "Ahmedabad"},
        {"market": "Surat APMC", "district": "Surat"},
        {"market": "Palanpur APMC", "district": "Banaskantha"},
    ],
    "West Bengal": [
        {"market": "Kolkata Koley Market", "district": "Kolkata"},
        {"market": "Bardhaman APMC", "district": "Purba Bardhaman"},
        {"market": "Hooghly Singur Mandi", "district": "Hooghly"},
        {"market": "Nadia Mandi", "district": "Nadia"},
        {"market": "Siliguri Regulated Market", "district": "Darjeeling"},
    ],
    "Kerala": [
        {"market": "Kochi Market", "district": "Ernakulam"},
        {"market": "Kozhikode Wholesale", "district": "Kozhikode"},
        {"market": "Kottayam APMC", "district": "Kottayam"},
        {"market": "Thrissur Sakthan Market", "district": "Thrissur"},
        {"market": "Vandanmedu Spices Yard", "district": "Idukki"},
    ],
    "Karnataka": [
        {"market": "APMC Yeshwanthpur", "district": "Bengaluru Urban"},
        {"market": "Channagiri APMC", "district": "Davanagere"},
        {"market": "Shivamogga APMC", "district": "Shivamogga"},
        {"market": "Mysuru Bandipalya APMC", "district": "Mysuru"},
        {"market": "Davanagere APMC", "district": "Davanagere"},
        {"market": "Sirsi APMC", "district": "Uttara Kannada"},
    ],
}


def _fetch_agmarknet_prices(commodity_name: str, state: str = "Karnataka", db: Optional[Session] = None) -> bool:
    """
    Sync state APMC prices from data.gov.in Agmarknet API (6h TTL batch sync) and upsert into
    MandiPrice, Commodity ticker, and MarketPriceHistory.
    """
    if not config.has_data_gov():
        return False

    is_main_thread = (threading.current_thread() is threading.main_thread())
    created_local_db = False
    session = db
    if session is None or not is_main_thread:
        session = SessionLocal()
        created_local_db = True

    try:
        sync_res = agmarknet.sync_if_stale(db=session, state=state)
        return bool(sync_res.get("live"))
    except Exception as e:
        logger.warning("[Agmarknet] Error syncing prices for %s in %s: %s", commodity_name, state, e)
        if session:
            try:
                session.rollback()
            except Exception:
                pass
        return False
    finally:
        if created_local_db and session:
            try:
                session.close()
            except Exception:
                pass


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
    upsert matched Karnataka/state crops into MarketPriceHistory (source='agmarknet_live') and
    the live ticker cache, and return clear sync diagnostics.
    """
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)
    return agmarknet.fetch_and_sync_agmarknet_prices(
        db=db,
        state=canonical_state,
        limit=limit,
    )


@router.get("/history")
def get_market_history(
    commodity: str = Query(..., description="Commodity name or alias"),
    state: Optional[str] = Query("Karnataka", description="Indian state name"),
    district: Optional[str] = Query(None, description="District name"),
    location_name: Optional[str] = Query(None, description="Location name"),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    years: int = Query(6, ge=1, le=10),
    sync_live: Optional[bool] = Query(None, description="Force live Agmarknet sync (True), skip (False), or auto 6h TTL (None)"),
    db: Session = Depends(get_db),
):
    """
    Return database-backed 2021-2026 APMC monthly price history and 12-month seasonal averages
    from MarketPriceHistory, auto-syncing with data.gov.in Agmarknet if stale (>6h) when configured.
    """
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)
    canonical_name = _resolve_commodity_name(commodity)
    return agmarknet.get_market_price_history_series(
        db=db,
        commodity_name=canonical_name,
        state=canonical_state,
        years=years,
        sync_live=sync_live,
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
        cat_entry = find_catalog_entry(c.name)
        norm_cat = normalize_category(c.category, c.name)
        if norm_filter and norm_cat != norm_filter:
            continue
        diff = c.current_price - c.previous_price
        pct = round((diff / c.previous_price) * 100, 2) if c.previous_price else 0
        trend = "up" if diff > 0 else ("down" if diff < 0 else "stable")
        unit_val = c.unit or (cat_entry.get("unit") if cat_entry else "quintal")
        raw_bps = c.by_products if c.by_products else (cat_entry.get("by_products", []) if cat_entry else [])
        res.append({
            "id": c.id,
            "name": c.name,
            "localized_name": translate_commodity_name(c.name, short_lang),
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


@router.get("/{commodity_name}")
def get_commodity_analytics(
    commodity_name: str,
    state: Optional[str] = Query(None, description="Indian state name"),
    district: Optional[str] = Query(None, description="District name"),
    location_name: Optional[str] = Query(None, description="Location name"),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    language: Optional[str] = Query("kn-IN", description="Language code"),
    lang: Optional[str] = Query(None, description="Language code alias"),
    db: Session = Depends(get_db)
):
    """
    Returns complete commodity market analytics:
    1. Basic metadata & current rate
    2. Past 2-Week daily price history (14 days min, max, modal)
    3. Cross-Mandi selling price comparison across regional APMC markets for that state
    4. 5-to-6 Year seasonal monthly price trends (2021-2026) with peak & drop months highlighted
    5. Actionable selling timing recommendations for farmers localized in requested language
    """
    raw_lang = lang or language or "kn-IN"
    norm_lang = language_config.normalize_language_code(raw_lang, default="en-IN")
    short_lang = to_short_lang(norm_lang, default="en")
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)
    canonical_name = _resolve_commodity_name(commodity_name)
    cat_entry = find_catalog_entry(canonical_name) or find_catalog_entry(commodity_name)
    if cat_entry:
        canonical_name = cat_entry["name"]

    # Sprint 4: Try live Agmarknet if configured
    agmarknet_live = _fetch_agmarknet_prices(canonical_name, state=canonical_state, db=db)

    # 1. Fetch commodity record (from models.Commodity, MandiPriceCache, or catalog)
    commodity_record = None
    if canonical_state == "Karnataka":
        commodity_record = db.query(models.Commodity).filter(
            (models.Commodity.name == canonical_name) |
            (models.Commodity.name.ilike(f"%{commodity_name}%"))
        ).first()

    if not commodity_record:
        cached = db.query(models.MandiPriceCache).filter(
            models.MandiPriceCache.state == canonical_state,
            (models.MandiPriceCache.commodity == canonical_name) |
            (models.MandiPriceCache.commodity.ilike(f"%{commodity_name}%"))
        ).first()
        if cached:
            prev = cached.previous_price or cached.modal_price
            diff = cached.modal_price - prev
            pct = round((diff / prev) * 100, 2) if prev else 0.0
            trend = "up" if diff > 0 else ("down" if diff < 0 else "stable")
            by_prods = cached.by_products if cached.by_products else (cat_entry.get("by_products", []) if cat_entry else [])
            commodity_dict = {
                "id": cached.commodity_id or (10000 + cached.id),
                "name": cached.commodity,
                "name_kannada": cat_entry.get("name_kannada") if cat_entry else None,
                "name_hindi": cat_entry.get("name_hindi") if cat_entry else None,
                "category": normalize_category(cached.category, cached.commodity),
                "unit": cached.unit or (cat_entry.get("unit") if cat_entry else "quintal"),
                "current_price": cached.modal_price,
                "previous_price": prev,
                "min_price": cached.min_price,
                "max_price": cached.max_price,
                "market": cached.market or f"{canonical_state} APMC",
                "state": canonical_state,
                "trend": trend,
                "change_pct": pct,
                "by_products": by_prods,
                "updated_at": cached.cached_at.isoformat(),
            }
        elif cat_entry:
            diff = cat_entry["current_price"] - cat_entry["previous_price"]
            pct = round((diff / cat_entry["previous_price"]) * 100, 2) if cat_entry["previous_price"] else 0.0
            trend = "up" if diff > 0 else ("down" if diff < 0 else "stable")
            commodity_dict = {
                "id": 20000 + abs(hash(cat_entry["name"])) % 80000,
                "name": cat_entry["name"],
                "name_kannada": cat_entry.get("name_kannada"),
                "name_hindi": cat_entry.get("name_hindi"),
                "category": cat_entry["category"],
                "unit": cat_entry["unit"],
                "current_price": cat_entry["current_price"],
                "previous_price": cat_entry["previous_price"],
                "min_price": cat_entry["min_price"],
                "max_price": cat_entry["max_price"],
                "market": cat_entry["market"],
                "state": canonical_state,
                "trend": trend,
                "change_pct": pct,
                "by_products": cat_entry.get("by_products", []),
                "updated_at": utc_now().isoformat(),
            }
        else:
            fallback_c = db.query(models.Commodity).first()
            if not fallback_c:
                raise HTTPException(status_code=404, detail="No commodity data found.")
            fb_entry = find_catalog_entry(fallback_c.name)
            diff = fallback_c.current_price - fallback_c.previous_price
            pct = round((diff / fallback_c.previous_price) * 100, 2) if fallback_c.previous_price else 0.0
            trend = "up" if diff > 0 else ("down" if diff < 0 else "stable")
            commodity_dict = {
                "id": fallback_c.id,
                "name": fallback_c.name,
                "name_kannada": fallback_c.name_kannada,
                "name_hindi": fallback_c.name_hindi,
                "category": normalize_category(fallback_c.category, fallback_c.name),
                "unit": fallback_c.unit or (fb_entry.get("unit") if fb_entry else "quintal"),
                "current_price": fallback_c.current_price,
                "previous_price": fallback_c.previous_price,
                "min_price": fallback_c.min_price,
                "max_price": fallback_c.max_price,
                "market": fallback_c.market,
                "state": canonical_state,
                "trend": trend,
                "change_pct": pct,
                "by_products": fallback_c.by_products if fallback_c.by_products else (fb_entry.get("by_products", []) if fb_entry else []),
                "updated_at": fallback_c.updated_at.isoformat(),
            }
    else:
        c_entry = find_catalog_entry(commodity_record.name)
        diff = commodity_record.current_price - commodity_record.previous_price
        pct = round((diff / commodity_record.previous_price) * 100, 2) if commodity_record.previous_price else 0.0
        trend = "up" if diff > 0 else ("down" if diff < 0 else "stable")
        commodity_dict = {
            "id": commodity_record.id,
            "name": commodity_record.name,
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
            "trend": trend,
            "change_pct": pct,
            "by_products": commodity_record.by_products if commodity_record.by_products else (c_entry.get("by_products", []) if c_entry else []),
            "updated_at": commodity_record.updated_at.isoformat(),
        }

    base_price = commodity_dict["current_price"]
    active_crop_name = commodity_dict["name"]
    if not cat_entry:
        cat_entry = find_catalog_entry(active_crop_name)

    commodity_dict["localized_name"] = translate_commodity_name(active_crop_name, short_lang)
    commodity_dict["unit_localized"] = translate_unit(commodity_dict.get("unit"), short_lang)
    commodity_dict["by_products"] = localize_by_products(commodity_dict.get("by_products", []), short_lang)

    # 2. Fetch 2-Week Price History (14 days)
    history_records = (
        db.query(models.TwoWeekHistory)
        .filter(
            models.TwoWeekHistory.commodity_name == active_crop_name,
            models.TwoWeekHistory.state == canonical_state,
        )
        .order_by(models.TwoWeekHistory.day_offset.asc())
        .all()
    )
    if not history_records:
        history_records = (
            db.query(models.TwoWeekHistory)
            .filter(models.TwoWeekHistory.commodity_name == active_crop_name)
            .order_by(models.TwoWeekHistory.day_offset.asc())
            .all()
        )

    two_week_data = []
    if history_records:
        for h in history_records[:14]:
            two_week_data.append({
                "day_offset": h.day_offset,
                "date": h.date_str,
                "min_price": h.min_price,
                "max_price": h.max_price,
                "modal_price": h.modal_price,
            })
    else:
        today = utc_now()
        for day_offset in range(14):
            d_date = today - timedelta(days=day_offset)
            date_str = d_date.strftime("%d %b")
            fluct = 1.0 + (0.015 * ((day_offset % 5) - 2) / 2.0)
            m_price = round(base_price * fluct, 1)
            two_week_data.append({
                "day_offset": day_offset,
                "date": date_str,
                "min_price": round(m_price * 0.94, 1),
                "max_price": round(m_price * 1.06, 1),
                "modal_price": m_price,
            })

    # 3. Cross-Mandi Selling Price Comparison (regional APMC markets)
    mandi_records = (
        db.query(models.MandiPrice)
        .filter(
            models.MandiPrice.commodity_name == active_crop_name,
            models.MandiPrice.state == canonical_state,
        )
        .order_by(models.MandiPrice.modal_price.desc())
        .all()
    )
    if not mandi_records:
        mandi_records = (
            db.query(models.MandiPrice)
            .filter(models.MandiPrice.commodity_name == active_crop_name)
            .order_by(models.MandiPrice.modal_price.desc())
            .all()
        )

    cross_mandi_data = []
    best_market = None
    max_rate = 0

    if mandi_records:
        for m in mandi_records:
            diff_from_base = m.modal_price - base_price
            if m.modal_price > max_rate:
                max_rate = m.modal_price
                best_market = m.market_name
            cross_mandi_data.append({
                "market_name": m.market_name,
                "district": m.district,
                "state": m.state,
                "min_price": m.min_price,
                "max_price": m.max_price,
                "modal_price": m.modal_price,
                "arrivals_tonnes": m.arrivals_tonnes,
                "diff_from_base": round(diff_from_base, 1),
                "diff_pct": round((diff_from_base / base_price) * 100, 1) if base_price else 0,
                "is_highest": False,
            })
    elif cat_entry and cat_entry.get("regional_markets"):
        for idx, item in enumerate(cat_entry["regional_markets"]):
            m_price = round(base_price * item.get("mult", 1.0), 1)
            diff_from_base = m_price - base_price
            if m_price > max_rate:
                max_rate = m_price
                best_market = item["market"]
            cross_mandi_data.append({
                "market_name": item["market"],
                "district": item["district"],
                "state": item["state"],
                "min_price": round(m_price * 0.92, 1),
                "max_price": round(m_price * 1.08, 1),
                "modal_price": m_price,
                "arrivals_tonnes": round(22.0 + (idx * 8.5), 1),
                "diff_from_base": round(diff_from_base, 1),
                "diff_pct": round((diff_from_base / base_price) * 100, 1) if base_price else 0,
                "is_highest": False,
            })
    else:
        state_mandis = STATE_REGIONAL_MANDIS.get(canonical_state, STATE_REGIONAL_MANDIS.get("Karnataka", []))
        variations = [1.04, 1.01, 0.99, 0.96, 1.02, 0.98, 1.0]
        for idx, item in enumerate(state_mandis):
            var = variations[idx % len(variations)]
            m_price = round(base_price * var, 1)
            diff_from_base = m_price - base_price
            if m_price > max_rate:
                max_rate = m_price
                best_market = item["market"]
            cross_mandi_data.append({
                "market_name": item["market"],
                "district": item["district"],
                "state": canonical_state,
                "min_price": round(m_price * 0.92, 1),
                "max_price": round(m_price * 1.08, 1),
                "modal_price": m_price,
                "arrivals_tonnes": round(15.0 + (idx * 4.5), 1),
                "diff_from_base": round(diff_from_base, 1),
                "diff_pct": round((diff_from_base / base_price) * 100, 1) if base_price else 0,
                "is_highest": False,
            })

    for m in cross_mandi_data:
        if m["market_name"] == best_market:
            m["is_highest"] = True

    # 4. Fetch DB-backed 6-Year Seasonal Price Trends (2021-2026) from MarketPriceHistory
    history_bundle = agmarknet.get_market_price_history_series(
        db=db,
        commodity_name=active_crop_name,
        state=canonical_state,
        years=6,
        sync_live=False,
    )
    seasonal_data = history_bundle["history"]
    monthly_pattern = history_bundle["monthly_pattern"]
    peak_months = set(history_bundle["peak_months"])
    drop_months = set(history_bundle["drop_months"])
    has_live_sync = bool(history_bundle.get("has_live_sync") or agmarknet_live)

    # 5. Farmer Selling Timing Recommendations localized in requested language
    timing_recommendations = _generate_timing_advice(
        active_crop_name,
        peak_months,
        drop_months,
        canonical_state,
        norm_lang,
        cat_entry=cat_entry,
    )

    return {
        "state": canonical_state,
        "language": norm_lang,
        "commodity": commodity_dict,
        "by_products": commodity_dict.get("by_products", []),
        "two_week_history": two_week_data,
        "cross_mandi_comparison": cross_mandi_data,
        "best_mandi": best_market,
        "highest_modal_price": max_rate,
        "six_year_seasonal": seasonal_data,
        "monthly_pattern": monthly_pattern,
        "peak_months": list(peak_months),
        "drop_months": list(drop_months),
        "selling_advisory": timing_recommendations,
        "data_source": agmarknet.LIVE_SOURCE_LABEL if has_live_sync else agmarknet.HISTORICAL_SOURCE_LABEL,
        "has_live_sync": has_live_sync,
        "last_synced_at": history_bundle.get("last_synced_at"),
        "api_status": {"data_gov": "live" if has_live_sync else "demo"},
    }


def _generate_timing_advice(
    name: str,
    peaks: set,
    drops: set,
    state: str,
    language: str,
    cat_entry: Optional[Dict[str, Any]] = None,
) -> dict:
    """Generate farmer selling timing advisory tailored to state crop cycles and target language."""
    norm_lang = language_config.normalize_language_code(language, default="en-IN")
    short_lang = to_short_lang(norm_lang, default="en")
    peaks_str = ", ".join(sorted(peaks)) if peaks else "May – July"
    drops_str = ", ".join(sorted(drops)) if drops else "December – January"
    low_crop = name.lower()

    # English defaults (enriched by catalog advisory if available)
    adv_meta = (cat_entry or {}).get("advisory", {})
    headline = adv_meta.get("headline") or "Market Trend Favorable in Off-Season Months"
    advice = (
        f"Historical 6-year data reveals peak prices in {state} typically occur during {peaks_str}. "
        f"Post-harvest arrivals in {drops_str} depress rates. Stagger sales or leverage value-added derivatives to avoid distress selling."
    )
    window = adv_meta.get("window") or peaks_str
    storage = adv_meta.get("storage") or "Warehouse receipt / pledge loan recommended"

    if "sugarcane" in low_crop:
        headline = adv_meta.get("headline") or "High-Sucrose Harvesting & Jaggery Conversion Maximize ₹/tonne Value"
        advice = (
            f"Ensure cane crushing within 24–48 hours of harvest to preserve sucrose recovery (>11.5%) and capture full FRP/SAP rates. "
            f"Peak brix and artisanal jaggery (Gur) realizations occur in {peaks_str}; bagasse and molasses add secondary mill value."
        )
    elif "cotton" in low_crop:
        headline = "Lean Monsoon Window Yields Highest Realization for Cotton"
        advice = (
            f"Cotton arrivals peak in winter ({drops_str}), pushing prices to season lows. "
            f"Textile mill procurement surges in {peaks_str}. "
            f"Hold dry bolls in moisture-safe godowns to capture higher market prices across {state} APMCs."
        )
        window = "April to July"
        storage = "High (airtight ginning/godown storage)"
    elif "chilli" in low_crop:
        headline = "Dry Season Export Demand Spikes Guntur, Byadgi & Khammam Mandis"
        advice = (
            f"Heavy fresh red chilli arrivals depress mandi rates during {drops_str}. "
            f"Cold-storage stock fetches peak realization in {peaks_str}. "
            f"Deposit dried chilli in approved cold storage facilities to capture ₹2,000–₹3,500/q premium."
        )
        window = "May to August"
        storage = "Cold Storage (0–4°C, 65% RH required)"
    elif "areca" in low_crop:
        headline = "Pre-Monsoon High Value Window Approaching"
        advice = (
            f"Historical 6-year data reveals peak prices occur during {peaks_str} when arrivals taper. "
            f"Harvest glut in {drops_str} depresses prices. "
            f"Hold quality Chali (<11% moisture) for sale in {peaks_str} to maximize return."
        )
        window = "April to July"
        storage = "High (well-dried Chali stores up to 12 months)"
    elif "paddy" in low_crop:
        headline = "Post-Harvest Trough in Progress; Price Recovery by Mid-Year"
        advice = (
            f"Paddy experiences seasonal price troughs during harvest months ({drops_str}). "
            f"Prices recover strongly in {peaks_str}. "
            f"Avail warehouse pledge loan scheme in {state} to hold stock for 3–4 months."
        )
        window = "May to August"
        storage = "Medium (requires moisture <13% and pest-proof godowns)"
    elif "onion" in low_crop:
        headline = "Rabi Storage Window Yields Substantial Arbitrage"
        advice = (
            f"Kharif glut in {drops_str} drops prices. Lean arrivals in {peaks_str} offer maximum realization. "
            f"Store well-cured Rabi onions in well-ventilated chawls for staggered marketing."
        )
        window = "August to October"
        storage = "Moderate (ventilated structure, check for rotting fortnightly)"
    elif "soybean" in low_crop:
        headline = "Crushing Plant Demand Surges in Mid-Year"
        advice = (
            f"Post-monsoon harvest glut causes price drops in {drops_str}. Solvent extraction plants "
            f"compete aggressively for quality soybean in {peaks_str}."
        )
        window = "April to June"
        storage = "High (dry seed <10% moisture)"

    loc_name = translate_commodity_name(name, short_lang)
    loc_peaks = translate_months_in_text(peaks_str, short_lang)
    loc_drops = translate_months_in_text(drops_str, short_lang)
    loc_window_range = translate_months_in_text(window, short_lang)
    loc_storage = localize_storage_text(storage, short_lang)

    # Localized headline & translation dictionary
    lang_prefixes = {
        "te-IN": {
            "headline": f"{loc_name} మార్కెట్ సలహా: ఆఫ్-సీజన్‌లో గరిష్ట ధర అవకాశాలు",
            "window": loc_window_range,
            "advice": f"గత 6 సంవత్సరాల ధరల విశ్లేషణ ప్రకారం {state} మండీలలో {loc_peaks} సమయంలో గరిష్ట ధరలు లభిస్తాయి. {loc_drops} పంట కోత సమయాలలో తక్కువ ధరలు ఉన్నప్పుడు తొందరపడి అమ్మకుండా గిడ్డంగి నిల్వ లేదా లోన్ సదుపాయం ఉపయోగించుకోండి.",
        },
        "hi-IN": {
            "headline": f"{loc_name} विपणन सलाह: ऑफ-सीजन में उच्चतम मूल्य के अवसर",
            "window": loc_window_range,
            "advice": f"पिछले 6 वर्षों के मंडी आंकड़ों के अनुसार {state} में {loc_peaks} के दौरान अधिकतम भाव मिलते हैं। {loc_drops} की आवक के दौरान औने-पौने दामों में बेचने से बचें और वैज्ञानिक भंडारण का लाभ उठाएं।",
        },
        "ta-IN": {
            "headline": f"{loc_name} சந்தை வழிகாட்டல்: உச்ச விலை பெறும் காலம்",
            "window": loc_window_range,
            "advice": f"கடந்த 6 ஆண்டுகளின் சந்தை நிலவரப்படி {state} ஒழுங்குமுறை விற்பனைக் கூடங்களில் {loc_peaks} மாதங்களில் அதிக விலை கிடைக்கிறது. {loc_drops} அறுவடை காலத்தில் அவசர விற்பனையைத் தவிர்த்து சேமிப்புக் கிடங்குகளைப் பயன்படுத்துங்கள்.",
        },
        "mr-IN": {
            "headline": f"{loc_name} कृषी बाजार सल्ला: हंगामोत्तर काळात उच्च दर",
            "window": loc_window_range,
            "advice": f"मागील ६ वर्षांच्या बाजार आकडेवारीनुसार {state} मधील बाजार समित्यांमध्ये {loc_peaks} दरम्यान उच्च दर मिळतात. {loc_drops} आवक काळात घाईघाईने विक्री न करता साठवणूक करावी.",
        },
        "kn-IN": {
            "headline": f"{loc_name} ಮಾರುಕಟ್ಟೆ ಸಲಹೆ: ಹಂಗಾಮಿಲ್ಲದ ಸಮಯದಲ್ಲಿ ಉತ್ತಮ ದರ",
            "window": loc_window_range,
            "advice": f"ಕಳೆದ 6 ವರ್ಷಗಳ ಎಪಿಎಂಸಿ ದರಗಳ ಪ್ರಕಾರ {state} ನಲ್ಲಿ {loc_peaks} ಅವಧಿಯಲ್ಲಿ ಗರಿಷ್ಠ ಬೆಲೆ ಕಂಡುಬರುತ್ತದೆ. {loc_drops} ಕೊಯ್ಲು ಸಮಯದಲ್ಲಿ ತೀವ್ರ ದರ ಇಳಿಕೆಯಾಗುವುದರಿಂದ ಗೋದಾಮು ಶೇಖರಣೆ ಲಾಭದಾಯಕ.",
        },
        "ml-IN": {
            "headline": f"{loc_name} വിപണി ഉപദേശം: ഓഫ്-സീസണിൽ ഉയർന്ന വിലയ്ക്ക് അവസരം",
            "window": loc_window_range,
            "advice": f"കഴിഞ്ഞ 6 വർഷത്തെ മണ്ഡി വിവരങ്ങൾ പ്രകാരം {state}-ൽ {loc_peaks} മാസങ്ങളിൽ ഏറ്റവും ഉയർന്ന വില ലഭിക്കുന്നു. {loc_drops} വിളവെടുപ്പ് കാലത്ത് തിടുക്കപ്പെട്ട് വിൽക്കാതെ വെയർഹൗസ് സംഭരണമോ പ്ലെഡ്ജ് ലോണോ പ്രയോജനപ്പെടുത്തുക.",
        },
    }

    loc = lang_prefixes.get(norm_lang)
    headline_loc = loc["headline"] if loc else headline
    advice_loc = loc["advice"] if loc else advice
    window_loc = loc["window"] if loc else loc_window_range

    return {
        "headline": headline_loc,
        "advice": advice_loc,
        "best_selling_window": window_loc,
        "storage_feasibility": loc_storage,
    }
