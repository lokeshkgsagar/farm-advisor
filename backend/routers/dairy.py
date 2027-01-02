"""
Animal Husbandry & Dairy Module Router — Pan-India Multi-State & Multilingual.
Covers:
1. Dairy milk procurement rate comparison (KMF Nandini, Amul, Sanchi, Vijaya, Verka, Saras, Gokul, Aavin, Milma, Sudha, Mother Dairy, etc.)
2. Weather-matched high-yield cow and buffalo breeds tailored to state & climate
3. Targeted feed & nutrition planner (dry vs lactating) with regional fodder tips
4. Breeding & sire semen selection guide
5. Livestock disease & behavior advisor with immediate first aid and voice link
6. State cattle markets & veterinary doctor directories
7. SQLite caching keyed by (state, language) with TTL for instant offline/repeated access
"""
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import math
import os
import re
from typing import Optional, List, Dict, Any, Union
import httpx
from fastapi import APIRouter, Body, Depends, Header, Query, HTTPException, UploadFile, File, Form
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session
from pydantic import BaseModel, ConfigDict, Field, field_validator

import config
from database import get_db, engine
import models
import language_config
from services.dairy_health_advisory import (
    MIN_INCENTIVE_SNF,
    compute_pour_incentive_status,
    evaluate_member_dairy_analytics,
)
from services.dairy_i18n import (
    localize_breed,
    localize_cattle_listing,
    localize_disease,
    localize_feed_plan,
    localize_location_label,
    localize_procurement_rate,
    localize_sire_guide,
    localize_vet_doctor,
)
from routers.auth import (
    _bearer_scheme,
    get_current_user,
    require_amcs_operator_or_api_key,
    require_role,
)

try:
    from zoneinfo import ZoneInfo

    IST_TZ = ZoneInfo("Asia/Kolkata")
except Exception:
    IST_TZ = timezone(timedelta(hours=5, minutes=30))


def _now_ist() -> datetime:
    return datetime.now(IST_TZ)


def _ist_month_bounds(ref_dt: Optional[datetime] = None) -> tuple[str, str, str, str]:
    """Return (current_month, today_str, month_start_str, next_month_start_str) in Asia/Kolkata."""
    now_ist = ref_dt or _now_ist()
    d = now_ist.date()
    month_start = d.replace(day=1)
    if month_start.month == 12:
        next_month = month_start.replace(year=month_start.year + 1, month=1, day=1)
    else:
        next_month = month_start.replace(month=month_start.month + 1, day=1)
    return (
        month_start.strftime("%Y-%m"),
        d.isoformat(),
        month_start.isoformat(),
        next_month.isoformat(),
    )

router = APIRouter(prefix="/api/dairy", tags=["dairy"])

CACHE_TTL_SECONDS = 3600  # 1 hour TTL for dairy data cache


# ============================================================================
# STATE RESOLUTION & NORMALIZATION
# ============================================================================

STATE_CENTROIDS = {
    "Madhya Pradesh": (22.7196, 75.8577),
    "Karnataka": (12.9716, 77.5946),
    "Maharashtra": (18.5204, 73.8567),
    "Telangana": (17.3850, 78.4867),
    "Andhra Pradesh": (16.3067, 80.4365),
    "Tamil Nadu": (11.0168, 76.9558),
    "Kerala": (10.5276, 76.2144),
    "Punjab": (30.9010, 75.8573),
    "Haryana": (29.6857, 76.9905),
    "Gujarat": (23.0225, 72.5714),
    "Rajasthan": (26.9124, 75.7873),
    "Uttar Pradesh": (26.8467, 80.9462),
    "Bihar": (25.5941, 85.1376),
    "West Bengal": (22.5726, 88.3639),
    "Odisha": (20.2961, 85.8245),
}

CITY_STATE_LOOKUP = {
    # Madhya Pradesh
    "indore": "Madhya Pradesh", "bhopal": "Madhya Pradesh", "ujjain": "Madhya Pradesh",
    "gwalior": "Madhya Pradesh", "jabalpur": "Madhya Pradesh", "dewas": "Madhya Pradesh",
    "sehore": "Madhya Pradesh", "khargone": "Madhya Pradesh", "khandwa": "Madhya Pradesh",
    "malwa": "Madhya Pradesh", "nimar": "Madhya Pradesh", "satna": "Madhya Pradesh",
    "rewa": "Madhya Pradesh", "sagar": "Madhya Pradesh", "ratlam": "Madhya Pradesh",
    # Karnataka
    "bengaluru": "Karnataka", "bangalore": "Karnataka", "shivamogga": "Karnataka",
    "shimoga": "Karnataka", "davanagere": "Karnataka", "mysuru": "Karnataka",
    "mysore": "Karnataka", "hassan": "Karnataka", "belagavi": "Karnataka",
    "belgaum": "Karnataka", "dharwad": "Karnataka", "hubli": "Karnataka",
    "kalaburagi": "Karnataka", "gulbarga": "Karnataka", "mangaluru": "Karnataka",
    "mangalore": "Karnataka", "tumakuru": "Karnataka", "mandya": "Karnataka",
    "chikkamagaluru": "Karnataka", "ballari": "Karnataka", "bellary": "Karnataka",
    "raichur": "Karnataka", "kolar": "Karnataka", "udupi": "Karnataka",
    "uttara kannada": "Karnataka", "sirsi": "Karnataka", "bagalkote": "Karnataka",
    "bagalkot": "Karnataka", "tiptur": "Karnataka", "channarayapatna": "Karnataka",
    "gokak": "Karnataka", "maddur": "Karnataka", "nanjangud": "Karnataka",
    "devanahalli": "Karnataka", "dakshina kannada": "Karnataka",
    "chikkaballapura": "Karnataka", "chikkaballapur": "Karnataka",
    "haveri": "Karnataka", "gadag": "Karnataka", "koppal": "Karnataka",
    "chitradurga": "Karnataka", "bidar": "Karnataka", "vijayapura": "Karnataka",
    "yadgir": "Karnataka", "chamarajanagar": "Karnataka", "ramanagara": "Karnataka",
    "kodagu": "Karnataka", "bengaluru rural": "Karnataka", "bengaluru urban": "Karnataka",
    "sagara": "Karnataka",
    # Telangana
    "hyderabad": "Telangana", "secunderabad": "Telangana", "rangareddy": "Telangana",
    "warangal": "Telangana", "karimnagar": "Telangana", "nalgonda": "Telangana",
    "khammam": "Telangana", "nizamabad": "Telangana", "mahabubnagar": "Telangana",
    # Andhra Pradesh
    "amaravati": "Andhra Pradesh", "vijayawada": "Andhra Pradesh",
    "visakhapatnam": "Andhra Pradesh", "vizag": "Andhra Pradesh", "guntur": "Andhra Pradesh",
    "ongole": "Andhra Pradesh", "tirupati": "Andhra Pradesh", "nellore": "Andhra Pradesh",
    "kurnool": "Andhra Pradesh", "kadapa": "Andhra Pradesh", "kakinada": "Andhra Pradesh",
    "rajahmundry": "Andhra Pradesh", "anantapur": "Andhra Pradesh",
    # Maharashtra
    "mumbai": "Maharashtra", "pune": "Maharashtra", "nashik": "Maharashtra",
    "nagpur": "Maharashtra", "kolhapur": "Maharashtra", "solapur": "Maharashtra",
    "ahmednagar": "Maharashtra", "satara": "Maharashtra", "sangli": "Maharashtra",
    "aurangabad": "Maharashtra", "chhatrapati sambhajinagar": "Maharashtra",
    "jalgaon": "Maharashtra", "amravati": "Maharashtra", "baramati": "Maharashtra",
    # Punjab
    "ludhiana": "Punjab", "amritsar": "Punjab", "jalandhar": "Punjab",
    "patiala": "Punjab", "bathinda": "Punjab", "mohali": "Punjab", "khanna": "Punjab",
    "jagraon": "Punjab",
    # Haryana
    "karnal": "Haryana", "hisar": "Haryana", "rohtak": "Haryana",
    "panipat": "Haryana", "ambala": "Haryana", "gurugram": "Haryana",
    "gurgaon": "Haryana", "faridabad": "Haryana", "sonipat": "Haryana", "sirsa": "Haryana",
    # Gujarat
    "ahmedabad": "Gujarat", "surat": "Gujarat", "vadodara": "Gujarat",
    "rajkot": "Gujarat", "anand": "Gujarat", "mehsana": "Gujarat",
    "bhavnagar": "Gujarat", "jamnagar": "Gujarat", "gandhinagar": "Gujarat",
    "banaskantha": "Gujarat", "kutch": "Gujarat",
    # Rajasthan
    "jaipur": "Rajasthan", "jodhpur": "Rajasthan", "udaipur": "Rajasthan",
    "kota": "Rajasthan", "bikaner": "Rajasthan", "ajmer": "Rajasthan",
    "alwar": "Rajasthan", "bhilwara": "Rajasthan", "pushkar": "Rajasthan",
    # Tamil Nadu
    "chennai": "Tamil Nadu", "coimbatore": "Tamil Nadu", "madurai": "Tamil Nadu",
    "salem": "Tamil Nadu", "tiruchirappalli": "Tamil Nadu", "trichy": "Tamil Nadu",
    "erode": "Tamil Nadu", "tirunelveli": "Tamil Nadu", "vellore": "Tamil Nadu",
    "pollachi": "Tamil Nadu", "thanjavur": "Tamil Nadu", "tiruppur": "Tamil Nadu", "kangayam": "Tamil Nadu",
    # Kerala
    "thiruvananthapuram": "Kerala", "trivandrum": "Kerala", "kochi": "Kerala",
    "cochin": "Kerala", "kozhikode": "Kerala", "calicut": "Kerala",
    "thrissur": "Kerala", "palakkad": "Kerala", "kollam": "Kerala", "kannur": "Kerala",
    # Uttar Pradesh
    "lucknow": "Uttar Pradesh", "kanpur": "Uttar Pradesh", "varanasi": "Uttar Pradesh",
    "agra": "Uttar Pradesh", "meerut": "Uttar Pradesh", "prayagraj": "Uttar Pradesh",
    "allahabad": "Uttar Pradesh", "bareilly": "Uttar Pradesh", "aligarh": "Uttar Pradesh",
    "gorakhpur": "Uttar Pradesh", "noida": "Uttar Pradesh",
    # Bihar
    "patna": "Bihar", "gaya": "Bihar", "bhagalpur": "Bihar",
    "muzaffarpur": "Bihar", "purnia": "Bihar", "sonepur": "Bihar",
    # West Bengal
    "kolkata": "West Bengal", "calcutta": "West Bengal", "howrah": "West Bengal",
    "hooghly": "West Bengal", "durgapur": "West Bengal", "asansol": "West Bengal",
    "siliguri": "West Bengal",
    # Odisha
    "bhubaneswar": "Odisha", "cuttack": "Odisha", "rourkela": "Odisha", "puri": "Odisha",
}


def _norm_lang(language: Optional[str]) -> str:
    """Normalizes any input language code or name to standard 2-letter or BCP-47."""
    if not language:
        return "en"
    clean = language.strip().lower()
    short = clean.split("-")[0]
    if short in ("kn", "hi", "te", "ta", "mr", "ml", "bn", "gu", "pa", "en"):
        return short
    for code, cfg in language_config.SUPPORTED_LANGUAGES.items():
        if clean in cfg.get("aliases", []):
            return str(cfg.get("short_code", "en"))
    return "en"


def _resolve_state(
    state: Optional[str] = None,
    district: Optional[str] = None,
    location_name: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
) -> str:
    """
    Robust Indian state resolver that accepts state name, district, location_name,
    or lat/lon coordinates.
    """
    # 1. Direct state name check
    if state and state.strip() and state.strip().lower() not in ("all", "india", "undefined", "null"):
        s = state.strip().lower()
        if "madhya" in s or s == "mp":
            return "Madhya Pradesh"
        if "telangana" in s or s == "ts" or s == "tg":
            return "Telangana"
        if "andhra" in s or s == "ap":
            return "Andhra Pradesh"
        if "maharashtra" in s or s == "mh":
            return "Maharashtra"
        if "punjab" in s or s == "pb":
            return "Punjab"
        if "haryana" in s or s == "hr":
            return "Haryana"
        if "gujarat" in s or s == "gj":
            return "Gujarat"
        if "uttar" in s or s == "up":
            return "Uttar Pradesh"
        if "tamil" in s or s == "tn":
            return "Tamil Nadu"
        if "rajasthan" in s or s == "rj":
            return "Rajasthan"
        if "kerala" in s or s == "kl":
            return "Kerala"
        if "karnataka" in s or s == "ka":
            return "Karnataka"
        if "bihar" in s or s == "br":
            return "Bihar"
        if "bengal" in s or s == "wb":
            return "West Bengal"
        if "odisha" in s or "orissa" in s:
            return "Odisha"
        return state.strip().title()

    # 2. Check location_name or district keywords
    text_to_check = f"{location_name or ''} {district or ''}".lower()
    for st_name in STATE_CENTROIDS:
        if st_name.lower() in text_to_check:
            return st_name
    if "mp" in text_to_check.split() or "m.p." in text_to_check:
        return "Madhya Pradesh"
    if "ts" in text_to_check.split() or "tg" in text_to_check:
        return "Telangana"
    if "ap" in text_to_check.split() or "a.p." in text_to_check:
        return "Andhra Pradesh"
    for city, st in CITY_STATE_LOOKUP.items():
        if city in text_to_check:
            return st

    # 3. Check coordinates against state centroids
    if lat is not None and lon is not None:
        best_state = "Karnataka"
        min_dist = float("inf")
        for st_name, (clat, clon) in STATE_CENTROIDS.items():
            dist = math.hypot(lat - clat, lon - clon)
            if dist < min_dist:
                min_dist = dist
                best_state = st_name
        return best_state

    return "Karnataka"


# ============================================================================
# SQLITE CACHING WITH TTL
# ============================================================================

def _cache_get(endpoint: str, state: str, language: str) -> Optional[Any]:
    """Retrieve unexpired cached JSON from dairy_cache."""
    cache_key = f"{endpoint}:{state}:{language}".lower()
    try:
        with engine.connect() as conn:
            row = conn.execute(
                text("SELECT data_json, expires_at FROM dairy_cache WHERE cache_key = :k"),
                {"k": cache_key}
            ).fetchone()
            if row and row[0]:
                exp = row[1]
                if isinstance(exp, str):
                    try:
                        exp = datetime.fromisoformat(exp)
                    except Exception:
                        exp = None
                if exp is None or exp > datetime.now(timezone.utc).replace(tzinfo=None):
                    return json.loads(row[0])
    except Exception:
        pass
    return None


def _cache_set(endpoint: str, state: str, language: str, data: Any, ttl_seconds: int = CACHE_TTL_SECONDS) -> None:
    """Write data to dairy_cache table with TTL."""
    cache_key = f"{endpoint}:{state}:{language}".lower()
    expires_at = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=ttl_seconds)
    data_json = json.dumps(data)
    try:
        with engine.begin() as conn:
            conn.execute(
                text("""
                    CREATE TABLE IF NOT EXISTS dairy_cache (
                        cache_key VARCHAR(150) PRIMARY KEY,
                        endpoint VARCHAR(50),
                        state VARCHAR(60),
                        language VARCHAR(20),
                        data_json TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        expires_at TIMESTAMP
                    )
                """)
            )
            conn.execute(
                text("""
                    INSERT INTO dairy_cache (cache_key, endpoint, state, language, data_json, expires_at)
                    VALUES (:k, :ep, :st, :lg, :dj, :exp)
                    ON CONFLICT(cache_key) DO UPDATE SET
                        data_json = :dj,
                        expires_at = :exp
                """),
                {
                    "k": cache_key,
                    "ep": endpoint,
                    "st": state,
                    "lg": language,
                    "dj": data_json,
                    "exp": expires_at if engine.dialect.name == "postgresql" else expires_at.isoformat(),
                }
            )
    except Exception:
        pass


# ============================================================================
# COMPREHENSIVE MULTI-STATE DAIRY PROFILES
# ============================================================================

STATE_DAIRY_PROFILES: Dict[str, Dict[str, Any]] = {
    "Madhya Pradesh": {
        "cooperative_name": "Sanchi (MPCDF)",
        "cooperative_banner": "Sanchi MPCDF Procurement Benchmark: ₹36.50/L Base Cow Milk (FAT 3.5% / SNF 8.5%) & ₹53.00/L Buffalo Milk (FAT 6.0% / SNF 9.0%)",
        "incentive_scheme": "MP Rajya Dairy Sahakari Protsahan",
        "govt_incentive": 0.0,
        "dairies": [
            {"dairy_name": "Sanchi (MPCDF)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 36.5, "fat_rate_factor": 4.2, "snf_rate_factor": 2.6, "govt_incentive": 0.0, "notes": "MPCDF Sanchi cooperative benchmark (Indore, Ujjain, Bhopal, Malwa)"},
            {"dairy_name": "Sanchi (MPCDF)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 53.0, "fat_rate_factor": 5.5, "snf_rate_factor": 3.0, "govt_incentive": 0.0, "notes": "MPCDF Sanchi high-fat buffalo milk rate"},
            {"dairy_name": "Amul (MP Procurement)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 36.0, "fat_rate_factor": 4.1, "snf_rate_factor": 2.5, "govt_incentive": 0.0, "notes": "Amul Malwa & Nimar village collection center"},
            {"dairy_name": "Mother Dairy", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 35.5, "fat_rate_factor": 4.0, "snf_rate_factor": 2.4, "govt_incentive": 0.0, "notes": "Direct farm-gate chilled procurement"},
            {"dairy_name": "Amul (MP Procurement)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 52.5, "fat_rate_factor": 5.4, "snf_rate_factor": 2.9, "govt_incentive": 0.0, "notes": "Bhadawari & Murrah high-fat milk incentive"},
        ],
        "recommended_breeds": ["Malvi", "Nimari", "Gir", "Murrah", "Bhadawari", "HF/Jersey Cross"],
        "fodder_tip": "Malwa & Nimar zone: Prioritize Berseem (winter green fodder), Jowar/Sorghum stover, Wheat bhusa, and Soybean straw with Mustard/Soybean oilcake.",
        "cattle_market_note": "Major weekly mandis: Sanwer (Indore), Ujjain, Dewas, Sehore & Khargone Nimar fair. Pashu Sanjeevini Helpline: 1962.",
        "sire_options": ["Gir Bull Semen", "Malvi Bull Semen", "Murrah Progeny Semen", "HF Cross Straws", "Jersey Cross Straws"],
        "seasonal_alerts": ["FMD (खुरपका-मुंहपका) vaccination due pre-monsoon", "Haemorrhagic Septicaemia (HS) alert in low-lying zones", "Lumpy Skin Disease (LSD) booster", "Summer heat stress cooling for crossbreds"],
    },
    "Karnataka": {
        "cooperative_name": "KMF Nandini",
        "cooperative_banner": "KMF Nandini Payout: ₹42.00/L Base + ₹5.00/L Ksheera Dhare DBT Bonus = ₹47.00/L Total Effective Cow Milk Payout",
        "incentive_scheme": "Ksheera Dhare Direct Benefit Transfer (₹5/L)",
        "govt_incentive": 5.0,
        "dairies": [
            {"dairy_name": "KMF Nandini (BAMUL/KMF)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 42.0, "fat_rate_factor": 4.5, "snf_rate_factor": 2.8, "govt_incentive": 5.0, "notes": "Karnataka Milk Federation standard rate + ₹5/L Ksheera Dhare direct subsidy"},
            {"dairy_name": "KMF Nandini (BAMUL/KMF)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 54.0, "fat_rate_factor": 5.8, "snf_rate_factor": 3.2, "govt_incentive": 5.0, "notes": "High-fat Murrah & Surti buffalo milk rate + ₹5/L subsidy"},
            {"dairy_name": "Dodla Dairy", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 38.0, "fat_rate_factor": 4.2, "snf_rate_factor": 2.6, "govt_incentive": 0.0, "notes": "Private dairy procurement (Kolar, Chikkaballapura, Tumakuru)"},
            {"dairy_name": "Heritage Foods", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 37.5, "fat_rate_factor": 4.1, "snf_rate_factor": 2.5, "govt_incentive": 0.0, "notes": "Commercial dairy collection center"},
            {"dairy_name": "Amul (Karnataka Procurement)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 38.5, "fat_rate_factor": 4.3, "snf_rate_factor": 2.7, "govt_incentive": 0.0, "notes": "North Karnataka / Belagavi border collection"},
        ],
        "recommended_breeds": ["Hallikar", "Malnad Gidda", "HF/Jersey Cross", "Deoni", "Khillari", "Amrithmahal", "Murrah", "Surti"],
        "fodder_tip": "Southern Dry / Malnad zone: Combine Ragi straw, Hybrid Napier (CO-4/CO-5), Maize green fodder, Sugarcane tops, Groundnut cake, and Nandini mineral mixture.",
        "cattle_market_note": "Famous markets: Mandya, Hassan, Tiptur, Shivamogga, Belagavi, Haveri cattle shandies. Pashu Sanjeevini Helpline: 1962.",
        "sire_options": ["Hallikar AI Straw (KAHBI)", "Malnad Gidda Semen", "Deoni Bull Semen", "Murrah Progeny Tested Semen", "HF High-Yield Semen"],
        "seasonal_alerts": ["FMD (ಕಾಲುಬಾಯಿ ಜ್ವರ) booster dose", "Anthrax vigilance in dry pasture regions", "Lumpy Skin Disease (ಚರ್ಮ ಗಂಟು ರೋಗ)", "Summer heat stress cooling for HF cross"],
    },
    "Telangana": {
        "cooperative_name": "Vijaya Dairy (TSDDC)",
        "cooperative_banner": "Vijaya Dairy (TSDDC) Payout: ₹37.00/L Base + ₹4.00/L State Incentive = ₹41.00/L Cow Milk Rate",
        "incentive_scheme": "Telangana State Vijaya Dairy Incentive (₹4/L)",
        "govt_incentive": 4.0,
        "dairies": [
            {"dairy_name": "Vijaya Dairy (TSDDC)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 37.0, "fat_rate_factor": 4.2, "snf_rate_factor": 2.6, "govt_incentive": 4.0, "notes": "TSDDC Vijaya cooperative + ₹4/L state incentive"},
            {"dairy_name": "Vijaya Dairy (TSDDC)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 55.0, "fat_rate_factor": 5.6, "snf_rate_factor": 3.1, "govt_incentive": 4.0, "notes": "Vijaya Buffalo milk rate + ₹4/L incentive"},
            {"dairy_name": "Heritage Foods", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 38.0, "fat_rate_factor": 4.3, "snf_rate_factor": 2.7, "govt_incentive": 0.0, "notes": "Hyderabad/Rangareddy private procurement"},
            {"dairy_name": "Dodla Dairy", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 54.5, "fat_rate_factor": 5.5, "snf_rate_factor": 3.0, "govt_incentive": 0.0, "notes": "Telangana chilling center rate"},
        ],
        "recommended_breeds": ["Ongole", "Murrah", "Poda Thurpu", "Deoni", "HF/Jersey Cross"],
        "fodder_tip": "Deccan plateau: Use Para grass, Super Napier, Sorghum (Jowar) stover, and Paddy straw with Groundnut/Cottonseed cake.",
        "cattle_market_note": "Hyderabad (Erragadda), Nalgonda, Karimnagar, Warangal cattle markets. Telangana Vet Helpline: 1962.",
        "sire_options": ["Ongole Bull Semen", "Murrah Frozen Semen", "Deoni Pure Semen", "Jersey Cross Semen"],
        "seasonal_alerts": ["FMD (గాలికుంటు వ్యాధి) vaccination", "HS & BQ monsoonal alerts", "Tick-borne theileriosis in crossbreds"],
    },
    "Andhra Pradesh": {
        "cooperative_name": "Vijaya Dairy (APDDCF) / Sangam",
        "cooperative_banner": "APDDCF / Sangam Benchmark: ₹37.50/L Cow Milk & ₹55.50/L Buffalo Milk Benchmark",
        "incentive_scheme": "AP Milk Producer Direct Procurement",
        "govt_incentive": 0.0,
        "dairies": [
            {"dairy_name": "Vijaya Dairy (APDDCF)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 37.5, "fat_rate_factor": 4.2, "snf_rate_factor": 2.6, "govt_incentive": 0.0, "notes": "AP cooperative milk union benchmark"},
            {"dairy_name": "Sangam Dairy (Guntur)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 55.5, "fat_rate_factor": 5.7, "snf_rate_factor": 3.1, "govt_incentive": 0.0, "notes": "Krishna/Guntur delta high-fat buffalo rate"},
            {"dairy_name": "Heritage Foods", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 38.0, "fat_rate_factor": 4.3, "snf_rate_factor": 2.7, "govt_incentive": 0.0, "notes": "Coastal & Rayalaseema procurement"},
            {"dairy_name": "Tirumala Dairy", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 55.0, "fat_rate_factor": 5.6, "snf_rate_factor": 3.0, "govt_incentive": 0.0, "notes": "Chittoor / Tirupati private dairy"},
        ],
        "recommended_breeds": ["Ongole", "Murrah", "Punganur", "Godavari Buffalo", "HF/Jersey Cross"],
        "fodder_tip": "Coastal / Rayalaseema zone: Super Napier, Hybrid Napier, Paddy straw, Blackgram/Greengram husk, and Cottonseed cake.",
        "cattle_market_note": "Guntur, Ongole, Vijayawada, Tirupati cattle shandies. AP Animal Husbandry: 1962.",
        "sire_options": ["Ongole Elite Bull Semen", "Punganur Preservation Semen", "High Genetic Merit Murrah", "HF Cross"],
        "seasonal_alerts": ["HS (గురక వ్యాధి) coastal delta alert", "FMD timely vaccination", "Mastitis care in high-yield cows"],
    },
    "Maharashtra": {
        "cooperative_name": "Mahanand / Gokul",
        "cooperative_banner": "Gokul & Mahanand Payout: ₹37.50/L Base + ₹5.00/L Maharashtra State Incentive = ₹42.50/L Cow Milk Rate",
        "incentive_scheme": "Maharashtra Cow Milk Subsidy (₹5/L)",
        "govt_incentive": 5.0,
        "dairies": [
            {"dairy_name": "Gokul (Kolhapur Union)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 37.5, "fat_rate_factor": 4.3, "snf_rate_factor": 2.7, "govt_incentive": 5.0, "notes": "Gokul cooperative + Maharashtra ₹5/L cow milk direct subsidy"},
            {"dairy_name": "Mahanand Dairy", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 36.5, "fat_rate_factor": 4.1, "snf_rate_factor": 2.6, "govt_incentive": 5.0, "notes": "State dairy federation rate + ₹5/L incentive"},
            {"dairy_name": "Chitale Dairy", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 57.0, "fat_rate_factor": 5.9, "snf_rate_factor": 3.2, "govt_incentive": 0.0, "notes": "Western Maharashtra premium buffalo procurement"},
            {"dairy_name": "Warana Dairy", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 37.0, "fat_rate_factor": 4.2, "snf_rate_factor": 2.6, "govt_incentive": 5.0, "notes": "Kolhapur/Sangli cooperative + subsidy"},
        ],
        "recommended_breeds": ["Khillari", "Deoni", "Red Kandhari", "Dangi", "Pandharpuri Buffalo", "HF Cross", "Jersey Cross"],
        "fodder_tip": "Western Maharashtra & Marathwada: Lucerne (मेथी घास), Sugarcane tops, Jowar kadbi, Maize silage, and Cottonseed cake.",
        "cattle_market_note": "Baramati, Ghoti (Nashik), Loni (Ahmednagar), Kolhapur cattle bazaars. Maharashtra Helpline: 1962.",
        "sire_options": ["Pandharpuri Buffalo Semen", "Khillari Bull Straws", "Deoni Bull Straws", "High EBV HF Cross"],
        "seasonal_alerts": ["FMD (लाळ्या खुरकूत) vaccination schedule", "Lumpy Skin Disease (LSD) booster", "Black Quarter (एकटांग्या) in humid soils"],
    },
    "Gujarat": {
        "cooperative_name": "Amul (GCMMF)",
        "cooperative_banner": "Amul (GCMMF) / Banas Benchmark: ₹38.50/L Cow Milk & ₹56.50/L Buffalo Milk (Jaffarabadi/Mehsana)",
        "incentive_scheme": "GCMMF Cooperative Dividend & Patronage",
        "govt_incentive": 0.0,
        "dairies": [
            {"dairy_name": "Amul (GCMMF Anand)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 38.5, "fat_rate_factor": 4.4, "snf_rate_factor": 2.8, "govt_incentive": 0.0, "notes": "GCMMF village society standard payout"},
            {"dairy_name": "Amul (GCMMF Anand)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 56.5, "fat_rate_factor": 5.9, "snf_rate_factor": 3.2, "govt_incentive": 0.0, "notes": "High-fat Mehsana & Jaffarabadi rate"},
            {"dairy_name": "Banas Dairy (Palanpur)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 38.2, "fat_rate_factor": 4.3, "snf_rate_factor": 2.7, "govt_incentive": 0.0, "notes": "North Gujarat largest cooperative union"},
            {"dairy_name": "Dudhsagar Dairy (Mehsana)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 56.0, "fat_rate_factor": 5.8, "snf_rate_factor": 3.1, "govt_incentive": 0.0, "notes": "Mehsana buffalo procurement benchmark"},
        ],
        "recommended_breeds": ["Gir", "Kankrej", "Jaffarabadi", "Mehsana", "Banni", "HF/Jersey Cross"],
        "fodder_tip": "Saurashtra / North Gujarat: Lucerne (Alfalfa), Bajra/Jowar green fodder, Groundnut haulms, Cottonseed cake, and Amul Dan.",
        "cattle_market_note": "Anand, Mehsana, Bhavnagar, Jasdan (Rajkot) cattle markets. Gujarat Pashupalan Helpline: 1962.",
        "sire_options": ["Pure Gir Bull Semen (NDDB / SAG)", "Kankrej Bull Semen", "Mehsana High-Fat Semen", "Jaffarabadi Semen"],
        "seasonal_alerts": ["FMD (ખરવા-મોવાસા) vaccination", "Brucellosis control in breeding herds", "LSD prevention in Kutch/Saurashtra"],
    },
    "Punjab": {
        "cooperative_name": "Verka (Milkfed Punjab)",
        "cooperative_banner": "Verka (Milkfed Punjab) Benchmark: ₹39.00/L Cow Milk & ₹57.50/L Murrah Buffalo Milk",
        "incentive_scheme": "Punjab State Cooperative Dividend",
        "govt_incentive": 0.0,
        "dairies": [
            {"dairy_name": "Verka (Milkfed Punjab)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 39.0, "fat_rate_factor": 4.5, "snf_rate_factor": 2.8, "govt_incentive": 0.0, "notes": "Milkfed Verka cooperative procurement rate"},
            {"dairy_name": "Verka (Milkfed Punjab)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 57.5, "fat_rate_factor": 6.0, "snf_rate_factor": 3.3, "govt_incentive": 0.0, "notes": "Murrah and Nili-Ravi high-fat milk procurement"},
            {"dairy_name": "Nestle (Moga Procurement)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 38.5, "fat_rate_factor": 4.4, "snf_rate_factor": 2.7, "govt_incentive": 0.0, "notes": "Moga/Ludhiana commercial farm-gate collection"},
        ],
        "recommended_breeds": ["Sahiwal", "Murrah", "Nili-Ravi", "HF/Jersey Cross"],
        "fodder_tip": "Indo-Gangetic plains: Berseem (winter), Oats, Maize silage, Wheat bhusa, Mustard cake, and balanced mineral mixture.",
        "cattle_market_note": "Jagraon (Ludhiana), Khanna, Vallah (Amritsar) cattle fairs. Punjab Animal Husbandry: 1962.",
        "sire_options": ["Progeny-Tested Sahiwal Semen", "Elite Murrah Bull Semen", "Nili-Ravi Buffalo Semen", "HF Semen"],
        "seasonal_alerts": ["HS (ਗਲਘੋਟੂ) timely monsoon vaccination", "FMD (ਮੂੰਹ-ਖੁਰ) vaccine", "Winter calf pneumonia management"],
    },
    "Haryana": {
        "cooperative_name": "Vita (Haryana Dairy)",
        "cooperative_banner": "Vita (Haryana Dairy) Benchmark: ₹38.50/L Cow Milk & ₹57.00/L Murrah Buffalo Milk",
        "incentive_scheme": "Haryana Dugdh Utpadak Protsahan",
        "govt_incentive": 0.0,
        "dairies": [
            {"dairy_name": "Vita (Haryana Dairy Federation)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 38.5, "fat_rate_factor": 4.4, "snf_rate_factor": 2.7, "govt_incentive": 0.0, "notes": "Haryana cooperative federation rate"},
            {"dairy_name": "Vita (Haryana Dairy Federation)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 57.0, "fat_rate_factor": 5.9, "snf_rate_factor": 3.2, "govt_incentive": 0.0, "notes": "Murrah heartland buffalo milk benchmark"},
        ],
        "recommended_breeds": ["Sahiwal", "Murrah", "Hariana", "HF/Jersey Cross"],
        "fodder_tip": "Murrah belt: Berseem, Jowar/Bajra, Maize silage, Wheat bhusa, Mustard cake, and Vita mineral mixture.",
        "cattle_market_note": "Karnal, Rohtak, Hisar, Jhajjar Murrah trade mandis. Haryana Vet Helpline: 1962.",
        "sire_options": ["Central Frozen Semen Station Murrah Semen", "Hariana Dual-Purpose Semen", "Sahiwal Semen"],
        "seasonal_alerts": ["FMD (खुरपका) booster", "Haemorrhagic Septicaemia (गलघोंटू) prevention", "Heat stress alleviation in lactating Murrah"],
    },
    "Rajasthan": {
        "cooperative_name": "RCDF Saras",
        "cooperative_banner": "RCDF Saras Payout: ₹37.00/L Base + ₹5.00/L Mukhyamantri Sambal Bonus = ₹42.00/L Cow Milk Rate",
        "incentive_scheme": "Mukhyamantri Dugdh Utpadak Sambal Yojana (₹5/L)",
        "govt_incentive": 5.0,
        "dairies": [
            {"dairy_name": "Saras (RCDF Jaipur)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 37.0, "fat_rate_factor": 4.2, "snf_rate_factor": 2.6, "govt_incentive": 5.0, "notes": "RCDF Saras cooperative + ₹5/L Sambal subsidy directly to bank"},
            {"dairy_name": "Saras (RCDF Jaipur)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 54.0, "fat_rate_factor": 5.6, "snf_rate_factor": 3.0, "govt_incentive": 5.0, "notes": "Murrah buffalo procurement + ₹5/L Sambal subsidy"},
            {"dairy_name": "Amul (Rajasthan Procurement)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 37.5, "fat_rate_factor": 4.2, "snf_rate_factor": 2.6, "govt_incentive": 0.0, "notes": "Alwar/Bharatpur collection center"},
        ],
        "recommended_breeds": ["Rathi", "Tharparkar", "Gir", "Red Sindhi", "Nagori", "Murrah"],
        "fodder_tip": "Arid / Semi-arid zone: Bajra kadbi, Sevah grass, Guar korma, Groundnut haulms, Mustard cake, and salt supplementation.",
        "cattle_market_note": "Pushkar fair, Nagaur fair, Tilwara (Barmer), Jaipur cattle mandis. Rajasthan Animal Care: 1962.",
        "sire_options": ["Tharparkar Desert Semen", "Rathi Pure Bull Semen", "Gir Semen", "Murrah Buffalo Semen"],
        "seasonal_alerts": ["Lumpy Skin Disease (LSD) vigil", "Enterotoxaemia & FMD immunization", "Extreme summer dehydration precautions"],
    },
    "Tamil Nadu": {
        "cooperative_name": "Aavin (TCMPF)",
        "cooperative_banner": "Aavin (TCMPF) Payout: ₹38.00/L Base + ₹3.00/L State Procurement Bonus = ₹41.00/L Cow Milk Rate",
        "incentive_scheme": "Tamil Nadu Dairy Farmers Incentive (₹3/L)",
        "govt_incentive": 3.0,
        "dairies": [
            {"dairy_name": "Aavin (TCMPF)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 38.0, "fat_rate_factor": 4.2, "snf_rate_factor": 2.7, "govt_incentive": 3.0, "notes": "Aavin cooperative society + ₹3/L state bonus"},
            {"dairy_name": "Aavin (TCMPF)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 54.0, "fat_rate_factor": 5.5, "snf_rate_factor": 3.0, "govt_incentive": 3.0, "notes": "Murrah & Toda buffalo milk rate + ₹3/L bonus"},
            {"dairy_name": "Hatsun (Arokya)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 37.5, "fat_rate_factor": 4.2, "snf_rate_factor": 2.6, "govt_incentive": 0.0, "notes": "Salem / Coimbatore private collection"},
        ],
        "recommended_breeds": ["Kangayam", "Umblachery", "Bargur", "Alambadi", "Murrah", "HF Cross", "Jersey Cross"],
        "fodder_tip": "Southern zone: CO-4 / CO-5 Cumbu Napier, Cholam (Sorghum), Paddy straw, Groundnut cake, and Aavin mineral mixture.",
        "cattle_market_note": "Pollachi, Erode, Manapparai, Anthiyur cattle shandies. Tamil Nadu Animal Husbandry: 1962.",
        "sire_options": ["Kangayam Bull Semen", "Jersey Cross Elite Semen", "Murrah Semen Straws"],
        "seasonal_alerts": ["FMD (கோமாரி நோய்) vaccination", "Anthrax precautions in dry grazing lands", "Black Quarter (அடைப்பான்) alert"],
    },
    "Kerala": {
        "cooperative_name": "Milma (KCMMF)",
        "cooperative_banner": "Milma (KCMMF) Payout: ₹40.50/L Base + ₹4.00/L Local Body Milk Subsidy = ₹44.50/L Cow Milk Rate",
        "incentive_scheme": "Kerala Local Self Govt Dairy Subsidy",
        "govt_incentive": 4.0,
        "dairies": [
            {"dairy_name": "Milma (KCMMF)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 40.5, "fat_rate_factor": 4.4, "snf_rate_factor": 2.8, "govt_incentive": 4.0, "notes": "Milma cooperative societies + panchayat subsidy"},
            {"dairy_name": "Milma (KCMMF)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 56.0, "fat_rate_factor": 5.7, "snf_rate_factor": 3.1, "govt_incentive": 4.0, "notes": "Milma high-fat buffalo procurement"},
        ],
        "recommended_breeds": ["Vechur", "Kasaragod Dwarf", "Sunandini", "Malabari", "Murrah"],
        "fodder_tip": "High-rainfall zone: Hybrid Napier, Guinea grass, Paddy straw, Coconut cake, and Milma balanced feed.",
        "cattle_market_note": "Chalakkudy, Vandanmedu, Kuzhalmannam (Palakkad) cattle markets. Kerala Vet Helpline: 1962.",
        "sire_options": ["Sunandini Cross Semen (KLDB Mattupetty)", "Jersey Semen", "Murrah Semen"],
        "seasonal_alerts": ["Mastitis (അകിടുവീക്കം) high-humidity risk", "FMD (കുളമ്പുരോഗം) alert", "Foot rot during monsoon rains"],
    },
    "Uttar Pradesh": {
        "cooperative_name": "Parag (PCDF)",
        "cooperative_banner": "Parag (PCDF) / Mother Dairy Benchmark: ₹36.50/L Cow Milk & ₹54.00/L Buffalo Milk",
        "incentive_scheme": "Gokul Puraskar / PCDF Scheme",
        "govt_incentive": 0.0,
        "dairies": [
            {"dairy_name": "Parag (PCDF Lucknow)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 36.5, "fat_rate_factor": 4.1, "snf_rate_factor": 2.5, "govt_incentive": 0.0, "notes": "UP Pradeshik Cooperative Dairy Federation benchmark"},
            {"dairy_name": "Parag (PCDF Lucknow)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 54.0, "fat_rate_factor": 5.6, "snf_rate_factor": 3.0, "govt_incentive": 0.0, "notes": "Bhadawari & Murrah buffalo procurement"},
            {"dairy_name": "Mother Dairy / Amul (UP)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 37.0, "fat_rate_factor": 4.2, "snf_rate_factor": 2.6, "govt_incentive": 0.0, "notes": "Western UP & Lucknow chilling centers"},
        ],
        "recommended_breeds": ["Sahiwal", "Gangatiri", "Ponwar", "Murrah", "Bhadawari", "HF Cross"],
        "fodder_tip": "Gangetic plains: Berseem, Green Sorghum, Wheat bhusa, Mustard cake, and Sugarcane tops.",
        "cattle_market_note": "Bateshwar Fair (Agra), Meerut, Lucknow, Varanasi cattle mandis. UP Animal Health: 1962.",
        "sire_options": ["Sahiwal Progeny Semen", "Bhadawari High-Fat Buffalo Semen", "Murrah Semen", "HF Cross"],
        "seasonal_alerts": ["HS (गलघोंटू) pre-monsoon vaccination", "BQ (लंगड़ा बुखार) alert", "FMD immunizations"],
    },
    "Bihar": {
        "cooperative_name": "Sudha (COMFED)",
        "cooperative_banner": "Sudha (COMFED) Payout: ₹36.00/L Base + ₹2.00/L State Milk Bonus = ₹38.00/L Cow Milk Rate",
        "incentive_scheme": "Bihar Rajya Dugdh Protsahan (₹2/L)",
        "govt_incentive": 2.0,
        "dairies": [
            {"dairy_name": "Sudha (COMFED Patna)", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 36.0, "fat_rate_factor": 4.1, "snf_rate_factor": 2.5, "govt_incentive": 2.0, "notes": "COMFED Sudha cooperative + ₹2/L state bonus"},
            {"dairy_name": "Sudha (COMFED Patna)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 53.5, "fat_rate_factor": 5.5, "snf_rate_factor": 3.0, "govt_incentive": 2.0, "notes": "Sudha high-fat buffalo milk collection"},
        ],
        "recommended_breeds": ["Bachaur", "Sahiwal", "Murrah", "Diara Buffalo", "HF Cross"],
        "fodder_tip": "Middle Gangetic plains: Maize stover, Berseem, Oat grass, Paddy straw, Mustard oilcake, and Sudha Dan.",
        "cattle_market_note": "Sonepur Cattle Fair (Asia's largest), Bihta, Muzaffarpur cattle mandis. Bihar Vet Helpline: 1962.",
        "sire_options": ["Bachaur Preservation Semen", "Sahiwal Semen", "Murrah Buffalo Semen"],
        "seasonal_alerts": ["HS (गलघोंटू) post-flood vigilance", "FMD vaccination", "Foot rot care during floods"],
    },
    "West Bengal": {
        "cooperative_name": "Mother Dairy Calcutta / Benmilk",
        "cooperative_banner": "Benmilk & Mother Dairy Calcutta Benchmark: ₹36.00/L Cow Milk & ₹53.00/L Buffalo Milk",
        "incentive_scheme": "Paschim Banga Dairy Producer Support",
        "govt_incentive": 0.0,
        "dairies": [
            {"dairy_name": "Mother Dairy Calcutta", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 36.0, "fat_rate_factor": 4.1, "snf_rate_factor": 2.5, "govt_incentive": 0.0, "notes": "Kolkata & districts chilling center procurement"},
            {"dairy_name": "Benmilk (WBSCDF)", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 53.0, "fat_rate_factor": 5.4, "snf_rate_factor": 2.9, "govt_incentive": 0.0, "notes": "West Bengal state cooperative dairy federation"},
        ],
        "recommended_breeds": ["Siri", "Bengal Indigenous", "Sahiwal", "Murrah", "HF Cross"],
        "fodder_tip": "Deltaic plain: Hybrid Napier, Paddy straw, Mustard cake, Wheat bran, and mineral mixture.",
        "cattle_market_note": "Beldanga (Murshidabad), Panagarh, Siliguri cattle markets. WB Animal Resource Helpline: 1962.",
        "sire_options": ["Sahiwal Progeny Semen", "Jersey Cross Semen", "Murrah Semen"],
        "seasonal_alerts": ["FMD (খুরপাকা) vaccination", "HS & Liver fluke prevention in waterlogged fields"],
    },
}

# Generic fallback profile for any other Indian state/UT
DEFAULT_STATE_PROFILE: Dict[str, Any] = {
    "cooperative_name": "State Dairy Cooperative Federation",
    "cooperative_banner": "Regional Dairy Cooperative Benchmark: ₹37.00/L Base Cow Milk & ₹54.00/L Buffalo Milk",
    "incentive_scheme": "State Dairy Promotion Benchmark",
    "govt_incentive": 0.0,
    "dairies": [
        {"dairy_name": "State Cooperative Union", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 37.0, "fat_rate_factor": 4.2, "snf_rate_factor": 2.6, "govt_incentive": 0.0, "notes": "State dairy cooperative benchmark"},
        {"dairy_name": "State Cooperative Union", "milk_type": "Buffalo", "base_fat_pct": 6.0, "base_snf_pct": 9.0, "rate_per_litre": 54.0, "fat_rate_factor": 5.6, "snf_rate_factor": 3.0, "govt_incentive": 0.0, "notes": "State buffalo milk benchmark"},
        {"dairy_name": "National Dairy Network", "milk_type": "Cow", "base_fat_pct": 3.5, "base_snf_pct": 8.5, "rate_per_litre": 36.5, "fat_rate_factor": 4.1, "snf_rate_factor": 2.5, "govt_incentive": 0.0, "notes": "Chilled milk collection center"},
    ],
    "recommended_breeds": ["Gir", "Sahiwal", "Murrah", "HF Cross", "Jersey Cross"],
    "fodder_tip": "Balanced ration: 25-30 kg green fodder (Napier/Maize/Berseem), 5-7 kg dry straw, 3-5 kg cattle feed concentrate, and 50g mineral mixture daily.",
    "cattle_market_note": "District headquarters APMC and weekly cattle bazars. Pan-India Pashu Sanjeevini Helpline: 1962.",
    "sire_options": ["High Genetic Merit Sahiwal", "Murrah Semen Straws", "HF Cross Semen"],
    "seasonal_alerts": ["FMD biannual vaccination", "HS & BQ monsoonal alerts", "Seasonal heat stress management"],
}


# ============================================================================
# MULTILINGUAL DICTIONARY FOR DAIRY TERMS
# ============================================================================

DAIRY_I18N: Dict[str, Dict[str, str]] = {
    "optimal_climate": {
        "en": "Optimal Climate", "hi": "उत्कृष्ट जलवायु", "kn": "ಅತ್ಯುತ್ತಮ ವಾತಾವರಣ",
        "te": "అనుకూల వాతావరణం", "ta": "ஏற்ற காலநிலை", "mr": "अनुकूल हवामान",
        "ml": "അനുയോജ്യമായ കാലാവസ്ഥ", "bn": "অনুকূল আবহাওয়া", "gu": "શ્રેષ્ઠ આબોહવા", "pa": "ਅਨੁਕੂਲ ਮੌਸਮ"
    },
    "moderate_tolerance": {
        "en": "Moderate Tolerance", "hi": "मध्यम सहनशीलता", "kn": "ಮಧ್ಯಮ ಸಹಿಷ್ಣುತೆ",
        "te": "మధ్యస్థ సహనశీలత", "ta": "மிதமான தாங்கும் திறன்", "mr": "मध्यम सहनशीलता",
        "ml": "മിതമായ സഹിഷ്ണുത", "bn": "মাঝারি সহনশীলতা", "gu": "મધ્યમ સહિષ્ણુતા", "pa": "ਦਰਮਿਆਨੀ ਸਹਿਣਸ਼ੀਲਤਾ"
    },
    "heat_stress": {
        "en": "Caution: Heat Stress", "hi": "चेतावनी: अत्यधिक ताप तनाव", "kn": "ಎಚ್ಚರಿಕೆ: ತಾಪಮಾನದ ಒತ್ತಡ",
        "te": "హెచ్చరిక: వేడి ఒత్తిడి", "ta": "எச்சரிக்கை: வெப்ப அழுத்தம்", "mr": "सावधान: उष्णतेचा ताण",
        "ml": "മുന്നറിയിപ്പ്: ഉഷ്ണ സമ്മർദ്ദം", "bn": "সতর্কতা: তাপের চাপ", "gu": "ચેતવણી: ગરમીનો તણાવ", "pa": "ਚੇਤਾਵਨੀ: ਗਰਮੀ ਦਾ ਤਣਾਅ"
    },
    "cooling_standard": {
        "en": "Standard shelter and good ventilation are sufficient.",
        "hi": "मानक आश्रय और अच्छा वेंटिलेशन पर्याप्त है।",
        "kn": "ಸಾಮಾನ್ಯ ಕೊಟ್ಟಿಗೆ ಆಶ್ರಯ ಮತ್ತು ಉತ್ತಮ ಗಾಳಿ ಬೆಳಕು ಸಾಕು.",
        "te": "సాధారణ షెడ్డు మరియు మంచి గాలి ప్రసరణ సరిపోతుంది.",
        "ta": "சாதாரண கொட்டகை மற்றும் நல்ல காற்றோட்டம் போதுமானது.",
        "mr": "साधे गोठ्याचे छप्पर आणि उत्तम वायुवीजन पुरेसे आहे.",
        "ml": "സാധാരണ തൊഴുത്തും വായുസഞ്ചാരവും മതിയാകും.",
        "bn": "সাধারণ শেড ও বাতাস চলাচল যথেষ্ট।",
        "gu": "સામાન્ય ગમાણ અને યોગ્ય હવા-ઉજાસ પૂરતો છે.",
        "pa": "ਸਧਾਰਨ ਸ਼ੈੱਡ ਅਤੇ ਹਵਾਦਾਰ ਪ੍ਰਬੰਧ ਕਾਫ਼ੀ ਹਨ।"
    },
    "cooling_moderate": {
        "en": "Ensure evening bathing, adequate green fodder, and shaded loafing area.",
        "hi": "शाम को नहलाएं, पर्याप्त हरा चारा और छायादार स्थान सुनिश्चित करें।",
        "kn": "ಸಂಜೆ ಸ್ನಾನ ಮಾಡಿಸಿ, ಸಾಕಷ್ಟು ಹಸಿರು ಮೇವು ಮತ್ತು ನೆರಳಿನ ವ್ಯವಸ್ಥೆ ಒದಗಿಸಿ.",
        "te": "సాయంత్రం స్నానం చేయించండి, తగినంత పచ్చి గడ్డి మరియు నీడ అందించండి.",
        "ta": "மாலை குளிப்பாட்டவும், போதுமான பசுந்தீவனம் மற்றும் நிழல் தரவும்.",
        "mr": "संध्याकाळी आंघोळ घाला, मुबलक हिरवा चारा व सावली द्या.",
        "ml": "വൈകുന്നേരം കുളിപ്പിക്കുക, ആവശ്യത്തിന് പച്ചപ്പുല്ലും തണലും നൽകുക.",
        "bn": "সন্ধ্যায় স্নান করান, পর্যাপ্ত সবুজ ঘাস ও ছায়াযুক্ত স্থান দিন।",
        "gu": "સાંજે નવડાવો, પૂરતો લીલો ચારો અને છાંયડાની વ્યવસ્થા કરો.",
        "pa": "ਸ਼ਾਮ ਨੂੰ ਨੁਹਾਓ, ਕਾਫ਼ੀ ਹਰਾ ਚਾਰਾ ਅਤੇ ਛਾਂ ਦਾ ਪ੍ਰਬੰਧ ਕਰੋ।"
    },
    "cooling_stress": {
        "en": "High heat stress! Provide ceiling fans, water misting, shaded sheds, and cold drinking water.",
        "hi": "उच्च ताप तनाव! पंखे, पानी का छिड़काव, ठंडे पेयजल और छाया की व्यवस्था करें।",
        "kn": "ಅಧಿಕ ತಾಪಮಾನ! ಫ್ಯಾನ್, ನೀರಿನ ಸಿಂಪಡಣೆ, ತಂಪಾದ ನೀರು ಮತ್ತು ನೆರಳು ಒದಗಿಸಿ.",
        "te": "అధిక వేడి! ఫ్యాన్లు, నీటి తుంపర్లు, చల్లని నీరు మరియు మంచి నీడ కల్పించండి.",
        "ta": "அதிக வெப்ப அழுத்தம்! மின்விசிறி, தண்ணீர் தெளிப்பான், குளிர்ந்த நீர் வழங்கவும்.",
        "mr": "तीव्र उष्णता ताण! पंखे, पाण्याचे फवारे, थंड पाणी व सावलीची व्यवस्था करा.",
        "ml": "കടുത്ത ചൂട്! ഫാനുകൾ, വാട്ടർ സ്പ്രേ, തണുത്ത കുടിവെള്ളം, തണൽ നൽകുക.",
        "bn": "তীব্র গরমের চাপ! ফ্যান, জলের স্প্রে, ঠান্ডা পানীয় জল ও ছায়া দিন।",
        "gu": "તીવ્ર ગરમીનો તણાવ! પંખા, પાણીનો છંટકાવ, ઠંડુ પાણી અને છાંયડો આપો.",
        "pa": "ਵੱਧ ਗਰਮੀ ਦਾ ਤਣਾਅ! ਪੱਖੇ, ਪਾਣੀ ਦਾ ਛਿੜਕਾਅ, ਠੰਢਾ ਪਾਣੀ ਅਤੇ ਛਾਂ ਦਿਓ।"
    },
    "voice_prompt_template": {
        "en": "Tell me about care, high milk yield and disease prevention for {breed} cattle.",
        "hi": "{breed} गाय/भैंस के उचित पालन-पोषण, दूध उत्पादन और रोग रोकथाम की जानकारी दें।",
        "kn": "{breed} ಹಸು/ಎಮ್ಮೆ ಸಾಕಣೆ, ಅಧಿಕ ಹಾಲು ಉತ್ಪಾದನೆ ಮತ್ತು ರೋಗ ತಡೆಗಟ್ಟುವಿಕೆ ಬಗ್ಗೆ ತಿಳಿಸಿ.",
        "te": "{breed} ఆవు/గేదె పోషణ, పాల దిగుబడి మరియు వ్యాధి నివారణ వివరాలు తెలపండి.",
        "ta": "{breed} மாடு/எருமை வளர்ப்பு, பால் உற்பத்தி மற்றும் நோய் தடுப்பு முறை சொல்லுங்கள்.",
        "mr": "{breed} गाय/म्हैस पालन, दूध उत्पादन व रोग प्रतिबंधक उपायांची माहिती सांगा.",
        "ml": "{breed} പശു/എരുമ വളർത്തൽ, പാൽ ഉൽപ്പാദനം, രോഗപ്രതിരോധം എന്നിവയെക്കുറിച്ച് പറയുക.",
        "bn": "{breed} গরু/মহিষ পালন, দুধ উৎপাদন ও রোগ প্রতিরোধ সম্পর্কে বলুন।",
        "gu": "{breed} ગાય/ભેંસ પાલન, દૂધ ઉત્પાદન અને રોગ નિયંત્રણ વિશે જણાવો.",
        "pa": "{breed} ਗਾਂ/ਮੱਝ ਪਾਲਣ, ਦੁੱਧ ਉਤਪਾਦਨ ਅਤੇ ਬਿਮਾਰੀ ਰੋਕਥਾਮ ਬਾਰੇ ਦੱਸੋ।"
    },
}


def _t(key: str, lang: str, **kwargs) -> str:
    """Helper to fetch localized string with optional formatting."""
    d = DAIRY_I18N.get(key, {})
    tmpl = d.get(lang) or d.get("en") or key
    if kwargs:
        try:
            return tmpl.format(**kwargs)
        except Exception:
            return tmpl
    return tmpl


# ============================================================================
# REQUEST MODELS
# ============================================================================

class RateCalculateRequest(BaseModel):
    milk_type: str = "Cow"  # "Cow" or "Buffalo"
    fat_pct: float = 3.5
    snf_pct: float = 8.5
    quantity_litres: float = 10.0
    state: Optional[str] = None
    district: Optional[str] = None
    location_name: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    language: Optional[str] = None


class VetDoctorCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    doctor_type: str = Field(..., min_length=1, max_length=50)  # "Local Cow Doctor" or "Veterinary Doctor"
    specialization: Optional[str] = Field(None, max_length=200)
    phone: str = Field(..., min_length=3, max_length=50)
    location: str = Field(..., min_length=1, max_length=150)
    availability: Optional[str] = Field(None, max_length=150)
    emergency_available: bool = False
    registration_number: Optional[str] = Field(None, max_length=120)

    @field_validator("name", "doctor_type", "phone", "location")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace")
        return cleaned

    @field_validator("registration_number")
    @classmethod
    def strip_registration_number(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class VetDoctorOut(BaseModel):
    id: int
    name: str
    doctor_type: str
    specialization: Optional[str] = None
    phone: str
    location: str
    availability: Optional[str] = None
    emergency_available: bool
    verification_status: str = "approved"
    registration_number: Optional[str] = None
    submitted_by_user_id: Optional[int] = None
    verified_by_admin: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class CattleListingCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    breed: str = Field(..., min_length=1, max_length=100)
    animal_type: str = Field(..., min_length=1, max_length=30)  # "Cow", "Buffalo", "Heifer", "Calf"
    price_inr: float = Field(..., ge=0)
    milk_yield_liters_per_day: float = Field(0.0, ge=0)
    age_years: float = Field(0.0, ge=0)
    location: str = Field(..., min_length=1, max_length=150)
    owner_name: str = Field(..., min_length=1, max_length=150)
    owner_phone: str = Field(..., min_length=3, max_length=50)
    description: Optional[str] = None

    @field_validator("title", "breed", "animal_type", "location", "owner_name", "owner_phone")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace")
        return cleaned


class CattleListingOut(BaseModel):
    id: int
    title: str
    breed: str
    animal_type: str
    price_inr: float
    milk_yield_liters_per_day: float
    age_years: float
    location: str
    owner_name: str
    owner_phone: str
    description: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ============================================================================
# LOCALIZATION & COMPACT ADVISORY HELPERS
# ============================================================================

STATE_NAMES_LOCALIZED: Dict[str, Dict[str, str]] = {
    "Madhya Pradesh": {"hi": "मध्य प्रदेश", "mr": "मध्य प्रदेश", "kn": "ಮಧ್ಯಪ್ರದೇಶ", "te": "మధ్యప్రదేశ్", "ta": "மத்தியப் பிரதேசம்"},
    "Karnataka": {"hi": "कर्नाटक", "mr": "कर्नाटक", "kn": "ಕರ್ನಾಟಕ", "te": "కర్ణాటక", "ta": "கர்நாடகா"},
    "Telangana": {"hi": "तेलंगाना", "mr": "तेलंगणा", "kn": "ತೆಲಂಗಾಣ", "te": "తెలంగాణ", "ta": "தெலங்கானா"},
    "Andhra Pradesh": {"hi": "आंध्र प्रदेश", "mr": "आंध्र प्रदेश", "kn": "ಆಂಧ್ರಪ್ರದೇಶ", "te": "ఆంధ్రప్రదేశ్", "ta": "ஆந்திரப் பிரதேசம்"},
    "Maharashtra": {"hi": "महाराष्ट्र", "mr": "महाराष्ट्र", "kn": "ಮಹಾರಾಷ್ಟ್ರ", "te": "ಮಹಾರಾಷ್ಟ್ರ", "ta": "மகாராஷ்டிரா"},
    "Gujarat": {"hi": "गुजरात", "mr": "गुजरात", "kn": "ગુજરાત", "te": "గుజరాత్", "ta": "குஜராத்"},
    "Punjab": {"hi": "पंजाब", "mr": "पंजाब", "kn": "ಪಂಜಾಬ್", "te": "పంజాబ్", "ta": "பஞ்சாப்"},
    "Haryana": {"hi": "हरियाणा", "mr": "हरियाणा", "kn": "ಹರಿಯಾಣ", "te": "హర్యానా", "ta": "ஹரியானா"},
    "Rajasthan": {"hi": "राजस्थान", "mr": "राजस्थान", "kn": "ರಾಜಸ್ಥಾನ", "te": "రాజస్థాన్", "ta": "ராஜஸ்தான்"},
    "Tamil Nadu": {"hi": "तमिलनाडु", "mr": "तमिळनाडू", "kn": "ತಮಿಳುನಾಡು", "te": "తమిళనాడు", "ta": "தமிழ்நாடு"},
    "Kerala": {"hi": "केरल", "mr": "केरळ", "kn": "ಕೇರಳ", "te": "కేరళ", "ta": "கேரளா"},
    "Uttar Pradesh": {"hi": "उत्तर प्रदेश", "mr": "उत्तर प्रदेश", "kn": "ಉತ್ತರ ಪ್ರದೇಶ", "te": "ఉత్తర ప్రదేశ್", "ta": "உத்தரப் பிரதேசம்"},
    "Bihar": {"hi": "बिहार", "mr": "बिहार", "kn": "ಬಿಹಾರ", "te": "బీహార్", "ta": "பீகார்"},
    "West Bengal": {"hi": "पश्चिम बंगाल", "mr": "पश्चिम बंगाल", "kn": "ಪಶ್ಚಿಮ ಬಂಗಾಳ", "te": "పశ్చిమ బెంగాల్", "ta": "மேற்கு வங்கம்"},
}

ADVISORY_TITLES: Dict[str, str] = {
    "en": "{state} Dairy & Livestock Advisory",
    "hi": "{state} पशुपालन एवं डेयरी परामर्श",
    "kn": "{state} ಪಶುಸಂಗೋಪನೆ ಮತ್ತು ಡೇರಿ ಸಲಹೆಗಾರ",
    "te": "{state} పశుసంవర్ಧక & డెయిరీ సలహాదారు",
    "ta": "{state} கால்நடை பராமரிப்பு மற்றும் பால்வள ஆலோசனை",
    "mr": "{state} पशुसंवर्धन आणि दुग्ध व्यवसाय सल्लागार",
}

ADVISORY_SUBTITLES: Dict[str, str] = {
    "en": "Milk rates, climate-suited breeds, balanced nutrition, sire selection, and veterinary alerts for {location}.",
    "hi": "{location} के लिए दूध दरें, अनुकूल नस्लें, संतुलित पोषण, सांड चयन एवं पशु स्वास्थ्य अलर्ट।",
    "kn": "{location}ಗಾಗಿ ಹಾಲು ಖರೀದಿ ದರಗಳು, ಸೂಕ್ತ ತಳಿಗಳು, ಪೌಷ್ಟಿಕ ಆಹಾರ, ತಳಿ ಸುಧಾರಣೆ ಮತ್ತು ಜಾನುವಾರು ಆರೋಗ್ಯ ಎಚ್ಚರಿಕೆಗಳು.",
    "te": "{location} కొరకు పాల ధరలు, అనుకూల జాతులు, సమతుల్య పోషణ, వీర్యం ఎంపిక మరియు ఆరోగ్య హెచ్చరికలు.",
    "ta": "{location}க்கான பால் கொள்முதல் விலை, தகுந்த இனங்கள், சமச்சீர் தீவனம் மற்றும் கால்நடை மருத்துவ எச்சரிக்கைகள்.",
    "mr": "{location} साठी दूध दर, अनुकूल जाती, संतुलित पोषण, वीर्य निवड आणि पशु आरोग्य सूचना.",
}


def _extract_milk_rates(profile: Dict[str, Any]) -> Dict[str, Any]:
    coop = profile.get("cooperative_name", "State Cooperative Federation")
    cow_rate = None
    buffalo_rate = None
    for d in profile.get("dairies", []):
        mtype = d.get("milk_type", "").lower()
        effective = round(d.get("rate_per_litre", 0.0) + d.get("govt_incentive", 0.0), 2)
        if "cow" in mtype and cow_rate is None:
            cow_rate = effective
        elif "buffalo" in mtype and buffalo_rate is None:
            buffalo_rate = effective
    return {
        "cooperative": coop,
        "cooperative_name": coop,
        "cow_rate": cow_rate or 38.0,
        "buffalo_rate": buffalo_rate or 55.0,
        "unit": "₹/L",
    }


# ============================================================================
# CORE DAIRY ENDPOINTS (STATE-AWARE & LOCALIZED)
# ============================================================================

@router.get("")
@router.get("/")
@router.get("/advisory")
def get_dairy_advisory(
    state: Optional[str] = Query(None, description="Target state"),
    location_name: Optional[str] = Query(None, description="Location name"),
    language: str = Query("en-IN", description="Language code"),
    district: Optional[str] = Query("", description="Target district"),
    lat: Optional[float] = Query(None, description="Latitude"),
    lon: Optional[float] = Query(None, description="Longitude"),
    temp_c: Optional[float] = Query(None, description="Ambient temperature"),
    db: Optional[Session] = Depends(get_db),
):
    """
    Compact state-specific Animal Husbandry & Dairy Advisory endpoint.
    Accepts state, location_name, and language.
    Infers state from location_name if omitted (Indore -> Madhya Pradesh, Hyderabad -> Telangana, Bengaluru -> Karnataka).
    Cached in SQLite by (state, language).
    """
    norm_st = _resolve_state(state, district, location_name, lat, lon)
    lang_code = language or "en-IN"
    lang_key = _norm_lang(lang_code)

    # Cache lookup by (state, language)
    cached = _cache_get("advisory_v2", norm_st, lang_code)
    if cached:
        return cached

    profile = STATE_DAIRY_PROFILES.get(norm_st, DEFAULT_STATE_PROFILE)
    loc_display = location_name or district or norm_st
    loc_display_localized = localize_location_label(loc_display, lang_key)
    loc_state = STATE_NAMES_LOCALIZED.get(norm_st, {}).get(lang_key, norm_st)

    title = ADVISORY_TITLES.get(lang_key, ADVISORY_TITLES["en"]).format(state=loc_state)
    subtitle = ADVISORY_SUBTITLES.get(lang_key, ADVISORY_SUBTITLES["en"]).format(location=loc_display_localized)
    milk_rates_data = _extract_milk_rates(profile)

    result = {
        "title": title,
        "subtitle": subtitle,
        "state": norm_st,
        "location_name": loc_display,
        "language": lang_code,
        "breeds": profile.get("recommended_breeds", []),
        "milk_rates": milk_rates_data,
        "nutrition": profile.get("fodder_tip", ""),
        "sire_guide": profile.get("sire_options", []),
        "health_alerts": profile.get("seasonal_alerts", []),
        "cattle_markets": profile.get("cattle_market_note", ""),
        # Legacy compatibility aliases
        "cooperative_name": milk_rates_data["cooperative"],
        "cooperative_banner": profile.get("cooperative_banner"),
        "fodder_tip": profile.get("fodder_tip"),
        "cattle_market_note": profile.get("cattle_market_note"),
        "recommended_breeds": profile.get("recommended_breeds", []),
        "sire_options": profile.get("sire_options", []),
        "seasonal_alerts": profile.get("seasonal_alerts", []),
    }

    _cache_set("advisory_v2", norm_st, lang_code, result)
    return result


def _sanitize_procurement_rate_row(row: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure base_snf_pct never renders as Fat% (e.g. 3.5%/3.5%) on Cow or Buffalo slabs."""
    mtype = str(row.get("milk_type") or "").lower()
    fat = float(row.get("base_fat_pct") or 0.0)
    snf = float(row.get("base_snf_pct") or 0.0)
    if "cow" in mtype and (snf < 6.0 or (fat > 0 and abs(snf - fat) < 0.1)):
        row["base_snf_pct"] = 8.5
    elif "buffalo" in mtype and (snf < 6.0 or (fat > 0 and abs(snf - fat) < 0.1)):
        row["base_snf_pct"] = 9.0
    return row


@router.get("/procurement-rates")
@router.get("/milk-rates")
def get_procurement_rates(
    milk_type: Optional[str] = Query(None, description="Cow or Buffalo"),
    state: str = Query("Karnataka", description="Target state"),
    district: str = Query("", description="Target district"),
    location_name: str = Query("", description="Location name"),
    lat: Optional[float] = Query(None, description="Latitude"),
    lon: Optional[float] = Query(None, description="Longitude"),
    language: str = Query("en-IN", description="Language code"),
    db: Session = Depends(get_db),
):
    """
    Returns state-specific milk procurement rates across major cooperatives and private dairies.
    """
    norm_st = _resolve_state(state, district, location_name, lat, lon)
    norm_lg = _norm_lang(language)
    cached = _cache_get(f"rates_v2:{milk_type or 'all'}", norm_st, norm_lg)
    if cached:
        return [_sanitize_procurement_rate_row(dict(item)) for item in cached]

    profile = STATE_DAIRY_PROFILES.get(norm_st, DEFAULT_STATE_PROFILE)
    res = []

    # If state profile has explicit dairies defined, use them
    if profile.get("dairies"):
        for idx, r in enumerate(profile["dairies"], start=1):
            if milk_type and milk_type.lower() not in r["milk_type"].lower():
                continue
            total_rate = round(r["rate_per_litre"] + r["govt_incentive"], 2)
            row = _sanitize_procurement_rate_row({
                "id": 1000 + idx,
                "dairy_name": r["dairy_name"],
                "brand_logo": None,
                "slab_name": f"{norm_st} Standard",
                "milk_type": r["milk_type"],
                "base_fat_pct": r["base_fat_pct"],
                "base_snf_pct": r["base_snf_pct"],
                "base_rate_per_litre": r["rate_per_litre"],
                "fat_rate_factor": r["fat_rate_factor"],
                "snf_rate_factor": r["snf_rate_factor"],
                "govt_incentive": r["govt_incentive"],
                "total_effective_rate": total_rate,
                "notes": r["notes"],
            })
            res.append(localize_procurement_rate(row, norm_lg))
    else:
        # Fallback to database rates
        q = db.query(models.DairyProcurementRate)
        if milk_type:
            q = q.filter(models.DairyProcurementRate.milk_type.ilike(f"%{milk_type}%"))
        rates = q.all()
        for r in rates:
            total_rate = round(r.rate_per_litre + r.govt_incentive, 2)
            row = _sanitize_procurement_rate_row({
                "id": r.id,
                "dairy_name": r.dairy_name,
                "brand_logo": r.brand_logo,
                "slab_name": r.slab_name,
                "milk_type": r.milk_type,
                "base_fat_pct": r.base_fat_pct,
                "base_snf_pct": r.base_snf_pct,
                "base_rate_per_litre": r.rate_per_litre,
                "fat_rate_factor": r.fat_rate_factor,
                "snf_rate_factor": r.snf_rate_factor,
                "govt_incentive": r.govt_incentive,
                "total_effective_rate": total_rate,
                "notes": r.notes,
            })
            res.append(localize_procurement_rate(row, norm_lg))

    _cache_set(f"rates_v2:{milk_type or 'all'}", norm_st, norm_lg, res)
    return res


@router.post("/calculate-payout")
def calculate_milk_payout(req: RateCalculateRequest, db: Session = Depends(get_db)):
    """
    Interactive milk payout calculator.
    Computes payout per liter and total earnings based on Fat % and SNF %
    across all dairies for the active state.
    """
    norm_st = _resolve_state(req.state, req.district, req.location_name, req.lat, req.lon)
    profile = STATE_DAIRY_PROFILES.get(norm_st, DEFAULT_STATE_PROFILE)
    
    if profile.get("dairies"):
        rates_data = [r for r in profile["dairies"] if req.milk_type.lower() in r["milk_type"].lower()]
    else:
        db_rates = db.query(models.DairyProcurementRate).filter(
            models.DairyProcurementRate.milk_type.ilike(f"%{req.milk_type}%")
        ).all()
        rates_data = [
            {
                "dairy_name": r.dairy_name,
                "base_fat_pct": r.base_fat_pct,
                "base_snf_pct": r.base_snf_pct,
                "rate_per_litre": r.rate_per_litre,
                "fat_rate_factor": r.fat_rate_factor,
                "snf_rate_factor": r.snf_rate_factor,
                "govt_incentive": r.govt_incentive,
            }
            for r in db_rates
        ]

    comparison = []
    best_dairy = None
    max_payout = 0

    for r in rates_data:
        fat_diff = req.fat_pct - r["base_fat_pct"]
        snf_diff = req.snf_pct - r["base_snf_pct"]

        adjusted_base = r["rate_per_litre"] + (fat_diff * r["fat_rate_factor"]) + (snf_diff * r["snf_rate_factor"])
        adjusted_base = max(adjusted_base, 20.0)  # price floor

        effective_rate = round(adjusted_base + r["govt_incentive"], 2)
        total_amount = round(effective_rate * req.quantity_litres, 2)

        if total_amount > max_payout:
            max_payout = total_amount
            best_dairy = r["dairy_name"]

        comparison.append({
            "dairy_name": r["dairy_name"],
            "base_rate": r["rate_per_litre"],
            "fat_adjustment": round(fat_diff * r["fat_rate_factor"], 2),
            "snf_adjustment": round(snf_diff * r["snf_rate_factor"], 2),
            "govt_incentive": r["govt_incentive"],
            "rate_per_litre": effective_rate,
            "total_payout": total_amount,
            "is_highest": False,
        })

    for c in comparison:
        if c["dairy_name"] == best_dairy:
            c["is_highest"] = True

    return {
        "input": req.dict(),
        "state": norm_st,
        "best_dairy": best_dairy,
        "max_payout": max_payout,
        "results": comparison,
    }


@router.get("/breeds")
def get_breeds(
    temp_c: Optional[float] = Query(None, description="Ambient temperature in °C"),
    animal_type: Optional[str] = Query(None, description="Cow or Buffalo"),
    state: str = Query("Karnataka", description="Target state"),
    district: str = Query("", description="Target district"),
    location_name: str = Query("", description="Location name"),
    lat: Optional[float] = Query(None, description="Latitude"),
    lon: Optional[float] = Query(None, description="Longitude"),
    language: str = Query("en-IN", description="Language code"),
    db: Session = Depends(get_db),
):
    """
    Returns climate-matched cow and buffalo breeds tailored to the active state and temperature,
    localized in the requested language.
    """
    norm_st = _resolve_state(state, district, location_name, lat, lon)
    norm_lg = _norm_lang(language)
    current_temp = temp_c if temp_c is not None else 27.0

    profile = STATE_DAIRY_PROFILES.get(norm_st, DEFAULT_STATE_PROFILE)
    regional_breed_names = [rb.lower() for rb in profile.get("recommended_breeds", [])]

    q = db.query(models.LivestockBreed)
    if animal_type and animal_type.strip().lower() != "all":
        q = q.filter(models.LivestockBreed.animal_type.ilike(f"%{animal_type.strip()}%"))
    breeds = q.all()

    res = []
    for b in breeds:
        # Dynamic climate suitability calculation
        if current_temp > b.max_temp_c:
            suitability_en = "Caution: Heat Stress"
            suitability_score = "low"
            cooling_advice = _t("cooling_stress", norm_lg)
        elif b.min_temp_c <= current_temp <= (b.max_temp_c - 3):
            suitability_en = "Optimal Climate"
            suitability_score = "high"
            cooling_advice = _t("cooling_standard", norm_lg)
        else:
            suitability_en = "Moderate Tolerance"
            suitability_score = "medium"
            cooling_advice = _t("cooling_moderate", norm_lg)

        suitability_localized = (
            _t("optimal_climate", norm_lg) if suitability_score == "high"
            else _t("heat_stress", norm_lg) if suitability_score == "low"
            else _t("moderate_tolerance", norm_lg)
        )

        is_regional = any(rb in b.breed_name.lower() for rb in regional_breed_names)

        item = localize_breed({
            "id": b.id,
            "breed_name": b.breed_name,
            "breed_localized": b.breed_kannada if norm_lg == "kn" else None,
            "animal_type": b.animal_type,
            "origin": b.origin,
            "avg_yield_litres": b.avg_yield_litres,
            "peak_yield_litres": b.peak_yield_litres,
            "fat_pct": b.fat_pct,
            "climate_zone": b.climate_zone,
            "heat_tolerance": b.heat_tolerance,
            "drought_resistance": b.drought_resistance,
            "disease_resistance": b.disease_resistance,
            "feeding_requirement": b.feeding_requirement,
            "description": b.description,
            "is_regional_recommended": is_regional,
            "recommended_state": norm_st if is_regional else None,
            "weather_match": {
                "current_temp": current_temp,
                "suitability": suitability_en if norm_lg == "en" else suitability_localized,
                "suitability_score": suitability_score,
                "cooling_advice": cooling_advice,
            },
        }, norm_lg)
        voice_breed = (item.get("breed_localized") or b.breed_name) if norm_lg != "en" else b.breed_name
        item["voice_query_text"] = _t("voice_prompt_template", norm_lg, breed=voice_breed)
        res.append(item)

    # Sort regional recommended breeds first, then by avg yield descending
    res.sort(key=lambda item: (not item["is_regional_recommended"], -item["avg_yield_litres"]))
    return res


@router.get("/feed-plans")
@router.get("/nutrition")
def get_feed_plans(
    animal_type: Optional[str] = Query(None, description="Cow or Buffalo"),
    stage: Optional[str] = Query(None, description="Dry or Lactating"),
    state: str = Query("Karnataka", description="Target state"),
    district: str = Query("", description="Target district"),
    location_name: str = Query("", description="Location name"),
    lat: Optional[float] = Query(None, description="Latitude"),
    lon: Optional[float] = Query(None, description="Longitude"),
    language: str = Query("en-IN", description="Language code"),
    db: Session = Depends(get_db),
):
    """
    Returns targeted daily rations enriched with region-specific green/dry fodder recommendations.
    """
    norm_st = _resolve_state(state, district, location_name, lat, lon)
    norm_lg = _norm_lang(language)
    profile = STATE_DAIRY_PROFILES.get(norm_st, DEFAULT_STATE_PROFILE)
    fodder_tip = profile.get("fodder_tip")

    q = db.query(models.FeedPlan)
    if animal_type and animal_type.strip().lower() != "all":
        q = q.filter(models.FeedPlan.animal_type.ilike(f"%{animal_type.strip()}%"))
    if stage and stage.strip().lower() != "all":
        q = q.filter(models.FeedPlan.stage.ilike(f"%{stage.strip()}%"))
    plans = q.all()

    res = []
    for p in plans:
        total_roughage = p.green_fodder_kg + p.dry_fodder_kg
        tips = f"{p.schedule_tips} | {fodder_tip}" if fodder_tip else p.schedule_tips
        res.append(localize_feed_plan({
            "id": p.id,
            "plan_title": p.plan_title,
            "plan_title_localized": p.plan_title_kannada if norm_lg == "kn" else None,
            "animal_type": p.animal_type,
            "stage": p.stage,
            "state": norm_st,
            "body_weight_kg": p.body_weight_kg,
            "target_yield_litres": p.target_yield_litres,
            "green_fodder_kg": p.green_fodder_kg,
            "dry_fodder_kg": p.dry_fodder_kg,
            "concentrate_kg": p.concentrate_kg,
            "mineral_mixture_g": p.mineral_mixture_g,
            "bypass_fat_g": p.bypass_fat_g,
            "salt_g": p.salt_g,
            "water_litres": p.water_litres,
            "total_roughage_kg": total_roughage,
            "schedule_tips": tips,
            "regional_fodder_tip": fodder_tip,
        }, norm_lg))
    return res


@router.get("/breeding-guide")
@router.get("/sire-guide")
def get_breeding_guide(
    dam_breed: Optional[str] = Query(None, description="Selected Cow or Buffalo breed"),
    state: str = Query("Karnataka", description="Target state"),
    language: str = Query("en-IN", description="Language code"),
    db: Session = Depends(get_db),
):
    """
    Breeding & Sire Semen Selection Guide.
    Matches mother cow/buffalo with AI bull semen suited to the active state.
    """
    norm_st = _resolve_state(state)
    norm_lg = _norm_lang(language)
    profile = STATE_DAIRY_PROFILES.get(norm_st, DEFAULT_STATE_PROFILE)
    regional_sires = profile.get("sire_options", [])

    q = db.query(models.SireGuide)
    if dam_breed and dam_breed.strip().lower() != "all":
        q = q.filter(models.SireGuide.dam_breed.ilike(f"%{dam_breed.strip()}%"))
    guides = q.all()

    res = []
    for g in guides:
        is_regional = any(rs.lower() in g.recommended_sire.lower() for rs in regional_sires)
        res.append(localize_sire_guide({
            "id": g.id,
            "dam_breed": g.dam_breed,
            "dam_breed_localized": g.dam_breed_kannada if norm_lg == "kn" else None,
            "recommended_sire": g.recommended_sire,
            "recommended_sire_localized": g.recommended_sire_kannada if norm_lg == "kn" else None,
            "purpose": g.purpose,
            "expected_gain": g.expected_gain,
            "inbreeding_caution": g.inbreeding_caution,
            "veterinary_tip": g.veterinary_tip,
            "is_regional_match": is_regional,
            "target_state": norm_st,
        }, norm_lg))

    # Sort regional matches first
    res.sort(key=lambda item: (not item["is_regional_match"], item["id"]))
    return res


@router.get("/disease-advisor")
@router.get("/health")
def get_disease_advisor(
    symptom: Optional[str] = Query(None, description="Search symptom keyword"),
    state: str = Query("Karnataka", description="Target state"),
    language: str = Query("en-IN", description="Language code"),
    db: Session = Depends(get_db),
):
    """
    Quick symptom and behavior variation advisor for livestock with state-specific alerts.
    """
    norm_st = _resolve_state(state)
    norm_lg = _norm_lang(language)
    profile = STATE_DAIRY_PROFILES.get(norm_st, DEFAULT_STATE_PROFILE)
    seasonal_alerts = profile.get("seasonal_alerts", [])

    q = db.query(models.LivestockDisease)
    if symptom and symptom.strip():
        term = symptom.strip()
        q = q.filter(
            (models.LivestockDisease.symptom_key.ilike(f"%{term}%")) |
            (models.LivestockDisease.symptom_display.ilike(f"%{term}%")) |
            (models.LivestockDisease.suspected_condition.ilike(f"%{term}%"))
        )
    diseases = q.all()

    res = []
    for d in diseases:
        res.append(localize_disease({
            "id": d.id,
            "symptom_key": d.symptom_key,
            "symptom_display": d.symptom_display,
            "symptom_localized": d.symptom_kannada if norm_lg == "kn" else None,
            "suspected_condition": d.suspected_condition,
            "suspected_localized": d.suspected_kannada if norm_lg == "kn" else None,
            "urgency_level": d.urgency_level,
            "immediate_first_aid": d.immediate_first_aid,
            "avoid_doing": d.avoid_doing,
            "recommended_query": d.recommended_query,
            "state_seasonal_alerts": seasonal_alerts,
        }, norm_lg))
    return res


def _filter_cattle_listings_by_state(
    listings: List[models.CattleListing],
    norm_st: str,
    district: str = "",
    location_name: str = "",
) -> List[models.CattleListing]:
    """Filter cattle listings strictly to norm_st (by state name or state cities/districts) and prioritize district."""
    state_cities = [
        city for city, st in CITY_STATE_LOOKUP.items() if st == norm_st
    ]
    loc_terms = [norm_st.lower()] + state_cities
    patterns = [re.compile(rf"(?<![a-z]){re.escape(term)}(?![a-z])") for term in loc_terms]

    def _matches_state(item: models.CattleListing) -> bool:
        loc = (item.location or "").lower()
        return any(pat.search(loc) for pat in patterns)

    filtered = [item for item in listings if _matches_state(item)]
    focus_terms = [t.strip().lower() for t in (district, location_name) if t and t.strip()]
    if focus_terms:
        filtered.sort(
            key=lambda item: not any(ft in (item.location or "").lower() for ft in focus_terms)
        )
    return filtered


@router.get("/cattle-market")
def get_cattle_market_info(
    state: Optional[str] = Query("Karnataka", description="Target state"),
    district: Optional[str] = Query("", description="Target district"),
    location_name: Optional[str] = Query("", description="Location name"),
    include_all_india: bool = Query(False, description="Include out-of-state cattle listings across all of India"),
    language: str = Query("en-IN", description="Language code"),
    db: Session = Depends(get_db),
):
    """
    Returns state-specific cattle market information, major mandis, trading guidelines,
    and state-scoped cattle marketplace listings (unless include_all_india=True).
    """
    _ensure_multi_state_cattle(db)
    norm_st = _resolve_state(state, district or "", location_name or "")
    profile = STATE_DAIRY_PROFILES.get(norm_st, DEFAULT_STATE_PROFILE)

    all_listings = db.query(models.CattleListing).order_by(
        models.CattleListing.created_at.desc(),
        models.CattleListing.id.desc(),
    ).all()
    if include_all_india:
        scoped_listings = all_listings
    else:
        scoped_listings = _filter_cattle_listings_by_state(
            all_listings,
            norm_st=norm_st,
            district=district or "",
            location_name=location_name or "",
        )

    return {
        "state": norm_st,
        "include_all_india": include_all_india,
        "cooperative_name": profile.get("cooperative_name"),
        "cattle_market_note": profile.get("cattle_market_note"),
        "recommended_breeds": profile.get("recommended_breeds", []),
        "helpline": "1962 (Pashu Sanjeevini Pan-India)",
        "listings_count": len(scoped_listings),
        "listings": [CattleListingOut.model_validate(item).model_dump() for item in scoped_listings],
    }


# ============================================================================
# VETERINARY DOCTORS & CATTLE MARKETPLACE LISTINGS
# ============================================================================

@router.get("/doctors", response_model=List[VetDoctorOut])
def get_vet_doctors(
    doctor_type: Optional[str] = Query(None, description="Local Cow Doctor or Veterinary Doctor"),
    search: Optional[str] = Query(None, description="Search by name, specialization, location, or phone"),
    language: str = Query("en-IN", description="Language code"),
    db: Session = Depends(get_db),
):
    """Return approved local cow doctors and veterinary doctors, with optional filtering."""
    q = db.query(models.VetDoctor).filter(models.VetDoctor.verification_status == "approved")

    if doctor_type and doctor_type.strip().lower() != "all":
        q = q.filter(models.VetDoctor.doctor_type.ilike(f"%{doctor_type.strip()}%"))

    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                models.VetDoctor.name.ilike(term),
                models.VetDoctor.specialization.ilike(term),
                models.VetDoctor.location.ilike(term),
                models.VetDoctor.phone.ilike(term),
            )
        )

    docs = q.order_by(models.VetDoctor.emergency_available.desc(), models.VetDoctor.id.desc()).all()
    norm_lg = _norm_lang(language)
    items = [VetDoctorOut.model_validate(d).model_dump() for d in docs]
    if norm_lg != "en":
        items = [localize_vet_doctor(item, norm_lg) for item in items]
    return items


@router.post("/doctors", response_model=VetDoctorOut, status_code=201)
def create_vet_doctor(
    payload: VetDoctorCreate,
    db: Session = Depends(get_db),
    current_admin: Dict[str, Any] = Depends(require_role("admin")),
):
    """Create a verified local cow doctor or veterinary doctor (Admin only)."""
    doctor = models.VetDoctor(
        name=payload.name,
        doctor_type=payload.doctor_type,
        specialization=payload.specialization.strip() if payload.specialization else None,
        phone=payload.phone,
        location=payload.location,
        availability=payload.availability.strip() if payload.availability else None,
        emergency_available=payload.emergency_available,
        verification_status="approved",
        registration_number=payload.registration_number,
        submitted_by_user_id=current_admin.get("id"),
        verified_by_admin=current_admin["full_name"],
    )
    db.add(doctor)
    db.commit()
    db.refresh(doctor)
    return doctor


def submit_vet_doctor_application(
    payload: VetDoctorCreate,
    db: Session,
    current_provider: Dict[str, Any],
) -> models.VetDoctor:
    """Shared handler for authenticated service_provider vet directory applications."""
    if payload.doctor_type.strip().lower() == "veterinary doctor" and not payload.registration_number:
        raise HTTPException(
            status_code=422,
            detail="Registration number is required when applying as a Veterinary Doctor.",
        )

    doctor = models.VetDoctor(
        name=payload.name,
        doctor_type=payload.doctor_type,
        specialization=payload.specialization.strip() if payload.specialization else None,
        phone=payload.phone,
        location=payload.location,
        availability=payload.availability.strip() if payload.availability else None,
        emergency_available=payload.emergency_available,
        verification_status="pending",
        registration_number=payload.registration_number,
        submitted_by_user_id=current_provider.get("id"),
        verified_by_admin=None,
    )
    db.add(doctor)
    db.commit()
    db.refresh(doctor)
    return doctor


@router.post("/doctors/apply", response_model=VetDoctorOut, status_code=201)
def apply_vet_doctor(
    payload: VetDoctorCreate,
    db: Session = Depends(get_db),
    current_provider: Dict[str, Any] = Depends(require_role("service_provider")),
):
    """Allow an authenticated service_provider to apply for inclusion in the vet directory."""
    return submit_vet_doctor_application(payload=payload, db=db, current_provider=current_provider)


_MULTI_STATE_CATTLE_SEED = [
    # Tamil Nadu (Coimbatore / Kongu & Delta)
    {"title": "Pure Kangayam Breeding Bull & Cow", "breed": "Kangayam", "animal_type": "Cow", "price_inr": 54000, "milk_yield_liters_per_day": 6.5, "age_years": 4.0, "location": "Kangayam, Coimbatore, Tamil Nadu", "owner_name": "Palanisamy Gounder", "owner_phone": "9842104455", "description": "Authentic Kongu Kangayam breed from Kangayam/Coimbatore belt, vaccinated."},
    {"title": "Bargur Native Cow (Erode / Coimbatore)", "breed": "Bargur", "animal_type": "Cow", "price_inr": 42000, "milk_yield_liters_per_day": 5.5, "age_years": 3.5, "location": "Erode, Coimbatore, Tamil Nadu", "owner_name": "Natarajan K", "owner_phone": "9842207788", "description": "Hardy Bargur hill-adapted cow, low maintenance and disease resistant."},
    {"title": "HF Cross High-Yield Dairy Cow (Pollachi)", "breed": "HF Cross", "animal_type": "Cow", "price_inr": 78000, "milk_yield_liters_per_day": 22.0, "age_years": 4.0, "location": "Pollachi, Coimbatore, Tamil Nadu", "owner_name": "Senthil Kumar", "owner_phone": "9842305566", "description": "22L/day peak yield HF Cross suited for Pollachi/Coimbatore dairy farms."},
    {"title": "Umblachery Dairy Cow (Thanjavur)", "breed": "Umblachery", "animal_type": "Cow", "price_inr": 44000, "milk_yield_liters_per_day": 7.0, "age_years": 3.5, "location": "Thanjavur, Tamil Nadu", "owner_name": "Muruganandam S", "owner_phone": "9842101122", "description": "Well-adapted coastal delta Umblachery cow, FMD vaccinated."},
    {"title": "Murrah High-Fat Buffalo (Salem)", "breed": "Murrah Buffalo", "animal_type": "Buffalo", "price_inr": 86000, "milk_yield_liters_per_day": 15.5, "age_years": 4.5, "location": "Salem, Tamil Nadu", "owner_name": "Karthikeyan R", "owner_phone": "9842203344", "description": "7.5% fat Murrah buffalo supplying to Aavin Salem."},
    # Madhya Pradesh
    {"title": "Malvi Dual-Purpose Cow (Indore)", "breed": "Malvi", "animal_type": "Cow", "price_inr": 48000, "milk_yield_liters_per_day": 8.0, "age_years": 4.0, "location": "Indore, Madhya Pradesh", "owner_name": "Ramesh Patidar", "owner_phone": "9826101122", "description": "Healthy Malvi cow from Malwa plateau, FMD vaccinated."},
    {"title": "Nimari & Gir Cross Milking Cow", "breed": "Gir", "animal_type": "Cow", "price_inr": 65000, "milk_yield_liters_per_day": 14.0, "age_years": 4.5, "location": "Ujjain, Madhya Pradesh", "owner_name": "Mahendra Singh", "owner_phone": "9826203344", "description": "14L/day A2 milk Gir cow with calf at foot."},
    # Telangana
    {"title": "Ongole & Murrah High-Fat Buffalo", "breed": "Murrah Buffalo", "animal_type": "Buffalo", "price_inr": 88000, "milk_yield_liters_per_day": 16.0, "age_years": 5.0, "location": "Hyderabad, Telangana", "owner_name": "Srinivas Reddy", "owner_phone": "9848101122", "description": "7.8% fat Murrah buffalo, Vijaya Dairy tested."},
    {"title": "Pure Ongole Cow with Bull Calf", "breed": "Ongole", "animal_type": "Cow", "price_inr": 58000, "milk_yield_liters_per_day": 9.5, "age_years": 4.0, "location": "Warangal, Telangana", "owner_name": "Venkatesh Rao", "owner_phone": "9848203344", "description": "Heat-tolerant Ongole cow from Warangal."},
    # Maharashtra
    {"title": "Khillari & Pandharpuri Buffalo", "breed": "Pandharpuri", "animal_type": "Buffalo", "price_inr": 82000, "milk_yield_liters_per_day": 13.5, "age_years": 4.5, "location": "Kolhapur, Maharashtra", "owner_name": "Shivaji Patil", "owner_phone": "9822101122", "description": "High-SNF Pandharpuri buffalo supplying to Gokul Dairy."},
    {"title": "Khillari Cow (Pune / Baramati)", "breed": "Khillari", "animal_type": "Cow", "price_inr": 49000, "milk_yield_liters_per_day": 7.5, "age_years": 4.0, "location": "Pune, Maharashtra", "owner_name": "Ajit Pawar", "owner_phone": "9822203344", "description": "Disease-resistant Khillari cow, dewormed."},
    # Gujarat
    {"title": "Pure Gir A2 Cow (Anand)", "breed": "Gir", "animal_type": "Cow", "price_inr": 78000, "milk_yield_liters_per_day": 16.5, "age_years": 4.0, "location": "Anand, Gujarat", "owner_name": "Bharat Patel", "owner_phone": "9825101122", "description": "Pedigree Gir cow with 16.5L/day A2 milk."},
    {"title": "Jaffarabadi Heavy Milking Buffalo", "breed": "Jaffarabadi", "animal_type": "Buffalo", "price_inr": 95000, "milk_yield_liters_per_day": 18.0, "age_years": 5.0, "location": "Rajkot, Gujarat", "owner_name": "Kishore Jadeja", "owner_phone": "9825203344", "description": "8.2% fat Jaffarabadi buffalo from Saurashtra."},
    # Punjab
    {"title": "Sahiwal Pedigree Cow (Ludhiana)", "breed": "Sahiwal", "animal_type": "Cow", "price_inr": 72000, "milk_yield_liters_per_day": 17.0, "age_years": 4.0, "location": "Ludhiana, Punjab", "owner_name": "Gurpreet Singh", "owner_phone": "9814101122", "description": "17L/day Sahiwal cow, Verka cooperative member."},
    {"title": "Nili-Ravi / Murrah Buffalo", "breed": "Murrah Buffalo", "animal_type": "Buffalo", "price_inr": 92000, "milk_yield_liters_per_day": 19.0, "age_years": 5.0, "location": "Ludhiana, Punjab", "owner_name": "Harjinder Gill", "owner_phone": "9814203344", "description": "19L/day Murrah buffalo, Khanna Mandi verified."},
]


def _ensure_multi_state_cattle(db: Session) -> None:
    existing_titles = {
        row[0] for row in db.query(models.CattleListing.title).all()
    }
    added = False
    for item in _MULTI_STATE_CATTLE_SEED:
        if item["title"] not in existing_titles:
            db.add(models.CattleListing(**item))
            added = True
    if added:
        db.commit()


@router.get("/cattle", response_model=List[CattleListingOut])
def get_cattle_listings(
    state: Optional[str] = Query(None, description="Target state (defaults to Karnataka)"),
    district: Optional[str] = Query("", description="Target district"),
    location_name: Optional[str] = Query("", description="Location name"),
    include_all_india: bool = Query(False, description="Include out-of-state cattle listings across all of India"),
    breed: Optional[str] = Query(None, description="Filter by breed"),
    animal_type: Optional[str] = Query(None, description="Cow, Buffalo, Heifer, or Calf"),
    min_price: Optional[float] = Query(None, ge=0),
    max_price: Optional[float] = Query(None, ge=0),
    sort_by: Optional[str] = Query(None, description="price_asc, price_desc, milk_desc, or newest"),
    language: str = Query("en-IN", description="Language code"),
    db: Session = Depends(get_db),
):
    """Return state-aware cattle marketplace listings (defaults to user's selected state unless include_all_india=True)."""
    _ensure_multi_state_cattle(db)
    q = db.query(models.CattleListing)

    if breed and breed.strip().lower() != "all":
        q = q.filter(models.CattleListing.breed.ilike(f"%{breed.strip()}%"))

    if animal_type and animal_type.strip().lower() != "all":
        q = q.filter(models.CattleListing.animal_type.ilike(f"%{animal_type.strip()}%"))

    if min_price is not None:
        q = q.filter(models.CattleListing.price_inr >= min_price)

    if max_price is not None:
        q = q.filter(models.CattleListing.price_inr <= max_price)

    if sort_by == "price_asc":
        q = q.order_by(models.CattleListing.price_inr.asc())
    elif sort_by == "price_desc":
        q = q.order_by(models.CattleListing.price_inr.desc())
    elif sort_by == "milk_desc":
        q = q.order_by(models.CattleListing.milk_yield_liters_per_day.desc())
    else:
        q = q.order_by(models.CattleListing.created_at.desc(), models.CattleListing.id.desc())

    listings = q.all()

    if include_all_india:
        filtered = listings
    else:
        norm_st = _resolve_state(state, district or "", location_name or "")
        filtered = _filter_cattle_listings_by_state(
            listings,
            norm_st=norm_st,
            district=district or "",
            location_name=location_name or "",
        )

    norm_lg = _norm_lang(language)
    items = [CattleListingOut.model_validate(c).model_dump() for c in filtered]
    if norm_lg != "en":
        items = [localize_cattle_listing(item, norm_lg) for item in items]
    return items


@router.post("/cattle", response_model=CattleListingOut, status_code=201)
def create_cattle_listing(payload: CattleListingCreate, db: Session = Depends(get_db)):
    """Create a new cattle marketplace listing."""
    listing = models.CattleListing(
        title=payload.title,
        breed=payload.breed,
        animal_type=payload.animal_type,
        price_inr=payload.price_inr,
        milk_yield_liters_per_day=payload.milk_yield_liters_per_day,
        age_years=payload.age_years,
        location=payload.location,
        owner_name=payload.owner_name,
        owner_phone=payload.owner_phone,
        description=payload.description.strip() if payload.description else None,
    )
    db.add(listing)
    db.commit()
    db.refresh(listing)
    return listing


@router.delete("/cattle/{listing_id}")
def delete_cattle_listing(listing_id: int, db: Session = Depends(get_db)):
    """Delete a cattle marketplace listing by ID."""
    listing = db.query(models.CattleListing).filter(models.CattleListing.id == listing_id).first()
    if not listing:
        raise HTTPException(status_code=404, detail="Cattle listing not found")
    db.delete(listing)
    db.commit()
    return {"success": True, "deleted_id": listing_id}


# ============================================================================
# SMS-ONLY DAILY DAIRY MILK POUR ALERTS & MONTH-END FINANCE SYNC
# ============================================================================

class DairyCollectionSyncRequest(BaseModel):
    collection_date: Optional[str] = None  # YYYY-MM-DD, defaults to today
    shift: str = "AM"                      # AM or PM
    farmer_id: Optional[str] = None
    society_code: Optional[str] = None
    operator_name: Optional[str] = None
    source_device: Optional[str] = "AMCS-IOT-SCALE"
    litres: float = Field(..., gt=0)
    fat_pct: float = Field(..., ge=0, le=15)
    snf_pct: float = Field(..., ge=0, le=15)
    base_rate: Optional[float] = None
    state_incentive: Optional[float] = 5.0
    total_amount: Optional[float] = None
    recipient_phone: Optional[str] = None
    client_mutation_id: Optional[str] = None


class DairyMemberUpsertRequest(BaseModel):
    farmer_id: Optional[str] = Field(None, max_length=40)
    name: str = Field(..., min_length=1, max_length=150)
    phone_number: Optional[str] = Field(None, max_length=30)
    village: Optional[str] = None
    cattle_count: int = Field(1, ge=0, le=500)
    user_id: Optional[str] = None
    bank_name: Optional[str] = Field(None, max_length=120)
    bank_account_number: Optional[str] = Field(None, max_length=40)
    bank_account_last3: Optional[str] = Field(None, max_length=30)


class AmcsSyncEntry(BaseModel):
    society_code: str = "DCS-KA-101"
    farmer_id: str = Field(..., min_length=1)
    shift: str = "AM"
    litres: float
    fat: Optional[float] = None
    fat_pct: Optional[float] = None
    snf: Optional[float] = None
    snf_pct: Optional[float] = None
    iot_litres: Optional[float] = None
    iot_fat: Optional[float] = None
    iot_snf: Optional[float] = None
    manual_override: bool = False
    source_device: Optional[str] = "AMCS-IOT-SCALE"
    operator_name: Optional[str] = "AMCS Operator"
    confirmed: bool = True
    collection_date: Optional[str] = None
    client_mutation_id: Optional[str] = None


class AmcsBatchSyncRequest(BaseModel):
    entries: List[AmcsSyncEntry]


class PourCorrectionRequest(BaseModel):
    litres: Optional[float] = None
    fat: Optional[float] = None
    fat_pct: Optional[float] = None
    snf: Optional[float] = None
    snf_pct: Optional[float] = None
    reason: Optional[str] = "Attempted post-pour edit"
    edited_by: Optional[str] = "Secretary"


def _normalize_phone_number(phone: Optional[str]) -> str:
    cleaned = (phone or "").strip()
    if not cleaned:
        return ""
    digits_only = cleaned.lstrip("+")
    if len(digits_only) == 10 and digits_only.isdigit():
        return f"+91{digits_only}"
    return cleaned


def _sanitize_bank_last3(raw: Optional[str]) -> Optional[str]:
    """Extract digits and keep strictly the last 3 digits for bank account masking."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    digits = "".join(ch for ch in cleaned if ch.isdigit())
    if len(digits) < 3:
        raise HTTPException(
            status_code=422,
            detail="bank_account_last3 must contain at least 3 digits (only last 3 digits are stored)",
        )
    return digits[-3:]


def _serialize_dairy_member(m: models.DairyMember) -> Dict[str, Any]:
    return {
        "id": m.id,
        "farmer_id": m.farmer_id,
        "user_id": m.user_id,
        "name": m.name,
        "phone_number": m.phone_number,
        "village": m.village,
        "cattle_count": m.cattle_count,
        "bank_name": m.bank_name,
        "bank_account_last3": m.bank_account_last3,
        "masked_bank_account": f"XXXXXX{m.bank_account_last3}" if m.bank_account_last3 else None,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


def _generate_next_farmer_id(db: Session) -> str:
    """Generate next sequential unique Milk Union Member ID (e.g. DCS-106, DCS-107)."""
    existing_rows = db.query(models.DairyMember.farmer_id).all()
    existing_upper = {
        (row[0] or "").strip().upper()
        for row in existing_rows
        if row[0] and row[0].strip()
    }
    numeric_suffixes: List[int] = []
    for fid in existing_upper:
        m = re.match(r"^DCS-(\d+)$", fid)
        if m:
            numeric_suffixes.append(int(m.group(1)))
    next_num = max(numeric_suffixes, default=100) + 1
    while f"DCS-{next_num}" in existing_upper:
        next_num += 1
    return f"DCS-{next_num}"


def _resolve_active_member(db: Session, farmer_id: Optional[str] = None) -> Dict[str, Any]:
    """Resolve the active farmer's beneficiary & milk union member profile."""
    member: Optional[models.DairyMember] = None
    if farmer_id and farmer_id.strip():
        member = (
            db.query(models.DairyMember)
            .filter(models.DairyMember.farmer_id.ilike(farmer_id.strip()))
            .first()
        )
    if not member:
        member = (
            db.query(models.DairyMember)
            .filter(models.DairyMember.user_id == "default_farmer")
            .order_by(models.DairyMember.id.asc())
            .first()
        )
    if not member:
        member = db.query(models.DairyMember).order_by(models.DairyMember.id.asc()).first()

    if member:
        return {
            "name": member.name,
            "farmer_id": member.farmer_id,
            "bank_name": member.bank_name or "Karnataka Gramin Bank",
            "bank_account_last3": member.bank_account_last3 or "482",
        }
    return {
        "name": "Ramesh Gowda",
        "farmer_id": "DCS-101",
        "bank_name": "Karnataka Gramin Bank",
        "bank_account_last3": "482",
    }


def _resolve_member_phone(
    db: Session,
    farmer_id: Optional[str] = None,
    explicit_phone: Optional[str] = None,
) -> tuple[str, Optional[models.DairyMember]]:
    member: Optional[models.DairyMember] = None
    if farmer_id and farmer_id.strip():
        fid = farmer_id.strip()
        member = (
            db.query(models.DairyMember)
            .filter(models.DairyMember.farmer_id.ilike(fid))
            .first()
        )
    phone = (
        (explicit_phone or "").strip()
        or (member.phone_number.strip() if member and member.phone_number else "")
        or os.getenv("FARMER_SMS_PHONE", "").strip()
        or "+919999999999"
    )
    return _normalize_phone_number(phone), member


def _resolve_supervisor_phone() -> str:
    """Resolve SUPERVISOR_PHONE from env, defaulting to the primary alert number."""
    phone = (
        os.getenv("SUPERVISOR_PHONE", "").strip()
        or os.getenv("FARMER_SMS_PHONE", "").strip()
        or "+919999999999"
    )
    return _normalize_phone_number(phone)


def _compute_pour_integrity_hash(
    farmer_id: Optional[str],
    pour_date: str,
    shift: str,
    litres: float,
    fat: float,
    snf: float,
    amount: float,
) -> str:
    """Compute SHA-256 tamper-evidence seal of farmer_id|pour_date|shift|litres|fat|snf|amount."""
    fid = (farmer_id or "WALKIN").strip().upper()
    canonical = (
        f"{fid}|{pour_date}|{(shift or 'AM').strip().upper()}|"
        f"{float(litres):.2f}|{float(fat):.2f}|{float(snf):.2f}|{float(amount):.2f}"
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _format_security_sms(alert_type: str, farmer_id: Optional[str], summary_text: str) -> str:
    """Format a single-line GSM-7 security SMS alert (<= 160 chars)."""
    fid = (farmer_id or "DCS").strip().upper()
    prefix = "AMCS TAMPER ALERT" if alert_type == "TAMPER_ATTEMPT" else "AMCS CALIBRATION ALERT"
    msg = f"{prefix} [{fid}]: {summary_text}"
    msg = (
        msg.replace("\n", " ")
        .replace("\r", " ")
        .replace("₹", "Rs.")
        .replace("→", "->")
    )
    msg = msg.encode("ascii", "ignore").decode("ascii").strip()
    return msg[:160]


def _serialize_security_alert(alert: models.DairySecurityAlert) -> Dict[str, Any]:
    return {
        "id": alert.id,
        "alert_type": alert.alert_type,
        "farmer_id": alert.farmer_id,
        "pour_id": alert.pour_id,
        "details": alert.details,
        "operator_name": alert.operator_name,
        "sms_dispatched": bool(alert.sms_dispatched),
        "created_at": alert.created_at.isoformat() if alert.created_at else None,
    }


def _log_security_alert_and_notify(
    db: Session,
    alert_type: str,
    farmer_id: Optional[str],
    pour_id: Optional[int],
    details: str,
    operator_name: Optional[str],
    sms_summary: str,
    notify_farmer: bool = True,
    notify_supervisor: bool = True,
) -> Dict[str, Any]:
    """
    Persist a DairySecurityAlert and dispatch single-line GSM-7 security SMS alerts
    to the farmer and/or supervisor before returning or raising an HTTP error.
    """
    recipients: List[str] = []
    if notify_farmer:
        farmer_phone, _ = _resolve_member_phone(db, farmer_id)
        if farmer_phone:
            recipients.append(farmer_phone)
    if notify_supervisor:
        sup_phone = _resolve_supervisor_phone()
        if sup_phone and sup_phone not in recipients:
            recipients.append(sup_phone)

    sms_text = _format_security_sms(alert_type, farmer_id, sms_summary)
    sms_receipts: List[Dict[str, Any]] = []
    for phone in recipients:
        sms_receipts.append(send_daily_milk_sms(phone, sms_text, db=db))

    alert = models.DairySecurityAlert(
        alert_type=alert_type,
        farmer_id=(farmer_id or "").strip().upper() or None,
        pour_id=pour_id,
        details=details,
        operator_name=(operator_name or "").strip() or None,
        sms_dispatched=len(sms_receipts) > 0,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)

    return {
        "alert": _serialize_security_alert(alert),
        "sms_receipts": sms_receipts,
    }


def _compute_rate_from_chart(
    db: Session,
    litres: float,
    fat_pct: float,
    snf_pct: float,
    base_rate_override: Optional[float] = None,
    state_incentive_override: Optional[float] = None,
    total_amount_override: Optional[float] = None,
) -> tuple[float, float, float]:
    """
    Calculate (base_rate, state_incentive, total_amount) using the KMF / Fat-SNF chart.
    """
    if base_rate_override is not None:
        base_rate = round(float(base_rate_override), 2)
        incentive = round(float(state_incentive_override if state_incentive_override is not None else 5.0), 2)
    else:
        chart_row = (
            db.query(models.DairyProcurementRate)
            .filter(models.DairyProcurementRate.milk_type.ilike("%Cow%"))
            .order_by(models.DairyProcurementRate.id.asc())
            .first()
        )
        if chart_row:
            base_fat = float(chart_row.base_fat_pct)
            base_snf = float(chart_row.base_snf_pct)
            chart_rate = float(chart_row.rate_per_litre)
            fat_factor = float(chart_row.fat_rate_factor)
            snf_factor = float(chart_row.snf_rate_factor)
            default_incentive = float(chart_row.govt_incentive or 0.0)
        else:
            base_fat, base_snf, chart_rate, fat_factor, snf_factor, default_incentive = (
                3.5, 8.5, 42.0, 4.6, 3.4, 5.0
            )
        adjusted_base = chart_rate + ((fat_pct - base_fat) * fat_factor) + ((snf_pct - base_snf) * snf_factor)
        base_rate = round(max(adjusted_base, 20.0), 2)
        incentive = round(float(state_incentive_override if state_incentive_override is not None else default_incentive), 2)

    total_amt = (
        round(float(total_amount_override), 2)
        if total_amount_override is not None
        else round(float(litres) * (base_rate + incentive), 2)
    )
    return base_rate, incentive, total_amt


def _get_frontend_url() -> str:
    """Resolve the deployed frontend base URL from FRONTEND_BASE_URL / FRONTEND_URL."""
    return config.get_frontend_base_url()


def _format_correction_dairy_sms(
    collection_date: str,
    shift: str,
    old_litres: float,
    new_litres: float,
    new_fat: float,
    new_snf: float,
    old_amount: float,
    new_amount: float,
    month_total: float,
) -> str:
    """
    Format a single-line GSM-7 correction SMS (<= 160 chars, using '->' and 'Rs.',
    never Unicode symbols) with {FRONTEND_URL}/dairy?tab=passbook.
    """
    frontend_url = _get_frontend_url()
    link = f"{frontend_url}/dairy?tab=passbook"

    try:
        dt = datetime.strptime(collection_date, "%Y-%m-%d")
        date_str = dt.strftime("%d-%b")
    except Exception:
        date_str = collection_date

    old_amt_s = f"{old_amount:.0f}" if abs(old_amount - round(old_amount)) < 0.05 else f"{old_amount:.2f}"
    new_amt_s = f"{new_amount:.0f}" if abs(new_amount - round(new_amount)) < 0.05 else f"{new_amount:.2f}"
    mon_s = f"{month_total:.0f}" if abs(month_total - round(month_total)) < 0.05 else f"{month_total:.2f}"

    msg = (
        f"Dairy CORR {date_str} {shift}: {old_litres:g}->{new_litres:g}L "
        f"F:{new_fat:.1f}% S:{new_snf:.1f}% Rs.{old_amt_s}->Rs.{new_amt_s}. "
        f"Mo:Rs.{mon_s} {link}"
    )
    msg = (
        msg.replace("\n", " ")
        .replace("\r", " ")
        .replace("₹", "Rs.")
        .replace("→", "->")
    )
    if len(msg) > 160:
        msg = (
            f"CORR {date_str} {shift} {old_litres:g}->{new_litres:g}L "
            f"F:{new_fat:.1f} S:{new_snf:.1f} Rs.{old_amt_s}->{new_amt_s} "
            f"Mo:{mon_s} {link}"
        )
    # Strip any remaining non-ASCII to strictly guarantee GSM-7
    msg = msg.encode("ascii", "ignore").decode("ascii")
    return msg[:160]


def _format_single_line_dairy_sms(
    collection_date: str,
    shift: str,
    litres: float,
    fat_pct: float,
    snf_pct: float,
    amount: float,
    month_total: float,
) -> str:
    """
    Format a single-line GSM-7 SMS (<= 160 chars, using Rs. instead of ₹)
    containing date/shift, litres, Fat %, SNF %, today's amount, running month total,
    and a direct web link to view previous days' records.
    """
    frontend_url = _get_frontend_url()
    link = f"{frontend_url}/dairy?tab=passbook"

    # Format date compactly (e.g., 30-Nov) if YYYY-MM-DD, else keep as-is
    try:
        dt = datetime.strptime(collection_date, "%Y-%m-%d")
        date_str = dt.strftime("%d-%b")
    except Exception:
        date_str = collection_date

    amt_str = f"{amount:.0f}" if abs(amount - round(amount)) < 0.05 else f"{amount:.2f}"
    mon_str = f"{month_total:.0f}" if abs(month_total - round(month_total)) < 0.05 else f"{month_total:.2f}"
    lit_str = f"{litres:g}"

    if float(snf_pct) < MIN_INCENTIVE_SNF:
        _, missed_rs = compute_pour_incentive_status(float(litres), float(snf_pct))
        missed_str = f"{missed_rs:.2f}"
        msg = (
            f"Dairy {date_str} {shift} {lit_str}L "
            f"F:{fat_pct:.1f} S:{snf_pct:.1f}=Rs.{amt_str} Mo:Rs.{mon_str}. "
            f"SNF {snf_pct:.1f}%(<8.5): Missed Rs.{missed_str} Ksheera Dhare. {link}"
        )
        msg = msg.replace("\n", " ").replace("\r", " ").replace("₹", "Rs.")
        if len(msg) > 160:
            msg = (
                f"Dairy {date_str} {shift} {lit_str}L F:{fat_pct:.1f} S:{snf_pct:.1f} "
                f"Rs.{amt_str} Mo:{mon_str} SNF<8.5:Missed Rs.{missed_str} KsheeraDhare {link}"
            )
        if len(msg) > 160:
            prefix = f"Dairy {date_str} {shift} {lit_str}L S:{snf_pct:.1f} SNF<8.5:Missed Rs.{missed_str} "
            msg = f"{prefix}{link}"
        msg = msg.encode("ascii", "ignore").decode("ascii").strip()
        return msg[:160]

    msg = (
        f"FarmAdvisor Dairy: {date_str} {shift} {lit_str}L "
        f"(Fat {fat_pct:.1f}%, SNF {snf_pct:.1f}%) = Rs.{amt_str}. "
        f"Month: Rs.{mon_str}. History: {link}"
    )
    # Ensure single line and GSM-7 safe (no ₹)
    msg = msg.replace("\n", " ").replace("\r", " ").replace("₹", "Rs.")
    if len(msg) > 160:
        # Compact slightly if needed to stay <= 160 chars
        msg = (
            f"Dairy {date_str} {shift} {lit_str}L "
            f"(F:{fat_pct:.1f}% S:{snf_pct:.1f}%)=Rs.{amt_str}. "
            f"Mo:Rs.{mon_str}. {link}"
        )
    return msg[:160]


def _format_health_decline_sms(
    farmer_id: str,
    collection_date: str,
    health_advisory: Dict[str, Any],
) -> str:
    """
    Format a single-line GSM-7 health & supplement recovery SMS (<= 160 chars)
    using FRONTEND_BASE_URL (never localhost).
    """
    fid = (farmer_id or "DCS").strip().upper()
    sev_tag = "CRITICAL" if health_advisory.get("severity") == "critical" else "WARN"
    y_days = int(health_advisory.get("yield_decline_days") or 0)
    s_days = int(health_advisory.get("snf_decline_days") or 0)
    max_days = max(y_days, s_days)
    if y_days >= 3 and s_days >= 3:
        drop_kind = "yield+SNF"
    elif s_days >= 3:
        drop_kind = "SNF"
    else:
        drop_kind = "yield"

    link = f"{_get_frontend_url()}/dairy?tab=passbook"
    msg = (
        f"HEALTH [{fid} {collection_date}] {sev_tag} {max_days}d {drop_kind} drop: "
        f"Check mastitis/1962. Bypass Protein+Mineral Mix. {link}"
    )
    msg = msg.replace("\n", " ").replace("\r", " ").replace("₹", "Rs.")
    if len(msg) > 160:
        msg = (
            f"HEALTH [{fid} {collection_date}] {sev_tag} {max_days}d {drop_kind} drop: "
            f"Vet 1962. Bypass Protein+Mineral. {link}"
        )
    if len(msg) > 160:
        msg = f"HEALTH [{fid} {collection_date}] {sev_tag} {max_days}d drop: Protein+Mineral. {link}"
    msg = msg.encode("ascii", "ignore").decode("ascii").strip()
    return msg[:160]


def _member_pour_filter(farmer_id: str, default_fid: Optional[str] = None):
    target_fid = farmer_id.strip().upper()
    if default_fid and target_fid == default_fid.strip().upper():
        return or_(
            func.upper(func.trim(models.DairyCollectionLog.farmer_id)) == target_fid,
            models.DairyCollectionLog.farmer_id.is_(None),
            func.trim(models.DairyCollectionLog.farmer_id) == "",
            func.trim(models.DairyCollectionLog.farmer_id) == "-",
        )
    return func.upper(func.trim(models.DairyCollectionLog.farmer_id)) == target_fid


def _compute_member_advisory_and_incentive(
    db: Session,
    farmer_id: str,
    default_fid: Optional[str] = None,
    lang: str = "en",
) -> Dict[str, Any]:
    member_logs = (
        db.query(models.DairyCollectionLog)
        .filter(
            or_(models.DairyCollectionLog.is_locked == True, models.DairyCollectionLog.is_locked.is_(None)),
            _member_pour_filter(farmer_id, default_fid=default_fid),
        )
        .order_by(models.DairyCollectionLog.collection_date.asc(), models.DairyCollectionLog.id.asc())
        .all()
    )
    return evaluate_member_dairy_analytics(
        member_logs,
        reference_date=_now_ist().date(),
        lang=lang,
    )


def _format_sms_failure(exc: Exception) -> str:
    """Return a concise single-line 'failed: <reason>' status string."""
    if isinstance(exc, httpx.HTTPStatusError):
        detail = ""
        try:
            body = exc.response.json()
            if isinstance(body, dict):
                detail = str(body.get("message") or body.get("error") or body.get("detail") or "")
        except Exception:
            detail = (exc.response.text or "").strip()
        detail = detail.replace("\n", " ").strip()
        reason = f"HTTP {exc.response.status_code}" + (f" ({detail})" if detail else "")
    else:
        msg = str(exc).replace("\n", " ").strip()
        reason = f"{type(exc).__name__}: {msg}" if msg else type(exc).__name__
    return f"failed: {reason}"[:120]


def send_daily_milk_sms(
    phone_number: str,
    message_text: str,
    db: Optional[Session] = None,
) -> Dict[str, Any]:
    """
    Dispatch a single-line GSM-7 SMS for a daily milk pour and log to `sms_outbox_logs`.
    Selects provider via SMS_PROVIDER ('twilio', 'android_gateway', 'msg91', or 'local'),
    falling back to 'local_outbox' whenever required credentials are absent.
    """
    phone = (phone_number or os.getenv("FARMER_SMS_PHONE") or "+919999999999").strip()
    sms_provider = (os.getenv("SMS_PROVIDER", "local") or "local").strip().lower()

    provider = "local_outbox"
    status = "local_outbox"
    provider_message_id: Optional[str] = None

    if sms_provider == "twilio":
        twilio_sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        twilio_token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        twilio_from = os.getenv("TWILIO_FROM_NUMBER", "").strip()
        if twilio_sid and twilio_token and twilio_from:
            provider = "twilio"
            try:
                resp = httpx.post(
                    f"https://api.twilio.com/2010-04-01/Accounts/{twilio_sid}/Messages.json",
                    data={"From": twilio_from, "To": phone, "Body": message_text},
                    auth=(twilio_sid, twilio_token),
                    timeout=10.0,
                )
                resp.raise_for_status()
                resp_body = resp.json()
                provider_message_id = resp_body.get("sid") if isinstance(resp_body, dict) else None
                status = "sent_twilio"
            except Exception as exc:
                status = _format_sms_failure(exc)

    elif sms_provider == "android_gateway":
        gateway_url = os.getenv("ANDROID_SMS_GATEWAY_URL", "").strip()
        gateway_token = os.getenv("ANDROID_SMS_TOKEN", "").strip()
        if gateway_url and gateway_token:
            provider = "android_gateway"
            try:
                resp = httpx.post(
                    gateway_url,
                    json={"to": phone, "message": message_text},
                    headers={"Authorization": gateway_token, "Content-Type": "application/json"},
                    timeout=10.0,
                )
                resp.raise_for_status()
                try:
                    resp_body = resp.json()
                    if isinstance(resp_body, dict):
                        msg_id = resp_body.get("id") or resp_body.get("messageId") or resp_body.get("message_id")
                        provider_message_id = str(msg_id) if msg_id else None
                except Exception:
                    provider_message_id = None
                status = "sent_android"
            except Exception as exc:
                status = _format_sms_failure(exc)

    elif sms_provider == "msg91":
        msg91_key = os.getenv("MSG91_AUTH_KEY", "").strip()
        msg91_template_id = os.getenv("MSG91_TEMPLATE_ID", "").strip()
        if msg91_key and msg91_template_id:
            provider = "msg91"
            try:
                resp = httpx.post(
                    "https://control.msg91.com/api/v5/flow/",
                    json={
                        "template_id": msg91_template_id,
                        "short_url": "0",
                        "recipients": [
                            {
                                "mobiles": phone.lstrip("+"),
                                "message": message_text,
                            }
                        ],
                    },
                    headers={
                        "authkey": msg91_key,
                        "Content-Type": "application/json",
                        "accept": "application/json",
                    },
                    timeout=10.0,
                )
                resp.raise_for_status()
                resp_body = resp.json()
                if isinstance(resp_body, dict) and resp_body.get("type") == "error":
                    status = f"failed: {resp_body.get('message') or 'msg91_error'}"[:120]
                else:
                    provider_message_id = (
                        str(resp_body.get("request_id") or resp_body.get("message") or "msg91_ok")
                        if isinstance(resp_body, dict)
                        else "msg91_ok"
                    )
                    status = "sent_msg91"
            except Exception as exc:
                status = _format_sms_failure(exc)

    own_db = False
    if db is None:
        from database import SessionLocal
        db = SessionLocal()
        own_db = True

    try:
        sms_log = models.SmsOutboxLog(
            recipient_phone=phone,
            message_text=message_text,
            provider=provider,
            status=status,
            provider_message_id=provider_message_id,
        )
        db.add(sms_log)
        db.commit()
        db.refresh(sms_log)

        return {
            "id": sms_log.id,
            "recipient_phone": sms_log.recipient_phone,
            "message_text": sms_log.message_text,
            "char_count": len(sms_log.message_text),
            "provider": sms_log.provider,
            "status": sms_log.status,
            "provider_message_id": sms_log.provider_message_id,
            "created_at": sms_log.created_at.isoformat() if sms_log.created_at else None,
        }
    finally:
        if own_db:
            db.close()


def _record_dairy_pour_and_send_sms(
    payload: DairyCollectionSyncRequest,
    db: Session,
    idempotency_key: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Shared handler for /collection-sync and /scan-slip.
    Records the daily pour in `dairy_collection_logs` and dispatches ONLY a single-line SMS.
    Does NOT send any WhatsApp message or Sarvam AI voice note.
    Supports idempotent offline queue replay via client_mutation_id / X-Idempotency-Key.
    """
    mutation_id = (
        (payload.client_mutation_id or "").strip()
        or (idempotency_key or "").strip()
        or None
    )
    if mutation_id:
        existing = (
            db.query(models.DairyCollectionLog)
            .filter(models.DairyCollectionLog.client_mutation_id == mutation_id)
            .first()
        )
        if existing:
            month_prefix = (existing.collection_date or "")[:7]
            month_total_val = (
                db.query(func.coalesce(func.sum(models.DairyCollectionLog.total_amount), 0.0))
                .filter(
                    or_(models.DairyCollectionLog.is_locked == True, models.DairyCollectionLog.is_locked.is_(None)),
                    func.upper(func.trim(models.DairyCollectionLog.farmer_id)) == (existing.farmer_id or "").strip().upper(),
                    func.substr(func.trim(models.DairyCollectionLog.collection_date), 1, 7) == month_prefix,
                )
                .scalar()
            )
            return {
                "success": True,
                "idempotent_replay": True,
                "client_mutation_id": existing.client_mutation_id,
                "collection_log": {
                    "id": existing.id,
                    "collection_date": existing.collection_date,
                    "shift": existing.shift,
                    "farmer_id": existing.farmer_id,
                    "society_code": existing.society_code,
                    "operator_name": existing.operator_name,
                    "litres": existing.litres,
                    "fat_pct": existing.fat_pct,
                    "snf_pct": existing.snf_pct,
                    "base_rate": existing.base_rate,
                    "state_incentive": existing.state_incentive,
                    "total_amount": existing.total_amount,
                    "settled_to_finance": bool(existing.settled_to_finance),
                    "is_corrected": bool(existing.is_corrected),
                    "is_locked": True if existing.is_locked is None else bool(existing.is_locked),
                    "source_device": existing.source_device,
                    "integrity_hash": existing.integrity_hash,
                    "client_mutation_id": existing.client_mutation_id,
                },
                "month_total": round(float(month_total_val or 0.0), 2),
                "sms_receipt": None,
            }

    c_date = (payload.collection_date or _now_ist().strftime("%Y-%m-%d")).strip()
    shift = (payload.shift or "AM").strip().upper()
    if shift not in ("AM", "PM"):
        shift = "AM"

    base_rate, incentive, total_amt = _compute_rate_from_chart(
        db=db,
        litres=payload.litres,
        fat_pct=payload.fat_pct,
        snf_pct=payload.snf_pct,
        base_rate_override=payload.base_rate,
        state_incentive_override=payload.state_incentive,
        total_amount_override=payload.total_amount,
    )

    phone, member = _resolve_member_phone(db, payload.farmer_id, payload.recipient_phone)
    resolved_farmer_id = (
        member.farmer_id
        if member
        else (
            payload.farmer_id.strip().upper()
            if payload.farmer_id and payload.farmer_id.strip() and payload.farmer_id.strip() != "-"
            else _resolve_active_member(db)["farmer_id"]
        )
    )
    litres_r = round(payload.litres, 2)
    fat_r = round(payload.fat_pct, 2)
    snf_r = round(payload.snf_pct, 2)
    base_r = round(base_rate, 2)
    inc_r = round(incentive, 2)
    amt_r = round(total_amt, 2)
    source_device = (payload.source_device or "AMCS-IOT-SCALE").strip() or "AMCS-IOT-SCALE"
    integrity_hash = _compute_pour_integrity_hash(
        farmer_id=resolved_farmer_id,
        pour_date=c_date,
        shift=shift,
        litres=litres_r,
        fat=fat_r,
        snf=snf_r,
        amount=amt_r,
    )

    entry = models.DairyCollectionLog(
        collection_date=c_date,
        shift=shift,
        farmer_id=resolved_farmer_id,
        society_code=(payload.society_code or "").strip() or None,
        operator_name=(payload.operator_name or "").strip() or None,
        litres=litres_r,
        fat_pct=fat_r,
        snf_pct=snf_r,
        base_rate=base_r,
        state_incentive=inc_r,
        total_amount=amt_r,
        settled_to_finance=False,
        is_corrected=False,
        is_locked=True,
        source_device=source_device,
        integrity_hash=integrity_hash,
        client_mutation_id=mutation_id,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)

    month_prefix = c_date[:7]
    month_total_val = (
        db.query(func.coalesce(func.sum(models.DairyCollectionLog.total_amount), 0.0))
        .filter(
            or_(models.DairyCollectionLog.is_locked == True, models.DairyCollectionLog.is_locked.is_(None)),
            func.upper(func.trim(models.DairyCollectionLog.farmer_id)) == resolved_farmer_id.strip().upper(),
            func.substr(func.trim(models.DairyCollectionLog.collection_date), 1, 7) == month_prefix,
        )
        .scalar()
    )
    month_total = round(float(month_total_val or 0.0), 2)

    message_text = _format_single_line_dairy_sms(
        collection_date=c_date,
        shift=shift,
        litres=entry.litres,
        fat_pct=entry.fat_pct,
        snf_pct=entry.snf_pct,
        amount=entry.total_amount,
        month_total=month_total,
    )
    sms_receipt = send_daily_milk_sms(phone, message_text, db=db)

    advisory_bundle = _compute_member_advisory_and_incentive(db, resolved_farmer_id)
    health_advisory = advisory_bundle["health_advisory"]
    health_alert_sms_receipt: Optional[Dict[str, Any]] = None
    health_alert_deduplicated = False
    if health_advisory.get("has_health_alert"):
        dedup_marker = f"HEALTH [{resolved_farmer_id} {c_date}]"
        already_sent = (
            db.query(models.SmsOutboxLog.id)
            .filter(models.SmsOutboxLog.message_text.contains(dedup_marker))
            .first()
            is not None
        )
        if already_sent:
            health_alert_deduplicated = True
        else:
            health_sms_text = _format_health_decline_sms(
                farmer_id=resolved_farmer_id,
                collection_date=c_date,
                health_advisory=health_advisory,
            )
            health_alert_sms_receipt = send_daily_milk_sms(phone, health_sms_text, db=db)

    return {
        "success": True,
        "idempotent_replay": False,
        "client_mutation_id": entry.client_mutation_id,
        "collection_log": {
            "id": entry.id,
            "collection_date": entry.collection_date,
            "shift": entry.shift,
            "farmer_id": entry.farmer_id,
            "society_code": entry.society_code,
            "operator_name": entry.operator_name,
            "litres": entry.litres,
            "fat_pct": entry.fat_pct,
            "snf_pct": entry.snf_pct,
            "base_rate": entry.base_rate,
            "state_incentive": entry.state_incentive,
            "total_amount": entry.total_amount,
            "settled_to_finance": entry.settled_to_finance,
            "is_corrected": bool(entry.is_corrected),
            "last_correction_reason": entry.last_correction_reason,
            "is_locked": bool(entry.is_locked),
            "source_device": entry.source_device,
            "integrity_hash": entry.integrity_hash,
        },
        "member": _serialize_dairy_member(member) if member else None,
        "month_total": month_total,
        "sms_receipt": sms_receipt,
        "health_alert_sms_receipt": health_alert_sms_receipt,
        "health_alert_deduplicated": health_alert_deduplicated,
        "health_advisory": health_advisory,
        "whatsapp_sent": False,
        "voice_note_sent": False,
    }


@router.get("/members")
def list_dairy_members(
    q: Optional[str] = Query(None, description="Search by farmer_id, name, or phone_number"),
    search: Optional[str] = Query(None, description="Alias for q"),
    db: Session = Depends(get_db),
):
    """List or search registered dairy society members."""
    term = (q or search or "").strip()
    query = db.query(models.DairyMember)
    if term:
        like_term = f"%{term}%"
        query = query.filter(
            or_(
                models.DairyMember.farmer_id.ilike(like_term),
                models.DairyMember.name.ilike(like_term),
                models.DairyMember.phone_number.ilike(like_term),
                models.DairyMember.village.ilike(like_term),
            )
        )
    rows = query.order_by(models.DairyMember.farmer_id.asc()).all()
    return {
        "members": [_serialize_dairy_member(m) for m in rows],
        "total": len(rows),
    }


@router.post("/members", status_code=201)
def upsert_dairy_member(payload: DairyMemberUpsertRequest, db: Session = Depends(get_db)):
    """
    Register or update a dairy member.
    If farmer_id is omitted or 'AUTO', auto-generates next sequential DCS-NNN ID.
    Accepts full bank_account_number (extracting and storing only the last 3 digits).
    """
    raw_fid = (payload.farmer_id or "").strip().upper()
    auto_generated = not raw_fid or raw_fid == "AUTO"
    fid = _generate_next_farmer_id(db) if auto_generated else raw_fid

    raw_phone = (payload.phone_number or "").strip()
    phone = _normalize_phone_number(raw_phone) if raw_phone else ""

    raw_bank_input = (
        payload.bank_account_number
        if payload.bank_account_number and payload.bank_account_number.strip()
        else payload.bank_account_last3
    )
    sanitized_last3 = _sanitize_bank_last3(raw_bank_input)
    cleaned_bank_name = (payload.bank_name or "").strip() or None

    existing = (
        None
        if auto_generated
        else db.query(models.DairyMember)
        .filter(models.DairyMember.farmer_id.ilike(fid))
        .first()
    )
    if existing:
        existing.farmer_id = fid
        existing.name = payload.name.strip()
        if phone:
            existing.phone_number = phone
        existing.village = (payload.village or "").strip() or existing.village
        existing.cattle_count = payload.cattle_count
        if cleaned_bank_name is not None:
            existing.bank_name = cleaned_bank_name
        if sanitized_last3 is not None:
            existing.bank_account_last3 = sanitized_last3
        if payload.user_id is not None:
            existing.user_id = payload.user_id.strip() or None
        member = existing
    else:
        member = models.DairyMember(
            farmer_id=fid,
            user_id=payload.user_id.strip() if payload.user_id else None,
            name=payload.name.strip(),
            phone_number=phone,
            village=(payload.village or "").strip() or None,
            cattle_count=payload.cattle_count,
            bank_name=cleaned_bank_name,
            bank_account_last3=sanitized_last3,
        )
        db.add(member)

    db.commit()
    db.refresh(member)
    return {
        "success": True,
        "generated_farmer_id": member.farmer_id,
        "member": _serialize_dairy_member(member),
    }


@router.get("/members/{farmer_id}/monthly-history")
def get_member_monthly_history(
    farmer_id: str,
    month: Optional[str] = Query(None, description="Optional YYYY-MM filter, defaults to current month"),
    db: Session = Depends(get_db),
):
    """
    Return a member's profile, all confirmed pours for the selected month (default current month),
    and monthly totals (total_litres_month, total_amount_month).
    """
    _ensure_multi_member_sample_pours(db)
    target_month = (month or _now_ist().strftime("%Y-%m")).strip()
    if not re.match(r"^\d{4}-\d{2}$", target_month):
        raise HTTPException(status_code=422, detail="month must be in YYYY-MM format")

    member = (
        db.query(models.DairyMember)
        .filter(models.DairyMember.farmer_id.ilike(farmer_id.strip()))
        .first()
    )
    if not member:
        raise HTTPException(status_code=404, detail=f"Dairy member {farmer_id} not found")

    logs = (
        db.query(models.DairyCollectionLog)
        .filter(
            func.upper(models.DairyCollectionLog.farmer_id) == member.farmer_id.strip().upper(),
            models.DairyCollectionLog.collection_date.like(f"{target_month}%"),
        )
        .order_by(models.DairyCollectionLog.collection_date.desc(), models.DairyCollectionLog.id.desc())
        .all()
    )

    serialized_pours = _serialize_collection_logs(
        db=db,
        logs=logs,
        default_fid=member.farmer_id,
        member_names_by_fid={member.farmer_id.strip().upper(): member.name},
    )
    total_litres_month = round(sum(float(l.litres or 0) for l in logs), 2)
    total_amount_month = round(sum(float(l.total_amount or 0) for l in logs), 2)
    analytics = _compute_member_advisory_and_incentive(db, member.farmer_id)

    return {
        "month": target_month,
        "member": {
            "farmer_id": member.farmer_id,
            "name": member.name,
            "village": member.village,
            "phone_number": member.phone_number,
            "cattle_count": member.cattle_count,
            "bank_name": member.bank_name,
            "bank_account_last3": member.bank_account_last3,
            "masked_bank_account": f"XXXXXX{member.bank_account_last3}" if member.bank_account_last3 else None,
        },
        "pours": serialized_pours,
        "total_litres_month": total_litres_month,
        "total_amount_month": total_amount_month,
        "pour_count": len(serialized_pours),
        "health_advisory": analytics["health_advisory"],
        "incentive_summary": analytics["incentive_summary"],
        "snf_health_alert": analytics["snf_health_alert"],
    }


@router.get("/passbook/{member_id}")
def get_member_passbook(
    member_id: str,
    month: Optional[str] = Query(None, description="Optional YYYY-MM filter"),
    db: Session = Depends(get_db),
):
    """
    Return a member's Passbook with verified pours (annotated with Ksheera Dhare eligibility),
    health_advisory (3-4 day decline & recovery plan), and incentive_summary (MTD & 30-day).
    """
    _ensure_multi_member_sample_pours(db)
    clean_id = member_id.strip()
    if month and month.strip() and not re.match(r"^\d{4}-\d{2}$", month.strip()):
        raise HTTPException(status_code=422, detail="month must be in YYYY-MM format")

    member = (
        db.query(models.DairyMember)
        .filter(models.DairyMember.farmer_id.ilike(clean_id))
        .first()
    )
    has_pours = (
        db.query(models.DairyCollectionLog.id)
        .filter(func.upper(func.trim(models.DairyCollectionLog.farmer_id)) == clean_id.upper())
        .first()
        is not None
    )
    if not member and not has_pours:
        raise HTTPException(status_code=404, detail=f"Dairy member {member_id} not found")

    target_fid = member.farmer_id if member else clean_id.upper()
    payload = _build_pours_payload(
        db=db,
        month=month,
        farmer_id=target_fid,
        mine_only=True,
    )
    if member:
        member_obj = {
            "farmer_id": member.farmer_id,
            "name": member.name,
            "village": member.village,
            "phone_number": member.phone_number,
            "cattle_count": member.cattle_count,
            "bank_name": member.bank_name,
            "bank_account_last3": member.bank_account_last3,
            "masked_bank_account": f"XXXXXX{member.bank_account_last3}" if member.bank_account_last3 else None,
        }
    else:
        member_obj = {
            "farmer_id": target_fid,
            "name": target_fid,
            "village": None,
            "phone_number": None,
            "cattle_count": 1,
            "bank_name": None,
            "bank_account_last3": None,
            "masked_bank_account": None,
        }
        payload["active_member"] = member_obj

    payload["member"] = member_obj
    payload["pour_count"] = len(payload["pours"])
    return payload


def _validate_amcs_sensor_ranges(litres: float, fat_val: float, snf_val: float) -> Optional[str]:
    """Validate AMCS scale/analyzer readings against physical milk bounds."""
    issues = []
    if litres <= 0:
        issues.append(f"Litres={litres}L (must be > 0)")
    if fat_val < 2.0 or fat_val > 10.0:
        issues.append(f"Fat={fat_val}% (expected 2.0-10.0%)")
    if snf_val < 6.0 or snf_val > 11.0:
        issues.append(f"SNF={snf_val}% (expected 6.0-11.0%)")
    if not issues:
        return None
    return (
        f"Calibration warning: AMCS analyzer reading out of range ({', '.join(issues)}). "
        "Auto-confirmation rejected; please recalibrate weighing scale and Fat/SNF analyzer."
    )


def _process_amcs_entries(entries: List[AmcsSyncEntry], db: Session) -> Dict[str, Any]:
    results = []
    confirmed_count = 0
    rejected_warnings: List[str] = []

    for item in entries:
        fat_val = item.fat if item.fat is not None else item.fat_pct
        snf_val = item.snf if item.snf is not None else item.snf_pct
        if fat_val is None or snf_val is None:
            raise HTTPException(status_code=422, detail=f"fat and snf are required for farmer {item.farmer_id}")

        c_date = (item.collection_date or _now_ist().strftime("%Y-%m-%d")).strip()
        shift = (item.shift or "AM").strip().upper()
        if shift not in ("AM", "PM"):
            shift = "AM"

        phone, member = _resolve_member_phone(db, item.farmer_id)
        resolved_fid = member.farmer_id if member else item.farmer_id.strip().upper()

        is_manual_override = bool(item.manual_override) or (
            (item.iot_litres is not None and abs(float(item.litres) - float(item.iot_litres)) > 0.001)
            or (item.iot_fat is not None and abs(float(fat_val) - float(item.iot_fat)) > 0.001)
            or (item.iot_snf is not None and abs(float(snf_val) - float(item.iot_snf)) > 0.001)
        )
        if is_manual_override:
            details = (
                f"Pre-confirmation manual override blocked on {resolved_fid} ({c_date} {shift}). "
                f"Submitted L:{item.litres} F:{fat_val}% S:{snf_val}% vs IoT L:{item.iot_litres} F:{item.iot_fat}% S:{item.iot_snf}%."
            )
            sms_summary = (
                f"Pre-confirm override blocked ({c_date} {shift} "
                f"L:{item.litres:g} F:{fat_val:g} S:{snf_val:g})."
            )
            _log_security_alert_and_notify(
                db=db,
                alert_type="TAMPER_ATTEMPT",
                farmer_id=resolved_fid,
                pour_id=None,
                details=details,
                operator_name=item.operator_name,
                sms_summary=sms_summary,
                notify_farmer=True,
                notify_supervisor=True,
            )
            raise HTTPException(
                status_code=403,
                detail="Confirmed/queued AMCS IoT sensor values cannot be manually overridden. TAMPER_ATTEMPT logged.",
            )

        calibration_warning = _validate_amcs_sensor_ranges(float(item.litres), float(fat_val), float(snf_val))
        if calibration_warning:
            sms_summary = (
                f"Out-of-range L:{item.litres:g} F:{fat_val:g}% S:{snf_val:g}%. "
                "Auto-confirm blocked; recalibrate."
            )
            sec_out = _log_security_alert_and_notify(
                db=db,
                alert_type="HARDWARE_MALFUNCTION",
                farmer_id=resolved_fid,
                pour_id=None,
                details=calibration_warning,
                operator_name=item.operator_name,
                sms_summary=sms_summary,
                notify_farmer=False,
                notify_supervisor=True,
            )
            rejected_warnings.append(f"[{resolved_fid}] {calibration_warning}")
            results.append({
                "status": "rejected_hardware_malfunction",
                "society_code": item.society_code,
                "farmer_id": resolved_fid,
                "farmer_name": member.name if member else None,
                "operator_name": item.operator_name,
                "calibration_warning": calibration_warning,
                "security_alert": sec_out["alert"],
            })
            continue

        if item.confirmed:
            sync_req = DairyCollectionSyncRequest(
                collection_date=c_date,
                shift=shift,
                farmer_id=resolved_fid,
                society_code=item.society_code,
                operator_name=item.operator_name,
                source_device=item.source_device or "AMCS-IOT-SCALE",
                litres=item.litres,
                fat_pct=fat_val,
                snf_pct=snf_val,
                recipient_phone=phone,
                client_mutation_id=item.client_mutation_id,
            )
            saved = _record_dairy_pour_and_send_sms(sync_req, db)
            confirmed_count += 1
            results.append({
                "status": "confirmed_synced",
                "society_code": item.society_code,
                "farmer_id": resolved_fid,
                "farmer_name": member.name if member else None,
                "phone_number": phone,
                "operator_name": item.operator_name,
                "collection_log": saved["collection_log"],
                "month_total": saved["month_total"],
                "sms_receipt": saved["sms_receipt"],
            })
        else:
            base_rate, incentive, total_amt = _compute_rate_from_chart(
                db=db,
                litres=item.litres,
                fat_pct=fat_val,
                snf_pct=snf_val,
            )
            results.append({
                "status": "pending_confirmation",
                "society_code": item.society_code,
                "farmer_id": resolved_fid,
                "farmer_name": member.name if member else None,
                "phone_number": phone,
                "operator_name": item.operator_name,
                "preview": {
                    "collection_date": c_date,
                    "shift": shift,
                    "litres": round(item.litres, 2),
                    "fat_pct": round(fat_val, 2),
                    "snf_pct": round(snf_val, 2),
                    "base_rate": base_rate,
                    "state_incentive": incentive,
                    "total_amount": total_amt,
                },
            })

    if confirmed_count == 0 and rejected_warnings:
        raise HTTPException(
            status_code=422,
            detail=rejected_warnings[0] if len(rejected_warnings) == 1 else " | ".join(rejected_warnings),
        )

    return {
        "success": len(rejected_warnings) == 0,
        "processed_count": len(results),
        "confirmed_count": confirmed_count,
        "rejected_count": len(rejected_warnings),
        "calibration_warnings": rejected_warnings,
        "results": results,
    }


def _require_amcs_sync_or_demo_admin(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    x_amcs_api_key: Optional[str] = Header(None, alias="X-AMCS-API-Key"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Allow hardware AMCS bridge via valid X-AMCS-API-Key or admin JWT unconditionally.
    When ENABLE_DEMO_CONTROLS is False, non-admin users (including farmer/amcs_operator)
    receive HTTP 403 on the simulated AMCS operator confirm endpoint.
    """
    import hmac as _hmac

    if x_amcs_api_key is not None:
        provided = x_amcs_api_key.strip()
        if provided and _hmac.compare_digest(provided, config.AMCS_API_KEY):
            return {
                "id": 0,
                "role": "amcs_operator",
                "full_name": "AMCS Local Bridge",
                "linked_entity_id": "DCS-KA-101",
                "auth_type": "api_key",
            }
        raise HTTPException(status_code=401, detail="Invalid X-AMCS-API-Key header")

    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        if not config.is_demo_controls_enabled():
            raise HTTPException(
                status_code=403,
                detail="Demo/simulation controls are disabled; admin privileges required.",
            )
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Please log in.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    current_user = get_current_user(credentials=credentials, db=db)
    role = current_user.get("role")
    if role == "admin":
        return current_user
    if not config.is_demo_controls_enabled():
        raise HTTPException(
            status_code=403,
            detail="Demo/simulation controls are disabled; admin privileges required.",
        )
    if role != "amcs_operator":
        raise HTTPException(
            status_code=403,
            detail="Only authenticated Milk Collection Center (amcs_operator) or admin accounts can perform this action.",
        )
    return current_user


@router.post("/amcs-sync", status_code=201)
def sync_amcs_collection(
    payload: Union[AmcsBatchSyncRequest, List[AmcsSyncEntry], AmcsSyncEntry],
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key"),
    db: Session = Depends(get_db),
    _operator: Dict[str, Any] = Depends(_require_amcs_sync_or_demo_admin),
):
    """
    AMCS computer / collection center operator sync endpoint.
    Accepts single or batch JSON entries, calculates rate/amount from the Fat/SNF chart,
    looks up farmer phone_number in dairy_members, saves pours, and dispatches SMS when confirmed.
    """
    if isinstance(payload, AmcsBatchSyncRequest):
        entries = payload.entries
    elif isinstance(payload, list):
        entries = payload
    else:
        entries = [payload]

    if not entries:
        raise HTTPException(status_code=422, detail="At least one AMCS entry is required")

    if x_idempotency_key and len(entries) == 1 and not entries[0].client_mutation_id:
        entries[0].client_mutation_id = x_idempotency_key.strip()

    return _process_amcs_entries(entries, db)


@router.post("/amcs-csv", status_code=201)
async def sync_amcs_csv(
    file: UploadFile = File(...),
    society_code: str = Form("DCS-KA-101"),
    operator_name: str = Form("AMCS CSV Operator"),
    confirmed: bool = Form(True),
    db: Session = Depends(get_db),
    _operator: Dict[str, Any] = Depends(require_amcs_operator_or_api_key),
):
    """Upload an AMCS session CSV file and sync confirmed pours with automated SMS alerts."""
    raw = await file.read()
    try:
        text_content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text_content = raw.decode("latin-1")

    reader = csv.DictReader(io.StringIO(text_content))
    if not reader.fieldnames:
        raise HTTPException(status_code=422, detail="CSV file is empty or missing headers")

    entries: List[AmcsSyncEntry] = []
    for idx, row in enumerate(reader, start=2):
        norm_row = {str(k).strip().lower(): (str(v).strip() if v is not None else "") for k, v in row.items() if k is not None}
        fid = norm_row.get("farmer_id") or norm_row.get("member_id") or norm_row.get("id")
        if not fid:
            continue
        try:
            litres = float(norm_row.get("litres") or norm_row.get("qty") or 0)
            fat_val = float(norm_row.get("fat") or norm_row.get("fat_pct") or 0)
            snf_val = float(norm_row.get("snf") or norm_row.get("snf_pct") or 0)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Invalid numeric value on CSV line {idx}: {exc}")

        row_confirmed_raw = norm_row.get("confirmed", "").lower()
        row_confirmed = confirmed if not row_confirmed_raw else row_confirmed_raw in ("1", "true", "yes", "y")

        entries.append(
            AmcsSyncEntry(
                society_code=norm_row.get("society_code") or society_code,
                farmer_id=fid,
                shift=(norm_row.get("shift") or "AM").upper(),
                litres=litres,
                fat=fat_val,
                snf=snf_val,
                operator_name=norm_row.get("operator_name") or operator_name,
                confirmed=row_confirmed,
                collection_date=norm_row.get("collection_date") or norm_row.get("date") or None,
            )
        )

    if not entries:
        raise HTTPException(status_code=422, detail="No valid pour rows found in CSV")

    res = _process_amcs_entries(entries, db)
    res["filename"] = file.filename
    return res


@router.patch("/pours/{pour_id}")
def correct_dairy_pour(
    pour_id: int,
    payload: Optional[PourCorrectionRequest] = Body(None),
    db: Session = Depends(get_db),
    _operator: Dict[str, Any] = Depends(require_amcs_operator_or_api_key),
):
    """
    Immutable AMCS IoT Guard: Confirmed / SMS-sent milk pours are permanently locked.
    Any edit attempt is blocked with HTTP 403, logged as a TAMPER_ATTEMPT, and triggers
    single-line GSM-7 security SMS alerts to both farmer and supervisor.
    """
    entry = db.query(models.DairyCollectionLog).filter(models.DairyCollectionLog.id == pour_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail=f"Dairy pour {pour_id} not found")

    operator = (payload.edited_by if payload and payload.edited_by else None) or "Unknown Operator"
    reason = (payload.reason if payload and payload.reason else None) or "Unauthorized edit attempt"
    attempted_parts = []
    if payload:
        if payload.litres is not None:
            attempted_parts.append(f"L:{payload.litres}")
        req_fat = payload.fat if payload.fat is not None else payload.fat_pct
        if req_fat is not None:
            attempted_parts.append(f"F:{req_fat}%")
        req_snf = payload.snf if payload.snf is not None else payload.snf_pct
        if req_snf is not None:
            attempted_parts.append(f"S:{req_snf}%")
    attempted_str = " ".join(attempted_parts) if attempted_parts else "edit request"

    details = (
        f"Blocked PATCH on locked Pour #{entry.id} ({entry.collection_date} {entry.shift}, "
        f"locked {entry.litres}L F:{entry.fat_pct}% S:{entry.snf_pct}% Rs.{entry.total_amount}). "
        f"Attempted: {attempted_str}. Reason: {reason}"
    )
    sms_summary = (
        f"Blocked edit on locked Pour #{entry.id} ({entry.collection_date} {entry.shift}) "
        f"by {operator}."
    )
    _log_security_alert_and_notify(
        db=db,
        alert_type="TAMPER_ATTEMPT",
        farmer_id=entry.farmer_id,
        pour_id=entry.id,
        details=details,
        operator_name=operator,
        sms_summary=sms_summary,
        notify_farmer=True,
        notify_supervisor=True,
    )
    raise HTTPException(
        status_code=403,
        detail="Confirmed AMCS IoT records are immutable and cannot be edited",
    )


@router.post("/collection-sync", status_code=201)
def sync_dairy_collection(
    payload: DairyCollectionSyncRequest,
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key"),
    db: Session = Depends(get_db),
):
    """Record a daily milk pour and send a single-line SMS alert (no WhatsApp/voice)."""
    return _record_dairy_pour_and_send_sms(payload, db, idempotency_key=x_idempotency_key)


@router.post("/scan-slip", status_code=201)
def scan_dairy_slip(
    payload: DairyCollectionSyncRequest,
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key"),
    db: Session = Depends(get_db),
):
    """Record a scanned milk slip pour and send a single-line SMS alert (no WhatsApp/voice)."""
    return _record_dairy_pour_and_send_sms(payload, db, idempotency_key=x_idempotency_key)


def _ensure_multi_member_sample_pours(db: Session) -> None:
    """
    Seed sample confirmed pours for DCS-101, DCS-102, DCS-103, DCS-104, and DCS-105
    if currently only one (or zero) distinct member has recorded pours.
    """
    existing_fids = {
        (row[0] or "").strip().upper()
        for row in db.query(models.DairyCollectionLog.farmer_id).distinct().all()
        if row[0] and row[0].strip() and row[0].strip() != "-"
    }
    if len(existing_fids) > 1:
        return

    today = _now_ist()
    today_str = today.strftime("%Y-%m-%d")
    yesterday = today - timedelta(days=1)
    yesterday_str = (
        yesterday.strftime("%Y-%m-%d")
        if yesterday.strftime("%Y-%m") == today.strftime("%Y-%m")
        else today_str
    )

    sample_specs = [
        ("DCS-101", today_str, "AM", 14.0, 4.3, 8.6),
        ("DCS-101", today_str, "PM", 11.5, 4.5, 8.7),
        ("DCS-102", today_str, "AM", 9.5, 4.6, 8.7),
        ("DCS-102", today_str, "PM", 8.0, 4.8, 8.8),
        ("DCS-103", today_str, "AM", 18.2, 6.2, 9.0),
        ("DCS-103", today_str, "PM", 15.5, 6.4, 9.1),
        ("DCS-104", today_str, "AM", 11.0, 4.1, 8.5),
        ("DCS-104", yesterday_str, "PM", 10.5, 4.3, 8.6),
        ("DCS-105", today_str, "AM", 16.4, 4.9, 8.8),
        ("DCS-105", today_str, "PM", 14.0, 5.1, 8.9),
    ]

    added = False
    for fid, p_date, shift, litres, fat_pct, snf_pct in sample_specs:
        if fid in existing_fids and shift == "AM":
            continue
        base_rate, incentive, total_amt = _compute_rate_from_chart(
            db=db, litres=litres, fat_pct=fat_pct, snf_pct=snf_pct
        )
        litres_r = round(litres, 2)
        fat_r = round(fat_pct, 2)
        snf_r = round(snf_pct, 2)
        amt_r = round(total_amt, 2)
        integrity_hash = _compute_pour_integrity_hash(
            farmer_id=fid,
            pour_date=p_date,
            shift=shift,
            litres=litres_r,
            fat=fat_r,
            snf=snf_r,
            amount=amt_r,
        )
        db.add(models.DairyCollectionLog(
            collection_date=p_date,
            shift=shift,
            farmer_id=fid,
            society_code="DCS-KA-101",
            operator_name="AMCS Operator",
            litres=litres_r,
            fat_pct=fat_r,
            snf_pct=snf_r,
            base_rate=round(base_rate, 2),
            state_incentive=round(incentive, 2),
            total_amount=amt_r,
            settled_to_finance=False,
            is_corrected=False,
            is_locked=True,
            source_device="AMCS-IOT-SCALE",
            integrity_hash=integrity_hash,
        ))
        added = True

    if added:
        db.commit()


def _serialize_collection_logs(
    db: Session,
    logs: List[models.DairyCollectionLog],
    default_fid: str,
    member_names_by_fid: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Serialize DairyCollectionLog rows with audit trails, integrity seals, and member_name."""
    if member_names_by_fid is None:
        member_names_by_fid = {
            m.farmer_id.strip().upper(): m.name
            for m in db.query(models.DairyMember).all()
            if m.farmer_id
        }

    pour_ids = [l.id for l in logs]
    audits_by_pour: Dict[int, List[Dict[str, Any]]] = {}
    if pour_ids:
        audit_rows = (
            db.query(models.DairyPourAudit)
            .filter(models.DairyPourAudit.pour_id.in_(pour_ids))
            .order_by(models.DairyPourAudit.id.desc())
            .all()
        )
        for a in audit_rows:
            audits_by_pour.setdefault(a.pour_id, []).append({
                "id": a.id,
                "pour_id": a.pour_id,
                "farmer_id": a.farmer_id,
                "old_litres": a.old_litres,
                "new_litres": a.new_litres,
                "old_fat": a.old_fat,
                "new_fat": a.new_fat,
                "old_snf": a.old_snf,
                "new_snf": a.new_snf,
                "old_amount": a.old_amount,
                "new_amount": a.new_amount,
                "reason": a.reason,
                "edited_by": a.edited_by,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            })

    serialized_logs: List[Dict[str, Any]] = []
    for l in logs:
        raw_fid = (l.farmer_id or "").strip()
        row_fid = default_fid if (not raw_fid or raw_fid == "-") else raw_fid
        member_name = member_names_by_fid.get(row_fid.upper())
        incentive_eligible, missed_incentive_rs = compute_pour_incentive_status(
            float(l.litres or 0.0), float(l.snf_pct or 0.0)
        )
        serialized_logs.append({
            "id": l.id,
            "collection_date": l.collection_date,
            "shift": l.shift,
            "farmer_id": row_fid,
            "member_name": member_name,
            "society_code": l.society_code,
            "operator_name": l.operator_name,
            "litres": l.litres,
            "fat_pct": l.fat_pct,
            "snf_pct": l.snf_pct,
            "base_rate": l.base_rate,
            "state_incentive": l.state_incentive,
            "total_amount": l.total_amount,
            "incentive_eligible": incentive_eligible,
            "missed_incentive_rs": missed_incentive_rs,
            "settled_to_finance": bool(l.settled_to_finance),
            "is_corrected": bool(l.is_corrected),
            "last_correction_reason": l.last_correction_reason,
            "is_locked": True if l.is_locked is None else bool(l.is_locked),
            "source_device": l.source_device or "AMCS-IOT-SCALE",
            "integrity_hash": l.integrity_hash
            or _compute_pour_integrity_hash(
                farmer_id=row_fid,
                pour_date=l.collection_date,
                shift=l.shift,
                litres=l.litres,
                fat=l.fat_pct,
                snf=l.snf_pct,
                amount=l.total_amount,
            ),
            "audits": audits_by_pour.get(l.id, []),
        })
    return serialized_logs


def _build_pours_payload(
    db: Session,
    month: Optional[str] = None,
    farmer_id: Optional[str] = None,
    shift: Optional[str] = None,
    collection_date: Optional[str] = None,
    mine_only: bool = False,
) -> Dict[str, Any]:
    """Build society-wide (or filtered) pours response with member_name, distinct count, and today's AM/PM KPIs."""
    _ensure_multi_member_sample_pours(db)
    active_member = _resolve_active_member(db, farmer_id)
    default_fid = active_member["farmer_id"]

    member_names_by_fid = {
        m.farmer_id.strip().upper(): m.name
        for m in db.query(models.DairyMember).all()
        if m.farmer_id
    }

    q = db.query(models.DairyCollectionLog)
    if month and month.strip():
        q = q.filter(models.DairyCollectionLog.collection_date.like(f"{month.strip()}%"))
    if collection_date and collection_date.strip():
        q = q.filter(models.DairyCollectionLog.collection_date == collection_date.strip())
    if shift and shift.strip().upper() in ("AM", "PM"):
        q = q.filter(func.upper(models.DairyCollectionLog.shift) == shift.strip().upper())
    if mine_only or (farmer_id and farmer_id.strip()):
        target_fid = (farmer_id.strip() if farmer_id and farmer_id.strip() else default_fid).upper()
        if target_fid == default_fid.strip().upper():
            member_filter = or_(
                func.upper(func.trim(models.DairyCollectionLog.farmer_id)) == target_fid,
                models.DairyCollectionLog.farmer_id.is_(None),
                func.trim(models.DairyCollectionLog.farmer_id) == "",
                func.trim(models.DairyCollectionLog.farmer_id) == "-",
            )
        else:
            member_filter = func.upper(func.trim(models.DairyCollectionLog.farmer_id)) == target_fid
        q = q.filter(member_filter)
    else:
        member_filter = None

    logs = q.order_by(
        models.DairyCollectionLog.collection_date.desc(),
        models.DairyCollectionLog.id.desc(),
    ).all()

    serialized_logs = _serialize_collection_logs(
        db=db,
        logs=logs,
        default_fid=default_fid,
        member_names_by_fid=member_names_by_fid,
    )

    distinct_members_count = len({
        item["farmer_id"].strip().upper()
        for item in serialized_logs
        if item.get("farmer_id") and item["farmer_id"].strip() != "-"
    })

    current_month, today_str, month_start_str, next_month_start_str = _ist_month_bounds()
    norm_date_expr = func.substr(func.trim(models.DairyCollectionLog.collection_date), 1, 10)
    mtd_query = db.query(
        func.coalesce(func.sum(models.DairyCollectionLog.total_amount), 0.0),
        func.coalesce(func.sum(models.DairyCollectionLog.litres), 0.0),
    ).filter(
        or_(models.DairyCollectionLog.is_locked == True, models.DairyCollectionLog.is_locked.is_(None)),
        norm_date_expr >= month_start_str,
        norm_date_expr < next_month_start_str,
    )
    if member_filter is not None:
        mtd_query = mtd_query.filter(member_filter)
    mtd_row = mtd_query.first()
    mtd_total = round(float((mtd_row[0] if mtd_row else 0.0) or 0.0), 2)
    mtd_litres = round(float((mtd_row[1] if mtd_row else 0.0) or 0.0), 2)
    unsettled_logs = [l for l in logs if not l.settled_to_finance]
    unsettled_total = round(sum(l.total_amount for l in unsettled_logs), 2)
    unsettled_litres = round(sum(l.litres for l in unsettled_logs), 2)

    today_am_logs = [
        l for l in logs
        if (l.collection_date or "").strip()[:10] == today_str and (l.shift or "").strip().upper() == "AM"
    ]
    today_pm_logs = [
        l for l in logs
        if (l.collection_date or "").strip()[:10] == today_str and (l.shift or "").strip().upper() == "PM"
    ]

    analytics_fid = (
        farmer_id.strip().upper()
        if farmer_id and farmer_id.strip()
        else default_fid.strip().upper()
    )
    analytics = _compute_member_advisory_and_incentive(
        db=db,
        farmer_id=analytics_fid,
        default_fid=default_fid,
    )

    return {
        "active_member": active_member,
        "logs": serialized_logs,
        "pours": serialized_logs,
        "distinct_members_count": distinct_members_count,
        "current_month": current_month,
        "today_date": today_str,
        "today_am_litres": round(sum(l.litres for l in today_am_logs), 2),
        "today_pm_litres": round(sum(l.litres for l in today_pm_logs), 2),
        "today_am_amount": round(sum(l.total_amount for l in today_am_logs), 2),
        "today_pm_amount": round(sum(l.total_amount for l in today_pm_logs), 2),
        "today_am_count": len(today_am_logs),
        "today_pm_count": len(today_pm_logs),
        "month_to_date_total": mtd_total,
        "month_to_date_litres": mtd_litres,
        "unsettled_total": unsettled_total,
        "unsettled_litres": unsettled_litres,
        "unsettled_count": len(unsettled_logs),
        "health_advisory": analytics["health_advisory"],
        "incentive_summary": analytics["incentive_summary"],
        "snf_health_alert": analytics["snf_health_alert"],
    }


@router.get("/pours")
def get_society_pours(
    month: Optional[str] = Query(None, description="Optional YYYY-MM filter"),
    shift: Optional[str] = Query(None, description="Optional AM or PM filter"),
    collection_date: Optional[str] = Query(None, description="Optional YYYY-MM-DD filter"),
    farmer_id: Optional[str] = Query(None, description="Optional farmer_id filter"),
    db: Session = Depends(get_db),
):
    """Return confirmed milk pours across all society members with member_name and distinct_members_count."""
    return _build_pours_payload(
        db=db,
        month=month,
        farmer_id=farmer_id,
        shift=shift,
        collection_date=collection_date,
        mine_only=False,
    )


@router.get("/collection-logs")
def get_dairy_collection_logs(
    month: Optional[str] = Query(None, description="Optional YYYY-MM filter"),
    farmer_id: Optional[str] = Query(None, description="Optional farmer_id context"),
    mine_only: bool = Query(False, description="When true, filter logs to the active member only"),
    db: Session = Depends(get_db),
):
    """Return daily milk pours, active beneficiary profile, month-to-date total, and unsettled balance."""
    return _build_pours_payload(
        db=db,
        month=month,
        farmer_id=farmer_id,
        mine_only=mine_only,
    )


@router.get("/security-alerts")
def get_dairy_security_alerts(
    limit: int = Query(50, ge=1, le=200),
    alert_type: Optional[str] = Query(None, description="Optional TAMPER_ATTEMPT or HARDWARE_MALFUNCTION filter"),
    db: Session = Depends(get_db),
    _operator: Dict[str, Any] = Depends(require_role("amcs_operator", "admin")),
):
    """Return tamper attempts and AMCS hardware calibration/malfunction alerts."""
    q = db.query(models.DairySecurityAlert)
    if alert_type:
        q = q.filter(models.DairySecurityAlert.alert_type == alert_type.strip().upper())
    rows = q.order_by(models.DairySecurityAlert.id.desc()).limit(limit).all()
    return {
        "alerts": [_serialize_security_alert(a) for a in rows],
        "total": len(rows),
    }


@router.get("/sms-logs")
def get_dairy_sms_logs(
    limit: int = Query(15, ge=1, le=100),
    db: Session = Depends(get_db),
    _operator: Dict[str, Any] = Depends(require_role("amcs_operator", "admin")),
):
    """Return recent single-line dairy SMS alerts from sms_outbox_logs."""
    rows = db.query(models.SmsOutboxLog).order_by(models.SmsOutboxLog.id.desc()).limit(limit).all()
    return {
        "sms_logs": [
            {
                "id": r.id,
                "recipient_phone": r.recipient_phone,
                "message_text": r.message_text,
                "char_count": len(r.message_text),
                "provider": r.provider,
                "status": r.status,
                "provider_message_id": r.provider_message_id,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


# ============================================================================
# AUTHORIZED CATTLE MILK YIELD CERTIFICATES (CRYPTOGRAPHICALLY SEALED)
# ============================================================================


class IssueMilkYieldCertificateRequest(BaseModel):
    farmer_id: str
    pashu_aadhaar_tag: Optional[str] = None
    cattle_breed: str
    lactation_info: str
    period_days: int = 30
    authorized_by: str
    society_code: Optional[str] = None

    @field_validator("farmer_id", "cattle_breed", "lactation_info", "authorized_by")
    @classmethod
    def check_non_empty(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if not cleaned:
            raise ValueError("Field cannot be empty")
        return cleaned

    @field_validator("period_days")
    @classmethod
    def check_period_days(cls, v: int) -> int:
        if v not in (30, 60, 90):
            raise ValueError("period_days must be 30, 60, or 90")
        return v

    @field_validator("pashu_aadhaar_tag")
    @classmethod
    def check_pashu_tag(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = re.sub(r"[\s\-]+", "", v.strip())
        if not cleaned:
            return None
        if not re.match(r"^\d{12}$", cleaned):
            raise ValueError("pashu_aadhaar_tag must be a 12-digit numeric ear-tag ID")
        return cleaned


def _serialize_milk_yield_certificate(cert: models.MilkYieldCertificate) -> Dict[str, Any]:
    frontend_base = _get_frontend_url()
    verification_path = f"/verify-certificate/{cert.cert_number}"
    return {
        "id": cert.id,
        "cert_number": cert.cert_number,
        "farmer_id": cert.farmer_id,
        "member_name": cert.member_name,
        "village": cert.village,
        "society_code": cert.society_code or "DCS-KA-101",
        "pashu_aadhaar_tag": cert.pashu_aadhaar_tag,
        "cattle_breed": cert.cattle_breed,
        "lactation_info": cert.lactation_info,
        "period_days": cert.period_days,
        "start_date": cert.start_date,
        "end_date": cert.end_date,
        "total_pours": cert.total_pours,
        "total_litres": round(float(cert.total_litres or 0), 2),
        "avg_daily_litres": round(float(cert.avg_daily_litres or 0), 2),
        "peak_day_litres": round(float(cert.peak_day_litres or 0), 2),
        "avg_fat": round(float(cert.avg_fat or 0), 2),
        "avg_snf": round(float(cert.avg_snf or 0), 2),
        "authorized_by": cert.authorized_by,
        "ledger_digest_hash": cert.ledger_digest_hash,
        "status": cert.status,
        "issued_at": cert.issued_at.isoformat() if cert.issued_at else None,
        "verification_path": verification_path,
        "verification_url": f"{frontend_base}{verification_path}",
    }


def _generate_next_cert_number(db: Session, farmer_id: str) -> str:
    clean_fid = re.sub(r"[^A-Z0-9]", "", farmer_id.strip().upper()) or "DCS"
    year = datetime.now().strftime("%Y")
    prefix = f"MYC-{clean_fid}-{year}-"
    existing = (
        db.query(models.MilkYieldCertificate.cert_number)
        .filter(models.MilkYieldCertificate.cert_number.like(f"{prefix}%"))
        .all()
    )
    max_seq = 0
    for (num,) in existing:
        if not num:
            continue
        tail = num[len(prefix):]
        if tail.isdigit():
            max_seq = max(max_seq, int(tail))
    return f"{prefix}{max_seq + 1:03d}"


@router.post("/certificates/issue", status_code=201)
def issue_milk_yield_certificate(
    payload: IssueMilkYieldCertificateRequest,
    db: Session = Depends(get_db),
    _operator: Dict[str, Any] = Depends(require_amcs_operator_or_api_key),
):
    """
    Issue an Authorized Cattle Milk Yield Certificate derived strictly from
    confirmed (is_locked = 1) AMCS pours, sealed with a SHA-256 ledger digest.
    """
    _ensure_multi_member_sample_pours(db)
    member = (
        db.query(models.DairyMember)
        .filter(models.DairyMember.farmer_id.ilike(payload.farmer_id))
        .first()
    )
    if not member:
        raise HTTPException(status_code=404, detail=f"Dairy member {payload.farmer_id} not found")

    fid_upper = member.farmer_id.strip().upper()
    all_locked_pours = (
        db.query(models.DairyCollectionLog)
        .filter(
            func.upper(models.DairyCollectionLog.farmer_id) == fid_upper,
            models.DairyCollectionLog.is_locked == True,
        )
        .order_by(models.DairyCollectionLog.collection_date.asc(), models.DairyCollectionLog.id.asc())
        .all()
    )
    if not all_locked_pours:
        raise HTTPException(
            status_code=400,
            detail=f"No confirmed locked milk pours found for {member.farmer_id}. Confirm AMCS pours first.",
        )

    today = _now_ist()
    today_str = today.strftime("%Y-%m-%d")
    window_start_str = (today - timedelta(days=payload.period_days - 1)).strftime("%Y-%m-%d")
    window_pours = [
        p for p in all_locked_pours
        if p.collection_date and window_start_str <= p.collection_date <= today_str
    ]
    constituent_pours = window_pours if window_pours else all_locked_pours

    daily_totals: Dict[str, float] = {}
    pour_hashes: List[str] = []
    total_litres_raw = 0.0
    fat_weighted_sum = 0.0
    snf_weighted_sum = 0.0

    for p in constituent_pours:
        litres_val = float(p.litres or 0.0)
        fat_val = float(p.fat_pct or 0.0)
        snf_val = float(p.snf_pct or 0.0)
        total_litres_raw += litres_val
        fat_weighted_sum += fat_val * litres_val
        snf_weighted_sum += snf_val * litres_val
        daily_totals[p.collection_date] = daily_totals.get(p.collection_date, 0.0) + litres_val

        p_hash = p.integrity_hash or _compute_pour_integrity_hash(
            farmer_id=fid_upper,
            pour_date=p.collection_date,
            shift=p.shift,
            litres=litres_val,
            fat=fat_val,
            snf=snf_val,
            amount=float(p.total_amount or 0.0),
        )
        pour_hashes.append(p_hash)

    distinct_days = max(1, len(daily_totals))
    total_litres = round(total_litres_raw, 2)
    avg_daily_litres = round(total_litres_raw / distinct_days, 2)
    peak_day_litres = round(max(daily_totals.values()), 2)
    if total_litres_raw > 0:
        avg_fat = round(fat_weighted_sum / total_litres_raw, 2)
        avg_snf = round(snf_weighted_sum / total_litres_raw, 2)
    else:
        avg_fat = round(sum(float(p.fat_pct or 0.0) for p in constituent_pours) / len(constituent_pours), 2)
        avg_snf = round(sum(float(p.snf_pct or 0.0) for p in constituent_pours) / len(constituent_pours), 2)

    start_date = min(p.collection_date for p in constituent_pours)
    end_date = max(p.collection_date for p in constituent_pours)
    society_code = (
        (payload.society_code or "").strip()
        or next((p.society_code for p in constituent_pours if p.society_code), None)
        or "DCS-KA-101"
    )
    ledger_digest_hash = hashlib.sha256("|".join(pour_hashes).encode("utf-8")).hexdigest()
    cert_number = _generate_next_cert_number(db, member.farmer_id)

    cert = models.MilkYieldCertificate(
        cert_number=cert_number,
        farmer_id=member.farmer_id,
        member_name=member.name,
        village=member.village,
        society_code=society_code,
        pashu_aadhaar_tag=payload.pashu_aadhaar_tag,
        cattle_breed=payload.cattle_breed,
        lactation_info=payload.lactation_info,
        period_days=payload.period_days,
        start_date=start_date,
        end_date=end_date,
        total_pours=len(constituent_pours),
        total_litres=total_litres,
        avg_daily_litres=avg_daily_litres,
        peak_day_litres=peak_day_litres,
        avg_fat=avg_fat,
        avg_snf=avg_snf,
        authorized_by=payload.authorized_by,
        ledger_digest_hash=ledger_digest_hash,
        status="AUTHORIZED",
        issued_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(cert)
    db.commit()
    db.refresh(cert)

    serialized = _serialize_milk_yield_certificate(cert)
    return {
        **serialized,
        "success": True,
        "certificate": serialized,
    }


@router.get("/certificates/verify/{cert_number}")
def verify_milk_yield_certificate(cert_number: str, db: Session = Depends(get_db)):
    """
    Public buyer verification endpoint: returns full certificate details,
    society authorization metadata, live SHA-256 ledger digest verification,
    and underlying locked AMCS pour records.
    """
    cert = (
        db.query(models.MilkYieldCertificate)
        .filter(func.upper(models.MilkYieldCertificate.cert_number) == cert_number.strip().upper())
        .first()
    )
    if not cert:
        raise HTTPException(status_code=404, detail=f"Certificate '{cert_number}' not found")

    fid_upper = cert.farmer_id.strip().upper()
    candidate_pours = (
        db.query(models.DairyCollectionLog)
        .filter(
            func.upper(models.DairyCollectionLog.farmer_id) == fid_upper,
            models.DairyCollectionLog.is_locked == True,
            models.DairyCollectionLog.collection_date >= cert.start_date,
            models.DairyCollectionLog.collection_date <= cert.end_date,
        )
        .order_by(models.DairyCollectionLog.collection_date.asc(), models.DairyCollectionLog.id.asc())
        .all()
    )

    if cert.issued_at and len(candidate_pours) > cert.total_pours:
        pre_issue = [p for p in candidate_pours if not p.created_at or p.created_at <= cert.issued_at]
        if len(pre_issue) >= cert.total_pours:
            candidate_pours = pre_issue

    if len(candidate_pours) > cert.total_pours:
        constituent_pours = candidate_pours[:cert.total_pours]
    else:
        constituent_pours = candidate_pours

    pour_hashes: List[str] = []
    all_pours_intact = True
    for p in constituent_pours:
        expected_hash = _compute_pour_integrity_hash(
            farmer_id=fid_upper,
            pour_date=p.collection_date,
            shift=p.shift,
            litres=float(p.litres or 0.0),
            fat=float(p.fat_pct or 0.0),
            snf=float(p.snf_pct or 0.0),
            amount=float(p.total_amount or 0.0),
        )
        if p.integrity_hash and p.integrity_hash != expected_hash:
            all_pours_intact = False
        pour_hashes.append(p.integrity_hash or expected_hash)

    recomputed_digest = hashlib.sha256("|".join(pour_hashes).encode("utf-8")).hexdigest() if pour_hashes else ""
    sha256_verified = (
        cert.status == "AUTHORIZED"
        and len(constituent_pours) == cert.total_pours
        and all_pours_intact
        and recomputed_digest == cert.ledger_digest_hash
    )

    serialized_cert = _serialize_milk_yield_certificate(cert)
    serialized_pours = _serialize_collection_logs(
        db=db,
        logs=list(reversed(constituent_pours)),
        default_fid=cert.farmer_id,
        member_names_by_fid={fid_upper: cert.member_name},
    )

    return {
        "certificate": serialized_cert,
        "society_authorization": {
            "society_code": cert.society_code or "DCS-KA-101",
            "authorized_by": cert.authorized_by,
            "status": cert.status,
            "issued_at": cert.issued_at.isoformat() if cert.issued_at else None,
        },
        "verification": {
            "sha256_verified": sha256_verified,
            "verification_status": "AUTHENTIC" if sha256_verified else "TAMPER_DETECTED",
            "badge_label": (
                "AUTHENTIC • AMCS IOT VERIFIED"
                if sha256_verified
                else "INTEGRITY MISMATCH • REVIEW REQUIRED"
            ),
            "stored_digest_hash": cert.ledger_digest_hash,
            "recomputed_digest_hash": recomputed_digest,
            "pours_checked": len(constituent_pours),
            "expected_pours": cert.total_pours,
        },
        "pours": serialized_pours,
    }


@router.get("/members/{farmer_id}/certificates")
def list_member_certificates(farmer_id: str, db: Session = Depends(get_db)):
    """Return all Authorized Cattle Milk Yield Certificates issued to a member."""
    fid_upper = farmer_id.strip().upper()
    rows = (
        db.query(models.MilkYieldCertificate)
        .filter(func.upper(models.MilkYieldCertificate.farmer_id) == fid_upper)
        .order_by(models.MilkYieldCertificate.id.desc())
        .all()
    )
    return {
        "farmer_id": fid_upper,
        "certificates": [_serialize_milk_yield_certificate(c) for c in rows],
        "total": len(rows),
    }


def _settle_unsettled_pours_for_month(
    db: Session,
    target_month: Optional[str] = None,
    farmer_id: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Sum all unsettled daily pours for a month (or all unsettled pours grouped by month and farmer)
    and create verified income transaction(s) in FarmLedgerEntry scoped to the farmer's user_id.
    """
    q = db.query(models.DairyCollectionLog).filter(models.DairyCollectionLog.settled_to_finance == False)
    if target_month:
        q = q.filter(models.DairyCollectionLog.collection_date.like(f"{target_month}%"))
    if farmer_id:
        q = q.filter(func.upper(models.DairyCollectionLog.farmer_id) == farmer_id.strip().upper())
    unsettled = q.all()

    if not unsettled:
        return {"settled": False, "message": "No unsettled dairy pours found.", "created_entries": []}

    # Group by (month, farmer_id) so each farmer's milk payout settles into their own ledger
    farmer_uid_cache: Dict[str, Optional[int]] = {}
    by_month_farmer: Dict[tuple[str, str], List[models.DairyCollectionLog]] = {}
    for row in unsettled:
        m_key = row.collection_date[:7] if len(row.collection_date) >= 7 else datetime.now().strftime("%Y-%m")
        fid_key = (row.farmer_id or "").strip().upper() or "UNASSIGNED"
        by_month_farmer.setdefault((m_key, fid_key), []).append(row)

    created_entries = []
    for (m_key, fid_key), rows in sorted(by_month_farmer.items()):
        resolved_uid = user_id
        if resolved_uid is None and fid_key != "UNASSIGNED":
            if fid_key not in farmer_uid_cache:
                farmer_user = (
                    db.query(models.User)
                    .filter(
                        models.User.role == "farmer",
                        func.upper(models.User.linked_entity_id) == fid_key,
                    )
                    .order_by(models.User.id.asc())
                    .first()
                )
                farmer_uid_cache[fid_key] = farmer_user.id if farmer_user else None
            resolved_uid = farmer_uid_cache[fid_key]

        total_amount = round(sum(r.total_amount for r in rows), 2)
        total_litres = round(sum(r.litres for r in rows), 2)
        try:
            m_label = datetime.strptime(m_key, "%Y-%m").strftime("%b %Y")
        except Exception:
            m_label = m_key

        entry_date = f"{m_key}-28"
        ledger_entry = models.FarmLedgerEntry(
            user_id=resolved_uid,
            entry_date=entry_date,
            crop_tag="Dairy",
            entry_type="income",
            category="Dairy",
            sub_category="Milk Center Auto-Sync",
            description=f"Milk Collection Center Month-End Settlement ({m_label} - {total_litres:g} L)",
            amount=total_amount,
            notes=f"Auto-synced from {len(rows)} daily milk pours in {m_label}.",
        )
        db.add(ledger_entry)
        for r in rows:
            r.settled_to_finance = True
        db.commit()
        db.refresh(ledger_entry)
        created_entries.append({
            "ledger_id": ledger_entry.id,
            "user_id": resolved_uid,
            "farmer_id": fid_key,
            "month": m_key,
            "total_litres": total_litres,
            "total_amount": total_amount,
            "pour_count": len(rows),
            "description": ledger_entry.description,
        })

    return {"settled": True, "created_entries": created_entries}


@router.post("/settle-month-to-finance")
def settle_month_to_finance(
    month: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("farmer", "amcs_operator")),
):
    """Manually trigger month-end settlement of unsettled dairy pours into the Finance ledger."""
    if current_user.get("role") == "farmer":
        linked_fid = (current_user.get("linked_entity_id") or "").strip()
        if not linked_fid:
            return {"settled": False, "message": "No linked dairy member ID found for your account.", "created_entries": []}
        return _settle_unsettled_pours_for_month(
            db,
            target_month=month,
            farmer_id=linked_fid,
            user_id=current_user["id"],
        )
    return _settle_unsettled_pours_for_month(db, target_month=month)


def run_month_end_dairy_settlement_if_due():
    """
    Called on backend startup: automatically settles any completed prior months'
    unsettled dairy pours into the Farm & Household Finances ledger.
    """
    from database import SessionLocal
    db = SessionLocal()
    try:
        current_month = datetime.now().strftime("%Y-%m")
        prior_unsettled = db.query(models.DairyCollectionLog).filter(
            models.DairyCollectionLog.settled_to_finance == False,
            ~models.DairyCollectionLog.collection_date.like(f"{current_month}%"),
        ).all()
        if not prior_unsettled:
            return
        months = sorted({r.collection_date[:7] for r in prior_unsettled if len(r.collection_date) >= 7})
        for m in months:
            _settle_unsettled_pours_for_month(db, target_month=m)
    finally:
        db.close()
