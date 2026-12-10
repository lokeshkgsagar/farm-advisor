"""
Crop Diversification Agronomist Routing & Pre-Season B2B Demand Insights Service.

Provides:
  - Crop-specialized verified agronomist matching (district + specific crop -> district + domain -> Karnataka fallback)
  - Server-side intent-scored diversification signal logging (anonymized, no PII exposed in analytics)
  - B2B pre-season diversification aggregation mapping emerging crop shifts to:
      1) input_shop_recommendations (seeds, bio-fertilizers, manures, fertilizers & pesticides)
      2) machinery_irrigation_recommendations (drip, sprinklers, rain guns, venturi, bed-shapers)
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

import models

logger = logging.getLogger("diversification_service")

EVENT_INTENT_SCORES: Dict[str, int] = {
    "voice_advisor_click": 1,
    "followup_question": 2,
    "agronomist_call_click": 5,
    "agronomist_whatsapp_click": 5,
}

EMERGING_INTENT_SCORE_THRESHOLD = 15
EMERGING_HIGH_INTENT_CALLS_THRESHOLD = 3

DISTRICT_ALIASES: Dict[str, str] = {
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "bengaluru urban": "Bengaluru",
    "bengaluru rural": "Bengaluru",
    "mysore": "Mysuru",
    "mysuru": "Mysuru",
    "tumkur": "Tumakuru",
    "tumakuru": "Tumakuru",
    "shimoga": "Shivamogga",
    "shivamogga": "Shivamogga",
    "sagara": "Shivamogga",
    "belgaum": "Belagavi",
    "belagavi": "Belagavi",
    "gulbarga": "Kalaburagi",
    "kalaburagi": "Kalaburagi",
    "bellary": "Ballari",
    "ballari": "Ballari",
    "mangalore": "Dakshina Kannada",
    "mangaluru": "Dakshina Kannada",
    "davanagere": "Davanagere",
    "davangere": "Davanagere",
    "hassan": "Hassan",
    "mandya": "Mandya",
    "dharwad": "Dharwad",
    "hubli": "Dharwad",
    "hubballi": "Dharwad",
}

CROP_CANONICAL_ALIASES: List[Tuple[Tuple[str, ...], str, str]] = [
    (("pigeon pea", "tur dal", "tur / arhar", "arhar", "red gram", "togari", "ತೊಗರಿ", "अरहर", "तूर"), "Pigeon Pea", "pulses"),
    (("bengal gram", "chana", "chickpea", "kadale", "ಕಡಲೆ"), "Bengal Gram", "pulses"),
    (("green gram", "moong", "hesaru", "ಹೆಸರು"), "Green Gram", "pulses"),
    (("ginger", "maran", "shunti", "adrak", "ಶುಂಠಿ", "अदरक"), "Ginger", "spices"),
    (("black pepper", "panniyur", "pepper", "menasu", "kalimirch", "ಕಾಳುಮೆಣಸು", "ಮೆಣಸು"), "Black Pepper", "spices"),
    (("turmeric", "arishina", "haldi", "ಅರಿಶಿನ"), "Turmeric", "spices"),
    (("cardamom", "elakki", "ಏಲಕ್ಕಿ"), "Cardamom", "spices"),
    (("areca nut", "arecanut", "areca", "chali", "adike", "supari", "ಅಡಿಕೆ"), "Areca Nut", "plantation"),
    (("coconut", "copra", "thengu", "ತೆಂಗು", "ಕೊಬ್ಬರಿ"), "Coconut", "plantation"),
    (("sugarcane", "co-86032", "co-0238", "kabbu", "ganna", "ಕಬ್ಬು"), "Sugarcane", "plantation"),
    (("coffee", "arabica", "robusta", "ಕಾಫಿ"), "Coffee", "plantation"),
    (("tomato", "arka rakshak", "tamatar", "ಟೊಮ್ಯಾಟೋ", "ಟೊಮೆಟೊ"), "Tomato", "horticulture"),
    (("onion", "bhima shakti", "eerulli", "pyaz", "ಈರುಳ್ಳಿ"), "Onion", "horticulture"),
    (("banana", "yelakki", "grand naine", "bale", "ಬಾಳೆ"), "Banana", "horticulture"),
    (("mango", "alphonso", "totapuri", "mavu", "ಮಾವು"), "Mango", "horticulture"),
    (("chilli", "chili", "menasinakayi", "mirch", "ಮೆಣಸಿನಕಾಯಿ"), "Chilli", "horticulture"),
    (("pomegranate", "dalimbe", "anar", "ದಾಳಿಂಬೆ"), "Pomegranate", "horticulture"),
    (("paddy", "bpt-5204", "sona masoori", "rice", "bhatta", "dhan", "ಭತ್ತ"), "Paddy", "cereals"),
    (("maize", "sweet corn", "corn", "mekkejola", "makka", "ಮುಸುಕಿನ ಜೋಳ", "ಮೆಕ್ಕೆಜೋಳ"), "Maize", "cereals"),
    (("ragi", "finger millet", "ರಾಗಿ"), "Ragi", "cereals"),
    (("jowar", "sorghum", "ಜೋಳ"), "Jowar", "cereals"),
    (("groundnut", "peanut", "tmv-2", "shenga", "nelagadale", "ಶೇಂಗಾ", "ನೆಲಗಡಲೆ"), "Groundnut", "oilseeds"),
    (("cotton", "bt kapas", "kapas", "hatti", "ಹತ್ತಿ"), "Cotton", "cash_crops"),
]

CROP_INPUT_SHOP_CATALOG: Dict[str, List[str]] = {
    "Pigeon Pea": [
        "BRG-4 / BRG-5 Certified Pigeon Pea Seeds",
        "Rhizobium + PSB Bio-Fertilizer Seed Coat",
        "DAP / Single Super Phosphate (SSP) & Sulphur",
        "Emamectin Benzoate / Indoxacarb (Pod Borer IPM)",
    ],
    "Ginger": [
        "Disease-Free Maran / Rio-de-Janeiro Seed Rhizomes",
        "Trichoderma viride + Neem Cake Bio-Enriched Manure",
        "Metalaxyl-M + Mancozeb (Rhizome Rot Drench)",
        "NPK 19:19:19 Water-Soluble + Zinc/Boron Micronutrients",
    ],
    "Black Pepper": [
        "Panniyur-1 Rooted Pepper Cuttings",
        "Bordeaux Mixture (Copper Sulphate + Quick Lime) for Quick Wilt",
        "Trichoderma + Pseudomonas Bio-Control Consortia",
        "MOP (Potash) & Composted Organic Manure",
    ],
    "Areca Nut": [
        "Copper Oxychloride 50% WP / Bordeaux Mixture (Koleroga Control)",
        "Neem Cake + Farmyard Manure Enrichment",
        "Borax + Zinc Sulphate + Magnesium Sulphate",
        "Pheromone Traps & Bio-Stimulant Root Tonics",
    ],
    "Tomato": [
        "Arka Rakshak F1 Triple-Resistant Tomato Seeds",
        "Calcium Nitrate + Potassium Nitrate (Water-Soluble)",
        "Azoxystrobin / Mancozeb (Early & Late Blight)",
        "Boron + Zinc Foliar Mix & Yellow Sticky Traps",
    ],
    "Onion": [
        "Bhima Shakti / Arka Kalyan Onion Seeds",
        "Sulphur (Bentone / WDG) + NPK 10:26:26 Basal Dose",
        "Mancozeb + Propiconazole (Purple Blotch Control)",
        "Fipronil / Spinosad (Thrips Management)",
    ],
    "Banana": [
        "Tissue-Culture Grand Naine / Yelakki Plantlets",
        "13:0:45 + 19:19:19 Fertigation Grade NPK",
        "Carbendazim / Propiconazole (Sigatoka & Panama Wilt)",
        "Humic Acid + Micronutrient Bunch Spray",
    ],
    "Mango": [
        "Grafted Alphonso / Totapuri Saplings",
        "Copper Oxychloride + Sulphur WP (Anthracnose & Powdery Mildew)",
        "Imidacloprid / Buprofezin (Mango Hopper Control)",
        "Paclobutrazol & Boron-Zinc Micronutrient Spray",
    ],
    "Maize": [
        "High-Yield Hybrid Maize / Sweet Corn Seeds",
        "Urea + DAP + Zinc Sulphate Basal Kit",
        "Spinetoram / Emamectin Benzoate (Fall Armyworm IPM)",
        "Atrazine Pre-Emergence Herbicide",
    ],
    "Paddy": [
        "BPT-5204 / High-Yield Paddy Certified Seeds",
        "Zinc Sulphate + Urea + DAP Basal Nutrients",
        "Tricyclazole 75% WP (Paddy Blast Control)",
        "Pretilachlor Herbicide & Cartap Hydrochloride",
    ],
    "Sugarcane": [
        "Co-86032 / Co-0238 Tissue-Cultured Setts",
        "Trichoderma Trash Decomposer & Pressmud Manure",
        "Chlorantraniliprole (Early Shoot Borer Control)",
        "Water-Soluble 12:61:0 & 0:0:50 Fertigation Grades",
    ],
    "Groundnut": [
        "TMV-2 / G-20 Bold Groundnut Seed Kernels",
        "Gypsum (Calcium + Sulphur) for Pod Filling",
        "Rhizobium Bio-Fertilizer + Seed Treatment Fungicide",
        "Tebuconazole / Mancozeb (Tikka Leaf Spot)",
    ],
    "Cotton": [
        "High-Density Bt Cotton Hybrid Seeds",
        "MOP + Magnesium Sulphate + Boron Foliar Pack",
        "Flonicamid / Diafenthiuron (Whitefly & Sucking Pests)",
        "Pheromone Traps for Pink Bollworm Monitoring",
    ],
}

CATEGORY_DEFAULT_INPUTS: Dict[str, List[str]] = {
    "pulses": [
        "Certified Pulse Variety Seeds",
        "Rhizobium + PSB Bio-Fertilizer",
        "Single Super Phosphate (SSP) & Sulphur",
        "Pod Borer IPM Insecticide & Pheromone Traps",
    ],
    "spices": [
        "Disease-Free Planting Material / Rhizomes",
        "Trichoderma viride + Neem Cake Organic Manure",
        "Metalaxyl-M + Copper Fungicide Kit",
        "Water-Soluble NPK + Micronutrient Foliar Mix",
    ],
    "plantation": [
        "Copper Oxychloride / Bordeaux Mixture",
        "Neem Cake & Bio-Enriched Compost",
        "Potash (MOP) + Magnesium + Boron",
        "Root Health Bio-Stimulants",
    ],
    "horticulture": [
        "Disease-Resistant Hybrid Seeds / Saplings",
        "Water-Soluble NPK + Calcium Nitrate",
        "Preventive Fungicide (Mancozeb / Azoxystrobin)",
        "Yellow/Blue Sticky Traps & Micronutrients",
    ],
    "cereals": [
        "Certified High-Yield Seeds",
        "DAP + Urea + Zinc Sulphate Basal Pack",
        "Pre-Emergence Selective Herbicide",
        "Targeted Pest & Blast Protection Spray",
    ],
    "oilseeds": [
        "Certified Oilseed Variety Seeds",
        "Gypsum + Sulphur + Rhizobium Bio-Inoculant",
        "Seed Treatment Fungicide",
        "Leaf Spot Control Fungicide",
    ],
}


def normalize_district_name(raw_district: Optional[str]) -> str:
    """Normalize district / location strings to a clean canonical district label."""
    if not raw_district or not raw_district.strip():
        return "Karnataka"
    cleaned = raw_district.strip()
    if "," in cleaned:
        cleaned = cleaned.split(",")[0].strip()
    if "/" in cleaned:
        parts = [p.strip() for p in cleaned.split("/") if p.strip()]
        for part in parts:
            alias = DISTRICT_ALIASES.get(part.lower())
            if alias:
                return alias
        cleaned = parts[-1] if parts else cleaned
    low = cleaned.lower()
    if low in DISTRICT_ALIASES:
        return DISTRICT_ALIASES[low]
    for key, canon in DISTRICT_ALIASES.items():
        if key in low:
            return canon
    return cleaned.title() if cleaned.islower() else cleaned


def normalize_crop_and_category(
    crop_name: Optional[str],
    crop_category: Optional[str] = None,
) -> Tuple[str, str]:
    """Normalize display crop name (stripping variety parentheticals) and infer domain category."""
    raw = (crop_name or "").strip()
    if not raw:
        cat = (crop_category or "general").strip().lower()
        return "", cat

    low = raw.lower()
    for aliases, canonical_crop, inferred_cat in CROP_CANONICAL_ALIASES:
        if any(alias in low for alias in aliases):
            effective_cat = (crop_category or inferred_cat).strip().lower()
            return canonical_crop, effective_cat

    # Strip variety suffixes like "Crop (Variety)"
    base = re.sub(r"\s*\([^)]*\)", "", raw).strip()
    if "/" in base:
        base = base.split("/")[0].strip()
    return base or raw, (crop_category or "general").strip().lower()


def detect_crop_from_query(
    query_text: Optional[str],
    fallback_crop: Optional[str] = None,
    fallback_category: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """Detect canonical crop & category from query text, falling back to session crop context."""
    text = (query_text or "").strip().lower()
    if text:
        for aliases, canonical_crop, inferred_cat in CROP_CANONICAL_ALIASES:
            if any(alias in text for alias in aliases):
                return canonical_crop, inferred_cat
    if fallback_crop:
        canon, cat = normalize_crop_and_category(fallback_crop, fallback_category)
        return canon or fallback_crop, cat
    return None, fallback_category


def _crop_tokens_for_match(crop_name: Optional[str]) -> List[str]:
    if not crop_name:
        return []
    raw = crop_name.strip()
    canon, _ = normalize_crop_and_category(raw)
    candidates = {raw.lower(), canon.lower()}
    no_parens = re.sub(r"\s*\([^)]*\)", "", raw).strip()
    if no_parens:
        candidates.add(no_parens.lower())
        for part in no_parens.split("/"):
            p = part.strip().lower()
            if p:
                candidates.add(p)
    return [c for c in candidates if c]


def _location_matches_district(location_text: Optional[str], target_district: Optional[str]) -> bool:
    if not location_text or not target_district:
        return False
    loc_low = location_text.strip().lower()
    target_norm = normalize_district_name(target_district).lower()
    target_raw = target_district.strip().lower()
    if target_norm and target_norm in loc_low:
        return True
    if target_raw and target_raw in loc_low:
        return True
    loc_norm = normalize_district_name(location_text).lower()
    return bool(loc_norm and target_norm and loc_norm == target_norm)


def _format_agronomist_card(row: models.ServiceContact) -> Dict[str, Any]:
    raw_phone = row.phone or ""
    digits = re.sub(r"\D", "", raw_phone)
    if len(digits) == 10:
        digits = f"91{digits}"
    wa_num = (row.whatsapp_number or digits).strip()
    spec_label = row.specialization or ", ".join(row.specific_crops or row.crop_domains or ["Crop Specialist"])
    return {
        "id": row.id,
        "name": row.name,
        "qualification": row.qualification_or_reg or "",
        "phone": raw_phone,
        "whatsapp_number": wa_num,
        "district": row.location,
        "specialization_label": spec_label,
        "languages": list(row.languages or ["kn", "en"]),
    }


def match_crop_agronomist(
    db: Session,
    crop_name: Optional[str],
    crop_category: Optional[str] = None,
    district: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Match a verified crop-specialized agronomist in priority order:
      1) Exact specific_crops match + same district
      2) crop_domains match + same district
      3) Exact specific_crops or crop_domains match in Karnataka (fallback)
    """
    tokens = _crop_tokens_for_match(crop_name)
    _, inferred_domain = normalize_crop_and_category(crop_name, crop_category)
    domain_norm = (crop_category or inferred_domain or "").strip().lower()
    if domain_norm in ("general", ""):
        domain_norm = inferred_domain

    candidates = (
        db.query(models.ServiceContact)
        .filter(
            models.ServiceContact.category == "Agronomist",
            models.ServiceContact.verification_status == "approved",
            models.ServiceContact.is_verified.isnot(False),
        )
        .order_by(models.ServiceContact.id.asc())
        .all()
    )
    if not candidates:
        return None

    def _has_specific_crop(row: models.ServiceContact) -> bool:
        crops = [str(c).strip().lower() for c in (row.specific_crops or []) if str(c).strip()]
        if not crops and row.specialization:
            spec_low = row.specialization.lower()
            return any(tok in spec_low for tok in tokens)
        for tok in tokens:
            for c in crops:
                if tok == c or tok in c or c in tok:
                    return True
        return False

    def _has_domain(row: models.ServiceContact) -> bool:
        if not domain_norm or domain_norm == "general":
            return False
        domains = [str(d).strip().lower() for d in (row.crop_domains or []) if str(d).strip()]
        return domain_norm in domains

    # Priority 1: Exact specific_crops match + same district
    if tokens and district:
        for row in candidates:
            if _has_specific_crop(row) and _location_matches_district(row.location, district):
                return _format_agronomist_card(row)

    # Priority 2: crop_domains match + same district
    if domain_norm and district:
        for row in candidates:
            if _has_domain(row) and _location_matches_district(row.location, district):
                return _format_agronomist_card(row)

    # Priority 3a: Exact specific_crops match across Karnataka
    if tokens:
        for row in candidates:
            if _has_specific_crop(row):
                return _format_agronomist_card(row)

    # Priority 3b: crop_domains match across Karnataka
    if domain_norm:
        for row in candidates:
            if _has_domain(row):
                return _format_agronomist_card(row)

    return None


def compute_intent_score(event_type: str) -> int:
    """Compute server-side intent score for a diversification event."""
    cleaned = (event_type or "").strip().lower()
    if cleaned not in EVENT_INTENT_SCORES:
        raise ValueError(
            f"Unsupported event_type '{event_type}'. Must be one of {list(EVENT_INTENT_SCORES.keys())}."
        )
    return EVENT_INTENT_SCORES[cleaned]


def hash_farmer_identifier(raw_user_id: Optional[str]) -> Optional[str]:
    """Produce a one-way anonymized SHA-256 hash for optional farmer deduplication."""
    if not raw_user_id or not str(raw_user_id).strip():
        return None
    return hashlib.sha256(str(raw_user_id).strip().encode("utf-8")).hexdigest()[:32]


def log_diversification_signal(
    db: Session,
    *,
    district: Optional[str],
    target_crop: str,
    event_type: str,
    taluk: Optional[str] = None,
    soil_type: Optional[str] = None,
    current_crops: Optional[List[str]] = None,
    crop_category: Optional[str] = None,
    water_requirement: Optional[str] = None,
    agronomist_id: Optional[int] = None,
    user_id: Optional[str] = None,
) -> models.DiversificationSignal:
    """Persist an anonymized diversification exploration/conversion event with server-side intent score."""
    score = compute_intent_score(event_type)
    canon_crop, inferred_cat = normalize_crop_and_category(target_crop, crop_category)
    norm_district = normalize_district_name(district)

    cleaned_current = None
    if current_crops:
        cleaned_current = [str(c).strip() for c in current_crops if str(c).strip()][:10]

    row = models.DiversificationSignal(
        farmer_hash=hash_farmer_identifier(user_id),
        district=norm_district or "Karnataka",
        taluk=taluk.strip()[:150] if isinstance(taluk, str) and taluk.strip() else None,
        soil_type=soil_type.strip()[:120] if isinstance(soil_type, str) and soil_type.strip() else None,
        current_crops=cleaned_current,
        target_crop=canon_crop or target_crop.strip()[:150],
        crop_category=(crop_category or inferred_cat or "general").strip().lower()[:100],
        water_requirement=water_requirement.strip()[:100] if isinstance(water_requirement, str) and water_requirement.strip() else None,
        event_type=event_type.strip().lower(),
        intent_score=score,
        agronomist_id=agronomist_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def get_crop_stocking_recommendations(
    target_crop: str,
    water_requirement: Optional[str] = None,
    crop_category: Optional[str] = None,
) -> Dict[str, List[str]]:
    """
    Map a target crop and its water requirement into two B2B stocking buckets:
      1) input_shop_recommendations (seeds, bio-fertilizers, manures, fertilizers & pesticides)
      2) machinery_irrigation_recommendations (irrigation & farm equipment matched to water profile)
    """
    canon_crop, inferred_cat = normalize_crop_and_category(target_crop, crop_category)
    eff_cat = (crop_category or inferred_cat or "general").strip().lower()

    input_recs = list(
        CROP_INPUT_SHOP_CATALOG.get(canon_crop)
        or CATEGORY_DEFAULT_INPUTS.get(eff_cat)
        or [
            f"Certified {canon_crop} Seeds / Planting Material",
            "Organic Manure + Neem Cake",
            "Balanced NPK + Micronutrient Pack",
            "Preventive Bio-Fungicide & IPM Kit",
        ]
    )

    water_low = (water_requirement or "").strip().lower()
    if any(k in water_low for k in ("low", "drought", "400", "450", "500", "550")):
        machinery_recs = [
            "Portable Micro-Sprinkler Supplementary Kit",
            "Furrow / Check-Basin Ridge Maker",
            "16L Lithium Battery Knapsack Sprayer",
        ]
    elif any(k in water_low for k in ("medium-high", "high", "flood", "regular", "1200", "1500", "1600", "1800", "2000")):
        if canon_crop in ("Areca Nut", "Coconut", "Black Pepper", "Mango"):
            machinery_recs = [
                "Heavy-Duty Inline Drip Fertigation Lateral Kit",
                "Micro-Sprinkler & Rain Gun Orchard Irrigation Set",
                "5HP BEE 5-Star Submersible Pumpset + Sand Filter",
                "Telescopic Tree Sprayer & Venturi Injector",
            ]
        elif canon_crop in ("Ginger", "Sugarcane", "Banana"):
            machinery_recs = [
                "Inline Drip Laterals (16mm) + Venturi Injector",
                "Raised Bed-Shaper & Mulch Layer Implement",
                "Disc / Screen Filter + 5HP Irrigation Pumpset",
            ]
        else:
            machinery_recs = [
                "Rain Gun / High-Discharge Micro-Sprinklers",
                "Alternate Wetting & Drying (AWD) Water Gauge & Bund Former",
                "Power Weeder & Motorized Boom Sprayer",
            ]
    else:
        # Medium / Drip + Mulch profile (e.g., Tomato, Onion, Maize, Groundnut, Cotton)
        machinery_recs = [
            "16mm Inline Drip Laterals (4 LPH) & Sub-Main Pipes",
            "Venturi Fertilizer Injector & Screen Filter",
            "Raised Bed-Shaper & Silver-Black Plastic Mulch Film",
        ]

    return {
        "input_shop_recommendations": input_recs,
        "machinery_irrigation_recommendations": machinery_recs,
    }


def get_diversification_insights(
    db: Session,
    district: Optional[str] = None,
    days: int = 30,
) -> Dict[str, Any]:
    """
    Aggregate anonymized diversification_signals by (district, target_crop) over the
    trailing `days` window and return B2B pre-season stocking intelligence.
    Strictly excludes all farmer PII (no names, phones, or hashes returned).
    """
    now = datetime.now(timezone.utc)
    cutoff_aware = now - timedelta(days=days)
    cutoff_naive = cutoff_aware.replace(tzinfo=None)

    all_rows = db.query(models.DiversificationSignal).all()

    available_districts = sorted({r.district for r in all_rows if r.district})

    norm_filter_district = None
    if district and district.strip() and district.strip().lower() not in ("all", "all districts"):
        norm_filter_district = normalize_district_name(district)

    filtered_rows: List[models.DiversificationSignal] = []
    for row in all_rows:
        created = row.created_at
        if created is not None:
            if created.tzinfo is not None:
                if created < cutoff_aware:
                    continue
            else:
                if created < cutoff_naive:
                    continue
        if norm_filter_district and (row.district or "").lower() != norm_filter_district.lower():
            continue
        filtered_rows.append(row)

    grouped: Dict[Tuple[str, str], List[models.DiversificationSignal]] = defaultdict(list)
    for row in filtered_rows:
        grouped[(row.district or "Karnataka", row.target_crop)].append(row)

    shifts: List[Dict[str, Any]] = []
    for (dist_name, crop_name), items in grouped.items():
        total_explorations = len(items)
        voice_clicks = sum(1 for i in items if i.event_type == "voice_advisor_click")
        followups = sum(1 for i in items if i.event_type == "followup_question")
        call_clicks = sum(1 for i in items if i.event_type == "agronomist_call_click")
        wa_clicks = sum(1 for i in items if i.event_type == "agronomist_whatsapp_click")
        high_intent_calls = call_clicks + wa_clicks
        total_intent_score = sum(int(i.intent_score or 0) for i in items)
        is_emerging_shift = (
            total_intent_score >= EMERGING_INTENT_SCORE_THRESHOLD
            or high_intent_calls >= EMERGING_HIGH_INTENT_CALLS_THRESHOLD
        )

        # Pick most common category, water_requirement, soil_types, and source crops
        cat_counts = Counter(i.crop_category for i in items if i.crop_category)
        water_counts = Counter(i.water_requirement for i in items if i.water_requirement)
        soil_counts = Counter(i.soil_type for i in items if i.soil_type)
        prev_crop_counts: Counter = Counter()
        for i in items:
            for c in (i.current_crops or []):
                if str(c).strip():
                    prev_crop_counts[str(c).strip()] += 1

        top_category = cat_counts.most_common(1)[0][0] if cat_counts else None
        top_water = water_counts.most_common(1)[0][0] if water_counts else None
        recs = get_crop_stocking_recommendations(
            target_crop=crop_name,
            water_requirement=top_water,
            crop_category=top_category,
        )

        shifts.append({
            "district": dist_name,
            "target_crop": crop_name,
            "crop_category": top_category or normalize_crop_and_category(crop_name)[1],
            "water_requirement": top_water or "Medium",
            "total_explorations": total_explorations,
            "voice_advisor_clicks": voice_clicks,
            "followup_questions": followups,
            "high_intent_calls": high_intent_calls,
            "agronomist_call_clicks": call_clicks,
            "agronomist_whatsapp_clicks": wa_clicks,
            "total_intent_score": total_intent_score,
            "is_emerging_shift": is_emerging_shift,
            "top_soil_types": [s for s, _ in soil_counts.most_common(3)],
            "current_crops_transitioning_from": [c for c, _ in prev_crop_counts.most_common(4)],
            "input_shop_recommendations": recs["input_shop_recommendations"],
            "machinery_irrigation_recommendations": recs["machinery_irrigation_recommendations"],
        })

    shifts.sort(
        key=lambda s: (s["is_emerging_shift"], s["total_intent_score"], s["high_intent_calls"], s["total_explorations"]),
        reverse=True,
    )

    return {
        "district": norm_filter_district or "All Districts",
        "window_days": days,
        "privacy_guaranteed": True,
        "summary": {
            "total_signals": len(filtered_rows),
            "emerging_shifts_count": sum(1 for s in shifts if s["is_emerging_shift"]),
            "total_high_intent_calls": sum(s["high_intent_calls"] for s in shifts),
            "tracked_crops_count": len(shifts),
        },
        "available_districts": available_districts,
        "shifts": shifts,
    }
