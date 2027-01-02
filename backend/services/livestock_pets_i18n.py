"""
Kannada (kn) and Hindi (hi) localization helpers for `/api/livestock-pets`.

All functions are pure and side-effect free: canonical English/database fields
(`id`, `title`, `category`, `breed_or_type`, `quantity`, `age`, `price_inr`,
`location`, `owner_name`, `owner_phone`, `description`, `created_at`) are always
preserved unchanged, and localized values are added via the six optional
`localized_*` fields (which are `None` for English or unmapped languages).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple


SUPPORTED_LOCALES = ("kn", "hi")

_CANONICAL_FIELDS: Tuple[str, ...] = (
    "id",
    "title",
    "category",
    "breed_or_type",
    "quantity",
    "age",
    "price_inr",
    "location",
    "owner_name",
    "owner_phone",
    "description",
    "created_at",
)

_LOCALIZED_FIELDS: Tuple[str, ...] = (
    "localized_title",
    "localized_breed_or_type",
    "localized_age",
    "localized_location",
    "localized_owner_name",
    "localized_description",
)


def _short_lang(language: Optional[str]) -> str:
    """Normalize language codes such as 'kn-IN' -> 'kn', 'hi-IN' -> 'hi', 'en-IN' -> 'en'."""
    if not language or not isinstance(language, str):
        return "en"
    clean = language.strip().lower().replace("_", "-")
    if not clean:
        return "en"
    short = clean.split("-")[0]
    if short in ("kn", "kannada"):
        return "kn"
    if short in ("hi", "hindi"):
        return "hi"
    if short in ("en", "english"):
        return "en"
    return short


# ============================================================================
# AGE LOCALIZATION (REGEX-BASED, SINGULAR/PLURAL & RANGES)
# ============================================================================

_AGE_UNITS_I18N: Dict[str, Dict[str, Tuple[str, str]]] = {
    # unit_key -> locale -> (singular, plural)
    "day": {
        "kn": ("ದಿನ", "ದಿನಗಳು"),
        "hi": ("दिन", "दिन"),
    },
    "week": {
        "kn": ("ವಾರ", "ವಾರಗಳು"),
        "hi": ("सप्ताह", "सप्ताह"),
    },
    "month": {
        "kn": ("ತಿಂಗಳು", "ತಿಂಗಳುಗಳು"),
        "hi": ("महीना", "महीने"),
    },
    "year": {
        "kn": ("ವರ್ಷ", "ವರ್ಷಗಳು"),
        "hi": ("साल", "साल"),
    },
}

_AGE_UNIT_ALIASES: Dict[str, str] = {
    "d": "day",
    "day": "day",
    "days": "day",
    "wk": "week",
    "wks": "week",
    "week": "week",
    "weeks": "week",
    "mo": "month",
    "mos": "month",
    "month": "month",
    "months": "month",
    "yr": "year",
    "yrs": "year",
    "year": "year",
    "years": "year",
}

_AGE_FULL_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)"
    r"(?:\s*(?:-|–|—|to)\s*(\d+(?:\.\d+)?))?"
    r"\s*(days?|weeks?|wks?|months?|mos?|years?|yrs?)"
    r"(?:\s+old)?\s*$",
    re.IGNORECASE,
)

_AGE_INLINE_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)"
    r"(?:\s*(?:-|–|—|to)\s*(\d+(?:\.\d+)?))?"
    r"\s*(days?|weeks?|wks?|months?|mos?|years?|yrs?)\b",
    re.IGNORECASE,
)


def _format_age_unit(num1: str, num2: Optional[str], raw_unit: str, short_lang: str) -> str:
    unit_key = _AGE_UNIT_ALIASES[raw_unit.lower()]
    singular, plural = _AGE_UNITS_I18N[unit_key][short_lang]
    if num2 is not None:
        return f"{num1} - {num2} {plural}"
    is_singular = float(num1) == 1.0
    label = singular if is_singular else plural
    return f"{num1} {label}"


def localize_age(age: Optional[str], language: str = "en") -> Optional[str]:
    """Localize age strings (singular/plural and ranges) into Kannada or Hindi."""
    if not age or not isinstance(age, str) or not age.strip():
        return None
    short = _short_lang(language)
    if short not in SUPPORTED_LOCALES:
        return None

    text = age.strip()
    full_match = _AGE_FULL_RE.match(text)
    if full_match:
        num1, num2, raw_unit = full_match.groups()
        return _format_age_unit(num1, num2, raw_unit, short)

    matched = False

    def _replace_inline(match: re.Match[str]) -> str:
        nonlocal matched
        matched = True
        num1, num2, raw_unit = match.groups()
        return _format_age_unit(num1, num2, raw_unit, short)

    substituted = _AGE_INLINE_RE.sub(_replace_inline, text)
    if matched:
        return substituted
    return None


# ============================================================================
# LOCATION LOCALIZATION (SEEDED LOCATIONS + KARNATAKA DISTRICT/TALUK FALLBACK)
# ============================================================================

_EXACT_LOCATIONS_I18N: Dict[str, Dict[str, str]] = {
    "malavalli, mandya": {
        "kn": "ಮಳವಳ್ಳಿ, ಮಂಡ್ಯ",
        "hi": "मलवल्ली, मंड्या",
    },
    "hessarghatta, bengaluru rural": {
        "kn": "ಹೆಸರಘಟ್ಟ, ಬೆಂಗಳೂರು ಗ್ರಾಮಾಂತರ",
        "hi": "हेसरघट्टा, बेंगलुरु ग्रामीण",
    },
    "kundapura, udupi": {
        "kn": "ಕುಂದಾಪುರ, ಉಡುಪಿ",
        "hi": "कुंदापुर, उडुपी",
    },
    "vijayapura rural, vijayapura": {
        "kn": "ವಿಜಯಪುರ ಗ್ರಾಮಾಂತರ, ವಿಜಯಪುರ",
        "hi": "विजयपुरा ग्रामीण, विजयपुरा",
    },
    "bannur, mysuru": {
        "kn": "ಬನ್ನೂರು, ಮೈಸೂರು",
        "hi": "बन्नूर, मैसूरु",
    },
    "mudhol, bagalkote": {
        "kn": "ಮುಧೋಳ, ಬಾಗಲಕೋಟೆ",
        "hi": "मुधोल, बागलकोट",
    },
    "bhadravathi, shivamogga": {
        "kn": "ಭದ್ರಾವತಿ, ಶಿವಮೊಗ್ಗ",
        "hi": "भद्रावती, शिवमोग्गा",
    },
    "belur, hassan": {
        "kn": "ಬೇಲೂರು, ಹಾಸನ",
        "hi": "बेलूर, हासन",
    },
    "arsikere, hassan": {
        "kn": "ಅರಸೀಕೆರೆ, ಹಾಸನ",
        "hi": "अरसीकेरे, हासन",
    },
    "sakleshpur, hassan": {
        "kn": "ಸಕಲೇಶಪುರ, ಹಾಸನ",
        "hi": "सकलेशपुर, हासन",
    },
}

_LOCATION_TOKENS_I18N: Dict[str, Dict[str, str]] = {
    # Multi-word Karnataka districts & places
    "bengaluru rural": {"kn": "ಬೆಂಗಳೂರು ಗ್ರಾಮಾಂತರ", "hi": "बेंगलुरु ग्रामीण"},
    "bengaluru urban": {"kn": "ಬೆಂಗಳೂರು ನಗರ", "hi": "बेंगलुरु शहरी"},
    "uttara kannada": {"kn": "ಉತ್ತರ ಕನ್ನಡ", "hi": "उत्तर कन्नड़"},
    "dakshina kannada": {"kn": "ದಕ್ಷಿಣ ಕನ್ನಡ", "hi": "दक्षिण कन्नड़"},
    "vijayapura rural": {"kn": "ವಿಜಯಪುರ ಗ್ರಾಮಾಂತರ", "hi": "विजयपुरा ग्रामीण"},
    "dharwad rural": {"kn": "ಧಾರವಾಡ ಗ್ರಾಮಾಂತರ", "hi": "धारवाड़ ग्रामीण"},
    "bagalkote town": {"kn": "ಬಾಗಲಕೋಟೆ ಪಟ್ಟಣ", "hi": "बागलकोट नगर"},
    "t. narasipura": {"kn": "ಟಿ. ನರಸೀಪುರ", "hi": "टी. नरसीपुर"},
    # All Karnataka districts + major taluks/towns
    "channarayapatna": {"kn": "ಚನ್ನರಾಯಪಟ್ಟಣ", "hi": "चन्नरायपट्टणा"},
    "chikkaballapura": {"kn": "ಚಿಕ್ಕಬಳ್ಳಾಪುರ", "hi": "चिक्कबल्लापुर"},
    "chikkaballapur": {"kn": "ಚಿಕ್ಕಬಳ್ಳಾಪುರ", "hi": "चिक्कबल्लापुर"},
    "chikkamagaluru": {"kn": "ಚಿಕ್ಕಮಗಳೂರು", "hi": "चिक्कमगलूरु"},
    "chamarajanagar": {"kn": "ಚಾಮರಾಜನಗರ", "hi": "चामराजनगर"},
    "doddaballapura": {"kn": "ದೊಡ್ಡಬಳ್ಳಾಪುರ", "hi": "दोड्डबल्लापुर"},
    "srirangapatna": {"kn": "ಶ್ರೀರಂಗಪಟ್ಟಣ", "hi": "श्रीरंगपट्टण"},
    "holenarasipura": {"kn": "ಹೊಳೆನರಸೀಪುರ", "hi": "होलेनरसीपुर"},
    "krishnarajpet": {"kn": "ಕೃಷ್ಣರಾಜಪೇಟೆ", "hi": "कृष्णराजपेट"},
    "hessarghatta": {"kn": "ಹೆಸರಘಟ್ಟ", "hi": "हेसरघट्टा"},
    "shikaripura": {"kn": "ಶಿಕಾರಿಪುರ", "hi": "शिकारीपुर"},
    "thirthahalli": {"kn": "ತೀರ್ಥಹಳ್ಳಿ", "hi": "तीर्थहल्ली"},
    "bhadravathi": {"kn": "ಭದ್ರಾವತಿ", "hi": "भद्रावती"},
    "devanahalli": {"kn": "ದೇವನಹಳ್ಳಿ", "hi": "देवनहल्ली"},
    "nelamangala": {"kn": "ನೆಲಮಂಗಲ", "hi": "नेलमंगला"},
    "chitradurga": {"kn": "ಚಿತ್ರದುರ್ಗ", "hi": "चित्रदुर्ग"},
    "vijayanagara": {"kn": "ವಿಜಯನಗರ", "hi": "विजयनगर"},
    "periyapatna": {"kn": "ಪಿರಿಯಾಪಟ್ಟಣ", "hi": "पिरियापट्टण"},
    "nagamangala": {"kn": "ನಾಗಮಂಗಲ", "hi": "नागमंगला"},
    "pandavapura": {"kn": "ಪಾಂಡವಪುರ", "hi": "पांडवपुर"},
    "sakleshpur": {"kn": "ಸಕಲೇಶಪುರ", "hi": "सकलेशपुर"},
    "vijayapura": {"kn": "ವಿಜಯಪುರ", "hi": "विजयपुरा"},
    "shivamogga": {"kn": "ಶಿವಮೊಗ್ಗ", "hi": "शिवमोग्गा"},
    "ramanagara": {"kn": "ರಾಮನಗರ", "hi": "रामनगर"},
    "kalaburagi": {"kn": "ಕಲಬುರಗಿ", "hi": "कलबुरगी"},
    "davanagere": {"kn": "ದಾವಣಗೆರೆ", "hi": "दवणगेरे"},
    "bailhongal": {"kn": "ಬೈಲಹೊಂಗಲ", "hi": "बैलहोंगल"},
    "kundapura": {"kn": "ಕುಂದಾಪುರ", "hi": "कुंदापुर"},
    "nanjangud": {"kn": "ನಂಜನಗೂಡು", "hi": "नंजनगुड"},
    "bengaluru": {"kn": "ಬೆಂಗಳೂರು", "hi": "बेंगलुरु"},
    "mangaluru": {"kn": "ಮಂಗಳೂರು", "hi": "मंगलुरु"},
    "bagalkote": {"kn": "ಬಾಗಲಕೋಟೆ", "hi": "बागलकोट"},
    "jamkhandi": {"kn": "ಜಮಖಂಡಿ", "hi": "जमखंडी"},
    "malavalli": {"kn": "ಮಳವಳ್ಳಿ", "hi": "मलवल्ली"},
    "karnataka": {"kn": "ಕರ್ನಾಟಕ", "hi": "कर्नाटक"},
    "hosapete": {"kn": "ಹೊಸಪೇಟೆ", "hi": "होसपेटे"},
    "hosakote": {"kn": "ಹೊಸಕೋಟೆ", "hi": "होसकोटे"},
    "tumakuru": {"kn": "ತುಮಕೂರು", "hi": "तुमकुरु"},
    "belagavi": {"kn": "ಬೆಳಗಾವಿ", "hi": "बेलगावी"},
    "hubballi": {"kn": "ಹುಬ್ಬಳ್ಳಿ", "hi": "हुबली"},
    "arsikere": {"kn": "ಅರಸೀಕೆರೆ", "hi": "अरसीकेरे"},
    "madikeri": {"kn": "ಮಡಿಕೇರಿ", "hi": "मडिकेरी"},
    "mulbagal": {"kn": "ಮುಳಬಾಗಿಲು", "hi": "मुलबागल"},
    "chikkodi": {"kn": "ಚಿಕ್ಕೋಡಿ", "hi": "चिक्कोडी"},
    "dharwad": {"kn": "ಧಾರವಾಡ", "hi": "धारवाड़"},
    "raichur": {"kn": "ರಾಯಚೂರು", "hi": "रायचूर"},
    "ballari": {"kn": "ಬಳ್ಳಾರಿ", "hi": "बल्लारी"},
    "bellary": {"kn": "ಬಳ್ಳಾರಿ", "hi": "बल्लारी"},
    "karkala": {"kn": "ಕಾರ್ಕಳ", "hi": "कारकला"},
    "sagara": {"kn": "ಸಾಗರ", "hi": "सागर"},
    "soraba": {"kn": "ಸೊರಬ", "hi": "सोरब"},
    "hassan": {"kn": "ಹಾಸನ", "hi": "हासन"},
    "mandya": {"kn": "ಮಂಡ್ಯ", "hi": "मंड्या"},
    "mysuru": {"kn": "ಮೈಸೂರು", "hi": "मैसूरु"},
    "maddur": {"kn": "ಮದ್ದೂರು", "hi": "मद्दूर"},
    "bannur": {"kn": "ಬನ್ನೂರು", "hi": "बन्नूर"},
    "mudhol": {"kn": "ಮುಧೋಳ", "hi": "मुधोल"},
    "hunsur": {"kn": "ಹುಣಸೂರು", "hi": "हुणसूर"},
    "tiptur": {"kn": "ತಿಪಟೂರು", "hi": "तिपटूर"},
    "kodagu": {"kn": "ಕೊಡಗು", "hi": "कोडगु"},
    "haveri": {"kn": "ಹಾವೇರಿ", "hi": "हावेरी"},
    "koppal": {"kn": "ಕೊಪ್ಪಳ", "hi": "कोप्पल"},
    "yadgir": {"kn": "ಯಾದಗಿರಿ", "hi": "यादगिरि"},
    "karwar": {"kn": "ಕಾರವಾರ", "hi": "कारवार"},
    "athani": {"kn": "ಅಥಣಿ", "hi": "अथणी"},
    "badami": {"kn": "ಬಾದಾಮಿ", "hi": "बादामी"},
    "belur": {"kn": "ಬೇಲೂರು", "hi": "बेलूर"},
    "udupi": {"kn": "ಉಡುಪಿ", "hi": "उडुपी"},
    "kolar": {"kn": "ಕೋಲಾರ", "hi": "कोलार"},
    "gadag": {"kn": "ಗದಗ", "hi": "गदग"},
    "bidar": {"kn": "ಬೀದರ್", "hi": "बीदर"},
    "sirsi": {"kn": "ಸಿರಸಿ", "hi": "सिरसी"},
    "gubbi": {"kn": "ಗುಬ್ಬಿ", "hi": "गुब्बी"},
    "gokak": {"kn": "ಗೋಕಾಕ್", "hi": "गोकक"},
    "sira": {"kn": "ಶಿರಾ", "hi": "सिरा"},
    "rural": {"kn": "ಗ್ರಾಮಾಂತರ", "hi": "ग्रामीण"},
    "urban": {"kn": "ನಗರ", "hi": "शहरी"},
    "town": {"kn": "ಪಟ್ಟಣ", "hi": "नगर"},
}

_LOCATION_TOKEN_KEYS_SORTED: List[str] = sorted(
    _LOCATION_TOKENS_I18N.keys(), key=len, reverse=True
)
_LOCATION_TOKEN_RE = re.compile(
    r"(?<![A-Za-z])("
    + "|".join(re.escape(k) for k in _LOCATION_TOKEN_KEYS_SORTED)
    + r")(?![A-Za-z])",
    re.IGNORECASE,
)


def localize_location(location: Optional[str], language: str = "en") -> Optional[str]:
    """Localize seeded and custom Karnataka town/district location strings."""
    if not location or not isinstance(location, str) or not location.strip():
        return None
    short = _short_lang(language)
    if short not in SUPPORTED_LOCALES:
        return None

    cleaned = location.strip()
    exact = _EXACT_LOCATIONS_I18N.get(cleaned.lower())
    if exact:
        return exact[short]

    parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    if not parts:
        return None

    localized_parts: List[str] = []
    any_localized = False

    for part in parts:
        direct = _LOCATION_TOKENS_I18N.get(part.lower())
        if direct:
            localized_parts.append(direct[short])
            any_localized = True
            continue

        part_changed = False

        def _replace_token(match: re.Match[str]) -> str:
            nonlocal part_changed
            entry = _LOCATION_TOKENS_I18N.get(match.group(1).lower())
            if not entry:
                return match.group(1)
            part_changed = True
            return entry[short]

        substituted = _LOCATION_TOKEN_RE.sub(_replace_token, part)
        if part_changed:
            any_localized = True
        localized_parts.append(substituted)

    if not any_localized:
        return None
    return ", ".join(localized_parts)


# ============================================================================
# BREED / TYPE, OWNER NAME & SEEDED LISTING TRANSLATIONS (ALL 10 SEEDED ITEMS)
# ============================================================================

_BREED_OR_TYPE_I18N: Dict[str, Dict[str, str]] = {
    "naati koli": {
        "kn": "ನಾಟಿ ಕೋಳಿ",
        "hi": "नाटी कोली (देसी मुर्गी)",
    },
    "giriraja": {
        "kn": "ಗಿರಿರಾಜ",
        "hi": "गिरिराज",
    },
    "ducks (khaki campbell)": {
        "kn": "ಬಾತುಕೋಳಿಗಳು (ಖಾಕಿ ಕ್ಯಾಂಪ್‌ಬೆಲ್)",
        "hi": "बत्तख (खाकी कैम्पबेल)",
    },
    "osmanabadi goat": {
        "kn": "ಉಸ್ಮಾನಾಬಾದಿ ಮೇಕೆ",
        "hi": "उस्मानाबादी बकरी",
    },
    "bannur sheep": {
        "kn": "ಬನ್ನೂರು ಕುರಿ",
        "hi": "बन्नूर भेड़",
    },
    "mudhol hound": {
        "kn": "ಮುಧೋಳ ನಾಯಿ",
        "hi": "मुधोल हाउंड (शिकारी कुत्ता)",
    },
    "indian pariah puppies": {
        "kn": "ಭಾರತೀಯ ದೇಸಿ ಕಾವಲು ನಾಯಿ ಮರಿಗಳು",
        "hi": "भारतीय देसी (पारिया) रक्षक पिल्ले",
    },
    "rabbits": {
        "kn": "ಮೊಲಗಳು",
        "hi": "खरगोश",
    },
    "hallikar working bullocks": {
        "kn": "ಹಳ್ಳಿಕಾರ್ ಉಳುಮೆ ಎತ್ತುಗಳು",
        "hi": "हल्लीकर जुताई बैल",
    },
    "domestic farm geese": {
        "kn": "ಸಾಕು ಹೆಬ್ಬಾತುಗಳು (ಫಾರ್ಮ್ ಗೀಸ್)",
        "hi": "पालतू फार्म हंस (गीज़)",
    },
}

_OWNER_NAMES_I18N: Dict[str, Dict[str, str]] = {
    "Chikkanna Gowda": {
        "kn": "ಚಿಕ್ಕಣ್ಣ ಗೌಡ",
        "hi": "चिक्कन्ना गौड़ा",
    },
    "Anand Kumar": {
        "kn": "ಆನಂದ್ ಕುಮಾರ್",
        "hi": "आनंद कुमार",
    },
    "Sudhakar Poojary": {
        "kn": "ಸುಧಾಕರ್ ಪೂಜಾರಿ",
        "hi": "सुधाकर पुजारी",
    },
    "Basappa Biradar": {
        "kn": "ಬಸಪ್ಪ ಬಿರಾದಾರ್",
        "hi": "बसप्पा बिरादर",
    },
    "Mahadevaiah K.": {
        "kn": "ಮಹದೇವಯ್ಯ ಕೆ.",
        "hi": "महादेवैया के.",
    },
    "Hanumanth Desai": {
        "kn": "ಹನುಮಂತ್ ದೇಸಾಯಿ",
        "hi": "हनुमंत देसाई",
    },
    "Lakshmi Narayana": {
        "kn": "ಲಕ್ಷ್ಮೀ ನಾರಾಯಣ",
        "hi": "लक्ष्मी नारायण",
    },
    "Praveen Shetty": {
        "kn": "ಪ್ರವೀಣ್ ಶೆಟ್ಟಿ",
        "hi": "प्रवीण शेट्टी",
    },
    "Thimme Gowda": {
        "kn": "ತಿಮ್ಮೇಗೌಡ",
        "hi": "तिम्मे गौड़ा",
    },
    "Pramod Alva": {
        "kn": "ಪ್ರಮೋದ್ ಆಳ್ವ",
        "hi": "प्रमोद आल्वा",
    },
}

_SEEDED_LISTINGS_I18N: Dict[str, Dict[str, Dict[str, str]]] = {
    "Pure Naati Koli (Desi Country Chicken) Breeding Flock": {
        "kn": {
            "title": "ಶುದ್ಧ ನಾಟಿ ಕೋಳಿ (ದೇಸಿ ಕೋಳಿ) ಸಂತಾನೋತ್ಪತ್ತಿ ಹಿಂಡು",
            "description": "ರಾಣಿಖೇತ್ ಲಸಿಕೆ ಹಾಕಿದ ಮುಕ್ತ-ಮೇವಿನ ದೇಸಿ ಹೆಣ್ಣು ಕೋಳಿಗಳು ಮತ್ತು 2 ಹುಂಜಗಳು; ಹಿತ್ತಲು ಮೊಟ್ಟೆ ಮತ್ತು ಮಾಂಸದ ಆದಾಯಕ್ಕೆ ಉತ್ತಮ.",
        },
        "hi": {
            "title": "शुद्ध नाटी कोली (देसी मुर्गी) प्रजनन झुंड",
            "description": "रानीखेत टीकाकृत खुले में चरने वाली देसी मुर्गियां और 2 मुर्गे; घर के पिछवाड़े अंडे और मांस से आय के लिए उत्तम।",
        },
    },
    "Giriraja & Swarnadhara Dual-Purpose Poultry Chicks": {
        "kn": {
            "title": "ಗಿರಿರಾಜ ಮತ್ತು ಸ್ವರ್ಣಧಾರ ದ್ವಿ-ಉದ್ದೇಶದ ಕೋಳಿ ಮರಿಗಳು",
            "description": "ವಿಶ್ವವಿದ್ಯಾಲಯದಿಂದ ಪ್ರಮಾಣೀಕೃತ ಹ್ಯಾಚರಿಯಿಂದ ಪಡೆದ 1 ತಿಂಗಳ ಗಿರಿರಾಜ ಕೋಳಿ ಮರಿಗಳು; ರೋಗ ನಿರೋಧಕ ಮತ್ತು ವೇಗವಾಗಿ ಬೆಳೆಯುವವು.",
        },
        "hi": {
            "title": "गिरिराज और स्वर्णधारा दोहरे उद्देश्य वाले मुर्गी के चूजे",
            "description": "विश्वविद्यालय-प्रमाणित हैचरी स्टॉक के 1 महीने के पाले हुए गिरिराज चूजे; मजबूत और तेजी से बढ़ने वाले।",
        },
    },
    "Khaki Campbell Layer Ducks (High Egg-Laying Batch)": {
        "kn": {
            "title": "ಖಾಕಿ ಕ್ಯಾಂಪ್‌ಬೆಲ್ ಮೊಟ್ಟೆ ಇಡುವ ಬಾತುಕೋಳಿಗಳು (ಹೆಚ್ಚು ಮೊಟ್ಟೆ ನೀಡುವ ಬ್ಯಾಚ್)",
            "description": "ಕರಾವಳಿ ಭತ್ತದ ಗದ್ದೆಗಳು ಮತ್ತು ಕೃಷಿ ಹೊಂಡಗಳಿಗೆ ಸೂಕ್ತ; ಕೀಟಗಳನ್ನು ತಿನ್ನುವ ಹಾಗೂ ವರ್ಷಕ್ಕೆ 280 ಮೊಟ್ಟೆಗಳವರೆಗೆ ಇಡುವ ಬಾತುಕೋಳಿಗಳು.",
        },
        "hi": {
            "title": "खाकी कैम्पबेल अंडा देने वाली बत्तखें (अधिक अंडा उत्पादन बैच)",
            "description": "तटीय धान के खेतों और खेत तालाबों के लिए आदर्श; कीड़े चरने वाली और साल में 280 अंडों तक देने वाली बत्तखें।",
        },
    },
    "Osmanabadi Goat Breeding Pair (1 Buck + 2 Pregnant Does)": {
        "kn": {
            "title": "ಉಸ್ಮಾನಾಬಾದಿ ಮೇಕೆ ಸಂತಾನೋತ್ಪತ್ತಿ ಜೋಡಿ (1 ಹೋತ + 2 ಗರ್ಭಿಣಿ ಆಡುಗಳು)",
            "description": "ಕೊಟ್ಟಿಗೆಯಲ್ಲಿ ಸಾಕಣೆ ಮತ್ತು ಅರೆ-ತೀವ್ರ ಒಣಭೂಮಿ ಮೇಕೆ ಸಾಕಣೆಗೆ ಸೂಕ್ತವಾದ ಅವಳಿ ಮರಿ ಹಾಕುವ ಉಸ್ಮಾನಾಬಾದಿ ಆಡುಗಳು.",
        },
        "hi": {
            "title": "उस्मानाबादी बकरी प्रजनन समूह (1 बकरा + 2 गाभिन बकरियां)",
            "description": "जुड़वा बच्चे देने वाली उस्मानाबादी बकरियां, स्टॉल-फेड और अर्ध-गहन शुष्क भूमि बकरी पालन के लिए उपयुक्त।",
        },
    },
    "Pure Bannur (Mandya) Sheep Pair — Premium Meat Lineage": {
        "kn": {
            "title": "ಶುದ್ಧ ಬನ್ನೂರು (ಮಂಡ್ಯ) ಕುರಿ ಜೋಡಿ — ಉತ್ತಮ ಮಾಂಸ ತಳಿ",
            "description": "ಉತ್ತಮ ಮಾಂಸ ಇಳುವರಿ ಹೊಂದಿರುವ ಕುಳ್ಳಗಿನ ದೃಢಕಾಯ ಬನ್ನೂರು ಟಗರು ಮತ್ತು ಹೆಣ್ಣು ಕುರಿ; ಪಿಪಿಆರ್ ಮತ್ತು ಇಟಿ ಲಸಿಕೆ ಹಾಕಲಾಗಿದೆ.",
        },
        "hi": {
            "title": "शुद्ध बन्नूर (मंड्या) भेड़ जोड़ी — उत्तम मांस नस्ल",
            "description": "उच्च मांस प्रतिशत वाला छोटे पैरों का गठीला बन्नूर मेढ़ा और भेड़; पीपीआर और ईटी टीकाकृत।",
        },
    },
    "Mudhol Hound Puppies (Traditional North Karnataka Lineage)": {
        "kn": {
            "title": "ಮುಧೋಳ ನಾಯಿ ಮರಿಗಳು (ಸಾಂಪ್ರದಾಯಿಕ ಉತ್ತರ ಕರ್ನಾಟಕ ತಳಿ)",
            "description": "ಚುರುಕಾದ, ನಂಬಿಗಸ್ತ ತೋಟದ ಕಾವಲು ಮತ್ತು ಸಂಗಾತಿ ಮುಧೋಳ ನಾಯಿ ಮರಿಗಳು (ಗಂಡು ಮತ್ತು ಹೆಣ್ಣು); ಮೊದಲ ಜಂತುಹುಳು ನಿವಾರಣೆ ಮತ್ತು ಪಾರ್ವೋ ಲಸಿಕೆ ನೀಡಲಾಗಿದೆ.",
        },
        "hi": {
            "title": "मुधोल हाउंड पिल्ले (पारंपरिक उत्तर कर्नाटक नस्ल)",
            "description": "सतर्क, वफादार खेत रखवाला और साथी मुधोल हाउंड पिल्ले (नर और मादा); पहली डीवर्मिंग और पार्वो टीकाकरण हो चुका है।",
        },
    },
    "Indian Pariah (Desi Guard) Puppies — Healthy & Vaccinated": {
        "kn": {
            "title": "ಭಾರತೀಯ ದೇಸಿ ಕಾವಲು ನಾಯಿ ಮರಿಗಳು — ಆರೋಗ್ಯಕರ ಮತ್ತು ಲಸಿಕೆ ಹಾಕಿದವು",
            "description": "ದನದ ಕೊಟ್ಟಿಗೆ ಮತ್ತು ಗ್ರಾಮೀಣ ಪರಿಸರಕ್ಕೆ ಹೊಂದಿಕೊಂಡಿರುವ ಬುದ್ಧಿವಂತ, ಕಡಿಮೆ ನಿರ್ವಹಣೆಯ ದೇಸಿ ತೋಟದ ಕಾವಲು ನಾಯಿ ಮರಿಗಳು.",
        },
        "hi": {
            "title": "भारतीय देसी रक्षक पिल्ले — स्वस्थ एवं टीकाकृत",
            "description": "पशुशाला और ग्रामीण वातावरण के अनुकूल बुद्धिमान, बिना विशेष देखभाल वाले देसी खेत रक्षक पिल्ले।",
        },
    },
    "New Zealand White & Grey Giant Farm Rabbits": {
        "kn": {
            "title": "ನ್ಯೂಜಿಲೆಂಡ್ ವೈಟ್ ಮತ್ತು ಗ್ರೇ ಜೈಂಟ್ ಫಾರ್ಮ್ ಮೊಲಗಳು",
            "description": "ಲೂಸರ್ನ್ ಹುಲ್ಲು, ಕ್ಯಾರೆಟ್ ಎಲೆ ಮತ್ತು ಶುದ್ಧ ಪೆಲೆಟ್ ಆಹಾರದಲ್ಲಿ ಬೆಳೆಸಿದ 2 ಸಂತಾನೋತ್ಪತ್ತಿ ಜೋಡಿಗಳು; ಶಾಂತ ಸ್ವಭಾವ ಮತ್ತು ಸಾಕಲು ಸುಲಭ.",
        },
        "hi": {
            "title": "न्यूजीलैंड व्हाइट और ग्रे जायंट फार्म खरगोश",
            "description": "लूसर्न, गाजर के पत्तों और स्वच्छ पैलेट चारे पर पाले गए 2 प्रजनन जोड़े; शांत स्वभाव और पालने में आसान।",
        },
    },
    "Trained Hallikar Ploughing Bullock Pair (matched pair)": {
        "kn": {
            "title": "ತರಬೇತಿ ಪಡೆದ ಹಳ್ಳಿಕಾರ್ ಉಳುಮೆ ಎತ್ತುಗಳ ಜೋಡಿ (ಸರಿಹೊಂದುವ ಜೋಡಿ)",
            "description": "ಉಳುಮೆ, ಎತ್ತಿನ ಗಾಡಿ ಎಳೆಯಲು ಮತ್ತು ಅಂತರ-ಬೇಸಾಯಕ್ಕೆ ಸೂಕ್ತವಾದ ಉತ್ತಮ ತರಬೇತಿ ಪಡೆದ ಹಳ್ಳಿಕಾರ್ ಎತ್ತುಗಳ ಜೋಡಿ.",
        },
        "hi": {
            "title": "प्रशिक्षित हल्लीकर जुताई बैलों की जोड़ी (सुमेलित जोड़ी)",
            "description": "जुताई, गाड़ी खींचने और अंतर-फसल निराई के लिए उपयुक्त प्रशिक्षित हल्लीकर बैलों की सुमेलित जोड़ी।",
        },
    },
    "Farm Guard Geese & Domestic Watch Pair (White Embden)": {
        "kn": {
            "title": "ತೋಟದ ಕಾವಲು ಹೆಬ್ಬಾತುಗಳು ಮತ್ತು ಸಾಕು ಕಾವಲು ಜೋಡಿ (ವೈಟ್ ಎಂಬ್ಡೆನ್)",
            "description": "ತೋಟದ ಕಳೆಗಳನ್ನು ಸ್ವಾಭಾವಿಕವಾಗಿ ನಿಯಂತ್ರಿಸುವ ಮತ್ತು ಹಾವುಗಳು ಹಾಗೂ ಅಪರಿಚಿತರನ್ನು ದೂರವಿಡುವ ಎಚ್ಚರಿಕೆಯ ಕೂಗು ನೀಡುವ ತೋಟದ ಕಾವಲು ಹೆಬ್ಬಾತುಗಳು.",
        },
        "hi": {
            "title": "खेत रक्षक हंस और घरेलू रखवाली जोड़ी (व्हाइट एम्बडेन)",
            "description": "बगीचे के खरपतवार को प्राकृतिक रूप से साफ करने वाले और सांपों व अनजान घुसपैठियों को भगाने वाले मुखर खेत रक्षक हंस।",
        },
    },
}

_SEEDED_DESCRIPTIONS_I18N: Dict[str, Dict[str, str]] = {
    desc_key: {
        loc: entry[loc]["description"]
        for loc in SUPPORTED_LOCALES
    }
    for desc_key, entry in (
        (
            "Free-range desi hens and 2 roosters vaccinated against Ranikhet; great for backyard egg & meat income.",
            _SEEDED_LISTINGS_I18N["Pure Naati Koli (Desi Country Chicken) Breeding Flock"],
        ),
        (
            "Brooded 1-month-old Giriraja chicks from university-certified hatchery stock; hardy and fast growing.",
            _SEEDED_LISTINGS_I18N["Giriraja & Swarnadhara Dual-Purpose Poultry Chicks"],
        ),
        (
            "Ideal for coastal paddy fields and farm ponds; pest-foraging ducks laying up to 280 eggs/year.",
            _SEEDED_LISTINGS_I18N["Khaki Campbell Layer Ducks (High Egg-Laying Batch)"],
        ),
        (
            "Twin-bearing Osmanabadi goats suited for stall-fed and semi-intensive dryland goat farming.",
            _SEEDED_LISTINGS_I18N["Osmanabadi Goat Breeding Pair (1 Buck + 2 Pregnant Does)"],
        ),
        (
            "Short-legged compact Bannur ram and ewe with high dressing percentage; PPR & ET vaccinated.",
            _SEEDED_LISTINGS_I18N["Pure Bannur (Mandya) Sheep Pair — Premium Meat Lineage"],
        ),
        (
            "Alert, loyal farm guard & companion Mudhol Hound puppies (male & female); first deworming and Parvo shot done.",
            _SEEDED_LISTINGS_I18N["Mudhol Hound Puppies (Traditional North Karnataka Lineage)"],
        ),
        (
            "Intelligent, zero-maintenance native farm guard puppies accustomed to cattle sheds and rural outdoors.",
            _SEEDED_LISTINGS_I18N["Indian Pariah (Desi Guard) Puppies — Healthy & Vaccinated"],
        ),
        (
            "2 breeding pairs raised on lucerne, carrot tops, and clean pellet feed; calm and easy to house.",
            _SEEDED_LISTINGS_I18N["New Zealand White & Grey Giant Farm Rabbits"],
        ),
        (
            "Well-matched pair of trained Hallikar draft bullocks for ploughing, carting, and inter-row cultivation.",
            _SEEDED_LISTINGS_I18N["Trained Hallikar Ploughing Bullock Pair (matched pair)"],
        ),
        (
            "Natural orchard weeders and vocal farm-perimeter guards that deter snakes and stray intruders.",
            _SEEDED_LISTINGS_I18N["Farm Guard Geese & Domestic Watch Pair (White Embden)"],
        ),
    )
}


def _extract_canonical_fields(listing: Any) -> Dict[str, Any]:
    if isinstance(listing, dict):
        return {field: listing.get(field) for field in _CANONICAL_FIELDS}
    return {field: getattr(listing, field, None) for field in _CANONICAL_FIELDS}


def localize_livestock_pet_listing(listing: Any, language: str = "en") -> Dict[str, Any]:
    """
    Serialize and localize a LivestockPetListing ORM object or dict into `kn` or `hi`
    while keeping all canonical fields unchanged. Returns `None` for all `localized_*`
    fields when `language` is English (`en`) or unmapped.
    """
    out = _extract_canonical_fields(listing)
    short = _short_lang(language)

    if short not in SUPPORTED_LOCALES:
        for loc_field in _LOCALIZED_FIELDS:
            out[loc_field] = None
        return out

    title = out.get("title")
    title_key = title.strip() if isinstance(title, str) else ""
    seeded_entry = _SEEDED_LISTINGS_I18N.get(title_key, {}).get(short, {})

    breed = out.get("breed_or_type")
    breed_key = breed.strip().lower() if isinstance(breed, str) else ""
    localized_breed = _BREED_OR_TYPE_I18N.get(breed_key, {}).get(short)

    owner_name = out.get("owner_name")
    owner_key = owner_name.strip() if isinstance(owner_name, str) else ""
    localized_owner = _OWNER_NAMES_I18N.get(owner_key, {}).get(short)

    description = out.get("description")
    desc_key = description.strip() if isinstance(description, str) else ""
    localized_description = seeded_entry.get("description") or _SEEDED_DESCRIPTIONS_I18N.get(
        desc_key, {}
    ).get(short)

    out["localized_title"] = seeded_entry.get("title")
    out["localized_breed_or_type"] = localized_breed
    out["localized_age"] = localize_age(out.get("age"), language)
    out["localized_location"] = localize_location(out.get("location"), language)
    out["localized_owner_name"] = localized_owner
    out["localized_description"] = localized_description
    return out
