"""
Kannada (kn) and Hindi (hi) localization helpers for Money Management & Wealth
endpoints (`/api/finance/wealth/allocate`, `/api/finance/wealth/pan-loans`,
and `/api/finance/wealth/invest-plan`).

All functions are pure and side-effect free: they return new dicts without
mutating input payloads. Canonical English fields (`surplus_tier`, `name`,
`category`, `tier`, `payback_period`, `risk_level`, `subsidy_support`,
`description`, `risk_label`, `risk_summary`, `expected_return_note`,
`instruments`, `rationale`, `label`, `horizon`, `recommended_instruments`,
`reason`, `strategy`, `action`, `summary_note`, `refinancing_alternatives`)
are preserved intact so existing tests and frontend logic never break.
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
# 1. SURPLUS ALLOCATION & AGRI-BUSINESS CATALOG
# ============================================================================

_SURPLUS_TIERS_I18N: Dict[str, Dict[str, str]] = {
    "Reserve Protection Mode (No Surplus Yet)": {
        "kn": "ಮೀಸಲು ರಕ್ಷಣಾ ಕ್ರಮ (ಇನ್ನೂ ಹೆಚ್ಚುವರಿ ಹಣವಿಲ್ಲ)",
        "hi": "आरक्षित सुरक्षा मोड (अभी कोई अधिशेष नहीं)",
    },
    "Micro-Enterprise Tier (Up to ₹75,000)": {
        "kn": "ಸೂಕ್ಷ್ಮ ಉದ್ಯಮ ಹಂತ (₹75,000 ವರೆಗೆ)",
        "hi": "सूक्ष्म उद्यम स्तर (₹75,000 तक)",
    },
    "Value-Addition Tier (₹75,001 – ₹2,50,000)": {
        "kn": "ಮೌಲ್ಯವರ್ಧನೆ ಹಂತ (₹75,001 – ₹2,50,000)",
        "hi": "मूल्य-संवर्धन स्तर (₹75,001 – ₹2,50,000)",
    },
    "Mechanization & Infra Tier (₹2,50,001 – ₹5,00,000)": {
        "kn": "ಯಾಂತ್ರೀಕರಣ ಮತ್ತು ಮೂಲಸೌಕರ್ಯ ಹಂತ (₹2,50,001 – ₹5,00,000)",
        "hi": "मशीनीकरण एवं अवसंरचना स्तर (₹2,50,001 – ₹5,00,000)",
    },
    "Commercial Agribusiness & Storage Tier (Above ₹5,00,000)": {
        "kn": "ವಾಣಿಜ್ಯ ಕೃಷಿ ಉದ್ಯಮ ಮತ್ತು ಶೇಖರಣಾ ಹಂತ (₹5,00,000 ಕ್ಕಿಂತ ಹೆಚ್ಚು)",
        "hi": "व्यावसायिक कृषि व्यवसाय एवं भंडारण स्तर (₹5,00,000 से अधिक)",
    },
}

_IDEA_CATEGORIES_I18N: Dict[str, Dict[str, str]] = {
    "Organic Farm Inputs": {
        "kn": "ಸಾವಯವ ಕೃಷಿ ಪರಿಕರಗಳು",
        "hi": "जैविक कृषि आदान",
    },
    "Protected Horticulture": {
        "kn": "ಸಂರಕ್ಷಿತ ತೋಟಗಾರಿಕೆ",
        "hi": "संरक्षित बागवानी",
    },
    "Allied Livestock": {
        "kn": "ಪೂರಕ ಪಶುಸಂಗೋಪನೆ",
        "hi": "संबद्ध पशुपालन",
    },
    "Agri-Waste Value Addition": {
        "kn": "ಕೃಷಿ ತ್ಯಾಜ್ಯ ಮೌಲ್ಯವರ್ಧನೆ",
        "hi": "कृषि-अपशिष्ट मूल्य संवर्धन",
    },
    "Commercial Livestock": {
        "kn": "ವಾಣಿಜ್ಯ ಪಶುಸಂಗೋಪನೆ",
        "hi": "व्यावसायिक पशुपालन",
    },
    "Dairy Processing": {
        "kn": "ಹೈನುಗಾರಿಕೆ ಸಂಸ್ಕರಣೆ",
        "hi": "डेयरी प्रसंस्करण",
    },
    "Clean Farm Infrastructure": {
        "kn": "ಸ್ವಚ್ಛ ಕೃಷಿ ಮೂಲಸೌಕರ್ಯ",
        "hi": "स्वच्छ कृषि अवसंरचना",
    },
    "Agri Mechanization Rental": {
        "kn": "ಕೃಷಿ ಯಂತ್ರೋಪಕರಣ ಬಾಡಿಗೆ ಸೇವೆ",
        "hi": "कृषि मशीनीकरण किराया सेवा",
    },
    "Post-Harvest Infrastructure": {
        "kn": "ಕೊಯ್ಲೋತ್ತರ ಮೂಲಸೌಕರ್ಯ",
        "hi": "फसल कटाई के बाद की अवसंरचना",
    },
}

_IDEA_TIERS_I18N: Dict[str, Dict[str, str]] = {
    "Micro-Enterprise (Up to ₹75,000)": {
        "kn": "ಸೂಕ್ಷ್ಮ ಉದ್ಯಮ (₹75,000 ವರೆಗೆ)",
        "hi": "सूक्ष्म उद्यम (₹75,000 तक)",
    },
    "Value-Addition (₹75,000 - ₹2.5 Lakh)": {
        "kn": "ಮೌಲ್ಯವರ್ಧನೆ (₹75,000 - ₹2.5 ಲಕ್ಷ)",
        "hi": "मूल्य-संवर्धन (₹75,000 - ₹2.5 लाख)",
    },
    "Mechanization & Infra (₹2.5 Lakh - ₹5 Lakh)": {
        "kn": "ಯಾಂತ್ರೀಕರಣ ಮತ್ತು ಮೂಲಸೌಕರ್ಯ (₹2.5 ಲಕ್ಷ - ₹5 ಲಕ್ಷ)",
        "hi": "मशीनीकरण एवं अवसंरचना (₹2.5 लाख - ₹5 लाख)",
    },
    "Commercial Scale (Above ₹5 Lakh)": {
        "kn": "ವಾಣಿಜ್ಯ ಪ್ರಮಾಣ (₹5 ಲಕ್ಷಕ್ಕಿಂತ ಹೆಚ್ಚು)",
        "hi": "व्यावसायिक स्तर (₹5 लाख से अधिक)",
    },
}

_RISK_LEVELS_I18N: Dict[str, Dict[str, str]] = {
    "Low": {"kn": "ಕಡಿಮೆ", "hi": "कम"},
    "Low-Medium": {"kn": "ಕಡಿಮೆ-ಮಧ್ಯಮ", "hi": "कम-मध्यम"},
    "Medium": {"kn": "ಮಧ್ಯಮ", "hi": "मध्यम"},
    "High": {"kn": "ಹೆಚ್ಚು", "hi": "उच्च"},
}

_PAYBACK_MONTHS_RE = re.compile(r"^([0-9]+(?:\s*-\s*[0-9]+)?)\s*months?$", re.IGNORECASE)

_BUSINESS_IDEAS_I18N: Dict[str, Dict[str, Dict[str, str]]] = {
    "vermicompost_inputs": {
        "kn": {
            "name": "ಎರೆಹುಳು ಗೊಬ್ಬರ ಮತ್ತು ಸಾವಯವ ಜೈವಿಕ ಇನ್‌ಪುಟ್ ಘಟಕ",
            "subsidy_support": "ಪರಂಪರಾಗತ ಕೃಷಿ ವಿಕಾಸ ಯೋಜನೆ (PKVY) / RKVY ಅಡಿಯಲ್ಲಿ 50% ವರೆಗೆ ಸಬ್ಸಿಡಿ",
            "description": "ಸಗಣಿ ಮತ್ತು ಬೆಳೆ ತ್ಯಾಜ್ಯವನ್ನು ಹತ್ತಿರದ ಅಡಿಕೆ, ಶುಂಠಿ ಮತ್ತು ತರಕಾರಿ ತೋಟಗಳಿಗೆ ಹೆಚ್ಚಿನ ಲಾಭದ ಎರೆಹುಳು ಗೊಬ್ಬರ ಹಾಗೂ ಪುಷ್ಟೀಕರಿಸಿದ ಜೈವಿಕ ಗೊಬ್ಬರವನ್ನಾಗಿ ಪರಿವರ್ತಿಸಿ.",
        },
        "hi": {
            "name": "केंचुआ खाद एवं जैविक बायो-इनपुट इकाई",
            "subsidy_support": "परंपरागत कृषि विकास योजना (PKVY) / RKVY के तहत 50% तक सब्सिडी",
            "description": "गोबर और फसल अवशेषों को आसपास के सुपारी, अदरक और सब्जी खेतों के लिए उच्च-मुनाफे वाली केंचुआ खाद एवं समृद्ध जैविक खाद में बदलें।",
        },
    },
    "mushroom_shed": {
        "kn": {
            "name": "ಆಯ್‌ಸ್ಟರ್ ಮತ್ತು ಮಿಲ್ಕಿ ಅಣಬೆ ಕೃಷಿ ಶೆಡ್",
            "subsidy_support": "ರಾಜ್ಯ ತೋಟಗಾರಿಕೆ ಮಿಷನ್ ಮತ್ತು KVK ತಾಂತ್ರಿಕ ಬೀಜ (ಸ್ಪಾನ್) ನೆರವು",
            "description": "ಭತ್ತದ ಹುಲ್ಲಿನ ಚೀಲಗಳನ್ನು ಬಳಸಿ ಕಡಿಮೆ ಜಾಗದಲ್ಲಿ ಒಳಾಂಗಣ ಬೇಸಾಯ; 35-45 ದಿನಗಳ ಆವರ್ತನದಲ್ಲಿ ವಾರದ ನಗದು ಆದಾಯ ನೀಡುತ್ತದೆ.",
        },
        "hi": {
            "name": "ऑयस्टर एवं मिल्की मशरूम खेती शेड",
            "subsidy_support": "राज्य बागवानी मिशन एवं KVK तकनीकी स्पॉन सहायता",
            "description": "धान के पुआल के बैग का उपयोग कर कम जगह में इनडोर खेती; 35-45 दिन के चक्र में साप्ताहिक नकद आय देती है।",
        },
    },
    "poultry_goat_backyard": {
        "kn": {
            "name": "ಹಿತ್ತಲ ಕೋಳಿ / ಸಣ್ಣ ಮೇಕೆ ಸಾಕಾಣಿಕೆ ಪ್ರಾರಂಭಿಕ ಘಟಕ",
            "subsidy_support": "ರಾಷ್ಟ್ರೀಯ ಜಾನುವಾರು ಮಿಷನ್ (NLM) ಮತ್ತು ರಾಜ್ಯ ಕೋಳಿ ಸಾಕಾಣಿಕೆ ಯೋಜನೆಗಳು",
            "description": "ಬೆಳೆ ಕೃಷಿಯ ಜೊತೆಗೆ ನಿರಂತರ ಮೊಟ್ಟೆ, ಮಾಂಸ ಮತ್ತು ಗೊಬ್ಬರದ ಆದಾಯಕ್ಕಾಗಿ 100 ನಾಟಿ ಕೋಳಿ / ಗಿರಿರಾಜ ಹಕ್ಕಿಗಳು ಅಥವಾ 3-4 ಉಸ್ಮಾನಾಬಾದಿ ಮೇಕೆಗಳನ್ನು ಸಾಕಿ.",
        },
        "hi": {
            "name": "बैकयार्ड मुर्गीपालन / छोटे बकरी पालन स्टार्टर इकाई",
            "subsidy_support": "राष्ट्रीय पशुधन मिशन (NLM) एवं राज्य मुर्गीपालन योजनाएं",
            "description": "फसल खेती के साथ नियमित अंडा, मांस और खाद की आय के लिए 100 देसी/गिरिराज मुर्गियां या 3-4 उस्मानाबादी बकरियां पालें।",
        },
    },
    "areca_leaf_plate": {
        "kn": {
            "name": "ಅಡಿಕೆ ಹಾಳೆ ತಟ್ಟೆ ಮತ್ತು ಪರಿಸರ ಸ್ನೇಹಿ ಪಾತ್ರೆಗಳ ಘಟಕ",
            "subsidy_support": "PMFME 35% ಸಾಲ-ಸಂಯೋಜಿತ ಸಬ್ಸಿಡಿ ಮತ್ತು ಮುದ್ರಾ / PMEGP ಬೆಂಬಲ",
            "description": "ಬಿದ್ದ ಅಡಿಕೆ ಹಾಳೆಗಳನ್ನು ನಗರ ಕ್ಯಾಟರಿಂಗ್ ಮತ್ತು ರಫ್ತು ಬೇಡಿಕೆಯಿರುವ ಜೈವಿಕ ವಿಘಟನೀಯ ತಟ್ಟೆ ಮತ್ತು ಬಟ್ಟಲುಗಳಾಗಿ ಒತ್ತಿ ತಯಾರಿಸಿ.",
        },
        "hi": {
            "name": "सुपारी पत्ता प्लेट एवं इको-टेबलवेयर इकाई",
            "subsidy_support": "PMFME 35% क्रेडिट-लिंक्ड सब्सिडी एवं मुद्रा / PMEGP सहायता",
            "description": "गिरे हुए सुपारी के पत्तों (हाले) को शहरी कैटरिंग और निर्यात की मजबूत मांग वाली बायोडिग्रेडेबल प्लेट और कटोरियों में ढालें।",
        },
    },
    "goat_breeding_unit": {
        "kn": {
            "name": "ಅರೆ-ಸಾಂದ್ರ ಮೇಕೆ / ಬನ್ನೂರು ಕುರಿ ಸಂತಾನೋತ್ಪತ್ತಿ ಘಟಕ",
            "subsidy_support": "NLM ಅಡಿಯಲ್ಲಿ 50% ಬಂಡವಾಳ ಸಬ್ಸಿಡಿ ಮತ್ತು NABARD ಜಾನುವಾರು ಮರುಹಣಕಾಸು",
            "description": "ಮುಂಗಾರು ಬೆಳೆ ಏರಿಳಿತದಿಂದ ರಕ್ಷಣೆ ಪಡೆಯಲು ತೋಟದ ಮೇವಿನ ಬೆಳೆಗಳನ್ನು ಬಳಸಿ ಕೊಟ್ಟಿಗೆ ಪದ್ಧತಿಯಲ್ಲಿ 10+1 ಉಸ್ಮಾನಾಬಾದಿ ಮೇಕೆ ಅಥವಾ ಬನ್ನೂರು ಕುರಿ ಸಾಕಾಣಿಕೆ ಮಾದರಿ.",
        },
        "hi": {
            "name": "अर्ध-सघन बकरी / बन्नूर भेड़ प्रजनन इकाई",
            "subsidy_support": "NLM के तहत 50% पूंजी सब्सिडी एवं NABARD पशुधन पुनर्वित्त",
            "description": "मानसूनी फसल के उतार-चढ़ाव से बचाव के लिए खेत के चारे का उपयोग कर स्टॉल-फेड 10+1 उस्मानाबादी बकरी या बन्नूर भेड़ प्रजनन मॉडल।",
        },
    },
    "dairy_value_addition": {
        "kn": {
            "name": "ಹೈನುಗಾರಿಕೆ ಮೌಲ್ಯವರ್ಧನೆ ಸೂಕ್ಷ್ಮ ಘಟಕ (ತುಪ್ಪ, ಪನೀರ್ ಮತ್ತು ಮೊಸರು)",
            "subsidy_support": "PMFME 35% ಅನುದಾನ + AHIDF 3% ಬಡ್ಡಿ ರಿಯಾಯಿತಿ",
            "description": "ಹಸಿ ಹಸು/ಎಮ್ಮೆ ಹಾಲನ್ನು A2 ಬಿಲೋನಾ ತುಪ್ಪ, ತಾಜಾ ಪನೀರ್ ಮತ್ತು ಮೊಸರಾಗಿ ಪರಿವರ್ತಿಸಿ ಹಾಲು ಸಂಗ್ರಹ ದರಕ್ಕಿಂತ 2x ಲಾಭ ಪಡೆಯಿರಿ.",
        },
        "hi": {
            "name": "डेयरी मूल्य-संवर्धन सूक्ष्म इकाई (घी, पनीर एवं दही)",
            "subsidy_support": "PMFME 35% अनुदान + AHIDF 3% ब्याज सब्सिडी",
            "description": "कच्चे गाय/भैंस के दूध को A2 बिलोना घी, ताजा पनीर और दही में बदलकर कच्चे दूध के खरीद मूल्य से 2 गुना मुनाफा कमाएं।",
        },
    },
    "solar_pump_irrigation": {
        "kn": {
            "name": "ಸೌರಶಕ್ತಿ ನೀರಿನ ಪಂಪ್ ಮತ್ತು ಸೂಕ್ಷ್ಮ ನೀರಾವರಿ ಉನ್ನತೀಕರಣ",
            "subsidy_support": "PM-KUSUM 80% ಸಂಯೋಜಿತ ಸಬ್ಸಿಡಿಯು ರೈತರ ಸ್ವಂತ ವೆಚ್ಚವನ್ನು ~₹50,000-₹65,000 ಕ್ಕೆ ಇಳಿಸುತ್ತದೆ",
            "description": "ಬಹು-ಬೆಳೆ ಇಳುವರಿಗಾಗಿ ಹಗಲಿನ ಸೌರ ಪಂಪಿಂಗ್ ಮತ್ತು ಸ್ವಯಂಚಾಲಿತ ಹನಿ ರಸಗೊಬ್ಬರ ನೀರಾವರಿ ಮೂಲಕ ಡೀಸೆಲ್/ವಿದ್ಯುತ್ ಅಡೆತಡೆಗಳನ್ನು ನಿವಾರಿಸಿ.",
        },
        "hi": {
            "name": "सौर जल पंप एवं सूक्ष्म सिंचाई उन्नयन",
            "subsidy_support": "PM-KUSUM 80% संयुक्त सब्सिडी से किसान का अपनी जेब से खर्च घटकर ~₹50,000-₹65,000 रह जाता है",
            "description": "बहु-फसल उपज के लिए दिन के समय सौर पंपिंग और स्वचालित ड्रिप फर्टिगेशन से डीजल/बिजली की बाधाओं को दूर करें।",
        },
    },
    "custom_hiring_center": {
        "kn": {
            "name": "ಕಸ್ಟಮ್ ಹೈರಿಂಗ್ ಕೇಂದ್ರ (ಪವರ್ ಟಿಲ್ಲರ್, ಬ್ರಷ್ ಕಟ್ಟರ್ ಮತ್ತು ಡ್ರೋನ್)",
            "subsidy_support": "SMAM / ಕೃಷಿ ಯಂತ್ರಧಾರೆ 40% - 50% ಯಂತ್ರೋಪಕರಣ ಸಬ್ಸಿಡಿ",
            "description": "ಬಿತ್ತನೆ ಮತ್ತು ಕೊಯ್ಲು ಸಮಯದಲ್ಲಿ ನೆರೆಯ ಸಣ್ಣ ರೈತರಿಗೆ ಗಂಟೆ/ಎಕರೆ ದರದಲ್ಲಿ ಪವರ್ ಟಿಲ್ಲರ್, ಸ್ಪ್ರೇಯರ್ ಮತ್ತು ಮೇವು ಕತ್ತರಿಸುವ ಯಂತ್ರಗಳನ್ನು ಬಾಡಿಗೆಗೆ ನೀಡಿ.",
        },
        "hi": {
            "name": "कस्टम हायरिंग सेंटर (पावर टिलर, ब्रश कटर एवं ड्रोन)",
            "subsidy_support": "SMAM / कृषि यंत्रधारे 40% - 50% मशीनरी सब्सिडी",
            "description": "बुवाई और कटाई के व्यस्त समय में पड़ोसी छोटे किसानों को प्रति घंटा/प्रति एकड़ दर पर पावर टिलर, स्प्रेयर और चारा कटर किराए पर दें।",
        },
    },
    "mini_grading_cold_storage": {
        "kn": {
            "name": "ಮಿನಿ ಗ್ರೇಡಿಂಗ್, ವಿಂಗಡಣೆ ಮತ್ತು ಸೌರಶಕ್ತಿ ಶೀತಲ ಗೃಹ ಘಟಕ",
            "subsidy_support": "MIDH / AIF 3% ಬಡ್ಡಿ ರಿಯಾಯಿತಿ + 35% ಕೋಲ್ಡ್-ಚೈನ್ ಬಂಡವಾಳ ಸಬ್ಸಿಡಿ",
            "description": "ಕೊಯ್ಲು ಸಮಯದ ಬೆಲೆ ಕುಸಿತವನ್ನು ತಪ್ಪಿಸಿ ಹೆಚ್ಚಿನ ಬೆಲೆ ಸಿಗುವ ಅವಧಿಯಲ್ಲಿ ಮಾರಾಟ ಮಾಡಲು ಶುಂಠಿ, ತರಕಾರಿ ಮತ್ತು ಮಸಾಲೆಗಳನ್ನು ವಿಂಗಡಿಸಿ, ಸಂಸ್ಕರಿಸಿ ಮತ್ತು ಶೇಖರಿಸಿ.",
        },
        "hi": {
            "name": "मिनी ग्रेडिंग, छंटाई एवं सौर कोल्ड स्टोरेज इकाई",
            "subsidy_support": "MIDH / AIF 3% ब्याज सब्सिडी + 35% कोल्ड-चेन पूंजी सब्सिडी",
            "description": "कटाई के समय कम कीमतों से बचने और उच्च मौसमी भाव में बेचने के लिए अदरक, सब्जियों और मसालों की ग्रेडिंग, क्यूरिंग और भंडारण करें।",
        },
    },
}


def _localize_payback_period(payback: Optional[str], short: str) -> Optional[str]:
    if not payback or short not in SUPPORTED_LOCALES:
        return None
    m = _PAYBACK_MONTHS_RE.match(payback.strip())
    if m:
        span = m.group(1)
        return f"{span} ತಿಂಗಳುಗಳು" if short == "kn" else f"{span} महीने"
    return None


def _localize_business_idea(idea: Dict[str, Any], short: str) -> Dict[str, Any]:
    if short not in SUPPORTED_LOCALES:
        return {
            **idea,
            "localized_name": None,
            "localized_category": None,
            "localized_tier": None,
            "localized_payback_period": None,
            "localized_risk_level": None,
            "localized_subsidy_support": None,
            "localized_description": None,
        }

    idea_id = str(idea.get("id") or "")
    idea_tr = _BUSINESS_IDEAS_I18N.get(idea_id, {}).get(short, {})
    cat_tr = _IDEA_CATEGORIES_I18N.get(str(idea.get("category") or ""), {}).get(short)
    tier_tr = _IDEA_TIERS_I18N.get(str(idea.get("tier") or ""), {}).get(short)
    risk_tr = _RISK_LEVELS_I18N.get(str(idea.get("risk_level") or ""), {}).get(short)
    payback_tr = _localize_payback_period(idea.get("payback_period"), short)

    return {
        **idea,
        "localized_name": idea_tr.get("name"),
        "localized_category": cat_tr,
        "localized_tier": tier_tr,
        "localized_payback_period": payback_tr,
        "localized_risk_level": risk_tr,
        "localized_subsidy_support": idea_tr.get("subsidy_support"),
        "localized_description": idea_tr.get("description"),
    }


def localize_allocate_response(
    payload: Dict[str, Any],
    language: str = "en",
) -> Dict[str, Any]:
    """
    Enrich `/api/finance/wealth/allocate` response with Kannada ('kn') or Hindi ('hi')
    localized surplus tier and business idea fields while preserving all canonical keys.
    """
    short = _short_lang(language)
    out = dict(payload)
    out["language"] = language

    matched = payload.get("matched_business_ideas") or []
    stretch = payload.get("stretch_business_ideas") or []

    if short not in SUPPORTED_LOCALES:
        out["localized_surplus_tier"] = None
    else:
        tier_key = str(payload.get("surplus_tier") or "")
        out["localized_surplus_tier"] = _SURPLUS_TIERS_I18N.get(tier_key, {}).get(short)

    out["matched_business_ideas"] = [_localize_business_idea(i, short) for i in matched]
    out["stretch_business_ideas"] = [_localize_business_idea(i, short) for i in stretch]
    return out


# ============================================================================
# 2. GOAL-BASED INVESTMENT PLANNER
# ============================================================================

_RISK_PROFILES_I18N: Dict[str, Dict[str, Dict[str, str]]] = {
    "low": {
        "kn": {
            "label": "ಸುರಕ್ಷತೆ-ಪ್ರಧಾನ ಬಂಡವಾಳ ರಕ್ಷಣೆ",
            "summary": "ಮಿತವಾದ ಮಾರುಕಟ್ಟೆ ಹೂಡಿಕೆಗೆ ಮುನ್ನ ಖಚಿತ ಮೂಲಧನ ರಕ್ಷಣೆ, ತುರ್ತು ಆರೋಗ್ಯ/ಜೀವ ವಿಮೆ ಮತ್ತು ನಿರೀಕ್ಷಿತ ಸ್ಥಿರ ಆದಾಯಕ್ಕೆ ಆದ್ಯತೆ ನೀಡುತ್ತದೆ.",
        },
        "hi": {
            "label": "सुरक्षा-प्रथम पूंजी संरक्षण",
            "summary": "मध्यम बाजार निवेश से पहले गारंटीकृत मूलधन सुरक्षा, आपातकालीन स्वास्थ्य/जीवन बीमा और अनुमानित निश्चित रिटर्न को प्राथमिकता देता है।",
        },
    },
    "moderate": {
        "kn": {
            "label": "ಸಮತೋಲಿತ ಗ್ರಾಮೀಣ ಸಂಪತ್ತು ನಿರ್ಮಾಣ",
            "summary": "ಹಣದುಬ್ಬರವನ್ನು ಮೀರಿಸಲು ದ್ರವ್ಯ ಸ್ಥಿರ ಠೇವಣಿಗಳು ಮತ್ತು ಸರ್ಕಾರಿ ಬೆಂಬಲಿತ ತೆರಿಗೆ-ಮುಕ್ತ ಚಕ್ರಬಡ್ಡಿಯನ್ನು ಶಿಸ್ತುಬದ್ಧ ಇಂಡೆಕ್ಸ್/ಹೈಬ್ರಿಡ್ SIP ಗಳೊಂದಿಗೆ ಸಮತೋಲನಗೊಳಿಸುತ್ತದೆ.",
        },
        "hi": {
            "label": "संतुलित ग्रामीण संपत्ति निर्माता",
            "summary": "महंगाई को मात देने के लिए तरल सावधि जमा (FD) और सरकारी समर्थित कर-मुक्त चक्रवृद्धि को अनुशासित इंडेक्स/हाइब्रिड SIP के साथ संतुलित करता है।",
        },
    },
    "growth": {
        "kn": {
            "label": "ದೀರ್ಘಾವಧಿಯ ಸಂಪತ್ತು ವೃದ್ಧಿ ಚಕ್ರಬಡ್ಡಿ",
            "summary": "ಅಗತ್ಯ ವಿಮೆ ಮತ್ತು FD ಸುರಕ್ಷತಾ ಕವಚವನ್ನು ಉಳಿಸಿಕೊಂಡು ಬಹು-ವರ್ಷದ ಗುರಿಗಳಿಗಾಗಿ ದೀರ್ಘಾವಧಿಯ ಈಕ್ವಿಟಿ SIP ಚಕ್ರಬಡ್ಡಿಯನ್ನು ಗರಿಷ್ಠಗೊಳಿಸುತ್ತದೆ.",
        },
        "hi": {
            "label": "दीर्घकालिक संपत्ति चक्रवृद्धि",
            "summary": "आवश्यक बीमा और FD सुरक्षा कवच बनाए रखते हुए बहु-वर्षीय लक्ष्यों के लिए दीर्घकालिक इक्विटी SIP चक्रवृद्धि को अधिकतम करता है।",
        },
    },
}

_ALLOCATION_BUCKETS_I18N: Dict[str, Dict[str, Dict[str, Any]]] = {
    "insurance": {
        "kn": {
            "category": "ವಿಮೆ (PMJJBY, PMSBY, ಟರ್ಮ್ ಮತ್ತು ಆರೋಗ್ಯ)",
            "expected_return_note": "ಅಪಾಯ ರಕ್ಷಣೆ (ಆಸ್ತಿ ನಷ್ಟ ಶೂನ್ಯ ಕವಚ)",
            "instruments": [
                "PMJJBY (₹2 ಲಕ್ಷ ಜೀವ ವಿಮೆಗೆ ವರ್ಷಕ್ಕೆ ₹436)",
                "PMSBY (₹2 ಲಕ್ಷ ಅಪಘಾತ ವಿಮೆಗೆ ವರ್ಷಕ್ಕೆ ₹20)",
                "ಕುಟುಂಬ ಆರೋಗ್ಯ ವಿಮೆ / ಆಯುಷ್ಮಾನ್ ಭಾರತ್ / ಯಶಸ್ವಿನಿ + ಶುದ್ಧ ಟರ್ಮ್ ಜೀವ ವಿಮೆ",
            ],
            "rationale": "ಲಾಭದ ಹಿಂದೆ ಹೋಗುವ ಮುನ್ನ ದಿಢೀರ್ ವೈದ್ಯಕೀಯ ವೆಚ್ಚ ಅಥವಾ ಆದಾಯ ನಷ್ಟದಿಂದ ಕೃಷಿ ಬಂಡವಾಳ ಮತ್ತು ಕುಟುಂಬದ ಮೀಸಲು ಹಣವನ್ನು ರಕ್ಷಿಸುತ್ತದೆ.",
        },
        "hi": {
            "category": "बीमा (PMJJBY, PMSBY, टर्म एवं स्वास्थ्य)",
            "expected_return_note": "जोखिम सुरक्षा (शून्य संपत्ति हानि कवच)",
            "instruments": [
                "PMJJBY (₹2 लाख जीवन बीमा के लिए ₹436/वर्ष)",
                "PMSBY (₹2 लाख दुर्घटना बीमा के लिए ₹20/वर्ष)",
                "पारिवारिक स्वास्थ्य बीमा / आयुष्मान भारत / यशस्विनी + शुद्ध टर्म जीवन बीमा",
            ],
            "rationale": "रिटर्न के पीछे भागने से पहले अचानक चिकित्सा बिल या आय हानि से कृषि पूंजी और पारिवारिक बचत की रक्षा करता है।",
        },
    },
    "fd": {
        "kn": {
            "category": "ಬ್ಯಾಂಕ್ / ಅಂಚೆ ಕಚೇರಿ ಸ್ಥಿರ ಠೇವಣಿ (FD)",
            "expected_return_note": "ವಾರ್ಷಿಕ 6.7% – 7.5% (ಖಚಿತ ಆದಾಯ)",
            "instruments": [
                "ಅಂಚೆ ಕಚೇರಿ ಅವಧಿ ಠೇವಣಿ (1–5 ವರ್ಷ) ಮತ್ತು ಆವರ್ತಕ ಠೇವಣಿ (RD)",
                "ಕೊಯ್ಲು/ತುರ್ತು ಸಂದರ್ಭದಲ್ಲಿ ತಕ್ಷಣ ಹಣ ಪಡೆಯಲು ಸ್ವೀಪ್-ಇನ್ ಬ್ಯಾಂಕ್ FD",
                "ಹಿರಿಯ ನಾಗರಿಕರ ಉಳಿತಾಯ ಯೋಜನೆ (ಪೋಷಕರು 60+ ವರ್ಷದವರಾಗಿದ್ದರೆ)",
            ],
            "rationale": "ಸಮೀಪದ ಅವಧಿಯ ಕೃಷಿ, ವೈದ್ಯಕೀಯ ಮತ್ತು ಯಂತ್ರೋಪಕರಣ ನಿಧಿಯನ್ನು ಖಚಿತ ಬಂಡವಾಳ ಸುರಕ್ಷತೆಯೊಂದಿಗೆ ಸುಲಭವಾಗಿ ಲಭ್ಯವಿರುವಂತೆ ಇಡುತ್ತದೆ.",
        },
        "hi": {
            "category": "बैंक / डाकघर सावधि जमा (FD)",
            "expected_return_note": "6.7% – 7.5% वार्षिक (गारंटीकृत)",
            "instruments": [
                "डाकघर सावधि जमा (1–5 वर्ष) एवं आवर्ती जमा (RD)",
                "कटाई/आपातकाल में तुरंत नकदी के लिए स्वीप-इन बैंक FD",
                "वरिष्ठ नागरिक बचत योजना (यदि माता-पिता 60+ वर्ष के हैं)",
            ],
            "rationale": "निकट अवधि की खेती, चिकित्सा और मशीनरी निधि को गारंटीकृत पूंजी सुरक्षा के साथ तरल बनाए रखता है।",
        },
    },
    "ppf_kvp_sgb": {
        "kn": {
            "category": "PPF / NSC / SSY ಮತ್ತು ಗೋಲ್ಡ್ ETF ಗಳು",
            "expected_return_note": "ವಾರ್ಷಿಕ 7.1% – 10.5% (ಸರ್ಕಾರಿ ಸ್ಥಿರ + ಗೋಲ್ಡ್ ETF)",
            "instruments": [
                "ಸಾರ್ವಜನಿಕ ಭವಿಷ್ಯ ನಿಧಿ (PPF — 7.1% EEE ತೆರಿಗೆ-ಮುಕ್ತ ಸರ್ಕಾರಿ ಖಾತರಿಯ ಚಕ್ರಬಡ್ಡಿ)",
                "ಸರ್ಕಾರಿ ಬೆಂಬಲಿತ ಸ್ಥಿರ ಆದಾಯಕ್ಕಾಗಿ ರಾಷ್ಟ್ರೀಯ ಉಳಿತಾಯ ಪತ್ರ (NSC) ಮತ್ತು ಸುಕನ್ಯಾ ಸಮೃದ್ಧಿ ಯೋಜನೆ (SSY)",
                "ಗೋಲ್ಡ್ ETF / ಗೋಲ್ಡ್ ಮ್ಯೂಚುಯಲ್ ಫಂಡ್ SIP (ಶೂನ್ಯ ತಯಾರಿಕೆ ಶುಲ್ಕದೊಂದಿಗೆ ಸುಲಭ ಚಿನ್ನ ಹೂಡಿಕೆ)",
                "ಕಿಸಾನ್ ವಿಕಾಸ ಪತ್ರ (KVP — ಸರ್ಕಾರಿ ಬೆಂಬಲಿತ ಸ್ಥಿರ ನಿಧಿ ವೃದ್ಧಿ)",
            ],
            "rationale": "ಮದುವೆ ಚಿನ್ನದ ಯೋಜನೆ, ಮಕ್ಕಳ ಶಿಕ್ಷಣ ಮತ್ತು ನಿವೃತ್ತಿಗಾಗಿ ಸರ್ಕಾರಿ ಬೆಂಬಲಿತ ಸ್ಥಿರ ಆದಾಯವನ್ನು (PPF/NSC/SSY) ಸುಲಭ ನಗದೀಕರಿಸಬಹುದಾದ ಗೋಲ್ಡ್ ETF / ಗೋಲ್ಡ್ ಮ್ಯೂಚುಯಲ್ ಫಂಡ್ SIP ಗಳೊಂದಿಗೆ ಸಂಯೋಜಿಸುತ್ತದೆ.",
        },
        "hi": {
            "category": "PPF / NSC / SSY एवं गोल्ड ETF",
            "expected_return_note": "7.1% – 10.5% वार्षिक (सरकारी निश्चित + गोल्ड ETF)",
            "instruments": [
                "पब्लिक प्रोविडेंट फंड (PPF — 7.1% EEE कर-मुक्त सरकारी समर्थित चक्रवृद्धि)",
                "सरकारी समर्थित निश्चित रिटर्न के लिए राष्ट्रीय बचत पत्र (NSC) एवं सुकन्या समृद्धि योजना (SSY)",
                "गोल्ड ETF / गोल्ड म्यूचुअल फंड SIP (शून्य मेकिंग चार्ज के साथ तरल सोना निवेश)",
                "किसान विकास पत्र (KVP — सरकारी समर्थित निश्चित कोष वृद्धि)",
            ],
            "rationale": "विवाह स्वर्ण योजना, बच्चों की शिक्षा और सेवानिवृत्ति के लिए सरकारी समर्थित निश्चित रिटर्न (PPF/NSC/SSY) को तरल गोल्ड ETF / गोल्ड म्यूचुअल फंड SIP के साथ जोड़ता है।",
        },
    },
    "mutual_funds": {
        "kn": {
            "category": "ಮ್ಯೂಚುಯಲ್ ಫಂಡ್‌ಗಳು (SIP/ಇಂಡೆಕ್ಸ್/ಹೈಬ್ರಿಡ್)",
            "expected_return_note": "ವಾರ್ಷಿಕ 10.0% – 13.5% (ಮಾರುಕಟ್ಟೆ ಆಧಾರಿತ ದೀರ್ಘಾವಧಿ)",
            "instruments": [
                "ನಿಫ್ಟಿ 50 ಇಂಡೆಕ್ಸ್ ಫಂಡ್ SIP (ಕಡಿಮೆ ವೆಚ್ಚದ ವಿಶಾಲ ಈಕ್ವಿಟಿ ಬೆಳವಣಿಗೆ)",
                "ಬ್ಯಾಲೆನ್ಸ್‌ಡ್ ಅಡ್ವಾಂಟೇಜ್ / ಕನ್ಸರ್ವೇಟಿವ್ ಹೈಬ್ರಿಡ್ ಫಂಡ್ (ಸ್ವಯಂ-ಸಮತೋಲಿತ)",
                "7+ ವರ್ಷಗಳ ಸಂಪತ್ತು ಗುರಿಗಳಿಗಾಗಿ ಫ್ಲೆಕ್ಸಿ-ಕ್ಯಾಪ್ ಈಕ್ವಿಟಿ SIP",
            ],
            "rationale": "ಶಿಸ್ತುಬದ್ಧ ಮಾಸಿಕ SIP ರೂಪಾಯಿ-ವೆಚ್ಚ ಸರಾಸರಿ ಮೂಲಕ 5–15 ವರ್ಷಗಳ ಅವಧಿಯಲ್ಲಿ ಹಣದುಬ್ಬರವನ್ನು ಮೀರಿಸುತ್ತದೆ.",
        },
        "hi": {
            "category": "म्यूचुअल फंड (SIP/इंडेक्स/हाइब्रिड)",
            "expected_return_note": "10.0% – 13.5% वार्षिक (बाजार से जुड़ा दीर्घकालिक)",
            "instruments": [
                "निफ्टी 50 इंडेक्स फंड SIP (कम लागत वाली व्यापक इक्विटी वृद्धि)",
                "बैलेंस्ड एडवांटेज / कंजर्वेटिव हाइब्रिड फंड (स्वतः संतुलित)",
                "7+ वर्ष के संपत्ति लक्ष्यों के लिए फ्लेक्सी-कैप इक्विटी SIP",
            ],
            "rationale": "अनुशासित मासिक SIP रुपया-लागत औसत के माध्यम से 5–15 वर्षों की अवधि में महंगाई को मात देता है।",
        },
    },
}

_HORIZONS_I18N: Dict[str, Dict[str, str]] = {
    "8 - 15 years": {"kn": "8 - 15 ವರ್ಷಗಳು", "hi": "8 - 15 वर्ष"},
    "5 - 10 years": {"kn": "5 - 10 ವರ್ಷಗಳು", "hi": "5 - 10 वर्ष"},
    "2 - 5 years": {"kn": "2 - 5 ವರ್ಷಗಳು", "hi": "2 - 5 वर्ष"},
    "15+ years": {"kn": "15+ ವರ್ಷಗಳು", "hi": "15+ वर्ष"},
    "Immediate (0 - 12 months)": {"kn": "ತಕ್ಷಣ (0 - 12 ತಿಂಗಳುಗಳು)", "hi": "तत्काल (0 - 12 महीने)"},
    "3 - 7 years": {"kn": "3 - 7 ವರ್ಷಗಳು", "hi": "3 - 7 वर्ष"},
}

_COMMITMENTS_I18N: Dict[str, Dict[str, Dict[str, Any]]] = {
    "child_education": {
        "kn": {
            "label": "ಮಕ್ಕಳ ಉನ್ನತ ಶಿಕ್ಷಣ",
            "recommended_instruments": [
                "PPF (15-ವರ್ಷದ ತೆರಿಗೆ-ಮುಕ್ತ)",
                "ನಿಫ್ಟಿ 50 / ಫ್ಲೆಕ್ಸಿ-ಕ್ಯಾಪ್ ಮ್ಯೂಚುಯಲ್ ಫಂಡ್ SIP",
                "ಸುಕನ್ಯಾ ಸಮೃದ್ಧಿ ಯೋಜನೆ (ಹೆಣ್ಣು ಮಗುವಿಗಾಗಿ)",
            ],
            "reason": "ಶಿಕ್ಷಣ ವೆಚ್ಚಗಳು ವಾರ್ಷಿಕ ~8–10% ಹೆಚ್ಚಾಗುತ್ತವೆ; ಬೆಳವಣಿಗೆಗಾಗಿ ಈಕ್ವಿಟಿ ಇಂಡೆಕ್ಸ್ SIP ಅನ್ನು PPF/SSY ಸರ್ಕಾರಿ ಸುರಕ್ಷತೆಯೊಂದಿಗೆ ಸಂಯೋಜಿಸುವುದರಿಂದ ಹಣದುಬ್ಬರ ಮೀರಿಸುವ ಕಾಲೇಜು ನಿಧಿ ನಿರ್ಮಾಣವಾಗುತ್ತದೆ.",
        },
        "hi": {
            "label": "बच्चों की उच्च शिक्षा",
            "recommended_instruments": [
                "PPF (15-वर्ष कर-मुक्त)",
                "निफ्टी 50 / फ्लेक्सी-कैप म्यूचुअल फंड SIP",
                "सुकन्या समृद्धि योजना (बालिका के लिए)",
            ],
            "reason": "शिक्षा लागत सालाना ~8–10% बढ़ती है; वृद्धि के लिए इक्विटी इंडेक्स SIP को PPF/SSY सरकारी सुरक्षा के साथ जोड़ने से महंगाई को मात देने वाला कॉलेज कोष बनता है।",
        },
    },
    "marriage": {
        "kn": {
            "label": "ಕುಟುಂಬದ ಮದುವೆ ನಿಧಿ",
            "recommended_instruments": [
                "ಗೋಲ್ಡ್ ETF / ಗೋಲ್ಡ್ ಮ್ಯೂಚುಯಲ್ ಫಂಡ್ SIP ಗಳು",
                "PPF / NSC / SSY (ಸರ್ಕಾರಿ ಬೆಂಬಲಿತ ಸ್ಥಿರ ಆದಾಯ)",
                "ಕಿಸಾನ್ ವಿಕಾಸ ಪತ್ರ (KVP) / ಅಂಚೆ ಕಚೇರಿ ಅವಧಿ ಠೇವಣಿ",
            ],
            "reason": "ಗೋಲ್ಡ್ ETF / ಗೋಲ್ಡ್ ಮ್ಯೂಚುಯಲ್ ಫಂಡ್ SIP ಗಳು ಶೂನ್ಯ ತಯಾರಿಕೆ ಶುಲ್ಕ ಮತ್ತು ಹೆಚ್ಚಿನ ನಗದೀಕರಣದೊಂದಿಗೆ ಚಿನ್ನದ ಬೆಲೆಗೆ ಅನುಗುಣವಾಗಿ ಬೆಳೆಯುತ್ತವೆ, ಆದರೆ PPF/NSC/SSY ಮತ್ತು KVP/ಅಂಚೆ ಕಚೇರಿ FD ಮದುವೆ ವೆಚ್ಚಕ್ಕೆ ಸರ್ಕಾರಿ ಬೆಂಬಲಿತ ಸ್ಥಿರ ಆದಾಯವನ್ನು ನೀಡುತ್ತವೆ.",
        },
        "hi": {
            "label": "पारिवारिक विवाह निधि",
            "recommended_instruments": [
                "गोल्ड ETF / गोल्ड म्यूचुअल फंड SIP",
                "PPF / NSC / SSY (सरकारी समर्थित निश्चित रिटर्न)",
                "किसान विकास पत्र (KVP) / डाकघर सावधि जमा",
            ],
            "reason": "गोल्ड ETF / गोल्ड म्यूचुअल फंड SIP उच्च तरलता और शून्य मेकिंग चार्ज के साथ सोने की कीमतों का अनुसरण करते हैं, जबकि PPF/NSC/SSY और KVP/डाकघर FD विवाह खर्चों के लिए सरकारी समर्थित निश्चित रिटर्न प्रदान करते हैं।",
        },
    },
    "land_tractor": {
        "kn": {
            "label": "ಭೂಮಿ ವಿಸ್ತರಣೆ / ಟ್ರ್ಯಾಕ್ಟರ್ ಮತ್ತು ಯಂತ್ರೋಪಕರಣ ಖರೀದಿ",
            "recommended_instruments": [
                "ಬ್ಯಾಂಕ್ / ಅಂಚೆ ಕಚೇರಿ FD ಮತ್ತು RD",
                "ಕನ್ಸರ್ವೇಟಿವ್ ಹೈಬ್ರಿಡ್ ಮ್ಯೂಚುಯಲ್ ಫಂಡ್",
                "NABARD ಮಾರ್ಜಿನ್-ಮನಿ ಮೀಸಲು ನಿಧಿ",
            ],
            "reason": "ಸಮೀಪದ ಅವಧಿಯ ಬಂಡವಾಳ ಖರೀದಿಗಳು ಈಕ್ವಿಟಿ ಮಾರುಕಟ್ಟೆ ಕುಸಿತವನ್ನು ತಡೆದುಕೊಳ್ಳಲಾರವು; ಸೂಕ್ತ ಅವಕಾಶ ಸಿಗುವವರೆಗೆ ಲಿಕ್ವಿಡ್ FD ಮತ್ತು ಕನ್ಸರ್ವೇಟಿವ್ ಹೈಬ್ರಿಡ್ ಫಂಡ್‌ಗಳು ನಿಮ್ಮ ಮುಂಗಡ ಪಾವತಿಯನ್ನು ರಕ್ಷಿಸುತ್ತವೆ.",
        },
        "hi": {
            "label": "भूमि विस्तार / ट्रैक्टर एवं मशीनरी खरीद",
            "recommended_instruments": [
                "बैंक / डाकघर FD एवं RD",
                "कंजर्वेटिव हाइब्रिड म्यूचुअल फंड",
                "NABARD मार्जिन-मनी आरक्षित निधि",
            ],
            "reason": "निकट अवधि की पूंजी खरीद इक्विटी बाजार की गिरावट का जोखिम नहीं उठा सकती; तरल FD और कंजर्वेटिव हाइब्रिड फंड सही सौदा मिलने तक आपकी डाउन-पेमेंट को सुरक्षित रखते हैं।",
        },
    },
    "retirement": {
        "kn": {
            "label": "ರೈತರ ನಿವೃತ್ತಿ ಮತ್ತು ವೃದ್ಧಾಪ್ಯ ಭದ್ರತೆ",
            "recommended_instruments": [
                "ಸಾರ್ವಜನಿಕ ಭವಿಷ್ಯ ನಿಧಿ (PPF)",
                "ಇಂಡೆಕ್ಸ್ ಮ್ಯೂಚುಯಲ್ ಫಂಡ್ SIP",
                "ಅಟಲ್ ಪಿಂಚಣಿ ಯೋಜನೆ / PM-KMY / NPS",
            ],
            "reason": "ಇಳಿ ವಯಸ್ಸಿನಲ್ಲಿ ಕುಟುಂಬದ ಗೌರವವು ಕೇವಲ ದೈಹಿಕ ಕೃಷಿ ಶ್ರಮದ ಮೇಲೆ ಅವಲಂಬಿತವಾಗದಂತೆ ಸ್ವತಂತ್ರ ಮಾಸಿಕ ಪಿಂಚಣಿ ಮತ್ತು ತೆರಿಗೆ-ಮುಕ್ತ ನಿವೃತ್ತಿ ನಿಧಿಯನ್ನು ನಿರ್ಮಿಸುತ್ತದೆ.",
        },
        "hi": {
            "label": "किसान सेवानिवृत्ति एवं वृद्धावस्था सुरक्षा",
            "recommended_instruments": [
                "पब्लिक प्रोविडेंट फंड (PPF)",
                "इंडेक्स म्यूचुअल फंड SIP",
                "अटल पेंशन योजना / PM-KMY / NPS",
            ],
            "reason": "एक स्वतंत्र मासिक पेंशन और कर-मुक्त सेवानिवृत्ति कोष बनाता है ताकि बाद के वर्षों में परिवार का सम्मान केवल शारीरिक कृषि श्रम पर निर्भर न रहे।",
        },
    },
    "emergency_medical": {
        "kn": {
            "label": "ವೈದ್ಯಕೀಯ ಮತ್ತು ಬೆಳೆ-ವಿಫಲತೆ ತುರ್ತು ನಿಧಿ",
            "recommended_instruments": [
                "PMSBY (₹20/ವರ್ಷ) ಮತ್ತು PMJJBY (₹436/ವರ್ಷ)",
                "ಆಯುಷ್ಮಾನ್ ಭಾರತ್ / ಯಶಸ್ವಿನಿ ಆರೋಗ್ಯ ವಿಮೆ + ಟರ್ಮ್ ಜೀವ ವಿಮೆ",
                "ಸ್ವೀಪ್-ಇನ್ ಬ್ಯಾಂಕ್ FD (3-6 ತಿಂಗಳ ವೆಚ್ಚ)",
            ],
            "reason": "ವೈದ್ಯಕೀಯ ಬಿಲ್ ಅಥವಾ ದಿಢೀರ್ ಬೆಳೆ ನಷ್ಟದಿಂದ ನೀವು 24% ಬಡ್ಡಿಯ ಖಾಸಗಿ ಸಾಲಕ್ಕೆ ಸಿಲುಕುವುದನ್ನು ತಡೆಯುತ್ತದೆ; ಆರೋಗ್ಯ ಮತ್ತು ಟರ್ಮ್ ವಿಮೆ ಭಾರಿ ಅಪಾಯವನ್ನು ತಡೆದರೆ ಸ್ವೀಪ್-ಇನ್ FD ತಕ್ಷಣ ನಗದು ಒದಗಿಸುತ್ತದೆ.",
        },
        "hi": {
            "label": "चिकित्सा एवं फसल-विफलता आपातकालीन बफर",
            "recommended_instruments": [
                "PMSBY (₹20/वर्ष) एवं PMJJBY (₹436/वर्ष)",
                "आयुष्मान भारत / यशस्विनी स्वास्थ्य बीमा + टर्म जीवन बीमा",
                "स्वीप-इन बैंक FD (3-6 महीने का खर्च)",
            ],
            "reason": "चिकित्सा बिल या अचानक फसल नुकसान से आपको 24% ब्याज वाले साहूकारी कर्ज में जाने से बचाता है; स्वास्थ्य और टर्म बीमा बड़े जोखिम को रोकते हैं जबकि स्वीप-इन FD तुरंत नकदी उपलब्ध रखती है।",
        },
    },
}

_CUSTOM_COMMITMENT_INSTRUMENTS_I18N: Dict[str, List[str]] = {
    "kn": [
        "ಸಮೀಪದ ಅವಧಿಯ ಭದ್ರತೆಗಾಗಿ ಅಂಚೆ ಕಚೇರಿ RD / ಬ್ಯಾಂಕ್ FD",
        "ಹಣದುಬ್ಬರ ರಕ್ಷಣೆಗಾಗಿ ಬ್ಯಾಲೆನ್ಸ್‌ಡ್ ಅಡ್ವಾಂಟೇಜ್ ಮ್ಯೂಚುಯಲ್ ಫಂಡ್ SIP",
    ],
    "hi": [
        "निकट अवधि की निश्चितता के लिए डाकघर RD / बैंक FD",
        "महंगाई से सुरक्षा के लिए बैलेंस्ड एडवांटेज म्यूचुअल फंड SIP",
    ],
}


def _localize_allocation_bucket(bucket: Dict[str, Any], short: str) -> Dict[str, Any]:
    if short not in SUPPORTED_LOCALES:
        return {
            **bucket,
            "localized_category": None,
            "localized_expected_return_note": None,
            "localized_instruments": None,
            "localized_rationale": None,
        }

    key = str(bucket.get("key") or "")
    tr = _ALLOCATION_BUCKETS_I18N.get(key, {}).get(short)
    if not tr:
        return {
            **bucket,
            "localized_category": None,
            "localized_expected_return_note": None,
            "localized_instruments": None,
            "localized_rationale": None,
        }

    return {
        **bucket,
        "localized_category": tr["category"],
        "localized_expected_return_note": tr["expected_return_note"],
        "localized_instruments": list(tr["instruments"]),
        "localized_rationale": tr["rationale"],
    }


def _localize_commitment_item(item: Dict[str, Any], short: str) -> Dict[str, Any]:
    if short not in SUPPORTED_LOCALES:
        return {
            **item,
            "localized_label": None,
            "localized_horizon": None,
            "localized_recommended_instruments": None,
            "localized_reason": None,
        }

    comm_key = str(item.get("commitment") or "").strip().lower()
    horizon_raw = str(item.get("horizon") or "").strip()
    horizon_loc = _HORIZONS_I18N.get(horizon_raw, {}).get(short)
    if not horizon_loc and horizon_raw:
        m = re.match(r"^([0-9]+(?:\s*-\s*[0-9]+)?\+?)\s*years?$", horizon_raw, re.IGNORECASE)
        if m:
            span = m.group(1)
            horizon_loc = f"{span} ವರ್ಷಗಳು" if short == "kn" else f"{span} वर्ष"

    tr = _COMMITMENTS_I18N.get(comm_key, {}).get(short)
    if tr:
        return {
            **item,
            "localized_label": tr["label"],
            "localized_horizon": horizon_loc,
            "localized_recommended_instruments": list(tr["recommended_instruments"]),
            "localized_reason": tr["reason"],
        }

    # Custom commitment fallback
    raw_comm = str(item.get("commitment") or item.get("label") or "").strip()
    display_label = str(item.get("label") or raw_comm.replace("_", " ").title())
    if short == "kn":
        loc_label = f"{display_label} ಗುರಿ"
        loc_reason = (
            f"'{raw_comm}' ಗುರಿಗಾಗಿ ಪ್ರತ್ಯೇಕ ನಿಯಮಿತ ಉಳಿತಾಯವನ್ನು ಮೀಸಲಿಡಿ, "
            "ಇದರಿಂದ ಕೃಷಿ ನಿರ್ವಹಣಾ ಹಣವು ವೈಯಕ್ತಿಕ ಗುರಿಗಳ ಉಳಿತಾಯದಿಂದ ಪ್ರತ್ಯೇಕವಾಗಿರುತ್ತದೆ."
        )
    else:
        loc_label = f"{display_label} लक्ष्य"
        loc_reason = (
            f"'{raw_comm}' के लिए एक अलग नियमित बचत राशि निर्धारित करें "
            "ताकि खेती का नकद प्रवाह व्यक्तिगत लक्ष्यों की बचत से अलग रहे।"
        )

    return {
        **item,
        "localized_label": loc_label,
        "localized_horizon": horizon_loc or ("3 - 7 ವರ್ಷಗಳು" if short == "kn" else "3 - 7 वर्ष"),
        "localized_recommended_instruments": list(_CUSTOM_COMMITMENT_INSTRUMENTS_I18N[short]),
        "localized_reason": loc_reason,
    }


def localize_invest_plan_response(
    payload: Dict[str, Any],
    language: str = "en",
) -> Dict[str, Any]:
    """
    Enrich `/api/finance/wealth/invest-plan` response with Kannada ('kn') or Hindi ('hi')
    risk labels, allocation bucket details, and commitment guidance while preserving
    all canonical English fields.
    """
    short = _short_lang(language)
    out = dict(payload)
    out["language"] = language

    allocations = payload.get("allocations") or []
    commitments = payload.get("commitment_guidance") or []

    if short not in SUPPORTED_LOCALES:
        out["localized_risk_label"] = None
        out["localized_risk_summary"] = None
    else:
        risk_key = str(payload.get("risk_profile") or "").strip().lower()
        risk_tr = _RISK_PROFILES_I18N.get(risk_key, {}).get(short, {})
        out["localized_risk_label"] = risk_tr.get("label")
        out["localized_risk_summary"] = risk_tr.get("summary")

    out["allocations"] = [_localize_allocation_bucket(b, short) for b in allocations]
    out["commitment_guidance"] = [_localize_commitment_item(c, short) for c in commitments]
    return out


# ============================================================================
# 3. PAN LOANS & DEBT-AVALANCHE PLAN
# ============================================================================

_STRATEGIES_I18N: Dict[str, Dict[str, str]] = {
    "Debt-Free / Zero Active Liabilities": {
        "kn": "ಸಾಲ-ಮುಕ್ತ / ಶೂನ್ಯ ಸಕ್ರಿಯ ಬಾಕಿ ಸಾಲಗಳು",
        "hi": "ऋण-मुक्त / शून्य सक्रिय देनदारियां",
    },
    "Debt Avalanche (Highest Interest Rate First)": {
        "kn": "ಡೆಟ್ ಅವಲಾಂಚ್ ತಂತ್ರ (ಅತ್ಯಧಿಕ ಬಡ್ಡಿ ದರದ ಸಾಲ ಮೊದಲು)",
        "hi": "डेट एवलॉन्च रणनीति (सबसे अधिक ब्याज दर वाला ऋण पहले)",
    },
}

_PAYOFF_ACTIONS_I18N: Dict[str, Dict[str, str]] = {
    "Full Closure": {"kn": "ಸಂಪೂರ್ಣ ಮುಕ್ತಾಯ", "hi": "पूर्ण समापन"},
    "Partial Principal Prepayment": {
        "kn": "ಭಾಗಶಃ ಅಸಲು ಮುಂಗಡ ಪಾವತಿ",
        "hi": "आंशिक मूलधन पूर्व-भुगतान",
    },
}

_REFINANCING_OPTIONS_I18N: Dict[str, Dict[str, Dict[str, str]]] = {
    "Kisan Credit Card (KCC) Crop & Allied Loan": {
        "kn": {
            "option": "ಕಿಸಾನ್ ಕ್ರೆಡಿಟ್ ಕಾರ್ಡ್ (KCC) ಬೆಳೆ ಮತ್ತು ಪೂರಕ ಸಾಲ",
            "typical_range": "4.0% ಪರಿಣಾಮಕಾರಿ ದರ (7% ಮೂಲ ದರ ಮೈನಸ್ 3% ಸಮಯೋಚಿತ ಮರುಪಾವತಿ ಪ್ರೋತ್ಸಾಹಧನ)",
            "best_for": "₹2,00,000 ವರೆಗೆ ಭದ್ರತೆ ರಹಿತವಾಗಿ 18%–24% ಅನೌಪಚಾರಿಕ ಲೇವಾದೇವಿದಾರರ ಮತ್ತು ಇನ್‌ಪುಟ್ ಡೀಲರ್ ಸಾಲವನ್ನು ಬದಲಾಯಿಸಲು (ಜೊತೆಗೆ ₹2,00,000 ಹೈನುಗಾರಿಕೆ ಉಪ-ಮಿತಿ).",
        },
        "hi": {
            "option": "किसान क्रेडिट कार्ड (KCC) फसल एवं संबद्ध ऋण",
            "typical_range": "4.0% प्रभावी दर (7% आधार दर घटाकर 3% समय पर चुकौती प्रोत्साहन)",
            "best_for": "₹2,00,000 तक बिना गारंटी के 18%–24% अनौपचारिक साहूकार और इनपुट डीलर ऋण को बदलने के लिए (साथ ही ₹2,00,000 डेयरी उप-सीमा)।",
        },
    },
    "SBI / Canara Bank Agri Gold Loan": {
        "kn": {
            "option": "SBI / ಕೆನರಾ ಬ್ಯಾಂಕ್ ಕೃಷಿ ಚಿನ್ನದ ಸಾಲ",
            "typical_range": "ವಾರ್ಷಿಕ 8.5% – 9.5%",
            "best_for": "ಮನೆಯ ಚಿನ್ನಾಭರಣಗಳನ್ನು ಬಳಸಿ ದುಬಾರಿ ವೈಯಕ್ತಿಕ ಅಥವಾ ಮೈಕ್ರೋಫೈನಾನ್ಸ್ ಸಾಲಗಳನ್ನು ಅದೇ ದಿನ ತ್ವರಿತವಾಗಿ ಮರುಹಣಕಾಸು ಮಾಡಲು.",
        },
        "hi": {
            "option": "SBI / केनरा बैंक कृषि गोल्ड लोन",
            "typical_range": "8.5% – 9.5% वार्षिक",
            "best_for": "घरेलू सोने के आभूषणों का उपयोग करके महंगे व्यक्तिगत या माइक्रोफाइनेंस ऋणों को उसी दिन शीघ्र रीफाइनेंस करने के लिए।",
        },
    },
    "NABARD Subsidized Term Loans (AHIDF / Farm Mechanization)": {
        "kn": {
            "option": "NABARD ಸಬ್ಸಿಡಿ ಅವಧಿ ಸಾಲಗಳು (AHIDF / ಕೃಷಿ ಯಾಂತ್ರೀಕರಣ)",
            "typical_range": "ವಾರ್ಷಿಕ 6.5% – 9.0% (3% ಬಡ್ಡಿ ರಿಯಾಯಿತಿ / ಬಂಡವಾಳ ಸಬ್ಸಿಡಿ ಸಹಿತ)",
            "best_for": "ಟ್ರ್ಯಾಕ್ಟರ್‌ಗಳು, ಸೂಕ್ಷ್ಮ ನೀರಾವರಿ, ಸೌರ ಪಂಪ್‌ಗಳು ಮತ್ತು ಹೈನುಗಾರಿಕೆ/ಮೌಲ್ಯವರ್ಧನೆ ಮೂಲಸೌಕರ್ಯವನ್ನು ಮರುಹಣಕಾಸು ಮಾಡಲು ಅಥವಾ ಹಣಕಾಸು ಒದಗಿಸಲು.",
        },
        "hi": {
            "option": "NABARD सब्सिडी वाले टर्म लोन (AHIDF / कृषि मशीनीकरण)",
            "typical_range": "6.5% – 9.0% वार्षिक (3% ब्याज सब्सिडी / पूंजी अनुदान सहित)",
            "best_for": "ट्रैक्टर, सूक्ष्म सिंचाई, सौर पंप और डेयरी/मूल्य-संवर्धन अवसंरचना को रीफाइनेंस या वित्तपोषित करने के लिए।",
        },
    },
}

_SUMMARY_CLOSE_FIRST_RE = re.compile(
    r"^Close '(.+?)' \(([0-9]+(?:\.[0-9]+)?)% p\.a\.\) first using your surplus\.\s*"
    r"Allocating ₹([0-9,]+(?:\.[0-9]+)?) saves ₹([0-9,]+(?:\.[0-9]+)?)/year in interest\.$"
)

_SUMMARY_TARGET_RE = re.compile(
    r"^Target '(.+?)' \(([0-9]+(?:\.[0-9]+)?)% p\.a\.\) first as surplus builds up,\s*"
    r"or refinance high-cost debt \(>9\.5%\) into KCC \(4%\) / Agri Gold Loan \(~9%\) to save up to ₹([0-9,]+(?:\.[0-9]+)?)/year\.$"
)


def _localize_summary_note(summary_note: Optional[str], short: str) -> Optional[str]:
    if not summary_note or short not in SUPPORTED_LOCALES:
        return None
    text = summary_note.strip()
    if not text:
        return None

    if text.lower().startswith("no active loans found"):
        if short == "kn":
            return "ಯಾವುದೇ ಸಕ್ರಿಯ ಸಾಲಗಳು ಕಂಡುಬಂದಿಲ್ಲ. ಹೂಡಿಕೆಗೆ ಲಭ್ಯವಿರುವ ಹೆಚ್ಚುವರಿ ಹಣವನ್ನು ತುರ್ತು ನಿಧಿ ಮತ್ತು ಸಂಪತ್ತು ವೃದ್ಧಿಸುವ ಹೂಡಿಕೆಗಳತ್ತ ಹರಿಸಿ."
        return "कोई सक्रिय ऋण नहीं मिला। निवेश योग्य अधिशेष को आपातकालीन निधि और संपत्ति बढ़ाने वाले निवेशों में लगाएं।"

    m_close = _SUMMARY_CLOSE_FIRST_RE.match(text)
    if m_close:
        lender, rate, allocated, saved = m_close.groups()
        if short == "kn":
            return (
                f"ನಿಮ್ಮ ಹೆಚ್ಚುವರಿ ಹಣವನ್ನು ಬಳಸಿಕೊಂಡು ಮೊದಲು '{lender}' ({rate}% ವಾರ್ಷಿಕ ಬಡ್ಡಿ) ಸಾಲವನ್ನು ಮುಕ್ತಾಯಗೊಳಿಸಿ. "
                f"₹{allocated} ಹಂಚಿಕೆ ಮಾಡುವುದರಿಂದ ವರ್ಷಕ್ಕೆ ₹{saved} ಬಡ್ಡಿ ಉಳಿತಾಯವಾಗುತ್ತದೆ."
            )
        return (
            f"अपने अधिशेष का उपयोग करके पहले '{lender}' ({rate}% वार्षिक ब्याज) को बंद करें। "
            f"₹{allocated} आवंटित करने से प्रति वर्ष ₹{saved} ब्याज की बचत होती है।"
        )

    m_target = _SUMMARY_TARGET_RE.match(text)
    if m_target:
        lender, rate, savings = m_target.groups()
        if short == "kn":
            return (
                f"ಹೆಚ್ಚುವರಿ ಹಣ ಸಂಗ್ರಹವಾಗುತ್ತಿದ್ದಂತೆ ಮೊದಲು '{lender}' ({rate}% ವಾರ್ಷಿಕ ಬಡ್ಡಿ) ಸಾಲವನ್ನು ಗುರಿಯಾಗಿಸಿ, "
                f"ಅಥವಾ ದುಬಾರಿ ಸಾಲಗಳನ್ನು (>9.5%) KCC (4%) / ಕೃಷಿ ಚಿನ್ನದ ಸಾಲಕ್ಕೆ (~9%) ಮರುಹಣಕಾಸು ಮಾಡಿ ವರ್ಷಕ್ಕೆ ₹{savings} ವರೆಗೆ ಉಳಿಸಿ."
            )
        return (
            f"जैसे-जैसे अधिशेष बढ़े, पहले '{lender}' ({rate}% वार्षिक ब्याज) को लक्षित करें, "
            f"या महंगे ऋण (>9.5%) को KCC (4%) / कृषि गोल्ड लोन (~9%) में रीफाइनेंस करके प्रति वर्ष ₹{savings} तक बचाएं।"
        )

    return None


def _localize_debt_plan(plan: Dict[str, Any], short: str) -> Dict[str, Any]:
    out = dict(plan)
    steps = plan.get("payoff_steps") or []
    alts = plan.get("refinancing_alternatives") or []

    if short not in SUPPORTED_LOCALES:
        out["localized_strategy"] = None
        out["localized_summary_note"] = None
        out["payoff_steps"] = [{**s, "localized_action": None} for s in steps]
        out["refinancing_alternatives"] = [
            {
                **a,
                "localized_option": None,
                "localized_typical_range": None,
                "localized_best_for": None,
            }
            for a in alts
        ]
        return out

    strategy_key = str(plan.get("strategy") or "")
    out["localized_strategy"] = _STRATEGIES_I18N.get(strategy_key, {}).get(short)
    out["localized_summary_note"] = _localize_summary_note(plan.get("summary_note"), short)
    out["payoff_steps"] = [
        {
            **s,
            "localized_action": _PAYOFF_ACTIONS_I18N.get(str(s.get("action") or ""), {}).get(short),
        }
        for s in steps
    ]

    loc_alts: List[Dict[str, Any]] = []
    for a in alts:
        opt_key = str(a.get("option") or "")
        tr = _REFINANCING_OPTIONS_I18N.get(opt_key, {}).get(short, {})
        loc_alts.append({
            **a,
            "localized_option": tr.get("option"),
            "localized_typical_range": tr.get("typical_range"),
            "localized_best_for": tr.get("best_for"),
        })
    out["refinancing_alternatives"] = loc_alts
    return out


def localize_pan_loans_response(
    payload: Dict[str, Any],
    language: str = "en",
) -> Dict[str, Any]:
    """
    Enrich `/api/finance/wealth/pan-loans` response with Kannada ('kn') or Hindi ('hi')
    debt-avalanche strategy, summary note, payoff actions, and refinancing alternatives
    while preserving all canonical English fields.
    """
    short = _short_lang(language)
    out = dict(payload)
    out["language"] = language

    for plan_key in ("action_plan", "debt_avalanche_plan"):
        plan = payload.get(plan_key)
        if isinstance(plan, dict):
            out[plan_key] = _localize_debt_plan(plan, short)

    return out
