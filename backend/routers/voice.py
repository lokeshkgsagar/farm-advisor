"""
Multilingual Voice Assistant Router — Live Gemini + Sarvam AI (saaras:v4 & bulbul:v3).
Never uses canned/stored Q&A fallbacks; always executes live Gemini reasoning with
location-aware Open-Meteo weather and cached APMC mandi price context.
"""
import asyncio
import base64
import hashlib
import json
import logging
import re
import time
from collections import OrderedDict
from datetime import datetime
from typing import List, Optional

import edge_tts
import httpx
from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel

import config
import language_config
import location_service
import models
import success_rate_service
from routers import business_portal
from services import demand_intelligence, diversification_service, tts_cache, tts_normalizer

logger = logging.getLogger("voice")

router = APIRouter(prefix="/api/voice", tags=["voice"])

# ──────────────────────── LANGUAGE CONFIG ────────────────────────────────────

AGRICULTURAL_KEYTERMS = [
    "APMC",
    "mandi",
    "paddy",
    "arecanut",
    "areca",
    "ginger",
    "maize",
    "corn",
    "NPK",
    "urea",
    "DAP",
    "MOP",
    "fungicide",
    "pesticide",
    "blight",
    "stem borer",
    "PM-KISAN",
    "PM-KUSUM",
    "PMFBY",
    "KCC",
    "Nandini",
    "acre",
    "barrel",
    "quintal",
    "Kirloskar",
    "submersible",
    "borewell",
    "power tiller",
    "sprayer",
    "success rate",
]

LANGUAGE_MAP = {
    cfg["short_code"]: {
        "sarvam_code": code,
        "gemini_name": cfg["gemini_name"],
        "edge_tts_voice": cfg["edge_tts_voice"],
    }
    for code, cfg in language_config.SUPPORTED_LANGUAGES.items()
}

SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"
SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"


def normalize_language_code(lang: Optional[str], default: str = "kn-IN") -> str:
    """Normalize short or regional language codes to supported Sarvam/Gemini BCP-47 codes."""
    return language_config.normalize_language_code(lang, default=default)


# ──────────────────── INTERNAL TOOL FUNCTIONS ────────────────────────────────
# These are called by Gemini's tool-calling loop to fetch real farm data.

def _get_db_session():
    """Get a one-shot DB session for tool calls."""
    from database import SessionLocal
    return SessionLocal()


def tool_get_weather_and_irrigation_advice(
    location: str = "Bengaluru",
    lat: Optional[float] = None,
    lon: Optional[float] = None,
) -> dict:
    """Fetch live Open-Meteo weather advisories and irrigation recommendations."""
    resolved = location_service.resolve_coordinates(lat=lat, lon=lon, location_name=location)
    q_lat = resolved["latitude"] if resolved["latitude"] is not None else 12.9716
    q_lon = resolved["longitude"] if resolved["longitude"] is not None else 77.5946
    loc_label = resolved["location_name"] if resolved["location_name"] != "Not specified" else (location or "Bengaluru")

    t0 = time.perf_counter()
    logger.info("[Weather Tool] Querying Open-Meteo for '%s' (lat=%.4f, lon=%.4f)...", loc_label, q_lat, q_lon)

    try:
        weather = location_service.fetch_live_weather_sync(q_lat, q_lon, loc_label)
        elapsed = time.perf_counter() - t0
        if weather.get("is_live"):
            today_rain = weather.get("rain_today_mm") or 0.0
            rain_prob = weather.get("rain_prob_pct") or 0
            tmax = weather.get("temp_max") or weather.get("temp_now") or 28.0
            tmin = weather.get("temp_min") or 19.0
            advice = []
            if today_rain > 10 or rain_prob > 70:
                advice.append("Heavy rain expected — postpone harvesting and avoid spraying pesticides.")
            elif today_rain == 0 and rain_prob < 25:
                advice.append("Dry weather window — good for harvesting, sun-drying, and foliar sprays.")
            advice.append(f"Temperature range: {tmin}°C – {tmax}°C (current {weather.get('temp_now')}°C, humidity {weather.get('humidity_pct')}%).")
            if tmax > 32:
                advice.append("High temperature alert — increase irrigation frequency for vegetable crops.")
            logger.info("[Weather Tool] Live Open-Meteo advice fetched for %s in %.2fs", loc_label, elapsed)
            return {
                "location": loc_label,
                "latitude": q_lat,
                "longitude": q_lon,
                "is_live": True,
                "today_rain_mm": today_rain,
                "rain_prob_pct": rain_prob,
                "temp_max": tmax,
                "temp_min": tmin,
                "current_temp_c": weather.get("temp_now"),
                "humidity_pct": weather.get("humidity_pct"),
                "advisories": advice,
            }
        return {
            "location": loc_label,
            "is_live": False,
            "error": weather.get("summary_text", "Live weather fetch failed"),
        }
    except Exception as exc:
        logger.error("[Weather Tool] Failed fetching Open-Meteo for %s: %s", loc_label, exc)
        print(f"[Weather Tool ERROR] {exc}", flush=True)
        return {"location": loc_label, "is_live": False, "error": str(exc)}


def tool_get_commodity_mandi_prices(commodity: str = "paddy") -> dict:
    """Fetch current cached APMC mandi prices for the specified commodity from SQLite."""
    db = _get_db_session()
    try:
        aliases = {
            "paddy": "Paddy (Fine)",
            "rice": "Paddy (Fine)",
            "areca": "Areca Nut",
            "arecanut": "Areca Nut",
            "ginger": "Ginger (Fresh)",
            "corn": "Corn / Maize",
            "maize": "Corn / Maize",
            "pepper": "Black Pepper",
            "coconut": "Coconut (Copra)",
        }
        canonical = aliases.get((commodity or "paddy").lower().strip(), commodity)
        c = db.query(models.Commodity).filter(
            models.Commodity.name.ilike(f"%{canonical}%")
        ).first()
        if not c:
            c = db.query(models.Commodity).filter(
                models.Commodity.name.ilike(f"%{commodity}%")
            ).first()
        mandis = db.query(models.MandiPrice).filter(
            models.MandiPrice.commodity_name.ilike(f"%{canonical}%")
        ).order_by(models.MandiPrice.modal_price.desc()).limit(6).all()
        if not mandis and c:
            mandis = db.query(models.MandiPrice).filter(
                models.MandiPrice.commodity_name.ilike(f"%{c.name}%")
            ).order_by(models.MandiPrice.modal_price.desc()).limit(6).all()
        mandi_list = [
            {
                "market": m.market_name,
                "district": m.district,
                "state": m.state,
                "min": m.min_price,
                "max": m.max_price,
                "modal": m.modal_price,
                "recorded_date": m.recorded_date,
            }
            for m in mandis
        ]
        if not c and not mandi_list:
            return {"commodity": commodity, "found": False, "note": "No matching APMC record found in local cache."}
        return {
            "commodity": c.name if c else commodity,
            "unit": c.unit if c else "quintal",
            "current_price_rs": c.current_price if c else (mandi_list[0]["modal"] if mandi_list else None),
            "trend": "up" if c and c.current_price > c.previous_price else "stable",
            "top_mandis": mandi_list,
        }
    finally:
        db.close()


def tool_get_dairy_milk_rates() -> dict:
    """Fetch current milk procurement rates from local SQLite DB."""
    db = _get_db_session()
    try:
        rates = db.query(models.DairyProcurementRate).order_by(
            models.DairyProcurementRate.rate_per_litre.desc()
        ).limit(8).all()
        rate_list = [
            {
                "dairy": r.dairy_name,
                "milk_type": r.milk_type,
                "slab": r.slab_name,
                "base_fat_pct": r.base_fat_pct,
                "base_snf_pct": r.base_snf_pct,
                "rate_per_litre": r.rate_per_litre,
                "govt_incentive": r.govt_incentive,
            }
            for r in rates
        ]
        return {"milk_rates": rate_list, "note": "Rates per litre from cached dairy procurement table."}
    finally:
        db.close()


def tool_get_farm_balance_sheet_summary() -> dict:
    """Return current year farm revenue vs expense summary from ledger."""
    db = _get_db_session()
    try:
        entries = db.query(models.FarmLedgerEntry).all()
        total_income = sum(e.amount for e in entries if e.entry_type in ("revenue", "income"))
        total_expense = sum(e.amount for e in entries if e.entry_type == "expense")
        net = total_income - total_expense
        return {
            "year": datetime.now().year,
            "total_income_rs": round(total_income, 2),
            "total_expense_rs": round(total_expense, 2),
            "net_profit_rs": round(net, 2),
            "status": "Profit" if net >= 0 else "Loss",
        }
    finally:
        db.close()


def tool_get_upcoming_scheme_deadlines() -> dict:
    """Return the upcoming government scheme deadlines."""
    db = _get_db_session()
    try:
        notifs = db.query(models.Notification).filter(
            models.Notification.deadline_date.isnot(None)
        ).order_by(models.Notification.deadline_date.asc()).limit(5).all()
        schemes = [
            {
                "scheme": n.title,
                "category": n.category,
                "deadline": str(n.deadline_date or "Ongoing"),
                "benefit": n.benefit_amount or "See notification for details",
            }
            for n in notifs
        ]
        return {"upcoming_deadlines": schemes, "helpline": "PM-Kisan Helpline: 155261"}
    finally:
        db.close()


CATEGORY_KEYWORD_MAP = {
    "water_pump": ("pump", "pumps", "pumpset", "submersible", "monoblock", "kirloskar", "cri", "texmo", "shakti", "ಪಂಪ್", "पंप"),
    "machinery": ("tiller", "tillers", "vst", "tractor", "tractors", "brush cutter", "chaff cutter", "chaff", "weeder", "weeders", "kisankraft", "harvester", "john deere", "machine", "machines", "machinery", "ಟಿಲ್ಲರ್", "ಟ್ರ್ಯಾಕ್ಟರ್", "ट्रैक्टर"),
    "tools": ("sprayer", "sprayers", "aspee", "neptune", "chainsaw", "stihl", "drip", "jain", "honda", "tool", "tools", "equipment", "ಸ್ಪ್ರೇಯರ್", "स्प्रेयर"),
    "inputs": ("pipe", "pipes", "hdpe", "column pipe", "ashirvad", "tarpaulin", "silpaulin", "inputs", "agri shop", "agro shop"),
    "borewell": ("borewell", "bore well", "drilling", "digger", "vinayaka", "deccan", "ಬೋರ್", "ಬೋರ್‌ವೆಲ್", "बोरवेल"),
    "mechanic": ("mechanic", "repair", "rewinding", "garage", "ravi", "vijayanagara", "ಮೆಕ್ಯಾನಿಕ್", "ರಿಪೇರಿ", "मैकेनिक"),
    "electrician": ("electrician", "starter", "wiring", "3-phase", "prakash", "mahesh", "ಎಲೆಕ್ಟ್ರಿಷಿಯನ್", "इलेक्ट्रीशियन"),
    "contract_service": ("contractor", "spraying team", "drone", "labour", "harvesters", "fitter"),
}

SHOP_OFFER_CATEGORIES = {"water_pump", "machinery", "tools", "inputs"}

SUCCESS_QUERY_TRIGGERS = (
    "success rate", "success", "rating", "review", "reviews", "feedback",
    "best", "top", "good", "reliable", "recommend", "complaint", "complaints",
    "kirloskar", "cri ", "texmo", "shakti", "vst", "honda", "kisankraft",
    "aspee", "neptune", "stihl", "jain drip", "ashirvad", "silpaulin",
    "borewell", "digger", "mechanic", "electrician", "submersible",
    "power tiller", "tiller", "brush cutter", "chaff cutter", "chaff",
    "weeder", "sprayer", "knapsack", "chainsaw", "pump", "pipe", "hdpe",
    "tarpaulin", "tool", "tools", "machine", "machinery", "inputs", "equipment",
    "ಪಂಪ್", "ಬೋರ್", "ಮೆಕ್ಯಾನಿಕ್", "ರೇಟಿಂಗ್", "ಟಿಲ್ಲರ್", "ಟ್ರ್ಯಾಕ್ಟರ್", "ಸ್ಪ್ರೇಯರ್",
    "ವಿಮರ್ಶೆ", "ಯಶಸ್ಸು", "ಉತ್ತಮ", "पंप", "बोरवेल", "सफलता", "रेटिंग", "समीक्षा",
    "ट्रैक्टर", "स्प्रेयर",
)

_PLURAL_SINGULAR_MAP = {
    "pumps": "pump",
    "pumpsets": "pumpset",
    "sprayers": "sprayer",
    "tillers": "tiller",
    "pipes": "pipe",
    "cutters": "cutter",
    "tractors": "tractor",
    "weeders": "weeder",
    "chainsaws": "chainsaw",
    "tarpaulins": "tarpaulin",
    "drips": "drip",
}

_VOICE_QUERY_STOP_WORDS = {
    "what", "is", "are", "the", "success", "rate", "of", "for", "best", "top", "good",
    "nearby", "near", "me", "in", "or", "and", "a", "an", "find", "show", "give",
    "list", "tell", "about", "reviews", "review", "rating", "ratings", "service",
    "provider", "providers", "product", "products", "digger", "which", "where",
    "can", "buy", "purchase", "need", "want", "get", "price", "prices", "cost",
    "rates", "stock", "available", "availability", "shop", "shops", "store",
    "seller", "sellers", "sell", "selling", "sells", "how", "much", "with", "from",
    "please", "recommend", "recommended", "recommendation", "compare", "offer", "offers",
    "any", "has", "have", "there", "around", "tool", "tools", "machine", "machines",
    "machinery", "equipment", "agricultural", "agriculture", "agri", "farm", "farming",
}


def _extract_product_tokens(query_text: Optional[str]) -> list[str]:
    if not query_text:
        return []
    raw_tokens = re.findall(r"[a-zA-Z0-9]+", query_text.lower())
    out: list[str] = []
    for tok in raw_tokens:
        if tok in _VOICE_QUERY_STOP_WORDS or len(tok) < 3:
            continue
        norm = _PLURAL_SINGULAR_MAP.get(tok, tok)
        if norm not in out:
            out.append(norm)
    return out[:5]


def _build_shop_offer_voice_card(db, offer: dict, entity_cache: dict) -> dict:
    """Build a compact voice recommendation card from a ShopInventoryItem offer without exposing subscription tier."""
    entity_metrics = None
    eid = offer.get("catalog_entity_id")
    if eid is not None:
        if eid not in entity_cache:
            entity_cache[eid] = success_rate_service.get_entity_metrics_by_id(db, eid)
        entity_metrics = entity_cache[eid]

    recent_comment = None
    if entity_metrics and entity_metrics.get("recent_reviews"):
        recent_comment = entity_metrics["recent_reviews"][0].get("comment_text")

    return {
        "id": f"offer-{offer['id']}",
        "inventory_item_id": offer["id"],
        "catalog_entity_id": eid,
        "card_type": "shop_offer",
        "entity_type": entity_metrics["entity_type"] if entity_metrics else "product",
        "name": offer["item_name"],
        "item_name": offer["item_name"],
        "category": offer["category"],
        "brand_or_specialty": offer.get("brand_or_model") or (entity_metrics.get("brand_or_specialty") if entity_metrics else None),
        "brand_or_model": offer.get("brand_or_model"),
        "unit": offer.get("unit") or "unit",
        "selling_price_inr": offer["selling_price_inr"],
        "mrp_inr": offer.get("mrp_inr"),
        "available_stock": offer["available_stock"],
        "is_out_of_stock": offer["is_out_of_stock"],
        "shop_name": offer["shop_name"],
        "district": offer["district"],
        "state": entity_metrics["state"] if entity_metrics else "Karnataka",
        "phone_number": offer["phone_number"],
        "contact_phone": offer["phone_number"],
        "success_rate_pct": entity_metrics["success_rate_pct"] if entity_metrics else 0.0,
        "total_reviews": entity_metrics["total_reviews"] if entity_metrics else 0,
        "farmer_verified_count": entity_metrics["farmer_verified_count"] if entity_metrics else 0,
        "complaint_count": entity_metrics["complaint_count"] if entity_metrics else 0,
        "top_tags": entity_metrics["top_tags"] if entity_metrics else [],
        "recent_comment": recent_comment,
    }


def _query_shop_offer_cards(
    db,
    tokens: Optional[list[str]] = None,
    category: Optional[str] = None,
    district: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = 4,
) -> list[dict]:
    """Query ranked ShopInventoryItem offers (Monthly Pass > Free > Out of Stock) and map to voice cards."""
    offers = business_portal.query_ranked_shop_offers(
        db=db,
        q=q,
        district=district,
        category=category,
        tokens=tokens,
        limit=limit,
    )
    if not offers:
        return []
    entity_cache: dict = {}
    return [_build_shop_offer_voice_card(db, offer, entity_cache) for offer in offers]


def _detect_success_rate_query(query_text: Optional[str], location_name: Optional[str] = None) -> Optional[dict]:
    """
    Detect if a farmer query asks about agricultural tools, pumps, sprayers, tillers,
    pipes, inputs, machines, or product/service success rates and providers.
    Returns matched cards (prioritizing ShopInventoryItem offers with live prices/stock)
    and search metadata, or None if unrelated.
    """
    if not query_text:
        return None
    q_lower = query_text.lower().strip()
    if not any(trigger in q_lower for trigger in SUCCESS_QUERY_TRIGGERS):
        return None

    detected_category = None
    for cat_key, kws in CATEGORY_KEYWORD_MAP.items():
        if any(kw in q_lower for kw in kws):
            detected_category = cat_key
            break

    detected_entity_type = None
    if detected_category in ("borewell", "mechanic", "electrician", "contract_service") or any(
        w in q_lower for w in ("provider", "service", "digger", "mechanic", "electrician", "contractor")
    ):
        detected_entity_type = "service_provider"
    elif detected_category in SHOP_OFFER_CATEGORIES:
        detected_entity_type = "product"

    meaningful_tokens = _extract_product_tokens(q_lower)
    search_q = " ".join(meaningful_tokens[:4]) if meaningful_tokens else None

    district_hint = None
    if location_name and location_name not in ("Not specified", "Karnataka, India"):
        district_hint = location_name.split(",")[0].strip()

    prefer_nearby = "nearby" in q_lower or "near " in q_lower or q_lower.endswith(" near")

    db = _get_db_session()
    try:
        cards: list[dict] = []

        # 1. Query ShopInventoryItem joined with verified sellers ahead of CatalogEntity
        #    for tools, pumps, sprayers, tillers, pipes, inputs, or machines.
        if detected_entity_type != "service_provider":
            if prefer_nearby and district_hint:
                if meaningful_tokens:
                    cards = _query_shop_offer_cards(
                        db,
                        tokens=meaningful_tokens,
                        district=district_hint,
                        limit=4,
                    )
                elif detected_category in SHOP_OFFER_CATEGORIES:
                    cards = _query_shop_offer_cards(
                        db,
                        category=detected_category,
                        district=district_hint,
                        limit=4,
                    )
            if not cards and meaningful_tokens:
                cards = _query_shop_offer_cards(
                    db,
                    tokens=meaningful_tokens,
                    limit=4,
                )
            if not cards and detected_category in SHOP_OFFER_CATEGORIES and not meaningful_tokens:
                cards = _query_shop_offer_cards(
                    db,
                    category=detected_category,
                    limit=4,
                )

        if cards:
            return {
                "matched": True,
                "category": detected_category,
                "entity_type": detected_entity_type or "product",
                "cards": cards,
            }

        # 2. Fall back to CatalogEntity success rates (service providers or unstocked products)
        items = []
        if prefer_nearby and district_hint:
            items = success_rate_service.query_success_rates(
                db,
                entity_type=detected_entity_type,
                category=detected_category,
                district=district_hint,
                q=None if detected_category else search_q,
                limit=4,
            )
        if not items and search_q:
            items = success_rate_service.query_success_rates(
                db,
                entity_type=detected_entity_type,
                category=None,
                q=search_q,
                limit=4,
            )
        if not items and detected_category:
            items = success_rate_service.query_success_rates(
                db,
                entity_type=detected_entity_type,
                category=detected_category,
                limit=4,
            )
        if not items and detected_entity_type:
            items = success_rate_service.query_success_rates(
                db,
                entity_type=detected_entity_type,
                limit=4,
            )
        if not items:
            items = success_rate_service.query_success_rates(db, limit=3)

        cards = [
            {
                "id": it["id"],
                "entity_type": it["entity_type"],
                "name": it["name"],
                "category": it["category"],
                "brand_or_specialty": it["brand_or_specialty"],
                "district": it["district"],
                "state": it["state"],
                "contact_phone": it["contact_phone"],
                "success_rate_pct": it["success_rate_pct"],
                "total_reviews": it["total_reviews"],
                "farmer_verified_count": it["farmer_verified_count"],
                "complaint_count": it["complaint_count"],
                "top_tags": it["top_tags"],
                "recent_comment": (
                    it["recent_reviews"][0]["comment_text"]
                    if it.get("recent_reviews")
                    else None
                ),
            }
            for it in items[:4]
        ]
        return {
            "matched": bool(cards),
            "category": detected_category,
            "entity_type": detected_entity_type,
            "cards": cards,
        }
    finally:
        db.close()


def tool_get_product_service_success_rates(
    query: str = "",
    entity_type: Optional[str] = None,
    category: Optional[str] = None,
    district: Optional[str] = None,
) -> dict:
    """Fetch live shop prices, stock availability, and field-verified product/service success rates."""
    db = _get_db_session()
    try:
        if entity_type != "service_provider" and (
            category in SHOP_OFFER_CATEGORIES or not category or query
        ):
            tokens = _extract_product_tokens(query) if query else []
            shop_cards = _query_shop_offer_cards(
                db=db,
                tokens=tokens or None,
                category=category if category in SHOP_OFFER_CATEGORIES else None,
                district=district,
                limit=4,
            )
            if not shop_cards and district:
                shop_cards = _query_shop_offer_cards(
                    db=db,
                    tokens=tokens or None,
                    category=category if category in SHOP_OFFER_CATEGORIES else None,
                    limit=4,
                )
            if shop_cards:
                return {"results": shop_cards, "total": len(shop_cards)}

        items = success_rate_service.query_success_rates(
            db=db,
            entity_type=entity_type,
            category=category,
            district=district,
            q=query or None,
            limit=4,
        )
        if not items and (query or district):
            items = success_rate_service.query_success_rates(
                db=db,
                entity_type=entity_type,
                category=category,
                limit=4,
            )
        summary = [
            {
                "id": it["id"],
                "name": it["name"],
                "entity_type": it["entity_type"],
                "category": it["category"],
                "district": it["district"],
                "state": it["state"],
                "contact_phone": it["contact_phone"],
                "success_rate_pct": it["success_rate_pct"],
                "total_reviews": it["total_reviews"],
                "farmer_verified_count": it["farmer_verified_count"],
                "complaint_count": it["complaint_count"],
                "top_tags": it["top_tags"],
                "recent_feedback": [
                    r.get("comment_text") for r in it.get("recent_reviews", [])[:2] if r.get("comment_text")
                ],
            }
            for it in items
        ]
        return {"results": summary, "total": len(summary)}
    finally:
        db.close()


# ─────────────────── GEMINI TOOL DEFINITIONS ─────────────────────────────────

GEMINI_TOOLS = [
    {
        "name": "get_weather_and_irrigation_advice",
        "description": "Get live Open-Meteo weather forecast and farm irrigation/harvesting advisories for a location or coordinates.",
        "parameters": {
            "type": "object",
            "properties": {
                "location": {"type": "string", "description": "City, village, or district name"},
                "lat": {"type": "number", "description": "Optional latitude"},
                "lon": {"type": "number", "description": "Optional longitude"},
            },
            "required": [],
        },
    },
    {
        "name": "get_commodity_mandi_prices",
        "description": "Get APMC mandi prices for an agricultural commodity (paddy, areca, ginger, corn, pepper, coconut, tomato, onion, etc.).",
        "parameters": {
            "type": "object",
            "properties": {
                "commodity": {"type": "string", "description": "Commodity name (e.g., paddy, areca, ginger, corn, pepper, coconut)"}
            },
            "required": ["commodity"],
        },
    },
    {
        "name": "get_dairy_milk_rates",
        "description": "Get dairy milk procurement rates (cow and buffalo) from dairies like KMF Nandini, Amul, Dodla, Heritage.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_farm_balance_sheet_summary",
        "description": "Get the current year farm revenue and expense summary from the farm ledger.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_upcoming_scheme_deadlines",
        "description": "Get upcoming government scheme deadlines, crop insurance enrollment dates, and subsidy windows.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_product_service_success_rates",
        "description": "Look up live shop selling prices, stock availability, shop contacts, and field-verified success rates for agricultural tools, pumps, sprayers, power tillers, pipes, inputs, machines, and service providers (borewell diggers, pump mechanics, electricians, contractors).",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Product name, brand, or service type (e.g. 'Kirloskar pump', 'power tiller', 'sprayer', 'borewell', 'mechanic')"},
                "entity_type": {"type": "string", "description": "Optional: 'product' or 'service_provider'"},
                "category": {"type": "string", "description": "Optional: water_pump, machinery, tools, inputs, borewell, mechanic, electrician, contract_service"},
                "district": {"type": "string", "description": "Optional district filter"},
            },
            "required": [],
        },
    },
]

TOOL_DISPATCH = {
    "get_weather_and_irrigation_advice": tool_get_weather_and_irrigation_advice,
    "get_commodity_mandi_prices": tool_get_commodity_mandi_prices,
    "get_dairy_milk_rates": tool_get_dairy_milk_rates,
    "get_farm_balance_sheet_summary": tool_get_farm_balance_sheet_summary,
    "get_upcoming_scheme_deadlines": tool_get_upcoming_scheme_deadlines,
    "get_product_service_success_rates": tool_get_product_service_success_rates,
}


# ─────────────────── GEMINI AGENTIC CALL ─────────────────────────────────────

def _call_gemini_with_tools(
    query_text: Optional[str],
    language_code: str,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    location_name: Optional[str] = None,
    user_id: Optional[str] = None,
    weather_summary: Optional[str] = None,
    audio_bytes: Optional[bytes] = None,
    audio_mime: str = "audio/webm",
    prefetched_success_cards: Optional[list] = None,
    scan_context: Optional[str] = None,
    session_district: Optional[str] = None,
    diversification_context: Optional[str] = None,
) -> tuple[str, list]:
    """
    Send farmer query (text or raw audio bytes) to live Google Gemini
    (gemini-3.5-flash-lite -> gemini-3.8-flash -> gemini-3.6-flash)
    with location context and agri tool definitions.
    Returns (response_text, captured_success_rate_cards).
    """
    import google.genai as genai
    from google.genai import errors as gerrors
    from google.genai import types as gtypes

    if not config.has_gemini():
        err_msg = "GEMINI_API_KEY is missing; cannot execute live Gemini query."
        logger.error("[Gemini] %s", err_msg)
        print(f"[Gemini ERROR] {err_msg}", flush=True)
        raise RuntimeError(err_msg)

    norm_lang = normalize_language_code(language_code, default="kn-IN")
    if norm_lang == "auto":
        norm_lang = detect_language_from_text(query_text or "", default="kn-IN")
    lang_info = LANGUAGE_MAP.get(norm_lang[:2], LANGUAGE_MAP["en"])

    resolved = location_service.resolve_coordinates(
        lat=lat, lon=lon, location_name=location_name, user_id=user_id
    )
    loc_label = resolved["location_name"] if resolved["location_name"] != "Not specified" else (location_name or "Karnataka, India")
    if weather_summary is None:
        if resolved["latitude"] is not None and resolved["longitude"] is not None:
            weather_info = location_service.fetch_live_weather_sync(
                resolved["latitude"], resolved["longitude"], loc_label
            )
            weather_summary = weather_info["summary_text"]
        else:
            weather_summary = f"Location: {loc_label}."

    client = genai.Client(
        api_key=config.GEMINI_API_KEY,
        http_options=gtypes.HttpOptions(
            timeout=20000,
            retry_options=gtypes.HttpRetryOptions(attempts=1),
        ),
    )

    selected_language = lang_info["gemini_name"]
    pure_script_rule = language_config.build_pure_script_prompt_rule(norm_lang)
    pure_script_block = f"\n{pure_script_rule}" if pure_script_rule else ""
    session_context_block = ""
    if scan_context or session_district or diversification_context:
        ctx_parts = []
        if session_district:
            ctx_parts.append(f"Farmer District: {session_district}")
        if diversification_context:
            ctx_parts.append(f"Crop Diversification Context: {diversification_context}")
        if scan_context:
            ctx_parts.append(
                "Recent WhatsApp Image Scan Context (use this to answer follow-up questions about "
                "dosage per barrel, water mixing, spray schedule, safety notes, or crop/product details):\n"
                f"{scan_context}"
            )
        session_context_block = "\n" + "\n".join(ctx_parts)

    success_context_block = ""
    if prefetched_success_cards:
        success_context_block = (
            "\nVerified Shop Inventory, Live Prices, Stock & Success Rate Records from Farm Advisor DB "
            "(ALWAYS clearly mention the live shop selling price(s) or price range in INR, stock availability, shop name, and success rate if available; NEVER mention subscription tiers or 'Monthly Pass'):\n"
            + json.dumps(prefetched_success_cards, ensure_ascii=False)
        )

    system_instruction = f"""Role: Expert Indian Agronomist & Farm Advisor for Karnataka and India.
User Location: {loc_label} (Brief weather context, use only if relevant: {weather_summary}){session_context_block}{success_context_block}

Strict Rule: Answer ONLY the farmer's exact question directly, factually, and practically (with exact crop varieties, chemical/organic dosages per liter/acre, or scheme eligibility where applicable). Never go off-topic.
Language Rule: Respond strictly in {selected_language} (using natural {selected_language} native script, not transliterated English).{pure_script_block}
Tools: Use `get_commodity_mandi_prices`, `get_weather_and_irrigation_advice`, `get_dairy_milk_rates`, `get_farm_balance_sheet_summary`, `get_upcoming_scheme_deadlines`, or `get_product_service_success_rates` ONLY when the farmer asks about market prices, weather, milk rates, farm finances, government schemes, or agricultural tools, pumps, sprayers, tillers, pipes, machines, shop prices, or product/service ratings & providers. When shop inventory offers with `selling_price_inr` are available, always mention the live shop price(s) or price range and stock status clearly without ever mentioning paid placement or Monthly Pass. Even when tool outputs contain English names, numbers with hyphens, or English units, translate and transliterate EVERY word into pure {selected_language} script and write number ranges in words.
Keep answers concise (under 180 words), clear, and actionable."""

    tool_declarations = [
        gtypes.FunctionDeclaration(
            name=t["name"],
            description=t["description"],
            parameters=t["parameters"],
        )
        for t in GEMINI_TOOLS
    ]
    tools = gtypes.Tool(function_declarations=tool_declarations)
    if audio_bytes is not None:
        audio_lang_note = f" {pure_script_rule}" if pure_script_rule else ""
        user_parts = [
            gtypes.Part.from_bytes(data=audio_bytes, mime_type=audio_mime),
            gtypes.Part(
                text=(
                    "Listen carefully to the farmer's audio. "
                    "If there is no intelligible speech, reply ONLY with: __NO_SPEECH__. "
                    f"Otherwise, transcribe and answer the farmer's exact question directly in {selected_language}.{audio_lang_note}"
                )
            ),
        ]
    else:
        user_parts = [gtypes.Part(text=query_text or "")]
    messages = [gtypes.Content(role="user", parts=user_parts)]

    candidate_models = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash"]
    last_error: Optional[Exception] = None
    captured_cards: list = list(prefetched_success_cards or [])

    for _iteration in range(5):
        response = None
        for _m in candidate_models:
            try:
                t_model_start = time.perf_counter()
                logger.info("[Gemini] Querying model %s (turn %d, lang=%s)...", _m, _iteration + 1, norm_lang)
                response = client.models.generate_content(
                    model=_m,
                    contents=messages,
                    config=gtypes.GenerateContentConfig(
                        system_instruction=system_instruction,
                        tools=[tools],
                        max_output_tokens=1000,
                        thinking_config=gtypes.ThinkingConfig(thinking_level="LOW"),
                    ),
                )
                logger.info("[Gemini] Model %s succeeded in %.2fs", _m, time.perf_counter() - t_model_start)
                break
            except gerrors.ServerError as _err:
                last_error = _err
                logger.error("[Gemini] ServerError (503/504) on %s: %s", _m, _err, exc_info=True)
                print(f"[Gemini SERVER ERROR] Model {_m} failed: {_err}", flush=True)
                continue
            except Exception as _err:
                last_error = _err
                logger.error("[Gemini] Model %s failed: %s: %s", _m, type(_err).__name__, _err, exc_info=True)
                print(f"[Gemini ERROR] Model {_m} failed: {type(_err).__name__}: {_err}", flush=True)
                continue

        if response is None:
            raise RuntimeError(f"All Gemini models failed ({candidate_models}): {last_error}")

        candidate = response.candidates[0] if response.candidates else None
        response_parts = candidate.content.parts if (candidate and candidate.content) else []
        function_calls = [p for p in response_parts if getattr(p, "function_call", None)]

        if not function_calls:
            text_parts = [p.text for p in response_parts if getattr(p, "text", None)]
            final_text = " ".join(text_parts).strip()
            if not final_text:
                raise RuntimeError("Gemini returned an empty text response.")
            return final_text, captured_cards

        tool_results = []
        for part in function_calls:
            fc = part.function_call
            fn = TOOL_DISPATCH.get(fc.name)
            if fn:
                try:
                    args = dict(fc.args) if fc.args else {}
                    if fc.name == "get_weather_and_irrigation_advice":
                        if "lat" not in args and resolved["latitude"] is not None:
                            args["lat"] = resolved["latitude"]
                        if "lon" not in args and resolved["longitude"] is not None:
                            args["lon"] = resolved["longitude"]
                        if "location" not in args and resolved["location_name"] != "Not specified":
                            args["location"] = resolved["location_name"]
                    result_data = fn(**args)
                    if fc.name == "get_product_service_success_rates" and isinstance(result_data, dict):
                        tool_results_cards = result_data.get("results") or []
                        if tool_results_cards:
                            captured_cards = tool_results_cards
                except Exception as e:
                    logger.error("[Gemini Tool] Tool %s failed: %s", fc.name, e, exc_info=True)
                    result_data = {"error": str(e)}
            else:
                result_data = {"error": f"Tool '{fc.name}' not found"}

            tool_results.append(
                gtypes.Part(
                    function_response=gtypes.FunctionResponse(
                        name=fc.name,
                        response=result_data,
                    )
                )
            )

        messages.append(gtypes.Content(role="model", parts=response_parts))
        messages.append(gtypes.Content(role="user", parts=tool_results))

    raise RuntimeError("Gemini reached maximum tool-call iterations without producing a final response.")


# ─────────────────── SARVAM STT / TTS ───────────────────────────────────────

def detect_language_from_text(text: str, default: str = "kn-IN") -> str:
    """Detect Indian language from script unicode ranges, distinguishing Hindi and Marathi."""
    if not text:
        return default
    if any("\u0c80" <= c <= "\u0cff" for c in text):
        return "kn-IN"
    if any("\u0c00" <= c <= "\u0c7f" for c in text):
        return "te-IN"
    if any("\u0b80" <= c <= "\u0bff" for c in text):
        return "ta-IN"
    if any("\u0d00" <= c <= "\u0d7f" for c in text):
        return "ml-IN"
    if any("\u0900" <= c <= "\u097f" for c in text):
        marathi_markers = (
            "आहे", "आहेत", "माझ्या", "माझे", "तुमचा", "शेती", "पीक",
            "पाऊस", "काय", "किती", "नाही", "फवारणी", "खत", "कापणी", "भाव",
        )
        if any(m in text for m in marathi_markers):
            return "mr-IN"
        return "hi-IN"
    if all(ord(c) < 128 for c in text.strip()):
        return "en-IN"
    return default


NO_SPEECH_MESSAGES = {
    "kn-IN": "ದಯವಿಟ್ಟು ಮೈಕ್ ಹತ್ತಿರ ಮಾತನಾಡಿ ಮತ್ತು ಮತ್ತೊಮ್ಮೆ ಪ್ರಯತ್ನಿಸಿ. ನಿಮ್ಮ ಧ್ವನಿ ಸ್ಪಷ್ಟವಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ.",
    "hi-IN": "कृपया माइक के पास बोलें और फिर से प्रयास करें। आपकी आवाज़ स्पष्ट रूप से सुनाई नहीं दी।",
    "te-IN": "దయచేసి మైక్ దగ్గర మాట్లాడి మళ్లీ ప్రయత్నించండి. మీ మాట స్పష్టంగా వినిపించలేదు.",
    "ta-IN": "தயவுசெய்து மைக்கின் அருகில் பேசி மீண்டும் முயற்சிக்கவும். உங்கள் குரல் தெளிவாகக் கேட்கவில்லை.",
    "mr-IN": "कृपया माइकच्या जवळ बोला आणि पुन्हा प्रयत्न करा. तुमचा आवाज स्पष्ट ऐकू आला नाही.",
    "en-IN": "Please speak closer to the microphone and try again. I could not hear clear speech.",
}


def _detect_audio_mime_and_filename(audio_bytes: bytes) -> tuple[str, str]:
    """Detect audio MIME type and filename from magic bytes."""
    if audio_bytes.startswith(b"OggS"):
        return "audio/ogg", "recording.ogg"
    if audio_bytes.startswith(b"RIFF"):
        return "audio/wav", "recording.wav"
    if audio_bytes.startswith(b"\xff\xfb") or audio_bytes.startswith(b"\xff\xf3") or audio_bytes.startswith(b"ID3"):
        return "audio/mpeg", "recording.mp3"
    return "audio/webm", "recording.webm"


def _is_garbled_transcript(text: Optional[str]) -> bool:
    """Return True if transcript is empty, too short, or contains only punctuation/repeated characters."""
    if not text:
        return True
    cleaned = text.strip()
    if len(cleaned) < 2:
        return True
    alnum_chars = [c for c in cleaned if c.isalnum()]
    if len(alnum_chars) < 2:
        return True
    if len(set(alnum_chars)) == 1 and len(alnum_chars) > 3:
        return True
    return False


async def _sarvam_stt(
    audio_bytes: bytes,
    language_code: Optional[str] = None,
    keyterms: Optional[list] = None,
) -> dict:
    """
    Call Sarvam AI saarika:v2.5 STT with the exact language_code and proper filename/MIME type.
    Logs exact HTTP status and response text to the console.
    """
    mime_type, filename = _detect_audio_mime_and_filename(audio_bytes)

    sarvam_lang = normalize_language_code(language_code, default="kn-IN")
    if sarvam_lang == "auto":
        sarvam_lang = "kn-IN"

    payload = {
        "model": "saarika:v2.5",
        "language_code": sarvam_lang,
    }

    t0 = time.perf_counter()
    logger.info(
        "[Sarvam STT] Calling saarika:v2.5 (audio_bytes=%d, filename=%s, mime=%s, lang=%s)...",
        len(audio_bytes), filename, mime_type, sarvam_lang,
    )
    timeout = httpx.Timeout(12.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(
            SARVAM_STT_URL,
            headers={"api-subscription-key": config.SARVAM_API_KEY},
            files={"file": (filename, audio_bytes, mime_type)},
            data=payload,
        )
        print(f"[Sarvam STT] HTTP {resp.status_code}: {resp.text}", flush=True)
        logger.info("[Sarvam STT] HTTP %s: %s", resp.status_code, resp.text)
        resp.raise_for_status()
        data = resp.json()
        transcript = (data.get("transcript") or data.get("text") or "").strip()
        raw_detected = data.get("language_code")
        if raw_detected and str(raw_detected).lower() not in ("unknown", "auto", ""):
            detected_lang = normalize_language_code(raw_detected, default=sarvam_lang)
        else:
            detected_lang = sarvam_lang

        elapsed = time.perf_counter() - t0
        logger.info(
            "[Sarvam STT] saarika:v2.5 completed in %.2fs: detected_lang=%s, transcript=%s",
            elapsed, detected_lang, transcript[:100],
        )
        return {"transcript": transcript, "language_code": detected_lang}


_TTS_RANGE_CONNECTORS = {
    "kn": r"\1 ರಿಂದ \2",
    "hi": r"\1 से \2",
    "mr": r"\1 से \2",
    "ta": r"\1 முதல் \2 வரை",
    "te": r"\1 నుండి \2",
    "ml": r"\1 മുതൽ \2 വരെ",
    "bn": r"\1 থেকে \2",
    "gu": r"\1 થી \2",
    "pa": r"\1 ਤੋਂ \2",
    "en": r"\1 to \2",
}

_TTS_PER_CONNECTORS = {
    "kn": "ಪ್ರತಿ",
    "hi": "प्रति",
    "mr": "प्रति",
    "ta": "ஒரு",
    "te": "ప్రతి",
    "ml": "ഓരോ",
    "bn": "প্রতি",
    "gu": "પ્રતિ",
    "pa": "ਪ੍ਰਤੀ",
    "en": "per",
}

_TTS_UNIT_MAPS = {
    "kn": {
        "ml": "ಮಿಲಿ", "mg": "ಮಿಲಿಗ್ರಾಂ", "g": "ಗ್ರಾಂ", "gm": "ಗ್ರಾಂ", "gms": "ಗ್ರಾಂ",
        "gram": "ಗ್ರಾಂ", "grams": "ಗ್ರಾಂ", "kg": "ಕೆಜಿ", "kgs": "ಕೆಜಿ",
        "kilogram": "ಕಿಲೋಗ್ರಾಂ", "kilograms": "ಕಿಲೋಗ್ರಾಂ",
        "l": "ಲೀಟರ್", "ltr": "ಲೀಟರ್", "litre": "ಲೀಟರ್", "litres": "ಲೀಟರ್",
        "liter": "ಲೀಟರ್", "liters": "ಲೀಟರ್",
        "acre": "ಎಕರೆ", "acres": "ಎಕರೆ", "ac": "ಎಕರೆ",
        "hectare": "ಹೆಕ್ಟೇರ್", "hectares": "ಹೆಕ್ಟೇರ್", "ha": "ಹೆಕ್ಟೇರ್",
        "barrel": "ಬ್ಯಾರೆಲ್", "barrels": "ಬ್ಯಾರೆಲ್",
        "knapsack": "ನ್ಯಾಪ್‌ಸ್ಯಾಕ್", "knapsacks": "ನ್ಯಾಪ್‌ಸ್ಯಾಕ್",
        "tank": "ಟ್ಯಾಂಕ್", "tanks": "ಟ್ಯಾಂಕ್",
        "quintal": "ಕ್ವಿಂಟಲ್", "quintals": "ಕ್ವಿಂಟಲ್",
        "tonne": "ಟನ್", "tonnes": "ಟನ್", "ton": "ಟನ್", "tons": "ಟನ್",
        "cm": "ಸೆಂಟಿಮೀಟರ್", "mm": "ಮಿಲಿಮೀಟರ್", "ppm": "ಪಿಪಿಎಂ", "ph": "ಪಿಎಚ್",
        "npk": "ಎನ್‌ಪಿಕೆ", "dap": "ಡಿಎಪಿ", "mop": "ಎಂಒಪಿ", "phi": "ಪಿಎಚ್‌ಐ",
        "ppe": "ಪಿಪಿಇ", "apmc": "ಎಪಿಎಂಸಿ", "msp": "ಎಂಎಸ್‌ಪಿ", "kcc": "ಕೆಸಿಸಿ", "rtc": "ಆರ್‌ಟಿಸಿ",
        "per": "ಪ್ರತಿ", "to": "ರಿಂದ", "or": "ಅಥವಾ",
        "days": "ದಿನಗಳು", "day": "ದಿನ", "hours": "ಗಂಟೆಗಳು", "hour": "ಗಂಟೆ", "hrs": "ಗಂಟೆ", "hr": "ಗಂಟೆ",
        "rs": "ರೂಪಾಯಿ", "inr": "ರೂಪಾಯಿ",
    },
    "hi": {
        "ml": "मिली", "mg": "मिलीग्राम", "g": "ग्राम", "gm": "ग्राम", "gms": "ग्राम",
        "gram": "ग्राम", "grams": "ग्राम", "kg": "किलो", "kgs": "किलो",
        "kilogram": "किलोग्राम", "kilograms": "किलोग्राम",
        "l": "लीटर", "ltr": "लीटर", "litre": "लीटर", "litres": "लीटर",
        "liter": "लीटर", "liters": "लीटर",
        "acre": "एकड़", "acres": "एकड़", "ac": "एकड़",
        "hectare": "हेक्टेयर", "hectares": "हेक्टेयर", "ha": "हेक्टेयर",
        "barrel": "बैरल", "barrels": "बैरल",
        "knapsack": "नैपसैक", "knapsacks": "नैपसैक",
        "tank": "टैंक", "tanks": "टैंक",
        "quintal": "क्विंटल", "quintals": "क्विंटल",
        "tonne": "टन", "tonnes": "टन", "ton": "टन", "tons": "टन",
        "cm": "सेंटीमीटर", "mm": "मिलीमीटर", "ppm": "पीपीएम", "ph": "पीएच",
        "npk": "एनपीके", "dap": "डीएपी", "mop": "एमओपी", "phi": "पीएचआई",
        "ppe": "पीपीई", "apmc": "एपीएमसी", "msp": "एमएसपी", "kcc": "केसीसी", "rtc": "आरटीसी",
        "per": "प्रति", "to": "से", "or": "या",
        "days": "दिन", "day": "दिन", "hours": "घंटे", "hour": "घंटा", "hrs": "घंटे", "hr": "घंटा",
        "rs": "रुपये", "inr": "रुपये",
    },
    "mr": {
        "ml": "मिली", "mg": "मिलीग्रॅम", "g": "ग्रॅम", "gm": "ग्रॅम", "gms": "ग्रॅम",
        "gram": "ग्रॅम", "grams": "ग्रॅम", "kg": "किलो", "kgs": "किलो",
        "kilogram": "किलोग्रॅम", "kilograms": "किलोग्रॅम",
        "l": "लिटर", "ltr": "लिटर", "litre": "लिटर", "litres": "लिटर",
        "liter": "लिटर", "liters": "लिटर",
        "acre": "एकर", "acres": "एकर", "ac": "एकर",
        "hectare": "हेक्टर", "hectares": "हेक्टर", "ha": "हेक्टर",
        "barrel": "बॅरेल", "barrels": "बॅरेल",
        "knapsack": "नॅपसॅक", "knapsacks": "नॅपसॅक",
        "tank": "टाकी", "tanks": "टाकी",
        "quintal": "क्विंटल", "quintals": "क्विंटल",
        "tonne": "टन", "tonnes": "टन", "ton": "टन", "tons": "टन",
        "cm": "सेंटीमीटर", "mm": "मिलीमीटर", "ppm": "पीपीएम", "ph": "पीएच",
        "npk": "एनपीके", "dap": "डीएपी", "mop": "एमओपी", "phi": "पीएचआय",
        "ppe": "पीपीई", "apmc": "एपीएमसी", "msp": "एमएसपी", "kcc": "केसीसी", "rtc": "आरटीसी",
        "per": "प्रति", "to": "से", "or": "किंवा",
        "days": "दिवस", "day": "दिवस", "hours": "तास", "hour": "तास", "hrs": "तास", "hr": "तास",
        "rs": "रुपये", "inr": "रुपये",
    },
    "ta": {
        "ml": "மில்லி", "mg": "மில்லிகிராம்", "g": "கிராம்", "gm": "கிராம்", "gms": "கிராம்",
        "gram": "கிராம்", "grams": "கிராம்", "kg": "கிலோ", "kgs": "கிலோ",
        "kilogram": "கிலோகிராம்", "kilograms": "கிலோகிராம்",
        "l": "லிட்டர்", "ltr": "லிட்டர்", "litre": "லிட்டர்", "litres": "லிட்டர்",
        "liter": "லிட்டர்", "liters": "லிட்டர்",
        "acre": "ஏக்கர்", "acres": "ஏக்கர்", "ac": "ஏக்கர்",
        "hectare": "ஹெக்டேர்", "hectares": "ஹெக்டேர்", "ha": "ஹெக்டேர்",
        "barrel": "பேரல்", "barrels": "பேரல்",
        "knapsack": "நேப்சாக்", "knapsacks": "நேப்சாக்",
        "tank": "டேங்க்", "tanks": "டேங்க்",
        "quintal": "குவிண்டால்", "quintals": "குவிண்டால்",
        "tonne": "டன்", "tonnes": "டன்", "ton": "டன்", "tons": "டன்",
        "cm": "சென்டிமீட்டர்", "mm": "மில்லிமீட்டர்", "ppm": "பிபிஎம்", "ph": "பிஎச்",
        "npk": "என்பிகே", "dap": "டிஏபி", "mop": "எம்ஓபி", "phi": "பிஎச்ஐ",
        "ppe": "பிபிஇ", "apmc": "ஏபிஎம்சி", "msp": "எம்எஸ்பி", "kcc": "கேசிசி", "rtc": "ஆர்டிசி",
        "per": "ஒரு", "to": "முதல்", "or": "அல்லது",
        "days": "நாட்கள்", "day": "நாள்", "hours": "மணி", "hour": "மணி", "hrs": "மணி", "hr": "மணி",
        "rs": "ரூபாய்", "inr": "ரூபாய்",
    },
    "te": {
        "ml": "మిల్లీ", "mg": "మిల్లీగ్రామ్", "g": "గ్రాము", "gm": "గ్రాము", "gms": "గ్రాము",
        "gram": "గ్రాము", "grams": "గ్రాములు", "kg": "కిలో", "kgs": "కిలోలు",
        "kilogram": "కిలోగ్రాము", "kilograms": "కిలోగ్రాములు",
        "l": "లీటర్", "ltr": "లీటర్", "litre": "లీటర్", "litres": "లీటర్లు",
        "liter": "లీటర్", "liters": "లీటర్లు",
        "acre": "ఎకరం", "acres": "ఎకరాలు", "ac": "ఎకరం",
        "hectare": "హెక్టారు", "hectares": "హెక్టార్లు", "ha": "హెక్టారు",
        "barrel": "బ్యారెల్", "barrels": "బ్యారెల్",
        "knapsack": "న్యాప్‌శాక్", "knapsacks": "న్యాప్‌శాక్",
        "tank": "ట్యాంక్", "tanks": "ట్యాంక్",
        "quintal": "క్వింటాల్", "quintals": "క్వింటాళ్లు",
        "tonne": "టన్ను", "tonnes": "టన్నులు", "ton": "టన్ను", "tons": "టన్నులు",
        "cm": "సెంటీమీటర్", "mm": "మిల్లీమీటర్", "ppm": "పీపీఎం", "ph": "పీహెచ్",
        "npk": "ఎన్‌పికె", "dap": "డీఏపీ", "mop": "ఎంఓపీ", "phi": "పీహెచ్‌ఐ",
        "ppe": "పీపీఈ", "apmc": "ఏపీఎంసీ", "msp": "ఎంఎస్‌పీ", "kcc": "కేసీసీ", "rtc": "ఆర్‌టీసీ",
        "per": "ప్రతి", "to": "నుండి", "or": "లేదా",
        "days": "రోజులు", "day": "రోజు", "hours": "గంటలు", "hour": "గంట", "hrs": "గంటలు", "hr": "గంట",
        "rs": "రూపాయలు", "inr": "రూపాయలు",
    },
    "ml": {
        "ml": "മില്ലി", "g": "ഗ്രാം", "kg": "കിലോ", "l": "ലിറ്റർ", "litre": "ലിറ്റർ",
        "acre": "ഏക്കർ", "barrel": "ബാരൽ", "knapsack": "നാപ്‌സാക്ക്", "per": "ഓരോ",
    },
    "bn": {
        "ml": "মিলি", "g": "গ্রাম", "kg": "কেজি", "l": "লিটার", "litre": "লিটার",
        "acre": "একর", "barrel": "ব্যারেল", "knapsack": "ন্যাপস্যাক", "per": "প্রতি",
    },
    "gu": {
        "ml": "મિલી", "g": "ગ્રામ", "kg": "કિલો", "l": "લિટર", "litre": "લિટર",
        "acre": "એકર", "barrel": "બેરલ", "knapsack": "નેપસેક", "per": "પ્રતિ",
    },
    "pa": {
        "ml": "ਮਿਲੀ", "g": "ਗ੍ਰਾਮ", "kg": "ਕਿਲੋ", "l": "ਲੀਟਰ", "litre": "ਲੀਟਰ",
        "acre": "ਏਕੜ", "barrel": "ਬੈਰਲ", "knapsack": "ਨੈਪਸੈਕ", "per": "ਪ੍ਰਤੀ",
    },
}

_TTS_CELSIUS_LABELS = {
    "kn": " ಡಿಗ್ರಿ ಸೆಲ್ಸಿಯಸ್",
    "hi": " डिग्री सेल्सियस",
    "mr": " अंश सेल्सिअस",
    "ta": " டிகிரி செல்சியஸ்",
    "te": " డిగ్రీల సెల్సియస్",
    "ml": " ഡിഗ്രി സെൽഷ്യസ്",
    "bn": " ডিগ্রি সেলসিয়াস",
    "gu": " ડિગ્રી સેલ્સિયસ",
    "pa": " ਡਿਗਰੀ ਸੈਲਸੀਅਸ",
    "en": " degrees Celsius",
}

_ATTACHED_UNIT_PATTERN = re.compile(
    r"(?<![A-Za-z])(\d+(?:\.\d+)?)\s*(ml|mg|kg|kgs|kilogram|kilograms|gm|gms|gram|grams|g|l|ltr|litre|litres|liter|liters|cm|mm|ppm|ha|ac|acre|acres)\b",
    flags=re.IGNORECASE,
)


_SENTENCE_END_PUNCT_RE = re.compile(r"[.!?।]$")
_EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\U00002700-\U000027BF\U00002600-\U000026FF\U0000FE00-\U0000FE0F\u200d]+"
)


def _strip_markdown_and_emojis(text: str) -> str:
    """Strip Markdown formatting and emojis while preserving headings as spoken sentences."""
    if not text:
        return ""

    spoken_lines: list[str] = []
    for raw_line in re.split(r"\r?\n", text):
        line = raw_line.strip()
        if not line:
            continue
        if re.fullmatch(r"[-*_]{3,}", line):
            continue

        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
        line = re.sub(r"`+", "", line)
        line = re.sub(r"^\s*(?:>\s*)+", "", line)
        line = re.sub(r"^\s*#{1,6}\s*", "", line)
        line = re.sub(r"\s*#+\s*$", "", line)
        line = re.sub(r"#+", "", line)
        line = re.sub(r"^\s*[-*•+]\s+", "", line)
        line = re.sub(r"\*{1,3}|_{1,3}|~~", "", line)
        line = _EMOJI_RE.sub("", line)
        line = re.sub(r"\s+", " ", line).strip()
        if not line:
            continue

        if line.endswith((":", ";")):
            line = re.sub(r"[:;]+$", "", line).strip()
            if not line:
                continue

        if not _SENTENCE_END_PUNCT_RE.search(line):
            line = f"{line}."

        spoken_lines.append(line)

    cleaned = " ".join(spoken_lines)
    cleaned = re.sub(r"\.\s*\.", ".", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _truncate_speech_text(cleaned: str, max_len: int = 2200) -> str:
    """Truncate sanitized speech text safely at a sentence or word boundary."""
    if len(cleaned) <= max_len:
        return cleaned
    candidate = cleaned[:max_len]
    last_boundary = max(
        candidate.rfind("."),
        candidate.rfind("!"),
        candidate.rfind("?"),
        candidate.rfind("।"),
    )
    if last_boundary > 0:
        return candidate[: last_boundary + 1].strip()
    if " " in candidate:
        return candidate.rsplit(" ", 1)[0].strip()
    return candidate


def clean_text_for_speech(text: str) -> str:
    """Strip Markdown symbols, URLs, emojis, and extra whitespace; truncate at sentence boundary <= 2200 chars."""
    return tts_normalizer.clean_text_for_speech(text)


def prepare_text_for_tts(text: str, language_code: str = "kn-IN") -> str:
    """
    Sanitize text immediately before Sarvam AI or edge-tts synthesis so regional voices
    never skip inline English words or misread hyphenated numeric/percent ranges.
    """
    norm = normalize_language_code(language_code, default="kn-IN")
    if norm == "auto":
        norm = detect_language_from_text(text or "", default="kn-IN")
    short_lang = (norm or "en-IN").split("-")[0].lower()
    return tts_normalizer.normalize_text_for_tts(
        text, norm, short_lang_override=short_lang
    )


_SARVAM_TTS_COOLDOWN_UNTIL: float = 0.0


def reset_sarvam_tts_cooldown() -> None:
    """Reset the Sarvam TTS 402 cooldown state (used by tests)."""
    global _SARVAM_TTS_COOLDOWN_UNTIL
    _SARVAM_TTS_COOLDOWN_UNTIL = 0.0


def is_sarvam_tts_in_cooldown() -> bool:
    """Return True while Sarvam TTS is temporarily disabled after an HTTP 402 quota error."""
    return time.monotonic() < _SARVAM_TTS_COOLDOWN_UNTIL


def is_sarvam_tts_enabled() -> bool:
    """Return True only when Sarvam TTS is configured, enabled by flag, and not in 402 cooldown."""
    return bool(config.has_sarvam_tts() and not is_sarvam_tts_in_cooldown())


def _is_sarvam_quota_error(exc: Exception) -> bool:
    """Detect HTTP 402 / insufficient_quota_error responses from Sarvam TTS."""
    resp = getattr(exc, "response", None)
    if getattr(resp, "status_code", None) == 402:
        return True
    msg = str(exc).upper()
    return any(
        token in msg
        for token in ("402", "INSUFFICIENT_QUOTA", "NO CREDITS AVAILABLE", "PAYMENT REQUIRED")
    )


def activate_sarvam_tts_cooldown(
    reason: str = "",
    cooldown_seconds: Optional[int] = None,
) -> float:
    """Disable Sarvam TTS for a cooldown window after an HTTP 402 quota exhaustion error."""
    global _SARVAM_TTS_COOLDOWN_UNTIL
    duration = max(
        1,
        int(
            cooldown_seconds
            if cooldown_seconds is not None
            else getattr(config, "SARVAM_TTS_COOLDOWN_SECONDS", 3600)
        ),
    )
    was_active = is_sarvam_tts_in_cooldown()
    _SARVAM_TTS_COOLDOWN_UNTIL = time.monotonic() + duration
    if not was_active:
        logger.warning(
            "[Sarvam TTS] Quota exhausted (%s); disabling Sarvam TTS for %ds and routing straight to edge-tts.",
            reason or "HTTP 402",
            duration,
        )
    return _SARVAM_TTS_COOLDOWN_UNTIL


async def _sarvam_tts(text: str, language_code: str) -> Optional[str]:
    """Call Sarvam bulbul:v3 TTS with speaker 'priya'. Returns base64-encoded WAV audio string."""
    norm = normalize_language_code(language_code, default="kn-IN")
    sarvam_lang = "kn-IN" if norm == "auto" else norm
    clean_speech_text = clean_text_for_speech(text)
    if not clean_speech_text:
        return None
    t0 = time.perf_counter()
    logger.info("[Sarvam TTS] Calling bulbul:v3 (lang=%s, chars=%d)...", sarvam_lang, len(clean_speech_text))
    timeout = httpx.Timeout(10.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(
            SARVAM_TTS_URL,
            headers={
                "api-subscription-key": config.SARVAM_API_KEY,
                "Content-Type": "application/json",
            },
            json={
                "text": clean_speech_text,
                "target_language_code": sarvam_lang,
                "language_code": sarvam_lang,
                "model": "bulbul:v3",
                "speaker": "priya",
                "pace": 1.0,
            },
        )
        if resp.status_code == 402:
            activate_sarvam_tts_cooldown(f"HTTP 402: {resp.text}")
            resp.raise_for_status()
        if resp.status_code >= 400:
            logger.error("[Sarvam TTS] HTTP %s: %s", resp.status_code, resp.text)
            print(f"[Sarvam TTS ERROR] HTTP {resp.status_code}: {resp.text}", flush=True)
        resp.raise_for_status()
        data = resp.json()
        audios = data.get("audios", [])
        if audios:
            elapsed = time.perf_counter() - t0
            logger.info("[Sarvam TTS] bulbul:v3 completed in %.2fs (audio_b64_len=%d)", elapsed, len(audios[0]))
            return audios[0]
    return None


EDGE_TTS_VOICES = {
    code: str(cfg["edge_tts_voice"])
    for code, cfg in language_config.SUPPORTED_LANGUAGES.items()
}

MIN_TTS_AUDIO_BYTES = 2048
TTS_CHUNK_TARGET_CHARS = 250
EDGE_TTS_MAX_RETRIES = 3
_EDGE_TTS_RETRY_DELAYS = (0.25, 0.5, 1.0)
_MAX_TTS_CACHE_ENTRIES = 256
_TTS_AUDIO_CACHE: "OrderedDict[tuple[str, str], tuple[str, str, str]]" = OrderedDict()


def clear_tts_cache() -> None:
    """Clear both the in-memory and persistent R2/disk TTS audio caches (used by tests)."""
    _TTS_AUDIO_CACHE.clear()
    tts_cache.clear_cache()


def _resolve_tts_voice_id(lang: str) -> str:
    """Return the active voice identifier used as part of the persistent TTS cache key."""
    if is_sarvam_tts_enabled():
        return "bulbul:v3:priya"
    return EDGE_TTS_VOICES.get(lang, language_config.get_edge_tts_voice(lang))


def _tts_cache_key(lang: str, normalized_text: str) -> tuple[str, str]:
    text_hash = hashlib.sha256(normalized_text.encode("utf-8")).hexdigest()
    return (lang, text_hash)


def _get_cached_tts_audio(lang: str, normalized_text: str) -> Optional[tuple[str, str, str]]:
    key = _tts_cache_key(lang, normalized_text)
    cached = _TTS_AUDIO_CACHE.get(key)
    if cached is not None:
        _TTS_AUDIO_CACHE.move_to_end(key)
    return cached


def _store_cached_tts_audio(
    lang: str,
    normalized_text: str,
    audio_b64: str,
    audio_mime: str,
    provider: str,
) -> None:
    key = _tts_cache_key(lang, normalized_text)
    _TTS_AUDIO_CACHE[key] = (audio_b64, audio_mime, provider)
    _TTS_AUDIO_CACHE.move_to_end(key)
    while len(_TTS_AUDIO_CACHE) > _MAX_TTS_CACHE_ENTRIES:
        _TTS_AUDIO_CACHE.popitem(last=False)


def _split_text_for_tts_chunks(text: str, max_chars: int = TTS_CHUNK_TARGET_CHARS) -> list[str]:
    """Split text longer than max_chars at sentence/clause boundaries into fast TTS chunks."""
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    raw_sentences = [s.strip() for s in re.split(r"(?<=[.!?।])\s+|\n+", cleaned) if s.strip()]
    atomic_parts: list[str] = []
    for sent in raw_sentences:
        if len(sent) <= max_chars:
            atomic_parts.append(sent)
            continue
        clauses = [c.strip() for c in re.split(r"(?<=[,;:])\s+", sent) if c.strip()]
        for clause in clauses:
            if len(clause) <= max_chars:
                atomic_parts.append(clause)
            else:
                words = clause.split(" ")
                buf = ""
                for w in words:
                    if not buf:
                        buf = w
                    elif len(buf) + 1 + len(w) <= max_chars:
                        buf = f"{buf} {w}"
                    else:
                        atomic_parts.append(buf)
                        buf = w
                if buf:
                    atomic_parts.append(buf)

    chunks: list[str] = []
    current = ""
    for idx, part in enumerate(atomic_parts):
        if not current:
            current = part
        elif (
            len(part) < 60
            and idx + 1 < len(atomic_parts)
            and len(current) >= int(max_chars * 0.65)
            and len(part) + 1 + len(atomic_parts[idx + 1]) <= max_chars + 60
        ):
            chunks.append(current)
            current = part
        elif len(current) + 1 + len(part) <= max_chars:
            current = f"{current} {part}"
        else:
            chunks.append(current)
            current = part
    if current:
        chunks.append(current)

    max_merged_chars = max_chars + 60
    i = 0
    while i < len(chunks) and len(chunks) > 1:
        if len(chunks[i]) < 60:
            if i + 1 < len(chunks) and len(chunks[i]) + 1 + len(chunks[i + 1]) <= max_merged_chars:
                chunks[i + 1] = f"{chunks[i]} {chunks[i + 1]}"
                chunks.pop(i)
                continue
            if i > 0 and len(chunks[i - 1]) + 1 + len(chunks[i]) <= max_merged_chars:
                chunks[i - 1] = f"{chunks[i - 1]} {chunks[i]}"
                chunks.pop(i)
                i -= 1
                continue
        i += 1

    return chunks


def _strip_id3v2_header(mp3_bytes: bytes) -> bytes:
    """Strip leading ID3v2 metadata tag before concatenating subsequent MP3 chunks."""
    if len(mp3_bytes) >= 10 and mp3_bytes[:3] == b"ID3":
        flags = mp3_bytes[5]
        size = (
            ((mp3_bytes[6] & 0x7F) << 21)
            | ((mp3_bytes[7] & 0x7F) << 14)
            | ((mp3_bytes[8] & 0x7F) << 7)
            | (mp3_bytes[9] & 0x7F)
        )
        footer = 10 if (flags & 0x10) else 0
        offset = 10 + size + footer
        if offset < len(mp3_bytes):
            return mp3_bytes[offset:]
    return mp3_bytes


async def _synthesize_edge_tts_chunk_with_retry(
    chunk_text: str,
    voice_name: str,
    min_bytes: int,
) -> bytes:
    """Synthesize a single chunk with up to 3 retries when edge-tts fails or returns truncated audio."""
    last_exc: Optional[Exception] = None
    total_attempts = 1 + EDGE_TTS_MAX_RETRIES
    for attempt in range(total_attempts):
        try:
            communicate = edge_tts.Communicate(chunk_text, voice=voice_name)
            parts: list[bytes] = []
            async for chunk in communicate.stream():
                if chunk.get("type") == "audio" and chunk.get("data"):
                    parts.append(chunk["data"])
            chunk_bytes = b"".join(parts)
            if len(chunk_bytes) < min_bytes:
                raise RuntimeError(
                    f"edge-tts returned truncated audio ({len(chunk_bytes)} bytes < {min_bytes} bytes)"
                )
            return chunk_bytes
        except Exception as exc:
            last_exc = exc
            if attempt < EDGE_TTS_MAX_RETRIES:
                delay = (
                    _EDGE_TTS_RETRY_DELAYS[attempt]
                    if attempt < len(_EDGE_TTS_RETRY_DELAYS)
                    else _EDGE_TTS_RETRY_DELAYS[-1]
                )
                logger.warning(
                    "[edge-tts] Attempt %d/%d failed (%s); retrying in %.2fs...",
                    attempt + 1, total_attempts, exc, delay,
                )
                if delay > 0:
                    await asyncio.sleep(delay)
            else:
                logger.error(
                    "[edge-tts] All %d attempts failed for chunk (%d chars): %s",
                    total_attempts, len(chunk_text), exc,
                )
    raise RuntimeError(f"edge-tts synthesis failed after {total_attempts} attempts: {last_exc}")


async def _edge_tts(text: str, language_code: str) -> Optional[str]:
    """
    Synthesize text to MP3 audio using free edge-tts with:
    - In-memory caching by (language, normalized_text_hash)
    - Concurrent sentence/paragraph chunking for text > ~250 chars
    - >= 2048-byte validation and up to 3 retries with short backoff
    Returns base64-encoded MP3 string, or raises RuntimeError if valid audio cannot be produced.
    """
    norm = normalize_language_code(language_code, default="kn-IN")
    lang = "kn-IN" if norm == "auto" else norm
    voice_name = EDGE_TTS_VOICES.get(lang, language_config.get_edge_tts_voice(lang))
    clean_speech_text = prepare_text_for_tts(text, lang)
    if not clean_speech_text:
        return None

    cached = _get_cached_tts_audio(lang, clean_speech_text)
    if cached and cached[1] == "audio/mpeg":
        logger.info("[edge-tts] Cache hit (lang=%s, chars=%d)", lang, len(clean_speech_text))
        return cached[0]

    t0 = time.perf_counter()
    text_chunks = _split_text_for_tts_chunks(clean_speech_text, max_chars=TTS_CHUNK_TARGET_CHARS)
    logger.info(
        "[edge-tts] Synthesizing (voice=%s, chars=%d, chunks=%d)...",
        voice_name, len(clean_speech_text), len(text_chunks),
    )

    if len(text_chunks) == 1:
        audio_bytes = await _synthesize_edge_tts_chunk_with_retry(
            text_chunks[0], voice_name, min_bytes=MIN_TTS_AUDIO_BYTES
        )
    else:
        sem = asyncio.Semaphore(4)

        async def _run_chunk(chunk_str: str) -> bytes:
            async with sem:
                chunk_min_bytes = 512 if len(chunk_str) >= 40 else 128
                return await _synthesize_edge_tts_chunk_with_retry(
                    chunk_str, voice_name, min_bytes=chunk_min_bytes
                )

        chunk_audios = await asyncio.gather(*(_run_chunk(c) for c in text_chunks))
        merged = [chunk_audios[0]] + [_strip_id3v2_header(b) for b in chunk_audios[1:]]
        audio_bytes = b"".join(merged)
        if len(audio_bytes) < MIN_TTS_AUDIO_BYTES:
            raise RuntimeError(
                f"edge-tts concatenated audio too small ({len(audio_bytes)} bytes < {MIN_TTS_AUDIO_BYTES} bytes)"
            )

    elapsed = time.perf_counter() - t0
    logger.info("[edge-tts] Completed in %.2fs (%d bytes)", elapsed, len(audio_bytes))
    audio_b64 = base64.b64encode(audio_bytes).decode("utf-8")
    _store_cached_tts_audio(lang, clean_speech_text, audio_b64, "audio/mpeg", "edge_tts")
    return audio_b64


async def synthesize_speech(text: str, language_code: str = "kn-IN") -> Optional[str]:
    """Synthesize text to speech using free edge-tts; returns None and logs if failed."""
    try:
        return await _edge_tts(text, language_code)
    except Exception as exc:
        logger.error("[edge-tts] Synthesis failed: %s", exc, exc_info=True)
        print(f"[edge-tts ERROR] {type(exc).__name__}: {exc}", flush=True)
        return None


def _is_valid_b64_audio(audio_b64: Optional[str], min_bytes: int = MIN_TTS_AUDIO_BYTES) -> bool:
    if not audio_b64:
        return False
    try:
        return len(base64.b64decode(audio_b64)) >= min_bytes
    except Exception:
        return False


async def synthesize_tts_audio_with_cache(
    text: str,
    language_code: str = "kn-IN",
) -> tuple[Optional[str], str, str, str, bool, Optional[str]]:
    """
    Synthesize speech via Sarvam bulbul:v3 (WAV) with Edge-TTS (MP3) fallback,
    using the normalized text cache (in-memory + R2 / bounded local LRU disk).
    Returns (audio_b64, audio_mime, provider, speech_text, cache_hit, cache_url).
    """
    norm = normalize_language_code(language_code, default="kn-IN")
    lang = "kn-IN" if norm == "auto" else norm
    speech_text = prepare_text_for_tts(text, lang)
    if not speech_text:
        return None, "audio/mpeg", "skipped", "", False, None

    voice_id = _resolve_tts_voice_id(lang)

    # 1. Persistent R2 / bounded local disk cache
    disk_or_r2 = tts_cache.get_cached_audio(speech_text, lang, voice_id)
    if disk_or_r2 and len(disk_or_r2.get("audio_bytes") or b"") >= MIN_TTS_AUDIO_BYTES:
        b64_data = base64.b64encode(disk_or_r2["audio_bytes"]).decode("utf-8")
        provider = disk_or_r2.get("provider") or "edge_tts"
        audio_mime = disk_or_r2.get("audio_mime") or "audio/mpeg"
        _store_cached_tts_audio(lang, speech_text, b64_data, audio_mime, provider)
        logger.info(
            "[TTS] Persistent cache HIT (backend=%s, lang=%s, voice=%s)",
            disk_or_r2.get("backend"),
            lang,
            voice_id,
        )
        return b64_data, audio_mime, provider, speech_text, True, disk_or_r2.get("url")

    # 2. In-memory cache
    cached = _get_cached_tts_audio(lang, speech_text)
    if cached and _is_valid_b64_audio(cached[0]):
        logger.info("[TTS] Memory cache HIT (lang=%s, provider=%s, chars=%d)", lang, cached[2], len(speech_text))
        return cached[0], cached[1], cached[2], speech_text, True, None

    audio_b64 = None
    out_audio_mime = "audio/mpeg"
    tts_status = "unavailable"

    if is_sarvam_tts_enabled():
        try:
            sarvam_b64 = await asyncio.wait_for(
                _sarvam_tts(speech_text, lang),
                timeout=12.0,
            )
            if _is_valid_b64_audio(sarvam_b64):
                _store_cached_tts_audio(lang, speech_text, sarvam_b64, "audio/wav", "sarvam")
                stored = tts_cache.store_cached_audio(
                    speech_text,
                    lang,
                    voice_id,
                    base64.b64decode(sarvam_b64),
                    audio_mime="audio/wav",
                    provider="sarvam",
                )
                return sarvam_b64, "audio/wav", "sarvam", speech_text, False, stored.get("url")
        except Exception as exc:
            if _is_sarvam_quota_error(exc):
                activate_sarvam_tts_cooldown(str(exc))
            else:
                logger.warning("[TTS] Sarvam TTS failed, falling back to edge-tts: %s", exc)

    try:
        audio_b64 = await asyncio.wait_for(
            _edge_tts(speech_text, lang),
            timeout=25.0,
        )
        if _is_valid_b64_audio(audio_b64):
            _store_cached_tts_audio(lang, speech_text, audio_b64, "audio/mpeg", "edge_tts")
            edge_voice = EDGE_TTS_VOICES.get(lang, language_config.get_edge_tts_voice(lang))
            stored = tts_cache.store_cached_audio(
                speech_text,
                lang,
                edge_voice,
                base64.b64decode(audio_b64),
                audio_mime="audio/mpeg",
                provider="edge_tts",
            )
            return audio_b64, "audio/mpeg", "edge_tts", speech_text, False, stored.get("url")
        tts_status = "error"
    except Exception as exc:
        logger.error("[TTS] edge-tts failed: %s", exc, exc_info=True)
        tts_status = "error"

    return None, out_audio_mime, tts_status, speech_text, False, None


async def synthesize_tts_audio(text: str, language_code: str = "kn-IN") -> tuple[Optional[str], str, str, str]:
    """Synthesize speech via Sarvam bulbul:v3 (WAV) with Edge-TTS (MP3) fallback and cache."""
    audio_b64, audio_mime, provider, speech_text, _hit, _url = await synthesize_tts_audio_with_cache(
        text, language_code
    )
    return audio_b64, audio_mime, provider, speech_text


# ─────────────────────────── ENDPOINTS ───────────────────────────────────────

class TtsRequest(BaseModel):
    text: str
    language: str = "kn-IN"


class TextQueryRequest(BaseModel):
    text: Optional[str] = None
    query: Optional[str] = None
    language: str = "kn-IN"
    keyterms: Optional[list] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    location_name: Optional[str] = None
    user_id: Optional[str] = None
    source: Optional[str] = None
    crop_name: Optional[str] = None
    crop_category: Optional[str] = None
    soil_type: Optional[str] = None
    water_requirement: Optional[str] = None
    current_crops: Optional[List[str]] = None
    district: Optional[str] = None
    is_followup: Optional[bool] = False


@router.get("/languages")
def get_supported_languages():
    return [
        {"code": k, "name": v["gemini_name"], "sarvam_code": v["sarvam_code"]}
        for k, v in LANGUAGE_MAP.items()
    ]


def _is_quota_error(exc: Exception) -> bool:
    msg = str(exc).upper()
    return any(
        code in msg
        for code in ("429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE", "504", "DEADLINE_EXCEEDED")
    )


def _build_quota_fallback_reply(
    language_code: str,
    transcript: str = "",
    location_name: str = "",
    weather_summary: str = "",
) -> str:
    """Build a helpful local fallback reply when all Gemini models hit 429 RESOURCE_EXHAUSTED."""
    loc_line = f" ({location_name})" if location_name and location_name != "Not specified" else ""
    weather_line = f"\n🌦️ {weather_summary}" if weather_summary and "Location:" not in weather_summary else ""
    templates = {
        "kn-IN": (
            f"🙏 ಕ್ಷಮಿಸಿ, ಇಂದಿನ AI ಸೇವೆಯ ದೈನಂದಿನ ಮಿತಿ (Daily Quota) ತಾತ್ಕಾಲಿಕವಾಗಿ ಪೂರ್ಣಗೊಂಡಿದೆ{loc_line}."
            f"{weather_line}\nದಯವಿಟ್ಟು ಸ್ವಲ್ಪ ಸಮಯದ ನಂತರ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ ಅಥವಾ ಕೃಷಿ ಸಹಾಯವಾಣಿ 155261 ಅನ್ನು ಸಂಪರ್ಕಿಸಿ."
        ),
        "hi-IN": (
            f"🙏 क्षमा करें, आज की AI सेवा की दैनिक सीमा (Daily Quota) अस्थायी रूप से पूरी हो गई है{loc_line}।"
            f"{weather_line}\nकृपया थोड़ी देर बाद पुनः प्रयास करें या किसान हेल्पलाइन 155261 पर संपर्क करें।"
        ),
        "te-IN": (
            f"🙏 క్షమించండి, ఈ రోజు AI సేవ యొక్క రోజువారీ పరిమితి (Daily Quota) తాత్కాలికంగా పూర్తయింది{loc_line}."
            f"{weather_line}\nదయచేసి కాసేపటి తర్వాత మళ్లీ ప్రయత్నించండి లేదా రైతు హెల్ప్‌లైన్ 155261 కు కాల్ చేయండి."
        ),
        "ta-IN": (
            f"🙏 மன்னிக்கவும், இன்றைய AI சேவையின் தினசரி வரம்பு (Daily Quota) தற்காலிகமாக நிறைவடைந்துள்ளது{loc_line}."
            f"{weather_line}\nதயவுசெய்து சிறிது நேரம் கழித்து மீண்டும் முயற்சிக்கவும் அல்லது உழவர் உதவி எண் 155261 ஐ அழைக்கவும்."
        ),
        "mr-IN": (
            f"🙏 क्षमस्व, आजची AI सेवेची दैनिक मर्यादा (Daily Quota) तात्पुरती पूर्ण झाली आहे{loc_line}."
            f"{weather_line}\nकृपया थोड्या वेळाने पुन्हा प्रयत्न करा किंवा किसान हेल्पलाइन 155261 वर संपर्क साधा."
        ),
        "en-IN": (
            f"🙏 Sorry, the daily AI advisory quota is temporarily exhausted{loc_line}."
            f"{weather_line}\nPlease try again shortly or call the Kisan Helpline at 155261."
        ),
    }
    base = templates.get(language_code, templates["en-IN"])
    if transcript:
        return f"📝 \"{transcript}\"\n\n{base}"
    return base


def _format_inr_amount(val: Optional[float]) -> str:
    if val is None:
        return ""
    fval = float(val)
    if fval.is_integer():
        return f"₹{int(round(fval)):,}"
    return f"₹{round(fval, 2):,.2f}"


def _build_success_rate_fallback_reply(cards: list, language_code: str = "en-IN") -> str:
    """Build a concise grounded reply from shop inventory & Success Rate DB cards when Gemini is unavailable."""
    if not cards:
        return "No matching product or service provider records were found."
    top = cards[0]
    if top.get("selling_price_inr") is not None:
        top_price = _format_inr_amount(top["selling_price_inr"])
        stock_num = int(top.get("available_stock") or 0)
        is_oos = bool(top.get("is_out_of_stock") or stock_num <= 0)
        unit_label = top.get("unit") or "unit"
        stock_text = "Out of Stock" if is_oos else f"{stock_num} {unit_label}{'' if stock_num == 1 else 's'} in stock"
        shop_label = top.get("shop_name") or top.get("name")
        loc_label = top.get("district") or "Karnataka"
        phone_label = top.get("phone_number") or top.get("contact_phone") or ""
        phone_part = f", Call {phone_label}" if phone_label else ""

        lines = [
            f"{top['name']} is available at {shop_label} ({loc_label}) for {top_price} ({stock_text}{phone_part})."
        ]
        if top.get("total_reviews", 0) > 0:
            lines.append(
                f"Verified success rate: {top['success_rate_pct']}% across {top['total_reviews']} reviews."
            )

        priced_cards = [c for c in cards if c.get("selling_price_inr") is not None]
        if len(priced_cards) > 1:
            prices = [float(c["selling_price_inr"]) for c in priced_cards]
            min_p = _format_inr_amount(min(prices))
            max_p = _format_inr_amount(max(prices))
            if min_p != max_p:
                lines.append(f"Live shop price range: {min_p} – {max_p}.")
            others = []
            for c in priced_cards[1:3]:
                c_stock = int(c.get("available_stock") or 0)
                c_oos = bool(c.get("is_out_of_stock") or c_stock <= 0)
                c_unit = c.get("unit") or "unit"
                c_stock_str = "Out of Stock" if c_oos else f"{c_stock} {c_unit}{'' if c_stock == 1 else 's'} in stock"
                others.append(
                    f"{c.get('shop_name') or c['name']} ({c.get('district') or 'Karnataka'}): "
                    f"{_format_inr_amount(c['selling_price_inr'])} ({c_stock_str})"
                )
            lines.append(f"Other options: {'; '.join(others)}.")
        return " ".join(lines)

    tags_str = ", ".join(top.get("top_tags") or []) or "Field-verified"
    comment = top.get("recent_comment") or ""
    lines = [
        f"{top['name']} ({top.get('district') or 'India'}) has a {top['success_rate_pct']}% verified success rate "
        f"based on {top['total_reviews']} reviews ({top['farmer_verified_count']} farmer reviews, "
        f"{top['complaint_count']} complaints). Top feedback: {tags_str}."
    ]
    if comment:
        lines.append(f"Farmer note: \"{comment}\"")
    if len(cards) > 1:
        others = "; ".join(f"{c['name']}: {c['success_rate_pct']}%" for c in cards[1:3])
        lines.append(f"Other top matches: {others}.")
    return " ".join(lines)


async def process_voice_or_text(
    query_text: Optional[str] = None,
    audio_bytes: Optional[bytes] = None,
    browser_transcript: Optional[str] = None,
    language: str = "kn-IN",
    keyterms: Optional[list] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    location_name: Optional[str] = None,
    user_id: Optional[str] = None,
    skip_tts: bool = False,
    scan_context: Optional[str] = None,
    session_district: Optional[str] = None,
    source: Optional[str] = None,
    crop_name: Optional[str] = None,
    crop_category: Optional[str] = None,
    soil_type: Optional[str] = None,
    water_requirement: Optional[str] = None,
    current_crops: Optional[List[str]] = None,
    district: Optional[str] = None,
    is_followup: bool = False,
) -> dict:
    active_keyterms = keyterms or AGRICULTURAL_KEYTERMS
    transcript = (query_text or "").strip()
    clean_browser_transcript = (browser_transcript or "").strip()
    stt_status = "skipped" if transcript else "pending"
    current_lang = normalize_language_code(language, default="kn-IN")
    use_gemini_audio_fallback = False
    audio_mime = "audio/webm"
    t_start = time.perf_counter()

    # Step 1: STT (browser_transcript -> Sarvam saarika:v2.5 -> direct Gemini Native Audio)
    if audio_bytes is not None:
        audio_mime, _ = _detect_audio_mime_and_filename(audio_bytes)
        if len(audio_bytes) < 1500 and _is_garbled_transcript(clean_browser_transcript):
            raise ValueError("Audio recording is empty or too short. Please speak closer to the mic.")

        # Use browser_transcript when provided
        if not _is_garbled_transcript(clean_browser_transcript):
            transcript = clean_browser_transcript
            stt_status = "browser_transcript"
            logger.info("[Voice Pipeline] Using browser_transcript: %s", transcript[:100])

        # Try Sarvam STT when browser_transcript is absent
        if not transcript and len(audio_bytes) >= 1500 and config.has_sarvam():
            try:
                sarvam_res = await _sarvam_stt(audio_bytes, current_lang, active_keyterms)
                if not _is_garbled_transcript(sarvam_res.get("transcript")):
                    transcript = sarvam_res["transcript"]
                    current_lang = sarvam_res.get("language_code") or current_lang
                    stt_status = "sarvam_stt"
            except Exception as exc:
                logger.warning("[Voice Pipeline] Sarvam STT failed, falling back to Gemini audio: %s", exc)

        # Fallback: Pass raw audio_bytes directly to Gemini Native Audio
        if not transcript:
            if len(audio_bytes) >= 1500:
                use_gemini_audio_fallback = True
                stt_status = "gemini_audio"
                logger.info("[Voice Pipeline] Falling back to direct Gemini audio transcription+answer.")
            else:
                no_speech_lang = "kn-IN" if current_lang in ("auto", "unknown", "") else current_lang
                no_speech_msg = NO_SPEECH_MESSAGES.get(no_speech_lang, NO_SPEECH_MESSAGES["en-IN"])
                return {
                    "transcript": "",
                    "response": no_speech_msg,
                    "audio_base64": None,
                    "language": no_speech_lang,
                    "keyterms": active_keyterms,
                    "location": {"latitude": lat, "longitude": lon, "location_name": location_name or "Not specified"},
                    "status": "no_speech",
                    "success_rate_cards": [],
                    "pipeline": {"stt": "no_speech", "llm": "skipped", "tts": "skipped"},
                }

    if not transcript and not use_gemini_audio_fallback:
        raise ValueError("Empty query: please provide text or audio.")

    if current_lang in ("auto", "unknown", "") or not current_lang:
        current_lang = detect_language_from_text(transcript, default="kn-IN")
    else:
        current_lang = normalize_language_code(current_lang, default="kn-IN")

    # Step 2: Location + Brief Weather Context + Success Rate Lookup Detection
    resolved = location_service.resolve_coordinates(
        lat=lat, lon=lon, location_name=location_name, user_id=user_id
    )
    if resolved["latitude"] is not None and resolved["longitude"] is not None:
        weather_info = await location_service.fetch_live_weather_async(
            resolved["latitude"], resolved["longitude"], resolved["location_name"]
        )
        weather_summary = weather_info["summary_text"]
    else:
        weather_summary = f"Location: {resolved['location_name']}."

    detected_sr = _detect_success_rate_query(transcript, resolved["location_name"])
    prefetched_cards = detected_sr["cards"] if detected_sr else []
    success_rate_cards = list(prefetched_cards)

    effective_crop: Optional[str] = None
    effective_category: Optional[str] = crop_category
    if crop_name or source == "crop_profit_engine":
        effective_crop, effective_category = diversification_service.detect_crop_from_query(
            transcript,
            fallback_crop=crop_name,
            fallback_category=crop_category,
        )

    effective_district = district or session_district or resolved["location_name"]
    diversification_ctx_parts = []
    if effective_crop:
        diversification_ctx_parts.append(f"Target crop={effective_crop}")
    if effective_category:
        diversification_ctx_parts.append(f"Category={effective_category}")
    if soil_type:
        diversification_ctx_parts.append(f"Soil={soil_type}")
    if water_requirement:
        diversification_ctx_parts.append(f"Water requirement={water_requirement}")
    if current_crops:
        diversification_ctx_parts.append(f"Current crops={', '.join(current_crops)}")
    diversification_context_str = "; ".join(diversification_ctx_parts) if diversification_ctx_parts else None

    # Step 3: Live Gemini Reasoning (with grounded fallback for success-rate queries if quota hits)
    if not config.has_gemini():
        if prefetched_cards:
            response_text = _build_success_rate_fallback_reply(prefetched_cards, current_lang)
            llm_status = "db_grounded"
        else:
            err_msg = "GEMINI_API_KEY is not configured; live advisory unavailable."
            logger.error("[Voice Pipeline] %s", err_msg)
            print(f"[Voice Pipeline ERROR] {err_msg}", flush=True)
            raise RuntimeError(err_msg)
    else:
        try:
            response_text, tool_cards = await asyncio.wait_for(
                asyncio.to_thread(
                    _call_gemini_with_tools,
                    transcript if not use_gemini_audio_fallback else None,
                    current_lang,
                    resolved["latitude"],
                    resolved["longitude"],
                    resolved["location_name"],
                    user_id,
                    weather_summary,
                    audio_bytes if use_gemini_audio_fallback else None,
                    audio_mime,
                    prefetched_cards,
                    scan_context,
                    session_district,
                    diversification_context_str,
                ),
                timeout=95.0,
            )
            if tool_cards:
                success_rate_cards = tool_cards
            llm_status = "live"
        except Exception as exc:
            logger.error("[Voice Pipeline] Live Gemini reasoning failed: %s", exc, exc_info=True)
            print(f"[Voice Pipeline GEMINI ERROR] {type(exc).__name__}: {exc}", flush=True)
            if prefetched_cards:
                response_text = _build_success_rate_fallback_reply(prefetched_cards, current_lang)
                llm_status = "db_grounded"
            elif _is_quota_error(exc):
                response_text = _build_quota_fallback_reply(
                    current_lang,
                    transcript=transcript,
                    location_name=resolved["location_name"],
                    weather_summary=weather_summary,
                )
                llm_status = "quota_fallback"
            else:
                raise RuntimeError(f"Live Gemini advisory failed: {exc}") from exc

    if "__NO_SPEECH__" in response_text:
        response_text = NO_SPEECH_MESSAGES.get(current_lang, NO_SPEECH_MESSAGES["en-IN"])
        llm_status = "no_speech"

    # Step 4: Sarvam bulbul:v3 TTS (WAV) with free edge-tts (MP3) fallback
    speech_text = prepare_text_for_tts(response_text, current_lang)
    audio_b64 = None
    out_audio_mime = "audio/mpeg"
    tts_status = "skipped"
    if not skip_tts:
        audio_b64, out_audio_mime, raw_tts_status, speech_text = await synthesize_tts_audio(
            response_text, current_lang
        )
        tts_status = "live" if raw_tts_status == "edge_tts" else raw_tts_status

    matched_agronomist = None
    if effective_crop:
        div_db = _get_db_session()
        try:
            matched_agronomist = diversification_service.match_crop_agronomist(
                db=div_db,
                crop_name=effective_crop,
                crop_category=effective_category,
                district=effective_district,
            )
            diversification_service.log_diversification_signal(
                db=div_db,
                district=effective_district,
                soil_type=soil_type,
                current_crops=current_crops,
                target_crop=effective_crop,
                crop_category=effective_category,
                water_requirement=water_requirement,
                event_type="followup_question" if is_followup else "voice_advisor_click",
                agronomist_id=matched_agronomist["id"] if matched_agronomist else None,
                user_id=user_id,
            )
        except Exception as exc:
            logger.warning("[Voice Diversification] Failed matching/logging diversification signal: %s", exc)
        finally:
            div_db.close()

    elapsed_total = time.perf_counter() - t_start
    logger.info(
        "[Voice Pipeline] Finished in %.2fs: stt=%s, llm=%s, tts=%s, lang=%s, loc=%s, sr_cards=%d",
        elapsed_total, stt_status, llm_status, tts_status, current_lang, resolved["location_name"], len(success_rate_cards),
    )

    return {
        "transcript": transcript,
        "response": response_text,
        "reply_text": response_text,
        "speech_text": speech_text,
        "audio_base64": audio_b64,
        "audio_mime": out_audio_mime,
        "language": current_lang,
        "keyterms": active_keyterms,
        "location": {
            "latitude": resolved["latitude"],
            "longitude": resolved["longitude"],
            "location_name": resolved["location_name"],
        },
        "status": "live",
        "success_rate_cards": success_rate_cards,
        "matched_agronomist": matched_agronomist,
        "crop_context": (
            {
                "source": source,
                "crop_name": effective_crop,
                "crop_category": effective_category,
                "soil_type": soil_type,
                "water_requirement": water_requirement,
                "current_crops": current_crops or [],
                "district": diversification_service.normalize_district_name(effective_district),
            }
            if effective_crop
            else None
        ),
        "pipeline": {
            "stt": stt_status,
            "llm": llm_status,
            "tts": tts_status,
        },
    }


@router.post("/query")
async def voice_query(
    background_tasks: BackgroundTasks,
    audio: UploadFile = File(...),
    language: str = Form("auto"),
    browser_transcript: Optional[str] = Form(None),
    keyterms: Optional[str] = Form(None),
    lat: Optional[float] = Form(None),
    lon: Optional[float] = Form(None),
    location_name: Optional[str] = Form(None),
    user_id: Optional[str] = Form(None),
    source: Optional[str] = Form(None),
    crop_name: Optional[str] = Form(None),
    crop_category: Optional[str] = Form(None),
    soil_type: Optional[str] = Form(None),
    water_requirement: Optional[str] = Form(None),
    current_crops: Optional[str] = Form(None),
    district: Optional[str] = Form(None),
    is_followup: bool = Form(False),
):
    """
    Full live voice pipeline:
    1. Triple-verified STT: Sarvam saarika:v2.5 -> browser_transcript -> direct Gemini audio
    2. Live Gemini (gemini-3.5-flash-lite -> gemini-3.8-flash -> gemini-3.6-flash)
    3. Sarvam TTS (bulbul:v3) in detected native language
    """
    audio_bytes = await audio.read()
    if (not audio_bytes or len(audio_bytes) < 1500) and _is_garbled_transcript(browser_transcript):
        raise HTTPException(
            status_code=400,
            detail="Audio recording is empty or too short. Please speak closer to the mic.",
        )

    parsed_keyterms = None
    if keyterms:
        try:
            parsed_keyterms = json.loads(keyterms)
        except Exception:
            parsed_keyterms = [k.strip() for k in keyterms.split(",") if k.strip()]

    parsed_current_crops = None
    if current_crops:
        try:
            loaded = json.loads(current_crops)
            if isinstance(loaded, list):
                parsed_current_crops = [str(c).strip() for c in loaded if str(c).strip()]
        except Exception:
            parsed_current_crops = [c.strip() for c in current_crops.split(",") if c.strip()]

    try:
        res = await process_voice_or_text(
            query_text=None,
            audio_bytes=audio_bytes,
            browser_transcript=browser_transcript,
            language=language,
            keyterms=parsed_keyterms,
            lat=lat,
            lon=lon,
            location_name=location_name,
            user_id=user_id,
            source=source,
            crop_name=crop_name,
            crop_category=crop_category,
            soil_type=soil_type,
            water_requirement=water_requirement,
            current_crops=parsed_current_crops,
            district=district,
            is_followup=is_followup,
        )
        if res.get("status") == "live":
            background_tasks.add_task(
                demand_intelligence.record_query_signal_bg,
                signal_source="voice_search",
                query_text=res.get("transcript") or browser_transcript,
                response_text=res.get("response"),
                lat=lat,
                lon=lon,
                location_name=(res.get("location") or {}).get("location_name") or location_name,
                district=district,
                user_id=user_id,
            )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.post("/text-query")
async def text_query(req: TextQueryRequest, background_tasks: BackgroundTasks):
    """Live text-query pipeline with Gemini + location weather + cached APMC context + Sarvam TTS."""
    user_query = req.text or req.query or ""
    try:
        res = await process_voice_or_text(
            query_text=user_query,
            audio_bytes=None,
            language=req.language,
            keyterms=req.keyterms,
            lat=req.lat,
            lon=req.lon,
            location_name=req.location_name,
            user_id=req.user_id,
            source=req.source,
            crop_name=req.crop_name,
            crop_category=req.crop_category,
            soil_type=req.soil_type,
            water_requirement=req.water_requirement,
            current_crops=req.current_crops,
            district=req.district,
            is_followup=bool(req.is_followup),
        )
        if res.get("status") == "live":
            background_tasks.add_task(
                demand_intelligence.record_query_signal_bg,
                signal_source="text_search",
                query_text=user_query,
                response_text=res.get("response"),
                lat=req.lat,
                lon=req.lon,
                location_name=(res.get("location") or {}).get("location_name") or req.location_name,
                district=req.district,
                user_id=req.user_id,
            )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.post("/voice-query")
async def voice_query_alt(req: TextQueryRequest, background_tasks: BackgroundTasks):
    """Alias endpoint for text/voice queries."""
    user_query = req.text or req.query or ""
    try:
        res = await process_voice_or_text(
            query_text=user_query,
            audio_bytes=None,
            language=req.language,
            keyterms=req.keyterms,
            lat=req.lat,
            lon=req.lon,
            location_name=req.location_name,
            user_id=req.user_id,
            source=req.source,
            crop_name=req.crop_name,
            crop_category=req.crop_category,
            soil_type=req.soil_type,
            water_requirement=req.water_requirement,
            current_crops=req.current_crops,
            district=req.district,
            is_followup=bool(req.is_followup),
        )
        if res.get("status") == "live":
            background_tasks.add_task(
                demand_intelligence.record_query_signal_bg,
                signal_source="text_search",
                query_text=user_query,
                response_text=res.get("response"),
                lat=req.lat,
                lon=req.lon,
                location_name=(res.get("location") or {}).get("location_name") or req.location_name,
                district=req.district,
                user_id=req.user_id,
            )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.post("/tts")
async def text_to_speech(req: TtsRequest, response: Response):
    """Synthesize clean read-aloud audio via Sarvam bulbul:v3 with Edge-TTS fallback."""
    raw_text = (req.text or "").strip()
    if not raw_text:
        raise HTTPException(status_code=400, detail="Text for TTS cannot be empty.")

    target_lang = normalize_language_code(req.language, default="kn-IN")
    if target_lang in ("auto", "unknown", ""):
        target_lang = detect_language_from_text(raw_text, default="kn-IN")

    audio_b64, audio_mime, tts_provider, speech_text, cache_hit, cache_url = (
        await synthesize_tts_audio_with_cache(raw_text, target_lang)
    )
    if not audio_b64:
        raise HTTPException(
            status_code=502,
            detail="TTS synthesis failed or returned insufficient audio.",
        )
    response.headers["X-TTS-Cache"] = "HIT" if cache_hit else "MISS"
    payload = {
        "audio_base64": audio_b64,
        "audio_mime": audio_mime,
        "language": target_lang,
        "speech_text": speech_text,
        "tts_provider": tts_provider,
    }
    if cache_url:
        payload["cache_url"] = cache_url
    return payload


def _transcribe_audio_with_gemini_sync(audio_bytes: bytes, audio_mime: str, language_code: str) -> str:
    """Transcribe short speech clip verbatim using Gemini Native Audio when Sarvam STT is unavailable."""
    import google.genai as genai
    from google.genai import types as gtypes

    if not config.has_gemini():
        return ""
    lang_info = LANGUAGE_MAP.get(language_code[:2], LANGUAGE_MAP["en"])
    client = genai.Client(
        api_key=config.GEMINI_API_KEY,
        http_options=gtypes.HttpOptions(
            timeout=15000,
            retry_options=gtypes.HttpRetryOptions(attempts=1),
        ),
    )
    prompt = (
        f"Transcribe the farmer's speech verbatim in {lang_info['gemini_name']} (native script). "
        "Output ONLY the transcribed words with no commentary. If there is no clear speech, output empty text."
    )
    for model_name in ("gemini-3.5-flash-lite", "gemini-3.8-flash"):
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=[
                    gtypes.Content(
                        role="user",
                        parts=[
                            gtypes.Part.from_bytes(data=audio_bytes, mime_type=audio_mime),
                            gtypes.Part(text=prompt),
                        ],
                    )
                ],
                config=gtypes.GenerateContentConfig(
                    max_output_tokens=256,
                    thinking_config=gtypes.ThinkingConfig(thinking_level="LOW"),
                ),
            )
            text = (resp.text or "").strip()
            if text:
                return text
        except Exception as exc:
            logger.warning("[Gemini STT Fallback] %s failed: %s", model_name, exc)
    return ""


@router.post("/stt")
async def speech_to_text(
    audio: UploadFile = File(...),
    language: str = Form("auto"),
    browser_transcript: Optional[str] = Form(None),
):
    """Transcribe uploaded audio via Sarvam saarika:v2.5 with browser transcript & Gemini audio fallback."""
    audio_bytes = await audio.read()
    clean_browser = (browser_transcript or "").strip()
    target_lang = normalize_language_code(language, default="kn-IN")
    if target_lang in ("auto", "unknown", ""):
        target_lang = detect_language_from_text(clean_browser, default="kn-IN")

    if len(audio_bytes) >= 1500 and config.has_sarvam():
        try:
            sarvam_res = await _sarvam_stt(audio_bytes, target_lang, AGRICULTURAL_KEYTERMS)
            sarvam_text = (sarvam_res.get("transcript") or "").strip()
            if not _is_garbled_transcript(sarvam_text):
                return {
                    "transcript": sarvam_text,
                    "language_code": sarvam_res.get("language_code") or target_lang,
                    "stt_provider": "sarvam",
                }
        except Exception as exc:
            logger.warning("[STT Endpoint] Sarvam STT failed: %s", exc)

    if not _is_garbled_transcript(clean_browser):
        return {
            "transcript": clean_browser,
            "language_code": target_lang,
            "stt_provider": "browser_transcript",
        }

    if len(audio_bytes) >= 1500 and config.has_gemini():
        audio_mime, _ = _detect_audio_mime_and_filename(audio_bytes)
        gemini_text = await asyncio.to_thread(
            _transcribe_audio_with_gemini_sync, audio_bytes, audio_mime, target_lang
        )
        if not _is_garbled_transcript(gemini_text):
            return {
                "transcript": gemini_text.strip(),
                "language_code": target_lang,
                "stt_provider": "gemini_audio",
            }

    return {
        "transcript": "",
        "language_code": target_lang,
        "stt_provider": "none",
    }
