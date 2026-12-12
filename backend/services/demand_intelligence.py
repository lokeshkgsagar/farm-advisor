"""
Anonymized Agri-Input Demand & Outbreak Intelligence Service.

Captures non-PII agronomic demand signals asynchronously from:
  - 4-in-1 Vision Scanner (crop, disease, agrochemical, soil)
  - Voice & text search / AI Crop Doctor Q&A
  - WhatsApp Cloud API incoming scan & query handlers

Provides district/taluk-level aggregation, privacy generalization (< 5 signals),
7-day vs. 30-day weekly-average surge detection (>= 1.5x), and shop inventory
stock-match recommendations.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta
import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

import database
import location_service
import models

logger = logging.getLogger("demand_intelligence")

PRIVACY_THRESHOLD = 5
SURGE_GROWTH_THRESHOLD = 1.5

VALID_SIGNAL_SOURCES = {
    "scanner_disease",
    "scanner_chemical",
    "scanner_soil",
    "scanner_crop",
    "voice_search",
    "text_search",
    "whatsapp_query",
}

VALID_INPUT_CATEGORIES = (
    "fungicide",
    "insecticide",
    "herbicide",
    "fertilizer",
    "manure_organic",
    "micronutrient",
    "bio_stimulant",
)

INPUT_CATEGORY_LABELS: Dict[str, str] = {
    "fungicide": "Fungicide",
    "insecticide": "Insecticide",
    "herbicide": "Herbicide",
    "fertilizer": "Fertilizer",
    "manure_organic": "Organic Manure",
    "micronutrient": "Micronutrient",
    "bio_stimulant": "Bio-Stimulant",
}

# Canonical crop aliases (English, regional transliterations, Kannada, Hindi)
CROP_ALIASES: List[Tuple[Tuple[str, ...], str]] = [
    (("areca nut", "arecanut", "areca", "betelnut", "betel nut", "adike", "chali", "supari", "ಅಡಿಕೆ", "सुपारी"), "Areca Nut"),
    (("paddy", "rice", "dhan", "bhatta", "nellu", "ಭತ್ತ", "ಅಕ್ಕಿ", "धान", "चावल"), "Paddy"),
    (("ginger", "adrak", "shunti", "ಶುಂಠಿ", "अदरक"), "Ginger"),
    (("coconut", "copra", "thengu", "nariyal", "ತೆಂಗು", "ಕೊಬ್ಬರಿ", "नारियल"), "Coconut"),
    (("black pepper", "pepper", "kalimirch", "menasu", "ಮೆಣಸು", "काली मिर्च"), "Black Pepper"),
    (("tomato", "tamatar", "ಟೊಮೆಟೊ", "टमाटर"), "Tomato"),
    (("onion", "pyaz", "eerulli", "ಈರುಳ್ಳಿ", "प्याज"), "Onion"),
    (("potato", "aloo", "alugadde", "ಆಲೂಗಡ್ಡೆ", "आलू"), "Potato"),
    (("chilli", "chili", "mirch", "menasinakayi", "ಮೆಣಸಿನಕಾಯಿ", "मिर्च"), "Chilli"),
    (("banana", "kela", "bale", "ಬಾಳೆ", "केला"), "Banana"),
    (("mango", "aam", "mavu", "ಮಾವು", "आम"), "Mango"),
    (("sugarcane", "ganna", "kabbu", "ಕಬ್ಬು", "गन्ना"), "Sugarcane"),
    (("cotton", "kapas", "hatti", "ಹತ್ತಿ", "कपास"), "Cotton"),
    (("maize", "corn", "makka", "mekkejola", "ಮೆಕ್ಕೆಜೋಳ", "मक्का"), "Maize"),
    (("ragi", "finger millet", "ರಾಗಿ", "रागी"), "Ragi"),
    (("jowar", "sorghum", "ಜೋಳ", "ज्वार"), "Jowar"),
    (("coffee", "arabica", "robusta", "ಕಾಫಿ"), "Coffee"),
    (("turmeric", "haldi", "arishina", "ಅರಿಶಿನ", "हल्दी"), "Turmeric"),
    (("pomegranate", "anar", "dalimbe", "ದಾಳಿಂಬೆ", "अनार"), "Pomegranate"),
    (("grapes", "grape", "angoor", "drakshi", "ದ್ರಾಕ್ಷಿ", "अंगूर"), "Grapes"),
    (("groundnut", "peanut", "moongfali", "shenga", "ಶೇಂಗಾ", "मूंगफली"), "Groundnut"),
    (("soybean", "soya", "ಸೋಯಾಬೀನ್", "सोयाबीन"), "Soybean"),
    (("tur", "arhar", "red gram", "togari", "ತೊಗರಿ", "अरहर", "तूर"), "Tur / Arhar"),
    (("wheat", "gehu", "godhi", "ಗೋಧಿ", "गेहूं"), "Wheat"),
    (("cardamom", "elakki", "ಏಲಕ್ಕಿ", "इलायची"), "Cardamom"),
]

# Normalized disease/pest/deficiency rules: (keywords, normalized_label, default_input_category, default_molecule)
ISSUE_NORMALIZATION_RULES: List[Tuple[Tuple[str, ...], str, Optional[str], Optional[str]]] = [
    (("koleroga", "mahali", "fruit rot", "nut rot", "ಕೊಳೆ ರೋಗ", "ಕೊಳೆ"), "Fruit Rot / Koleroga", "fungicide", "Bordeaux Mixture / Copper Oxychloride"),
    (("leaf blast", "paddy blast", "rice blast", "neck blast", "ಬೆಂಕಿ ರೋಗ"), "Leaf Blast", "fungicide", "Tricyclazole 75% WP"),
    (("sheath blight",), "Sheath Blight", "fungicide", "Hexaconazole / Azoxystrobin"),
    (("bacterial leaf blight", "blb"), "Bacterial Leaf Blight", "fungicide", "Copper Oxychloride + Streptocycline"),
    (("yellow leaf", "yellowing", "chlorosis", "ಹಳದಿ ಎಲೆ"), "Yellow Leaf Disease / Chlorosis", "micronutrient", "Zinc + Boron Micronutrient Mix"),
    (("late blight", "early blight", "blight", "ಅಂಗಮಾರಿ"), "Early / Late Blight", "fungicide", "Mancozeb / Metalaxyl-M"),
    (("rhizome rot", "soft rot", "root rot", "foot rot", "ಬೇರು ಕೊಳೆ", "ಗಡ್ಡೆ ಕೊಳೆ"), "Root / Rhizome Rot", "fungicide", "Metalaxyl + Mancozeb / Trichoderma"),
    (("powdery mildew", "ಬೂದಿ ರೋಗ"), "Powdery Mildew", "fungicide", "Sulphur 80% WDG / Hexaconazole"),
    (("downy mildew",), "Downy Mildew", "fungicide", "Metalaxyl + Mancozeb"),
    (("anthracnose", "dieback"), "Anthracnose / Dieback", "fungicide", "Carbendazim + Mancozeb"),
    (("leaf spot", "tikka", "cercospora", "ಚುಕ್ಕೆ ರೋಗ"), "Leaf Spot", "fungicide", "Mancozeb / Carbendazim"),
    (("wilt", "fusarium", "ಸೊರಗು ರೋಗ"), "Wilt Disease", "fungicide", "Trichoderma viride + Carbendazim"),
    (("stem borer", "shoot borer", "fruit borer", "pod borer", "ಕಾಂಡ ಕೊರೆಯುವ ಹುಳು"), "Stem / Pod Borer", "insecticide", "Chlorpyrifos / Cartap Hydrochloride"),
    (("thrips", "aphid", "whitefly", "jassid", "hopper", "bph", "sucking pest", "ರಸ ಹೀರುವ ಕೀಟ"), "Sucking Pests (Thrips/Aphids)", "insecticide", "Imidacloprid 17.8% SL"),
    (("mite", "mites", "nut mite", "red spider"), "Mite Infestation", "insecticide", "Dicofol / Wettable Sulphur"),
    (("white grub", "root grub", "ಗೊಬ್ಬರ ಹುಳು"), "White Grub", "insecticide", "Chlorpyrifos / Metarhizium"),
    (("nitrogen deficiency", "low nitrogen", "urea deficiency"), "Nitrogen Deficiency", "fertilizer", "Urea / NPK 19:19:19"),
    (("phosphorus deficiency", "low phosphorus"), "Phosphorus Deficiency", "fertilizer", "DAP (Di-Ammonium Phosphate)"),
    (("potassium deficiency", "potash deficiency", "low potash"), "Potash Deficiency", "fertilizer", "MOP (Muriate of Potash)"),
    (("zinc deficiency", "boron deficiency", "iron deficiency", "magnesium deficiency", "micronutrient deficiency"), "Micronutrient Deficiency", "micronutrient", "Zinc Sulphate + Boron"),
    (("organic matter", "low organic", "humus"), "Low Soil Organic Matter", "manure_organic", "Neem Cake / Vermicompost"),
    (("acidic", "low ph", "soil ph", "alkaline", "saline", "sodic"), "Soil pH Imbalance", "fertilizer", "Agricultural Lime / Gypsum"),
    (("weed", "weeds", "grassy weed", "ಕಳೆ"), "Weed Management", "herbicide", "Glyphosate / Pendimethalin"),
]

# Molecule / product canonicalization rules: (keywords, canonical_name, input_category)
MOLECULE_RULES: List[Tuple[Tuple[str, ...], str, str]] = [
    (("bordeaux", "copper oxychloride", "coc", "blitox", "blue copper", "ಬೋರ್ಡೋ"), "Bordeaux Mixture / Copper Oxychloride", "fungicide"),
    (("tricyclazole", "beam", "baan"), "Tricyclazole 75% WP", "fungicide"),
    (("metalaxyl", "ridomil", "krilaxyl"), "Metalaxyl + Mancozeb", "fungicide"),
    (("mancozeb", "dithane", "indofil m-45"), "Mancozeb 75% WP", "fungicide"),
    (("carbendazim", "bavistin", "saaf"), "Carbendazim / Saaf", "fungicide"),
    (("hexaconazole", "contaf"), "Hexaconazole 5% EC", "fungicide"),
    (("azoxystrobin", "amistar"), "Azoxystrobin / Propiconazole", "fungicide"),
    (("trichoderma", "pseudomonas"), "Trichoderma viride (Bio-Fungicide)", "fungicide"),
    (("imidacloprid", "confidor", "admire"), "Imidacloprid 17.8% SL", "insecticide"),
    (("thiamethoxam", "actara"), "Thiamethoxam 25% WG", "insecticide"),
    (("chlorpyrifos", "chlorpyriphos", "dursban"), "Chlorpyrifos 20% EC", "insecticide"),
    (("fipronil", "regent"), "Fipronil 5% SC", "insecticide"),
    (("neem oil", "azadirachtin", "ಬೇವಿನ ಎಣ್ಣೆ"), "Neem Oil (Azadirachtin)", "insecticide"),
    (("glyphosate", "roundup", "glycel"), "Glyphosate 41% SL", "herbicide"),
    (("paraquat", "gramoxone"), "Paraquat Dichloride", "herbicide"),
    (("pendimethalin", "stomp"), "Pendimethalin 30% EC", "herbicide"),
    (("19:19:19", "19-19-19", "npk 19"), "NPK 19:19:19", "fertilizer"),
    (("10:26:26", "10-26-26"), "NPK 10:26:26", "fertilizer"),
    (("20:20:0", "20-20-0"), "NPK 20:20:0:13", "fertilizer"),
    (("npk",), "NPK Complex Fertilizer", "fertilizer"),
    (("urea", "ಯೂರಿಯಾ", "यूरिया"), "Urea (46% N)", "fertilizer"),
    (("dap", "di-ammonium", "diammonium", "ಡಿಎಪಿ", "डीएपी"), "DAP (Di-Ammonium Phosphate)", "fertilizer"),
    (("mop", "muriate of potash", "potash", "ಪೊಟ್ಯಾಶ್"), "MOP (Muriate of Potash)", "fertilizer"),
    (("neem cake", "ಬೇವಿನ ಹಿಂಡಿ", "नीम की खली"), "Neem Cake", "manure_organic"),
    (("vermicompost", "vermi compost", "ಎರೆಹುಳು ಗೊಬ್ಬರ", "वर्मीकम्पोस्ट"), "Vermicompost", "manure_organic"),
    (("farmyard manure", "fym", "compost", "jeevamrutha", "panchagavya", "organic manure", "ಕೊಟ್ಟಿಗೆ ಗೊಬ್ಬರ"), "Organic Manure / Vermicompost", "manure_organic"),
    (("zinc", "zinc sulphate", "ಜಿಂಕ್"), "Zinc Sulphate", "micronutrient"),
    (("boron", "borax", "ಬೋರಾನ್"), "Boron / Borax", "micronutrient"),
    (("micronutrient", "chelated", "ferrous", "magnesium sulphate"), "Micronutrient Mix", "micronutrient"),
    (("humic", "seaweed", "amino acid", "bio-stimulant", "biostimulant", "growth promoter", "gibberellic"), "Humic Acid / Seaweed Bio-Stimulant", "bio_stimulant"),
    (("gypsum", "lime", "dolomite", "ಸುಣ್ಣ"), "Agricultural Lime / Gypsum", "fertilizer"),
]

# District/taluk helper lookup derived from location_service + common Karnataka taluks
TALUK_TO_DISTRICT: Dict[str, Tuple[str, str]] = {
    "sagara": ("Sagara", "Shivamogga"),
    "sagar": ("Sagara", "Shivamogga"),
    "thirthahalli": ("Thirthahalli", "Shivamogga"),
    "tirthahalli": ("Thirthahalli", "Shivamogga"),
    "hosanagara": ("Hosanagara", "Shivamogga"),
    "shikaripura": ("Shikaripura", "Shivamogga"),
    "soraba": ("Soraba", "Shivamogga"),
    "bhadravati": ("Bhadravati", "Shivamogga"),
    "sirsi": ("Sirsi", "Uttara Kannada"),
    "siddapur": ("Siddapur", "Uttara Kannada"),
    "yellapur": ("Yellapur", "Uttara Kannada"),
    "kumta": ("Kumta", "Uttara Kannada"),
    "honnavar": ("Honnavar", "Uttara Kannada"),
    "bhatkal": ("Bhatkal", "Uttara Kannada"),
    "karwar": ("Karwar", "Uttara Kannada"),
    "puttur": ("Puttur", "Dakshina Kannada"),
    "sullia": ("Sullia", "Dakshina Kannada"),
    "belthangady": ("Belthangady", "Dakshina Kannada"),
    "bantwal": ("Bantwal", "Dakshina Kannada"),
    "moodabidri": ("Moodabidri", "Dakshina Kannada"),
    "kundapura": ("Kundapura", "Udupi"),
    "karkala": ("Karkala", "Udupi"),
    "koppa": ("Koppa", "Chikkamagaluru"),
    "sringeri": ("Sringeri", "Chikkamagaluru"),
    "mudigere": ("Mudigere", "Chikkamagaluru"),
    "tarikere": ("Tarikere", "Chikkamagaluru"),
    "kadur": ("Kadur", "Chikkamagaluru"),
    "sakleshpur": ("Sakleshpur", "Hassan"),
    "arkalgud": ("Arkalgud", "Hassan"),
    "belur": ("Belur", "Hassan"),
    "arsikere": ("Arsikere", "Hassan"),
    "channarayapatna": ("Channarayapatna", "Hassan"),
    "nanjangud": ("Nanjangud", "Mysuru"),
    "hunsur": ("Hunsur", "Mysuru"),
    "t narasipura": ("T. Narasipura", "Mysuru"),
    "maddur": ("Maddur", "Mandya"),
    "pandavapura": ("Pandavapura", "Mandya"),
    "srirangapatna": ("Srirangapatna", "Mandya"),
    "channagiri": ("Channagiri", "Davanagere"),
    "harihara": ("Harihara", "Davanagere"),
    "ranebennur": ("Ranebennur", "Haveri"),
    "byadgi": ("Byadgi", "Haveri"),
    "tiptur": ("Tiptur", "Tumakuru"),
    "gubbi": ("Gubbi", "Tumakuru"),
    "kunigal": ("Kunigal", "Tumakuru"),
    "sira": ("Sira", "Tumakuru"),
    "gokak": ("Gokak", "Belagavi"),
    "athani": ("Athani", "Belagavi"),
    "chikkodi": ("Chikkodi", "Belagavi"),
    "bailhongal": ("Bailhongal", "Belagavi"),
    "kushalnagar": ("Kushalnagar", "Kodagu"),
    "virajpet": ("Virajpet", "Kodagu"),
    "madikeri": ("Madikeri", "Kodagu"),
    "chintamani": ("Chintamani", "Chikkaballapura"),
    "srinivaspur": ("Srinivaspur", "Kolar"),
    "mulbagal": ("Mulbagal", "Kolar"),
}

DISTRICT_ALIASES: Dict[str, str] = {
    "shimoga": "Shivamogga",
    "shivamogga": "Shivamogga",
    "bangalore": "Bengaluru Urban",
    "bengaluru": "Bengaluru Urban",
    "bengaluru urban": "Bengaluru Urban",
    "bengaluru rural": "Bengaluru Rural",
    "mysore": "Mysuru",
    "mysuru": "Mysuru",
    "mangalore": "Dakshina Kannada",
    "mangaluru": "Dakshina Kannada",
    "dakshina kannada": "Dakshina Kannada",
    "belgaum": "Belagavi",
    "belagavi": "Belagavi",
    "gulbarga": "Kalaburagi",
    "kalaburagi": "Kalaburagi",
    "tumkur": "Tumakuru",
    "tumakuru": "Tumakuru",
    "bellary": "Ballari",
    "ballari": "Ballari",
    "bijapur": "Vijayapura",
    "vijayapura": "Vijayapura",
    "davangere": "Davanagere",
    "davanagere": "Davanagere",
    "hubli": "Dharwad",
    "hubballi": "Dharwad",
    "dharwad": "Dharwad",
    "hassan": "Hassan",
    "mandya": "Mandya",
    "udupi": "Udupi",
    "uttara kannada": "Uttara Kannada",
    "chikkamagaluru": "Chikkamagaluru",
    "chikmagalur": "Chikkamagaluru",
    "chickmagalur": "Chikkamagaluru",
    "sagar": "Shivamogga",
    "sagara": "Shivamogga",
    "kodagu": "Kodagu",
    "coorg": "Kodagu",
    "kolar": "Kolar",
    "haveri": "Haveri",
    "gadag": "Gadag",
    "bagalkot": "Bagalkot",
    "bagalkote": "Bagalkot",
    "chitradurga": "Chitradurga",
    "raichur": "Raichur",
    "bidar": "Bidar",
    "koppal": "Koppal",
}

_PHONE_PATTERN = re.compile(r"(?:\+?\d[\d\s\-]{7,}\d)")
_EMAIL_PATTERN = re.compile(r"\S+@\S+\.\S+")
_KW_REGEX_CACHE: Dict[str, re.Pattern] = {}


def _keyword_matches(text_lower: str, kw: str) -> bool:
    """Match ASCII keywords with word boundaries to avoid substring collisions (e.g. 'coc' in 'coconut')."""
    if not kw:
        return False
    if kw.isascii():
        pat = _KW_REGEX_CACHE.get(kw)
        if pat is None:
            pat = re.compile(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])")
            _KW_REGEX_CACHE[kw] = pat
        return bool(pat.search(text_lower))
    return kw in text_lower


def _strip_pii_text(value: Optional[str]) -> Optional[str]:
    """Ensure no phone numbers or email addresses leak into anonymized signal fields."""
    if not value:
        return None
    cleaned = _EMAIL_PATTERN.sub("", str(value))
    cleaned = _PHONE_PATTERN.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,;-|")
    return cleaned or None


def normalize_district_name(raw_district: Optional[str]) -> Optional[str]:
    if not raw_district:
        return None
    cleaned = raw_district.replace(" District", "").replace(" district", "").strip()
    if not cleaned:
        return None
    state_names = {
        "karnataka", "maharashtra", "tamil nadu", "telangana",
        "andhra pradesh", "kerala", "india",
    }
    if "," in cleaned:
        parts = [p.strip() for p in cleaned.split(",") if p.strip()]
        non_state = [p for p in parts if p.lower() not in state_names]
        for p in non_state:
            low_p = p.lower()
            if low_p in DISTRICT_ALIASES:
                return DISTRICT_ALIASES[low_p]
        for p in non_state:
            low_p = p.lower()
            if low_p in TALUK_TO_DISTRICT:
                return TALUK_TO_DISTRICT[low_p][1]
        if non_state:
            cleaned = non_state[-1]
    low = cleaned.lower()
    if low in DISTRICT_ALIASES:
        return DISTRICT_ALIASES[low]
    if low in TALUK_TO_DISTRICT:
        return TALUK_TO_DISTRICT[low][1]
    return cleaned


def canonicalize_crop_name(raw_crop: Optional[str], fallback_text: Optional[str] = None) -> Optional[str]:
    """Map crop name or text into a canonical commodity name (e.g., 'Areca Nut', 'Paddy')."""
    for candidate in (raw_crop, fallback_text):
        if not candidate:
            continue
        low = str(candidate).lower()
        for keywords, canonical in CROP_ALIASES:
            if any(_keyword_matches(low, kw) for kw in keywords):
                return canonical

    if raw_crop:
        cleaned = _strip_pii_text(raw_crop)
        if cleaned:
            # Strip parenthetical grade variants like "(Fresh)" or "(Chali)" when simple
            cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", cleaned).strip()
            if cleaned and len(cleaned) <= 80:
                return cleaned[:150]
    return None


def classify_input_category(text_blob: Optional[str], product_type: Optional[str] = None) -> Optional[str]:
    """Classify agri-input into one of the 7 canonical categories."""
    combined = " ".join(p for p in (product_type or "", text_blob or "") if p).lower()
    if not combined.strip():
        return None

    # Check specific categories before generic fertilizer
    for keywords, _canon, cat in MOLECULE_RULES:
        if any(_keyword_matches(combined, kw) for kw in keywords):
            return cat

    if any(_keyword_matches(combined, k) for k in ("herbicide", "weedicide", "weed killer", "ಕಳೆನಾಶಕ")):
        return "herbicide"
    if any(_keyword_matches(combined, k) for k in ("insecticide", "pesticide", "larvicide", "miticide", "acaricide", "ಕೀಟನಾಶಕ")):
        return "insecticide"
    if any(_keyword_matches(combined, k) for k in ("fungicide", "bactericide", "bordeaux", "copper", "ಫಂಗಿಸೈಡ್")):
        return "fungicide"
    if any(_keyword_matches(combined, k) for k in ("micronutrient", "zinc", "boron", "chelated", "sulphate", "ಸೂಕ್ಷ್ಮ ಪೋಷಕಾಂಶ")):
        return "micronutrient"
    if any(_keyword_matches(combined, k) for k in ("manure", "compost", "vermi", "neem cake", "jeevamrutha", "panchagavya", "biofertilizer", "organic")):
        return "manure_organic"
    if any(_keyword_matches(combined, k) for k in ("bio-stimulant", "biostimulant", "humic", "seaweed", "amino acid", "growth promoter")):
        return "bio_stimulant"
    if any(_keyword_matches(combined, k) for k in ("fertilizer", "fertiliser", "npk", "urea", "dap", "potash", "mop", "ssp", "gypsum", "lime", "ರಸಗೊಬ್ಬರ")):
        return "fertilizer"
    return None


def extract_recommended_molecule_or_product(
    candidates: Iterable[Optional[str]],
    fallback_text: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Extract canonical (recommended_molecule_or_product, input_category) from structured fields.
    Returns (None, None) if no clear agri-input or molecule can be identified.
    """
    candidate_list = [str(c).strip() for c in candidates if c and str(c).strip()]
    joined = " | ".join(candidate_list)
    search_space = f"{joined} | {fallback_text or ''}".lower()

    for keywords, canonical_mol, cat in MOLECULE_RULES:
        if any(_keyword_matches(search_space, kw) for kw in keywords):
            return canonical_mol, cat

    # Fallback: use the first clean structured product/treatment candidate if non-empty
    for raw in candidate_list:
        cleaned = _strip_pii_text(raw)
        if cleaned and len(cleaned) >= 3:
            cat = classify_input_category(cleaned)
            if cat or len(candidate_list) > 0:
                return cleaned[:240], cat
    return None, None


def normalize_issue_or_topic(
    candidates: Iterable[Optional[str]],
    fallback_text: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Normalize disease, pest, deficiency, or agronomic topic.
    Returns (normalized_issue_or_topic, inferred_input_category, inferred_molecule).
    """
    candidate_list = [str(c).strip() for c in candidates if c and str(c).strip()]
    joined = " | ".join(candidate_list)
    search_space = f"{joined} | {fallback_text or ''}".lower()

    for keywords, normalized_issue, default_cat, default_mol in ISSUE_NORMALIZATION_RULES:
        if any(_keyword_matches(search_space, kw) for kw in keywords):
            return normalized_issue, default_cat, default_mol

    for raw in candidate_list:
        cleaned = _strip_pii_text(raw)
        if cleaned and len(cleaned) >= 3:
            return cleaned[:190], None, None
    return None, None, None


def resolve_district_and_taluk(
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    location_name: Optional[str] = None,
    district: Optional[str] = None,
    taluk: Optional[str] = None,
    user_id: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Resolve anonymized (district, taluk) without making blocking external HTTP calls
    and without storing any user identifier.
    """
    resolved_district = normalize_district_name(district)
    resolved_taluk = _strip_pii_text(taluk)

    # Check saved UserLocation in-memory (strictly for district/location_name)
    if (not resolved_district or not resolved_taluk) and user_id:
        saved = location_service.get_saved_user_location(user_id)
        if saved:
            if not resolved_district and saved.get("district"):
                resolved_district = normalize_district_name(saved.get("district"))
            if not location_name and saved.get("location_name"):
                location_name = saved.get("location_name")
            if lat is None and saved.get("latitude") is not None:
                lat = saved.get("latitude")
            if lon is None and saved.get("longitude") is not None:
                lon = saved.get("longitude")

    # Parse location_name (e.g. "Sagara, Shivamogga, Karnataka" or "Sirsi, Uttara Kannada")
    if location_name and location_name not in ("Not specified", "Karnataka, India"):
        parts = [p.strip() for p in str(location_name).split(",") if p.strip()]
        # Drop trailing state name if present
        state_names = {"karnataka", "maharashtra", "tamil nadu", "telangana", "andhra pradesh", "kerala", "india"}
        non_state_parts = [p for p in parts if p.lower() not in state_names]

        for part in non_state_parts:
            low = part.lower()
            if low in TALUK_TO_DISTRICT:
                t_name, d_name = TALUK_TO_DISTRICT[low]
                if not resolved_taluk:
                    resolved_taluk = t_name
                if not resolved_district:
                    resolved_district = d_name
            elif low in DISTRICT_ALIASES:
                if not resolved_district:
                    resolved_district = DISTRICT_ALIASES[low]

        if not resolved_district and non_state_parts:
            if len(non_state_parts) >= 2:
                resolved_taluk = resolved_taluk or non_state_parts[0]
                resolved_district = normalize_district_name(non_state_parts[1])
            else:
                resolved_district = normalize_district_name(non_state_parts[0])
        elif resolved_district and not resolved_taluk and len(non_state_parts) >= 2:
            first = non_state_parts[0]
            if first.lower() != resolved_district.lower():
                resolved_taluk = first

    # Nearest district lookup from lat/lon if district still unresolved
    if not resolved_district and lat is not None and lon is not None:
        best_dist = 999999.0
        best_name = None
        for _key, (clat, clon, dist_name, _st) in location_service.KARNATAKA_DISTRICT_COORDS.items():
            d2 = (clat - float(lat)) ** 2 + (clon - float(lon)) ** 2
            if d2 < best_dist:
                best_dist = d2
                best_name = dist_name
        if best_name and best_dist < 2.25:
            resolved_district = normalize_district_name(best_name)

    return resolved_district, resolved_taluk


def extract_signal_from_scan(
    scan_payload: Dict[str, Any],
    requested_mode: str = "auto",
    question: Optional[str] = None,
    source_override: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Extract anonymized AgriDemandSignal fields from a completed 4-in-1 Vision Scanner response.
    Returns None for blurry/unclear images or Bhoomi RTC land records.
    """
    if not isinstance(scan_payload, dict):
        return None

    result = scan_payload.get("result") or scan_payload.get("analysis") or scan_payload
    if not isinstance(result, dict):
        return None

    if result.get("is_blurry_or_unreadable") or result.get("needs_retake") or result.get("is_clear_image") is False:
        return None

    effective_mode = (
        scan_payload.get("mode")
        or result.get("detected_mode")
        or result.get("category")
        or requested_mode
        or "crop"
    ).strip().lower()

    if effective_mode in ("rtc", "blurry") or result.get("is_bhoomi_rtc"):
        return None

    # Determine canonical signal_source
    if source_override and source_override in VALID_SIGNAL_SOURCES:
        signal_source = source_override
    elif effective_mode == "disease":
        signal_source = "scanner_disease"
    elif effective_mode == "agrochemical":
        signal_source = "scanner_chemical"
    elif effective_mode == "soil":
        signal_source = "scanner_soil"
    else:
        # 4-in-1 'crop' scan: classify to disease/chemical if actionable recommendation present
        if result.get("disease_name"):
            signal_source = "scanner_disease"
        elif result.get("recommended_fertilizers") or result.get("recommended_pesticides") or result.get("chemical_treatments"):
            signal_source = "scanner_chemical"
        else:
            signal_source = "scanner_crop"

    # Extract crop name
    crops_suitable = result.get("crops_suitable") or []
    ranked_crops = result.get("ranked_suitable_crops") or []
    first_ranked_crop = ranked_crops[0].get("crop") if (ranked_crops and isinstance(ranked_crops[0], dict)) else None
    crop_name = canonicalize_crop_name(
        result.get("detected_crop")
        or (crops_suitable[0] if crops_suitable else None)
        or first_ranked_crop
        or (result.get("identified_subject") if effective_mode == "crop" else None),
        fallback_text=f"{question or ''} {result.get('summary') or ''}",
    )

    # Extract issue / topic
    issue_candidates = [
        result.get("disease_name"),
        *(result.get("deficiencies") or [])[:2],
        result.get("purpose") if effective_mode == "agrochemical" else None,
        result.get("soil_type") if effective_mode == "soil" else None,
        result.get("identified_subject"),
    ]
    issue, inferred_cat, inferred_mol = normalize_issue_or_topic(
        issue_candidates,
        fallback_text=f"{question or ''} {result.get('symptoms') or ''} {result.get('summary') or ''}",
    )

    # Extract molecule / product and input_category
    mol_candidates = [
        result.get("product_name"),
        result.get("active_ingredient"),
        *(result.get("chemical_treatments") or [])[:2],
        *(result.get("recommended_pesticides") or [])[:2],
        result.get("recommended_fertilizers"),
        *(result.get("amendments_recommended") or [])[:2],
        *(result.get("organic_treatments") or [])[:2],
    ]
    molecule, input_cat = extract_recommended_molecule_or_product(
        mol_candidates,
        fallback_text=f"{result.get('summary') or ''} {result.get('product_type') or ''} {question or ''}",
    )

    if not input_cat:
        input_cat = classify_input_category(
            f"{result.get('product_type') or ''} {molecule or ''} {result.get('summary') or ''}",
            product_type=result.get("product_type"),
        ) or inferred_cat

    if not molecule:
        molecule = inferred_mol

    if not any((crop_name, issue, molecule, input_cat)):
        return None

    return {
        "signal_source": signal_source,
        "crop_name": crop_name,
        "detected_issue_or_topic": issue,
        "input_category": input_cat,
        "recommended_molecule_or_product": molecule,
    }


def extract_signal_from_query(
    signal_source: str,
    query_text: Optional[str],
    response_text: Optional[str] = None,
    scan_context: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Extract anonymized AgriDemandSignal fields from voice/text/WhatsApp queries & AI replies.
    Filters out purely unrelated queries (e.g. weather/greeting/dairy-only questions) unless
    a crop health issue or agri-input demand signal is detected.
    """
    q_text = (query_text or "").strip()
    r_text = (response_text or "").strip()
    if not q_text and not r_text:
        return None

    combined = f"{q_text}\n{r_text}\n{scan_context or ''}"
    crop_name = canonicalize_crop_name(q_text, fallback_text=combined)
    issue, inferred_cat, inferred_mol = normalize_issue_or_topic([], fallback_text=combined)
    molecule, input_cat = extract_recommended_molecule_or_product([], fallback_text=combined)

    if not input_cat:
        input_cat = classify_input_category(combined) or inferred_cat
    if not molecule:
        molecule = inferred_mol

    # Require at least one agronomic input/outbreak signal (issue, input_category, or molecule)
    if not any((issue, input_cat, molecule)):
        return None

    if not issue:
        if input_cat and crop_name:
            issue = f"{crop_name} {INPUT_CATEGORY_LABELS.get(input_cat, input_cat)} Demand"
        elif input_cat:
            issue = f"{INPUT_CATEGORY_LABELS.get(input_cat, input_cat)} Inquiry"
        elif molecule:
            issue = f"{molecule} Inquiry"

    src = signal_source if signal_source in VALID_SIGNAL_SOURCES else "text_search"
    return {
        "signal_source": src,
        "crop_name": crop_name,
        "detected_issue_or_topic": issue,
        "input_category": input_cat,
        "recommended_molecule_or_product": molecule,
    }


def _persist_signal(
    signal_data: Dict[str, Any],
    district: Optional[str],
    taluk: Optional[str],
) -> Optional[int]:
    """Persist one anonymized AgriDemandSignal row using a fresh DB session."""
    db = database.SessionLocal()
    try:
        row = models.AgriDemandSignal(
            signal_source=signal_data["signal_source"],
            crop_name=signal_data.get("crop_name"),
            detected_issue_or_topic=signal_data.get("detected_issue_or_topic"),
            input_category=signal_data.get("input_category"),
            recommended_molecule_or_product=signal_data.get("recommended_molecule_or_product"),
            district=district,
            taluk=taluk,
            created_at=database.utc_now(),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return row.id
    except Exception as exc:
        logger.warning("[DemandIntelligence] Failed persisting signal: %s", exc)
        try:
            db.rollback()
        except Exception:
            pass
        return None
    finally:
        db.close()


def record_scan_signal_bg(
    scan_payload: Dict[str, Any],
    requested_mode: str = "auto",
    question: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    location_name: Optional[str] = None,
    user_id: Optional[str] = None,
    district: Optional[str] = None,
    taluk: Optional[str] = None,
    source_override: Optional[str] = None,
) -> Optional[int]:
    """BackgroundTasks entrypoint: extract and store anonymized signal from a scanner response."""
    try:
        signal_data = extract_signal_from_scan(
            scan_payload=scan_payload,
            requested_mode=requested_mode,
            question=question,
            source_override=source_override,
        )
        if not signal_data:
            return None
        resolved_district, resolved_taluk = resolve_district_and_taluk(
            lat=lat,
            lon=lon,
            location_name=location_name,
            district=district,
            taluk=taluk,
            user_id=user_id,
        )
        return _persist_signal(signal_data, resolved_district, resolved_taluk)
    except Exception as exc:
        logger.warning("[DemandIntelligence] record_scan_signal_bg error: %s", exc)
        return None


def record_query_signal_bg(
    signal_source: str,
    query_text: Optional[str],
    response_text: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    location_name: Optional[str] = None,
    user_id: Optional[str] = None,
    district: Optional[str] = None,
    taluk: Optional[str] = None,
    scan_context: Optional[str] = None,
) -> Optional[int]:
    """BackgroundTasks entrypoint: extract and store anonymized signal from voice/text/WhatsApp query."""
    try:
        signal_data = extract_signal_from_query(
            signal_source=signal_source,
            query_text=query_text,
            response_text=response_text,
            scan_context=scan_context,
        )
        if not signal_data:
            return None
        resolved_district, resolved_taluk = resolve_district_and_taluk(
            lat=lat,
            lon=lon,
            location_name=location_name,
            district=district,
            taluk=taluk,
            user_id=user_id,
        )
        return _persist_signal(signal_data, resolved_district, resolved_taluk)
    except Exception as exc:
        logger.warning("[DemandIntelligence] record_query_signal_bg error: %s", exc)
        return None


# ──────────────────── AGGREGATION, SURGE & STOCK-MATCH ───────────────────────


def _apply_privacy_count(raw_count: int) -> Dict[str, Any]:
    """Generalize exact counts below PRIVACY_THRESHOLD (< 5) to preserve farmer anonymity."""
    if raw_count < PRIVACY_THRESHOLD:
        return {
            "count": None,
            "display": "< 5" if raw_count > 0 else "0",
            "is_generalized": raw_count > 0,
        }
    return {
        "count": raw_count,
        "display": str(raw_count),
        "is_generalized": False,
    }


def _compute_surge_metrics(trailing_7d: int, prior_30d: int) -> Dict[str, Any]:
    """
    Compare trailing 7-day signal count against prior 30-day weekly average.
    Items with >= 1.5x growth are flagged as 'Rising Outbreak / High Demand'.
    """
    prior_weekly_avg_raw = prior_30d / (30.0 / 7.0)
    if prior_30d > 0:
        growth_multiplier = round(trailing_7d / prior_weekly_avg_raw, 2)
        is_surging = growth_multiplier >= SURGE_GROWTH_THRESHOLD
    else:
        # No prior 30-day baseline: >= 2 signals in trailing 7 days indicates emerging surge
        if trailing_7d >= 2:
            growth_multiplier = round(float(trailing_7d), 2)
            is_surging = True
        else:
            growth_multiplier = 1.0 if trailing_7d == 1 else 0.0
            is_surging = False

    if prior_30d == 0:
        prior_avg_public: Optional[float] = 0.0
        prior_avg_display = "0/wk"
    elif prior_30d < PRIVACY_THRESHOLD:
        prior_avg_public = None
        prior_avg_display = "< 5/30d"
    else:
        prior_avg_public = round(prior_weekly_avg_raw, 1)
        prior_avg_display = f"{prior_avg_public}/wk"

    trailing_privacy = _apply_privacy_count(trailing_7d)
    surge_status = "Rising Outbreak / High Demand" if is_surging else "Steady Demand"
    trend_badge = (
        f"↑ {growth_multiplier:.1f}x vs 30d avg"
        if is_surging
        else f"{growth_multiplier:.1f}x vs 30d avg" if prior_30d > 0 else "Steady"
    )

    return {
        "trailing_7d_count": trailing_privacy["count"],
        "trailing_7d_display": trailing_privacy["display"],
        "is_trailing_7d_generalized": trailing_privacy["is_generalized"],
        "prior_30d_weekly_avg": prior_avg_public,
        "prior_30d_weekly_avg_display": prior_avg_display,
        "growth_multiplier": growth_multiplier,
        "is_surging": is_surging,
        "surge_status": surge_status,
        "trend_badge": trend_badge,
    }


def _tokenize_terms(text: Optional[str]) -> set[str]:
    if not text:
        return set()
    stop = {"the", "and", "for", "with", "mix", "liquid", "powder", "spray", "wp", "ec", "sl", "sc", "wdg", "wg"}
    return {
        tok
        for tok in re.findall(r"[a-z0-9:]+", text.lower())
        if len(tok) >= 3 and tok not in stop
    }


_CATEGORY_KEYWORDS_FOR_INVENTORY: Dict[str, Tuple[str, ...]] = {
    "fungicide": ("fungicide", "bordeaux", "copper", "oxychloride", "mancozeb", "carbendazim", "tricyclazole", "metalaxyl", "hexaconazole", "azoxystrobin", "trichoderma", "sulphur"),
    "insecticide": ("insecticide", "pesticide", "imidacloprid", "confidor", "chlorpyrifos", "thiamethoxam", "fipronil", "neem oil", "azadirachtin", "dicofol"),
    "herbicide": ("herbicide", "weedicide", "glyphosate", "paraquat", "pendimethalin"),
    "fertilizer": ("fertilizer", "fertiliser", "npk", "19:19:19", "10:26:26", "20:20:0", "urea", "dap", "mop", "potash", "gypsum", "lime"),
    "manure_organic": ("manure", "neem cake", "vermicompost", "compost", "organic", "jeevamrutha", "biofertilizer"),
    "micronutrient": ("micronutrient", "zinc", "boron", "borax", "ferrous", "magnesium", "chelated"),
    "bio_stimulant": ("bio-stimulant", "biostimulant", "humic", "seaweed", "amino", "growth promoter"),
}


_GENERIC_INPUT_TOKENS = {
    "fungicide", "insecticide", "herbicide", "fertilizer", "fertiliser",
    "manure", "organic", "micronutrient", "biostimulant", "bio-stimulant",
    "bio", "stimulant", "mix", "complex", "inquiry", "demand",
}


def _match_shop_inventory(
    input_category: Optional[str],
    molecule: Optional[str],
    shop_items: List[models.ShopInventoryItem],
) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Cross-reference a recommended input/category against a shop's inventory.
    Returns (stock_status, matched_items) where stock_status is:
      - 'in_stock': matching item has available_stock > 0 and not is_out_of_stock
      - 'out_of_stock': matching item(s) exist in shop inventory, but all are out of stock
      - 'missing': no matching item in the shop's inventory
    """
    if not shop_items:
        return "missing", []

    mol_tokens = _tokenize_terms(molecule)
    specific_mol_tokens = {
        tok for tok in mol_tokens
        if tok not in _GENERIC_INPUT_TOKENS and not tok.endswith("%") and not tok.isdigit()
    }
    cat_lower = (input_category or "").strip().lower()
    cat_kws = _CATEGORY_KEYWORDS_FOR_INVENTORY.get(cat_lower, ())

    direct_matches: List[models.ShopInventoryItem] = []
    category_matches: List[models.ShopInventoryItem] = []

    for item in shop_items:
        item_cat = (item.category or "").strip().lower()
        item_text = f"{item.item_name or ''} {item.brand_or_model or ''}".lower()
        item_tokens = _tokenize_terms(item_text)

        if specific_mol_tokens and (specific_mol_tokens & item_tokens):
            direct_matches.append(item)
        elif not specific_mol_tokens:
            if cat_lower and item_cat == cat_lower:
                category_matches.append(item)
            elif item_cat in ("inputs", "fertilizer", "fungicide", "insecticide", "manure_organic", "micronutrient") and cat_kws:
                if any(kw in item_text for kw in cat_kws):
                    category_matches.append(item)

    matched = direct_matches if specific_mol_tokens else category_matches
    if not matched:
        return "missing", []

    serialized = [
        {
            "id": it.id,
            "item_name": it.item_name,
            "category": it.category,
            "brand_or_model": it.brand_or_model,
            "available_stock": max(0, int(it.available_stock or 0)),
            "unit": it.unit,
            "selling_price_inr": float(it.selling_price_inr),
            "is_out_of_stock": bool(it.is_out_of_stock or int(it.available_stock or 0) <= 0),
        }
        for it in matched
    ]
    has_in_stock = any(not s["is_out_of_stock"] and s["available_stock"] > 0 for s in serialized)
    return ("in_stock" if has_in_stock else "out_of_stock"), serialized


def get_demand_radar(
    db: Session,
    district: Optional[str] = None,
    taluk: Optional[str] = None,
    days: int = 15,
    seller_user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Aggregate anonymized AgriDemandSignal rows into:
      - Top scanned crop diseases & pest clusters (with 7d vs 30d surge detection)
      - Top searched fertilizers, pesticides, and organic manures
      - Actionable Stock-Match recommendations cross-referenced against shop inventory
    """
    now = database.utc_now()
    window_days = max(1, min(int(days or 15), 90))
    window_start = now - timedelta(days=window_days)
    trailing_7d_start = now - timedelta(days=7)
    prior_30d_start = now - timedelta(days=37)

    norm_district = normalize_district_name(district) if district and district.strip().lower() not in ("all", "") else None
    clean_taluk = taluk.strip() if taluk and taluk.strip().lower() not in ("all", "") else None

    # Fetch all signals within [now - max(window_days, 37), now] in one indexed query
    lookback_start = min(window_start, prior_30d_start)
    query = db.query(models.AgriDemandSignal).filter(models.AgriDemandSignal.created_at >= lookback_start)
    if norm_district:
        dist_low = norm_district.lower()
        query = query.filter(
            or_(
                func.lower(models.AgriDemandSignal.district) == dist_low,
                func.lower(models.AgriDemandSignal.district).like(f"{dist_low},%"),
            )
        )
    if clean_taluk:
        query = query.filter(func.lower(models.AgriDemandSignal.taluk) == clean_taluk.lower())

    rows = query.all()

    # Load logged-in shop inventory if seller_user_id is available
    shop_items: List[models.ShopInventoryItem] = []
    if seller_user_id is not None:
        shop_items = (
            db.query(models.ShopInventoryItem)
            .filter(models.ShopInventoryItem.seller_user_id == seller_user_id)
            .all()
        )

    # Group by (district, crop_name, detected_issue_or_topic) for outbreak/cluster surge detection
    outbreak_buckets: Dict[Tuple[str, str, str], Dict[str, Any]] = defaultdict(
        lambda: {
            "window_count": 0,
            "trailing_7d": 0,
            "prior_30d": 0,
            "taluks": Counter(),
            "molecules": Counter(),
            "categories": Counter(),
            "sources": Counter(),
        }
    )

    # Group by (input_category, recommended_molecule_or_product) for top searched agri-inputs
    input_buckets: Dict[Tuple[str, str], Dict[str, Any]] = defaultdict(
        lambda: {
            "window_count": 0,
            "trailing_7d": 0,
            "prior_30d": 0,
            "crops": Counter(),
            "issues": Counter(),
            "districts": Counter(),
        }
    )

    available_districts: Counter = Counter()
    total_window_signals = 0

    for row in rows:
        created = row.created_at
        if created is None:
            continue
        if getattr(created, "tzinfo", None) is not None:
            created = created.replace(tzinfo=None)

        in_window = created >= window_start
        in_trailing_7d = created >= trailing_7d_start
        in_prior_30d = prior_30d_start <= created < trailing_7d_start

        norm_row_dist = normalize_district_name(row.district) if row.district else None
        dist_label = norm_row_dist or norm_district or "All Districts"
        if in_window:
            total_window_signals += 1
            if norm_row_dist:
                available_districts[norm_row_dist] += 1

        # 1. Outbreak / Crop Issue Cluster bucket
        if row.detected_issue_or_topic:
            crop_label = row.crop_name or "General"
            issue_label = row.detected_issue_or_topic
            b = outbreak_buckets[(dist_label, crop_label, issue_label)]
            if in_window:
                b["window_count"] += 1
            if in_trailing_7d:
                b["trailing_7d"] += 1
            if in_prior_30d:
                b["prior_30d"] += 1
            if row.taluk:
                b["taluks"][row.taluk] += 1
            if row.recommended_molecule_or_product:
                b["molecules"][row.recommended_molecule_or_product] += 1
            if row.input_category:
                b["categories"][row.input_category] += 1
            if row.signal_source:
                b["sources"][row.signal_source] += 1

        # 2. Input Demand bucket
        if row.input_category or row.recommended_molecule_or_product:
            cat_key = row.input_category or classify_input_category(row.recommended_molecule_or_product) or "fertilizer"
            mol_key = row.recommended_molecule_or_product or INPUT_CATEGORY_LABELS.get(cat_key, cat_key.title())
            ib = input_buckets[(cat_key, mol_key)]
            if in_window:
                ib["window_count"] += 1
            if in_trailing_7d:
                ib["trailing_7d"] += 1
            if in_prior_30d:
                ib["prior_30d"] += 1
            if row.crop_name:
                ib["crops"][row.crop_name] += 1
            if row.detected_issue_or_topic:
                ib["issues"][row.detected_issue_or_topic] += 1
            if row.district:
                ib["districts"][row.district] += 1

    # Format outbreak clusters
    top_crop_outbreaks: List[Dict[str, Any]] = []
    for (dist_label, crop_label, issue_label), stats in outbreak_buckets.items():
        if stats["window_count"] == 0 and stats["trailing_7d"] == 0:
            continue
        surge = _compute_surge_metrics(stats["trailing_7d"], stats["prior_30d"])
        win_priv = _apply_privacy_count(stats["window_count"])
        top_mol = stats["molecules"].most_common(1)[0][0] if stats["molecules"] else None
        top_cat = stats["categories"].most_common(1)[0][0] if stats["categories"] else None
        top_taluk = stats["taluks"].most_common(1)[0][0] if stats["taluks"] else None

        top_crop_outbreaks.append({
            "district": dist_label,
            "taluk": top_taluk,
            "crop_name": crop_label,
            "detected_issue_or_topic": issue_label,
            "input_category": top_cat,
            "input_category_label": INPUT_CATEGORY_LABELS.get(top_cat, top_cat) if top_cat else None,
            "recommended_molecule_or_product": top_mol,
            "signal_count": win_priv["count"],
            "display_count": win_priv["display"],
            "is_count_generalized": win_priv["is_generalized"],
            "sources": list(stats["sources"].keys()),
            "_sort_trailing": stats["trailing_7d"],
            "_sort_window": stats["window_count"],
            **surge,
        })

    top_crop_outbreaks.sort(
        key=lambda x: (
            1 if x["is_surging"] else 0,
            x["growth_multiplier"],
            x["_sort_trailing"],
            x["_sort_window"],
        ),
        reverse=True,
    )
    for item in top_crop_outbreaks:
        item.pop("_sort_trailing", None)
        item.pop("_sort_window", None)

    # Format top searched inputs (fertilizers, pesticides, organic manures)
    top_searched_inputs: List[Dict[str, Any]] = []
    for (cat_key, mol_key), stats in input_buckets.items():
        if stats["window_count"] == 0 and stats["trailing_7d"] == 0:
            continue
        surge = _compute_surge_metrics(stats["trailing_7d"], stats["prior_30d"])
        win_priv = _apply_privacy_count(stats["window_count"])
        top_crop = stats["crops"].most_common(1)[0][0] if stats["crops"] else None
        top_issue = stats["issues"].most_common(1)[0][0] if stats["issues"] else None

        top_searched_inputs.append({
            "input_category": cat_key,
            "input_category_label": INPUT_CATEGORY_LABELS.get(cat_key, cat_key.replace("_", " ").title()),
            "recommended_molecule_or_product": mol_key,
            "top_crops": [c for c, _ in stats["crops"].most_common(3)],
            "top_crop": top_crop,
            "top_issue": top_issue,
            "signal_count": win_priv["count"],
            "display_count": win_priv["display"],
            "is_count_generalized": win_priv["is_generalized"],
            "_sort_trailing": stats["trailing_7d"],
            "_sort_window": stats["window_count"],
            **surge,
        })

    top_searched_inputs.sort(
        key=lambda x: (
            1 if x["is_surging"] else 0,
            x["_sort_trailing"],
            x["_sort_window"],
            x["growth_multiplier"],
        ),
        reverse=True,
    )
    for item in top_searched_inputs:
        item.pop("_sort_trailing", None)
        item.pop("_sort_window", None)

    # Cross-reference surging / high-demand inputs against shop's live inventory
    stock_recommendations: List[Dict[str, Any]] = []
    for inp in top_searched_inputs[:15]:
        stock_status, matched_items = _match_shop_inventory(
            input_category=inp["input_category"],
            molecule=inp["recommended_molecule_or_product"],
            shop_items=shop_items,
        )
        if stock_status == "in_stock":
            rec_label = "In Stock — High Local Demand"
            action_hint = "Already in your shop stock. Keep visible at counter for local farmers."
        elif stock_status == "out_of_stock":
            rec_label = "Restock Recommended"
            action_hint = "Marked Out of Stock in your shop while local demand is rising — restock immediately."
        else:
            rec_label = "Restock Recommended"
            action_hint = "Not currently listed in your shop stock — procure & add to capture local demand."

        stock_recommendations.append({
            "input_category": inp["input_category"],
            "input_category_label": inp["input_category_label"],
            "recommended_molecule_or_product": inp["recommended_molecule_or_product"],
            "related_crop": inp.get("top_crop"),
            "related_issue": inp.get("top_issue"),
            "signal_count": inp["signal_count"],
            "display_count": inp["display_count"],
            "is_count_generalized": inp["is_count_generalized"],
            "trailing_7d_count": inp["trailing_7d_count"],
            "trailing_7d_display": inp["trailing_7d_display"],
            "growth_multiplier": inp["growth_multiplier"],
            "is_surging": inp["is_surging"],
            "surge_status": inp["surge_status"],
            "trend_badge": inp["trend_badge"],
            "stock_status": stock_status,
            "recommendation_label": rec_label,
            "action_hint": action_hint,
            "matched_inventory_items": matched_items,
        })

    # Prioritize surging restock opportunities first, then surging in-stock, then steady
    stock_recommendations.sort(
        key=lambda r: (
            1 if r["is_surging"] else 0,
            1 if r["stock_status"] != "in_stock" else 0,
            r["growth_multiplier"],
        ),
        reverse=True,
    )

    total_privacy = _apply_privacy_count(total_window_signals)
    rising_outbreaks_7d = [o for o in top_crop_outbreaks if o["is_surging"]]
    restock_recommended = [r for r in stock_recommendations if r["stock_status"] != "in_stock"]
    in_stock_high_demand = [r for r in stock_recommendations if r["stock_status"] == "in_stock"]
    surging_outbreaks_count = len(rising_outbreaks_7d)
    restock_count = len(restock_recommended)
    in_stock_high_demand_count = len(in_stock_high_demand)

    return {
        "district": norm_district or "All Districts",
        "taluk": clean_taluk,
        "days": window_days,
        "privacy_threshold": PRIVACY_THRESHOLD,
        "surge_threshold_multiplier": SURGE_GROWTH_THRESHOLD,
        "shop_authenticated": seller_user_id is not None,
        "shop_inventory_count": len(shop_items),
        "summary": {
            "total_signals": total_privacy["count"],
            "total_signals_display": total_privacy["display"],
            "is_total_generalized": total_privacy["is_generalized"],
            "surging_outbreaks_count": surging_outbreaks_count,
            "restock_recommended_count": restock_count,
            "in_stock_high_demand_count": in_stock_high_demand_count,
        },
        "available_districts": [d for d, _ in available_districts.most_common(20)],
        "top_crop_outbreaks": top_crop_outbreaks[:15],
        "rising_outbreaks_7d": rising_outbreaks_7d[:15],
        "top_searched_inputs": top_searched_inputs[:15],
        "stock_recommendations": stock_recommendations,
        "restock_recommended": restock_recommended,
        "in_stock_high_demand": in_stock_high_demand,
    }
