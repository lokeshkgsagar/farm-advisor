"""
Kannada (kn) and Hindi (hi) localization helpers for Help & Service Contacts
(`/api/help/contacts`, `/api/help-directory/contacts`) and Live Shop Tool/Machine
Offers (`/api/catalog/search-offers`).

All functions are pure and side-effect free: canonical English fields (`id`,
`name`, `category`, `phone`, `location`, `notes`, `specialization`,
`qualification_or_reg`, `item_name`, `brand_or_model`, `unit`, `shop_name`,
`district`, etc.) are never modified. Only `localized_*` fields are added
for supported locales (`kn`, `hi`), returning `None` for English (`en`),
unmapped languages, or unrecognized custom entries.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


SUPPORTED_LOCALES = ("kn", "hi")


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
# KARNATAKA DISTRICT / TOWN / LANDMARK TOKENS & EXACT LOCATIONS
# ============================================================================

_EXACT_LOCATIONS_I18N: Dict[str, Dict[str, str]] = {
    "apmc yard, shivamogga": {
        "kn": "ಎಪಿಎಂಸಿ ಯಾರ್ಡ್, ಶಿವಮೊಗ್ಗ",
        "hi": "एपीएमसी यार्ड, शिवमोग्गा",
    },
    "davanagere apmc road, davanagere": {
        "kn": "ದಾವಣಗೆರೆ ಎಪಿಎಂಸಿ ರಸ್ತೆ, ದಾವಣಗೆರೆ",
        "hi": "दवणगेरे एपीएमसी रोड, दवणगेरे",
    },
    "mandya – maddur main road, mandya": {
        "kn": "ಮಂಡ್ಯ – ಮದ್ದೂರು ಮುಖ್ಯ ರಸ್ತೆ, ಮಂಡ್ಯ",
        "hi": "मंड्या – मद्दूर मुख्य मार्ग, मंड्या",
    },
    "sagara, shivamogga": {
        "kn": "ಸಾಗರ, ಶಿವಮೊಗ್ಗ",
        "hi": "सागर, शिवमोग्गा",
    },
    "sirsi, uttara kannada": {
        "kn": "ಸಿರಸಿ, ಉತ್ತರ ಕನ್ನಡ",
        "hi": "सिरसी, उत्तर कन्नड़",
    },
    "channarayapatna, hassan": {
        "kn": "ಚನ್ನರಾಯಪಟ್ಟಣ, ಹಾಸನ",
        "hi": "चन्नरायपट्टणा, हासन",
    },
    "holenarasipura, hassan": {
        "kn": "ಹೊಳೆನರಸೀಪುರ, ಹಾಸನ",
        "hi": "होलेनरसीपुरा, हासन",
    },
    "koppa, chikkamagaluru": {
        "kn": "ಕೊಪ್ಪ, ಚಿಕ್ಕಮಗಳೂರು",
        "hi": "कोप्पा, चिक्कमगलूरु",
    },
    "tiptur, tumakuru": {
        "kn": "ತಿಪಟೂರು, ತುಮಕೂರು",
        "hi": "तिपटूर, तुमकुरु",
    },
    "puttur, dakshina kannada": {
        "kn": "ಪುತ್ತೂರು, ದಕ್ಷಿಣ ಕನ್ನಡ",
        "hi": "पुत्तूर, दक्षिण कन्नड़",
    },
    "tumakuru – gubbi gate, tumakuru": {
        "kn": "ತುಮಕೂರು – ಗುಬ್ಬಿ ಗೇಟ್, ತುಮಕೂರು",
        "hi": "तुमकुरु – गुब्बी गेट, तुमकुरु",
    },
    "ranebennur, haveri": {
        "kn": "ರಾಣೇಬೆನ್ನೂರು, ಹಾವೇರಿ",
        "hi": "राणेबेन्नूर, हावेरी",
    },
    "kolar town, kolar": {
        "kn": "ಕೋಲಾರ ಪಟ್ಟಣ, ಕೋಲಾರ",
        "hi": "कोलार नगर, कोलार",
    },
    "nanjangud, mysuru": {
        "kn": "ನಂಜನಗೂಡು, ಮೈಸೂರು",
        "hi": "नंजनगुड, मैसूरु",
    },
    "belagavi – gokak road, belagavi": {
        "kn": "ಬೆಳಗಾವಿ – ಗೋಕಾಕ್ ರಸ್ತೆ, ಬೆಳಗಾವಿ",
        "hi": "बेलगावी – गोकक रोड, बेलगावी",
    },
    "thirthahalli, shivamogga": {
        "kn": "ತೀರ್ಥಹಳ್ಳಿ, ಶಿವಮೊಗ್ಗ",
        "hi": "तीर्थहल्ली, शिवमोग्गा",
    },
    "arsikere, hassan": {
        "kn": "ಅರಸೀಕೆರೆ, ಹಾಸನ",
        "hi": "अरसीकेरे, हासन",
    },
    "chikkaballapur": {
        "kn": "ಚಿಕ್ಕಬಳ್ಳಾಪುರ",
        "hi": "चिक्कबल्लापुर",
    },
    "near ksrtc stand, hassan": {
        "kn": "ಕೆಎಸ್ಆರ್‌ಟಿಸಿ ನಿಲ್ದಾಣದ ಹತ್ತಿರ, ಹಾಸನ",
        "hi": "केएसआरटीसी बस स्टैंड के पास, हासन",
    },
    "apmc link road, hubballi": {
        "kn": "ಎಪಿಎಂಸಿ ಲಿಂಕ್ ರಸ್ತೆ, ಹುಬ್ಬಳ್ಳಿ",
        "hi": "एपीएमसी लिंक रोड, हुबली",
    },
    "sagara / shivamogga": {
        "kn": "ಸಾಗರ / ಶಿವಮೊಗ್ಗ",
        "hi": "सागर / शिवमोग्गा",
    },
    "mandya": {"kn": "ಮಂಡ್ಯ", "hi": "मंड्या"},
    "mysuru": {"kn": "ಮೈಸೂರು", "hi": "मैसूरु"},
    "davanagere": {"kn": "ದಾವಣಗೆರೆ", "hi": "दवणगेरे"},
    "belagavi": {"kn": "ಬೆಳಗಾವಿ", "hi": "बेलगावी"},
    "bengaluru": {"kn": "ಬೆಂಗಳೂರು", "hi": "बेंगलुरु"},
    "tumakuru": {"kn": "ತುಮಕೂರು", "hi": "तुमकुरु"},
    "shivamogga": {"kn": "ಶಿವಮೊಗ್ಗ", "hi": "शिवमोग्गा"},
    "hassan, karnataka": {"kn": "ಹಾಸನ, ಕರ್ನಾಟಕ", "hi": "हासन, कर्नाटक"},
    "shivamogga, karnataka": {"kn": "ಶಿವಮೊಗ್ಗ, ಕರ್ನಾಟಕ", "hi": "शिवमोग्गा, कर्नाटक"},
    "tumakuru, karnataka": {"kn": "ತುಮಕೂರು, ಕರ್ನಾಟಕ", "hi": "तुमकुरु, कर्नाटक"},
    "karnataka": {"kn": "ಕರ್ನಾಟಕ", "hi": "कर्नाटक"},
}

_LOCATION_TOKENS_I18N: Dict[str, Dict[str, str]] = {
    "Dakshina Kannada": {"kn": "ದಕ್ಷಿಣ ಕನ್ನಡ", "hi": "दक्षिण कन्नड़"},
    "Uttara Kannada": {"kn": "ಉತ್ತರ ಕನ್ನಡ", "hi": "उत्तर कन्नड़"},
    "Chikkaballapura": {"kn": "ಚಿಕ್ಕಬಳ್ಳಾಪುರ", "hi": "चिक्कबल्लापुर"},
    "Chikkaballapur": {"kn": "ಚಿಕ್ಕಬಳ್ಳಾಪುರ", "hi": "चिक्कबल्लापुर"},
    "Chikkamagaluru": {"kn": "ಚಿಕ್ಕಮಗಳೂರು", "hi": "चिक्कमगलूरु"},
    "Channarayapatna": {"kn": "ಚನ್ನರಾಯಪಟ್ಟಣ", "hi": "चन्नरायपट्टणा"},
    "Holenarasipura": {"kn": "ಹೊಳೆನರಸೀಪುರ", "hi": "होलेनरसीपुरा"},
    "Thirthahalli": {"kn": "ತೀರ್ಥಹಳ್ಳಿ", "hi": "तीर्थहल्ली"},
    "Shivamogga": {"kn": "ಶಿವಮೊಗ್ಗ", "hi": "शिवमोग्गा"},
    "Davanagere": {"kn": "ದಾವಣಗೆರೆ", "hi": "दवणगेरे"},
    "Ranebennur": {"kn": "ರಾಣೇಬೆನ್ನೂರು", "hi": "राणेबेन्नूर"},
    "Bengaluru": {"kn": "ಬೆಂಗಳೂರು", "hi": "बेंगलुरु"},
    "Nanjangud": {"kn": "ನಂಜನಗೂಡು", "hi": "नंजनगुड"},
    "Karnataka": {"kn": "ಕರ್ನಾಟಕ", "hi": "कर्नाटक"},
    "Tumakuru": {"kn": "ತುಮಕೂರು", "hi": "तुमकुरु"},
    "Belagavi": {"kn": "ಬೆಳಗಾವಿ", "hi": "बेलगावी"},
    "Hubballi": {"kn": "ಹುಬ್ಬಳ್ಳಿ", "hi": "हुबली"},
    "Arsikere": {"kn": "ಅರಸೀಕೆರೆ", "hi": "अरसीकेरे"},
    "Dharwad": {"kn": "ಧಾರವಾಡ", "hi": "धारवाड़"},
    "Mysuru": {"kn": "ಮೈಸೂರು", "hi": "मैसूरु"},
    "Mandya": {"kn": "ಮಂಡ್ಯ", "hi": "मंड्या"},
    "Hassan": {"kn": "ಹಾಸನ", "hi": "हासन"},
    "Haveri": {"kn": "ಹಾವೇರಿ", "hi": "हावेरी"},
    "Sagara": {"kn": "ಸಾಗರ", "hi": "सागर"},
    "Tiptur": {"kn": "ತಿಪಟೂರು", "hi": "तिपटूर"},
    "Puttur": {"kn": "ಪುತ್ತೂರು", "hi": "पुत्तूर"},
    "Maddur": {"kn": "ಮದ್ದೂರು", "hi": "मद्दूर"},
    "Gubbi": {"kn": "ಗುಬ್ಬಿ", "hi": "गुब्बी"},
    "Gokak": {"kn": "ಗೋಕಾಕ್", "hi": "गोकक"},
    "Kolar": {"kn": "ಕೋಲಾರ", "hi": "कोलार"},
    "Koppa": {"kn": "ಕೊಪ್ಪ", "hi": "कोप्पा"},
    "Sirsi": {"kn": "ಸಿರಸಿ", "hi": "सिरसी"},
    "APMC Yard": {"kn": "ಎಪಿಎಂಸಿ ಯಾರ್ಡ್", "hi": "एपीएमसी यार्ड"},
    "Main Road": {"kn": "ಮುಖ್ಯ ರಸ್ತೆ", "hi": "मुख्य मार्ग"},
    "Link Road": {"kn": "ಲಿಂಕ್ ರಸ್ತೆ", "hi": "लिंक रोड"},
    "Town": {"kn": "ಪಟ್ಟಣ", "hi": "नगर"},
    "Road": {"kn": "ರಸ್ತೆ", "hi": "रोड"},
    "Gate": {"kn": "ಗೇಟ್", "hi": "गेट"},
}

_LOC_KEYS_SORTED: List[str] = sorted(_LOCATION_TOKENS_I18N.keys(), key=len, reverse=True)
_LOC_TOKEN_RE = re.compile(
    r"(?<![A-Za-z])(" + "|".join(re.escape(k) for k in _LOC_KEYS_SORTED) + r")(?![A-Za-z])",
    re.IGNORECASE,
)
_LOC_LOWER_MAP: Dict[str, Dict[str, str]] = {
    k.lower(): v for k, v in _LOCATION_TOKENS_I18N.items()
}


def localize_location_text(location: Optional[str], language: str = "en") -> Optional[str]:
    """Translate exact seeded locations or fall back to Karnataka district/town token replacement."""
    short = _short_lang(language)
    if short not in SUPPORTED_LOCALES or not location or not isinstance(location, str):
        return None
    text = location.strip()
    if not text:
        return None

    exact = _EXACT_LOCATIONS_I18N.get(text.lower())
    if exact:
        return exact.get(short)

    matched = False

    def _replace(match: re.Match[str]) -> str:
        nonlocal matched
        token = match.group(1)
        entry = _LOC_LOWER_MAP.get(token.lower())
        if entry:
            matched = True
            return entry[short]
        return token

    rendered = _LOC_TOKEN_RE.sub(_replace, text)
    return rendered if matched else None


# ============================================================================
# ALL 32 SEEDED SERVICE CONTACTS (20 SERVICE CONTACTS + 12 AGRONOMISTS)
# ============================================================================

_SERVICE_CONTACTS_I18N: Dict[str, Dict[str, Dict[str, str]]] = {
    # --- 20 Local Agricultural Service Contacts ---
    "malnad arecanut & pepper traders": {
        "kn": {
            "name": "ಮಲೆನಾಡು ಅಡಿಕೆ ಮತ್ತು ಕಾಳುಮೆಣಸು ವ್ಯಾಪಾರಿಗಳು",
            "notes": "ಸ್ಥಳದಲ್ಲೇ ತೂಕದೊಂದಿಗೆ ಚಾಲಿ ಮತ್ತು ಕೆಂಪು ಅಡಿಕೆ, ಕಾಳುಮೆಣಸು ಹಾಗೂ ಒಣ ಶುಂಠಿಯ ನೇರ ತೋಟದ ಖರೀದಿ.",
        },
        "hi": {
            "name": "मलनाड सुपारी एवं काली मिर्च व्यापारी",
            "notes": "मौके पर तौल के साथ चाली और लाल सुपारी, काली मिर्च व सूखी अदरक की सीधी खेत-गेट खरीद।",
        },
    },
    "sri basaveshwara grain & maize buyers": {
        "kn": {
            "name": "ಶ್ರೀ ಬಸವೇಶ್ವರ ಧಾನ್ಯ ಮತ್ತು ಮೆಕ್ಕೆಜೋಳ ಖರೀದಿದಾರರು",
            "notes": "ಭತ್ತ, ಹೈಬ್ರಿಡ್ ಮೆಕ್ಕೆಜೋಳ ಮತ್ತು ತೊಗರಿ ಬೇಳೆಯ ಬೃಹತ್ ಖರೀದಿದಾರರು; 30 ಕ್ವಿಂಟಾಲ್ ಮೇಲ್ಪಟ್ಟ ಆದೇಶಗಳಿಗೆ ಲಾರಿ ಸಾಗಣೆ ವ್ಯವಸ್ಥೆ ಮಾಡಲಾಗುತ್ತದೆ.",
        },
        "hi": {
            "name": "श्री बसवेश्वर अनाज एवं मक्का खरीदार",
            "notes": "धान, हाइब्रिड मक्का और अरहर दाल के थोक खरीदार; 30 क्विंटल से अधिक के ऑर्डर पर लॉरी पिकअप की व्यवस्था।",
        },
    },
    "cauvery custom hiring & combine harvesters": {
        "kn": {
            "name": "ಕಾವೇರಿ ಕಸ್ಟಮ್ ಹೈರಿಂಗ್ ಮತ್ತು ಕಂಬೈನ್ ಹಾರ್ವೆಸ್ಟರ್‌ಗಳು",
            "notes": "ರೋಟಾವೇಟರ್ ಸಹಿತ 4WD ಟ್ರ್ಯಾಕ್ಟರ್‌ಗಳು, ಚೈನ್ ಮಾದರಿಯ ಭತ್ತದ ಕಂಬೈನ್ ಹಾರ್ವೆಸ್ಟರ್‌ಗಳು ಮತ್ತು ಲೇಸರ್ ಭೂಮಿ ಸಮತಟ್ಟು ಯಂತ್ರಗಳು ಗಂಟೆ ಬಾಡಿಗೆಗೆ ಲಭ್ಯ.",
        },
        "hi": {
            "name": "कावेरी कस्टम हायरिंग एवं कंबाइन हार्वेस्टर",
            "notes": "रोटावेटर सहित 4WD ट्रैक्टर, चेन-टाइप धान कंबाइन हार्वेस्टर और लेजर लैंड लेवलर प्रति घंटा किराए पर उपलब्ध।",
        },
    },
    "sharavathi tree cutters & farm machinery rental": {
        "kn": {
            "name": "ಶರಾವತಿ ಮರ ಕಡಿಯುವವರು ಮತ್ತು ಕೃಷಿ ಯಂತ್ರೋಪಕರಣ ಬಾಡಿಗೆ",
            "notes": "ಸ್ಟಿಲ್ ಚೈನ್‌ಸಾ, ಬ್ರಷ್ ಕಟ್ಟರ್‌ಗಳು, ಮಿನಿ ಪವರ್ ಟಿಲ್ಲರ್‌ಗಳು ಮತ್ತು ಟೆಲಿಸ್ಕೋಪಿಕ್ ಅಡಿಕೆ/ತೆಂಗಿನ ಮರ ಕತ್ತರಿಸುವ ಯಂತ್ರಗಳು.",
        },
        "hi": {
            "name": "शरावती ट्री कटर एवं कृषि मशीनरी किराया",
            "notes": "स्टिल चेनसॉ, ब्रश कटर, मिनी पावर टिलर और टेलीस्कोपिक सुपारी/नारियल पेड़ छंटाई उपकरण।",
        },
    },
    "nagaraj malnad areca & pepper spraying team": {
        "kn": {
            "name": "ನಾಗರಾಜ್ ಮಲೆನಾಡು ಅಡಿಕೆ ಮತ್ತು ಕಾಳುಮೆಣಸು ಸಿಂಪಡಣೆ ತಂಡ",
            "notes": "ಎತ್ತರದ ಅಡಿಕೆ ಮರಗಳಿಗೆ ಬೋರ್ಡೋ ದ್ರಾವಣ ಸಿಂಪಡಿಸಲು ತರಬೇತಿ ಪಡೆದ ಮರ ಹತ್ತುವವರು ಮತ್ತು ಕಾರ್ಬನ್-ಫೈಬರ್ ಪೋಲ್ ಸ್ಪ್ರೇಯರ್‌ಗಳು.",
        },
        "hi": {
            "name": "नागराज मलनाड सुपारी एवं काली मिर्च छिड़काव टीम",
            "notes": "ऊंचे सुपारी के पेड़ों पर बोर्डो मिश्रण छिड़काव के लिए प्रशिक्षित चढ़ने वाले और कार्बन-फाइबर पोल स्प्रेयर।",
        },
    },
    "kaveri agri drone & power sprayer services": {
        "kn": {
            "name": "ಕಾವೇರಿ ಅಗ್ರಿ ಡ್ರೋನ್ ಮತ್ತು ಪವರ್ ಸ್ಪ್ರೇಯರ್ ಸೇವೆಗಳು",
            "notes": "ಭತ್ತ ಮತ್ತು ಮೆಕ್ಕೆಜೋಳಕ್ಕೆ DGCA-ಪ್ರಮಾಣೀಕೃತ ಕೃಷಿ ಸಿಂಪಡಣೆ ಡ್ರೋನ್‌ಗಳು (10 ಲೀ ಸಾಮರ್ಥ್ಯ) ಹಾಗೂ ಟ್ರ್ಯಾಕ್ಟರ್-ಆಧಾರಿತ ಬೂಮ್ ಸ್ಪ್ರೇಯರ್‌ಗಳು.",
        },
        "hi": {
            "name": "कावेरी एग्री ड्रोन एवं पावर स्प्रेयर सेवाएं",
            "notes": "धान और मक्का के लिए DGCA-प्रमाणित कृषि छिड़काव ड्रोन (10 लीटर क्षमता) और ट्रैक्टर-माउंटेड बूम स्प्रेयर।",
        },
    },
    "manjunatha rural farm labour group": {
        "kn": {
            "name": "ಮಂಜುನಾಥ ಗ್ರಾಮೀಣ ಕೃಷಿ ಕಾರ್ಮಿಕರ ತಂಡ",
            "notes": "ಭತ್ತದ ನಾಟಿ, ಶುಂಠಿ ಮಡಿ ತಯಾರಿ, ಕಳೆ ಕೀಳುವಿಕೆ ಮತ್ತು ಕೊಯ್ಲು ಚೀಲ ತುಂಬುವಿಕೆಗೆ 15 ಜನರ ಅನುಭವಿ ತಂಡ.",
        },
        "hi": {
            "name": "मंजुनाथ ग्रामीण कृषि श्रमिक समूह",
            "notes": "धान रोपाई, अदरक क्यारी तैयारी, निराई और फसल की बोरी भराई के लिए 15 अनुभवी श्रमिकों की टीम।",
        },
    },
    "tungabhadra plantation & trenching contractors": {
        "kn": {
            "name": "ತುಂಗಭದ್ರಾ ತೋಟಗಾರಿಕೆ ಮತ್ತು ಕಾಲುವೆ ಗುತ್ತಿಗೆದಾರರು",
            "notes": "ತೆಂಗು/ಅಡಿಕೆ ಕೊಯ್ಲು, ಬದು ದುರಸ್ತಿ ಮತ್ತು ಮುಂಗಾರು ಮಳೆನೀರು ಹರಿವಿನ ಕಾಲುವೆ ಸ್ವಚ್ಛತೆಗಾಗಿ ಗುತ್ತಿಗೆ ತಂಡಗಳು.",
        },
        "hi": {
            "name": "तुंगभद्रा बागान एवं नाली निर्माण ठेकेदार",
            "notes": "नारियल/सुपारी तुड़ाई, मेड़ मरम्मत और मानसून जल निकासी नालियों की सफाई के लिए ठेका टीमें।",
        },
    },
    "harish layout & pit marking specialist": {
        "kn": {
            "name": "ಹರೀಶ್ ಲೇಔಟ್ ಮತ್ತು ಗುಂಡಿ ಗುರುತು ತಜ್ಞರು",
            "notes": "ತೆಂಗು, ಅಡಿಕೆ, ಮಾವು ಮತ್ತು ಸಿಲ್ವರ್ ಓಕ್ ಗಿಡಗಳಿಗೆ ನಿಖರವಾದ ಸಾಲು/ಚೌಕ/ತ್ರಿಕೋನ ವಿನ್ಯಾಸದ ಗುರುತು ಹಾಕುವಿಕೆ.",
        },
        "hi": {
            "name": "हरीश लेआउट एवं गड्ढा चिह्नांकन विशेषज्ञ",
            "notes": "नारियल, सुपारी, आम और सिल्वर ओक के लिए सटीक कतार/वर्गाकार/त्रिकोणीय लेआउट मार्किंग।",
        },
    },
    "sahyadri horticulture survey & sketchers": {
        "kn": {
            "name": "ಸಹ್ಯಾದ್ರಿ ತೋಟಗಾರಿಕೆ ಸರ್ವೆ ಮತ್ತು ಸ್ಕೆಚರ್ಸ್",
            "notes": "ಇಳಿಜಾರು ಮಲೆನಾಡು ತೋಟಗಳಲ್ಲಿ ಕೋಕೋ, ಕಾಳುಮೆಣಸು ಮತ್ತು ಬಾಳೆ ಅಂತರಬೆಳೆಗಾಗಿ ಸಮೋನ್ನತಿ ರೇಖೆ (ಕಾಂಟೂರ್) ಗುರುತು.",
        },
        "hi": {
            "name": "सह्याद्रि बागवानी सर्वेक्षण एवं स्केचर्स",
            "notes": "ढलान वाले मलनाड बागानों में कोको, काली मिर्च और केले की अंतरफसल के लिए समोच्च रेखा (कंटूर) मार्किंग।",
        },
    },
    "ravi submersible & borewell pump works": {
        "kn": {
            "name": "ರವಿ ಸಬ್‌ಮರ್ಸಿಬಲ್ ಮತ್ತು ಬೋರ್‌ವೆಲ್ ಪಂಪ್ ವರ್ಕ್ಸ್",
            "notes": "ಮೋಟಾರ್ ರಿವೈಂಡಿಂಗ್, 5HP–15HP ಸಬ್‌ಮರ್ಸಿಬಲ್ ಪಂಪ್ ಎತ್ತುವಿಕೆ, ಬುಷ್/ಬೇರಿಂಗ್ ದುರಸ್ತಿ ಮತ್ತು ಕಿರ್ಲೋಸ್ಕರ್ ಡೀಸೆಲ್ ಪಂಪ್ ಸೇವೆ.",
        },
        "hi": {
            "name": "रवि सबमर्सिबल एवं बोरवेल पंप वर्क्स",
            "notes": "मोटर रिवाइंडिंग, 5HP–15HP सबमर्सिबल पंप उठाना, बुश/बेयरिंग मरम्मत और किर्लोस्कर डीजल पंप सर्विस।",
        },
    },
    "vijayanagara power tiller & chaff cutter garage": {
        "kn": {
            "name": "ವಿಜಯನಗರ ಪವರ್ ಟಿಲ್ಲರ್ ಮತ್ತು ಮೇವು ಕತ್ತರಿಸುವ ಯಂತ್ರ ಗ್ಯಾರೇಜ್",
            "notes": "VST/ಕುಬೋಟಾ ಪವರ್ ಟಿಲ್ಲರ್‌ಗಳು, ಸ್ಪ್ರೇಯರ್‌ಗಳು, ಬ್ರಷ್ ಕಟ್ಟರ್‌ಗಳು ಮತ್ತು ಹೈನುಗಾರಿಕೆ ಮೇವು ಕತ್ತರಿಸುವ ಯಂತ್ರಗಳಿಗೆ ಜಮೀನಿನಲ್ಲೇ ದುರಸ್ತಿ ಸೇವೆ.",
        },
        "hi": {
            "name": "विजयनगर पावर टिलर एवं चारा कटर गैराज",
            "notes": "VST/कुबोटा पावर टिलर, स्प्रेयर, ब्रश कटर और डेयरी चारा कटर की खेत पर ही मरम्मत सेवा।",
        },
    },
    "prakash agri starter & 3-phase line electrician": {
        "kn": {
            "name": "ಪ್ರಕಾಶ್ ಕೃಷಿ ಸ್ಟಾರ್ಟರ್ ಮತ್ತು 3-ಫೇಸ್ ಲೈನ್ ಎಲೆಕ್ಟ್ರಿಷಿಯನ್",
            "notes": "ಆಟೋ-ಸ್ಟಾರ್ಟರ್ ಪ್ಯಾನಲ್‌ಗಳು, ಡ್ರೈ-ರನ್ ಪ್ರಿವೆಂಟರ್ ರಿಲೇಗಳು, ಕೆಪಾಸಿಟರ್ ಬ್ಯಾಂಕ್ ಅಳವಡಿಕೆ ಮತ್ತು ಸೌರ ಪಂಪ್ DC/AC ವೈರಿಂಗ್.",
        },
        "hi": {
            "name": "प्रकाश कृषि स्टार्टर एवं 3-फेज लाइन इलेक्ट्रीशियन",
            "notes": "ऑटो-स्टार्टर पैनल, ड्राई-रन प्रिवेंटर रिले, कैपेसिटर बैंक सेटअप और सोलर पंप DC/AC वायरिंग।",
        },
    },
    "mahesh rural motor & shed electricals": {
        "kn": {
            "name": "ಮಹೇಶ್ ಗ್ರಾಮೀಣ ಮೋಟಾರ್ ಮತ್ತು ಶೆಡ್ ಎಲೆಕ್ಟ್ರಿಕಲ್ಸ್",
            "notes": "ಹೈನುಗಾರಿಕೆ ಶೆಡ್ ವಿದ್ಯುತ್ ದೀಪ, ಎಲೆಕ್ಟ್ರಿಕ್ ಹಾಲು ಕರೆಯುವ ಯಂತ್ರದ ಅರ್ಥಿಂಗ್ ಮತ್ತು ಬೋರ್‌ವೆಲ್ ಫೇಸ್-ಫೇಲ್ಯೂರ್ ರಕ್ಷಕ ಅಳವಡಿಕೆ.",
        },
        "hi": {
            "name": "महेश ग्रामीण मोटर एवं शेड इलेक्ट्रिकल्स",
            "notes": "डेयरी शेड लाइटिंग, इलेक्ट्रिक मिल्किंग मशीन अर्थिंग और बोरवेल फेज-फेल्योर प्रोटेक्टर इंस्टॉलेशन।",
        },
    },
    "vishwakarma agri cart & wooden tool works": {
        "kn": {
            "name": "ವಿಶ್ವಕರ್ಮ ಕೃಷಿ ಬಂಡಿ ಮತ್ತು ಮರದ ಉಪಕರಣಗಳ ಕಾರ್ಯಾಗಾರ",
            "notes": "ಎತ್ತಿನ ಬಂಡಿ ಚಕ್ರ ದುರಸ್ತಿ, ಮರದ ನೇಗಿಲು ನೊಗ, ದನಗಳ ಮೇವು ತೊಟ್ಟಿ ಮತ್ತು ಕೃಷಿ ಶೆಡ್ ಮರದ ಛಾವಣಿ ಕೆಲಸ.",
        },
        "hi": {
            "name": "विश्वकर्मा कृषि गाड़ी एवं लकड़ी के औजार वर्क्स",
            "notes": "बैलगाड़ी के पहिए की मरम्मत, लकड़ी के हल का जुआ, पशु नांद और कृषि शेड की लकड़ी की छत का काम।",
        },
    },
    "ganesh timber & farm gate carpentry": {
        "kn": {
            "name": "ಗಣೇಶ್ ಟಿಂಬರ್ ಮತ್ತು ಕೃಷಿ ಗೇಟ್ ಬಡಗಿ ಕೆಲಸ",
            "notes": "ಕಸ್ಟಮ್ ಒಣಗಿಸುವ ಅಂಗಳದ ಮರದ ರ್ಯಾಕ್‌ಗಳು, ಕಾಳುಮೆಣಸು ಏಣಿ ತಯಾರಿಕೆ ಮತ್ತು ದನದ ಕೊಟ್ಟಿಗೆ ವಿಭಜನಾ ಬಾಗಿಲುಗಳು.",
        },
        "hi": {
            "name": "गणेश टिम्बर एवं फार्म गेट बढ़ईगीरी",
            "notes": "कस्टम सुखाने वाले यार्ड के लकड़ी के रैक, काली मिर्च सीढ़ी निर्माण और पशु शेड के विभाजन दरवाजे।",
        },
    },
    "kaveri drip, sprinkler & hdpe pipeline fitters": {
        "kn": {
            "name": "ಕಾವೇರಿ ಹನಿ ನೀರಾವರಿ, ಸ್ಪ್ರಿಂಕ್ಲರ್ ಮತ್ತು HDPE ಪೈಪ್‌ಲೈನ್ ಫಿಟ್ಟರ್ಸ್",
            "notes": "HDPE ಬಟ್-ಫ್ಯೂಷನ್ ಜೋಡಣೆ, ಬೋರ್‌ವೆಲ್ ಕಾಲಮ್ ಪೈಪ್ ಇಳಿಸುವಿಕೆ, ವೆಂಚುರಿ ರಸಗೊಬ್ಬರ ಇಂಜೆಕ್ಟರ್ ಮತ್ತು ಸ್ಪ್ರಿಂಕ್ಲರ್ ಜೆಟ್‌ಗಳು.",
        },
        "hi": {
            "name": "कावेरी ड्रिप, स्प्रिंकलर एवं HDPE पाइपलाइन फिटर्स",
            "notes": "HDPE बट-फ्यूजन जॉइंटिंग, बोरवेल कॉलम पाइप उतारना, वेंचुरी उर्वरक इंजेक्टर और स्प्रिंकलर जेट।",
        },
    },
    "suhas borewell jet & sub-main plumbing": {
        "kn": {
            "name": "ಸುಹಾಸ್ ಬೋರ್‌ವೆಲ್ ಜೆಟ್ ಮತ್ತು ಸಬ್-ಮೇನ್ ಪ್ಲಂಬಿಂಗ್",
            "notes": "ಅಡಿಕೆ/ಬಾಳೆ ನೀರಾವರಿಗೆ ಹೈ-ಪ್ರೆಶರ್ ವಾಟರ್ ಜೆಟ್ ಅಳವಡಿಕೆ, ಫಿಲ್ಟರ್ ಸ್ವಚ್ಛತೆ ಮತ್ತು ಏರ್-ರಿಲೀಸ್ ವಾಲ್ವ್‌ಗಳು.",
        },
        "hi": {
            "name": "सुहास बोरवेल जेट एवं सब-मेन प्लंबिंग",
            "notes": "सुपारी/केला सिंचाई के लिए हाई-प्रेशर वाटर जेट माउंटर, फिल्टर सफाई और एयर-रिलीज वाल्व।",
        },
    },
    "raitha mitra seeds, fertilizers & agro centre": {
        "kn": {
            "name": "ರೈತ ಮಿತ್ರ ಬೀಜ, ರಸಗೊಬ್ಬರ ಮತ್ತು ಕೃಷಿ ಕೇಂದ್ರ",
            "notes": "IFFCO/MCF ರಸಗೊಬ್ಬರಗಳು, ಪ್ರಮಾಣೀಕೃತ ಭತ್ತ ಮತ್ತು ಮೆಕ್ಕೆಜೋಳದ ಬೀಜಗಳು, ಸೂಕ್ಷ್ಮ ಪೋಷಕಾಂಶಗಳು ಹಾಗೂ ಜೈವಿಕ ಶಿಲೀಂಧ್ರನಾಶಕಗಳ ಪರವಾನಗಿ ಪಡೆದ ವ್ಯಾಪಾರಿ.",
        },
        "hi": {
            "name": "रैत मित्र बीज, उर्वरक एवं कृषि केंद्र",
            "notes": "IFFCO/MCF उर्वरक, प्रमाणित धान और मक्का के बीज, सूक्ष्म पोषक तत्व तथा जैव-फफूंदनाशक के लाइसेंस प्राप्त विक्रेता।",
        },
    },
    "annapoorneshwari agro inputs & cattle feed depot": {
        "kn": {
            "name": "ಅನ್ನಪೂರ್ಣೇಶ್ವರಿ ಕೃಷಿ ಪರಿಕರ ಮತ್ತು ಪಶು ಆಹಾರ ಡಿಪೋ",
            "notes": "ನಂದಿನಿ ಗೋಲ್ಡ್ ಪಶು ಆಹಾರ, ಖನಿಜ ಮಿಶ್ರಣಗಳು, ಹನಿ ನೀರಾವರಿ ಬಿಡಿಭಾಗಗಳು, ಟಾರ್ಪಾಲಿನ್‌ಗಳು ಮತ್ತು ಬ್ಯಾಟರಿ ಸ್ಪ್ರೇಯರ್‌ಗಳು.",
        },
        "hi": {
            "name": "अन्नपूर्णेश्वरी कृषि आदान एवं पशु आहार डिपो",
            "notes": "नंदिनी गोल्ड पशु आहार, खनिज मिश्रण, ड्रिप स्पेयर पार्ट्स, तिरपाल और बैटरी नैपसैक स्प्रेयर।",
        },
    },
    # --- 12 Verified Crop-Specialized Agronomists ---
    "dr. raghavendra bhat": {
        "kn": {
            "name": "ಡಾ. ರಾಘವೇಂದ್ರ ಭಟ್",
            "specialization": "ಅಡಿಕೆ, ಕಾಳುಮೆಣಸು, ಶುಂಠಿ ಮತ್ತು ಮಲೆನಾಡು ಮಣ್ಣಿನ ಆರೋಗ್ಯ",
            "qualification_or_reg": "ಪಿಎಚ್.ಡಿ. ಕೃಷಿ ವಿಜ್ಞಾನ (UAHS ಶಿವಮೊಗ್ಗ) · KVK ಸಲಹೆಗಾರರು",
            "notes": "ಕೊಳೆರೋಗ (ಮಹಾಲಿ) ತಡೆಗಟ್ಟುವಿಕೆ, ಬೋರ್ಡೋ ದ್ರಾವಣ ತಯಾರಿಕೆ, ಶುಂಠಿ ಗಡ್ಡೆ ಕೊಳೆರೋಗ ನಿರ್ವಹಣೆ ಮತ್ತು ಜಂಬಿಟ್ಟಿಗೆ ಮಣ್ಣಿನ pH ಸರಿಪಡಿಸುವಿಕೆ ಕುರಿತು ಸಲಹೆ ನೀಡುತ್ತಾರೆ.",
        },
        "hi": {
            "name": "डॉ. राघवेंद्र भट्ट",
            "specialization": "सुपारी, काली मिर्च, अदरक एवं मलनाड मिट्टी स्वास्थ्य",
            "qualification_or_reg": "पीएच.डी. एग्रोनॉमी (UAHS शिवमोग्गा) · KVK सलाहकार",
            "notes": "कोलेरोगा (महाली) रोकथाम, बोर्डो मिश्रण तैयारी, अदरक प्रकंद सड़न प्रबंधन और लैटेराइट मिट्टी के pH सुधार पर सलाह देते हैं।",
        },
    },
    "dr. kavitha gowda": {
        "kn": {
            "name": "ಡಾ. ಕವಿತಾ ಗೌಡ",
            "specialization": "ಭತ್ತ, ಕಬ್ಬು ಮತ್ತು ಕಾವೇರಿ ಕಣಿವೆ ಮಣ್ಣಿನ ಪೋಷಕಾಂಶ ನಿರ್ವಹಣೆ",
            "qualification_or_reg": "ಎಂ.ಎಸ್ಸಿ. ಮಣ್ಣು ವಿಜ್ಞಾನ (UAS ಬೆಂಗಳೂರು) · VC ಫಾರ್ಮ್ ತಜ್ಞರು",
            "notes": "ಭತ್ತದ ಬೆಂಕಿರೋಗ ಮತ್ತು BPH ನಿಯಂತ್ರಣ, ಮಣ್ಣು ಆರೋಗ್ಯ ಕಾರ್ಡ್ NPK ಮಾಪನಾಂಕ ನಿರ್ಣಯ, ಸತು/ಬೋರಾನ್ ಕೊರತೆ ಸರಿಪಡಿಸುವಿಕೆ ಮತ್ತು ಕಬ್ಬಿನ ರವದಿ ಹೊದಿಕೆ ತಜ್ಞರು.",
        },
        "hi": {
            "name": "डॉ. कविता गौड़ा",
            "specialization": "धान, गन्ना एवं कावेरी बेसिन मिट्टी पोषक तत्व प्रबंधन",
            "qualification_or_reg": "एम.एससी. मृदा विज्ञान (UAS बेंगलुरु) · VC फार्म विशेषज्ञ",
            "notes": "धान ब्लास्ट और BPH नियंत्रण, मृदा स्वास्थ्य कार्ड NPK अंशांकन, जिंक/बोरॉन सुधार और गन्ना पत्ता मल्चिंग विशेषज्ञ।",
        },
    },
    "prof. mallikarjuna swamy": {
        "kn": {
            "name": "ಪ್ರೊ. ಮಲ್ಲಿಕಾರ್ಜುನ ಸ್ವಾಮಿ",
            "specialization": "ಸಸ್ಯ ರೋಗಶಾಸ್ತ್ರ, ಶುಂಠಿ, ಬಾಳೆ ಮತ್ತು ಸಮಗ್ರ ಕೀಟ ನಿಯಂತ್ರಣ",
            "qualification_or_reg": "ಎಂ.ಎಸ್ಸಿ. ಸಸ್ಯ ರೋಗಶಾಸ್ತ್ರ (KVK ಸುತ್ತೂರು, ಮೈಸೂರು)",
            "notes": "ಶಿಲೀಂಧ್ರ ಎಲೆ ಚುಕ್ಕೆ ರೋಗ, ಶುಂಠಿ/ಬಾಳೆಯಲ್ಲಿ ಬ್ಯಾಕ್ಟೀರಿಯಾ ಸೊರಗು ರೋಗದ ಕ್ಷೇತ್ರ ಪತ್ತೆ, ಟ್ರೈಕೋಡರ್ಮಾ ಜೈವಿಕ-ಪುಷ್ಟೀಕರಣ ಮತ್ತು ಸುರಕ್ಷಿತ ಕೊಯ್ಲು ಪೂರ್ವ ಅವಧಿ ಸಲಹೆ.",
        },
        "hi": {
            "name": "प्रो. मल्लिकार्जुन स्वामी",
            "specialization": "पादप रोग विज्ञान, अदरक, केला एवं एकीकृत कीट नियंत्रण",
            "qualification_or_reg": "एम.एससी. पादप रोग विज्ञान (KVK सुत्तूर, मैसूरु)",
            "notes": "फफूंद पत्ती धब्बा रोग, अदरक/केले में जीवाणु मुरझान का क्षेत्रीय निदान, ट्राइकोडर्मा जैव-संवर्धन और सुरक्षित कटाई-पूर्व अंतराल सलाह।",
        },
    },
    "smt. rajeshwari patil": {
        "kn": {
            "name": "ಶ್ರೀಮತಿ ರಾಜೇಶ್ವರಿ ಪಾಟೀಲ್",
            "specialization": "ಮೆಕ್ಕೆಜೋಳ, ಭತ್ತ ಮತ್ತು ಹನಿ ರಸಗೊಬ್ಬರ (ಫರ್ಟಿಗೇಷನ್) ವೇಳಾಪಟ್ಟಿ",
            "qualification_or_reg": "ಬಿ.ಎಸ್ಸಿ. (ಕೃಷಿ) · ಕೃಷಿ ಇಲಾಖೆ ವಿಸ್ತರಣಾಧಿಕಾರಿ (KA-AG-418)",
            "notes": "ಮೆಕ್ಕೆಜೋಳದಲ್ಲಿ ಫಾಲ್ ಆರ್ಮಿ‌ವರ್ಮ್ IPM, ಹೈಬ್ರಿಡ್ ಬೀಜ ಆಯ್ಕೆ, ನೇರ ಬಿತ್ತನೆ ಭತ್ತದ (DSR) ಕಳೆ ನಿರ್ವಹಣೆ ಮತ್ತು ಸಮತೋಲಿತ ಫರ್ಟಿಗೇಷನ್ ವೇಳಾಪಟ್ಟಿಗೆ ಮಾರ್ಗದರ್ಶನ.",
        },
        "hi": {
            "name": "श्रीमती राजेश्वरी पाटिल",
            "specialization": "मक्का, धान एवं ड्रिप फर्टिगेशन समय-सारणी",
            "qualification_or_reg": "बी.एससी. (कृषि) · कृषि विभाग विस्तार अधिकारी (KA-AG-418)",
            "notes": "मक्का में फॉल आर्मीवर्म IPM, हाइब्रिड बीज चयन, सीधी बुवाई धान (DSR) खरपतवार प्रबंधन और संतुलित फर्टिगेशन का मार्गदर्शन।",
        },
    },
    "dr. basavaraj kulkarni": {
        "kn": {
            "name": "ಡಾ. ಬಸವರಾಜ ಕುಲಕರ್ಣಿ",
            "specialization": "ಮಣ್ಣಿನ ಆರೋಗ್ಯ, ಕಪ್ಪು ಮಣ್ಣಿನ ಸೂಕ್ಷ್ಮ ಪೋಷಕಾಂಶಗಳು, ಮೆಕ್ಕೆಜೋಳ ಮತ್ತು ದ್ವಿದಳ ಧಾನ್ಯಗಳು",
            "qualification_or_reg": "ಪಿಎಚ್.ಡಿ. ಕೃಷಿ ವಿಜ್ಞಾನ (UAS ಧಾರವಾಡ) · ICAR-KVK ತಜ್ಞರು",
            "notes": "ಕಪ್ಪು ಹತ್ತಿ ಮಣ್ಣಿನ ಲವಣಾಂಶ/ಬಸಿದುಹೋಗುವಿಕೆ ನಿರ್ವಹಣೆ, ಜಿಪ್ಸಮ್/ಕಾಂಪೋಸ್ಟ್ ಸುಧಾರಣೆ, ಮೆಕ್ಕೆಜೋಳ ಮತ್ತು ತೊಗರಿ/ಸೋಯಾಬೀನ್ ಅಂತರಬೆಳೆ ತಜ್ಞರು.",
        },
        "hi": {
            "name": "डॉ. बसवराज कुलकर्णी",
            "specialization": "मृदा स्वास्थ्य, काली मिट्टी के सूक्ष्म पोषक तत्व, मक्का एवं दलहन",
            "qualification_or_reg": "पीएच.डी. एग्रोनॉमी (UAS धारवाड़) · ICAR-KVK विशेषज्ञ",
            "notes": "काली कपास मिट्टी की लवणता/जल निकासी प्रबंधन, जिप्सम/कम्पोस्ट सुधार, मक्का और अरहर/सोयाबीन अंतरफसल विशेषज्ञ।",
        },
    },
    "dr. anand kumar m.": {
        "kn": {
            "name": "ಡಾ. ಆನಂದ್ ಕುಮಾರ್ ಎಂ.",
            "specialization": "ದ್ವಿದಳ ಧಾನ್ಯಗಳು (ತೊಗರಿ), ಒಣಭೂಮಿ ಕೃಷಿ ಮತ್ತು ಜೈವಿಕ ಗೊಬ್ಬರಗಳು",
            "qualification_or_reg": "ಪಿಎಚ್.ಡಿ. ಕೃಷಿ ವಿಜ್ಞಾನ (GKVK UAS ಬೆಂಗಳೂರು) · ದ್ವಿದಳ ಧಾನ್ಯ ಮಿಷನ್ ಸಲಹೆಗಾರರು",
            "notes": "BRG-4/BRG-5 ತೊಗರಿ, ರೈಜೋಬಿಯಂ ಬೀಜೋಪಚಾರ, ರಾಗಿ/ಮೆಕ್ಕೆಜೋಳದೊಂದಿಗೆ ಅಂತರಬೆಳೆ ಮತ್ತು ಬರ-ನಿರೋಧಕ ಮಣ್ಣಿನ ತೇವಾಂಶ ಸಂರಕ್ಷಣೆಯಲ್ಲಿ ಪರಿಣತಿ.",
        },
        "hi": {
            "name": "डॉ. आनंद कुमार एम.",
            "specialization": "दलहन (अरहर / तूर दाल), बारानी कृषि एवं जैव-उर्वरक",
            "qualification_or_reg": "पीएच.डी. एग्रोनॉमी (GKVK UAS बेंगलुरु) · दलहन मिशन सलाहकार",
            "notes": "BRG-4/BRG-5 अरहर, राइजोबियम बीजोपचार, रागी/मक्का के साथ अंतरफसल और सूखा-रोधी मृदा नमी संरक्षण के विशेषज्ञ।",
        },
    },
    "dr. suma n.": {
        "kn": {
            "name": "ಡಾ. ಸುಮಾ ಎನ್.",
            "specialization": "ದ್ವಿದಳ ಧಾನ್ಯಗಳು, ಶೇಂಗಾ ಮತ್ತು ಮಳೆಯಾಶ್ರಿತ ಹನಿ ನೀರಾವರಿ ವೈವಿಧ್ಯೀಕರಣ",
            "qualification_or_reg": "ಎಂ.ಎಸ್ಸಿ. ಕೃಷಿ ವಿಜ್ಞಾನ (KVK ಕೊನೇಹಳ್ಳಿ, ತುಮಕೂರು)",
            "notes": "ಕಡಿಮೆ ಲಾಭದ ಬೆಳೆಗಳಿಂದ ತೊಗರಿ, ಶೇಂಗಾ ಮತ್ತು ಸೂಕ್ಷ್ಮ ನೀರಾವರಿ ತೋಟಗಾರಿಕೆಗೆ ಬದಲಾಗುವ ತುಮಕೂರು ಕೆಂಪು ಮಣ್ಣಿನ ರೈತರಿಗೆ ಮಾರ್ಗದರ್ಶನ.",
        },
        "hi": {
            "name": "डॉ. सुमा एन.",
            "specialization": "दलहन, मूंगफली एवं वर्षा आधारित ड्रिप विविधीकरण",
            "qualification_or_reg": "एम.एससी. एग्रोनॉमी (KVK कोनेहल्ली, तुमकुरु)",
            "notes": "कम मुनाफे वाली फसलों से अरहर, मूंगफली और सूक्ष्म सिंचित बागवानी की ओर बढ़ने वाले तुमकुरु के लाल-मिट्टी किसानों का मार्गदर्शन।",
        },
    },
    "dr. chandrashekarappa k.": {
        "kn": {
            "name": "ಡಾ. ಚಂದ್ರಶೇಖರಪ್ಪ ಕೆ.",
            "specialization": "ತೋಟದ ಬೆಳೆಗಳು (ತೆಂಗು, ಅಡಿಕೆ) ಮತ್ತು ಹನಿ ರಸಗೊಬ್ಬರ (ಫರ್ಟಿಗೇಷನ್)",
            "qualification_or_reg": "ಪಿಎಚ್.ಡಿ. ತೋಟಗಾರಿಕೆ (IIHR / KVK ತುಮಕೂರು)",
            "notes": "ತೆಂಗು ಮತ್ತು ಅಡಿಕೆ ತೋಟಗಳ ಪುನರುಜ್ಜೀವನ, ತೆಂಗಿನ ತೋಟಗಳಲ್ಲಿ ಕಾಳುಮೆಣಸು ಅಂತರಬೆಳೆ ಮತ್ತು ಸ್ವಯಂಚಾಲಿತ ಡ್ರಿಪ್ ವೆಂಚುರಿ ಫರ್ಟಿಗೇಷನ್ ತಜ್ಞರು.",
        },
        "hi": {
            "name": "डॉ. चंद्रशेखरप्पा के.",
            "specialization": "बागान फसलें (नारियल, सुपारी) एवं ड्रिप फर्टिगेशन",
            "qualification_or_reg": "पीएच.डी. बागवानी (IIHR / KVK तुमकुरु)",
            "notes": "नारियल व सुपारी बागानों के पुनरुद्धार, नारियल बागानों में काली मिर्च अंतरफसल और स्वचालित ड्रिप वेंचुरी फर्टिगेशन विशेषज्ञ।",
        },
    },
    "dr. meenakshi deshpande": {
        "kn": {
            "name": "ಡಾ. ಮೀನಾಕ್ಷಿ ದೇಶಪಾಂಡೆ",
            "specialization": "ತೋಟಗಾರಿಕೆ (ಟೊಮೆಟೊ, ಈರುಳ್ಳಿ, ಬಾಳೆ, ಮಾವು) ಮತ್ತು ಸಂರಕ್ಷಿತ ಕೃಷಿ",
            "qualification_or_reg": "ಪಿಎಚ್.ಡಿ. ತರಕಾರಿ ವಿಜ್ಞಾನ (ICAR-IIHR ಹೆಸರಘಟ್ಟ, ಬೆಂಗಳೂರು)",
            "notes": "ಅರ್ಕಾ ರಕ್ಷಕ್ ಟೊಮೆಟೊ ಡ್ರಿಪ್ + ಪ್ಲಾಸ್ಟಿಕ್ ಮಲ್ಚ್ ಪ್ಯಾಕೇಜ್, ಆರಂಭಿಕ/ತಡವಾದ ಅಂಗಮಾರಿ ರೋಗ IPM, ಈರುಳ್ಳಿ ಸಂಸ್ಕರಣೆ ಮತ್ತು ಟಿಶ್ಯೂ-ಕಲ್ಚರ್ ಬಾಳೆ ಪೋಷಣೆ ಕುರಿತು ಸಲಹೆ.",
        },
        "hi": {
            "name": "डॉ. मीनाक्षी देशपांडे",
            "specialization": "बागवानी (टमाटर, प्याज, केला, आम) एवं संरक्षित खेती",
            "qualification_or_reg": "पीएच.डी. सब्जी विज्ञान (ICAR-IIHR हेसरघट्टा, बेंगलुरु)",
            "notes": "अर्का रक्षक टमाटर ड्रिप + प्लास्टिक मल्च पैकेज, अगेती/पछेती झुलसा IPM, प्याज क्यूरिंग और टिश्यू-कल्चर केला पोषण पर सलाह।",
        },
    },
    "dr. venkatesh murthy": {
        "kn": {
            "name": "ಡಾ. ವೆಂಕಟೇಶ್ ಮೂರ್ತಿ",
            "specialization": "ತೋಟಗಾರಿಕೆ, ತೋಟದ ಅಂತರಬೆಳೆಗಳು ಮತ್ತು ಕೊಯ್ಲೋತ್ತರ ಗ್ರೇಡಿಂಗ್",
            "qualification_or_reg": "ಎಂ.ಎಸ್ಸಿ. ತೋಟಗಾರಿಕೆ (UHS ಬಾಗಲಕೋಟೆ · ಮೈಸೂರು ವಿಸ್ತರಣೆ)",
            "notes": "ಡ್ರಿಪ್ ಮತ್ತು ಫರ್ಟಿಗೇಷನ್ ವೇಳಾಪಟ್ಟಿಯೊಂದಿಗೆ ಹೆಚ್ಚಿನ ಲಾಭದ ಬಾಳೆ, ಟೊಮೆಟೊ, ಈರುಳ್ಳಿ ಮತ್ತು ಮಾವಿನ ತೋಟಗಳನ್ನು ಅಳವಡಿಸಿಕೊಳ್ಳುವ ಮೈಸೂರು ರೈತರಿಗೆ ಬೆಂಬಲ.",
        },
        "hi": {
            "name": "डॉ. वेंकटेश मूर्ति",
            "specialization": "बागवानी, बागान अंतरफसल एवं कटाई-पश्चात ग्रेडिंग",
            "qualification_or_reg": "एम.एससी. बागवानी (UHS बागलकोट · मैसूरु विस्तार)",
            "notes": "ड्रिप और फर्टिगेशन समय-सारणी के साथ उच्च-मुनाफे वाले केला, टमाटर, प्याज और आम के बागान अपनाने वाले मैसूरु किसानों का सहयोग।",
        },
    },
    "dr. shivakumar gowda": {
        "kn": {
            "name": "ಡಾ. ಶಿವಕುಮಾರ್ ಗೌಡ",
            "specialization": "ಧಾನ್ಯಗಳು (ಭತ್ತ, ಮೆಕ್ಕೆಜೋಳ), ದ್ವಿದಳ ಧಾನ್ಯಗಳು ಮತ್ತು ಮಲೆನಾಡು ಬೆಳೆ ಪರಿವರ್ತನೆ",
            "qualification_or_reg": "ಎಂ.ಎಸ್ಸಿ. ಕೃಷಿ ವಿಜ್ಞಾನ (UAHS ನವಿಲೆ, ಶಿವಮೊಗ್ಗ)",
            "notes": "ಪರ್ಯಾಯ ನೀರು ಹಾಯಿಸುವ ಮತ್ತು ಒಣಗಿಸುವ (AWD) ಭತ್ತ, ಸಿಹಿ ಜೋಳದ ಬೆಳೆ ಪರಿವರ್ತನೆ ಹಾಗೂ ದ್ವಿದಳ ಧಾನ್ಯಗಳ ಅಂತರಬೆಳೆ ಕುರಿತು ಶಿವಮೊಗ್ಗ ರೈತರಿಗೆ ಮಾರ್ಗದರ್ಶನ.",
        },
        "hi": {
            "name": "डॉ. शिवकुमार गौड़ा",
            "specialization": "अनाज (धान, मक्का), दलहन एवं मलनाड फसल चक्र",
            "qualification_or_reg": "एम.एससी. एग्रोनॉमी (UAHS नविले, शिवमोग्गा)",
            "notes": "वैकल्पिक गीला व सूखा (AWD) धान, स्वीट कॉर्न फसल चक्र और दलहन अंतरफसल पर शिवमोग्गा के किसानों का मार्गदर्शन।",
        },
    },
    "dr. nagarajappa h.": {
        "kn": {
            "name": "ಡಾ. ನಾಗರಾಜಪ್ಪ ಎಚ್.",
            "specialization": "ಧಾನ್ಯಗಳು, ಸಿರಿಧಾನ್ಯಗಳು (ರಾಗಿ, ಮೆಕ್ಕೆಜೋಳ) ಮತ್ತು ಕಾಳುಮೆಣಸು ಮಸಾಲೆ ಬೆಳೆಗಳು",
            "qualification_or_reg": "ಪಿಎಚ್.ಡಿ. ಕೃಷಿ ವಿಜ್ಞಾನ (UAS ಬೆಂಗಳೂರು · ಒಣಭೂಮಿ ಮತ್ತು ಮಸಾಲೆ ಕೋಶ)",
            "notes": "ಬೆಂಗಳೂರು ಗ್ರಾಮಾಂತರ ಮತ್ತು ನಗರ ಪ್ರದೇಶಗಳಲ್ಲಿ ಹೈಬ್ರಿಡ್ ಮೆಕ್ಕೆಜೋಳ, ಅಧಿಕ ಇಳುವರಿಯ ರಾಗಿ ಹಾಗೂ ಅಂತರಬೆಳೆ ಕಾಳುಮೆಣಸು / ಶುಂಠಿ ತಾಕುಗಳಲ್ಲಿ ಪರಿಣತಿ.",
        },
        "hi": {
            "name": "डॉ. नागराजप्पा एच.",
            "specialization": "अनाज, मोटा अनाज (रागी, मक्का) एवं काली मिर्च मसाला फसलें",
            "qualification_or_reg": "पीएच.डी. एग्रोनॉमी (UAS बेंगलुरु · बारानी एवं मसाला प्रकोष्ठ)",
            "notes": "बेंगलुरु ग्रामीण और शहरी क्षेत्रों में हाइब्रिड मक्का, उच्च-उपज रागी और अंतरफसल काली मिर्च / अदरक प्लॉट के विशेषज्ञ।",
        },
    },
}


def _extract_contact_dict(contact: Any) -> Dict[str, Any]:
    if isinstance(contact, dict):
        return dict(contact)
    return {
        "id": contact.id,
        "name": contact.name,
        "category": contact.category,
        "phone": contact.phone,
        "location": contact.location,
        "notes": contact.notes,
        "verification_status": getattr(contact, "verification_status", "approved") or "approved",
        "specialization": getattr(contact, "specialization", None),
        "qualification_or_reg": getattr(contact, "qualification_or_reg", None),
        "crop_domains": getattr(contact, "crop_domains", None),
        "specific_crops": getattr(contact, "specific_crops", None),
        "whatsapp_number": getattr(contact, "whatsapp_number", None),
        "languages": getattr(contact, "languages", None),
        "is_verified": getattr(contact, "is_verified", True),
        "submitted_by_user_id": getattr(contact, "submitted_by_user_id", None),
        "verified_by_admin": getattr(contact, "verified_by_admin", None),
        "created_at": getattr(contact, "created_at", None),
    }


def localize_service_contact(contact: Any, language: str = "en") -> Dict[str, Any]:
    """
    Serialize and enrich a ServiceContact (ORM object or dict) with Kannada ('kn') or
    Hindi ('hi') localized fields while keeping all canonical fields completely unchanged.
    """
    out = _extract_contact_dict(contact)
    short = _short_lang(language)

    if short not in SUPPORTED_LOCALES:
        out.update({
            "localized_name": None,
            "localized_location": None,
            "localized_specialization": None,
            "localized_qualification_or_reg": None,
            "localized_notes": None,
        })
        return out

    name_key = str(out.get("name") or "").strip().lower()
    tr = _SERVICE_CONTACTS_I18N.get(name_key, {}).get(short, {})

    out["localized_name"] = tr.get("name")
    out["localized_location"] = localize_location_text(out.get("location"), language)
    out["localized_specialization"] = tr.get("specialization") if out.get("specialization") else None
    out["localized_qualification_or_reg"] = (
        tr.get("qualification_or_reg") if out.get("qualification_or_reg") else None
    )
    out["localized_notes"] = tr.get("notes") if out.get("notes") else None
    return out


# ============================================================================
# LIVE SHOP TOOL / MACHINE OFFERS LOCALIZATION
# ============================================================================

_SHOP_ITEMS_I18N: Dict[str, Dict[str, str]] = {
    "vst shakti 13hp power tiller": {
        "kn": "ವಿಎಸ್‌ಟಿ ಶಕ್ತಿ 13HP ಪವರ್ ಟಿಲ್ಲರ್",
        "hi": "वीएसटी शक्ति 13HP पावर टिलर",
    },
    "honda 4-stroke brush cutter": {
        "kn": "ಹೋಂಡಾ 4-ಸ್ಟ್ರೋಕ್ ಬ್ರಷ್ ಕಟ್ಟರ್",
        "hi": "होंडा 4-स्ट्रोक ब्रश कटर",
    },
    "honda umk435t brush cutter": {
        "kn": "ಹೋಂಡಾ UMK435T ಬ್ರಷ್ ಕಟ್ಟರ್",
        "hi": "होंडा UMK435T ब्रश कटर",
    },
    "knapsack battery sprayer 16l": {
        "kn": "ಬೆನ್ನಿಗೆ ಹಾಕುವ ಬ್ಯಾಟರಿ ಸ್ಪ್ರೇಯರ್ 16 ಲೀ",
        "hi": "नैपसैक बैटरी स्प्रेयर 16 लीटर",
    },
    "aspee neptune knapsack battery sprayer 16l": {
        "kn": "ಆಸ್ಪೀ ನೆಪ್ಚೂನ್ ಬ್ಯಾಟರಿ ಸ್ಪ್ರೇಯರ್ 16 ಲೀ",
        "hi": "एस्पी नेप्च्यून नैपसैक बैटरी स्प्रेयर 16 लीटर",
    },
    "5hp submersible pump set": {
        "kn": "5HP ಸಬ್‌ಮರ್ಸಿಬಲ್ ಪಂಪ್ ಸೆಟ್",
        "hi": "5HP सबमर्सिबल पंप सेट",
    },
    "kirloskar 5hp submersible pump": {
        "kn": "ಕಿರ್ಲೋಸ್ಕರ್ 5HP ಸಬ್‌ಮರ್ಸಿಬಲ್ ಪಂಪ್",
        "hi": "किर्लोस्कर 5HP सबमर्सिबल पंप",
    },
    "2hp electric chaff cutter": {
        "kn": "2HP ಎಲೆಕ್ಟ್ರಿಕ್ ಮೇವು ಕತ್ತರಿಸುವ ಯಂತ್ರ",
        "hi": "2HP इलेक्ट्रिक चारा कटर",
    },
    "hdpe borewell column pipe (1.5 inch)": {
        "kn": "HDPE ಬೋರ್‌ವೆಲ್ ಕಾಲಮ್ ಪೈಪ್ (1.5 ಇಂಚು)",
        "hi": "HDPE बोरवेल कॉलम पाइप (1.5 इंच)",
    },
    "cri 7.5hp borewell pump set": {
        "kn": "ಸಿಆರ್‌ಐ 7.5HP ಬೋರ್‌ವೆಲ್ ಪಂಪ್ ಸೆಟ್",
        "hi": "सीआरआई 7.5HP बोरवेल पंप सेट",
    },
    "texmo 3hp monoblock centrifugal pump": {
        "kn": "ಟೆಕ್ಸ್‌ಮೋ 3HP ಮೊನೊಬ್ಲಾಕ್ ಪಂಪ್",
        "hi": "टेक्समो 3HP मोनोब्लॉक पंप",
    },
    "shakti solar 5hp dc submersible pump": {
        "kn": "ಶಕ್ತಿ ಸೋಲಾರ್ 5HP DC ಸಬ್‌ಮರ್ಸಿಬಲ್ ಪಂಪ್",
        "hi": "शक्ति सोलर 5HP DC सबमर्सिबल पंप",
    },
    "kisankraft 7hp power weeder": {
        "kn": "ಕಿಸಾನ್‌ಕ್ರಾಫ್ಟ್ 7HP ಪವರ್ ವೀಡರ್",
        "hi": "किसानक्राफ्ट 7HP पावर वीडर",
    },
    "john deere 5050d combine & tractor rotavator": {
        "kn": "ಜಾನ್ ಡೀರ್ 5050D ಕಂಬೈನ್ ಮತ್ತು ಟ್ರ್ಯಾಕ್ಟರ್ ರೋಟಾವೇಟರ್",
        "hi": "जॉन डियर 5050D कंबाइन एवं ट्रैक्टर रोटावेटर",
    },
    "stihl ms 250 petrol chainsaw": {
        "kn": "ಸ್ಟಿಲ್ MS 250 ಪೆಟ್ರೋಲ್ ಚೈನ್‌ಸಾ",
        "hi": "स्टिल MS 250 पेट्रोल चेनसॉ",
    },
    "jain drip irrigation lateral & venturi kit": {
        "kn": "ಜೈನ್ ಹನಿ ನೀರಾವರಿ ಲ್ಯಾಟರಲ್ ಮತ್ತು ವೆಂಚುರಿ ಕಿಟ್",
        "hi": "जैन ड्रिप सिंचाई लेटरल एवं वेंचुरी किट",
    },
}

_OFFER_CATEGORIES_I18N: Dict[str, Dict[str, str]] = {
    "machinery": {"kn": "ಕೃಷಿ ಯಂತ್ರೋಪಕರಣ", "hi": "कृषि मशीनरी"},
    "tools": {"kn": "ಕೃಷಿ ಉಪಕರಣಗಳು", "hi": "कृषि उपकरण"},
    "water_pump": {"kn": "ನೀರಿನ ಪಂಪ್", "hi": "पानी का पंप"},
    "inputs": {"kn": "ಕೃಷಿ ಪರಿಕರಗಳು", "hi": "कृषि आदान"},
    "fertilizer": {"kn": "ರಸಗೊಬ್ಬರ", "hi": "उर्वरक"},
    "pesticide": {"kn": "ಕೀಟನಾಶಕ", "hi": "कीटनाशक"},
    "seeds": {"kn": "ಬೀಜಗಳು", "hi": "बीज"},
    "fungicide": {"kn": "ಶಿಲೀಂಧ್ರನಾಶಕ", "hi": "फफूंदनाशक"},
    "insecticide": {"kn": "ಕೀಟನಾಶಕ", "hi": "कीटनाशक"},
    "manure_organic": {"kn": "ಸಾವಯವ ಗೊಬ್ಬರ", "hi": "जैविक खाद"},
    "herbicide": {"kn": "ಕಳೆನಾಶಕ", "hi": "खरपतवारनाशक"},
}

_OFFER_UNITS_I18N: Dict[str, Dict[str, str]] = {
    "unit": {"kn": "ಘಟಕ", "hi": "इकाई"},
    "set": {"kn": "ಸೆಟ್", "hi": "सेट"},
    "pipe": {"kn": "ಪೈಪ್", "hi": "पाइप"},
    "bag": {"kn": "ಚೀಲ", "hi": "बोरी"},
    "piece": {"kn": "ತುಂಡು", "hi": "पीस"},
    "litre": {"kn": "ಲೀಟರ್", "hi": "लीटर"},
    "kg": {"kn": "ಕೆ.ಜಿ.", "hi": "किग्रा"},
}

_SHOP_NAMES_I18N: Dict[str, Dict[str, str]] = {
    "annapurna agro kendra": {
        "kn": "ಅನ್ನಪೂರ್ಣ ಆಗ್ರೋ ಕೇಂದ್ರ",
        "hi": "अन्नपूर्णा एग्रो केंद्र",
    },
    "raitha mitra agro centre": {
        "kn": "ರೈತ ಮಿತ್ರ ಆಗ್ರೋ ಸೆಂಟರ್",
        "hi": "रैत मित्र एग्रो सेंटर",
    },
    "manjunath borewells & pumps": {
        "kn": "ಮಂಜುನಾಥ್ ಬೋರ್‌ವೆಲ್ಸ್ ಮತ್ತು ಪಂಪ್ಸ್",
        "hi": "मंजुनाथ बोरवेल्स एवं पंप्स",
    },
    "sri vinayaka borewells": {
        "kn": "ಶ್ರೀ ವಿನಾಯಕ ಬೋರ್‌ವೆಲ್ಸ್",
        "hi": "श्री विनायक बोरवेल्स",
    },
    "kaveri deep rock borewells": {
        "kn": "ಕಾವೇರಿ ಡೀಪ್ ರಾಕ್ ಬೋರ್‌ವೆಲ್ಸ್",
        "hi": "कावेरी डीप रॉक बोरवेल्स",
    },
    "deccan hydro borewell services": {
        "kn": "ಡೆಕ್ಕನ್ ಹೈಡ್ರೋ ಬೋರ್‌ವೆಲ್ ಸೇವೆಗಳು",
        "hi": "डेक्कन हाइड्रो बोरवेल सेवाएं",
    },
    "annapoorneshwari agro depot": {
        "kn": "ಅನ್ನಪೂರ್ಣೇಶ್ವರಿ ಆಗ್ರೋ ಡಿಪೋ",
        "hi": "अन्नपूर्णेश्वरी एग्रो डिपो",
    },
    "raitha mitra seeds, fertilizers & agro centre": {
        "kn": "ರೈತ ಮಿತ್ರ ಬೀಜ, ರಸಗೊಬ್ಬರ ಮತ್ತು ಕೃಷಿ ಕೇಂದ್ರ",
        "hi": "रैत मित्र बीज, उर्वरक एवं कृषि केंद्र",
    },
    "annapoorneshwari agro inputs & cattle feed depot": {
        "kn": "ಅನ್ನಪೂರ್ಣೇಶ್ವರಿ ಕೃಷಿ ಪರಿಕರ ಮತ್ತು ಪಶು ಆಹಾರ ಡಿಪೋ",
        "hi": "अन्नपूर्णेश्वरी कृषि आदान एवं पशु आहार डिपो",
    },
}


def localize_shop_offer(offer: Dict[str, Any], language: str = "en") -> Dict[str, Any]:
    """
    Enrich a serialized shop/catalog offer dict with Kannada ('kn') or Hindi ('hi')
    localized fields while preserving all canonical fields intact.
    """
    out = dict(offer)
    short = _short_lang(language)

    if short not in SUPPORTED_LOCALES:
        out.update({
            "localized_item_name": None,
            "localized_category": None,
            "localized_unit": None,
            "localized_shop_name": None,
            "localized_district": None,
        })
        return out

    item_key = str(offer.get("item_name") or "").strip().lower()
    cat_key = str(offer.get("category") or "").strip().lower()
    unit_key = str(offer.get("unit") or "").strip().lower()
    shop_key = str(offer.get("shop_name") or "").strip().lower()

    out["localized_item_name"] = _SHOP_ITEMS_I18N.get(item_key, {}).get(short)
    out["localized_category"] = _OFFER_CATEGORIES_I18N.get(cat_key, {}).get(short)
    out["localized_unit"] = _OFFER_UNITS_I18N.get(unit_key, {}).get(short)
    out["localized_shop_name"] = _SHOP_NAMES_I18N.get(shop_key, {}).get(short)
    out["localized_district"] = localize_location_text(offer.get("district"), language)
    return out
