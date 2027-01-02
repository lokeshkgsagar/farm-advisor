"""
Kannada (kn) and Hindi (hi) localization helpers for `/api/schemes/eligible` payloads.

All functions are pure and side-effect free: they return new dicts without mutating
input dicts or ORM objects. Canonical English fields (`title`, `summary`, `description`,
`category`, `status_badge`, `required_documents`, `checked_documents`,
`estimated_benefit_text`, `authority`, `ineligibility_reason`) are preserved intact
so existing tests, WhatsApp alerts, and checklist toggle matching never break.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple


SUPPORTED_LOCALES = ("kn", "hi")


def normalize_scheme_language(language: Optional[str]) -> str:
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
    return "en"


# ============================================================================
# SCHEME TITLES & SUMMARIES (ALL 13 SEEDED SCHEMES)
# ============================================================================

_SCHEME_TITLES_I18N: Dict[str, Dict[str, str]] = {
    "central-icar-fellowship": {
        "kn": "ಐಸಿಎಆರ್ ಮತ್ತು ಕೆವಿಕೆ ಯುವ ಕೃಷಿ ಫೆಲೋಶಿಪ್ ಹಾಗೂ ಮಾಸಿಕ ತರಬೇತಿ ಗೌರವಧನ",
        "hi": "आईसीएआर और केवीके युवा कृषि फेलोशिप एवं सटीक खेती वजीफा 2026-27",
    },
    "ka-pm-kusum": {
        "kn": "ಕರ್ನಾಟಕ ಕುಸುಮ್-ಬಿ ಯೋಜನೆ: ಸೌರಶಕ್ತಿ ಕೃಷಿ ಪಂಪ್‌ಸೆಟ್‌ಗೆ 80% ಭಾರಿ ಸಬ್ಸಿಡಿ",
        "hi": "कर्नाटक पीएम-कुसुम घटक बी: 80% सौर कृषि पंप सब्सिडी",
    },
    "ka-pmksy": {
        "kn": "ಸೂಕ್ಷ್ಮ ಹನಿ ನೀರಾವರಿ ಯೋಜನೆ: ಸಣ್ಣ ಮತ್ತು ಅತಿ ಸಣ್ಣ ರೈತರಿಗೆ 90% ಸಹಾಯಧನ",
        "hi": "प्रधानमंत्री कृषि सिंचाई योजना (PMKSY) ड्रिप और सूक्ष्म सिंचाई सब्सिडी",
    },
    "central-pmfby": {
        "kn": "ಪ್ರಧಾನ ಮಂತ್ರಿ ಫಸಲ್ ಬಿಮಾ ಯೋಜನೆ (PMFBY) ಹಿಂಗಾರು ಬೆಳೆ ವಿಮೆ ನೋಂದಣಿ ಅಂತಿಮ ಗಡುವು",
        "hi": "पीएमएफबीवाई (PMFBY) रबी 2026-27 फसल बीमा नामांकन और प्रीमियम अनुस्मारक",
    },
    "ka-parihara": {
        "kn": "ಕರ್ನಾಟಕ ಪರಿಹಾರ ತಂತ್ರಾಂಶ: ಅತಿವೃಷ್ಟಿ ಹಾಗೂ ಬರ ಪರಿಹಾರ ಇನ್‌ಪುಟ್ ಸಬ್ಸಿಡಿ",
        "hi": "कर्नाटक परिहार सूखा और बाढ़ इनपुट सब्सिडी राहत",
    },
    "ka-raitha-siri": {
        "kn": "ಕರ್ನಾಟಕ ರೈತ ಸಿರಿ — ಸಿರಿಧಾನ್ಯ ಬೆಳೆ ಪ್ರೋತ್ಸಾಹಧನ ಯೋಜನೆ",
        "hi": "कर्नाटक रैत सिरी — मोटा अनाज (मिलेट) खेती प्रत्यक्ष प्रोत्साहन",
    },
    "ka-krishi-bhagya": {
        "kn": "ಕರ್ನಾಟಕ ಕೃಷಿ ಭಾಗ್ಯ — ಕೃಷಿ ಹೊಂಡ, ಪಾಲಿಥೀನ್ ಹೊದಿಕೆ ಮತ್ತು ಡೀಸೆಲ್/ಸೌರ ಪಂಪ್ ಸಬ್ಸಿಡಿ",
        "hi": "कर्नाटक कृषि भाग्य — खेत तालाब (कृषि होंडा) और लाइनिंग सब्सिडी",
    },
    "ka-ganga-kalyana": {
        "kn": "ಕರ್ನಾಟಕ ಗಂಗಾ ಕಲ್ಯಾಣ — ಕೊಳವೆಬಾವಿ ಕೊರೆಯಿಸುವಿಕೆ ಮತ್ತು ಪಂಪ್‌ಸೆಟ್ ಸಹಾಯಧನ",
        "hi": "कर्नाटक गंगा कल्याण — बोरवेल और पंप विद्युतीकरण योजना",
    },
    "central-pm-kisan": {
        "kn": "ಪಿಎಂ-ಕಿಸಾನ್ ಸಮ್ಮಾನ್ ನಿಧಿ — ವಾರ್ಷಿಕ ₹6,000 ನೇರ ನಗದು ನೆರವು",
        "hi": "पीएम-किसान सम्मान निधि — 19वीं किस्त ई-केवाईसी और डीबीटी सहायता",
    },
    "central-smam": {
        "kn": "SMAM ಕೃಷಿ ಯಾಂತ್ರೀಕರಣ ಮತ್ತು ಕೃಷಿ ಯಂತ್ರಧಾರೆ ಸಬ್ಸಿಡಿ ಯೋಜನೆ",
        "hi": "एसएमएएम (SMAM) कृषि मशीनीकरण और कृषि यंत्रधारे मशीनरी सब्सिडी",
    },
    "central-nlm-cattle-insurance": {
        "kn": "ರಾಷ್ಟ್ರೀಯ ಜಾನುವಾರು ಮಿಷನ್ (NLM) ಹಸು ಮತ್ತು ಎಮ್ಮೆ ವಿಮಾ ಯೋಜನೆ",
        "hi": "राष्ट्रीय पशुधन मिशन (NLM) गाय और भैंस बीमा योजना",
    },
    "ka-kmf-cattle-yashaswini": {
        "kn": "ಕೆಎಂಎಫ್ ನಂದಿನಿ ಹಾಲು ಒಕ್ಕೂಟದ ಜಾನುವಾರು ಮರಣ ವಿಮೆ ಮತ್ತು ಯಶಸ್ವಿನಿ ಕವಚ",
        "hi": "केएमएफ नंदिनी और राज्य दुग्ध महासंघ पशु मृत्यु एवं यशस्विनी कवर",
    },
    "central-pashu-aadhaar-renewal": {
        "kn": "12-ಅಂಕಿಯ ಪಶು ಆಧಾರ್ ಕಿವಿ ಟ್ಯಾಗ್ ಮತ್ತು ಹಸು ವಿಮೆ ನವೀಕರಣ ಎಚ್ಚರಿಕೆ",
        "hi": "12-अंकीय पशु आधार ईयर-टैग और पशु बीमा पॉलिसी नवीनीकरण अलर्ट",
    },
}

_SCHEME_SUMMARIES_I18N: Dict[str, Dict[str, str]] = {
    "central-icar-fellowship": {
        "kn": "ಗ್ರಾಮೀಣ ಯುವಕರಿಗೆ 6 ತಿಂಗಳ ಸುಧಾರಿತ ಕೃಷಿ ತರಬೇತಿ, ಮಾಸಿಕ ₹12,000 ಶಿಷ್ಯವೇತನ ಮತ್ತು ಕೃಷಿ ಯಂತ್ರೋಪಕರಣ ಸ್ಥಾಪನೆಗೆ ನೆರವು.",
        "hi": "ग्रामीण युवाओं के लिए पॉलीहाउस खेती, मिट्टी परीक्षण, ड्रोन छिड़काव और उच्च-घनत्व बागवानी में 6 महीने की व्यावहारिक फेलोशिप, ₹12,000/माह वजीफा और कार्यशील पूंजी ऋण पात्रता के साथ।",
    },
    "ka-pm-kusum": {
        "kn": "ರೈತರಿಗೆ 80% ಸಬ್ಸಿಡಿಯಲ್ಲಿ 5HP-10HP ಸೋಲಾರ್ ಪಂಪ್ ವಿತರಣೆ. ರೈತರ ಪಾಲು ಕೇವಲ 20%. ವಿದ್ಯುತ್ ಮಾರ್ಗವಿಲ್ಲದ ತೋಟಗಳಿಗೆ ಆದ್ಯತೆ.",
        "hi": "सौरमित्र पोर्टल के तहत 5HP से 10HP स्टैंडअलोन सौर जल पंप प्रणालियों के लिए कर्नाटक अक्षय ऊर्जा विकास लि. (KREDL) का खुला नामांकन। 30% केंद्रीय + 50% राज्य सब्सिडी = कुल 80% अनुदान।",
    },
    "ka-pmksy": {
        "kn": "ಅಡಿಕೆ, ಶುಂಠಿ, ತರಕಾರಿ ಬೆಳೆಗಾರರಿಗೆ ಹನಿ ನೀರಾವರಿ ಪೈಪ್ ಹಾಗೂ ಫಿಲ್ಟರ್‌ಗಳಿಗೆ ಶೇ. 90 ವರೆಗೆ ಸಹಾಯಧನ.",
        "hi": "सुपारी, अदरक, सब्जी और काली मिर्च के बागानों में इनलाइन/ऑनलाइन ड्रिप सिंचाई के लिए राज्य बागवानी और कृषि विभाग की सब्सिडी। SC/ST और छोटे किसानों के लिए 90% तथा सामान्य किसानों के लिए 75% सब्सिडी।",
    },
    "central-pmfby": {
        "kn": "ಹಿಂಗಾರು ಬೆಳೆಗಳ ನಷ್ಟ ಪರಿಹಾರಕ್ಕೆ ವಿಮೆ ಮಾಡಿಸಲು ಕೊನೆಯ ದಿನಾಂಕ. ಪ್ರಾಕೃತಿಕ ವಿಕೋಪ ಉಂಟಾದರೆ 72 ಗಂಟೆಯೊಳಗೆ 14447 ಸಹಾಯವಾಣಿಗೆ ಕರೆ ಮಾಡಿ.",
        "hi": "रबी धान, मक्का, चना और सूरजमुखी के लिए नामांकन अवधि समाप्त हो रही है। किसान रबी फसलों के लिए 1.5% और बागवानी/वाणिज्यिक फसलों के लिए 5% प्रीमियम देते हैं। स्थानीय आपदा की स्थिति में 72 घंटे के भीतर कृषि रक्षक हेल्पलाइन 14447 पर सूचना दें।",
    },
    "ka-parihara": {
        "kn": "ಬರ ಅಥವಾ ಪ್ರವಾಹದಿಂದ ಬೆಳೆ ಹಾನಿಯಾದ ರೈತರಿಗೆ ಹೆಕ್ಟೇರ್‌ಗೆ ₹8,500 ರಿಂದ ₹22,500 ನೇರ ಪರಿಹಾರ ಖಾತೆಗೆ ಜಮೆ.",
        "hi": "33% से अधिक वर्षा आधारित और सिंचित फसल नुकसान के लिए राज्य आपदा प्रबंधन राहत। वर्षा आधारित फसलों के लिए ₹8,500/हेक्टेयर, सिंचित के लिए ₹17,000/हेक्टेयर और बारहमासी बागवानी फसलों के लिए ₹22,500/हेक्टेयर सीधा लाभ अंतरण (अधिकतम 2.0 हेक्टेयर)।",
    },
    "ka-raitha-siri": {
        "kn": "ಸಿರಿಧಾನ್ಯ (ರಾಗಿ, ನವಣೆ, ಸಾಮೆ, ಕೊರಲೆ) ಬೆಳೆಯುವ ರೈತರಿಗೆ ಪ್ರತಿ ಹೆಕ್ಟೇರ್‌ಗೆ ₹10,000 ಪ್ರೋತ್ಸಾಹಧನ (ಗರಿಷ್ಠ 2 ಹೆಕ್ಟೇರ್).",
        "hi": "रागी, कंगनी (नवने), कुटकी (सामे), कोदो और सावां जैसे लघु मोटे अनाज की खेती करने वाले कर्नाटक के किसानों के लिए प्रति हेक्टेयर ₹10,000 (अधिकतम 2.0 हेक्टेयर) का सीधा लाभ अंतरण प्रोत्साहन।",
    },
    "ka-krishi-bhagya": {
        "kn": "ಒಣಭೂಮಿ ರೈತರಿಗೆ ಕೃಷಿ ಹೊಂಡ ನಿರ್ಮಾಣ, ಪಾಲಿಥೀನ್ ಲೈನಿಂಗ್ ಮತ್ತು ಸ್ಪ್ರಿಂಕ್ಲರ್ ಸೆಟ್‌ಗಳಿಗೆ 80%–90% ಸಹಾಯಧನ.",
        "hi": "कर्नाटक के शुष्क भूमि किसानों के लिए वर्षा जल संचयन खेत तालाब (कृषि होंडा), पॉलिथीन लाइनिंग, शेड नेट और स्प्रिंकलर/पंप सेट पैकेज। सामान्य वर्ग के लिए 80% और SC/ST किसानों के लिए 90% सब्सिडी।",
    },
    "ka-ganga-kalyana": {
        "kn": "ಸಣ್ಣ ಮತ್ತು ಅತಿ ಸಣ್ಣ ರೈತರಿಗೆ (1 ರಿಂದ 5 ಎಕರೆ) ಕೊಳವೆಬಾವಿ ಕೊರೆಸಿ ಪಂಪ್‌ಸೆಟ್ ಮತ್ತು ವಿದ್ಯುತ್ ಸಂಪರ್ಕ ಸೌಲಭ್ಯ.",
        "hi": "कर्नाटक विकास निगमों के माध्यम से छोटे और सीमांत किसानों (0.40 हेक्टेयर से 2.00 हेक्टेयर) के लिए बोरवेल ड्रिलिंग, सबमर्सिबल पंप आपूर्ति और ESCOM विद्युतीकरण सहित व्यापक सिंचाई सहायता।",
    },
    "central-pm-kisan": {
        "kn": "ಭೂಹಿಡುವಳಿದಾರ ರೈತ ಕುಟುಂಬಗಳಿಗೆ ಪ್ರತಿ ವರ್ಷ ₹6,000 (ಮೂರು ಕಂತುಗಳಲ್ಲಿ ₹2,000) ನೇರ ಬ್ಯಾಂಕ್ ಖಾತೆಗೆ ಜಮೆ.",
        "hi": "ई-केवाईसी और भूमि सीडिंग सत्यापन के बाद भूमिधारक किसान परिवारों के आधार-सीडेड बैंक खातों में प्रति वर्ष ₹6,000 (₹2,000 की तीन किस्तों में) की सीधी केंद्रीय आय सहायता।",
    },
    "central-smam": {
        "kn": "ಪವರ್ ಟಿಲ್ಲರ್, ವೀಡರ್, ರೋಟವೇಟರ್ ಮತ್ತು ಸ್ಪ್ರೇಯರ್ ಯಂತ್ರಗಳಿಗೆ ಸಣ್ಣ/ಅತಿ ಸಣ್ಣ/SC-ST ರೈತರಿಗೆ 50% ಹಾಗೂ ಇತರರಿಗೆ 40% ಸಬ್ಸಿಡಿ.",
        "hi": "पावर टिलर, ब्रश कटर, रोटावेटर, धान रोपाई यंत्र और स्प्रेयर के लिए कृषि मशीनीकरण उप-मिशन (SMAM) वित्तीय सहायता: सीमांत, छोटे, SC/ST और महिला किसानों के लिए 50% तथा अन्य के लिए 40% सब्सिडी।",
    },
    "central-nlm-cattle-insurance": {
        "kn": "ಹಸು ಮತ್ತು ಎಮ್ಮೆಗಳಿಗೆ ಶೇ. 50 ರಿಂದ ಶೇ. 85 ರವರೆಗೆ ಪ್ರೀಮಿಯಂ ಸಬ್ಸಿಡಿ ಸಹಿತ ಜಾನುವಾರು ಜೀವ ವಿಮೆ.",
        "hi": "दुधारू गायों और भैंसों के लिए रोग, दुर्घटना, बिजली गिरने या प्राकृतिक आपदा से मृत्यु पर केंद्र व राज्य सब्सिडी युक्त पशुधन बीमा। सामान्य के लिए 50% से लेकर छोटे/सीमांत/SC/ST डेयरी किसानों के लिए 70%–85% तक प्रीमियम सब्सिडी।",
    },
    "ka-kmf-cattle-yashaswini": {
        "kn": "ಹಾಲು ಉತ್ಪಾದಕರ ಸಹಕಾರ ಸಂಘದ ಸದಸ್ಯರಿಗೆ ಶೇ. 60–75 ರಿಯಾಯಿತಿ ಪ್ರೀಮಿಯಂನಲ್ಲಿ ಜಾನುವಾರು ವಿಮೆ ಮತ್ತು ಯಶಸ್ವಿನಿ ಆರೋಗ್ಯ ಸುರಕ್ಷೆ.",
        "hi": "सक्रिय डीसीएस (DCS) दुग्ध उत्पादक सदस्यों के लिए केएमएफ (KMF) और जिला दुग्ध संघ की विशेष समूह पशु मृत्यु बीमा एवं यशस्विनी सहकारी परिवार स्वास्थ्य सुरक्षा। पाक्षिक दूध बिल से 60%–75% संघ प्रीमियम सब्सिडी कटौती।",
    },
    "central-pashu-aadhaar-renewal": {
        "kn": "12-ಅಂಕಿಯ ಪಶು ಆಧಾರ್ ಟ್ಯಾಗ್ ಪರಿಶೀಲನೆ ಮತ್ತು ವಿಮೆ ನವೀಕರಣದ ತುರ್ತು ಸೂಚನೆ. ತಪ್ಪದೆ ನವೀಕರಿಸಿ.",
        "hi": "तत्काल नवीनीकरण और भारत पशुधन 12-अंकीय ईयर-टैग सत्यापन अलर्ट। बिना टैग वाले पशुओं या समाप्त हो चुकी पॉलिसियों पर सब्सिडी वाले दावे का लाभ नहीं मिलेगा। समय सीमा से पहले मुफ्त पंचायत पशु चिकित्सक टैगिंग बुक करें और पॉलिसी नवीनीकृत करें।",
    },
}


# ============================================================================
# ESTIMATED BENEFIT & FALLBACK BENEFIT TRANSLATIONS
# ============================================================================

_FALLBACK_BENEFIT_I18N: Dict[str, Dict[str, str]] = {
    "₹12,000 / month stipend + ₹2 Lakh seed grant": {
        "kn": "ತಿಂಗಳಿಗೆ ₹12,000 ಶಿಷ್ಯವೇತನ + ₹2 ಲಕ್ಷ ಬೀಜ ಅನುದಾನ",
        "hi": "₹12,000 / माह वजीफा + ₹2 लाख सीड ग्रांट",
    },
    "Up to ₹2,80,000 subsidy per installation": {
        "kn": "ಪ್ರತಿ ಸ್ಥಾಪನೆಗೆ ₹2,80,000 ವರೆಗೆ ಸಬ್ಸಿಡಿ",
        "hi": "प्रति स्थापना ₹2,80,000 तक सब्सिडी",
    },
    "Up to ₹45,000 per acre (Max 5 Acres)": {
        "kn": "ಪ್ರತಿ ಎಕರೆಗೆ ₹45,000 ವರೆಗೆ (ಗರಿಷ್ಠ 5 ಎಕರೆ)",
        "hi": "प्रति एकड़ ₹45,000 तक (अधिकतम 5 एकड़)",
    },
    "Sum Insured up to ₹50,000/hectare for Paddy & Maize": {
        "kn": "ಭತ್ತ ಮತ್ತು ಮೆಕ್ಕೆಜೋಳಕ್ಕೆ ಪ್ರತಿ ಹೆಕ್ಟೇರ್‌ಗೆ ₹50,000 ವರೆಗೆ ವಿಮಾ ಮೊತ್ತ",
        "hi": "धान और मक्का के लिए ₹50,000/हेक्टेयर तक बीमा राशि",
    },
    "₹8,500 to ₹22,500 per hectare DBT (Max 2 ha)": {
        "kn": "ಪ್ರತಿ ಹೆಕ್ಟೇರ್‌ಗೆ ₹8,500 ರಿಂದ ₹22,500 ವರೆಗೆ ನೇರ ನಗದು (ಗರಿಷ್ಠ 2 ಹೆಕ್ಟೇರ್)",
        "hi": "₹8,500 से ₹22,500 प्रति हेक्टेयर डीबीटी (अधिकतम 2 हेक्टेयर)",
    },
    "₹10,000 / hectare (Max 2.0 ha = ₹20,000)": {
        "kn": "ಪ್ರತಿ ಹೆಕ್ಟೇರ್‌ಗೆ ₹10,000 (ಗರಿಷ್ಠ 2.0 ಹೆಕ್ಟೇರ್ = ₹20,000)",
        "hi": "₹10,000 / हेक्टेयर (अधिकतम 2.0 हेक्टेयर = ₹20,000)",
    },
    "Up to ₹1,50,000 (80% Gen / 90% SC-ST)": {
        "kn": "₹1,50,000 ವರೆಗೆ (ಸಾಮಾನ್ಯ 80% / SC-ST 90%)",
        "hi": "₹1,50,000 तक (सामान्य 80% / SC-ST 90%)",
    },
    "Up to ₹3,75,000 unit subsidy (90%–100%)": {
        "kn": "₹3,75,000 ವರೆಗೆ ಘಟಕ ಸಬ್ಸಿಡಿ (90%–100%)",
        "hi": "₹3,75,000 तक इकाई सब्सिडी (90%–100%)",
    },
    "₹6,000 / year (₹2,000 × 3 installments)": {
        "kn": "ವರ್ಷಕ್ಕೆ ₹6,000 (₹2,000 × 3 ಕಂತುಗಳು)",
        "hi": "₹6,000 / वर्ष (₹2,000 × 3 किस्तें)",
    },
    "40% to 50% Machinery Subsidy (up to ₹1,25,000)": {
        "kn": "40% ರಿಂದ 50% ಯಂತ್ರೋಪಕರಣ ಸಬ್ಸಿಡಿ (₹1,25,000 ವರೆಗೆ)",
        "hi": "40% से 50% मशीनरी सब्सिडी (₹1,25,000 तक)",
    },
    "50%–85% Premium Subsidy (Cover up to ₹80,000/animal)": {
        "kn": "50%–85% ಪ್ರೀಮಿಯಂ ಸಬ್ಸಿಡಿ (ಪ್ರತಿ ಪ್ರಾಣಿಗೆ ₹80,000 ವರೆಗೆ ವಿಮಾ ರಕ್ಷೆ)",
        "hi": "50%–85% प्रीमियम सब्सिडी (प्रति पशु ₹80,000 तक कवर)",
    },
    "60%–75% Union Subsidy + ₹50,000 Cattle & Yashaswini Cover": {
        "kn": "60%–75% ಒಕ್ಕೂಟದ ಸಬ್ಸಿಡಿ + ₹50,000 ಜಾನುವಾರು ಮತ್ತು ಯಶಸ್ವಿನಿ ವಿಮಾ ರಕ್ಷೆ",
        "hi": "60%–75% संघ सब्सिडी + ₹50,000 पशु एवं यशस्विनी कवर",
    },
    "Free 12-Digit Ear-Tag + 50%–85% Renewal Subsidy Continuity": {
        "kn": "ಉಚಿತ 12-ಅಂಕಿಯ ಕಿವಿ ಟ್ಯಾಗ್ + 50%–85% ನವೀಕರಣ ಸಬ್ಸಿಡಿ ಮುಂದುವರಿಕೆ",
        "hi": "निःशुल्क 12-अंकीय ईयर-टैग + 50%–85% नवीनीकरण सब्सिडी निरंतरता",
    },
}

_RE_BENEFIT_CAPPED = re.compile(
    r"^Est\.\s*₹([\d,]+)\s+for\s+([\d.]+)\s+ha\s+\(capped at\s+([\d.]+)\s+ha\)$"
)
_RE_BENEFIT_HA = re.compile(r"^Est\.\s*₹([\d,]+)\s+for\s+([\d.]+)\s+ha$")
_RE_BENEFIT_YEAR_DBT = re.compile(r"^Est\.\s*₹([\d,]+)/year\s+DBT$")
_RE_BENEFIT_MONTH_STIPEND = re.compile(r"^Est\.\s*₹([\d,]+)/month\s+stipend$")
_RE_BENEFIT_PCT_UPTO = re.compile(r"^Est\.\s*(\d+)%\s+subsidy\s+\(up to\s*₹([\d,]+)\)$")
_RE_BENEFIT_PCT = re.compile(r"^Est\.\s*(\d+)%\s+subsidy$")


def localize_benefit_text(benefit_text: Optional[str], language: str) -> Optional[str]:
    """Translate dynamic or fallback benefit string to Kannada or Hindi."""
    lang = normalize_scheme_language(language)
    if lang not in SUPPORTED_LOCALES or not benefit_text:
        return None if lang == "en" else benefit_text

    text = str(benefit_text).strip()
    if not text:
        return None

    m = _RE_BENEFIT_CAPPED.match(text)
    if m:
        amt, ha, cap = m.groups()
        if lang == "kn":
            return f"ಅಂದಾಜು ₹{amt} ({ha} ಹೆಕ್ಟೇರ್‌ಗೆ, ಗರಿಷ್ಠ {cap} ಹೆಕ್ಟೇರ್ ಮಿತಿ)"
        return f"अनुमानित ₹{amt} ({ha} हेक्टेयर के लिए, अधिकतम {cap} हेक्टेयर सीमा)"

    m = _RE_BENEFIT_HA.match(text)
    if m:
        amt, ha = m.groups()
        if lang == "kn":
            return f"ಅಂದಾಜು ₹{amt} ({ha} ಹೆಕ್ಟೇರ್‌ಗೆ)"
        return f"अनुमानित ₹{amt} ({ha} हेक्टेयर के लिए)"

    m = _RE_BENEFIT_YEAR_DBT.match(text)
    if m:
        amt = m.group(1)
        if lang == "kn":
            return f"ಅಂದಾಜು ವಾರ್ಷಿಕ ₹{amt} ನೇರ ನಗದು (DBT)"
        return f"अनुमानित ₹{amt}/वर्ष डीबीटी (DBT)"

    m = _RE_BENEFIT_MONTH_STIPEND.match(text)
    if m:
        amt = m.group(1)
        if lang == "kn":
            return f"ಅಂದಾಜು ಮಾಸಿಕ ₹{amt} ಶಿಷ್ಯವೇತನ"
        return f"अनुमानित ₹{amt}/माह वजीफा"

    m = _RE_BENEFIT_PCT_UPTO.match(text)
    if m:
        pct, amt = m.groups()
        if lang == "kn":
            return f"ಅಂದಾಜು {pct}% ಸಬ್ಸಿಡಿ (ಗರಿಷ್ಠ ₹{amt} ವರೆಗೆ)"
        return f"अनुमानित {pct}% सब्सिडी (₹{amt} तक)"

    m = _RE_BENEFIT_PCT.match(text)
    if m:
        pct = m.group(1)
        if lang == "kn":
            return f"ಅಂದಾಜು {pct}% ಸಬ್ಸಿಡಿ"
        return f"अनुमानित {pct}% सब्सिडी"

    if text in _FALLBACK_BENEFIT_I18N:
        return _FALLBACK_BENEFIT_I18N[text].get(lang, text)

    return text


# ============================================================================
# AUTHORITIES (ALL 13 SEEDED AUTHORITIES)
# ============================================================================

_AUTHORITIES_I18N: Dict[str, Dict[str, str]] = {
    "Bharat Pashudhan (NDDB / INAPH) & Local Veterinary Dispensary": {
        "kn": "ಭಾರತ್ ಪಶುಧನ್ (NDDB / INAPH) ಮತ್ತು ಸ್ಥಳೀಯ ಪಶುವೈದ್ಯಕೀಯ ಆಸ್ಪತ್ರೆ",
        "hi": "भारत पशुधन (NDDB / INAPH) और स्थानीय पशु चिकित्सा औषधालय",
    },
    "Department of Agriculture & Farmers Welfare, Govt of India": {
        "kn": "ಕೃಷಿ ಮತ್ತು ರೈತರ ಕಲ್ಯಾಣ ಇಲಾಖೆ, ಭಾರತ ಸರ್ಕಾರ",
        "hi": "कृषि एवं किसान कल्याण विभाग, भारत सरकार",
    },
    "Department of Agriculture, Govt of Karnataka": {
        "kn": "ಕೃಷಿ ಇಲಾಖೆ, ಕರ್ನಾಟಕ ಸರ್ಕಾರ",
        "hi": "कृषि विभाग, कर्नाटक सरकार",
    },
    "Department of Agriculture, Govt of Karnataka & AIC": {
        "kn": "ಕೃಷಿ ಇಲಾಖೆ, ಕರ್ನಾಟಕ ಸರ್ಕಾರ ಮತ್ತು AIC",
        "hi": "कृषि विभाग, कर्नाटक सरकार और एआईसी (AIC)",
    },
    "Dept of Animal Husbandry & Dairying (DAHD) & State Livestock Board": {
        "kn": "ಪಶುಸಂಗೋಪನೆ ಮತ್ತು ಹೈನುಗಾರಿಕೆ ಇಲಾಖೆ (DAHD) ಮತ್ತು ರಾಜ್ಯ ಜಾನುವಾರು ಮಂಡಳಿ",
        "hi": "पशुपालन एवं डेयरी विभाग (DAHD) और राज्य पशुधन बोर्ड",
    },
    "Directorate of Horticulture & Watershed Development, Karnataka": {
        "kn": "ತೋಟಗಾರಿಕೆ ಮತ್ತು ಜಲಾನಯನ ಅಭಿವೃದ್ಧಿ ನಿರ್ದೇಶನಾಲಯ, ಕರ್ನಾಟಕ",
        "hi": "बागवानी एवं जलग्रहण विकास निदेशालय, कर्नाटक",
    },
    "Indian Council of Agricultural Research & Karnataka KVK Network": {
        "kn": "ಭಾರತೀಯ ಕೃಷಿ ಅನುಸಂಧಾನ ಪರಿಷತ್ (ICAR) ಮತ್ತು ಕರ್ನಾಟಕ ಕೆವಿಕೆ ಜಾಲ",
        "hi": "भारतीय कृषि अनुसंधान परिषद (ICAR) और कर्नाटक केवीके नेटवर्क",
    },
    "KMF Nandini / District Milk Unions & Dept of Cooperation, Karnataka": {
        "kn": "ಕೆಎಂಎಫ್ ನಂದಿನಿ / ಜಿಲ್ಲಾ ಹಾಲು ಒಕ್ಕೂಟಗಳು ಮತ್ತು ಸಹಕಾರ ಇಲಾಖೆ, ಕರ್ನಾಟಕ",
        "hi": "केएमएफ नंदिनी / जिला दुग्ध संघ और सहकारिता विभाग, कर्नाटक",
    },
    "KREDL Souramitra & Ministry of New and Renewable Energy": {
        "kn": "ಕೆಆರ್‌ಇಡಿಎಲ್ (KREDL) ಸೌರಮಿತ್ರ ಮತ್ತು ಹೊಸ ಹಾಗೂ ನವೀಕರಿಸಬಹುದಾದ ಇಂಧನ ಸಚಿವಾಲಯ",
        "hi": "क्रेडल (KREDL) सौरमित्र और नवीन एवं नवीकरणीय ऊर्जा मंत्रालय",
    },
    "Karnataka Backward Classes / SC-ST Development Corporations": {
        "kn": "ಕರ್ನಾಟಕ ಹಿಂದುಳಿದ ವರ್ಗಗಳ / SC-ST ಅಭಿವೃದ್ಧಿ ನಿಗಮಗಳು",
        "hi": "कर्नाटक पिछड़ा वर्ग / अनुसूचित जाति-जनजाति विकास निगम",
    },
    "Karnataka State Department of Agriculture": {
        "kn": "ಕರ್ನಾಟಕ ರಾಜ್ಯ ಕೃಷಿ ಇಲಾಖೆ",
        "hi": "कर्नाटक राज्य कृषि विभाग",
    },
    "Karnataka State Disaster Management Authority & Revenue Dept": {
        "kn": "ಕರ್ನಾಟಕ ರಾಜ್ಯ ವಿಪತ್ತು ನಿರ್ವಹಣಾ ಪ್ರಾಧಿಕಾರ ಮತ್ತು ಕಂದಾಯ ಇಲಾಖೆ",
        "hi": "कर्नाटक राज्य आपदा प्रबंधन प्राधिकरण और राजस्व विभाग",
    },
    "Ministry of Agriculture & Karnataka Krishi Yanthradhare Cell": {
        "kn": "ಕೃಷಿ ಸಚಿವಾಲಯ ಮತ್ತು ಕರ್ನಾಟಕ ಕೃಷಿ ಯಂತ್ರಧಾರೆ ಕೋಶ",
        "hi": "कृषि मंत्रालय और कर्नाटक कृषि यंत्रधारे प्रकोष्ठ",
    },
}


# ============================================================================
# INELIGIBILITY REASONS
# ============================================================================

_OWNERSHIP_LABEL_I18N: Dict[str, Dict[str, str]] = {
    "Sole RTC Owner": {"kn": "ಏಕೈಕ ಆರ್‌ಟಿಸಿ ಮಾಲೀಕರು", "hi": "एकल आरटीसी मालिक"},
    "Joint Family RTC": {"kn": "ಅವಿಭಕ್ತ ಕುಟುಂಬ ಆರ್‌ಟಿಸಿ", "hi": "संयुक्त परिवार आरटीसी"},
    "Joint RTC Holder": {"kn": "ಜಂಟಿ ಆರ್‌ಟಿಸಿ ಹಕ್ಕುದಾರರು", "hi": "संयुक्त आरटीसी धारक"},
    "Lease / Tenant Cultivator": {"kn": "ಗುತ್ತಿಗೆ / ಗೇಣಿ ರೈತರು", "hi": "पट्टेदार / किरायेदार किसान"},
    "Tenant Cultivator": {"kn": "ಗೇಣಿ ರೈತರು", "hi": "किरायेदार किसान"},
    "Sharecropper": {"kn": "ಪಾಲು ಬೇಸಾಯಗಾರರು", "hi": "बटाईदार किसान"},
    "Landless": {"kn": "ಭೂರಹಿತರು", "hi": "भूमिहीन"},
    "sole_owner": {"kn": "ಏಕೈಕ ಆರ್‌ಟಿಸಿ ಮಾಲೀಕರು", "hi": "एकल आरटीसी मालिक"},
    "joint_family": {"kn": "ಅವಿಭಕ್ತ ಕುಟುಂಬ ಆರ್‌ಟಿಸಿ", "hi": "संयुक्त परिवार आरटीसी"},
    "joint_holder": {"kn": "ಜಂಟಿ ಆರ್‌ಟಿಸಿ ಹಕ್ಕುದಾರರು", "hi": "संयुक्त आरटीसी धारक"},
    "lease_tenant": {"kn": "ಗುತ್ತಿಗೆ / ಗೇಣಿ ರೈತರು", "hi": "पट्टेदार / किरायेदार किसान"},
    "tenant": {"kn": "ಗೇಣಿ ರೈತರು", "hi": "किरायेदार किसान"},
    "sharecropper": {"kn": "ಪಾಲು ಬೇಸಾಯಗಾರರು", "hi": "बटाईदार किसान"},
    "landless": {"kn": "ಭೂರಹಿತರು", "hi": "भूमिहीन"},
}

_RE_REASON_RTC = re.compile(
    r"^Requires RTC land ownership \(Sole Owner or Joint Family\);\s*current status is\s+(.+)$"
)
_RE_REASON_OWNERSHIP = re.compile(
    r"^Ownership type '(.+?)' is not eligible \(requires:\s*(.+)\)$"
)
_RE_REASON_MIN_HA = re.compile(
    r"^Minimum landholding of ([\d.]+) ha required \(your holding:\s*([\d.]+) ha\)$"
)
_RE_REASON_MAX_HA = re.compile(
    r"^Maximum landholding limit is ([\d.]+) ha \(your holding:\s*([\d.]+) ha\)$"
)
_RE_REASON_SPLIT = re.compile(
    r";\s+(?=(?:Requires RTC|Ownership type|Minimum landholding|Maximum landholding))"
)


def _localize_ownership_text(raw: str, lang: str) -> str:
    cleaned = raw.strip()
    if cleaned in _OWNERSHIP_LABEL_I18N:
        return _OWNERSHIP_LABEL_I18N[cleaned].get(lang, cleaned)
    return cleaned


def _localize_single_reason(part: str, lang: str) -> str:
    text = part.strip()

    m = _RE_REASON_RTC.match(text)
    if m:
        status_label = _localize_ownership_text(m.group(1), lang)
        if lang == "kn":
            return (
                "ಆರ್‌ಟಿಸಿ (RTC) ಭೂ ಮಾಲೀಕತ್ವ (ಏಕೈಕ ಮಾಲೀಕ ಅಥವಾ ಅವಿಭಕ್ತ ಕುಟುಂಬ) ಅಗತ್ಯವಿದೆ; "
                f"ಪ್ರಸ್ತುತ ಸ್ಥಿತಿ: {status_label}"
            )
        return (
            "आरटीसी (RTC) भूमि स्वामित्व (एकल मालिक या संयुक्त परिवार) आवश्यक है; "
            f"वर्तमान स्थिति: {status_label}"
        )

    m = _RE_REASON_OWNERSHIP.match(text)
    if m:
        cur_label = _localize_ownership_text(m.group(1), lang)
        allowed_parts = [_localize_ownership_text(tok, lang) for tok in m.group(2).split(",")]
        allowed_str = ", ".join(allowed_parts)
        if lang == "kn":
            return f"ಮಾಲೀಕತ್ವದ ವಿಧ '{cur_label}' ಅರ್ಹವಾಗಿಲ್ಲ (ಅಗತ್ಯವಿರುವುದು: {allowed_str})"
        return f"स्वामित्व प्रकार '{cur_label}' पात्र नहीं है (आवश्यक: {allowed_str})"

    m = _RE_REASON_MIN_HA.match(text)
    if m:
        min_ha, cur_ha = m.groups()
        if lang == "kn":
            return f"ಕನಿಷ್ಠ {min_ha} ಹೆಕ್ಟೇರ್ ಭೂಹಿಡುವಳಿ ಅಗತ್ಯವಿದೆ (ನಿಮ್ಮ ಹಿಡುವಳಿ: {cur_ha} ಹೆಕ್ಟೇರ್)"
        return f"न्यूनतम {min_ha} हेक्टेयर भूमि जोत आवश्यक है (आपकी जोत: {cur_ha} हेक्टेयर)"

    m = _RE_REASON_MAX_HA.match(text)
    if m:
        max_ha, cur_ha = m.groups()
        if lang == "kn":
            return f"ಗರಿಷ್ಠ ಭೂಹಿಡುವಳಿ ಮಿತಿ {max_ha} ಹೆಕ್ಟೇರ್ ಆಗಿದೆ (ನಿಮ್ಮ ಹಿಡುವಳಿ: {cur_ha} ಹೆಕ್ಟೇರ್)"
        return f"अधिकतम भूमि जोत सीमा {max_ha} हेक्टेयर है (आपकी जोत: {cur_ha} हेक्टेयर)"

    return text


def localize_ineligibility_reason(reason: Optional[str], language: str) -> Optional[str]:
    """Translate single or semicolon-joined ineligibility reasons to Kannada or Hindi."""
    lang = normalize_scheme_language(language)
    if lang not in SUPPORTED_LOCALES or not reason:
        return None if lang == "en" else reason

    text = str(reason).strip()
    if not text:
        return None

    parts = _RE_REASON_SPLIT.split(text)
    translated_parts = [_localize_single_reason(p, lang) for p in parts if p.strip()]
    return "; ".join(translated_parts) if translated_parts else text


# ============================================================================
# REQUIRED DOCUMENTS (ALL 29 CANONICAL DOCUMENT NAMES)
# ============================================================================

_DOCUMENTS_I18N: Dict[str, Dict[str, str]] = {
    "12-Digit Pashu Aadhaar (Bharat Pashudhan Tag)": {
        "kn": "12-ಅಂಕಿಯ ಪಶು ಆಧಾರ್ (ಭಾರತ್ ಪಶುಧನ್ ಟ್ಯಾಗ್)",
        "hi": "12-अंकीय पशु आधार (भारत पशुधन टैग)",
    },
    "12-Digit Pashu Aadhaar Ear-Tag ID": {
        "kn": "12-ಅಂಕಿಯ ಪಶು ಆಧಾರ್ ಕಿವಿ ಟ್ಯಾಗ್ ಗುರುತಿನ ಸಂಖ್ಯೆ",
        "hi": "12-अंकीय पशु आधार ईयर-टैग आईडी",
    },
    "Aadhaar Card": {
        "kn": "ಆಧಾರ್ ಕಾರ್ಡ್",
        "hi": "आधार कार्ड",
    },
    "Aadhaar-Seeded Bank Passbook": {
        "kn": "ಆಧಾರ್ ಜೋಡಿತ ಬ್ಯಾಂಕ್ ಪಾಸ್‌ಬುಕ್",
        "hi": "आधार-सीडेड बैंक पासबुक",
    },
    "Bhoomi RTC / Lease Agreement": {
        "kn": "ಭೂಮಿ ಆರ್‌ಟಿಸಿ (RTC) / ಗುತ್ತಿಗೆ ಒಪ್ಪಂದ",
        "hi": "भूमि आरटीसी (RTC) / किरायेदारी समझौता",
    },
    "Bhoomi RTC / Pahani": {
        "kn": "ಭೂಮಿ ಆರ್‌ಟಿಸಿ (RTC) / ಪಹಣಿ",
        "hi": "भूमि आरटीसी (RTC) / पहणी",
    },
    "Bhoomi RTC / Pahani (Land Ownership)": {
        "kn": "ಭೂಮಿ ಆರ್‌ಟಿಸಿ / ಪಹಣಿ (ಭೂ ಮಾಲೀಕತ್ವ)",
        "hi": "भूमि आरटीसी / पहणी (भूमि स्वामित्व)",
    },
    "Bhoomi RTC / Pahani or Lease Agreement": {
        "kn": "ಭೂಮಿ ಆರ್‌ಟಿಸಿ / ಪಹಣಿ ಅಥವಾ ಗುತ್ತಿಗೆ ಒಪ್ಪಂದ",
        "hi": "भूमि आरटीसी / पहणी या किरायेदारी समझौता",
    },
    "Caste & Income Certificate": {
        "kn": "ಜಾತಿ ಮತ್ತು ಆದಾಯ ಪ್ರಮಾಣಪತ್ರ",
        "hi": "जाति एवं आय प्रमाण पत्र",
    },
    "Caste Certificate (for 90% SC/ST slab)": {
        "kn": "ಜಾತಿ ಪ್ರಮಾಣಪತ್ರ (90% SC/ST ಸಬ್ಸಿಡಿ ಶ್ರೇಣಿಗೆ)",
        "hi": "जाति प्रमाण पत्र (90% SC/ST स्लैब के लिए)",
    },
    "Caste Certificate (if SC/ST)": {
        "kn": "ಜಾತಿ ಪ್ರಮಾಣಪತ್ರ (SC/ST ಆಗಿದ್ದರೆ)",
        "hi": "जाति प्रमाण पत्र (यदि SC/ST हो)",
    },
    "Crop Loss Joint Survey Panchanama": {
        "kn": "ಬೆಳೆ ನಷ್ಟ ಜಂಟಿ ಸಮೀಕ್ಷೆ ಪಂಚನಾಮೆ",
        "hi": "फसल नुकसान संयुक्त सर्वेक्षण पंचनामा",
    },
    "Dairy Society Member Card (DCS ID)": {
        "kn": "ಹಾಲು ಉತ್ಪಾದಕರ ಸಹಕಾರ ಸಂಘದ ಸದಸ್ಯತ್ವ ಕಾರ್ಡ್ (DCS ID)",
        "hi": "डेयरी सहकारी समिति सदस्य कार्ड (DCS ID)",
    },
    "Educational / KVK Certificate": {
        "kn": "ಶೈಕ್ಷಣಿಕ / ಕೆವಿಕೆ (KVK) ಪ್ರಮಾಣಪತ್ರ",
        "hi": "शैक्षणिक / केवीके (KVK) प्रमाण पत्र",
    },
    "Empaneled Dealer Quotation": {
        "kn": "ನೋಂದಾಯಿತ ಡೀಲರ್ ದರಪಟ್ಟಿ (Quotation)",
        "hi": "सूचीबद्ध डीलर कोटेशन",
    },
    "Empaneled Vendor Quotation": {
        "kn": "ನೋಂದಾಯಿತ ಮಾರಾಟಗಾರರ ದರಪಟ್ಟಿ (Quotation)",
        "hi": "सूचीबद्ध विक्रेता कोटेशन",
    },
    "FRUITS ID": {
        "kn": "ಫ್ರೂಟ್ಸ್ (FRUITS) ಗುರುತಿನ ಸಂಖ್ಯೆ",
        "hi": "फ्रूट्स (FRUITS) आईडी",
    },
    "KMF / DCS Farmer ID": {
        "kn": "ಕೆಎಂಎಫ್ / ಡಿಸಿಎಸ್ (KMF / DCS) ರೈತ ಗುರುತಿನ ಸಂಖ್ಯೆ",
        "hi": "केएमएफ / डीसीएस (KMF / DCS) किसान आईडी",
    },
    "Milk Union Passbook": {
        "kn": "ಹಾಲು ಒಕ್ಕೂಟದ ಪಾಸ್‌ಬುಕ್",
        "hi": "दुग्ध संघ पासबुक",
    },
    "PM-KISAN e-KYC Receipt": {
        "kn": "ಪಿಎಂ-ಕಿಸಾನ್ ಇ-ಕೆವೈಸಿ (e-KYC) ರಸೀದಿ",
        "hi": "पीएम-किसान ई-केवाईसी (e-KYC) रसीद",
    },
    "Previous Cattle Insurance Policy": {
        "kn": "ಹಿಂದಿನ ಜಾನುವಾರು ವಿಮಾ ಪಾಲಿಸಿ",
        "hi": "पिछली पशु बीमा पॉलिसी",
    },
    "Rural Residence Proof": {
        "kn": "ಗ್ರಾಮೀಣ ವಾಸಸ್ಥಳ ದೃಢೀಕರಣ ಪತ್ರ",
        "hi": "ग्रामीण निवास प्रमाण पत्र",
    },
    "Small / Marginal Farmer Certificate": {
        "kn": "ಸಣ್ಣ / ಅತಿ ಸಣ್ಣ ರೈತ ಪ್ರಮಾಣಪತ್ರ",
        "hi": "छोटे / सीमांत किसान प्रमाण पत्र",
    },
    "Sowing Certificate": {
        "kn": "ಬಿತ್ತನೆ ದೃಢೀಕರಣ ಪ್ರಮಾಣಪತ್ರ",
        "hi": "बुवाई प्रमाण पत्र",
    },
    "Sowing Certificate (Millet Crop)": {
        "kn": "ಬಿತ್ತನೆ ದೃಢೀಕರಣ ಪತ್ರ (ಸಿರಿಧಾನ್ಯ ಬೆಳೆ)",
        "hi": "बुवाई प्रमाण पत्र (मोटा अनाज फसल)",
    },
    "Vet Vaccination / FMD Certificate": {
        "kn": "ಪಶು ಲಸಿಕೆ / ಕಾಲುಬಾಯಿ ರೋಗ (FMD) ಪ್ರಮಾಣಪತ್ರ",
        "hi": "पशु टीकाकरण / खुरपका-मुंहपका (FMD) प्रमाण पत्र",
    },
    "Veterinary Health Certificate": {
        "kn": "ಪಶುವೈದ್ಯಕೀಯ ಆರೋಗ್ಯ ಪ್ರಮಾಣಪತ್ರ",
        "hi": "पशु चिकित्सा स्वास्थ्य प्रमाण पत्र",
    },
    "Water Source Proof": {
        "kn": "ನೀರಿನ ಮೂಲದ ದೃಢೀಕರಣ ಪತ್ರ",
        "hi": "जल स्रोत प्रमाण पत्र",
    },
    "Yashaswini Enrollment Form": {
        "kn": "ಯಶಸ್ವಿನಿ ನೋಂದಣಿ ಅರ್ಜಿ ನಮೂನೆ",
        "hi": "यशस्विनी नामांकन फॉर्म",
    },
}


# ============================================================================
# PUBLIC ENRICHMENT FUNCTION
# ============================================================================

def localize_scheme_item(item: Dict[str, Any], language: str = "en") -> Dict[str, Any]:
    """
    Return a new scheme dict enriched with non-breaking `localized_*` and
    `required_documents_localized` fields while preserving all canonical English fields.
    """
    out = dict(item)
    lang = normalize_scheme_language(language)

    if lang not in SUPPORTED_LOCALES:
        out["localized_title"] = None
        out["localized_summary"] = None
        out["localized_benefit_text"] = None
        out["localized_authority"] = None
        out["localized_ineligibility_reason"] = None
        out["required_documents_localized"] = {}
        return out

    scheme_code = (out.get("scheme_code") or "").strip()

    # Title
    if lang == "kn":
        loc_title = (
            (out.get("title_kannada") or "").strip()
            or _SCHEME_TITLES_I18N.get(scheme_code, {}).get("kn")
            or out.get("title")
        )
    else:
        loc_title = _SCHEME_TITLES_I18N.get(scheme_code, {}).get("hi") or out.get("title")
    out["localized_title"] = loc_title

    # Summary
    if lang == "kn":
        loc_summary = (
            (out.get("summary_kannada") or "").strip()
            or _SCHEME_SUMMARIES_I18N.get(scheme_code, {}).get("kn")
            or out.get("summary")
            or out.get("description")
        )
    else:
        loc_summary = (
            _SCHEME_SUMMARIES_I18N.get(scheme_code, {}).get("hi")
            or out.get("summary")
            or out.get("description")
        )
    out["localized_summary"] = loc_summary

    # Estimated benefit text
    out["localized_benefit_text"] = localize_benefit_text(
        out.get("estimated_benefit_text"), lang
    )

    # Authority
    authority = (out.get("authority") or "").strip()
    if authority:
        out["localized_authority"] = _AUTHORITIES_I18N.get(authority, {}).get(lang, authority)
    else:
        out["localized_authority"] = None

    # Ineligibility reason
    out["localized_ineligibility_reason"] = localize_ineligibility_reason(
        out.get("ineligibility_reason"), lang
    )

    # Required documents display map
    req_docs: List[str] = list(
        out.get("required_documents") or out.get("documents_required") or []
    )
    out["required_documents_localized"] = {
        doc: _DOCUMENTS_I18N.get(doc, {}).get(lang, doc)
        for doc in req_docs
    }

    return out
