"""
Kannada (kn) and Hindi (hi) localization helpers for all seeded Dairy module content.

All functions are pure and side-effect free: they return new dicts (or strings for
location labels) without mutating input dicts or ORM objects. Canonical filter/badge
fields (`milk_type`, `breed`, `animal_type`, `doctor_type`, `phone`, `breed_name`,
`symptom_key`, `dam_breed`) are preserved intact in English so UI filters and API
contracts never break.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple


SUPPORTED_LOCALES = ("kn", "hi")


def _short_lang(lang: Optional[str]) -> str:
    """Normalize language codes such as 'kn-IN' -> 'kn', 'hi-IN' -> 'hi', 'en-IN' -> 'en'."""
    if not lang or not isinstance(lang, str):
        return "en"
    clean = lang.strip().lower().replace("_", "-")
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
# LOCATION LABELS (KARNATAKA CITIES, DISTRICTS & COMMON LOCATION TOKENS)
# ============================================================================

_LOCATION_LABELS: Dict[str, Dict[str, str]] = {
    "Bengaluru Rural": {"kn": "ಬೆಂಗಳೂರು ಗ್ರಾಮಾಂತರ", "hi": "बेंगलुरु ग्रामीण"},
    "Bengaluru Urban": {"kn": "ಬೆಂಗಳೂರು ನಗರ", "hi": "बेंगलुरु शहरी"},
    "Uttara Kannada": {"kn": "ಉತ್ತರ ಕನ್ನಡ", "hi": "उत्तर कन्नड़"},
    "Dakshina Kannada": {"kn": "ದಕ್ಷಿಣ ಕನ್ನಡ", "hi": "दक्षिण कन्नड़"},
    "Dharwad Rural": {"kn": "ಧಾರವಾಡ ಗ್ರಾಮಾಂತರ", "hi": "धारवाड़ ग्रामीण"},
    "Bagalkote Town": {"kn": "ಬಾಗಲಕೋಟೆ ಪಟ್ಟಣ", "hi": "बागलकोट नगर"},
    "Chikkaballapura": {"kn": "ಚಿಕ್ಕಬಳ್ಳಾಪುರ", "hi": "चिक्कबल्लापुर"},
    "Chikkaballapur": {"kn": "ಚಿಕ್ಕಬಳ್ಳಾಪುರ", "hi": "चिक्कबल्लापुर"},
    "Channarayapatna": {"kn": "ಚನ್ನರಾಯಪಟ್ಟಣ", "hi": "चन्नरायपट्टणा"},
    "Chikkamagaluru": {"kn": "ಚಿಕ್ಕಮಗಳೂರು", "hi": "चिक्कमगलूरु"},
    "Chamarajanagar": {"kn": "ಚಾಮರಾಜನಗರ", "hi": "चामराजनगर"},
    "Devanahalli": {"kn": "ದೇವನಹಳ್ಳಿ", "hi": "देवनहल्ली"},
    "Chitradurga": {"kn": "ಚಿತ್ರದುರ್ಗ", "hi": "चित्रदुर्ग"},
    "Shivamogga": {"kn": "ಶಿವಮೊಗ್ಗ", "hi": "शिवमोग्गा"},
    "Ramanagara": {"kn": "ರಾಮನಗರ", "hi": "रामनगर"},
    "Vijayapura": {"kn": "ವಿಜಯಪುರ", "hi": "विजयपुरा"},
    "Kalaburagi": {"kn": "ಕಲಬುರಗಿ", "hi": "कलबुरगी"},
    "Bailhongal": {"kn": "ಬೈಲಹೊಂಗಲ", "hi": "बैलहोंगल"},
    "Davanagere": {"kn": "ದಾವಣಗೆರೆ", "hi": "दवणगेरे"},
    "Nanjangud": {"kn": "ನಂಜನಗೂಡು", "hi": "नंजनगुड"},
    "Bengaluru": {"kn": "ಬೆಂಗಳೂರು", "hi": "बेंगलुरु"},
    "Karnataka": {"kn": "ಕರ್ನಾಟಕ", "hi": "कर्नाटक"},
    "Mangaluru": {"kn": "ಮಂಗಳೂರು", "hi": "मंगलुरु"},
    "Bagalkote": {"kn": "ಬಾಗಲಕೋಟೆ", "hi": "बागलकोट"},
    "Mulbagal": {"kn": "ಮುಳಬಾಗಿಲು", "hi": "मुलबागल"},
    "Tumakuru": {"kn": "ತುಮಕೂರು", "hi": "तुमकुरु"},
    "Belagavi": {"kn": "ಬೆಳಗಾವಿ", "hi": "बेलगावी"},
    "Hubballi": {"kn": "ಹುಬ್ಬಳ್ಳಿ", "hi": "हुबली"},
    "Dharwad": {"kn": "ಧಾರವಾಡ", "hi": "धारवाड़"},
    "Raichur": {"kn": "ರಾಯಚೂರು", "hi": "रायचूर"},
    "Ballari": {"kn": "ಬಳ್ಳಾರಿ", "hi": "बल्लारी"},
    "Bellary": {"kn": "ಬಳ್ಳಾರಿ", "hi": "बल्लारी"},
    "Hassan": {"kn": "ಹಾಸನ", "hi": "हासन"},
    "Mandya": {"kn": "ಮಂಡ್ಯ", "hi": "मंड्या"},
    "Mysuru": {"kn": "ಮೈಸೂರು", "hi": "मैसूरु"},
    "Maddur": {"kn": "ಮದ್ದೂರು", "hi": "मद्दूर"},
    "Hunsur": {"kn": "ಹುಣಸೂರು", "hi": "हुणसूर"},
    "Tiptur": {"kn": "ತಿಪಟೂರು", "hi": "तिपटूर"},
    "Kodagu": {"kn": "ಕೊಡಗು", "hi": "कोडगु"},
    "Haveri": {"kn": "ಹಾವೇರಿ", "hi": "हावेरी"},
    "Koppal": {"kn": "ಕೊಪ್ಪಳ", "hi": "कोप्पल"},
    "Yadgir": {"kn": "ಯಾದಗಿರಿ", "hi": "यादगिरि"},
    "Sirsi": {"kn": "ಸಿರಸಿ", "hi": "सिरसी"},
    "Gubbi": {"kn": "ಗುಬ್ಬಿ", "hi": "गुब्बी"},
    "Kolar": {"kn": "ಕೋಲಾರ", "hi": "कोलार"},
    "Gokak": {"kn": "ಗೋಕಾಕ್", "hi": "गोकक"},
    "Udupi": {"kn": "ಉಡುಪಿ", "hi": "उडुपी"},
    "Gadag": {"kn": "ಗದಗ", "hi": "गदग"},
    "Bidar": {"kn": "ಬೀದರ್", "hi": "बीदर"},
    "Road": {"kn": "ರಸ್ತೆ", "hi": "रोड"},
}

# Match longer multi-word names before shorter substrings.
_LOCATION_KEYS_SORTED: List[str] = sorted(_LOCATION_LABELS.keys(), key=len, reverse=True)
_LOCATION_PATTERN = re.compile(
    r"(?<![A-Za-z])(" + "|".join(re.escape(k) for k in _LOCATION_KEYS_SORTED) + r")(?![A-Za-z])"
)


def localize_location_label(text: str, lang: str) -> str:
    """Localize Karnataka cities/districts in standalone or comma/dash-separated strings."""
    short = _short_lang(lang)
    if not text or short not in SUPPORTED_LOCALES:
        return text

    def _replace(match: re.Match[str]) -> str:
        token = match.group(1)
        entry = _LOCATION_LABELS.get(token)
        if not entry:
            return token
        return entry.get(short, token)

    return _LOCATION_PATTERN.sub(_replace, text)


# ============================================================================
# MILK PROCUREMENT RATES
# ============================================================================

_STATE_NAMES_I18N: Dict[str, Dict[str, str]] = {
    "Karnataka": {"kn": "ಕರ್ನಾಟಕ", "hi": "कर्नाटक"},
    "Madhya Pradesh": {"kn": "ಮಧ್ಯಪ್ರದೇಶ", "hi": "मध्य प्रदेश"},
    "Telangana": {"kn": "ತೆಲಂಗಾಣ", "hi": "तेलंगाना"},
    "Andhra Pradesh": {"kn": "ಆಂಧ್ರಪ್ರದೇಶ", "hi": "आंध्र प्रदेश"},
    "Maharashtra": {"kn": "ಮಹಾರಾಷ್ಟ್ರ", "hi": "महाराष्ट्र"},
    "Gujarat": {"kn": "ಗುಜರಾತ್", "hi": "गुजरात"},
    "Punjab": {"kn": "ಪಂಜಾಬ್", "hi": "पंजाब"},
    "Haryana": {"kn": "ಹರಿಯಾಣ", "hi": "हरियाणा"},
    "Rajasthan": {"kn": "ರಾಜಸ್ಥಾನ", "hi": "राजस्थान"},
    "Tamil Nadu": {"kn": "ತಮಿಳುನಾಡು", "hi": "तमिलनाडु"},
    "Kerala": {"kn": "ಕೇರಳ", "hi": "केरल"},
    "Uttar Pradesh": {"kn": "ಉತ್ತರ ಪ್ರದೇಶ", "hi": "उत्तर प्रदेश"},
    "Bihar": {"kn": "ಬಿಹಾರ", "hi": "बिहार"},
    "West Bengal": {"kn": "ಪಶ್ಚಿಮ ಬಂಗಾಳ", "hi": "पश्चिम बंगाल"},
    "Odisha": {"kn": "ಒಡಿಶಾ", "hi": "ओडिशा"},
}

_MILK_TYPE_I18N: Dict[str, Dict[str, str]] = {
    "Cow": {"kn": "ಹಸು", "hi": "गाय"},
    "Buffalo": {"kn": "ಎಮ್ಮೆ", "hi": "भैंस"},
}

_DAIRY_NAME_I18N: Dict[str, Dict[str, str]] = {
    "KMF Nandini (BAMUL/KMF)": {
        "kn": "ಕೆಎಂಎಫ್ ನಂದಿನಿ (BAMUL/KMF)",
        "hi": "केएमएफ नंदिनी (BAMUL/KMF)",
    },
    "KMF Nandini (Karnataka Milk Federation)": {
        "kn": "ಕೆಎಂಎಫ್ ನಂದಿನಿ (ಕರ್ನಾಟಕ ಹಾಲು ಮಹಾಮಂಡಳ)",
        "hi": "केएमएफ नंदिनी (कर्नाटक मिल्क फेडरेशन)",
    },
    "Dodla Dairy": {
        "kn": "ದೊಡ್ಲ ಡೇರಿ (Dodla Dairy)",
        "hi": "डोडला डेयरी (Dodla Dairy)",
    },
    "Heritage Foods": {
        "kn": "ಹೆರಿಟೇಜ್ ಫುಡ್ಸ್ (Heritage Foods)",
        "hi": "हेरिटेज फूड्स (Heritage Foods)",
    },
    "Amul (Karnataka Procurement)": {
        "kn": "ಅಮುಲ್ (ಕರ್ನಾಟಕ ಹಾಲು ಸಂಗ್ರಹಣೆ)",
        "hi": "अमूल (कर्नाटक दुग्ध संग्रहण)",
    },
    "Amul (GCMMF)": {
        "kn": "ಅಮುಲ್ (GCMMF)",
        "hi": "अमूल (GCMMF)",
    },
    "Tirumala Dairy (Lactalis)": {
        "kn": "ತಿರುಮಲ ಡೇರಿ (ಲ್ಯಾಕ್ಟಾಲಿಸ್)",
        "hi": "तिरुमला डेयरी (लैक्टालिस)",
    },
}

_SLAB_NAME_I18N: Dict[str, Dict[str, str]] = {
    "Standard Cow Slab (3.5% Fat / 8.5% SNF)": {
        "kn": "ಪ್ರಮಾಣಿತ ಹಸುವಿನ ಹಾಲು ದರ ಶ್ರೇಣಿ (3.5% ಫ್ಯಾಟ್ / 8.5% SNF)",
        "hi": "मानक गाय दूध स्लैब (3.5% फैट / 8.5% SNF)",
    },
    "High-Fat Cow Slab (4.5% Fat / 8.8% SNF)": {
        "kn": "ಅಧಿಕ ಕೊಬ್ಬಿನ ಹಸುವಿನ ಹಾಲು ದರ ಶ್ರೇಣಿ (4.5% ಫ್ಯಾಟ್ / 8.8% SNF)",
        "hi": "उच्च फैट गाय दूध स्लैब (4.5% फैट / 8.8% SNF)",
    },
    "Standard Buffalo Slab (6.0% Fat / 9.0% SNF)": {
        "kn": "ಪ್ರಮಾಣಿತ ಎಮ್ಮೆ ಹಾಲು ದರ ಶ್ರೇಣಿ (6.0% ಫ್ಯಾಟ್ / 9.0% SNF)",
        "hi": "मानक भैंस दूध स्लैब (6.0% फैट / 9.0% SNF)",
    },
    "High-Fat Murrah Slab (7.5% Fat / 9.2% SNF)": {
        "kn": "ಅಧಿಕ ಕೊಬ್ಬಿನ ಮುರ್ರಾ ಎಮ್ಮೆ ಹಾಲು ದರ ಶ್ರೇಣಿ (7.5% ಫ್ಯಾಟ್ / 9.2% SNF)",
        "hi": "उच्च फैट मुर्रा भैंस स्लैब (7.5% फैट / 9.2% SNF)",
    },
}

_RATE_NOTES_EXACT_I18N: Dict[str, Dict[str, str]] = {
    # Karnataka router profile notes
    "Karnataka Milk Federation standard rate + ₹5/L Ksheera Dhare direct subsidy": {
        "kn": "ಕರ್ನಾಟಕ ಹಾಲು ಮಹಾಮಂಡಳದ ಪ್ರಮಾಣಿತ ದರ + ಪ್ರತಿ ಲೀಟರ್‌ಗೆ ₹5 ಕ್ಷೀರಧಾರೆ ನೇರ ಸಹಾಯಧನ",
        "hi": "कर्नाटक मिल्क फेडरेशन मानक दर + ₹5/लीटर क्षीर धारा सीधी सब्सिडी",
    },
    "High-fat Murrah & Surti buffalo milk rate + ₹5/L subsidy": {
        "kn": "ಅಧಿಕ ಕೊಬ್ಬಿನ ಮುರ್ರಾ ಮತ್ತು ಸುರ್ತಿ ಎಮ್ಮೆ ಹಾಲಿನ ದರ + ಪ್ರತಿ ಲೀಟರ್‌ಗೆ ₹5 ಸಹಾಯಧನ",
        "hi": "उच्च फैट मुर्रा एवं सुरती भैंस दूध दर + ₹5/लीटर सब्सिडी",
    },
    "Private dairy procurement (Kolar, Chikkaballapura, Tumakuru)": {
        "kn": "ಖಾಸಗಿ ಡೇರಿ ಹಾಲು ಸಂಗ್ರಹಣೆ (ಕೋಲಾರ, ಚಿಕ್ಕಬಳ್ಳಾಪುರ, ತುಮಕೂರು)",
        "hi": "निजी डेयरी दुग्ध संग्रहण (कोलार, चिक्कबल्लापुर, तुमकुरु)",
    },
    "Commercial dairy collection center": {
        "kn": "ವಾಣಿಜ್ಯ ಡೇರಿ ಹಾಲು ಸಂಗ್ರಹಣಾ ಕೇಂದ್ರ",
        "hi": "व्यावसायिक डेयरी दुग्ध संग्रहण केंद्र",
    },
    "North Karnataka / Belagavi border collection": {
        "kn": "ಉತ್ತರ ಕರ್ನಾಟಕ / ಬೆಳಗಾವಿ ಗಡಿ ಭಾಗದ ಹಾಲು ಸಂಗ್ರಹಣೆ",
        "hi": "उत्तर कर्नाटक / बेलगावी सीमा दुग्ध संग्रहण",
    },
    # Seeded DB rate notes (fallback)
    "Base rate ₹42.00/L + Karnataka Govt ₹5.00/L Ksheera Dhare subsidy = ₹47.00/L effective payout. Direct DBT to farmer FID.": {
        "kn": "ಮೂಲ ದರ ₹42.00/ಲೀ + ಕರ್ನಾಟಕ ಸರ್ಕಾರದ ₹5.00/ಲೀ ಕ್ಷೀರಧಾರೆ ಸಹಾಯಧನ = ₹47.00/ಲೀ ನಿವ್ವಳ ಪಾವತಿ. ರೈತರ FID ಖಾತೆಗೆ ನೇರ DBT.",
        "hi": "आधार दर ₹42.00/ली + कर्नाटक सरकार ₹5.00/ली क्षीर धारा सब्सिडी = ₹47.00/ली प्रभावी भुगतान। किसान FID में सीधा DBT।",
    },
    "Premium slab for high-fat Jersey, Gir, and indigenous cow milk (₹46.50 base + ₹5.00 Ksheera Dhare = ₹51.50/L).": {
        "kn": "ಅಧಿಕ ಕೊಬ್ಬಿನ ಜರ್ಸಿ, ಗೀರ್ ಮತ್ತು ದೇಸಿ ಹಸುವಿನ ಹಾಲಿಗೆ ಪ್ರೀಮಿಯಂ ಶ್ರೇಣಿ (₹46.50 ಮೂಲ + ₹5.00 ಕ್ಷೀರಧಾರೆ = ₹51.50/ಲೀ).",
        "hi": "उच्च फैट जर्सी, गिर और देसी गाय दूध के लिए प्रीमियम स्लैब (₹46.50 आधार + ₹5.00 क्षीर धारा = ₹51.50/ली)।",
    },
    "Base rate ₹50.00/L + ₹5.00 Ksheera Dhare = ₹55.00/L. Paid across all district milk unions.": {
        "kn": "ಮೂಲ ದರ ₹50.00/ಲೀ + ₹5.00 ಕ್ಷೀರಧಾರೆ = ₹55.00/ಲೀ. ಎಲ್ಲಾ ಜಿಲ್ಲಾ ಹಾಲು ಒಕ್ಕೂಟಗಳಲ್ಲಿ ಪಾವತಿ.",
        "hi": "आधार दर ₹50.00/ली + ₹5.00 क्षीर धारा = ₹55.00/ली। सभी जिला दुग्ध संघों में भुगतान।",
    },
    "Top incentive slab for Murrah & Jaffarabadi rich milk reaching up to ₹62.50/L net realization.": {
        "kn": "ಮುರ್ರಾ ಮತ್ತು ಜಾಫರಾಬಾದಿ ಸಮೃದ್ಧ ಹಾಲಿಗೆ ಗರಿಷ್ಠ ₹62.50/ಲೀ ವರೆಗಿನ ನಿವ್ವಳ ಪ್ರೋತ್ಸಾಹಕ ದರ ಶ್ರೇಣಿ.",
        "hi": "मुर्रा और जाफराबादी समृद्ध दूध के लिए ₹62.50/ली तक शुद्ध प्राप्ति वाला शीर्ष प्रोत्साहन स्लैब।",
    },
    "Direct private cooperative procurement centers in Belagavi, Mandya, and Kolar districts.": {
        "kn": "ಬೆಳಗಾವಿ, ಮಂಡ್ಯ ಮತ್ತು ಕೋಲಾರ ಜಿಲ್ಲೆಗಳಲ್ಲಿ ನೇರ ಖಾಸಗಿ ಸಹಕಾರಿ ಹಾಲು ಸಂಗ್ರಹಣಾ ಕೇಂದ್ರಗಳು.",
        "hi": "बेलगावी, मंड्या और कोलार जिलों में प्रत्यक्ष निजी सहकारी दुग्ध संग्रहण केंद्र।",
    },
    "Competitive pricing in border taluks with 10-day computerized payments.": {
        "kn": "ಗಡಿ ತಾಲೂಕುಗಳಲ್ಲಿ 10 ದಿನಕ್ಕೊಮ್ಮೆ ಗಣಕೀಕೃತ ಪಾವತಿಯೊಂದಿಗೆ ಸ್ಪರ್ಧಾತ್ಮಕ ದರ.",
        "hi": "सीमावर्ती तालुकों में 10-दिवसीय कंप्यूटरीकृत भुगतान के साथ प्रतिस्पर्धी मूल्य।",
    },
    "Active procurement in Chikkaballapur, Kolar, and Tumakuru border blocks with weekly settlements.": {
        "kn": "ಚಿಕ್ಕಬಳ್ಳಾಪುರ, ಕೋಲಾರ ಮತ್ತು ತುಮಕೂರು ಗಡಿ ಭಾಗಗಳಲ್ಲಿ ವಾರದ ಪಾವತಿಯೊಂದಿಗೆ ಸಕ್ರಿಯ ಹಾಲು ಸಂಗ್ರಹಣೆ.",
        "hi": "चिक्कबल्लापुर, कोलार और तुमकुरु सीमा खंडों में साप्ताहिक भुगतान के साथ सक्रिय संग्रहण।",
    },
    "Weekly bank settlements with automated fat testing printouts.": {
        "kn": "ಸ್ವಯಂಚಾಲಿತ ಫ್ಯಾಟ್ ಪರೀಕ್ಷಾ ರಸೀದಿಯೊಂದಿಗೆ ವಾರಕ್ಕೊಮ್ಮೆ ಬ್ಯಾಂಕ್ ಖಾತೆಗೆ ಪಾವತಿ.",
        "hi": "स्वचालित फैट जांच प्रिंटआउट के साथ साप्ताहिक बैंक भुगतान।",
    },
    "Fast digital payment via Chilling Centers in Eastern Karnataka.": {
        "kn": "ಪೂರ್ವ ಕರ್ನಾಟಕದ ಶೀತಲೀಕರಣ ಕೇಂದ್ರಗಳ ಮೂಲಕ ವೇಗದ ಡಿಜಿಟಲ್ ಪಾವತಿ.",
        "hi": "पूर्वी कर्नाटक में चिलिंग सेंटरों के माध्यम से त्वरित डिजिटल भुगतान।",
    },
    "Quality bonuses for low somatic cell count and high hygienic milk collection.": {
        "kn": "ಕಡಿಮೆ ಸೊಮ್ಯಾಟಿಕ್ ಕೋಶ ಸಂಖ್ಯೆ ಮತ್ತು ಸ್ವಚ್ಛ ಹಾಲು ಸಂಗ್ರಹಣೆಗೆ ಗುಣಮಟ್ಟದ ಬೋನಸ್.",
        "hi": "कम सोमैटिक सेल काउंट और स्वच्छ दूध संग्रहण के लिए गुणवत्ता बोनस।",
    },
    "Active collection centers across Southern Karnataka border blocks.": {
        "kn": "ದಕ್ಷಿಣ ಕರ್ನಾಟಕದ ಗಡಿ ಭಾಗಗಳಲ್ಲಿ ಸಕ್ರಿಯ ಹಾಲು ಸಂಗ್ರಹಣಾ ಕೇಂದ್ರಗಳು.",
        "hi": "दक्षिणी कर्नाटक सीमा खंडों में सक्रिय दुग्ध संग्रहण केंद्र।",
    },
    "French dairy group Lactalis quality standards with bi-monthly payouts.": {
        "kn": "ಫ್ರೆಂಚ್ ಡೇರಿ ಸಮೂಹ ಲ್ಯಾಕ್ಟಾಲಿಸ್ ಗುಣಮಟ್ಟದ ಮಾನದಂಡಗಳು ಹಾಗೂ ತಿಂಗಳಿಗೆ ಎರಡು ಬಾರಿ ಪಾವತಿ.",
        "hi": "फ्रेंच डेयरी समूह लैक्टालिस गुणवत्ता मानक और पाक्षिक भुगतान।",
    },
}

_NOTE_PATTERN_REPLACEMENTS: List[Tuple[str, Dict[str, str]]] = [
    ("cooperative benchmark", {"kn": "ಸಹಕಾರಿ ಪ್ರಮಾಣಿತ ದರ", "hi": "सहकारी मानक दर"}),
    ("milk procurement benchmark", {"kn": "ಹಾಲು ಸಂಗ್ರಹಣೆ ಪ್ರಮಾಣಿತ ದರ", "hi": "दुग्ध संग्रहण मानक"}),
    ("procurement benchmark", {"kn": "ಸಂಗ್ರಹಣೆ ಪ್ರಮಾಣಿತ ದರ", "hi": "संग्रहण मानक"}),
    ("chilling center rate", {"kn": "ಶೀತಲೀಕರಣ ಕೇಂದ್ರದ ದರ", "hi": "चिलिंग सेंटर दर"}),
    ("chilling center procurement", {"kn": "ಶೀತಲೀಕರಣ ಕೇಂದ್ರ ಸಂಗ್ರಹಣೆ", "hi": "चिलिंग सेंटर संग्रहण"}),
    ("chilling centers", {"kn": "ಶೀತಲೀಕರಣ ಕೇಂದ್ರಗಳು", "hi": "चिलिंग सेंटर"}),
    ("chilled milk collection center", {"kn": "ಶೀತಲೀಕೃತ ಹಾಲು ಸಂಗ್ರಹಣಾ ಕೇಂದ್ರ", "hi": "शीतलित दुग्ध संग्रहण केंद्र"}),
    ("direct farm-gate chilled procurement", {"kn": "ರೈತರ ಬಾಗಿಲಿನಿಂದ ನೇರ ಶೀತಲೀಕೃತ ಹಾಲು ಸಂಗ್ರಹಣೆ", "hi": "फार्म-गेट से सीधा शीतलित दुग्ध संग्रहण"}),
    ("village collection center", {"kn": "ಗ್ರಾಮೀಣ ಹಾಲು ಸಂಗ್ರಹಣಾ ಕೇಂದ್ರ", "hi": "ग्रामीण दुग्ध संग्रहण केंद्र"}),
    ("village society standard payout", {"kn": "ಗ್ರಾಮ ಹಾಲು ಉತ್ಪಾದಕರ ಸಂಘದ ಪ್ರಮಾಣಿತ ಪಾವತಿ", "hi": "ग्राम दुग्ध समिति मानक भुगतान"}),
    ("collection center", {"kn": "ಹಾಲು ಸಂಗ್ರಹಣಾ ಕೇಂದ್ರ", "hi": "दुग्ध संग्रहण केंद्र"}),
    ("private procurement", {"kn": "ಖಾಸಗಿ ಹಾಲು ಸಂಗ್ರಹಣೆ", "hi": "निजी दुग्ध संग्रहण"}),
    ("private collection", {"kn": "ಖಾಸಗಿ ಸಂಗ್ರಹಣೆ", "hi": "निजी संग्रहण"}),
    ("private dairy", {"kn": "ಖಾಸಗಿ ಡೇರಿ", "hi": "निजी डेयरी"}),
    ("high-fat buffalo milk rate", {"kn": "ಅಧಿಕ ಕೊಬ್ಬಿನ ಎಮ್ಮೆ ಹಾಲಿನ ದರ", "hi": "उच्च फैट भैंस दूध दर"}),
    ("high-fat buffalo milk collection", {"kn": "ಅಧಿಕ ಕೊಬ್ಬಿನ ಎಮ್ಮೆ ಹಾಲು ಸಂಗ್ರಹಣೆ", "hi": "उच्च फैट भैंस दूध संग्रहण"}),
    ("high-fat buffalo rate", {"kn": "ಅಧಿಕ ಕೊಬ್ಬಿನ ಎಮ್ಮೆ ಹಾಲಿನ ದರ", "hi": "उच्च फैट भैंस दर"}),
    ("high-fat milk incentive", {"kn": "ಅಧಿಕ ಕೊಬ್ಬಿನ ಹಾಲಿಗೆ ಪ್ರೋತ್ಸಾಹಧನ", "hi": "उच्च फैट दूध प्रोत्साहन"}),
    ("cow milk direct subsidy", {"kn": "ಹಸುವಿನ ಹಾಲಿಗೆ ನೇರ ಸಹಾಯಧನ", "hi": "गाय के दूध पर सीधी सब्सिडी"}),
    ("direct subsidy", {"kn": "ನೇರ ಸಹಾಯಧನ", "hi": "सीधी सब्सिडी"}),
    ("state incentive", {"kn": "ರಾಜ್ಯ ಪ್ರೋತ್ಸಾಹಧನ", "hi": "राज्य प्रोत्साहन"}),
    ("state bonus", {"kn": "ರಾಜ್ಯ ಬೋನಸ್", "hi": "राज्य बोनस"}),
    ("directly to bank", {"kn": "ನೇರವಾಗಿ ಬ್ಯಾಂಕ್ ಖಾತೆಗೆ", "hi": "सीधे बैंक खाते में"}),
    ("cooperative society", {"kn": "ಸಹಕಾರಿ ಸಂಘ", "hi": "सहकारी समिति"}),
    ("cooperative union", {"kn": "ಸಹಕಾರಿ ಒಕ್ಕೂಟ", "hi": "सहकारी संघ"}),
    ("cooperative", {"kn": "ಸಹಕಾರಿ", "hi": "सहकारी"}),
    ("subsidy", {"kn": "ಸಹಾಯಧನ", "hi": "सब्सिडी"}),
    ("incentive", {"kn": "ಪ್ರೋತ್ಸಾಹಧನ", "hi": "प्रोत्साहन"}),
    ("bonus", {"kn": "ಬೋನಸ್", "hi": "बोनस"}),
    ("benchmark", {"kn": "ಪ್ರಮಾಣಿತ ದರ", "hi": "मानक"}),
]


def _localize_slab_name(slab_name: str, short: str) -> str:
    if slab_name in _SLAB_NAME_I18N:
        return _SLAB_NAME_I18N[slab_name].get(short, slab_name)
    if slab_name.endswith(" Standard"):
        state_part = slab_name[: -len(" Standard")].strip()
        loc_state = _STATE_NAMES_I18N.get(state_part, {}).get(short, state_part)
        suffix = "ಮಾನದಂಡ" if short == "kn" else "मानक"
        return f"{loc_state} {suffix}"
    return slab_name


def _localize_rate_notes(notes: str, short: str) -> str:
    if notes in _RATE_NOTES_EXACT_I18N:
        return _RATE_NOTES_EXACT_I18N[notes].get(short, notes)

    localized = localize_location_label(notes, short)
    for en_phrase, trans in _NOTE_PATTERN_REPLACEMENTS:
        pattern = re.compile(re.escape(en_phrase), re.IGNORECASE)
        if pattern.search(localized):
            localized = pattern.sub(trans[short], localized)
    return localized


def localize_procurement_rate(row: dict, lang: str) -> dict:
    """Localize procurement rate dict for kn/hi while preserving canonical milk_type."""
    short = _short_lang(lang)
    out = dict(row)
    if short not in SUPPORTED_LOCALES:
        return out

    dairy_name = out.get("dairy_name")
    if isinstance(dairy_name, str) and dairy_name in _DAIRY_NAME_I18N:
        out["dairy_name"] = _DAIRY_NAME_I18N[dairy_name].get(short, dairy_name)

    slab_name = out.get("slab_name")
    if isinstance(slab_name, str) and slab_name:
        out["slab_name"] = _localize_slab_name(slab_name, short)

    milk_type = out.get("milk_type")
    if isinstance(milk_type, str) and milk_type in _MILK_TYPE_I18N:
        out["milk_type_localized"] = _MILK_TYPE_I18N[milk_type][short]

    notes = out.get("notes")
    if isinstance(notes, str) and notes:
        out["notes"] = _localize_rate_notes(notes, short)

    return out


# ============================================================================
# CLIMATE BREEDS (ALL 7 SEEDED BREEDS)
# ============================================================================

_BREEDS_I18N: Dict[str, Dict[str, Dict[str, str]]] = {
    "Holstein Friesian (HF) Crossbred": {
        "kn": {
            "breed_localized": "ಎಚ್‌ಎಫ್ ಮಿಶ್ರತಳಿ ಹಸು (HF Cross)",
            "origin": "ಯುರೋಪಿಯನ್ ಮಿಶ್ರತಳಿ (HF × ದೇಸಿ)",
            "climate_zone": "ದಕ್ಷಿಣ ಪರಿವರ್ತನಾ ವಲಯ / ಮಲೆನಾಡು / ತಂಪಾದ ಒಣ ವಲಯಗಳು (12°C–32°C)",
            "heat_tolerance": "ಮಧ್ಯಮ",
            "drought_resistance": "ಕಡಿಮೆ",
            "disease_resistance": "ಮಧ್ಯಮ (ಉಣ್ಣಿ ನಿಯಂತ್ರಣ ಮತ್ತು ಸ್ವಚ್ಛ ಒಣ ಹಾಸಿಗೆ ಅಗತ್ಯ)",
            "feeding_requirement": "ಅಧಿಕ ಹಸಿರು ಮೇವು ಮತ್ತು ದಾಣಿ (35 ಕೆಜಿ ಹಸಿರು ಮೇವು + 5–7 ಕೆಜಿ ಪಶು ಆಹಾರ)",
            "description": "ಕರ್ನಾಟಕದಲ್ಲಿ ಅತಿ ಹೆಚ್ಚು ಹಾಲು ನೀಡುವ ಹಸು. ಬೆಂಗಳೂರು, ಹಾಸನ, ಶಿವಮೊಗ್ಗ ಮತ್ತು ಮೈಸೂರಿನಲ್ಲಿ ವಾಣಿಜ್ಯ ಹೈನುಗಾರಿಕೆಗೆ ಅತ್ಯುತ್ತಮ. ಬೇಸಿಗೆಯಲ್ಲಿ ತಂಪಾದ, ಗಾಳಿಯಾಡುವ ಕೊಟ್ಟಿಗೆ ಅಗತ್ಯ.",
        },
        "hi": {
            "breed_localized": "एचएफ संकर गाय (HF Cross)",
            "origin": "यूरोपीय संकर (HF × देसी)",
            "climate_zone": "दक्षिणी संक्रमण क्षेत्र / मलनाड / ठंडे शुष्क क्षेत्र (12°C–32°C)",
            "heat_tolerance": "मध्यम",
            "drought_resistance": "कम",
            "disease_resistance": "मध्यम (किलनी नियंत्रण और साफ सूखे बिछावन की आवश्यकता)",
            "feeding_requirement": "अधिक हरा चारा व दाना (35 किग्रा हरा चारा + 5–7 किग्रा पशु आहार)",
            "description": "कर्नाटक में सर्वाधिक दूध देने वाली गाय। बेंगलुरु, हासन, शिवमोग्गा और मैसूरु में व्यावसायिक डेयरी के लिए उत्तम। गर्मियों में ठंडे और हवादार शेड की आवश्यकता होती है।",
        },
    },
    "Jersey Crossbred": {
        "kn": {
            "breed_localized": "ಜರ್ಸಿ ಮಿಶ್ರತಳಿ ಹಸು (Jersey Cross)",
            "origin": "ಜರ್ಸಿ × ಭಾರತೀಯ ಜೀಬು (ದೇಸಿ)",
            "climate_zone": "ಕರ್ನಾಟಕದ ಎಲ್ಲಾ ಕೃಷಿ-ಹವಾಮಾನ ವಲಯಗಳು (ಕರಾವಳಿ, ಒಣ ಮತ್ತು ಮಲೆನಾಡು)",
            "heat_tolerance": "ಅಧಿಕ",
            "drought_resistance": "ಮಧ್ಯಮ",
            "disease_resistance": "ಅಧಿಕ (ಉಣ್ಣಿ ಜ್ವರದ ವಿರುದ್ಧ ಉತ್ತಮ ನಿರೋಧಕ ಶಕ್ತಿ)",
            "feeding_requirement": "ಮಧ್ಯಮ ಆಹಾರದ ಅಗತ್ಯವಿದ್ದು, ಆಹಾರದಿಂದ ಹಾಲು ಪರಿವರ್ತಿಸುವ ಸಾಮರ್ಥ್ಯ ಹೆಚ್ಚು",
            "description": "ಅಧಿಕ ಕೊಬ್ಬಿನಂಶ (4.2%–4.8%) ಇರುವ ಮಧ್ಯಮ ಗಾತ್ರದ ಆದರ್ಶ ಹಸು; ಡೇರಿ ಸಂಘಗಳಲ್ಲಿ ಉತ್ತಮ ದರ ದೊರೆಯುತ್ತದೆ. ಎಚ್‌ಎಫ್‌ಗಿಂತ ಗಟ್ಟಿಯಾಗಿದ್ದು ಪಶುವೈದ್ಯಕೀಯ ವೆಚ್ಚ ಕಡಿಮೆ.",
        },
        "hi": {
            "breed_localized": "जर्सी संकर गाय (Jersey Cross)",
            "origin": "जर्सी × भारतीय ज़ेबू (देसी)",
            "climate_zone": "कर्नाटक के सभी कृषि-जलवायु क्षेत्र (तटीय, शुष्क, मलनाड)",
            "heat_tolerance": "उच्च",
            "drought_resistance": "मध्यम",
            "disease_resistance": "उच्च (किलनी बुखार के प्रति अच्छी प्रतिरोधक क्षमता)",
            "feeding_requirement": "मध्यम चारा आवश्यकता के साथ उच्च चारा-से-दूध रूपांतरण अनुपात",
            "description": "उच्च दूध फैट (4.2%–4.8%) वाली आदर्श मध्यम आकार की गाय, जिससे सहकारी समितियों में बेहतर दाम मिलते हैं। एचएफ की तुलना में अधिक सहनशील और कम पशु चिकित्सा खर्च।",
        },
    },
    "Gir Cow": {
        "kn": {
            "breed_localized": "ಗೀರ್ ಹಸು (ಶುದ್ಧ ದೇಸಿ ಗೋವಂಶ)",
            "origin": "ಗುಜರಾತ್ / ಸ್ಥಳೀಯ ದೇಸಿ ಜೀಬು ತಳಿ",
            "climate_zone": "ಒಣ ಮತ್ತು ಅರೆ-ಒಣ ವಲಯಗಳು (ಮಧ್ಯ ಮತ್ತು ಉತ್ತರ ಕರ್ನಾಟಕ)",
            "heat_tolerance": "ಅತಿ ಹೆಚ್ಚು",
            "drought_resistance": "ಅತಿ ಹೆಚ್ಚು",
            "disease_resistance": "ಅಸಾಧಾರಣ (ಉಣ್ಣಿ ಮೂಲಕ ಹರಡುವ ಥೈಲೇರಿಯಾಸಿಸ್ ರೋಗಕ್ಕೆ ನೈಸರ್ಗಿಕ ನಿರೋಧಕ ಶಕ್ತಿ)",
            "feeding_requirement": "ಸ್ಥಳೀಯ ಒಣ ಮೇವು, ಕೃಷಿ ಉಪ-ಉತ್ಪನ್ನಗಳು ಮತ್ತು ಮೇಯುವಿಕೆಯಲ್ಲೇ ಚೆನ್ನಾಗಿ ಬೆಳೆಯುತ್ತದೆ",
            "description": "ಎತ್ತರದ ಡುಬ್ಬ ಮತ್ತು ಉದ್ದನೆಯ ಬಾಗಿದ ಕೊಂಬುಗಳನ್ನು ಹೊಂದಿರುವ ಪ್ರಸಿದ್ಧ A2 ಹಾಲಿನ ದೇಸಿ ತಳಿ. ಅಸಾಧಾರಣ ಉಷ್ಣ ಸಹಿಷ್ಣುತೆ ಮತ್ತು ರೋಗ ನಿರೋಧಕ ಶಕ್ತಿ. ನಗರ ಮಾರುಕಟ್ಟೆಗಳಲ್ಲಿ A2 ಹಾಲು ಮತ್ತು ತುಪ್ಪಕ್ಕೆ ಪ್ರೀಮಿಯಂ ಬೆಲೆ.",
        },
        "hi": {
            "breed_localized": "गिर गाय (शुद्ध देसी गोवंश)",
            "origin": "गुजरात / स्वदेशी देसी ज़ेबू",
            "climate_zone": "शुष्क एवं अर्ध-शुष्क क्षेत्र (मध्य और उत्तरी कर्नाटक)",
            "heat_tolerance": "अत्यधिक उच्च",
            "drought_resistance": "अत्यधिक उच्च",
            "disease_resistance": "असाधारण (किलनी जनित थाइलेरियोसिस के प्रति प्राकृतिक प्रतिरोधक क्षमता)",
            "feeding_requirement": "स्थानीय सूखे चारे, कृषि उप-उत्पादों और चराई पर आसानी से पलती है",
            "description": "उभरे हुए कूबड़ और लंबे मुड़े सींगों वाली प्रसिद्ध A2 दूध देने वाली देसी नस्ल। असाधारण गर्मी सहनशीलता और रोग प्रतिरोधक क्षमता। शहरी बाजारों में A2 दूध व घी के लिए प्रीमियम कीमत मिलती है।",
        },
    },
    "Hallikar": {
        "kn": {
            "breed_localized": "ಹಳ್ಳಿಕಾರ್ ಹಸು (ಕರ್ನಾಟಕದ ಹೆಮ್ಮೆಯ ತಳಿ)",
            "origin": "ದಕ್ಷಿಣ ಕರ್ನಾಟಕದ ಮೂಲ ತಳಿ (ಹಾಸನ, ತುಮಕೂರು, ಮಂಡ್ಯ)",
            "climate_zone": "ಕರ್ನಾಟಕದ ಎಲ್ಲಾ ಕೃಷಿ-ಹವಾಮಾನ ವಲಯಗಳು (ಅರೆ-ಒಣದಿಂದ ಗುಡ್ಡಗಾಡು ಪ್ರದೇಶ)",
            "heat_tolerance": "ಅತ್ಯುತ್ತಮ",
            "drought_resistance": "ಅತ್ಯುತ್ತಮ",
            "disease_resistance": "ಬಹುತೇಕ ಸ್ಥಳೀಯ ಉಷ್ಣವಲಯದ ರೋಗಗಳಿಗೆ ನೈಸರ್ಗಿಕ ನಿರೋಧಕ ಶಕ್ತಿ",
            "feeding_requirement": "ಕನಿಷ್ಠ ವೆಚ್ಚ; ಒಣ ರಾಗಿ ಹುಲ್ಲು ಮತ್ತು ಬಯಲು ಮೇಯುವಿಕೆಯಲ್ಲೇ ಬದುಕುತ್ತದೆ",
            "description": "5%ಕ್ಕಿಂತ ಅಧಿಕ ಕೊಬ್ಬಿನ ಹಾಲು ನೀಡುವ ಕರ್ನಾಟಕದ ಗಟ್ಟಿಮುಟ್ಟಾದ ದೇಸಿ ತಳಿ. ಶೂನ್ಯ ಬಜೆಟ್ ನೈಸರ್ಗಿಕ ಕೃಷಿ (ZBNF), ಜೀವಾಮೃತ ತಯಾರಿಕೆ ಮತ್ತು ಒಣಭೂಮಿ ಬೇಸಾಯಕ್ಕೆ ಅತ್ಯಂತ ಸೂಕ್ತ.",
        },
        "hi": {
            "breed_localized": "हल्लीकर गाय (कर्नाटक की गौरवशाली स्वदेशी नस्ल)",
            "origin": "दक्षिणी कर्नाटक की मूल नस्ल (हासन, तुमकुरु, मंड्या)",
            "climate_zone": "कर्नाटक के सभी कृषि-जलवायु क्षेत्र (अर्ध-शुष्क से पहाड़ी क्षेत्र)",
            "heat_tolerance": "उत्कृष्ट",
            "drought_resistance": "उत्कृष्ट",
            "disease_resistance": "अधिकांश स्थानीय उष्णकटिबंधीय रोगों के प्रति प्राकृतिक प्रतिरोधक क्षमता",
            "feeding_requirement": "न्यूनतम खर्च; सूखे रागी भूसे और प्राकृतिक चराई पर आसानी से पनपती है",
            "description": "कर्नाटक की मजबूत देसी नस्ल जिसके दूध में 5% से अधिक फैट होता है। शून्य-बजट प्राकृतिक खेती (ZBNF), जीवामृत निर्माण और शुष्क भूमि कृषि के लिए सर्वोत्तम।",
        },
    },
    "Malnad Gidda": {
        "kn": {
            "breed_localized": "ಮಲೆನಾಡು ಗಿಡ್ಡ (ಪಶ್ಚಿಮ ಘಟ್ಟಗಳ ಕುಬ್ಜ ತಳಿ)",
            "origin": "ಕರ್ನಾಟಕದ ಪಶ್ಚಿಮ ಘಟ್ಟ / ಮಲೆನಾಡು (ಶಿವಮೊಗ್ಗ, ಉತ್ತರ ಕನ್ನಡ, ಉಡುಪಿ, ಕೊಡಗು)",
            "climate_zone": "ಅಧಿಕ ಮಳೆಯ ಮಲೆನಾಡು ಮತ್ತು ಕರಾವಳಿ ಪ್ರದೇಶ (ತೇವಾಂಶ, ಗುಡ್ಡಗಾಡು, ಭಾರಿ ಮಳೆ)",
            "heat_tolerance": "ಅಧಿಕ",
            "drought_resistance": "ಅಧಿಕ",
            "disease_resistance": "ಅದ್ಭುತ (ಗೊರಸು ಕೊಳೆತ, ಜಿಗಣೆ ಬಾಧೆ ಮತ್ತು ಉಣ್ಣಿ ರೋಗಗಳಿಗೆ ಸಂಪೂರ್ಣ ನಿರೋಧಕ)",
            "feeding_requirement": "ಅತಿ ಕಡಿಮೆ ವೆಚ್ಚ; ಕಾಡಿನ ಪೊದೆಗಳು, ಬಿದಿರಿನ ಎಲೆಗಳು ಮತ್ತು ಕಾಡು ಹುಲ್ಲು ಮೇಯುತ್ತದೆ",
            "description": "ಪಶ್ಚಿಮ ಘಟ್ಟಗಳ ಅಮೂಲ್ಯ ಕುಬ್ಜ ದೇಸಿ ತಳಿ. ಭಾರಿ ಮಳೆ ಮತ್ತು ಕಡಿದಾದ ಗುಡ್ಡಗಾಡು ಪ್ರದೇಶಕ್ಕೆ ಸಂಪೂರ್ಣವಾಗಿ ಹೊಂದಿಕೊಂಡಿದೆ. ಇದರ ಹಾಲು A2 ಬೀಟಾ-ಕೇಸೀನ್ ಹಾಗೂ ಔಷಧೀಯ ಗುಣಗಳಿಂದ ಸಮೃದ್ಧವಾಗಿದ್ದು 5.5%–6.0% ಕೊಬ್ಬಿನಂಶ ಹೊಂದಿದೆ.",
        },
        "hi": {
            "breed_localized": "मलनाड गिड्डा (पश्चिमी घाट की बौनी देसी नस्ल)",
            "origin": "कर्नाटक के पश्चिमी घाट / मलनाड (शिवमोग्गा, उत्तर कन्नड़, उडुपी, कोडगु)",
            "climate_zone": "अधिक वर्षा वाला मलनाड और तटीय क्षेत्र (आर्द्र, पहाड़ी, भारी बारिश)",
            "heat_tolerance": "उच्च",
            "drought_resistance": "उच्च",
            "disease_resistance": "असाधारण (खुर सड़न, जोंक और किलनी जनित रोगों से प्राकृतिक सुरक्षा)",
            "feeding_requirement": "अत्यंत कम खर्च; जंगल की झाड़ियां, बांस की पत्तियां और जंगली घास चरती है",
            "description": "पश्चिमी घाट की अनमोल बौनी स्वदेशी नस्ल। मूसलाधार बारिश और खड़ी ढलानों के लिए पूरी तरह अनुकूल। इसका दूध A2 बीटा-केसीन और औषधीय गुणों से भरपूर है, जिसमें 5.5%–6.0% तक फैट होता है।",
        },
    },
    "Murrah Buffalo": {
        "kn": {
            "breed_localized": "ಮುರ್ರಾ ಎಮ್ಮೆ (ಕಪ್ಪು ಚಿನ್ನ - Murrah Buffalo)",
            "origin": "ಹರಿಯಾಣ / ಉತ್ತರ ಭಾರತ (ಕರ್ನಾಟಕದಾದ್ಯಂತ ಹೊಂದಿಕೊಂಡಿದೆ)",
            "climate_zone": "ಕರ್ನಾಟಕದ ಕಾಲುವೆ ಅಚ್ಚುಕಟ್ಟು / ನೀರಾವರಿ ಪ್ರದೇಶಗಳು",
            "heat_tolerance": "ಮಧ್ಯಮ (ಪ್ರತಿದಿನ ನೀರಿನಲ್ಲಿ ಮುಳುಗುವಿಕೆ / ನೀರು ಸಿಂಪಡಣೆ ಅಗತ್ಯ)",
            "drought_resistance": "ಮಧ್ಯಮ",
            "disease_resistance": "ಅಧಿಕ (ಕೆಚ್ಚಲು ಬಾವು ರೋಗಕ್ಕೆ ನೈಸರ್ಗಿಕ ಪ್ರತಿರೋಧ)",
            "feeding_requirement": "ಹೆಚ್ಚು ಒಣ/ಹಸಿರು ಮೇವು ತಿನ್ನುವ ತಳಿ (40 ಕೆಜಿ ಹಸಿರು/ಒಣ ಮೇವು + 4 ಕೆಜಿ ದಾಣಿ)",
            "description": "ಪ್ರಮುಖ ಹೈನುಗಾರಿಕಾ ಎಮ್ಮೆ ತಳಿ ('ಕಪ್ಪು ಚಿನ್ನ'). ಹಾಲಿನಲ್ಲಿ 7% ರಿಂದ 8% ಕೊಬ್ಬಿನಂಶವಿದ್ದು ಡೇರಿಗಳಲ್ಲಿ ಪ್ರತಿ ಲೀಟರ್‌ಗೆ ಗರಿಷ್ಠ ದರ (₹55–₹62/ಲೀ) ಪಡೆಯುತ್ತದೆ. ಗಾಢ ಕಪ್ಪು ಬಣ್ಣ ಮತ್ತು ಬಿಗಿಯಾಗಿ ಸುರುಳಿಯಾಗಿರುವ ಕೊಂಬುಗಳು.",
        },
        "hi": {
            "breed_localized": "मुर्रा भैंस (काला सोना - Murrah Buffalo)",
            "origin": "हरियाणा / उत्तर भारत (पूरे कर्नाटक में अनुकूलित)",
            "climate_zone": "कर्नाटक के नहर कमांड क्षेत्र / सिंचित क्षेत्र",
            "heat_tolerance": "मध्यम (प्रतिदिन पानी में नहाने / पानी छिड़काव की आवश्यकता)",
            "drought_resistance": "मध्यम",
            "disease_resistance": "उच्च (थनैला रोग के प्रति प्राकृतिक प्रतिरोधक क्षमता)",
            "feeding_requirement": "अधिक चारा खपत (40 किग्रा हरा/सूखा चारा + 4 किग्रा दाना मिश्रण)",
            "description": "सर्वश्रेष्ठ डेयरी भैंस नस्ल ('काला सोना')। दूध में 7% से 8% फैट होता है, जिससे डेयरियों में सर्वाधिक मूल्य (₹55–₹62/ली) मिलता है। जेट-काला शरीर और कसकर मुड़े हुए सींग इसकी पहचान हैं।",
        },
    },
    "Jaffarabadi Buffalo": {
        "kn": {
            "breed_localized": "ಜಾಫರಾಬಾದಿ ಎಮ್ಮೆ (ಭಾರಿ ತೂಕದ ಅಧಿಕ ಕೊಬ್ಬಿನ ತಳಿ)",
            "origin": "ಸೌರಾಷ್ಟ್ರ / ಪಶ್ಚಿಮ ಕರಾವಳಿ ನದಿ ತೀರ ಪ್ರದೇಶಗಳು",
            "climate_zone": "ಕರಾವಳಿ ಮತ್ತು ಉತ್ತರ ಕರ್ನಾಟಕ ನದಿ ಕಣಿವೆಗಳು (ಕೃಷ್ಣಾ, ತುಂಗಭದ್ರಾ)",
            "heat_tolerance": "ಅಧಿಕ",
            "drought_resistance": "ಅಧಿಕ",
            "disease_resistance": "ಅಧಿಕ",
            "feeding_requirement": "ಹೆಚ್ಚಿನ ಪ್ರಮಾಣದ ಒಣ ಮೇವು ಮತ್ತು ಜೀವರಾಶಿ ಸೇವಿಸುವ ತಳಿ",
            "description": "ಕೆಳಮುಖವಾಗಿ ಬಾಗಿದ ಕೊಂಬುಗಳನ್ನು ಹೊಂದಿರುವ ಭಾರಿ ದೇಹದ ಎಮ್ಮೆ. 7.8%ಕ್ಕಿಂತ ಅಧಿಕ ಕೊಬ್ಬಿನಂಶದ ಗಟ್ಟಿಯಾದ ಹಾಲು ನೀಡುತ್ತದೆ; ಬೆಳಗಾವಿ, ಧಾರವಾಡ ಮತ್ತು ಬಾಗಲಕೋಟೆಯಲ್ಲಿ ಖೋವಾ, ಪೇಡಾ ಹಾಗೂ ತುಪ್ಪ ತಯಾರಿಕೆಗೆ ಬಹಳ ಜನಪ್ರಿಯ.",
        },
        "hi": {
            "breed_localized": "जाफराबादी भैंस (भारी शरीर और उच्च फैट नस्ल)",
            "origin": "सौराष्ट्र / पश्चिमी तटीय नदी क्षेत्र",
            "climate_zone": "तटीय और उत्तरी नदी बेसिन (कृष्णा, तुंगभद्रा)",
            "heat_tolerance": "उच्च",
            "drought_resistance": "उच्च",
            "disease_resistance": "उच्च",
            "feeding_requirement": "भारी मात्रा में सूखा व मोटा चारा खाने वाली नस्ल",
            "description": "झुके हुए सींगों वाली भारी शरीर की भैंस। >7.8% फैट वाला गाढ़ा दूध देती है, जो बेलगावी, धारवाड़ और बागलकोट में खोया, पेड़ा और घी बनाने के लिए अत्यंत लोकप्रिय है।",
        },
    },
}


def localize_breed(row: dict, lang: str) -> dict:
    """Localize livestock breed dict for kn/hi while preserving canonical breed_name and metrics."""
    short = _short_lang(lang)
    out = dict(row)
    if short not in SUPPORTED_LOCALES:
        return out

    breed_name = out.get("breed_name")
    if isinstance(breed_name, str) and breed_name in _BREEDS_I18N:
        trans = _BREEDS_I18N[breed_name].get(short, {})
        for field in (
            "breed_localized",
            "origin",
            "description",
            "disease_resistance",
            "heat_tolerance",
            "drought_resistance",
            "feeding_requirement",
            "climate_zone",
        ):
            if field in trans:
                out[field] = trans[field]
    return out


# ============================================================================
# FEED & NUTRITION PLANS (ALL 4 PLANS + REGIONAL FODDER TIPS)
# ============================================================================

_FEED_PLANS_BY_KEY: Dict[Tuple[str, str], Dict[str, Dict[str, str]]] = {
    ("Cow", "Dry / Unfertilized"): {
        "kn": {
            "plan_title_localized": "ಬತ್ತಿದ / ಗರ್ಭಧರಿಸದ ಹಸುಗಳ ಪೋಷಕಾಂಶ ಆಹಾರ ಯೋಜನೆ (ದೇಹ ಸ್ಥಿತಿ ಮತ್ತು ಫಲವತ್ತತೆ ಆಹಾರ)",
            "schedule_tips": (
                "1. ದೇಹದ ಸ್ಥಿತಿ ಅಂಕವನ್ನು (BCS 3.0 ರಿಂದ 3.5) ಕಾಯ್ದುಕೊಳ್ಳಿ. ಕೊಬ್ಬಿದ ಯಕೃತ್ತು ತಡೆಯಲು ಹೆಚ್ಚು ಧಾನ್ಯ/ದಾಣಿ ನೀಡಬೇಡಿ.\n"
                "2. ಸಮಯಕ್ಕೆ ಸರಿಯಾಗಿ ಅಂಡಾಣು ಬೆಳವಣಿಗೆಯಾಗಲು ದಿನಕ್ಕೆ 50 ಗ್ರಾಂ ಚೀಲೇಟೆಡ್ ಖನಿಜ ಮಿಶ್ರಣವನ್ನು ತಪ್ಪದೆ ನೀಡಿ.\n"
                "3. ಉತ್ತಮ ಜೀರ್ಣಕ್ರಿಯೆಗಾಗಿ ಒಣ ಮೇವನ್ನು (ರಾಗಿ/ಭತ್ತದ ಹುಲ್ಲು) 2% ಯೂರಿಯಾ-ಮೊಲಾಸಸ್ ದ್ರಾವಣದಿಂದ ಸಂಸ್ಕರಿಸಿ ನೀಡಿ."
            ),
        },
        "hi": {
            "plan_title_localized": "सूखी / गैर-गर्भवती गाय का राशन (शरीर दशा व प्रजनन क्षमता आहार)",
            "schedule_tips": (
                "1. शरीर दशा स्कोर (BCS 3.0 से 3.5) बनाए रखें। फैटी लिवर से बचाव के लिए अत्यधिक अनाज दाना न दें।\n"
                "2. समय पर अंडाशय विकास और मद चक्र के लिए प्रतिदिन 50 ग्राम चीलेटेड खनिज मिश्रण अवश्य दें।\n"
                "3. बेहतर पाचन के लिए सूखे चारे (रागी/धान के पुआल) को 2% यूरिया-शीरा घोल से उपचारित करके खिलाएं।"
            ),
        },
    },
    ("Buffalo", "Dry / Unfertilized"): {
        "kn": {
            "plan_title_localized": "ಬತ್ತಿದ / ಗರ್ಭಧರಿಸದ ಎಮ್ಮೆಗಳ ಪೋಷಕಾಂಶ ಆಹಾರ ಯೋಜನೆ (ಗರ್ಭಧಾರಣೆ ಮತ್ತು ಜೀರ್ಣಶಕ್ತಿ ವೃದ್ಧಿ)",
            "schedule_tips": (
                "1. ಎಮ್ಮೆಗಳು ನಾರಿನಂಶದ ಒಣ ಮೇವನ್ನು ಚೆನ್ನಾಗಿ ಜೀರ್ಣಿಸಿಕೊಳ್ಳುತ್ತವೆ. ಕತ್ತರಿಸಿದ ಹುಲ್ಲಿನೊಂದಿಗೆ ಹಸಿರು ಮೇವನ್ನು (ಮೆಕ್ಕೆಜೋಳ/ಜೋಳ) ಮಿಶ್ರಣ ಮಾಡಿ ನೀಡಿ.\n"
                "2. ಮೌನ ಮದೆ (ಸೈಲೆಂಟ್ ಹೀಟ್) ಮತ್ತು ಅನಿಯಮಿತ ಋತುಚಕ್ರ ತಡೆಯಲು ವಿಟಮಿನ್ A ಮತ್ತು E ಇರುವ 60 ಗ್ರಾಂ ಖನಿಜ ಮಿಶ್ರಣ ನೀಡಿ.\n"
                "3. ದಿನಕ್ಕೆರಡು ಬಾರಿ ಶುದ್ಧ ನೀರು ಕುಡಿಸಿ; ಮಧ್ಯಾಹ್ನ ನೀರಿನಲ್ಲಿ ಮುಳುಗಿಸುವುದು ಅಥವಾ ಸ್ನಾನ ಮಾಡಿಸುವುದು ಫಲವತ್ತತೆಯನ್ನು ಹೆಚ್ಚಿಸುತ್ತದೆ."
            ),
        },
        "hi": {
            "plan_title_localized": "सूखी / गैर-गर्भवती भैंस का राशन (गर्भधारण व रूमेन कंडीशनिंग आहार)",
            "schedule_tips": (
                "1. भैंसें रेशेदार सूखे चारे को कुशलता से पचाती हैं। कुटी हुई तूड़ी/पुआल के साथ हरा चारा (मक्का/ज्वार) मिलाकर दें।\n"
                "2. मूक मद (साइलेंट हीट) और अनियमित चक्र से बचाव हेतु विटामिन A व E युक्त 60 ग्राम खनिज मिश्रण खिलाएं।\n"
                "3. दिन में दो बार साफ पानी पिलाएं; दोपहर में पानी में नहलाने या छिड़काव से प्रजनन हार्मोन सक्रिय रहते हैं।"
            ),
        },
    },
    ("Cow", "Lactating High-Yield"): {
        "kn": {
            "plan_title_localized": "ಅಧಿಕ ಹಾಲು ನೀಡುವ ಹಸುಗಳ ಪೋಷಕಾಂಶ ಯೋಜನೆ (18–25+ ಲೀಟರ್/ದಿನ - ಗರಿಷ್ಠ ಹಾಲು ಮತ್ತು ಫ್ಯಾಟ್/SNF)",
            "schedule_tips": (
                "1. ಶಕ್ತಿ ಕೊರತೆ ಮತ್ತು ದೇಹದ ತೂಕ ಇಳಿಕೆ ತಡೆಯಲು 100 ಗ್ರಾಂ ರೂಮೆನ್-ಸುರಕ್ಷಿತ ಬೈಪಾಸ್ ಕೊಬ್ಬು (ಪ್ರಿಲ್ಡ್ ಫ್ಯಾಟ್) ಸೇರಿಸಿ.\n"
                "2. ಹೊಟ್ಟೆ ಹುಳಿ (SARA) ತಡೆಯಲು ಬೆಳಗಿನ ಆಹಾರದಲ್ಲಿ 30 ಗ್ರಾಂ ಸೋಡಿಯಂ ಬೈಕಾರ್ಬೋನೇಟ್ (ಅಡುಗೆ ಸೋಡಾ) ಸೇರಿಸಿ.\n"
                "3. ದಾಣಿಯನ್ನು ವಿಭಜಿಸಿ ನೀಡಿ: ಬೆಳಗಿನ ಹಾಲು ಕರೆಯುವಾಗ 4 ಕೆಜಿ, ಸಂಜೆಯ ಹಾಲು ಕರೆಯುವಾಗ 4 ಕೆಜಿ. ಯಾವಾಗಲೂ ಮೊದಲು ಮೇವನ್ನು ನೀಡಿ."
            ),
        },
        "hi": {
            "plan_title_localized": "अधिक दूध देने वाली गाय का राशन (18–25+ ली/दिन - अधिकतम दूध व फैट/SNF)",
            "schedule_tips": (
                "1. ऊर्जा की कमी और वजन घटने से रोकने के लिए 100 ग्राम रूमेन-प्रोटेक्टेड बाईपास फैट (प्रिल्ड फैट) मिलाएं।\n"
                "2. रूमेन एसिडोसिस (SARA) से बचाव के लिए सुबह के आहार में 30 ग्राम सोडियम बाइकार्बोनेट (मीठा सोडा) दें।\n"
                "3. दाना दो भागों में दें: सुबह दुहाई के समय 4 किग्रा और शाम की दुहाई के समय 4 किग्रा। हमेशा पहले चारा खिलाएं।"
            ),
        },
    },
    ("Buffalo", "Lactating High-Yield"): {
        "kn": {
            "plan_title_localized": "ಅಧಿಕ ಹಾಲು ನೀಡುವ ಎಮ್ಮೆಗಳ ಪೋಷಕಾಂಶ ಯೋಜನೆ (12–18 ಲೀ/ದಿನ, 7.5%–8% ಫ್ಯಾಟ್ ಸುಧಾರಣೆ)",
            "schedule_tips": (
                "1. ಹಾಲಿನಲ್ಲಿ >7.5% ಕೊಬ್ಬಿನಂಶ ಕಾಯ್ದುಕೊಳ್ಳಲು ದಾಣಿಗಿಂತ ಮೊದಲು ಕನಿಷ್ಠ 6–7 ಕೆಜಿ ಒಣ ಮೇವು ನೀಡಿ ರೂಮೆನ್ ಅಸಿಟಿಕ್ ಆಮ್ಲ ಸ್ಥಿರವಾಗಿರಿಸಿ.\n"
                "2. ನಿರಂತರ ಹಾಲು ಉತ್ಪಾದನೆಗೆ ಉತ್ತಮ ಬೈಪಾಸ್ ಪ್ರೋಟೀನ್‌ಗಾಗಿ ಹತ್ತಿಕಾಳು ಹಿಂಡಿ (1.5 ಕೆಜಿ) ಅಥವಾ ಹುರಿದ ಸೋಯಾಬೀನ್ ನೀಡಿ.\n"
                "3. ತಾಜಾ ಕುಡಿಯುವ ನೀರು ನಿರಂತರವಾಗಿ ಲಭ್ಯವಿರಲಿ; ಪ್ರತಿ ಲೀಟರ್ ಹಾಲಿಗೆ 4–5 ಲೀಟರ್ ನೀರಿನ ಅಗತ್ಯವಿರುತ್ತದೆ."
            ),
        },
        "hi": {
            "plan_title_localized": "अधिक दूध देने वाली भैंस का राशन (12–18 ली/दिन, 7.5%–8% फैट अनुकूलन)",
            "schedule_tips": (
                "1. >7.5% दूध फैट बनाए रखने के लिए दाने से पहले कम से कम 6–7 किग्रा सूखा चारा खिलाएं ताकि रूमेन में एसिटिक एसिड बना रहे।\n"
                "2. निरंतर उच्च दुग्ध उत्पादन के लिए बेहतर बाईपास प्रोटीन हेतु बिनौला खली (1.5 किग्रा) या भुना सोयाबीन दें।\n"
                "3. ताजा पीने का पानी हमेशा उपलब्ध रखें; हर एक लीटर दूध के लिए 4–5 लीटर पानी की आवश्यकता होती है।"
            ),
        },
    },
}

_FEED_PLAN_TITLES_MAP: Dict[str, Tuple[str, str]] = {
    "Unfertilized / Dry Cow Ration (Body Condition & Fertility Diet)": ("Cow", "Dry / Unfertilized"),
    "Unfertilized / Dry Buffalo Ration (Conception & Ruminal Conditioning)": ("Buffalo", "Dry / Unfertilized"),
    "High-Yield Lactating Cow Ration (18–25+ L/day - Peak Milk & Fat/SNF)": ("Cow", "Lactating High-Yield"),
    "High-Yield Lactating Buffalo Ration (12–18 L/day, 7.5%–8% Fat Optimization)": ("Buffalo", "Lactating High-Yield"),
}

_FODDER_TIPS_I18N: Dict[str, Dict[str, str]] = {
    "Southern Dry / Malnad zone: Combine Ragi straw, Hybrid Napier (CO-4/CO-5), Maize green fodder, Sugarcane tops, Groundnut cake, and Nandini mineral mixture.": {
        "kn": "ದಕ್ಷಿಣ ಒಣ / ಮಲೆನಾಡು ವಲಯ: ರಾಗಿ ಹುಲ್ಲು, ಹೈಬ್ರಿಡ್ ನೇಪಿಯರ್ (CO-4/CO-5), ಮೆಕ್ಕೆಜೋಳದ ಹಸಿರು ಮೇವು, ಕಬ್ಬಿನ ತುದಿ, ಶೇಂಗಾ ಹಿಂಡಿ ಮತ್ತು ನಂದಿನಿ ಖನಿಜ ಮಿಶ್ರಣವನ್ನು ಸೇರಿಸಿ ನೀಡಿ.",
        "hi": "दक्षिणी शुष्क / मलनाड क्षेत्र: रागी भूसा, हाइब्रिड नेपियर (CO-4/CO-5), हरा मक्का चारा, गन्ने की अगोला, मूंगफली खली और नंदिनी खनिज मिश्रण मिलाकर दें।",
    },
    "Malwa & Nimar zone: Prioritize Berseem (winter green fodder), Jowar/Sorghum stover, Wheat bhusa, and Soybean straw with Mustard/Soybean oilcake.": {
        "kn": "ಮಾಳ್ವ ಮತ್ತು ನಿಮಾರ್ ವಲಯ: ಬರ್ಸೀಮ್ (ಚಳಿಗಾಲದ ಹಸಿರು ಮೇವು), ಜೋಳದ ಕಡ್ಡಿ, ಗೋಧಿ ಹೊಟ್ಟು ಮತ್ತು ಸೋಯಾಬೀನ್ ಹುಲ್ಲಿನೊಂದಿಗೆ ಸಾಸಿವೆ/ಸೋಯಾಬೀನ್ ಹಿಂಡಿ ನೀಡಿ.",
        "hi": "मालवा और निमाड़ क्षेत्र: बरसीम (सर्दियों का हरा चारा), ज्वार की कड़बी, गेहूं का भूसा और सोयाबीन भूसे के साथ सरसों/सोयाबीन खली को प्राथमिकता दें।",
    },
    "Balanced ration: 25-30 kg green fodder (Napier/Maize/Berseem), 5-7 kg dry straw, 3-5 kg cattle feed concentrate, and 50g mineral mixture daily.": {
        "kn": "ಸಮತೋಲಿತ ಆಹಾರ: ಪ್ರತಿದಿನ 25-30 ಕೆಜಿ ಹಸಿರು ಮೇವು (ನೇಪಿಯರ್/ಮೆಕ್ಕೆಜೋಳ/ಬರ್ಸೀಮ್), 5-7 ಕೆಜಿ ಒಣ ಹುಲ್ಲು, 3-5 ಕೆಜಿ ಪಶು ಆಹಾರ ದಾಣಿ ಮತ್ತು 50 ಗ್ರಾಂ ಖನಿಜ ಮಿಶ್ರಣ.",
        "hi": "संतुलित राशन: प्रतिदिन 25-30 किग्रा हरा चारा (नेपियर/मक्का/बरसीम), 5-7 किग्रा सूखा चारा, 3-5 किग्रा दाना मिश्रण और 50 ग्राम खनिज मिश्रण दें।",
    },
}


def localize_feed_plan(row: dict, lang: str) -> dict:
    """Localize feed & nutrition plan dict for kn/hi."""
    short = _short_lang(lang)
    out = dict(row)
    if short not in SUPPORTED_LOCALES:
        return out

    key: Optional[Tuple[str, str]] = None
    animal_type = out.get("animal_type")
    stage = out.get("stage")
    if isinstance(animal_type, str) and isinstance(stage, str):
        candidate = (animal_type.strip(), stage.strip())
        if candidate in _FEED_PLANS_BY_KEY:
            key = candidate

    plan_title = out.get("plan_title")
    if key is None and isinstance(plan_title, str) and plan_title in _FEED_PLAN_TITLES_MAP:
        key = _FEED_PLAN_TITLES_MAP[plan_title]

    raw_fodder_tip = out.get("regional_fodder_tip")
    localized_fodder_tip = raw_fodder_tip
    if isinstance(raw_fodder_tip, str) and raw_fodder_tip in _FODDER_TIPS_I18N:
        localized_fodder_tip = _FODDER_TIPS_I18N[raw_fodder_tip][short]
        out["regional_fodder_tip"] = localized_fodder_tip

    if key is not None:
        trans = _FEED_PLANS_BY_KEY[key][short]
        out["plan_title_localized"] = trans["plan_title_localized"]
        raw_tips = out.get("schedule_tips")
        base_tips = trans["schedule_tips"]
        if isinstance(raw_tips, str) and " | " in raw_tips and isinstance(localized_fodder_tip, str) and localized_fodder_tip:
            out["schedule_tips"] = f"{base_tips} | {localized_fodder_tip}"
        else:
            out["schedule_tips"] = base_tips

    return out


# ============================================================================
# SIRE SEMEN GUIDES (ALL 9 GUIDES)
# ============================================================================

_SIRE_GUIDES_I18N: Dict[str, Dict[str, Dict[str, str]]] = {
    "Holstein Friesian (HF) Crossbred Cow": {
        "kn": {
            "dam_breed_localized": "ಎಚ್‌ಎಫ್ ಮಿಶ್ರತಳಿ ಹಸು",
            "recommended_sire_localized": "ಪ್ರೂವನ್ ಎಚ್‌ಎಫ್ ಹೋರಿ ವೀರ್ಯ (50%–75% ವಿದೇಶಿ ರಕ್ತಮಟ್ಟ)",
            "purpose": "ಕರ್ನಾಟಕದ ಬೆಚ್ಚಗಿನ ಪ್ರದೇಶಗಳಲ್ಲಿ ವಿದೇಶಿ ರಕ್ತಮಟ್ಟ 75% ಮೀರದಂತೆ ತಡೆಯುತ್ತಾ ಗರಿಷ್ಠ ಹಾಲು ಉತ್ಪಾದನೆ (20–25 ಲೀ) ಕಾಯ್ದುಕೊಳ್ಳುವುದು",
            "expected_gain": "ತಾಯಿಗಿಂತ ದಿನಕ್ಕೆ +3 ರಿಂದ 5 ಲೀಟರ್ ಹೆಚ್ಚು ಹಾಲು ಹಾಗೂ ಬಲವಾದ ಕೆಚ್ಚಲು ಜೋಡಣೆ",
            "inbreeding_caution": "ಒಂದೇ ಹೋರಿ ಕೋಡ್ ಇರುವ ವೀರ್ಯವನ್ನು ಎಂದಿಗೂ ಬಳಸಬೇಡಿ; AI ಕಾರ್ಡ್ ವಂಶಾವಳಿ ನೋಂದಣಿ ಪರಿಶೀಲಿಸಿ",
            "veterinary_tip": "ಒಣ ವಲಯಗಳಲ್ಲಿ (ಬಳ್ಳಾರಿ, ರಾಯಚೂರು) ಉತ್ತಮ ಉಷ್ಣ ಸಹಿಷ್ಣುತೆಗಾಗಿ ಉನ್ನತ-ಶ್ರೇಣಿಯ ಜರ್ಸಿ ವೀರ್ಯದೊಂದಿಗೆ ಪರ್ಯಾಯವಾಗಿ ಬಳಸಿ.",
        },
        "hi": {
            "dam_breed_localized": "एचएफ संकर गाय",
            "recommended_sire_localized": "प्रमाणित एचएफ सांड वीर्य (50%–75% विदेशी रक्त स्तर)",
            "purpose": "कर्नाटक के गर्म क्षेत्रों में विदेशी रक्त स्तर को 75% से अधिक बढ़ने दिए बिना उच्च दूध उत्पादन (20–25 ली) बनाए रखना",
            "expected_gain": "मां की तुलना में +3 से 5 लीटर/दिन अधिक दूध और मजबूत थन संरचना",
            "inbreeding_caution": "एक ही सांड कोड का वीर्य कभी दोबारा उपयोग न करें; AI कार्ड वंशावली पंजीकरण अवश्य जांचें",
            "veterinary_tip": "शुष्क क्षेत्रों (बल्लारी, रायचूर) में बेहतर गर्मी सहनशीलता के लिए उच्च-सूचकांक जर्सी वीर्य के साथ अदल-बदल कर उपयोग करें।",
        },
    },
    "Jersey Crossbred Cow": {
        "kn": {
            "dam_breed_localized": "ಜರ್ಸಿ ಮಿಶ್ರತಳಿ ಹಸು",
            "recommended_sire_localized": "ಉತ್ತಮ ಗುಣಮಟ್ಟದ ಸಂತತಿ-ಪರೀಕ್ಷಿತ ಜರ್ಸಿ ಹೋರಿ ವೀರ್ಯ",
            "purpose": "ಅಧಿಕ ಕೊಬ್ಬಿನಂಶವನ್ನು (4.6%–5.0%) ಸ್ಥಿರಗೊಳಿಸುವುದು ಮತ್ತು ಸುಲಭ ಕರು ಹಾಕುವಿಕೆಯೊಂದಿಗೆ ಮಧ್ಯಮ ದೇಹ ಗಾತ್ರ ಉಳಿಸಿಕೊಳ್ಳುವುದು",
            "expected_gain": "+15% ರಿಂದ 20% ಹಾಲಿನ ಕೊಬ್ಬಿನ ಘನಪದಾರ್ಥಗಳು ಮತ್ತು ದೀರ್ಘಕಾಲದ ಹಾಲು ಉತ್ಪಾದನಾ ಆಯುಷ್ಯ",
            "inbreeding_caution": "ಹಳ್ಳಿಯ ಗುಣಮಟ್ಟವಿಲ್ಲದ ಹೋರಿಗಳನ್ನು ತಪ್ಪಿಸಿ; KMF/BAIF ಪ್ರಮಾಣೀಕೃತ ವೀರ್ಯ ಕೇಂದ್ರಗಳ ವೀರ್ಯವನ್ನು ಮಾತ್ರ ಬಳಸಿ",
            "veterinary_tip": "ಮಿಶ್ರತಳಿ ಹಸುಗಳಲ್ಲಿ ಜರ್ಸಿ ಮಿಶ್ರತಳಿಯು ಅತಿ ಕಡಿಮೆ ಎರಡು ಕರುಗಳ ನಡುವಿನ ಅಂತರ (12–13 ತಿಂಗಳು) ಹೊಂದಿರುತ್ತದೆ.",
        },
        "hi": {
            "dam_breed_localized": "जर्सी संकर गाय",
            "recommended_sire_localized": "उच्च-सूचकांक संतति-परीक्षित जर्सी सांड वीर्य",
            "purpose": "उच्च फैट प्रतिशत (4.6%–5.0%) को सुदृढ़ करना और आसान प्रसव के साथ सुगठित शरीर आकार बनाए रखना",
            "expected_gain": "+15% से 20% दूध फैट ठोस पदार्थ और लंबे समय तक उत्पादक दुग्ध जीवन",
            "inbreeding_caution": "गांव के अप्रमाणित सांडों से बचें; केवल KMF/BAIF प्रमाणित वीर्य केंद्रों का वीर्य ही उपयोग करें",
            "veterinary_tip": "संकर नस्लों में जर्सी क्रॉस का दो ब्यांत के बीच का अंतराल सबसे कम (12–13 महीने) होता है।",
        },
    },
    "Gir Cow": {
        "kn": {
            "dam_breed_localized": "ಗೀರ್ ಹಸು (ದೇಸಿ)",
            "recommended_sire_localized": "ಶುದ್ಧ ವಂಶಾವಳಿಯ ಗೀರ್ ಹೋರಿ ವೀರ್ಯ (NDDB / ಗುಜರಾತ್ ಪ್ರಮಾಣೀಕೃತ)",
            "purpose": "ಅಧಿಕ ರೋಗ ಮತ್ತು ಉಣ್ಣಿ ನಿರೋಧಕ ಶಕ್ತಿಯೊಂದಿಗೆ ಶುದ್ಧ ದೇಸಿ A2 ಹೈನು ಗುಣಲಕ್ಷಣಗಳ ಸಂರಕ್ಷಣೆ",
            "expected_gain": "ಶುದ್ಧ ಗೀರ್ ಅನುವಂಶಿಕ ಗುಣಗಳನ್ನು ಉಳಿಸುತ್ತದೆ; ಕರುಗಳು ದಿನಕ್ಕೆ 12–16 ಲೀಟರ್ A2 ಹಾಲು ನೀಡುತ್ತವೆ",
            "inbreeding_caution": "ಶುದ್ಧ A2 ಪ್ರಮಾಣೀಕರಣ ಮೌಲ್ಯವನ್ನು ಉಳಿಸಲು HF ಅಥವಾ ಜರ್ಸಿ ವಿದೇಶಿ ತಳಿಯೊಂದಿಗೆ ಸಂಕರ ಮಾಡಬೇಡಿ",
            "veterinary_tip": "90% ಖಚಿತತೆಯೊಂದಿಗೆ ಹೆಣ್ಣು ಕರು ಪಡೆಯಲು ಲಿಂಗ-ನಿರ್ಧಾರಿತ (Sexed) ಹೆಣ್ಣು ಗೀರ್ ವೀರ್ಯವನ್ನು ಬಳಸಿ.",
        },
        "hi": {
            "dam_breed_localized": "गिर गाय (देसी)",
            "recommended_sire_localized": "शुद्ध वंशावली गिर सांड वीर्य (NDDB / गुजरात प्रमाणित)",
            "purpose": "उच्च रोग व किलनी प्रतिरोधक क्षमता के साथ स्वदेशी A2 डेयरी गुणों का शुद्ध संरक्षण",
            "expected_gain": "शुद्ध गिर आनुवंशिक गुण सुरक्षित रहते हैं; संतान 12–16 लीटर/दिन A2 दूध देती है",
            "inbreeding_caution": "शुद्ध A2 प्रमाणन मूल्य बनाए रखने के लिए विदेशी HF या जर्सी के साथ संकरण न करें",
            "veterinary_tip": "90% निश्चितता के साथ बछिया (मादा बछड़ा) प्राप्त करने के लिए सॉर्टेड सेक्स्ड गिर वीर्य का उपयोग करें।",
        },
    },
    "Hallikar Cow": {
        "kn": {
            "dam_breed_localized": "ಹಳ್ಳಿಕಾರ್ ಹಸು",
            "recommended_sire_localized": "ಶುದ್ಧ ಹಳ್ಳಿಕಾರ್ ಹೋರಿ ವೀರ್ಯ (ಅಥವಾ ದ್ವಿ-ಉದ್ದೇಶದ ಹೈನುಗಾರಿಕೆಗೆ ಗೀರ್ ವೀರ್ಯ)",
            "purpose": "ಮೂಲ ಎತ್ತು/ಕೃಷಿ ಚುರುಕುತನ ಉಳಿಸಿಕೊಳ್ಳುವುದು; ಗೀರ್ ಹೋರಿಯೊಂದಿಗೆ ಸಂಕರಿಸುವುದರಿಂದ ದ್ವಿ-ಉದ್ದೇಶದ ಅಧಿಕ A2 ಹಾಲು ನೀಡುವ ಹಸು ದೊರೆಯುತ್ತದೆ",
            "expected_gain": "ದೇಸಿ ಗಟ್ಟಿಮುಟ್ಟಾದ ಗುಣ ಉಳಿಯುತ್ತದೆ; ಗೀರ್ ಜೊತೆ ಸಂಕರಿಸಿದರೆ ದಿನಕ್ಕೆ +4 ಲೀಟರ್ ಹಾಲು ಹೆಚ್ಚಳ",
            "inbreeding_caution": "ದೊಡ್ಡ ಕರು ಹುಟ್ಟುವ ಅಪಾಯಕಾರಿ ಪ್ರಸವ ತೊಂದರೆ (ಡಿಸ್ಟೋಸಿಯಾ) ಕಾರಣದಿಂದ ಹಳ್ಳಿಕಾರ್ ಕಡಸುಗಳಿಗೆ ಎಂದಿಗೂ ದೊಡ್ಡ HF ವೀರ್ಯ ಹಾಕಿಸಬೇಡಿ",
            "veterinary_tip": "ಹಳ್ಳಿಕಾರ್ ಕಡಸುಗಳ ಸೊಂಟದ ಭಾಗ ಚಿಕ್ಕದಾಗಿರುತ್ತದೆ; ಸಣ್ಣ ಕರು ಹುಟ್ಟುವ ಹೋರಿ ವೀರ್ಯವನ್ನು ಮಾತ್ರ ಆರಿಸಬೇಕು.",
        },
        "hi": {
            "dam_breed_localized": "हल्लीकर गाय",
            "recommended_sire_localized": "शुद्ध हल्लीकर सांड वीर्य (या दोहरे उद्देश्य की डेयरी हेतु गिर वीर्य)",
            "purpose": "मूल कृषि/भारवाहक फुर्ती बनाए रखना; गिर सांड से संकरण करने पर दोहरे उद्देश्य वाली उच्च A2 दुधारू गाय मिलती है",
            "expected_gain": "देसी सहनशीलता बनी रहती है; गिर से संकरण पर +4 लीटर/दिन दूध की वृद्धि",
            "inbreeding_caution": "गंभीर प्रसव कठिनाई (डिस्टोसिया) के खतरे के कारण हल्लीकर बछियों में कभी बड़े विदेशी HF वीर्य का गर्भाधान न कराएं",
            "veterinary_tip": "हल्लीकर बछियों की श्रोणि संरचना छोटी होती है; केवल छोटे बछड़े वाले सांड का चयन करें।",
        },
    },
    "Malnad Gidda Cow": {
        "kn": {
            "dam_breed_localized": "ಮಲೆನಾಡು ಗಿಡ್ಡ ಹಸು",
            "recommended_sire_localized": "ಆಯ್ಕೆಮಾಡಿದ ಉತ್ತಮ ಮಲೆನಾಡು ಗಿಡ್ಡ ಹೋರಿ ವೀರ್ಯ (ಅಥವಾ ವೆಚೂರ್ / ಗೀರ್ ವೀರ್ಯ)",
            "purpose": "ಕುಬ್ಜ ಗಾತ್ರದ ಗಟ್ಟಿಮುಟ್ಟುತನ, ಕಾಡಿನಲ್ಲಿ ಮೇಯುವ ಸಾಮರ್ಥ್ಯ ಮತ್ತು ಸಮೃದ್ಧ 5.5% ಕೊಬ್ಬಿನ ಔಷಧೀಯ A2 ಹಾಲನ್ನು ಸಂರಕ್ಷಿಸುವುದು",
            "expected_gain": "100% ನೈಸರ್ಗಿಕ ಉಣ್ಣಿ ನಿರೋಧಕ ಶಕ್ತಿಯನ್ನು ಉಳಿಸಿಕೊಂಡು ದಿನಕ್ಕೆ 6–7 ಲೀಟರ್ ಹಾಲಿನ ಇಳುವರಿ ಹೆಚ್ಚಳ",
            "inbreeding_caution": "ದೊಡ್ಡ ತಳಿಗಳನ್ನು (HF/ಜರ್ಸಿ) ಕಟ್ಟುನಿಟ್ಟಾಗಿ ತಪ್ಪಿಸಿ — ಕುಬ್ಜ ಹಸುಗಳಲ್ಲಿ ಪ್ರಾಣಾಪಾಯಕಾರಿ ಪ್ರಸವ ತೊಂದರೆಗೆ ಕಾರಣವಾಗುತ್ತದೆ",
            "veterinary_tip": "ಮಲೆನಾಡು ಗಿಡ್ಡ ಕರುಗಳು ಹಗುರವಾಗಿ (10–12 ಕೆಜಿ) ಜನಿಸುವುದರಿಂದ ಯಾವುದೇ ಸಹಾಯವಿಲ್ಲದೆ ಸುಲಭ ಪ್ರಸವವಾಗುತ್ತದೆ.",
        },
        "hi": {
            "dam_breed_localized": "मलनाड गिड्डा गाय",
            "recommended_sire_localized": "चयनित श्रेष्ठ मलनाड गिड्डा सांड वीर्य (या वेचूर / गिर वीर्य)",
            "purpose": "अत्यंत बौनी सहनशीलता, वन चराई क्षमता और समृद्ध 5.5% फैट वाले औषधीय A2 दूध का संरक्षण",
            "expected_gain": "100% प्राकृतिक किलनी प्रतिरोधक क्षमता के साथ दूध उत्पादन बढ़कर 6–7 लीटर/दिन होता है",
            "inbreeding_caution": "बड़ी नस्लों (HF/जर्सी) से सख्ती से बचें — बौनी गायों में यह जानलेवा प्रसव जटिलता पैदा करता है",
            "veterinary_tip": "मलनाड गिड्डा बछड़े जन्म के समय हल्के (10–12 किग्रा) होते हैं और बिना सहायता के आसानी से पैदा होते हैं।",
        },
    },
    "Indigenous Non-Descript / Local Cow": {
        "kn": {
            "dam_breed_localized": "ನಾಟಿ / ಸ್ಥಳೀಯ ಮಿಶ್ರ ಹಸು",
            "recommended_sire_localized": "ಸಂತತಿ-ಪರೀಕ್ಷಿತ ಜರ್ಸಿ ಅಥವಾ ಗೀರ್ ಹೋರಿ ವೀರ್ಯ",
            "purpose": "ಸ್ಥಳೀಯ ನಾಟಿ ಹಸುಗಳನ್ನು ಮೇಲ್ದರ್ಜೆಗೇರಿಸಿ ದಿನಕ್ಕೆ 10–12 ಲೀಟರ್ ಹಾಲು ನೀಡುವ ಗಟ್ಟಿಮುಟ್ಟಾದ F1 ಹಸುಗಳನ್ನು ಪಡೆಯುವುದು",
            "expected_gain": "ಮೊದಲ ತಲೆಮಾರಿನ ಹೆಣ್ಣು ಕರುವಿನಲ್ಲಿ +80% ರಿಂದ 120% ಹಾಲು ಉತ್ಪಾದನೆ ಹೆಚ್ಚಳ",
            "inbreeding_caution": "ಹಿಂದುಳಿದ ತಳಿಮಿಶ್ರಣ ತಡೆಯಲು ಗ್ರಾಮದ ಸ್ಥಳೀಯ ನಾಟಿ ಹೋರಿಗಳಿಗೆ ಬೀಜ ಒಡೆಸಿ (ಕ್ಯಾಸ್ಟ್ರೇಟ್)",
            "veterinary_tip": "ಸ್ಥಿರ ಮದೆ (ಸ್ಟ್ಯಾಂಡಿಂಗ್ ಹೀಟ್) ಕಂಡುಬಂದ 10–12 ಗಂಟೆಗಳ ನಂತರ ಕೃತಕ ಗರ್ಭಧಾರಣೆ (ಬೆಳಿಗ್ಗೆ-ಸಂಜೆ ನಿಯಮ) ಮಾಡಿಸಿ.",
        },
        "hi": {
            "dam_breed_localized": "स्वदेशी गैर-वर्गीकृत / स्थानीय देसी गाय",
            "recommended_sire_localized": "संतति-परीक्षित जर्सी या गिर सांड वीर्य",
            "purpose": "स्थानीय देसी गायों का नस्ल सुधार कर 10–12 लीटर दैनिक दूध देने वाली मजबूत F1 गायें तैयार करना",
            "expected_gain": "पहली पीढ़ी की बछिया में +80% से 120% तक दूध उत्पादन में वृद्धि",
            "inbreeding_caution": "गुणवत्ता गिरने से रोकने के लिए गांव के अवांछित स्थानीय सांडों का बधियाकरण कराएं",
            "veterinary_tip": "स्थायी मद (स्टैंडिंग हीट) दिखने के 10–12 घंटे बाद कृत्रिम गर्भाधान (सुबह-शाम नियम) कराएं।",
        },
    },
    "Murrah Buffalo": {
        "kn": {
            "dam_breed_localized": "ಮುರ್ರಾ ಎಮ್ಮೆ",
            "recommended_sire_localized": "ಸಂತತಿ-ಪರೀಕ್ಷಿತ ಮುರ್ರಾ ಕೋಣದ ವೀರ್ಯ (NDDB / CIRB ಪ್ರಮಾಣೀಕೃತ)",
            "purpose": "ಉತ್ಕೃಷ್ಟ ಹಾಲು ಉತ್ಪಾದನೆ (15–20 ಲೀ) ಸ್ಥಿರಗೊಳಿಸುವುದು ಮತ್ತು ಅಧಿಕ ಕೊಬ್ಬಿನಂಶ (>7.5%) ಕಾಯ್ದುಕೊಳ್ಳುವುದು",
            "expected_gain": "ದಿನಕ್ಕೆ +3 ರಿಂದ 4 ಲೀಟರ್ ಹಾಲು ಹೆಚ್ಚಳ ಮತ್ತು ಕಡಿಮೆ ಸೇವಾ ಅವಧಿ",
            "inbreeding_caution": "ಹೋರಿಯ ತಾಯಿ ಹಾಲು ಇಳುವರಿ ಪ್ರಮಾಣಪತ್ರ ಪರಿಶೀಲಿಸಿ (ತಾಯಿ ಇಳುವರಿ ಪ್ರತಿ ಕರು ಅವಧಿಗೆ >3,500 ಕೆಜಿ ಇರಬೇಕು)",
            "veterinary_tip": "ಎಮ್ಮೆಗಳಲ್ಲಿ ಮೌನ ಮದೆ ಇರುತ್ತದೆ; ರಾತ್ರಿ ವೇಳೆ ಪಾರದರ್ಶಕ ಲೋಳೆ ಸ್ರಾವ ಮತ್ತು ಬಾಲ ಎತ್ತುವುದನ್ನು ಗಮನಿಸಿ.",
        },
        "hi": {
            "dam_breed_localized": "मुर्रा भैंस",
            "recommended_sire_localized": "संतति-परीक्षित मुर्रा भैंसा वीर्य (NDDB / CIRB प्रमाणित)",
            "purpose": "उत्कृष्ट दूध उत्पादन (15–20 ली) को सुदृढ़ करना और उच्च फैट प्रतिशत (>7.5%) बनाए रखना",
            "expected_gain": "+3 से 4 लीटर/दिन दूध की बढ़ोतरी और कम गर्भधारण अंतराल",
            "inbreeding_caution": "भैंसे की मां के दूध उत्पादन प्रमाणपत्र की जांच करें (मां का उत्पादन >3,500 किग्रा प्रति ब्यांत)",
            "veterinary_tip": "भैंसों में मूक मद होता है; रात के समय पारदर्शी श्लेष्म स्राव और पूंछ उठाने के लक्षण जांचें।",
        },
    },
    "Jaffarabadi Buffalo": {
        "kn": {
            "dam_breed_localized": "ಜಾಫರಾಬಾದಿ ಎಮ್ಮೆ",
            "recommended_sire_localized": "ಉನ್ನತ-ಶ್ರೇಣಿಯ ಜಾಫರಾಬಾದಿ ಅಥವಾ ಶ್ರೇಷ್ಠ ಮುರ್ರಾ ವೀರ್ಯ",
            "purpose": "ಅಧಿಕ ದೇಹ ತೂಕ ಮತ್ತು 8% ಅತಿ ಸಮೃದ್ಧ ಬೆಣ್ಣೆಕೊಬ್ಬು ಉತ್ಪಾದನೆಯನ್ನು ಕಾಯ್ದುಕೊಳ್ಳುವುದು",
            "expected_gain": "ಹೆಚ್ಚು ಇಳುವರಿಯ ಡೇರಿ ಉತ್ಪನ್ನಗಳಿಗಾಗಿ ಉತ್ತಮ ಹಾಲಿನ ಘನಪದಾರ್ಥಗಳು",
            "inbreeding_caution": "ಕೊಂಬುಗಳಿಂದ ಗಾಯಗಳಾಗದಂತೆ ತಡೆಯಲು ಗರ್ಭಧಾರಣೆ ವೇಳೆ ಸೂಕ್ತ ಸ್ಥಳಾವಕಾಶ ಕಲ್ಪಿಸಿ",
            "veterinary_tip": "ಹೆಚ್ಚಿನ ಗರ್ಭಧಾರಣೆ ಯಶಸ್ಸಿಗಾಗಿ ತಂಪಾದ ಸಮಯದಲ್ಲಿ (ರಾತ್ರಿ 10:00 ರಿಂದ ಬೆಳಿಗ್ಗೆ 6:00) ಕೃತಕ ಗರ್ಭಧಾರಣೆ ಮಾಡಿಸಿ.",
        },
        "hi": {
            "dam_breed_localized": "जाफराबादी भैंस",
            "recommended_sire_localized": "उच्च-सूचकांक जाफराबादी या श्रेष्ठ मुर्रा वीर्य",
            "purpose": "उच्च शारीरिक भार और अति-समृद्ध 8% बटरफैट उत्पादन बनाए रखना",
            "expected_gain": "उच्च उपज डेयरी प्रसंस्करण के लिए बेहतर मिल्क सॉलिड्स",
            "inbreeding_caution": "सींगों से चोट से बचने के लिए संभोग/गर्भाधान बाड़े में पर्याप्त स्थान सुनिश्चित करें",
            "veterinary_tip": "बेहतर गर्भधारण दर के लिए ठंडे समय (रात 10:00 बजे से सुबह 6:00 बजे के बीच) कृत्रिम गर्भाधान कराएं।",
        },
    },
    "Local / Non-Descript Buffalo": {
        "kn": {
            "dam_breed_localized": "ಸ್ಥಳೀಯ ನಾಟಿ ಎಮ್ಮೆ",
            "recommended_sire_localized": "ಶುದ್ಧ ವಂಶಾವಳಿಯ ಮುರ್ರಾ ಕೋಣದ ವೀರ್ಯ",
            "purpose": "ಕಡಿಮೆ ಹಾಲು ನೀಡುವ ಸ್ಥಳೀಯ ಎಮ್ಮೆಗಳನ್ನು ಅಧಿಕ ಹಾಲು ನೀಡುವ ಮುರ್ರಾ ಮಾದರಿಯ ತಳಿಯಾಗಿ ಮೇಲ್ದರ್ಜೆಗೇರಿಸುವುದು",
            "expected_gain": "+100% ಹಾಲು ಉತ್ಪಾದನೆ ಹೆಚ್ಚಳ (ದಿನಕ್ಕೆ 4 ಲೀ ನಿಂದ 9–12 ಲೀ ವರೆಗೆ)",
            "inbreeding_caution": "ಕಡಿಮೆ ಸಂತಾನೋತ್ಪತ್ತಿ ಸಾಮರ್ಥ್ಯದ ಪ್ರಮಾಣೀಕರಿಸದ ಹಳ್ಳಿಯ ಕೋಣಗಳನ್ನು ತಪ್ಪಿಸಿ",
            "veterinary_tip": "ಸಂತಾನೋತ್ಪತ್ತಿ/AI ಗೂ ಮುನ್ನ ತಾಯಿಗೆ ಅಲ್ಬೆಂಡಜೋಲ್/ಫೆನ್‌ಬೆಂಡಜೋಲ್ ಜಂತುಹುಳು ನಾಶಕ ನೀಡಿ.",
        },
        "hi": {
            "dam_breed_localized": "स्थानीय / गैर-वर्गीकृत भैंस",
            "recommended_sire_localized": "प्रमाणित वंशावली मुर्रा भैंसा वीर्य",
            "purpose": "कम दूध देने वाली स्थानीय भैंसों को उच्च उत्पादन वाली मुर्रा-प्रकार नस्ल में सुधारना",
            "expected_gain": "+100% दूध उत्पादन वृद्धि (4 ली से बढ़कर 9–12 लीटर प्रतिदिन)",
            "inbreeding_caution": "कम प्रजनन क्षमता वाले गांव के अप्रमाणित भैंसों से बचें",
            "veterinary_tip": "प्रजनन/गर्भाधान से पहले भैंस को अल्बेंडाजोल या फेनबेंडाजोल से कृमिनाशन (डीवॉर्मिंग) अवश्य कराएं।",
        },
    },
}


def localize_sire_guide(row: dict, lang: str) -> dict:
    """Localize breeding & sire selection guide dict for kn/hi."""
    short = _short_lang(lang)
    out = dict(row)
    if short not in SUPPORTED_LOCALES:
        return out

    dam_breed = out.get("dam_breed")
    if isinstance(dam_breed, str) and dam_breed in _SIRE_GUIDES_I18N:
        trans = _SIRE_GUIDES_I18N[dam_breed].get(short, {})
        for field in (
            "dam_breed_localized",
            "recommended_sire_localized",
            "purpose",
            "expected_gain",
            "inbreeding_caution",
            "veterinary_tip",
        ):
            if field in trans:
                out[field] = trans[field]
    return out


# ============================================================================
# LIVESTOCK HEALTH PROTOCOLS & SEASONAL ALERTS (ALL 7 CONDITIONS)
# ============================================================================

_DISEASES_I18N: Dict[str, Dict[str, Dict[str, str]]] = {
    "sudden_milk_drop": {
        "kn": {
            "symptom_localized": "ಹಾಲು ಉತ್ಪಾದನೆಯಲ್ಲಿ ದಿಢೀರ್ ಕುಸಿತ (20%–50% ಇಳಿಕೆ)",
            "suspected_localized": "ರಹಸ್ಯ ಕೆಚ್ಚಲು ಬಾವು (ಸಬ್‌ಕ್ಲಿನಿಕಲ್ ಮಾಸ್ಟಿಟಿಸ್), ತೀವ್ರ ರುಮೆನ್ ಅಜೀರ್ಣ ಅಥವಾ ಉಷ್ಣತೆಯ ಒತ್ತಡ",
            "immediate_first_aid": (
                "1. ಪ್ರತಿ ಮೊಲೆಯಿಂದ ಹಾಲನ್ನು ಸ್ವಚ್ಛ ತಟ್ಟೆಗೆ ಹಿಂಡಿ ಪರೀಕ್ಷಿಸಿ; ಹಾಲಿನಲ್ಲಿ ಗಂಟು, ಹೆಪ್ಪು ಅಥವಾ ನೀರಿನಂಶವಿದೆಯೇ ನೋಡಿ.\n"
                "2. ಕ್ಲಿನಿಕಲ್ ಥರ್ಮಾಮೀಟರ್ ಬಳಸಿ ಗುದದ್ವಾರದ ತಾಪಮಾನ ಪರೀಕ್ಷಿಸಿ (ಸಾಮಾನ್ಯ: 101.5°F / 38.6°C).\n"
                "3. ತಾಪಮಾನ ಸಾಮಾನ್ಯವಾಗಿದ್ದು ಹೊಟ್ಟೆ ಚಲನೆ ನಿಧಾನವಾಗಿದ್ದರೆ, 100 ಗ್ರಾಂ ಯೀಸ್ಟ್ ಬೋಲಸ್ ಮತ್ತು 50 ಗ್ರಾಂ ಜೀರ್ಣಕಾರಿ ಟಾನಿಕ್ ನೀಡಿ.\n"
                "4. ಆಹಾರ ಬದಲಾವಣೆ ಅಥವಾ ಬೂಷ್ಟು ಹಿಡಿದ ಹುಲ್ಲು ಇದೆಯೇ ಪರಿಶೀಲಿಸಿ; ತಾಜಾ ಹಸಿರು ಮೇವು ಮತ್ತು ನೀರಿನಲ್ಲಿ ಎಲೆಕ್ಟ್ರೋಲೈಟ್ಸ್ ನೀಡಿ."
            ),
            "avoid_doing": "ಕೆಚ್ಚಲು ಬಾವು ಪರೀಕ್ಷಿಸದೆ ಮನಬಂದಂತೆ ಆಂಟಿಬಯೋಟಿಕ್ ಚುಚ್ಚುಮದ್ದು ನೀಡಬೇಡಿ; ಇದು ಹಾಲನ್ನು ಕಲುಷಿತಗೊಳಿಸಿ ಪ್ರತಿಜೀವಕ ನಿರೋಧಕತೆ ಉಂಟುಮಾಡುತ್ತದೆ.",
            "recommended_query": "ಹಸುವಿನಲ್ಲಿ ಹಾಲಿನ ಇಳುವರಿ ಇದ್ದಕ್ಕಿದ್ದಂತೆ ಅರ್ಧದಷ್ಟು ಕಡಿಮೆಯಾಗಿದೆ, ಏನು ಮಾಡಬೇಕು?",
        },
        "hi": {
            "symptom_localized": "दूध उत्पादन में अचानक गिरावट (20%–50% कमी)",
            "suspected_localized": "अव्यक्त थनैला (सबक्लिनिकल मैस्टाइटिस), तीव्र रूमेन एसिडोसिस या ताप तनाव",
            "immediate_first_aid": (
                "1. चारों थनों से थोड़ा दूध साफ प्लेट में निकालकर जांचें; फटे कण, थक्के या पानी जैसा दूध तो नहीं है देखें।\n"
                "2. थर्मामीटर से मलाशय तापमान जांचें (सामान्य: 101.5°F / 38.6°C)।\n"
                "3. यदि तापमान सामान्य है पर जुगाली/पाचन सुस्त है, तो 100 ग्राम यीस्ट बोलस और 50 ग्राम पाचक टॉनिक दें।\n"
                "4. दाने-चारे में बदलाव या फफूंद लगा भूसा जांचें; ताजा हरा चारा और पानी में इलेक्ट्रोलाइट्स दें।"
            ),
            "avoid_doing": "थनैला की जांच किए बिना मनमाने ढंग से एंटीबायोटिक इंजेक्शन न लगाएं, इससे दूध दूषित होता है और दवा प्रतिरोध बढ़ता है।",
            "recommended_query": "मेरी गाय का दूध अचानक आधा कम हो गया है, अभी क्या उपाय करूं?",
        },
    },
    "high_fever": {
        "kn": {
            "symptom_localized": "ತೀವ್ರ ಜ್ವರ ಮತ್ತು ನಡುಕ (>103.5°F)",
            "suspected_localized": "ಉಣ್ಣಿ ಜ್ವರ (ಥೈಲೇರಿಯಾಸಿಸ್ / ಬಬೇಸಿಯಾಸಿಸ್) ಅಥವಾ ಗಂಟಲುಬೇನೆ (HS)",
            "immediate_first_aid": (
                "1. ಉಷ್ಣಾಘಾತ ತಡೆಯಲು ತಲೆ, ಕುತ್ತಿಗೆ ಮತ್ತು ಬೆನ್ನುಮೂಳೆಯ ಮೇಲೆ ನಿರಂತರವಾಗಿ ತಣ್ಣೀರು ಒರೆಸಿ/ಹಾಕಿ.\n"
                "2. ಮೂತ್ರದ ಬಣ್ಣ ಪರೀಕ್ಷಿಸಿ: ಕಾಫಿ ಅಥವಾ ಕೆಂಪು ಬಣ್ಣವಿದ್ದರೆ ಬಬೇಸಿಯಾಸಿಸ್ ಶಂಕೆ; 6 ಗಂಟೆಯೊಳಗೆ ಪಶುವೈದ್ಯರಿಂದ ಪರಾವಲಂಬಿ ನಾಶಕ ಚುಚ್ಚುಮದ್ದು (Diminazene) ಅಗತ್ಯ!\n"
                "3. ನೋವು ಮತ್ತು ಜ್ವರದಿಂದ ತಕ್ಷಣದ ಉಪಶಮನಕ್ಕೆ ಮೆಲಾಕ್ಸಿಕ್ಯಾಮ್ / ಪ್ಯಾರಾಸಿಟಮಾಲ್ ಪಶುವೈದ್ಯಕೀಯ ಬೋಲಸ್ (ದೊಡ್ಡ ರಾಸುಗಳಿಗೆ 2 ರಿಂದ 3 ಬೋಲಸ್) ನೀಡಿ.\n"
                "4. ತಕ್ಷಣ ಕರ್ನಾಟಕ ಪಶು ಸಂಜೀವಿನಿ 24/7 ಸಂಚಾರಿ ಪಶು ಚಿಕಿತ್ಸಾ ಉಚಿತ ಸಹಾಯವಾಣಿ (1962) ಗೆ ಕರೆ ಮಾಡಿ."
            ),
            "avoid_doing": "ಪಶುವೈದ್ಯರು ಬರುವುದನ್ನು ವಿಳಂಬ ಮಾಡಬೇಡಿ. ರಕ್ತ ಪರಾವಲಂಬಿ ರೋಗಗಳು ಕೆಂಪು ರಕ್ತಕಣಗಳನ್ನು ನಾಶಪಡಿಸಿ 24–36 ಗಂಟೆಯೊಳಗೆ ಪ್ರಾಣಾಪಾಯ ತರಬಹುದು.",
            "recommended_query": "ಹಸುವಿಗೆ 104 ಡಿಗ್ರಿ ತೀವ್ರ ಜ್ವರವಿದೆ, ಕಾಫಿ ಬಣ್ಣದ ಮೂತ್ರ ಹೋಗುತ್ತಿದೆ, ತುರ್ತು ಚಿಕಿತ್ಸೆ ಏನು?",
        },
        "hi": {
            "symptom_localized": "तेज बुखार और कंपकंपी (>103.5°F)",
            "suspected_localized": "किलनी बुखार (थाइलेरियोसिस / बेबेसियोसिस) या गलघोंटू (HS)",
            "immediate_first_aid": (
                "1. लू या दौरे से बचाने के लिए सिर, गर्दन और पीठ पर लगातार ठंडे पानी से पट्टी/भिगोना करें।\n"
                "2. पेशाब का रंग देखें: यदि कॉफी या लाल रंग का है, तो बेबेसियोसिस की आशंका है; 6 घंटे के भीतर पशु चिकित्सक से परजीवी-रोधी इंजेक्शन (Diminazene) लगवाएं!\n"
                "3. दर्द और बुखार से तुरंत राहत के लिए मेलॉक्सिकैम / पैरासिटामोल पशु बोलस (वयस्क मवेशी को 2 से 3 बोलस) दें।\n"
                "4. तुरंत कर्नाटक पशु संजीवनी 24/7 मोबाइल वेटरनरी टोल-फ्री एम्बुलेंस (1962) पर कॉल करें।"
            ),
            "avoid_doing": "पशु चिकित्सक को बुलाने में देरी न करें। रक्त प्रोटोजोआ रोग लाल रक्त कणिकाओं को नष्ट कर 24–36 घंटे में जानलेवा हो सकते हैं।",
            "recommended_query": "गाय को 104 डिग्री तेज बुखार है और कॉफी के रंग का पेशाब हो रहा है, तुरंत क्या इलाज करें?",
        },
    },
    "severe_bloating": {
        "kn": {
            "symptom_localized": "ತೀವ್ರ ಹೊಟ್ಟೆ ಉಬ್ಬರ / ಎಡಭಾಗದ ಹೊಟ್ಟೆ ಊದಿಕೊಳ್ಳುವುದು (ಟಿಂಪಾನೈಟಿಸ್)",
            "suspected_localized": "ಹಸಿರು ದ್ವಿದಳ ಧಾನ್ಯ ಮೇವು ಹೆಚ್ಚಾಗಿ ತಿನ್ನುವುದರಿಂದ ಉಂಟಾದ ನೊರೆ ಹೊಟ್ಟೆ ಉಬ್ಬರ ಅಥವಾ ಅನ್ನನಾಳ ತಡೆ",
            "immediate_first_aid": (
                "1. ಶ್ವಾಸಕೋಶದ ಒತ್ತಡ ಕಡಿಮೆ ಮಾಡಲು ಪ್ರಾಣಿಯನ್ನು ನಿಲ್ಲಿಸಿ, ಮುಂಗಾಲುಗಳನ್ನು 6 ಇಂಚು ಎತ್ತರದ ದಿಬ್ಬ ಅಥವಾ ಇಳಿಜಾರಿನ ಮೇಲೆ ಇರಿಸಿ.\n"
                "2. ನಿರಂತರ ಜಗಿಯುವಿಕೆ ಮತ್ತು ತೇಗು ಬರಲು 1 ಇಂಚು ದಪ್ಪದ ಮರದ ತುಂಡನ್ನು ಬಾಯಲ್ಲಿಟ್ಟು ಕೊಂಬುಗಳ ಹಿಂದೆ ಹಗ್ಗದಿಂದ ಕಟ್ಟಿ.\n"
                "3. ನೊರೆ ಒಡೆಯಲು 200 ಮಿಲಿ ಅಡುಗೆ ಎಣ್ಣೆ (ಶೇಂಗಾ, ಎಳ್ಳು ಅಥವಾ ಅಗಸೆ ಎಣ್ಣೆ) ಜೊತೆ 20 ಮಿಲಿ ಟರ್ಪೆಂಟೈನ್ ಎಣ್ಣೆ ಮಿಶ್ರಣ ಮಾಡಿ ಕುಡಿಸಿ.\n"
                "4. ಪ್ರಾಣಿ ನಾಲಿಗೆ ಹೊರಹಾಕಿ ನರಳುತ್ತಾ ಉಸಿರಾಡಲು ಕಷ್ಟಪಡುತ್ತಿದ್ದರೆ ತಕ್ಷಣ ಟ್ರೋಕಾರ್ ಕ್ಯಾನುಲಾ ಚುಚ್ಚಲು ಪಶುವೈದ್ಯರನ್ನು ಕರೆಸಿ."
            ),
            "avoid_doing": "ಪ್ರಾಣಿಯನ್ನು ಕೆಳಗೆ ಮಲಗಲು ಬಿಡಬೇಡಿ; ಹೊಟ್ಟೆಯ ಒತ್ತಡ ಶ್ವಾಸಕೋಶದ ಮೇಲೆ ಬಿದ್ದು ಕೆಲವೇ ನಿಮಿಷಗಳಲ್ಲಿ ಉಸಿರುಗಟ್ಟಿ ಸಾಯಬಹುದು.",
            "recommended_query": "ಹಸುವಿನ ಎಡ ಹೊಟ್ಟೆ ಡ್ರಮ್ ತರಹ ಊದಿಕೊಂಡಿದೆ ಮತ್ತು ಉಸಿರಾಟಕ್ಕೆ ಕಷ್ಟಪಡುತ್ತಿದೆ, ತುರ್ತು ಮನೆಮದ್ದು ಏನು?",
        },
        "hi": {
            "symptom_localized": "गंभीर अफारा / बायां पेट फूलना (टिम्पेनाइटिस)",
            "suspected_localized": "अधिक रसीला दलहनी चारा खाने से झागदार अफारा या आहार नली में अवरोध",
            "immediate_first_aid": (
                "1. फेफड़ों का दबाव कम करने के लिए पशु को खड़ा रखें और आगे के पैर 6 इंच ऊंचे टीले या ढलान पर रखें।\n"
                "2. लगातार चबाने और डकार आने के लिए 1 इंच मोटी लकड़ी की डंडी मुंह में रखकर सींगों के पीछे रस्सी से बांधें।\n"
                "3. झाग तोड़ने के लिए 200 मिली मीठा खाद्य तेल (मूंगफली, तिल या अलसी तेल) में 20 मिली तारपीन का तेल मिलाकर पिलाएं।\n"
                "4. यदि पशु जीभ निकालकर हांफ रहा है और कराह रहा है, तो तुरंत ट्रोकार कैनुला लगाने के लिए पशु चिकित्सक को बुलाएं।"
            ),
            "avoid_doing": "पशु को लेटने न दें, क्योंकि रूमेन का दबाव डायाफ्राम पर पड़ने से कुछ ही मिनटों में दम घुट सकता है।",
            "recommended_query": "गाय का बायां पेट ढोल की तरह फूल गया है और सांस लेने में दिक्कत हो रही है, तुरंत घरेलू उपाय क्या है?",
        },
    },
    "loss_of_appetite": {
        "kn": {
            "symptom_localized": "ಮೇವು ತಿನ್ನದಿರುವುದು / ಹಸಿವು ಇಲ್ಲದಿರುವುದು ಮತ್ತು ಮೆಲುಕು ಹಾಕದಿರುವುದು",
            "suspected_localized": "ರುಮೆನ್ ಆಸಿಡೋಸಿಸ್ (ಹೊಟ್ಟೆ ಹುಳಿ), ಕೀಟೋಸಿಸ್ ಅಥವಾ ಸಾಮಾನ್ಯ ಅಜೀರ್ಣ",
            "immediate_first_aid": (
                "1. 24 ಗಂಟೆಗಳ ಕಾಲ ಎಲ್ಲಾ ಧಾನ್ಯ, ಅಕ್ಕಿ ಗಂಜಿ ಮತ್ತು ವಾಣಿಜ್ಯ ಪೆಲೆಟ್ ದಾಣಿ ನೀಡುವುದನ್ನು ತಕ್ಷಣ ನಿಲ್ಲಿಸಿ.\n"
                "2. ಲ್ಯಾಕ್ಟಿಕ್ ಆಮ್ಲವನ್ನು ತಟಸ್ಥಗೊಳಿಸಲು 1 ಲೀಟರ್ ಉಗುರುಬೆಚ್ಚಗಿನ ನೀರಿನಲ್ಲಿ 100 ಗ್ರಾಂ ಅಡುಗೆ ಸೋಡಾ (ಸೋಡಿಯಂ ಬೈಕಾರ್ಬೋನೇಟ್) ಕರಗಿಸಿ ಕುಡಿಸಿ.\n"
                "3. ಗಿಡಮೂಲಿಕೆ ಜೀರ್ಣಕಾರಿ ಮಿಶ್ರಣ ತಯಾರಿಸಿ ತಿನ್ನಿಸಿ: 50 ಗ್ರಾಂ ಶುಂಠಿ + 50 ಗ್ರಾಂ ಬೆಳ್ಳುಳ್ಳಿ + 20 ಗ್ರಾಂ ಕಾಳುಮೆಣಸು + 50 ಗ್ರಾಂ ಬೆಲ್ಲ.\n"
                "4. ಸ್ವಲ್ಪ ಬಾಡಿದ ಮೃದು ಹಸಿರು ಮೇವನ್ನು ಸ್ವಲ್ಪ ಸ್ವಲ್ಪವಾಗಿ ಹಾಗೂ ಶುದ್ಧ ಕುಡಿಯುವ ನೀರನ್ನು ನೀಡಿ."
            ),
            "avoid_doing": "ಧಾನ್ಯದ ಹಿಟ್ಟು ಅಥವಾ ಸಿಹಿ ಗಂಜಿಯನ್ನು ಬಲವಂತವಾಗಿ ಕುಡಿಸಬೇಡಿ; ಇದು ಹೊಟ್ಟೆಯಲ್ಲಿ ಆಮ್ಲೀಯತೆಯನ್ನು ಇನ್ನಷ್ಟು ಹೆಚ್ಚಿಸುತ್ತದೆ.",
            "recommended_query": "ಹಸು ಎರಡು ದಿನದಿಂದ ಮೇವು ತಿನ್ನುತ್ತಿಲ್ಲ ಮತ್ತು ಮೆಲಕು ಹಾಕುತ್ತಿಲ್ಲ, ಜೀರ್ಣಶಕ್ತಿ ಹೆಚ್ಚಿಸಲು ಏನು ಮಾಡಬೇಕು?",
        },
        "hi": {
            "symptom_localized": "भूख न लगना / चारा छोड़ देना और जुगाली बंद होना",
            "suspected_localized": "रूमेन एसिडोसिस, कीटोसिस या साधारण अपच",
            "immediate_first_aid": (
                "1. 24 घंटे के लिए सभी अनाज, चावल का मांड और व्यावसायिक पैलेट दाना देना बंद कर दें।\n"
                "2. लैक्टिक एसिड को शांत करने के लिए 1 लीटर गुनगुने पानी में 100 ग्राम मीठा सोडा (सोडियम बाइकार्बोनेट) घोलकर पिलाएं।\n"
                "3. हर्बल पाचक पेस्ट तैयार कर खिलाएं: 50 ग्राम अदरक + 50 ग्राम लहसुन + 20 ग्राम काली मिर्च + 50 ग्राम गुड़।\n"
                "4. हल्का मुरझाया हुआ मुलायम हरा चारा थोड़ी-थोड़ी मात्रा में और साफ पीने का पानी दें।"
            ),
            "avoid_doing": "अनाज का आटा या मीठा मांड जबरदस्ती न पिलाएं, इससे रूमेन में किण्वन एसिडोसिस और बढ़ जाएगा।",
            "recommended_query": "गाय दो दिन से चारा नहीं खा रही है और जुगाली भी नहीं कर रही है, पाचन ठीक करने के लिए क्या करें?",
        },
    },
    "mastitis_signs": {
        "kn": {
            "symptom_localized": "ಕೆಚ್ಚಲು ಬಾವು ಲಕ್ಷಣಗಳು / ಬಿಸಿಯಾದ ಊದಿಕೊಂಡ ಕೆಚ್ಚಲು ಮತ್ತು ನೀರು ಅಥವಾ ಗಂಟು ಹಾಲು",
            "suspected_localized": "ತೀವ್ರ ಕ್ಲಿನಿಕಲ್ ಮಾಸ್ಟಿಟಿಸ್ (ಬ್ಯಾಕ್ಟೀರಿಯಾ ಸ್ಟ್ರೆಪ್ಟೋಕಾಕಸ್ / ಇ. ಕೋಲಿ ಸೋಂಕು)",
            "immediate_first_aid": (
                "1. ಸೋಂಕಿತ ಮೊಲೆಯ ಹಾಲನ್ನು ಪ್ರತಿ 2 ಗಂಟೆಗೊಮ್ಮೆ ಪ್ರತ್ಯೇಕ ಪಾತ್ರೆಗೆ ಸಂಪೂರ್ಣವಾಗಿ ಹಿಂಡಿ ತೆಗೆದು ಸುರಕ್ಷಿತವಾಗಿ ಮಣ್ಣಿನಲ್ಲಿ ಹೂತುಹಾಕಿ.\n"
                "2. ಉರಿಯೂತ ಕಡಿಮೆ ಮಾಡಲು ಊದಿಕೊಂಡ ಭಾಗದ ಮೇಲೆ ತಣ್ಣನೆಯ ಐಸ್ ಪ್ಯಾಕ್ ಅಥವಾ ಲೋಳೆಸರ (ಅಲೋವೆರಾ) + ಅರಿಶಿನ ಪೇಸ್ಟ್ ಹಚ್ಚಿ.\n"
                "3. ಸೋಂಕು ಹರಡದಂತೆ ತಡೆಯಲು ಯಾವಾಗಲೂ ಮೊದಲು ಆರೋಗ್ಯಕರ ಮೂರು ಮೊಲೆಗಳನ್ನು ಕರೆದು, ಕೊನೆಯಲ್ಲಿ ಬಾಧಿತ ಮೊಲೆಯನ್ನು ಕರೆಯಿರಿ.\n"
                "4. ಮೊಲೆಯನ್ನು ಉಳಿಸಿಕೊಳ್ಳಲು 12 ಗಂಟೆಯೊಳಗೆ ಕೆಚ್ಚಲಿನ ಒಳಗಿನ ಔಷಧಿ ಮತ್ತು ಉರಿಯೂತ ನಿವಾರಕ ಚುಚ್ಚುಮದ್ದಿಗಾಗಿ ಪಶುವೈದ್ಯರನ್ನು ಕರೆಸಿ."
            ),
            "avoid_doing": "ಬಾಧಿತ ಮೊಲೆಯ ಒಳಗೆ ಹಾಲು ಉಳಿಯಲು ಬಿಡಬೇಡಿ. ಅಪೂರ್ಣವಾಗಿ ಹಾಲು ಹಿಂಡುವುದು ಬ್ಯಾಕ್ಟೀರಿಯಾ ಬೆಳವಣಿಗೆಗೆ ಕಾರಣವಾಗುತ್ತದೆ.",
            "recommended_query": "ಹಸುವಿನ ಕೆಚ್ಚಲು ಊದಿಕೊಂಡು ಬಿಸಿಯಾಗಿದೆ, ಹಾಲಿನಲ್ಲಿ ಗಂಟು ಬರುತ್ತಿದೆ, ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ ಏನು?",
        },
        "hi": {
            "symptom_localized": "थनैला के लक्षण / गर्म, सूजा हुआ थन और पानी या थक्केदार दूध",
            "suspected_localized": "तीव्र क्लिनिकल मैस्टाइटिस (स्ट्रेप्टोकोकस / ई. कोलाई जीवाणु संक्रमण)",
            "immediate_first_aid": (
                "1. संक्रमित थन का पूरा दूध हर 2 घंटे में अलग बर्तन में निकालकर सुरक्षित गड्ढे में दबा दें/नष्ट करें।\n"
                "2. सूजन कम करने के लिए सूजे हुए थन पर ठंडी बर्फ की सिकाई या एलोवेरा + हल्दी का लेप लगाएं।\n"
                "3. संक्रमण फैलने से रोकने के लिए हमेशा पहले स्वस्थ तीनों थनों की दुहाई करें और प्रभावित थन को सबसे अंत में दुहें।\n"
                "4. थन बचाने के लिए 12 घंटे के भीतर इंट्रामैमरी ट्यूब और सूजन-रोधी इंजेक्शन हेतु पशु चिकित्सक को बुलाएं।"
            ),
            "avoid_doing": "प्रभावित थन के भीतर बचा हुआ दूध न छोड़ें। अधूरी दुहाई जीवाणु बढ़ने का माध्यम बन जाती है।",
            "recommended_query": "गाय का थन सूजकर गर्म हो गया है और दूध में थक्के आ रहे हैं, प्राथमिक उपचार क्या करूं?",
        },
    },
    "lameness_limping": {
        "kn": {
            "symptom_localized": "ಕುಂಟುವುದು / ಗೊರಸಿನಲ್ಲಿ ನೋವು ಮತ್ತು ಕಾಲಿನ ಮೇಲೆ ಭಾರ ಹಾಕಲು ಆಗದಿರುವುದು",
            "suspected_localized": "ಗೊರಸು ಕೊಳೆತ (ಫುಟ್ ರಾಟ್), ಗೊರಸು ನಡುವಿನ ಚರ್ಮದ ಸೋಂಕು ಅಥವಾ ಮುಳ್ಳು/ಕಲ್ಲು ಚುಚ್ಚಿರುವಿಕೆ",
            "immediate_first_aid": (
                "1. ಕಾಲನ್ನು ಎತ್ತಿ ಶುದ್ಧ ನೀರಿನಿಂದ ಗೊರಸನ್ನು ಚೆನ್ನಾಗಿ ತೊಳೆಯಿರಿ; ಗೊರಸುಗಳ ನಡುವಿನ ಸೀಳಿನಲ್ಲಿ ಕಲ್ಲು, ತಂತಿ ಅಥವಾ ಮುಳ್ಳು ಇದೆಯೇ ಪರಿಶೀಲಿಸಿ.\n"
                "2. ಗಾಳಿರಹಿತ ಬ್ಯಾಕ್ಟೀರಿಯಾಗಳನ್ನು ನಾಶಪಡಿಸಲು ಮೃದು ಪೊಟ್ಯಾಸಿಯಮ್ ಪರ್ಮಾಂಗನೇಟ್ (1:1000 ಗುಲಾಬಿ ದ್ರಾವಣ) ನಿಂದ ಗಾಯವನ್ನು ತೊಳೆಯಿರಿ.\n"
                "3. ಪೊವಿಡೋನ್-ಅಯೋಡಿನ್ ಮುಲಾಮನ್ನು ಜಿಂಕ್ ಆಕ್ಸೈಡ್ ಪುಡಿಯೊಂದಿಗೆ ಮಿಶ್ರಣ ಮಾಡಿ ಹಚ್ಚಿ ಮತ್ತು ಹಗುರವಾಗಿ ಗಾಜ್ ಬಟ್ಟೆ ಸುತ್ತಿ.\n"
                "4. ಪ್ರಾಣಿಯನ್ನು ಕೆಸರು ಮತ್ತು ಗೊಬ್ಬರದ ನೀರಿನಿಂದ ದೂರವಿಟ್ಟು ಒಣ, ಸ್ವಚ್ಛ ಮರಳಿನ ಹಾಸಿಗೆ ಅಥವಾ ರಬ್ಬರ್ ಮ್ಯಾಟ್ ಇರುವ ಕೊಟ್ಟಿಗೆಗೆ ಸ್ಥಳಾಂತರಿಸಿ."
            ),
            "avoid_doing": "ಮೂತ್ರ ಮತ್ತು ಸಗಣಿ ಗೊರಸು ಕೊಳೆಯುವುದನ್ನು ವೇಗಗೊಳಿಸುವುದರಿಂದ ಪ್ರಾಣಿಯನ್ನು ಕೆಸರು ಅಥವಾ ಒದ್ದೆ ಕಾಂಕ್ರೀಟ್ ನೆಲದ ಮೇಲೆ ಕಟ್ಟಬೇಡಿ.",
            "recommended_query": "ಹಸು ಕಾಲಲ್ಲಿ ಕುಂಟುತ್ತಿದೆ ಮತ್ತು ಗೊರಸಿನ ನಡುವೆ ಕೊಳೆತು ವಾಸನೆ ಬರುತ್ತಿದೆ, ಏನು ಹಚ್ಚಬೇಕು?",
        },
        "hi": {
            "symptom_localized": "लंगड़ापन / खुर में दर्द और पैर पर वजन न रख पाना",
            "suspected_localized": "खुर सड़न (फुट रॉट), खुरों के बीच त्वचा संक्रमण या कील/कांटा चुभना",
            "immediate_first_aid": (
                "1. पैर उठाकर खुर को साफ पानी से अच्छी तरह धोएं; खुरों के बीच की दरार में पत्थर, तार या कांटा फंसे होने की जांच करें।\n"
                "2. एनारोबिक जीवाणु समाप्त करने के लिए हल्के पोटैशियम परमैंगनेट (1:1000 गुलाबी घोल) से घाव धोएं।\n"
                "3. पोविडोन-आयोडीन मरहम में जिंक ऑक्साइड पाउडर मिलाकर लगाएं और हल्की पट्टी बांध दें।\n"
                "4. पशु को कीचड़ और गंदगी से दूर सूखे, साफ रेत या रबर मैट वाले बाड़े में रखें।"
            ),
            "avoid_doing": "पशु को कीचड़ या गीले कंक्रीट पर न बांधें, जहां गोबर और पेशाब से खुर सड़न तेजी से बढ़ती है।",
            "recommended_query": "गाय पैर से लंगड़ा रही है और खुर के बीच सड़न व बदबू आ रही है, कौन सी दवा लगाएं?",
        },
    },
    "restlessness_bellowing": {
        "kn": {
            "symptom_localized": "ಅಸ್ವಸ್ಥತೆ ಮತ್ತು ನಿರಂತರ ಕೂಗಾಟ / ಬಾಲ ಬಡಿಯುವುದು ಹಾಗೂ ಹೊಟ್ಟೆ ನೋವು (ಕೋಲಿಕ್)",
            "suspected_localized": "ಮದೆಯ ಅವಧಿ (ಹೀಟ್), ಹೊಟ್ಟೆ ಸೆಳೆತದ ನೋವು ಅಥವಾ ತೀವ್ರ ಉಣ್ಣಿ ಕಿರಿಕಿರಿ",
            "immediate_first_aid": (
                "1. ಜನನಾಂಗದಲ್ಲಿ ಪಾರದರ್ಶಕ, ಗಾಜಿನಂತೆ ಎಳೆಯುವ ಲೋಳೆ ಸ್ರಾವ ಮತ್ತು ಊತ ಇದೆಯೇ ಪರಿಶೀಲಿಸಿ — ಇದ್ದರೆ ಹಸು ಮದೆಯಲ್ಲಿದೆ!\n"
                "2. ಮದೆಯಲ್ಲಿದ್ದರೆ 10–12 ಗಂಟೆಗಳ ನಂತರ ಕೃತಕ ಗರ್ಭಧಾರಣೆ (AI) ಮಾಡಿಸಿ (ಬೆಳಗಿನ ಮದೆ -> ಸಂಜೆ AI; ಸಂಜೆಯ ಮದೆ -> ಬೆಳಿಗ್ಗೆ AI).\n"
                "3. ಪ್ರಾಣಿ ಹೊಟ್ಟೆಗೆ ಒದೆಯುತ್ತಿದ್ದರೆ, ಪದೇ ಪದೇ ಮಲಗಿ ಏಳುತ್ತಿದ್ದರೆ (ಕೋಲಿಕ್): ಕರುಳು ತಡೆ ಅಥವಾ ತಿರುಚುವಿಕೆ ಇದೆಯೇ ಪರೀಕ್ಷಿಸಿ.\n"
                "4. ಬೆಚ್ಚಗಿನ ವಾತಹರ ಮಿಶ್ರಣ (ಓಮ 20 ಗ್ರಾಂ + ಇಂಗು 5 ಗ್ರಾಂ + ಬೆಲ್ಲ 50 ಗ್ರಾಂ) ಕುಡಿಸಿ ಮತ್ತು ಪ್ರಾಣಿಯನ್ನು 15 ನಿಮಿಷ ನಿಧಾನವಾಗಿ ನಡೆಸಾಡಿ."
            ),
            "avoid_doing": "ಹೊಟ್ಟೆ ಸೆಳೆತದ ನೋವಿದ್ದರೆ ಪ್ರಾಣಿಯನ್ನು ಬಿಗಿಯಾಗಿ ಕಟ್ಟಿಹಾಕಬೇಡಿ; ಆರಾಮವಾಗಿ ಓಡಾಡಲು ಬಿಡಿ.",
            "recommended_query": "ಹಸು ನಿರಂತರವಾಗಿ ಅರಚುತ್ತಿದೆ, ಬಾಲ ಬಡಿಯುತ್ತಿದೆ ಮತ್ತು ಮದೆಯಲ್ಲಿದೆಯೇ ಎಂದು ತಿಳಿಯುವುದು ಹೇಗೆ?",
        },
        "hi": {
            "symptom_localized": "बेचैनी और लगातार रंभाना / पूंछ पटकना व पेट दर्द (कॉलिक)",
            "suspected_localized": "मद काल (हीट), ऐंठन वाला पेट दर्द या अत्यधिक किलनी जलन",
            "immediate_first_aid": (
                "1. योनि द्वार पर साफ, कांच जैसा लसलसा तारदार स्राव और सूजन जांचें — यदि मौजूद है, तो पशु हीट में है!\n"
                "2. हीट में होने पर 10–12 घंटे बाद कृत्रिम गर्भाधान (AI) कराएं (सुबह की हीट -> शाम को AI; शाम की हीट -> सुबह AI)।\n"
                "3. यदि पशु पेट पर लात मार रहा है या बार-बार बैठ-उठ रहा है (कॉलिक): आंत में रुकावट या मरोड़ की जांच कराएं।\n"
                "4. गुनगुना पाचक मिश्रण (अजवाइन 20 ग्राम + हींग 5 ग्राम + गुड़ 50 ग्राम) पिलाएं और 15 मिनट धीरे-धीरे टहलाएं।"
            ),
            "avoid_doing": "यदि पशु को पेट दर्द/ऐंठन हो रही हो तो उसे कसकर न बांधें; आराम से टहलने दें।",
            "recommended_query": "गाय लगातार रंभा रही है और पूंछ पटक रही है, कैसे पहचानें कि वह हीट में है या पेट दर्द है?",
        },
    },
}

_SEASONAL_ALERTS_I18N: Dict[str, Dict[str, str]] = {
    # Karnataka alerts
    "FMD (ಕಾಲುಬಾಯಿ ಜ್ವರ) booster dose": {
        "kn": "ಕಾಲುಬಾಯಿ ಜ್ವರ (FMD) ಬೂಸ್ಟರ್ ಲಸಿಕೆ",
        "hi": "खुरपका-मुंहपका (FMD) बूस्टर टीकाकरण",
    },
    "Anthrax vigilance in dry pasture regions": {
        "kn": "ಒಣ ಹುಲ್ಲುಗಾವಲು ಪ್ರದೇಶಗಳಲ್ಲಿ ಆಂಥ್ರಾಕ್ಸ್ (ನರಡಿ ರೋಗ) ಎಚ್ಚರಿಕೆ",
        "hi": "शुष्क चरागाह क्षेत्रों में एंथ्रेक्स (गिल्टी रोग) सतर्कता",
    },
    "Lumpy Skin Disease (ಚರ್ಮ ಗಂಟು ರೋಗ)": {
        "kn": "ಚರ್ಮ ಗಂಟು ರೋಗ (ಲಂಪಿ ಸ್ಕಿನ್ ಡಿಸೀಸ್) ಮುನ್ನೆಚ್ಚರಿಕೆ",
        "hi": "लम्पी स्किन डिजीज (गांठदार त्वचा रोग) सतर्कता",
    },
    "Summer heat stress cooling for HF cross": {
        "kn": "ಬೇಸಿಗೆಯಲ್ಲಿ ಎಚ್‌ಎಫ್ ಮಿಶ್ರತಳಿ ಹಸುಗಳಿಗೆ ತಂಪಾದ ವ್ಯವಸ್ಥೆ",
        "hi": "गर्मियों में एचएफ संकर गायों के लिए ठंडक व ताप तनाव प्रबंधन",
    },
    # Generic / default alerts
    "FMD biannual vaccination": {
        "kn": "ವರ್ಷಕ್ಕೆರಡು ಬಾರಿ ಕಾಲುಬಾಯಿ ಜ್ವರ (FMD) ಲಸಿಕೆ",
        "hi": "अर्धवार्षिक खुरपका-मुंहपका (FMD) टीकाकरण",
    },
    "HS & BQ monsoonal alerts": {
        "kn": "ಮಳೆಗಾಲದ ಗಂಟಲುಬೇನೆ (HS) ಮತ್ತು ಚಪ್ಪೆ ರೋಗ (BQ) ಎಚ್ಚರಿಕೆ",
        "hi": "मानसून में गलघोंटू (HS) और लंगड़ा बुखार (BQ) अलर्ट",
    },
    "Seasonal heat stress management": {
        "kn": "ಋತುಮಾನದ ಉಷ್ಣ ಒತ್ತಡ ನಿರ್ವಹಣೆ",
        "hi": "मौसमी ताप तनाव प्रबंधन",
    },
}


def localize_disease(row: dict, lang: str) -> dict:
    """Localize livestock disease / symptom protocol dict for kn/hi."""
    short = _short_lang(lang)
    out = dict(row)
    if short not in SUPPORTED_LOCALES:
        return out

    symptom_key = out.get("symptom_key")
    if isinstance(symptom_key, str) and symptom_key in _DISEASES_I18N:
        trans = _DISEASES_I18N[symptom_key].get(short, {})
        for field in (
            "symptom_localized",
            "suspected_localized",
            "immediate_first_aid",
            "avoid_doing",
            "recommended_query",
        ):
            if field in trans:
                out[field] = trans[field]

    alerts = out.get("state_seasonal_alerts")
    if isinstance(alerts, list):
        localized_alerts: List[str] = []
        for alert in alerts:
            if isinstance(alert, str) and alert in _SEASONAL_ALERTS_I18N:
                localized_alerts.append(_SEASONAL_ALERTS_I18N[alert].get(short, alert))
            else:
                localized_alerts.append(alert)
        out["state_seasonal_alerts"] = localized_alerts

    return out


# ============================================================================
# VETERINARY DOCTORS (ALL 8 SEEDED DOCTORS + FALLBACK)
# ============================================================================

_VET_DOCTORS_I18N: Dict[str, Dict[str, Dict[str, str]]] = {
    "Pashu Sanjeevini Mobile Veterinary Unit (Govt of Karnataka)": {
        "kn": {
            "name": "ಪಶು ಸಂಜೀವಿನಿ ಸಂಚಾರಿ ಪಶು ಚಿಕಿತ್ಸಾ ಘಟಕ (ಕರ್ನಾಟಕ ಸರ್ಕಾರ)",
            "specialization": "24x7 ಸಂಚಾರಿ ತುರ್ತು ICU, ಕರು ಹಾಕುವ ನೆರವು, ಹೊಟ್ಟೆ ಉಬ್ಬರ ಮತ್ತು ಹಾವು ಕಡಿತ ಚಿಕಿತ್ಸೆ",
            "location": "ಕರ್ನಾಟಕದ ಎಲ್ಲಾ ಜಿಲ್ಲೆಗಳು (ಉಚಿತ ಸಂಚಾರಿ ವ್ಯಾನ್)",
            "availability": "24/7 ತುರ್ತು ಉಚಿತ ಸಹಾಯವಾಣಿ ಸೇವೆ",
        },
        "hi": {
            "name": "पशु संजीवनी मोबाइल वेटरनरी यूनिट (कर्नाटक सरकार)",
            "specialization": "24x7 मोबाइल आपातकालीन ICU, प्रसव सहायता, अफारा और सर्पदंश उपचार",
            "location": "कर्नाटक के सभी जिले (टोल-फ्री मोबाइल वैन)",
            "availability": "24/7 आपातकालीन टोल-फ्री सेवा",
        },
    },
    "Dr. Raghavendra Kulkarni (BVSc & AH)": {
        "kn": {
            "name": "ಡಾ. ರಾಘವೇಂದ್ರ ಕುಲಕರ್ಣಿ (BVSc & AH)",
            "specialization": "ಹೈನು ರಾಸುಗಳ ಪ್ರಸೂತಿ, ಕೆಚ್ಚಲು ಬಾವು ಚಿಕಿತ್ಸೆ ಮತ್ತು ಅಧಿಕ ಇಳುವರಿ ಸಂತಾನೋತ್ಪತ್ತಿ ಆರೋಗ್ಯ",
            "location": "ಶಿವಮೊಗ್ಗ ತಾಲೂಕು ಪಶು ಆಸ್ಪತ್ರೆ",
            "availability": "ಸೋಮ–ಶನಿ ಬೆಳಿಗ್ಗೆ 9:00 – ಸಂಜೆ 6:30 (ರಾತ್ರಿ ತುರ್ತು ಕರೆ ಲಭ್ಯ)",
        },
        "hi": {
            "name": "डॉ. राघवेंद्र कुलकर्णी (BVSc & AH)",
            "specialization": "डेयरी पशु प्रसूति, थनैला उपचार एवं उच्च उत्पादन प्रजनन स्वास्थ्य",
            "location": "शिवमोग्गा तालुका पशु चिकित्सालय",
            "availability": "सोम–शनि सुबह 9:00 – शाम 6:30 (रात्रि आपातकाल ऑन-कॉल)",
        },
    },
    "Dr. Kavitha Gowda (MVSc Veterinary Medicine)": {
        "kn": {
            "name": "ಡಾ. ಕವಿತಾ ಗೌಡ (MVSc ಪಶುವೈದ್ಯಕೀಯ ಔಷಧ)",
            "specialization": "ಕಾಲುಬಾಯಿ/ಗಂಟಲುಬೇನೆ ಲಸಿಕೆ, ಕರುಗಳ ಭೇದಿ, ಉಣ್ಣಿ ಜ್ವರ (ಥೈಲೇರಿಯಾಸಿಸ್) ಮತ್ತು ಎಮ್ಮೆ ಆರೈಕೆ",
            "location": "ಹಾಸನ – ಚನ್ನರಾಯಪಟ್ಟಣ ಪಶು ಪಾಲಿಕ್ಲಿನಿಕ್",
            "availability": "ಸೋಮ–ಶನಿ ಬೆಳಿಗ್ಗೆ 8:30 – ಸಂಜೆ 5:30",
        },
        "hi": {
            "name": "डॉ. कविता गौड़ा (MVSc पशु चिकित्सा औषधि)",
            "specialization": "FMD/HS टीकाकरण, बछड़ों का दस्त, किलनी बुखार (थाइलेरियोसिस) एवं भैंस देखभाल",
            "location": "हासन – चन्नरायपट्टणा वेटरनरी पॉलीक्लिनिक",
            "availability": "सोम–शनि सुबह 8:30 – शाम 5:30",
        },
    },
    "Dr. Basavaraj Patil (BVSc)": {
        "kn": {
            "name": "ಡಾ. ಬಸವರಾಜ ಪಾಟೀಲ್ (BVSc)",
            "specialization": "ಮುರ್ರಾ ಎಮ್ಮೆ ಬಂಜೆತನ ನಿವಾರಣೆ, ರುಮೆನ್ ಶಸ್ತ್ರಚಿಕಿತ್ಸೆ ಮತ್ತು ಖನಿಜ ಕೊರತೆ ಚಿಕಿತ್ಸಾ ಕ್ರಮಗಳು",
            "location": "ಬೆಳಗಾವಿ – ಬೈಲಹೊಂಗಲ ರಸ್ತೆ",
            "availability": "ಪ್ರತಿದಿನ ಬೆಳಿಗ್ಗೆ 9:00 – ಸಂಜೆ 7:00",
        },
        "hi": {
            "name": "डॉ. बसवराज पाटिल (BVSc)",
            "specialization": "मुर्रा भैंस बांझपन उपचार, रूमेन सर्जरी एवं खनिज कमी प्रोटोकॉल",
            "location": "बेलगावी – बैलहोंगल रोड",
            "availability": "प्रतिदिन सुबह 9:00 – शाम 7:00",
        },
    },
    "Shivanna Gowda (Senior Paravet & AI Specialist)": {
        "kn": {
            "name": "ಶಿವಣ್ಣ ಗೌಡ (ಹಿರಿಯ ಪ್ಯಾರಾವೆಟ್ ಮತ್ತು ಕೃತಕ ಗರ್ಭಧಾರಣೆ ತಜ್ಞ)",
            "specialization": "ಕೃತಕ ಗರ್ಭಧಾರಣೆ (ಲಿಂಗ-ನಿರ್ಧಾರಿತ ವೀರ್ಯ), ಗರ್ಭ ಪರೀಕ್ಷೆ ಮತ್ತು ಜಂತುಹುಳು ನಿವಾರಣೆ",
            "location": "ಮದ್ದೂರು, ಮಂಡ್ಯ",
            "availability": "ಪ್ರತಿದಿನ ಬೆಳಿಗ್ಗೆ 6:00 – ರಾತ್ರಿ 8:00 (25 ಕಿಮೀ ವ್ಯಾಪ್ತಿಯಲ್ಲಿ ಫಾರ್ಮ್ ಭೇಟಿ)",
        },
        "hi": {
            "name": "शिवन्ना गौड़ा (वरिष्ठ पैरावेट एवं AI विशेषज्ञ)",
            "specialization": "कृत्रिम गर्भाधान (सेक्स्ड वीर्य), गर्भ जांच एवं कृमिनाशन (डीवॉर्मिंग)",
            "location": "मद्दूर, मंड्या",
            "availability": "प्रतिदिन सुबह 6:00 – रात 8:00 (25 किमी के भीतर फार्म विजिट)",
        },
    },
    "Puttaraju Shetty (Experienced Local Cow Doctor)": {
        "kn": {
            "name": "ಪುಟ್ಟರಾಜು ಶೆಟ್ಟಿ (ಅನುಭವಿ ಸ್ಥಳೀಯ ಪಶು ಚಿಕಿತ್ಸಕ)",
            "specialization": "ಹೊಟ್ಟೆ ಉಬ್ಬರ ಉಪಶಮನ, ಗೊರಸು ಕತ್ತರಿಸುವಿಕೆ, ಮಾಸು ಉಳಿದ ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ ಮತ್ತು ಗಿಡಮೂಲಿಕೆ ಆರೈಕೆ",
            "location": "ಸಿರಸಿ, ಉತ್ತರ ಕನ್ನಡ",
            "availability": "ಪ್ರತಿದಿನ ಬೆಳಿಗ್ಗೆ 6:30 – ಸಂಜೆ 7:30",
        },
        "hi": {
            "name": "पुट्टाराजु शेट्टी (अनुभवी स्थानीय गो-चिकित्सक)",
            "specialization": "अफारा राहत, खुर छंटाई, जेर अटकने पर प्राथमिक उपचार एवं हर्बल देखभाल",
            "location": "सिरसी, उत्तर कन्नड़",
            "availability": "प्रतिदिन सुबह 6:30 – शाम 7:30",
        },
    },
    "Nanjundaswamy K. (MPCS Dairy Paravet)": {
        "kn": {
            "name": "ನಂಜುಂಡಸ್ವಾಮಿ ಕೆ. (MPCS ಡೇರಿ ಪ್ಯಾರಾವೆಟ್)",
            "specialization": "ನಿಯಮಿತ ಲಸಿಕೆ, ಹಾಲು ಜ್ವರ ಕ್ಯಾಲ್ಸಿಯಂ ಡ್ರಿಪ್ ಮತ್ತು ಕೆಚ್ಚಲು ಸ್ವಚ್ಛತೆ ನಿರ್ವಹಣೆ",
            "location": "ಗುಬ್ಬಿ, ತುಮಕೂರು",
            "availability": "ಸೋಮ–ಭಾನು ಬೆಳಿಗ್ಗೆ 7:00 – ಸಂಜೆ 6:00",
        },
        "hi": {
            "name": "नंजुंडस्वामी के. (MPCS डेयरी पैरावेट)",
            "specialization": "नियमित टीकाकरण, मिल्क फीवर कैल्शियम ड्रिप एवं थन स्वच्छता प्रबंधन",
            "location": "गुब्बी, तुमकुरु",
            "availability": "सोम–रवि सुबह 7:00 – शाम 6:00",
        },
    },
    "Mallikarjunappa H. (Local Livestock Healer & AI Tech)": {
        "kn": {
            "name": "ಮಲ್ಲಿಕಾರ್ಜುನಪ್ಪ ಎಚ್. (ಸ್ಥಳೀಯ ಜಾನುವಾರು ಚಿಕಿತ್ಸಕ ಮತ್ತು AI ತಂತ್ರಜ್ಞ)",
            "specialization": "ಹಳ್ಳಿಕಾರ್ ಮತ್ತು ದೇಸಿ ಹಸು ಆರೈಕೆ, ಮದೆ ಗುರುತಿಸುವಿಕೆ ಹಾಗೂ ಮೇಕೆ/ಕುರಿ ಲಸಿಕೆ",
            "location": "ಹುಣಸೂರು, ಮೈಸೂರು",
            "availability": "ಪ್ರತಿದಿನ ಬೆಳಿಗ್ಗೆ 7:00 – ಸಂಜೆ 5:30",
        },
        "hi": {
            "name": "मल्लिकार्जुनप्पा एच. (स्थानीय पशु चिकित्सक एवं AI तकनीशियन)",
            "specialization": "हल्लीकर और देसी गाय देखभाल, मद पहचान एवं बकरी/भेड़ टीकाकरण",
            "location": "हुणसूर, मैसूरु",
            "availability": "प्रतिदिन सुबह 7:00 – शाम 5:30",
        },
    },
}

_AVAILABILITY_TOKENS: List[Tuple[str, Dict[str, str]]] = [
    ("Mon–Sat", {"kn": "ಸೋಮ–ಶನಿ", "hi": "सोम–शनि"}),
    ("Mon-Sat", {"kn": "ಸೋಮ–ಶನಿ", "hi": "सोम–शनि"}),
    ("Mon–Sun", {"kn": "ಸೋಮ–ಭಾನು", "hi": "सोम–रवि"}),
    ("Mon-Sun", {"kn": "ಸೋಮ–ಭಾನು", "hi": "सोम–रवि"}),
    ("Daily", {"kn": "ಪ್ರತಿದಿನ", "hi": "प्रतिदिन"}),
    ("24/7", {"kn": "24/7", "hi": "24/7"}),
]


def _match_doctor_entry(name: str) -> Optional[Dict[str, Dict[str, str]]]:
    if name in _VET_DOCTORS_I18N:
        return _VET_DOCTORS_I18N[name]
    clean = name.strip()
    for seeded_name, trans in _VET_DOCTORS_I18N.items():
        prefix = seeded_name.split("(")[0].strip()
        if clean == prefix or clean.startswith(seeded_name) or seeded_name.startswith(clean):
            return trans
    return None


def _localize_availability_fallback(avail: str, short: str) -> str:
    localized = avail
    for en_tok, trans in _AVAILABILITY_TOKENS:
        localized = re.sub(
            rf"(?<![A-Za-z]){re.escape(en_tok)}(?![A-Za-z])",
            trans[short],
            localized,
        )
    return localized


def localize_vet_doctor(row: dict, lang: str) -> dict:
    """Localize vet doctor dict for kn/hi while keeping doctor_type and phone canonical."""
    short = _short_lang(lang)
    out = dict(row)
    if short not in SUPPORTED_LOCALES:
        return out

    name = out.get("name")
    entry = _match_doctor_entry(name) if isinstance(name, str) and name else None
    if entry:
        trans = entry[short]
        for field in ("name", "specialization", "location", "availability"):
            if field in trans:
                out[field] = trans[field]
        return out

    loc = out.get("location")
    if isinstance(loc, str) and loc:
        out["location"] = localize_location_label(loc, short)

    avail = out.get("availability")
    if isinstance(avail, str) and avail:
        out["availability"] = _localize_availability_fallback(avail, short)

    return out


# ============================================================================
# CATTLE MARKETPLACE LISTINGS (SEEDED KARNATAKA LISTINGS + LOCATION FALLBACK)
# ============================================================================

_CATTLE_LISTINGS_I18N: Dict[str, Dict[str, Dict[str, str]]] = {
    "High-Yield HF Crossbred Cow (2nd Lactation, Female Calf)": {
        "kn": {
            "title": "ಅಧಿಕ ಹಾಲು ನೀಡುವ ಎಚ್‌ಎಫ್ ಮಿಶ್ರತಳಿ ಹಸು (2ನೇ ಕರು, ಹೆಣ್ಣು ಕರು ಸಹಿತ)",
            "description": "25 ದಿನಗಳ ಹಿಂದೆ ಆರೋಗ್ಯಕರ ಹೆಣ್ಣು ಕರುವಿಗೆ ಜನ್ಮ ನೀಡಿದೆ. ಶಾಂತ ಸ್ವಭಾವ, ಯಂತ್ರದಿಂದ ಹಾಲು ಕರೆಯಲು ತರಬೇತಿ ಪಡೆದಿದೆ, FMD ಮತ್ತು HS ಲಸಿಕೆ ಹಾಕಿಸಲಾಗಿದೆ.",
            "location": "ಚನ್ನರಾಯಪಟ್ಟಣ, ಹಾಸನ",
            "owner_name": "ರಮೇಶ್ ಗೌಡ",
        },
        "hi": {
            "title": "अधिक दूध देने वाली एचएफ संकर गाय (दूसरा ब्यांत, बछिया सहित)",
            "description": "25 दिन पहले स्वस्थ बछिया को जन्म दिया है। शांत स्वभाव, मशीन से दुहाई के लिए प्रशिक्षित, FMD और HS टीकाकरण पूरा।",
            "location": "चन्नरायपट्टणा, हासन",
            "owner_name": "रमेश गौड़ा",
        },
    },
    "Jersey Crossbred Dairy Cow (4.6% Fat, 1st Lactation)": {
        "kn": {
            "title": "ಜರ್ಸಿ ಮಿಶ್ರತಳಿ ಹೈನು ಹಸು (4.6% ಫ್ಯಾಟ್, 1ನೇ ಕರು)",
            "description": "ಮಧ್ಯಮ ಪ್ರಮಾಣದ ಮೇವು ತಿಂದು ಪ್ರತಿದಿನ ಸ್ಥಿರವಾಗಿ 15 ಲೀಟರ್ ಹಾಲು ನೀಡುವ ಕಡಿಮೆ ಗಾತ್ರದ, ಬಿಸಿಲು ತಾಳಿಕೊಳ್ಳುವ ಜರ್ಸಿ ಮಿಶ್ರತಳಿ ಹಸು.",
            "location": "ದೇವನಹಳ್ಳಿ, ಬೆಂಗಳೂರು ಗ್ರಾಮಾಂತರ",
            "owner_name": "ವೆಂಕಟೇಶ್ ಮೂರ್ತಿ",
        },
        "hi": {
            "title": "जर्सी संकर डेयरी गाय (4.6% फैट, पहला ब्यांत)",
            "description": "मध्यम चारे में रोज़ाना लगातार 15 लीटर दूध देने वाली सुगठित और गर्मी सहनशील जर्सी संकर गाय।",
            "location": "देवनहल्ली, बेंगलुरु ग्रामीण",
            "owner_name": "वेंकटेश मूर्ति",
        },
    },
    "Karnataka Hallikar Cow (Traditional Amritmahal/Hallikar Stock)": {
        "kn": {
            "title": "ಕರ್ನಾಟಕ ಹಳ್ಳಿಕಾರ್ ಹಸು (ಸಾಂಪ್ರದಾಯಿಕ ಅಮೃತಮಹಲ್/ಹಳ್ಳಿಕಾರ್ ತಳಿ)",
            "description": "ರೋಗ ನಿರೋಧಕ ಶಕ್ತಿ, ಬರ ಸಹಿಷ್ಣುತೆ ಮತ್ತು ಬಲಿಷ್ಠ ಕರು ಸಂತತಿಗೆ ಹೆಸರುವಾಸಿಯಾದ ಸುಂದರ ದೇಹರಚನೆಯ ಹಳ್ಳಿಕಾರ್ ಹಸು.",
            "location": "ಮದ್ದೂರು, ಮಂಡ್ಯ",
            "owner_name": "ಕೆಂಪೇಗೌಡ ಎಸ್.",
        },
        "hi": {
            "title": "कर्नाटक हल्लीकर गाय (पारंपरिक अमृतमहल/हल्लीकर वंश)",
            "description": "रोग प्रतिरोधक क्षमता, सूखा सहनशीलता और मजबूत संतान के लिए प्रसिद्ध सुडौल हल्लीकर गाय।",
            "location": "मद्दूर, मंड्या",
            "owner_name": "केम्पेगौड़ा एस.",
        },
    },
    "Jersey Crossbred Heifer (7 Months Pregnant)": {
        "kn": {
            "title": "ಜರ್ಸಿ ಮಿಶ್ರತಳಿ ಕಡಸು (7 ತಿಂಗಳ ಗರ್ಭಿಣಿ)",
            "description": "ದಿನಕ್ಕೆ 17 ಲೀಟರ್ ಹಾಲು ನೀಡುವ ತಾಯಿಯಿಂದ ಹುಟ್ಟಿದ ಬಲಿಷ್ಠ ಜರ್ಸಿ ಮಿಶ್ರತಳಿ ಕಡಸು; ಜಂತುಹುಳು ನಿವಾರಣೆ ಮತ್ತು ಲಸಿಕೆ ಹಾಕಿಸಲಾಗಿದೆ.",
            "location": "ನಂಜನಗೂಡು, ಮೈಸೂರು",
            "owner_name": "ಸಿದ್ದರಾಜು ಎಂ.",
        },
        "hi": {
            "title": "जर्सी संकर बछिया (7 महीने की गाभिन)",
            "description": "17 लीटर/दिन दूध देने वाली मां से जन्मी मजबूत कद-काठी की जर्सी क्रॉस बछिया; कृमिनाशन और टीकाकरण पूरा।",
            "location": "नंजनगुड, मैसूरु",
            "owner_name": "सिद्धराजू एम.",
        },
    },
    "Gir Female Calf (6 Months Old, Vaccinated)": {
        "kn": {
            "title": "ಗೀರ್ ಹೆಣ್ಣು ಕರು (6 ತಿಂಗಳು, ಲಸಿಕೆ ಹಾಕಿಸಲಾಗಿದೆ)",
            "description": "ನೈಸರ್ಗಿಕ ಮೇಯುವಿಕೆ ಮತ್ತು ತಾಯಿಯ ಹಾಲಿನಲ್ಲಿ ಬೆಳೆದ ಆರೋಗ್ಯಕರ ಕೆಂಪು ಚುಕ್ಕೆಗಳ ಗೀರ್ ಹೆಣ್ಣು ಕರು.",
            "location": "ತಿಪಟೂರು, ತುಮಕೂರು",
            "owner_name": "ಶಿವಕುಮಾರ್ ಬಿ.",
        },
        "hi": {
            "title": "गिर बछिया (6 महीने की, टीकाकृत)",
            "description": "प्राकृतिक चराई और मां के दूध पर पली-बढ़ी स्वस्थ लाल चितकबरी गिर बछिया।",
            "location": "तिपटूर, तुमकुरु",
            "owner_name": "शिवकुमार बी.",
        },
    },
    "Pure Murrah Buffalo — High 7.6% Fat Milk Yielder": {
        "kn": {
            "title": "ಶುದ್ಧ ಮುರ್ರಾ ಎಮ್ಮೆ — 7.6% ಅಧಿಕ ಕೊಬ್ಬಿನ ಹಾಲು ನೀಡುವ ಎಮ್ಮೆ",
            "description": "2ನೇ ಕರುವಿನಲ್ಲಿ ದಿನಕ್ಕೆ 14.5 ಲೀಟರ್ ಸಮೃದ್ಧ ಹಾಲು ನೀಡುವ ಗಾಢ ಕಪ್ಪು ಮುರ್ರಾ ಎಮ್ಮೆ; ನಂದಿನಿ ಸಂಘದಲ್ಲಿ ಲೀಟರ್‌ಗೆ ₹62 ದರ ಪಡೆಯುತ್ತಿದೆ.",
            "location": "ಗೋಕಾಕ್, ಬೆಳಗಾವಿ",
            "owner_name": "ಮಲ್ಲಪ್ಪ ಅಂಗಡಿ",
        },
        "hi": {
            "title": "शुद्ध मुर्रा भैंस — 7.6% उच्च फैट दूध देने वाली",
            "description": "दूसरे ब्यांत में 14.5 ली/दिन गाढ़ा दूध देने वाली जेट-काली मुर्रा भैंस; नंदिनी समिति में ₹62/ली कीमत मिल रही है।",
            "location": "गोकक, बेलगावी",
            "owner_name": "मल्लप्पा अंगड़ी",
        },
    },
    "Authentic Malnad Gidda Cow (A2 Milk, Hardy Native Breed)": {
        "kn": {
            "title": "ಅಸಲಿ ಮಲೆನಾಡು ಗಿಡ್ಡ ಹಸು (A2 ಹಾಲು, ಗಟ್ಟಿಮುಟ್ಟಾದ ದೇಸಿ ತಳಿ)",
            "description": "ಕರಾವಳಿ/ಮಲೆನಾಡಿನ ಭಾರಿ ಮಳೆಗೆ ಹೊಂದಿಕೊಂಡ ಶೂನ್ಯ-ನಿರ್ವಹಣೆಯ ದೇಸಿ ಮಲೆನಾಡು ಗಿಡ್ಡ; ಅಧಿಕ ರೋಗನಿರೋಧಕ ಶಕ್ತಿಯ A2 ಹಾಲು.",
            "location": "ಸಿರಸಿ, ಉತ್ತರ ಕನ್ನಡ",
            "owner_name": "ಗಣಪತಿ ಹೆಗಡೆ",
        },
        "hi": {
            "title": "असली मलनाड गिड्डा गाय (A2 दूध, मजबूत स्वदेशी नस्ल)",
            "description": "तटीय/मलनाड की भारी बारिश के अनुकूल शून्य-देखभाल स्वदेशी मलनाड गिड्डा; उच्च रोग प्रतिरोधक A2 दूध।",
            "location": "सिरसी, उत्तर कन्नड़",
            "owner_name": "गणपति हेगड़े",
        },
    },
    "Purebred Gir Cow with Male Calf (Saurashtra Lineage)": {
        "kn": {
            "title": "ಗಂಡು ಕರುವಿನೊಂದಿಗೆ ಶುದ್ಧ ಗೀರ್ ಹಸು (ಸೌರಾಷ್ಟ್ರ ವಂಶಾವಳಿ)",
            "description": "ಬಾಗಿದ ಕೊಂಬುಗಳು ಮತ್ತು ಜೋತಾಡುವ ಕಿವಿಗಳನ್ನು ಹೊಂದಿರುವ ಶಾಂತ ಸ್ವಭಾವದ ಶುದ್ಧ ಗೀರ್ ಹಸು; ತುಪ್ಪ ತಯಾರಿಕೆಗೆ ಸೂಕ್ತವಾದ ಚಿನ್ನದ ಬಣ್ಣದ A2 ಹಾಲು.",
            "location": "ಧಾರವಾಡ ಗ್ರಾಮಾಂತರ, ಧಾರವಾಡ",
            "owner_name": "ಪ್ರಶಾಂತ್ ದೇಶಪಾಂಡೆ",
        },
        "hi": {
            "title": "बछड़े के साथ शुद्ध गिर गाय (सौराष्ट्र वंशावली)",
            "description": "मुड़े सींग और लटकते कानों वाली शांत स्वभाव की शुद्ध गिर गाय; घी बनाने के लिए उपयुक्त सुनहरा A2 दूध देती है।",
            "location": "धारवाड़ ग्रामीण, धारवाड़",
            "owner_name": "प्रशांत देशपांडे",
        },
    },
    "Pregnant HF Cross Heifer (8 Months Pregnant, Sexed Semen)": {
        "kn": {
            "title": "ಗರ್ಭಿಣಿ ಎಚ್‌ಎಫ್ ಮಿಶ್ರತಳಿ ಕಡಸು (8 ತಿಂಗಳ ಗರ್ಭಿಣಿ, ಲಿಂಗ-ನಿರ್ಧಾರಿತ ವೀರ್ಯ)",
            "description": "ABS ಲಿಂಗ-ನಿರ್ಧಾರಿತ ವೀರ್ಯದಿಂದ ಗರ್ಭಧರಿಸಿದ ಆರೋಗ್ಯಕರ ಮೊದಲ ಕರುವಿನ ಕಡಸು; 4 ವಾರಗಳಲ್ಲಿ ಪ್ರಸವ ನಿರೀಕ್ಷೆ.",
            "location": "ಕೋಲಾರ – ಮುಳಬಾಗಿಲು ರಸ್ತೆ, ಕೋಲಾರ",
            "owner_name": "ನಾರಾಯಣಸ್ವಾಮಿ ಆರ್.",
        },
        "hi": {
            "title": "गाभिन एचएफ संकर बछिया (8 महीने की गाभिन, सेक्स्ड वीर्य)",
            "description": "ABS सेक्स्ड वीर्य से गर्भित स्वस्थ पहली ब्यांत की बछिया; 4 सप्ताह में प्रसव संभावित।",
            "location": "कोलार – मुलबागल रोड, कोलार",
            "owner_name": "नारायणस्वामी आर.",
        },
    },
    "Murrah Buffalo Female Calf (9 Months Old, Pedigree Sire)": {
        "kn": {
            "title": "ಮುರ್ರಾ ಎಮ್ಮೆ ಹೆಣ್ಣು ಕರು (9 ತಿಂಗಳು, ಶುದ್ಧ ವಂಶಾವಳಿ ಹೋರಿ)",
            "description": "ದಿನಕ್ಕೆ 16 ಲೀಟರ್ ಹಾಲು ನೀಡುವ ತಾಯಿಯಿಂದ ಹುಟ್ಟಿದ ಪೋಷಿತ ಮುರ್ರಾ ಹೆಣ್ಣು ಕರು; ಭವಿಷ್ಯದ ಉತ್ತಮ ಹೈನುಗಾರಿಕಾ ಕರು.",
            "location": "ಬಾಗಲಕೋಟೆ ಪಟ್ಟಣ, ಬಾಗಲಕೋಟೆ",
            "owner_name": "ಶಿವಾನಂದ ಮೇಟಿ",
        },
        "hi": {
            "title": "मुर्रा भैंस कटिया / मादा बछिया (9 महीने, वंशावली सांड)",
            "description": "16 लीटर/दिन दूध देने वाली मां से जन्मी स्वस्थ मुर्रा कटिया; भविष्य की बेहतरीन डेयरी नस्ल।",
            "location": "बागलकोट नगर, बागलकोट",
            "owner_name": "शिवानंद मेटी",
        },
    },
}


def localize_cattle_listing(row: dict, lang: str) -> dict:
    """Localize cattle listing dict for kn/hi while preserving canonical breed and animal_type."""
    short = _short_lang(lang)
    out = dict(row)
    if short not in SUPPORTED_LOCALES:
        return out

    title = out.get("title")
    if isinstance(title, str) and title in _CATTLE_LISTINGS_I18N:
        trans = _CATTLE_LISTINGS_I18N[title].get(short, {})
        for field in ("title", "description", "location", "owner_name"):
            if field in trans:
                out[field] = trans[field]
        return out

    loc = out.get("location")
    if isinstance(loc, str) and loc:
        out["location"] = localize_location_label(loc, short)

    return out
