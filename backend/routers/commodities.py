"""Commodities router – Pan-Indian APMC / Agmarknet market rates with SQLite TTL cache."""
import logging
import random
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, Query, HTTPException
import httpx
from sqlalchemy.orm import Session
from pydantic import BaseModel, ConfigDict

import config
from database import get_db, utc_now
import models
from routers.auth import get_optional_current_user
from location_service import resolve_state
from commodity_catalog import (
    PAN_INDIA_COMMODITIES,
    normalize_category,
    find_catalog_entry,
)
from market_i18n import (
    localize_by_products,
    to_short_lang,
    translate_commodity_name,
    translate_unit,
)

logger = logging.getLogger("commodities")
router = APIRouter(prefix="/api/commodities", tags=["commodities"])

CACHE_TTL_HOURS = 6
DATA_GOV_RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
CANONICAL_CAT_SET = {"fruits", "vegetables", "sugarcane_cash", "grains_pulses", "oilseeds_plantation"}

# Comprehensive state fallback crops and APMC mandi profiles across India
STATE_FALLBACK_COMMODITIES: Dict[str, List[Dict[str, Any]]] = {
    "Telangana": [
        {"name": "Cotton (Kapas)", "category": "sugarcane_cash", "unit": "quintal", "modal": 7300.0, "min": 6950.0, "max": 7600.0, "market": "Warangal Enumamula", "district": "Warangal"},
        {"name": "Green/Dry Chilli", "category": "vegetables", "unit": "quintal", "modal": 18500.0, "min": 17000.0, "max": 20000.0, "market": "Khammam APMC", "district": "Khammam"},
        {"name": "Paddy (Fine)", "category": "grains_pulses", "unit": "quintal", "modal": 2340.0, "min": 2200.0, "max": 2480.0, "market": "Nizamabad APMC", "district": "Nizamabad"},
        {"name": "Corn / Maize", "category": "grains_pulses", "unit": "quintal", "modal": 2210.0, "min": 2050.0, "max": 2350.0, "market": "Bowenpally APMC", "district": "Hyderabad"},
        {"name": "Soybean", "category": "oilseeds_plantation", "unit": "quintal", "modal": 4720.0, "min": 4450.0, "max": 4950.0, "market": "Adilabad APMC", "district": "Adilabad"},
        {"name": "Turmeric", "category": "sugarcane_cash", "unit": "quintal", "modal": 14100.0, "min": 13100.0, "max": 14900.0, "market": "Nizamabad APMC", "district": "Nizamabad"},
        {"name": "Tomato", "category": "vegetables", "unit": "quintal", "modal": 2150.0, "min": 1800.0, "max": 2500.0, "market": "Gaddiannaram APMC", "district": "Hyderabad"},
        {"name": "Onion", "category": "vegetables", "unit": "quintal", "modal": 2450.0, "min": 2100.0, "max": 2750.0, "market": "Bowenpally APMC", "district": "Hyderabad"},
        {"name": "Sweet Orange (Mosambi)", "category": "fruits", "unit": "quintal", "modal": 4150.0, "min": 3500.0, "max": 4800.0, "market": "Nalgonda Fruit Market", "district": "Nalgonda"},
    ],
    "Maharashtra": [
        {"name": "Onion", "category": "vegetables", "unit": "quintal", "modal": 2650.0, "min": 2150.0, "max": 3100.0, "market": "Lasalgaon APMC", "district": "Nashik"},
        {"name": "Sugarcane", "category": "sugarcane_cash", "unit": "tonne", "modal": 3520.0, "min": 3300.0, "max": 3750.0, "market": "Kolhapur Sugar Zone", "district": "Kolhapur"},
        {"name": "Soybean", "category": "oilseeds_plantation", "unit": "quintal", "modal": 4700.0, "min": 4450.0, "max": 4950.0, "market": "Latur APMC", "district": "Latur"},
        {"name": "Cotton (Kapas)", "category": "sugarcane_cash", "unit": "quintal", "modal": 7250.0, "min": 6850.0, "max": 7550.0, "market": "Akola APMC", "district": "Akola"},
        {"name": "Tur (Arhar)", "category": "grains_pulses", "unit": "quintal", "modal": 9850.0, "min": 9400.0, "max": 10300.0, "market": "Nagpur APMC", "district": "Nagpur"},
        {"name": "Pomegranate", "category": "fruits", "unit": "quintal", "modal": 9200.0, "min": 7800.0, "max": 10500.0, "market": "Solapur APMC", "district": "Solapur"},
        {"name": "Grapes", "category": "fruits", "unit": "quintal", "modal": 5600.0, "min": 4400.0, "max": 6900.0, "market": "Pimpalgaon Baswant APMC", "district": "Nashik"},
        {"name": "Mango (Alphonso/Totapuri)", "category": "fruits", "unit": "quintal", "modal": 7600.0, "min": 6200.0, "max": 9200.0, "market": "Ratnagiri APMC", "district": "Ratnagiri"},
        {"name": "Wheat", "category": "grains_pulses", "unit": "quintal", "modal": 2440.0, "min": 2300.0, "max": 2580.0, "market": "Pune APMC", "district": "Pune"},
    ],
    "Tamil Nadu": [
        {"name": "Paddy (Fine)", "category": "grains_pulses", "unit": "quintal", "modal": 2360.0, "min": 2200.0, "max": 2500.0, "market": "Thanjavur Regulated Market", "district": "Thanjavur"},
        {"name": "Coconut (Copra)", "category": "oilseeds_plantation", "unit": "quintal", "modal": 11600.0, "min": 10800.0, "max": 12400.0, "market": "Pollachi Market", "district": "Coimbatore"},
        {"name": "Turmeric", "category": "sugarcane_cash", "unit": "quintal", "modal": 14600.0, "min": 13500.0, "max": 15600.0, "market": "Erode Market", "district": "Erode"},
        {"name": "Banana (Yelakki/Robusta)", "category": "fruits", "unit": "quintal", "modal": 3500.0, "min": 2900.0, "max": 4100.0, "market": "Theni / Trichy Market", "district": "Tiruchirappalli"},
        {"name": "Sugarcane", "category": "sugarcane_cash", "unit": "tonne", "modal": 3380.0, "min": 3150.0, "max": 3550.0, "market": "Erode Sugar Zone", "district": "Erode"},
        {"name": "Groundnut", "category": "oilseeds_plantation", "unit": "quintal", "modal": 6800.0, "min": 6400.0, "max": 7150.0, "market": "Vellore Market", "district": "Vellore"},
        {"name": "Black Pepper", "category": "oilseeds_plantation", "unit": "quintal", "modal": 61500.0, "min": 58500.0, "max": 64000.0, "market": "Salem Market", "district": "Salem"},
    ],
    "Andhra Pradesh": [
        {"name": "Green/Dry Chilli", "category": "vegetables", "unit": "quintal", "modal": 19200.0, "min": 18000.0, "max": 20800.0, "market": "Guntur Yard APMC", "district": "Guntur"},
        {"name": "Paddy (Fine)", "category": "grains_pulses", "unit": "quintal", "modal": 2310.0, "min": 2180.0, "max": 2440.0, "market": "Tenali APMC", "district": "Guntur"},
        {"name": "Cotton (Kapas)", "category": "sugarcane_cash", "unit": "quintal", "modal": 7280.0, "min": 6900.0, "max": 7550.0, "market": "Kurnool APMC", "district": "Kurnool"},
        {"name": "Groundnut", "category": "oilseeds_plantation", "unit": "quintal", "modal": 6600.0, "min": 6250.0, "max": 6950.0, "market": "Ananthapur APMC", "district": "Anantapur"},
        {"name": "Tomato", "category": "vegetables", "unit": "quintal", "modal": 2200.0, "min": 1750.0, "max": 2650.0, "market": "Madanapalle APMC", "district": "Annamayya"},
        {"name": "Papaya", "category": "fruits", "unit": "quintal", "modal": 2200.0, "min": 1700.0, "max": 2700.0, "market": "Anantapur Fruit Market", "district": "Anantapur"},
        {"name": "Corn / Maize", "category": "grains_pulses", "unit": "quintal", "modal": 2190.0, "min": 2040.0, "max": 2340.0, "market": "Rajahmundry APMC", "district": "East Godavari"},
    ],
    "Punjab": [
        {"name": "Wheat", "category": "grains_pulses", "unit": "quintal", "modal": 2425.0, "min": 2325.0, "max": 2520.0, "market": "Khanna Mandi", "district": "Ludhiana"},
        {"name": "Paddy (Fine)", "category": "grains_pulses", "unit": "quintal", "modal": 3850.0, "min": 3500.0, "max": 4150.0, "market": "Amritsar Mandi", "district": "Amritsar"},
        {"name": "Sugarcane", "category": "sugarcane_cash", "unit": "tonne", "modal": 3910.0, "min": 3700.0, "max": 4050.0, "market": "Phagwara / Doaba Cane Zone", "district": "Kapurthala"},
        {"name": "Corn / Maize", "category": "grains_pulses", "unit": "quintal", "modal": 2180.0, "min": 1980.0, "max": 2340.0, "market": "Hoshiarpur Mandi", "district": "Hoshiarpur"},
        {"name": "Cotton (Kapas)", "category": "sugarcane_cash", "unit": "quintal", "modal": 7120.0, "min": 6750.0, "max": 7450.0, "market": "Bathinda Mandi", "district": "Bathinda"},
        {"name": "Mustard", "category": "oilseeds_plantation", "unit": "quintal", "modal": 5650.0, "min": 5350.0, "max": 5950.0, "market": "Patiala Mandi", "district": "Patiala"},
        {"name": "Potato", "category": "vegetables", "unit": "quintal", "modal": 1650.0, "min": 1350.0, "max": 1900.0, "market": "Jalandhar Mandi", "district": "Jalandhar"},
    ],
    "Uttar Pradesh": [
        {"name": "Sugarcane", "category": "sugarcane_cash", "unit": "tonne", "modal": 3700.0, "min": 3500.0, "max": 3850.0, "market": "Muzaffarnagar Cane Belt", "district": "Muzaffarnagar"},
        {"name": "Wheat", "category": "grains_pulses", "unit": "quintal", "modal": 2380.0, "min": 2300.0, "max": 2480.0, "market": "Lucknow Mandi", "district": "Lucknow"},
        {"name": "Potato", "category": "vegetables", "unit": "quintal", "modal": 1780.0, "min": 1450.0, "max": 2100.0, "market": "Agra Mandi", "district": "Agra"},
        {"name": "Paddy (Fine)", "category": "grains_pulses", "unit": "quintal", "modal": 2300.0, "min": 2180.0, "max": 2420.0, "market": "Varanasi Mandi", "district": "Varanasi"},
        {"name": "Mustard", "category": "oilseeds_plantation", "unit": "quintal", "modal": 5650.0, "min": 5350.0, "max": 5900.0, "market": "Mathura Mandi", "district": "Mathura"},
        {"name": "Mango (Alphonso/Totapuri)", "category": "fruits", "unit": "quintal", "modal": 6100.0, "min": 4800.0, "max": 7400.0, "market": "Malihabad Mandi", "district": "Lucknow"},
        {"name": "Onion", "category": "vegetables", "unit": "quintal", "modal": 2400.0, "min": 2000.0, "max": 2750.0, "market": "Kanpur Mandi", "district": "Kanpur"},
    ],
    "Gujarat": [
        {"name": "Groundnut", "category": "oilseeds_plantation", "unit": "quintal", "modal": 6650.0, "min": 6200.0, "max": 7050.0, "market": "Gondal APMC", "district": "Rajkot"},
        {"name": "Cotton (Kapas)", "category": "sugarcane_cash", "unit": "quintal", "modal": 7380.0, "min": 7000.0, "max": 7700.0, "market": "Rajkot APMC", "district": "Rajkot"},
        {"name": "Okra (Bhindi)", "category": "vegetables", "unit": "quintal", "modal": 3100.0, "min": 2400.0, "max": 3800.0, "market": "Surat APMC", "district": "Surat"},
        {"name": "Wheat", "category": "grains_pulses", "unit": "quintal", "modal": 2460.0, "min": 2320.0, "max": 2600.0, "market": "Ahmedabad APMC", "district": "Ahmedabad"},
        {"name": "Potato", "category": "vegetables", "unit": "quintal", "modal": 1850.0, "min": 1500.0, "max": 2200.0, "market": "Deesa APMC", "district": "Banaskantha"},
    ],
    "West Bengal": [
        {"name": "Paddy (Fine)", "category": "grains_pulses", "unit": "quintal", "modal": 2310.0, "min": 2150.0, "max": 2450.0, "market": "Bardhaman Mandi", "district": "Purba Bardhaman"},
        {"name": "Potato", "category": "vegetables", "unit": "quintal", "modal": 1720.0, "min": 1400.0, "max": 2000.0, "market": "Hooghly Mandi", "district": "Hooghly"},
        {"name": "Mustard", "category": "oilseeds_plantation", "unit": "quintal", "modal": 5620.0, "min": 5300.0, "max": 5850.0, "market": "Murshidabad Mandi", "district": "Murshidabad"},
        {"name": "Ginger (Fresh)", "category": "sugarcane_cash", "unit": "quintal", "modal": 4400.0, "min": 3800.0, "max": 5100.0, "market": "Siliguri Market", "district": "Darjeeling"},
        {"name": "Cabbage", "category": "vegetables", "unit": "quintal", "modal": 1450.0, "min": 1050.0, "max": 1850.0, "market": "Kolkata Koley Market", "district": "Kolkata"},
    ],
    "Kerala": [
        {"name": "Black Pepper", "category": "oilseeds_plantation", "unit": "quintal", "modal": 63200.0, "min": 59500.0, "max": 66000.0, "market": "Kochi Market", "district": "Ernakulam"},
        {"name": "Coconut (Copra)", "category": "oilseeds_plantation", "unit": "quintal", "modal": 11900.0, "min": 11200.0, "max": 12700.0, "market": "Kozhikode Market", "district": "Kozhikode"},
        {"name": "Coffee (Arabica/Robusta)", "category": "oilseeds_plantation", "unit": "quintal", "modal": 27600.0, "min": 24500.0, "max": 30800.0, "market": "Kalpetta Market", "district": "Wayanad"},
        {"name": "Ginger (Fresh)", "category": "sugarcane_cash", "unit": "quintal", "modal": 4300.0, "min": 3700.0, "max": 5000.0, "market": "Wayanad Market", "district": "Wayanad"},
        {"name": "Banana (Yelakki/Robusta)", "category": "fruits", "unit": "quintal", "modal": 3650.0, "min": 3100.0, "max": 4200.0, "market": "Thrissur Market", "district": "Thrissur"},
    ],
    "Madhya Pradesh": [
        {"name": "Soybean", "category": "oilseeds_plantation", "unit": "quintal", "modal": 4780.0, "min": 4480.0, "max": 5020.0, "market": "Ujjain Mandi", "district": "Ujjain"},
        {"name": "Wheat", "category": "grains_pulses", "unit": "quintal", "modal": 2820.0, "min": 2550.0, "max": 3150.0, "market": "Sehore Mandi", "district": "Sehore"},
        {"name": "Chana (Bengal Gram)", "category": "grains_pulses", "unit": "quintal", "modal": 6150.0, "min": 5650.0, "max": 6550.0, "market": "Indore Mandi", "district": "Indore"},
        {"name": "Mustard", "category": "oilseeds_plantation", "unit": "quintal", "modal": 5600.0, "min": 5250.0, "max": 5850.0, "market": "Morena Mandi", "district": "Morena"},
        {"name": "Corn / Maize", "category": "grains_pulses", "unit": "quintal", "modal": 2200.0, "min": 2020.0, "max": 2360.0, "market": "Chhindwara Mandi", "district": "Chhindwara"},
    ],
    "Rajasthan": [
        {"name": "Mustard", "category": "oilseeds_plantation", "unit": "quintal", "modal": 5780.0, "min": 5400.0, "max": 6100.0, "market": "Bharatpur Mandi", "district": "Bharatpur"},
        {"name": "Chana (Bengal Gram)", "category": "grains_pulses", "unit": "quintal", "modal": 6080.0, "min": 5600.0, "max": 6450.0, "market": "Bikaner Mandi", "district": "Bikaner"},
        {"name": "Wheat", "category": "grains_pulses", "unit": "quintal", "modal": 2410.0, "min": 2300.0, "max": 2520.0, "market": "Kota Mandi", "district": "Kota"},
        {"name": "Groundnut", "category": "oilseeds_plantation", "unit": "quintal", "modal": 6850.0, "min": 6400.0, "max": 7250.0, "market": "Bikaner Mandi", "district": "Bikaner"},
    ],
    "Haryana": [
        {"name": "Wheat", "category": "grains_pulses", "unit": "quintal", "modal": 2430.0, "min": 2325.0, "max": 2520.0, "market": "Karnal Mandi", "district": "Karnal"},
        {"name": "Paddy (Fine)", "category": "grains_pulses", "unit": "quintal", "modal": 3920.0, "min": 3600.0, "max": 4200.0, "market": "Taraori Mandi", "district": "Karnal"},
        {"name": "Mustard", "category": "oilseeds_plantation", "unit": "quintal", "modal": 5700.0, "min": 5350.0, "max": 5980.0, "market": "Hisar Mandi", "district": "Hisar"},
        {"name": "Cotton (Kapas)", "category": "sugarcane_cash", "unit": "quintal", "modal": 7150.0, "min": 6800.0, "max": 7450.0, "market": "Sirsa Mandi", "district": "Sirsa"},
    ],
    "Bihar": [
        {"name": "Corn / Maize", "category": "grains_pulses", "unit": "quintal", "modal": 2180.0, "min": 1980.0, "max": 2320.0, "market": "Gulabbagh Mandi", "district": "Purnia"},
        {"name": "Wheat", "category": "grains_pulses", "unit": "quintal", "modal": 2360.0, "min": 2250.0, "max": 2460.0, "market": "Patna Mandi", "district": "Patna"},
        {"name": "Paddy (Fine)", "category": "grains_pulses", "unit": "quintal", "modal": 2280.0, "min": 2140.0, "max": 2400.0, "market": "Buxar Mandi", "district": "Buxar"},
        {"name": "Cauliflower", "category": "vegetables", "unit": "quintal", "modal": 1750.0, "min": 1250.0, "max": 2300.0, "market": "Patna Mandi", "district": "Patna"},
        {"name": "Potato", "category": "vegetables", "unit": "quintal", "modal": 1620.0, "min": 1350.0, "max": 1880.0, "market": "Biharsharif Mandi", "district": "Nalanda"},
    ],
    "Odisha": [
        {"name": "Paddy (Fine)", "category": "grains_pulses", "unit": "quintal", "modal": 2300.0, "min": 2183.0, "max": 2420.0, "market": "Bargarh Mandi", "district": "Bargarh"},
        {"name": "Turmeric", "category": "sugarcane_cash", "unit": "quintal", "modal": 13200.0, "min": 12200.0, "max": 14100.0, "market": "Kandhamal Market", "district": "Kandhamal"},
        {"name": "Groundnut", "category": "oilseeds_plantation", "unit": "quintal", "modal": 6400.0, "min": 6050.0, "max": 6750.0, "market": "Jajpur Mandi", "district": "Jajpur"},
        {"name": "Ginger (Fresh)", "category": "sugarcane_cash", "unit": "quintal", "modal": 4050.0, "min": 3500.0, "max": 4650.0, "market": "Koraput Mandi", "district": "Koraput"},
    ],
}


class ByProductOut(BaseModel):
    name: str
    price: float
    unit: str
    note: Optional[str] = None


class CommodityOut(BaseModel):
    id: int
    name: str
    localized_name: Optional[str] = None
    name_kannada: Optional[str]
    name_hindi: Optional[str]
    category: str
    unit: str
    unit_localized: Optional[str] = None
    current_price: float
    previous_price: float
    min_price: Optional[float]
    max_price: Optional[float]
    market: str
    state: str
    trend: str          # "up" | "down" | "stable"
    change_pct: float
    by_products: Optional[List[Dict[str, Any]]] = []
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


def _enrich(c: models.Commodity, lang: Optional[str] = None) -> dict:
    short_lang = to_short_lang(lang, default="en")
    diff = c.current_price - c.previous_price
    pct = round((diff / c.previous_price) * 100, 2) if c.previous_price else 0
    trend = "up" if diff > 0 else ("down" if diff < 0 else "stable")
    cat_entry = find_catalog_entry(c.name)
    norm_cat = normalize_category(c.category, c.name)
    unit_val = c.unit or (cat_entry["unit"] if cat_entry else "quintal")
    raw_bps = c.by_products if c.by_products else (cat_entry.get("by_products", []) if cat_entry else [])
    canon_name = "Areca Nut" if c.name == "Areca Nut (Chali)" else c.name
    return {
        **{col.name: getattr(c, col.name) for col in c.__table__.columns},
        "name": canon_name,
        "localized_name": translate_commodity_name(canon_name, short_lang),
        "category": norm_cat,
        "unit": unit_val,
        "unit_localized": translate_unit(unit_val, short_lang),
        "by_products": localize_by_products(raw_bps, short_lang),
        "trend": trend,
        "change_pct": pct,
    }


def _build_state_catalog_records(state: str, district: Optional[str]) -> List[Dict[str, Any]]:
    """Build full 33-crop catalog for any state, prioritizing state-specific mandi crops."""
    state_items = STATE_FALLBACK_COMMODITIES.get(state, [])
    records: List[Dict[str, Any]] = []
    seen_names = set()

    for item in state_items:
        cat_entry = find_catalog_entry(item["name"])
        canonical_name = cat_entry["name"] if cat_entry else item["name"]
        seen_names.add(canonical_name.lower())
        records.append({
            "name": canonical_name,
            "name_kannada": cat_entry.get("name_kannada") if cat_entry else None,
            "name_hindi": cat_entry.get("name_hindi") if cat_entry else None,
            "category": normalize_category(item.get("category"), canonical_name),
            "unit": item.get("unit") or (cat_entry.get("unit") if cat_entry else "quintal"),
            "min": item["min"],
            "max": item["max"],
            "modal": item["modal"],
            "previous": item["modal"],
            "market": item["market"],
            "district": item.get("district") or district or state,
            "by_products": cat_entry.get("by_products", []) if cat_entry else [],
            "source": "fallback",
        })

    for cat_item in PAN_INDIA_COMMODITIES:
        if cat_item["name"].lower() in seen_names:
            continue
        seen_names.add(cat_item["name"].lower())
        state_rm = next((rm for rm in cat_item.get("regional_markets", []) if rm["state"].lower() == state.lower()), None)
        modal = round(cat_item["current_price"] * (state_rm["mult"] if state_rm else 1.0), 1)
        records.append({
            "name": cat_item["name"],
            "name_kannada": cat_item.get("name_kannada"),
            "name_hindi": cat_item.get("name_hindi"),
            "category": cat_item["category"],
            "unit": cat_item["unit"],
            "min": round(modal * 0.92, 1),
            "max": round(modal * 1.08, 1),
            "modal": modal,
            "previous": round(modal * (cat_item["previous_price"] / cat_item["current_price"]), 2),
            "market": state_rm["market"] if state_rm else cat_item["market"],
            "district": state_rm["district"] if state_rm else (district or state),
            "by_products": cat_item.get("by_products", []),
            "source": "fallback",
        })
    return records


def _fetch_state_mandi_or_cache(state: str, district: Optional[str], db: Session, lang: Optional[str] = None) -> List[dict]:
    """Fetch state mandi prices from SQLite TTL cache, data.gov.in (if configured), or structured fallback."""
    short_lang = to_short_lang(lang, default="en")
    cutoff = utc_now() - timedelta(hours=CACHE_TTL_HOURS)
    cached = (
        db.query(models.MandiPriceCache)
        .filter(models.MandiPriceCache.state == state, models.MandiPriceCache.cached_at >= cutoff)
        .all()
    )
    cache_is_fresh_and_complete = (
        len(cached) >= len(PAN_INDIA_COMMODITIES)
        and all((r.category in CANONICAL_CAT_SET) for r in cached)
        and any(r.commodity == "Sugarcane" and r.unit == "tonne" for r in cached)
    )
    if cached and cache_is_fresh_and_complete:
        rows = cached
        if district:
            d_low = district.strip().lower()
            dist_rows = [r for r in rows if r.district and d_low in r.district.lower()]
            if len(dist_rows) >= 5:
                rows = dist_rows
        out = []
        for r in rows:
            cat_entry = find_catalog_entry(r.commodity)
            diff = r.modal_price - (r.previous_price or r.modal_price)
            pct = round((diff / r.previous_price) * 100, 2) if r.previous_price else 0.0
            trend = "up" if diff > 0 else ("down" if diff < 0 else "stable")
            unit_val = r.unit or (cat_entry.get("unit") if cat_entry else "quintal")
            raw_bps = r.by_products if r.by_products else (cat_entry.get("by_products", []) if cat_entry else [])
            out.append({
                "id": r.commodity_id or (10000 + r.id),
                "name": r.commodity,
                "localized_name": translate_commodity_name(r.commodity, short_lang),
                "name_kannada": cat_entry.get("name_kannada") if cat_entry else None,
                "name_hindi": cat_entry.get("name_hindi") if cat_entry else None,
                "category": normalize_category(r.category, r.commodity),
                "unit": unit_val,
                "unit_localized": translate_unit(unit_val, short_lang),
                "current_price": r.modal_price,
                "previous_price": r.previous_price or r.modal_price,
                "min_price": r.min_price,
                "max_price": r.max_price,
                "market": r.market or f"{state} APMC",
                "state": r.state,
                "trend": trend,
                "change_pct": pct,
                "by_products": localize_by_products(raw_bps, short_lang),
                "updated_at": r.cached_at,
            })
        return out

    # Try live data.gov.in Agmarknet API if key is configured and circuit breaker is closed
    live_records = []
    from services import agmarknet
    if config.has_data_gov() and not agmarknet.is_data_gov_circuit_open():
        try:
            params = {
                "api-key": config.DATA_GOV_API_KEY,
                "format": "json",
                "limit": 20,
                "filters[state]": state,
            }
            if district:
                params["filters[district]"] = district
            with httpx.Client(timeout=4.0) as client:
                resp = client.get(agmarknet._get_data_gov_base_url(), params=params)
                if resp.status_code == 200:
                    agmarknet.reset_data_gov_circuit_breaker()
                    for rec in resp.json().get("records", []):
                        comm = rec.get("commodity")
                        modal = float(rec.get("modal_price") or 0)
                        if comm and modal > 0:
                            cat_entry = find_catalog_entry(comm)
                            live_records.append({
                                "name": cat_entry["name"] if cat_entry else comm,
                                "name_kannada": cat_entry.get("name_kannada") if cat_entry else None,
                                "name_hindi": cat_entry.get("name_hindi") if cat_entry else None,
                                "category": normalize_category(None, comm),
                                "unit": cat_entry["unit"] if cat_entry else "quintal",
                                "min": float(rec.get("min_price") or modal),
                                "max": float(rec.get("max_price") or modal),
                                "modal": modal,
                                "previous": modal,
                                "market": rec.get("market") or f"{state} APMC",
                                "district": rec.get("district") or district or state,
                                "by_products": cat_entry.get("by_products", []) if cat_entry else [],
                                "source": "data_gov",
                            })
        except (httpx.ConnectError, httpx.TransportError, OSError) as exc:
            was_open = agmarknet.is_data_gov_circuit_open()
            agmarknet.activate_data_gov_circuit_breaker(reason=str(exc))
            if not was_open:
                logger.warning("[Commodities] data.gov.in network failure for %s: %s", state, exc)
        except Exception as exc:
            logger.warning("[Commodities] data.gov.in fetch failed for %s: %s", state, exc)

    # Merge or fall back to full 33-crop pan-India catalog for this state
    catalog_records = _build_state_catalog_records(state, district)
    if live_records:
        live_names = {r["name"].lower() for r in live_records}
        live_records.extend([r for r in catalog_records if r["name"].lower() not in live_names])
    else:
        live_records = catalog_records

    # Cache in SQLite keyed by (state, commodity)
    now = utc_now()
    out = []
    for item in live_records:
        cid = 10000 + (abs(hash(f"{state}_{item['name']}")) % 90000)
        existing = (
            db.query(models.MandiPriceCache)
            .filter(models.MandiPriceCache.state == state, models.MandiPriceCache.commodity == item["name"])
            .first()
        )
        prev_p = item.get("previous", item["modal"])
        diff = item["modal"] - prev_p
        pct = round((diff / prev_p) * 100, 2) if prev_p else 0.0
        trend = "up" if diff > 0 else ("down" if diff < 0 else "stable")
        norm_cat = normalize_category(item.get("category"), item["name"])
        unit_val = item.get("unit", "quintal")
        by_prods = item.get("by_products", [])

        if existing:
            existing.min_price = item["min"]
            existing.max_price = item["max"]
            existing.modal_price = item["modal"]
            existing.previous_price = prev_p
            existing.market = item["market"]
            existing.district = item.get("district")
            existing.category = norm_cat
            existing.unit = unit_val
            existing.by_products = by_prods
            existing.commodity_id = cid
            existing.source = item.get("source", "fallback")
            existing.cached_at = now
        else:
            db.add(models.MandiPriceCache(
                state=state,
                commodity=item["name"],
                commodity_id=cid,
                category=norm_cat,
                unit=unit_val,
                district=item.get("district"),
                market=item["market"],
                min_price=item["min"],
                max_price=item["max"],
                modal_price=item["modal"],
                previous_price=prev_p,
                by_products=by_prods,
                source=item.get("source", "fallback"),
                cached_at=now,
            ))
        out.append({
            "id": cid,
            "name": item["name"],
            "localized_name": translate_commodity_name(item["name"], short_lang),
            "name_kannada": item.get("name_kannada"),
            "name_hindi": item.get("name_hindi"),
            "category": norm_cat,
            "unit": unit_val,
            "unit_localized": translate_unit(unit_val, short_lang),
            "current_price": item["modal"],
            "previous_price": prev_p,
            "min_price": item["min"],
            "max_price": item["max"],
            "market": item["market"],
            "state": state,
            "trend": trend,
            "change_pct": pct,
            "by_products": localize_by_products(by_prods, short_lang),
            "updated_at": now,
        })
    if live_records:
        try:
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.error("[Commodities] Failed to commit cache: %s", exc)
    return out


@router.get("/", response_model=List[CommodityOut])
def list_commodities(
    category: Optional[str] = Query(None),
    state: Optional[str] = Query(None, description="Indian state name"),
    district: Optional[str] = Query(None, description="District name"),
    location_name: Optional[str] = Query(None, description="Location name"),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    language: Optional[str] = Query(None, description="Language code"),
    lang: Optional[str] = Query(None, description="Language code alias"),
    db: Session = Depends(get_db)
):
    """Return commodities, dynamically filtered by resolved Indian state, district, or category."""
    req_lang = lang or language or "en-IN"
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)
    norm_filter = normalize_category(category) if category and category != "all" else None

    if canonical_state != "Karnataka":
        state_rows = _fetch_state_mandi_or_cache(canonical_state, district, db, lang=req_lang)
        if state_rows:
            if norm_filter:
                state_rows = [r for r in state_rows if r["category"] == norm_filter]
            return state_rows

    commodities = [_enrich(c, lang=req_lang) for c in db.query(models.Commodity).all()]
    if norm_filter:
        commodities = [c for c in commodities if c["category"] == norm_filter]
    return commodities


@router.get("/ticker", response_model=List[CommodityOut])
def ticker_commodities(
    state: Optional[str] = Query(None, description="Indian state name"),
    district: Optional[str] = Query(None, description="District name"),
    location_name: Optional[str] = Query(None, description="Location name"),
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    language: Optional[str] = Query(None, description="Language code"),
    lang: Optional[str] = Query(None, description="Language code alias"),
    db: Session = Depends(get_db)
):
    """
    Return headline commodities shown in the sticky ticker bar for the resolved state.
    Covers Fruits, Vegetables, Sugarcane (Rs/tonne), Grains & Pulses, and Oilseeds & Plantation.
    """
    req_lang = lang or language or "en-IN"
    canonical_state = resolve_state(state=state, location_name=location_name, district=district, lat=lat, lon=lon)

    if canonical_state != "Karnataka":
        state_rows = _fetch_state_mandi_or_cache(canonical_state, district, db, lang=req_lang)
        if state_rows:
            # Ensure Sugarcane + diverse categories appear in ticker
            headline_rows = state_rows[:10]
            if not any(r["name"] == "Sugarcane" for r in headline_rows):
                sc = next((r for r in state_rows if r["name"] == "Sugarcane"), None)
                if sc:
                    headline_rows.insert(1, sc)
            return headline_rows[:12]

    names_filter = [
        "Paddy (Fine)",
        "Sugarcane",
        "Mango (Alphonso/Totapuri)",
        "Banana (Yelakki/Robusta)",
        "Tomato",
        "Onion",
        "Areca Nut",
        "Tur (Arhar)",
        "Groundnut",
        "Cotton (Kapas)",
        "Coffee (Arabica/Robusta)",
        "Black Pepper",
    ]
    commodities = (
        db.query(models.Commodity)
        .filter(models.Commodity.name.in_(names_filter))
        .all()
    )
    order_map = {n: idx for idx, n in enumerate(names_filter)}
    enriched = [_enrich(c, lang=req_lang) for c in commodities]
    enriched.sort(key=lambda x: order_map.get(x["name"], 999))
    return enriched


@router.get("/{commodity_id}", response_model=CommodityOut)
def get_commodity(
    commodity_id: int,
    language: Optional[str] = Query(None, description="Language code"),
    lang: Optional[str] = Query(None, description="Language code alias"),
    db: Session = Depends(get_db),
):
    req_lang = lang or language or "en-IN"
    short_lang = to_short_lang(req_lang, default="en")
    c = db.query(models.Commodity).filter(models.Commodity.id == commodity_id).first()
    if c:
        return _enrich(c, lang=req_lang)

    # Check in cached items
    cached = db.query(models.MandiPriceCache).filter(
        (models.MandiPriceCache.commodity_id == commodity_id) |
        (models.MandiPriceCache.id == (commodity_id - 10000))
    ).first()
    if cached:
        cat_entry = find_catalog_entry(cached.commodity)
        diff = cached.modal_price - (cached.previous_price or cached.modal_price)
        pct = round((diff / cached.previous_price) * 100, 2) if cached.previous_price else 0.0
        trend = "up" if diff > 0 else ("down" if diff < 0 else "stable")
        unit_val = cached.unit or (cat_entry.get("unit") if cat_entry else "quintal")
        raw_bps = cached.by_products if cached.by_products else (cat_entry.get("by_products", []) if cat_entry else [])
        return {
            "id": commodity_id,
            "name": cached.commodity,
            "localized_name": translate_commodity_name(cached.commodity, short_lang),
            "name_kannada": cat_entry.get("name_kannada") if cat_entry else None,
            "name_hindi": cat_entry.get("name_hindi") if cat_entry else None,
            "category": normalize_category(cached.category, cached.commodity),
            "unit": unit_val,
            "unit_localized": translate_unit(unit_val, short_lang),
            "current_price": cached.modal_price,
            "previous_price": cached.previous_price or cached.modal_price,
            "min_price": cached.min_price,
            "max_price": cached.max_price,
            "market": cached.market or f"{cached.state} APMC",
            "state": cached.state,
            "trend": trend,
            "change_pct": pct,
            "by_products": localize_by_products(raw_bps, short_lang),
            "updated_at": cached.cached_at,
        }

    raise HTTPException(status_code=404, detail="Commodity not found")


@router.post("/{commodity_id}/simulate-tick")
def simulate_price_tick(
    commodity_id: int,
    db: Session = Depends(get_db),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_current_user),
):
    """
    Dev utility: randomly nudge a commodity price ±3% to simulate live feed.
    """
    if not config.is_demo_controls_enabled():
        if not current_user or current_user.get("role") != "admin":
            raise HTTPException(
                status_code=403,
                detail="Demo controls are disabled; admin privileges required.",
            )
    c = db.query(models.Commodity).filter(models.Commodity.id == commodity_id).first()
    if c:
        c.previous_price = c.current_price
        factor = random.uniform(0.97, 1.03)
        c.current_price = round(c.current_price * factor, 2)
        c.updated_at = utc_now()
        db.commit()
        db.refresh(c)
        return _enrich(c)

    cached = db.query(models.MandiPriceCache).filter(
        (models.MandiPriceCache.commodity_id == commodity_id) |
        (models.MandiPriceCache.id == (commodity_id - 10000))
    ).first()
    if cached:
        cat_entry = find_catalog_entry(cached.commodity)
        cached.previous_price = cached.modal_price
        factor = random.uniform(0.97, 1.03)
        cached.modal_price = round(cached.modal_price * factor, 2)
        cached.cached_at = utc_now()
        db.commit()
        db.refresh(cached)
        diff = cached.modal_price - cached.previous_price
        pct = round((diff / cached.previous_price) * 100, 2)
        trend = "up" if diff > 0 else ("down" if diff < 0 else "stable")
        return {
            "id": commodity_id,
            "name": cached.commodity,
            "name_kannada": cat_entry.get("name_kannada") if cat_entry else None,
            "name_hindi": cat_entry.get("name_hindi") if cat_entry else None,
            "category": normalize_category(cached.category, cached.commodity),
            "unit": cached.unit or (cat_entry.get("unit") if cat_entry else "quintal"),
            "current_price": cached.modal_price,
            "previous_price": cached.previous_price,
            "min_price": cached.min_price,
            "max_price": cached.max_price,
            "market": cached.market or f"{cached.state} APMC",
            "state": cached.state,
            "trend": trend,
            "change_pct": pct,
            "by_products": cached.by_products if cached.by_products else (cat_entry.get("by_products", []) if cat_entry else []),
            "updated_at": cached.cached_at,
        }

    raise HTTPException(status_code=404, detail="Commodity not found")
