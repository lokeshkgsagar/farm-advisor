"""
Kannada (kn) and Hindi (hi) localization helpers for `/api/finance/ledger` entries
and pending reviews.

All functions are pure and side-effect free: canonical fields (`description`,
`crop_tag`, `category`, `sub_category`, `entry_type`) are never modified. Only
`localized_description` is produced for supported locales (`kn`, `hi`), returning
`None` for English (`en`), unmapped locales, or custom user-entered text.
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


_MONTH_ABBR_I18N: Dict[str, Dict[str, str]] = {
    "jan": {"kn": "ಜನ", "hi": "जन"},
    "feb": {"kn": "ಫೆಬ್ರ", "hi": "फर"},
    "mar": {"kn": "ಮಾರ್ಚ್", "hi": "मार्च"},
    "apr": {"kn": "ಏಪ್ರಿ", "hi": "अप्रै"},
    "may": {"kn": "ಮೇ", "hi": "मई"},
    "jun": {"kn": "ಜೂನ್", "hi": "जून"},
    "jul": {"kn": "ಜುಲೈ", "hi": "जुल"},
    "aug": {"kn": "ಆಗ", "hi": "अग"},
    "sep": {"kn": "ಸೆಪ್ಟೆಂ", "hi": "सितं"},
    "oct": {"kn": "ಅಕ್ಟೋ", "hi": "अक्टू"},
    "nov": {"kn": "ನವೆಂ", "hi": "नवं"},
    "dec": {"kn": "ಡಿಸೆಂ", "hi": "दिसं"},
}

_MILK_SETTLEMENT_RE = re.compile(
    r"^Milk Collection Center Month-End Settlement\s*\(\s*([A-Za-z]{3})\s+(\d{4})\s*-\s*([0-9]+(?:\.[0-9]+)?)\s*L\s*\)$",
    re.IGNORECASE,
)


_SEEDED_DESCRIPTIONS_I18N: Dict[str, Dict[str, str]] = {
    "borax and zinc sulphate soil booster around palm root-zone": {
        "kn": "ಅಡಿಕೆ ಮರಗಳ ಬೇರು ವಲಯಕ್ಕೆ ಬೋರಾಕ್ಸ್ ಮತ್ತು ಜಿಂಕ್ ಸಲ್ಫೇಟ್ ಮಣ್ಣಿನ ಪೋಷಕ",
        "hi": "सुपारी के पेड़ों के जड़ क्षेत्र में बोरेक्स और जिंक सल्फेट मिट्टी पोषक",
    },
    "children school fees and medical checkup": {
        "kn": "ಮಕ್ಕಳ ಶಾಲಾ ಶುಲ್ಕ ಮತ್ತು ವೈದ್ಯಕೀಯ ತಪಾಸಣೆ",
        "hi": "बच्चों की स्कूल फीस और स्वास्थ्य जांच",
    },
    "clearing inter-row rainwater drainage trenches": {
        "kn": "ಸಾಲುಗಳ ನಡುವಿನ ಮಳೆನೀರು ಹರಿವಿನ ಕಾಲುವೆಗಳ ಸ್ವಚ್ಛತೆ",
        "hi": "कतारों के बीच वर्षा जल निकासी नालियों की सफाई",
    },
    "compost farmyard manure (4 tractor loads) for areca palms": {
        "kn": "ಅಡಿಕೆ ತೋಟಕ್ಕೆ ಕೊಟ್ಟಿಗೆ ಗೊಬ್ಬರ (4 ಟ್ರ್ಯಾಕ್ಟರ್ ಲೋಡ್)",
        "hi": "सुपारी के बगीचे के लिए गोबर खाद (4 ट्रैक्टर ट्रॉली)",
    },
    "copper sulphate + lime bordeaux mixture for koleroga prevention": {
        "kn": "ಕೊಳೆರೋಗ ತಡೆಗೆ ಮೈಲುತುತ್ತ + ಸುಣ್ಣದ ಬೋರ್ಡೋ ದ್ರಾವಣ ಸಿಂಪಡಣೆ",
        "hi": "कोलेरोगा रोकथाम के लिए नीला थोथा + चूना बोर्डो मिश्रण",
    },
    "custom combine harvester machine rental (2 acres)": {
        "kn": "ಕಂಬೈನ್ ಹಾರ್ವೆಸ್ಟರ್ ಯಂತ್ರ ಬಾಡಿಗೆ (2 ಎಕರೆ)",
        "hi": "कंबाइन हार्वेस्टर मशीन किराया (2 एकड़)",
    },
    "dap (2 bags), urea (3 bags) and zinc sulphate": {
        "kn": "ಡಿಎಪಿ (2 ಚೀಲ), ಯೂರಿಯಾ (3 ಚೀಲ) ಮತ್ತು ಜಿಂಕ್ ಸಲ್ಫೇಟ್",
        "hi": "डीएपी (2 बोरी), यूरिया (3 बोरी) और जिंक सल्फेट",
    },
    "dairy milk payout": {
        "kn": "ಹೈನುಗಾರಿಕೆ ಹಾಲಿನ ಪಾವತಿ",
        "hi": "डेयरी दूध भुगतान",
    },
    "dairy milk proceeds": {
        "kn": "ಹೈನುಗಾರಿಕೆ ಹಾಲು ಮಾರಾಟ ಆದಾಯ",
        "hi": "डेयरी दूध बिक्री आय",
    },
    "dairy society milk collection": {
        "kn": "ಹಾಲು ಉತ್ಪಾದಕರ ಸಂಘದ ಹಾಲು ಸಂಗ್ರಹಣೆ",
        "hi": "डेयरी समिति दूध संग्रहण",
    },
    "dairy society milk payout": {
        "kn": "ಹಾಲು ಉತ್ಪಾದಕರ ಸಂಘದ ಹಾಲಿನ ಪಾವತಿ",
        "hi": "डेयरी समिति दूध भुगतान",
    },
    "dairy society milk payout & poultry egg sales": {
        "kn": "ಹಾಲು ಸಂಘದ ಪಾವತಿ ಮತ್ತು ಕೋಳಿ ಮೊಟ್ಟೆ ಮಾರಾಟ",
        "hi": "डेयरी समिति दूध भुगतान और मुर्गी अंडा बिक्री",
    },
    "dairy society milk proceeds": {
        "kn": "ಹಾಲು ಉತ್ಪಾದಕರ ಸಂಘದ ಹಾಲು ಮಾರಾಟ ಆದಾಯ",
        "hi": "डेयरी समिति दूध बिक्री आय",
    },
    "deep tractor ploughing and raised bed forming (1 acre)": {
        "kn": "ಆಳವಾದ ಟ್ರ್ಯಾಕ್ಟರ್ ಉಳುಮೆ ಮತ್ತು ಏರುಮಡಿ ತಯಾರಿ (1 ಎಕರೆ)",
        "hi": "गहरी ट्रैक्टर जुताई और उठी हुई क्यारी बनाना (1 एकड़)",
    },
    "deepavali festival celebrations & family shopping": {
        "kn": "ದೀಪಾವಳಿ ಹಬ್ಬದ ಆಚರಣೆ ಮತ್ತು ಕುಟುಂಬದ ಖರೀದಿ",
        "hi": "दीपावली त्योहार और पारिवारिक खरीदारी",
    },
    "diesel generator pumping during canal maintenance": {
        "kn": "ಕಾಲುವೆ ದುರಸ್ತಿ ಸಮಯದಲ್ಲಿ ಡೀಸೆಲ್ ಜನರೇಟರ್ ನೀರು ಪಂಪಿಂಗ್",
        "hi": "नहर मरम्मत के दौरान डीजल जनरेटर से पंपिंग",
    },
    "disease-free maran/rio-de-janeiro ginger seed rhizomes (7 quintals)": {
        "kn": "ರೋಗರಹಿತ ಮಾರನ್/ರಿಯೋ-ಡಿ-ಜನೈರೋ ಶುಂಠಿ ಬೀಜದ ಗಡ್ಡೆಗಳು (7 ಕ್ವಿಂಟಾಲ್)",
        "hi": "रोग-मुक्त मारन/रियो-डी-जनेरियो अदरक बीज प्रकंद (7 क्विंटल)",
    },
    "drip emitter cleaning and 5hp pump starter repair": {
        "kn": "ಹನಿ ನೀರಾವರಿ ಡ್ರಿಪ್ಪರ್ ಸ್ವಚ್ಛತೆ ಮತ್ತು 5HP ಪಂಪ್ ಸ್ಟಾರ್ಟರ್ ದುರಸ್ತಿ",
        "hi": "ड्रिप एमिटर सफाई और 5HP पंप स्टार्टर मरम्मत",
    },
    "family household provisions": {
        "kn": "ಕುಟುಂಬದ ದಿನಸಿ ಮತ್ತು ಮನೆ ಸಾಮಗ್ರಿ",
        "hi": "पारिवारिक घरेलू राशन और सामान",
    },
    "green leaf mulching (first split) and manual weeding": {
        "kn": "ಹಸಿರೆಲೆ ಹೊದಿಕೆ (ಮೊದಲ ಹಂತ) ಮತ್ತು ಕೈಯಿಂದ ಕಳೆ ಕೀಳುವಿಕೆ",
        "hi": "हरी पत्ती मल्चिंग (पहला चरण) और हाथ से निराई",
    },
    "gunny bags, tractor trolley haulage to shimoga apmc": {
        "kn": "ಗೋಣಿ ಚೀಲಗಳು ಮತ್ತು ಶಿವಮೊಗ್ಗ ಎಪಿಎಂಸಿಗೆ ಟ್ರ್ಯಾಕ್ಟರ್ ಟ್ರಾಲಿ ಸಾಗಣೆ",
        "hi": "बोरियां और शिवमोग्गा एपीएमसी तक ट्रैक्टर ट्रॉली ढुलाई",
    },
    "high-yield jaya & bpt-5204 certified paddy seeds": {
        "kn": "ಅಧಿಕ ಇಳುವರಿಯ ಜಯ ಮತ್ತು BPT-5204 ಪ್ರಮಾಣೀಕೃತ ಭತ್ತದ ಬೀಜಗಳು",
        "hi": "उच्च उपज वाले जया और BPT-5204 प्रमाणित धान के बीज",
    },
    "household expenses & festival preparation": {
        "kn": "ಮನೆ ಖರ್ಚು ಮತ್ತು ಹಬ್ಬದ ಸಿದ್ಧತೆ",
        "hi": "घरेलू खर्च और त्योहार की तैयारी",
    },
    "kharif paddy seed treatment & seedling nursery prep": {
        "kn": "ಮುಂಗಾರು ಭತ್ತದ ಬೀಜೋಪಚಾರ ಮತ್ತು ಸಸಿ ಮಡಿ ತಯಾರಿ",
        "hi": "खरीफ धान बीजोपचार और नर्सरी पौध तैयारी",
    },
    "manual de-husking labor, drying yard mats, sulfur chamber": {
        "kn": "ಅಡಿಕೆ ಸುಲಿಯುವ ಕೂಲಿ, ಒಣಗಿಸುವ ಚಾಪೆ ಮತ್ತು ಸಲ್ಫರ್ ಚೇಂಬರ್",
        "hi": "हाथ से छिलका उतारने की मजदूरी, सुखाने की चटाई, सल्फर चैंबर",
    },
    "manual rhizome digging and sorting labor (10 laborers)": {
        "kn": "ಶುಂಠಿ ಗಡ್ಡೆ ಅಗೆಯುವ ಮತ್ತು ವಿಂಗಡಿಸುವ ಕೂಲಿ (10 ಕಾರ್ಮಿಕರು)",
        "hi": "अदरक प्रकंद खुदाई और छंटाई मजदूरी (10 मजदूर)",
    },
    "manual weeding and bund dressing (6 laborers x 2 days)": {
        "kn": "ಕೈಯಿಂದ ಕಳೆ ಕೀಳುವಿಕೆ ಮತ್ತು ಬದು ಸರಿಪಡಿಸುವಿಕೆ (6 ಕಾರ್ಮಿಕರು x 2 ದಿನ)",
        "hi": "हाथ से निराई और मेड़ संवारना (6 मजदूर x 2 दिन)",
    },
    "micro-sprinkler valve overhaul & filter flushing": {
        "kn": "ಮೈಕ್ರೋ-ಸ್ಪ್ರಿಂಕ್ಲರ್ ವಾಲ್ವ್ ದುರಸ್ತಿ ಮತ್ತು ಫಿಲ್ಟರ್ ಸ್ವಚ್ಛತೆ",
        "hi": "माइक्रो-स्प्रिंकलर वाल्व मरम्मत और फिल्टर सफाई",
    },
    "monthly dairy milk collection proceeds": {
        "kn": "ಮಾಸಿಕ ಹೈನುಗಾರಿಕೆ ಹಾಲು ಸಂಗ್ರಹಣೆ ಆದಾಯ",
        "hi": "मासिक डेयरी दूध संग्रहण आय",
    },
    "monthly family groceries": {
        "kn": "ಮಾಸಿಕ ಕುಟುಂಬದ ದಿನಸಿ ಸಾಮಾನು",
        "hi": "मासिक पारिवारिक राशन",
    },
    "monthly family groceries and clothing": {
        "kn": "ಮಾಸಿಕ ಕುಟುಂಬದ ದಿನಸಿ ಮತ್ತು ಬಟ್ಟೆಗಳು",
        "hi": "मासिक पारिवारिक राशन और कपड़े",
    },
    "monthly grocery, milk, provisions & utility bill": {
        "kn": "ಮಾಸಿಕ ದಿನಸಿ, ಹಾಲು, ಸಾಮಗ್ರಿ ಮತ್ತು ವಿದ್ಯುತ್-ನೀರಿನ ಬಿಲ್",
        "hi": "मासिक राशन, दूध, घरेलू सामान और बिजली-पानी बिल",
    },
    "monthly household grocery and provisions": {
        "kn": "ಮಾಸಿಕ ಮನೆ ದಿನಸಿ ಮತ್ತು ಅಗತ್ಯ ಸಾಮಗ್ರಿಗಳು",
        "hi": "मासिक घरेलू किराना और आवश्यक सामान",
    },
    "monthly living expenses": {
        "kn": "ಮಾಸಿಕ ಜೀವನ ವೆಚ್ಚ",
        "hi": "मासिक जीवनयापन खर्च",
    },
    "monthly living expenses and festival celebrations": {
        "kn": "ಮಾಸಿಕ ಜೀವನ ವೆಚ್ಚ ಮತ್ತು ಹಬ್ಬದ ಆಚರಣೆಗಳು",
        "hi": "मासिक जीवनयापन खर्च और त्योहार उत्सव",
    },
    "pseudomonas fluorescens & neem cake application": {
        "kn": "ಸ್ಯೂಡೋಮೊನಾಸ್ ಫ್ಲೋರೊಸೆನ್ಸ್ ಮತ್ತು ಬೇವಿನ ಹಿಂಡಿ ಬಳಕೆ",
        "hi": "स्यूडोमोनास फ्लोरोसेंस और नीम खली का प्रयोग",
    },
    "sale of 18 quintals white chali arecanut @ ₹45,200/quintal": {
        "kn": "18 ಕ್ವಿಂಟಾಲ್ ಬಿಳಿ ಚಾಲಿ ಅಡಿಕೆ ಮಾರಾಟ @ ₹45,200/ಕ್ವಿಂಟಾಲ್",
        "hi": "18 क्विंटल सफेद चाली सुपारी की बिक्री @ ₹45,200/क्विंटल",
    },
    "sale of 48 quintals grade-a paddy @ ₹2,350/quintal": {
        "kn": "48 ಕ್ವಿಂಟಾಲ್ ಗ್ರೇಡ್-ಎ ಭತ್ತ ಮಾರಾಟ @ ₹2,350/ಕ್ವಿಂಟಾಲ್",
        "hi": "48 क्विंटल ग्रेड-ए धान की बिक्री @ ₹2,350/क्विंटल",
    },
    "sale of 85 quintals fresh green ginger @ ₹5,100/quintal": {
        "kn": "85 ಕ್ವಿಂಟಾಲ್ ತಾಜಾ ಹಸಿ ಶುಂಠಿ ಮಾರಾಟ @ ₹5,100/ಕ್ವಿಂಟಾಲ್",
        "hi": "85 क्विंटल ताजा हरी अदरक की बिक्री @ ₹5,100/क्विंटल",
    },
    "school reopening books & uniform expenses": {
        "kn": "ಶಾಲೆ ಪುನರಾರಂಭದ ಪುಸ್ತಕ ಮತ್ತು ಸಮವಸ್ತ್ರ ವೆಚ್ಚ",
        "hi": "स्कूल खुलने पर किताबें और यूनिफॉर्म खर्च",
    },
    "second harvest climbing, sorting and bagging": {
        "kn": "ಎರಡನೇ ಕೊಯ್ಲು ಮರ ಹತ್ತುವಿಕೆ, ವಿಂಗಡಣೆ ಮತ್ತು ಚೀಲ ತುಂಬುವಿಕೆ",
        "hi": "दूसरी तुड़ाई के लिए चढ़ाई, छंटाई और बोरी भराई",
    },
    "second mulching and earthing up around ginger rhizomes": {
        "kn": "ಶುಂಠಿ ಗಡ್ಡೆಗಳ ಸುತ್ತ ಎರಡನೇ ಹಂತದ ಹೊದಿಕೆ ಮತ್ತು ಮಣ್ಣು ಏರಿಸುವಿಕೆ",
        "hi": "अदरक प्रकंदों के चारों ओर दूसरी मल्चिंग और मिट्टी चढ़ाना",
    },
    "second round bordeaux spraying on arecanut bunches": {
        "kn": "ಅಡಿಕೆ ಗೊನೆಗಳಿಗೆ ಎರಡನೇ ಸುತ್ತಿನ ಬೋರ್ಡೋ ದ್ರಾವಣ ಸಿಂಪಡಣೆ",
        "hi": "सुपारी के गुच्छों पर दूसरे दौर का बोर्डो मिश्रण छिड़काव",
    },
    "seed rhizome treating and planting labour (12 work-days)": {
        "kn": "ಬೀಜದ ಗಡ್ಡೆ ಉಪಚಾರ ಮತ್ತು ನಾಟಿ ಕೂಲಿ (12 ಕೆಲಸದ ದಿನಗಳು)",
        "hi": "बीज प्रकंद उपचार और बुवाई मजदूरी (12 कार्य-दिवस)",
    },
    "skilled tree climbers for first harvest round (chali & tender)": {
        "kn": "ಮೊದಲ ಕೊಯ್ಲು ಸುತ್ತಿಗೆ ನುರಿತ ಮರ ಹತ್ತುವವರು (ಚಾಲಿ ಮತ್ತು ಎಳೆ ಅಡಿಕೆ)",
        "hi": "पहली तुड़ाई के लिए कुशल पेड़ चढ़ने वाले मजदूर (चाली और कच्ची सुपारी)",
    },
}


def localize_ledger_description(
    description: Optional[str],
    language: str = "en",
) -> Optional[str]:
    """
    Return a localized Kannada ('kn') or Hindi ('hi') string for known/seeded
    ledger descriptions and Milk Collection Center month-end settlement records.
    Returns None for English, unmapped languages, or custom user descriptions.
    """
    if not description or not isinstance(description, str):
        return None
    short = _short_lang(language)
    if short not in SUPPORTED_LOCALES:
        return None

    text = description.strip()
    if not text:
        return None

    # 1. Dynamic Milk Collection Center Month-End Settlement
    m = _MILK_SETTLEMENT_RE.match(text)
    if m:
        mon_raw, year, litres = m.group(1), m.group(2), m.group(3)
        mon_entry = _MONTH_ABBR_I18N.get(mon_raw.lower())
        mon_loc = mon_entry[short] if mon_entry else mon_raw
        if short == "kn":
            return f"ಹಾಲು ಸಂಗ್ರಹಣಾ ಕೇಂದ್ರದ ತಿಂಗಳ ಕೊನೆಯ ಇತ್ಯರ್ಥ ({mon_loc} {year} - {litres} ಲೀ)"
        return f"दूध संग्रहण केंद्र माह-अंत निपटान ({mon_loc} {year} - {litres} ली)"

    # 2. Exact seeded descriptions (case-insensitive stripped lookup)
    entry = _SEEDED_DESCRIPTIONS_I18N.get(text.lower())
    if entry:
        return entry.get(short)

    return None


# ============================================================================
# Profit Comparison & Soil Localization
# ============================================================================

_SOILS_I18N: Dict[str, Dict[str, str]] = {
    "red sandy loam": {
        "kn": "ಕೆಂಪು ಮರಳು ಮಿಶ್ರಿತ ಗೋಡು ಮಣ್ಣು",
        "hi": "लाल बलुई दोमट मिट्टी",
    },
    "black cotton soil": {
        "kn": "ಕಪ್ಪು ಹತ್ತಿ ಮಣ್ಣು",
        "hi": "काली कपास मिट्टी",
    },
    "laterite soil": {
        "kn": "ಜಂಬಿಟ್ಟಿಗೆ (ಲ್ಯಾಟರೈಟ್) ಮಣ್ಣು",
        "hi": "लैटेराइट मिट्टी",
    },
    "clay loam": {
        "kn": "ಜೇಡಿ ಮಿಶ್ರಿತ ಗೋಡು ಮಣ್ಣು",
        "hi": "चिकनी दोमट मिट्टी",
    },
    "alluvial soil": {
        "kn": "ಮೆಕ್ಕಲು ಮಣ್ಣು",
        "hi": "जलोढ़ मिट्टी",
    },
}

_BENCHMARK_CROP_NAMES_I18N: Dict[str, Dict[str, str]] = {
    "ginger (maran)": {
        "kn": "ಶುಂಠಿ (ಮಾರಾನ್ ತಳಿ)",
        "hi": "अदरक (मारन)",
    },
    "maize / sweet corn (hybrid)": {
        "kn": "ಮುಸುಕಿನ ಜೋಳ (ಹೈಬ್ರಿಡ್)",
        "hi": "मक्का / स्वीट कॉर्न (हाइब्रिड)",
    },
    "black pepper (panniyur-1)": {
        "kn": "ಕಾಳುಮೆಣಸು (ಪನ್ನಿಯೂರು-1)",
        "hi": "काली मिर्च (पन्नियूर-1)",
    },
    "pigeon pea / tur dal (brg-4)": {
        "kn": "ತೊಗರಿ ಬೇಳೆ (ಬಿಆರ್‌ಜಿ-4)",
        "hi": "अरहर / तूर दाल (BRG-4)",
    },
    "paddy (semi-dwarf bpt-5204)": {
        "kn": "ಭತ್ತ (ಬಿಪಿಟಿ ಸೋನಾ ಮಸೂರಿ)",
        "hi": "धान (अर्ध-बौना BPT-5204)",
    },
    "areca nut (chali variety)": {
        "kn": "ಅಡಿಕೆ (ಚಾಲಿ ತಳಿ)",
        "hi": "सुपारी (चाली किस्म)",
    },
    "sugarcane (co-86032 / co-0238)": {
        "kn": "ಕಬ್ಬು (Co-86032)",
        "hi": "गन्ना (Co-86032 / Co-0238)",
    },
    "tomato (arka rakshak hybrid)": {
        "kn": "ಟೊಮ್ಯಾಟೋ (ಹೈಬ್ರಿಡ್)",
        "hi": "टमाटर (अर्का रक्षक हाइब्रिड)",
    },
    "onion (bhima shakti / red)": {
        "kn": "ಈರುಳ್ಳಿ (ಕೆಂಪು)",
        "hi": "प्याज (भीमा शक्ति / लाल)",
    },
    "banana (yelakki / grand naine)": {
        "kn": "ಬಾಳೆ (ಏಲಕ್ಕಿ / ಜಿ-9)",
        "hi": "केला (येलक्की / ग्रैंड नैने)",
    },
    "mango (alphonso / totapuri)": {
        "kn": "ಮಾವು (ಆಲ್ಫೋನ್ಸೊ / ತೋತಾಪುರಿ)",
        "hi": "आम (अल्फांसो / तोतापुरी)",
    },
    "groundnut (tmv-2 / g-20)": {
        "kn": "ಶೇಂಗಾ / ನೆಲಗಡಲೆ",
        "hi": "मूंगफली (TMV-2 / G-20)",
    },
    "cotton (bt kapas high-density)": {
        "kn": "ಹತ್ತಿ (ಬಿಟಿ ಕಪಾಸ್)",
        "hi": "कपास (बीटी कपास सघन)",
    },
}

_WATER_DEMAND_I18N: Dict[str, Dict[str, str]] = {
    "medium-high": {
        "kn": "ಮಧ್ಯಮ-ಹೆಚ್ಚು",
        "hi": "मध्यम-अधिक",
    },
    "medium-low": {
        "kn": "ಮಧ್ಯಮ-ಕಡಿಮೆ",
        "hi": "मध्यम-कम",
    },
    "medium": {
        "kn": "ಮಧ್ಯಮ",
        "hi": "मध्यम",
    },
    "low (drought tolerant)": {
        "kn": "ಕಡಿಮೆ (ಬರ ಸಹಿಷ್ಣು)",
        "hi": "कम (सूखा सहनशील)",
    },
    "high (flooded / awd)": {
        "kn": "ಹೆಚ್ಚು (ನಿಂತ ನೀರು / AWD)",
        "hi": "अधिक (भरा पानी / AWD)",
    },
    "high (regular irrigation)": {
        "kn": "ಹೆಚ್ಚು (ನಿಯಮಿತ ನೀರಾವರಿ)",
        "hi": "अधिक (नियमित सिंचाई)",
    },
    "high (drip recommended)": {
        "kn": "ಹೆಚ್ಚು (ಹನಿ ನೀರಾವರಿ ಶಿಫಾರಸು)",
        "hi": "अधिक (ड्रिप सिंचाई अनुशंसित)",
    },
    "medium (drip + mulch)": {
        "kn": "ಮಧ್ಯಮ (ಹನಿ ನೀರಾವರಿ + ಹೊದಿಕೆ)",
        "hi": "मध्यम (ड्रिप + मल्चिंग)",
    },
    "high (drip fertigation)": {
        "kn": "ಹೆಚ್ಚು (ಹನಿ ನೀರಾವರಿ ರಸಗೊಬ್ಬರ)",
        "hi": "अधिक (ड्रिप फर्टिगेशन)",
    },
    "low-medium": {
        "kn": "ಕಡಿಮೆ-ಮಧ್ಯಮ",
        "hi": "कम-मध्यम",
    },
}

_YIELD_RANGE_RE = re.compile(
    r"^\s*([0-9]+(?:\.[0-9]+)?)\s*-\s*([0-9]+(?:\.[0-9]+)?)\s+(Quintals\s*\(Dry\)|Quintals|Tonnes)\s*$",
    re.IGNORECASE,
)

_YIELD_UNIT_I18N: Dict[str, Dict[str, str]] = {
    "quintals (dry)": {"kn": "ಕ್ವಿಂಟಲ್ (ಒಣ)", "hi": "क्विंटल (सूखा)"},
    "quintals": {"kn": "ಕ್ವಿಂಟಲ್", "hi": "क्विंटल"},
    "tonnes": {"kn": "ಟನ್", "hi": "टन"},
}

_RISK_FACTOR_I18N: Dict[str, Dict[str, str]] = {
    "medium (rhizome rot)": {
        "kn": "ಮಧ್ಯಮ (ಗಡ್ಡೆ ಕೊಳೆ ರೋಗ)",
        "hi": "मध्यम (प्रकंद सड़न रोग)",
    },
    "low (fall armyworm manageable)": {
        "kn": "ಕಡಿಮೆ (ಸೈನಿಕ ಹುಳು ನಿಯಂತ್ರಣ ಸಾಧ್ಯ)",
        "hi": "कम (फॉल आर्मीवर्म नियंत्रणीय)",
    },
    "medium (quick wilt)": {
        "kn": "ಮಧ್ಯಮ (ಶೀಘ್ರ ಸೊರಗು ರೋಗ)",
        "hi": "मध्यम (त्वरित म्लानि रोग)",
    },
    "low": {
        "kn": "ಕಡಿಮೆ",
        "hi": "कम",
    },
    "low-medium (blast & stem borer)": {
        "kn": "ಕಡಿಮೆ-ಮಧ್ಯಮ (ಬೆಂಕಿ ರೋಗ ಮತ್ತು ಕಾಂಡ ಕೊರಕ)",
        "hi": "कम-मध्यम (झुलसा रोग और तना छेदक)",
    },
    "medium (koleroga & yellow leaf disease)": {
        "kn": "ಮಧ್ಯಮ (ಕೊಳೆರೋಗ ಮತ್ತು ಹಳದಿ ಎಲೆ ರೋಗ)",
        "hi": "मध्यम (कोलेरोगा और पीला पत्ता रोग)",
    },
    "low-medium (red rot & shoot borer)": {
        "kn": "ಕಡಿಮೆ-ಮಧ್ಯಮ (ಕೆಂಪು ಕೊಳೆ ಮತ್ತು ಸುಳಿ ಕೊರಕ)",
        "hi": "कम-मध्यम (लाल सड़न और कल्ला छेदक)",
    },
    "medium-high (late blight & price volatility)": {
        "kn": "ಮಧ್ಯಮ-ಹೆಚ್ಚು (ತಡವಾದ ಅಂಗಮಾರಿ ಮತ್ತು ಬೆಲೆ ಏರಿಳಿತ)",
        "hi": "मध्यम-अधिक (पछेती झुलसा और भाव उतार-चढ़ाव)",
    },
    "medium (purple blotch & storage rot)": {
        "kn": "ಮಧ್ಯಮ (ನೇರಳೆ ಮಚ್ಚೆ ಮತ್ತು ಸಂಗ್ರಹಣಾ ಕೊಳೆ)",
        "hi": "मध्यम (बैंगनी धब्बा और भंडारण सड़न)",
    },
    "medium (sigatoka & panama wilt)": {
        "kn": "ಮಧ್ಯಮ (ಸಿಗಟೋಕಾ ಮತ್ತು ಪನಾಮ ಸೊರಗು ರೋಗ)",
        "hi": "मध्यम (सिगाटोका और पनामा उकठा रोग)",
    },
    "medium (anthracnose & hopper)": {
        "kn": "ಮಧ್ಯಮ (ಆಂಥ್ರಾಕ್ನೋಸ್ ಮತ್ತು ಜಿಗಿ ಹುಳು)",
        "hi": "मध्यम (एन्थ्रेक्नोज और भुनगा कीट)",
    },
    "low-medium (tikka leaf spot)": {
        "kn": "ಕಡಿಮೆ-ಮಧ್ಯಮ (ಟಿಕ್ಕಾ ಎಲೆ ಚುಕ್ಕೆ ರೋಗ)",
        "hi": "कम-मध्यम (टिक्का पत्ती धब्बा रोग)",
    },
    "medium (pink bollworm & whitefly)": {
        "kn": "ಮಧ್ಯಮ (ಗುಲಾಬಿ ಕಾಯಿಕೊರಕ ಮತ್ತು ಬಿಳಿ ನೊಣ)",
        "hi": "मध्यम (गुलाबी सुंडी और सफेद मक्खी)",
    },
}

_ADVANTAGES_I18N: Dict[str, Dict[str, str]] = {
    "exceptional roi in shaded/intercropped groves; high mandi export liquidity.": {
        "kn": "ನೆರಳು ಹಾಗೂ ಅಂತರಬೆಳೆ ತೋಟಗಳಲ್ಲಿ ಅತ್ಯುತ್ತಮ ಲಾಭ; ಮಂಡಿ ಮತ್ತು ರಫ್ತು ಮಾರುಕಟ್ಟೆಯಲ್ಲಿ ಸುಲಭ ಮಾರಾಟ.",
        "hi": "छायादार और अंतरफसल बगीचों में बेहतरीन मुनाफा; मंडी व निर्यात बाजार में तुरंत बिक्री।",
    },
    "very short turnaround (100 days), low water requirement, assured msp procurement.": {
        "kn": "ಕೇವಲ 100 ದಿನಗಳ ಅಲ್ಪಾವಧಿ ಬೆಳೆ, ಕಡಿಮೆ ನೀರಿನ ಅವಶ್ಯಕತೆ ಮತ್ತು ಖಚಿತ ಕನಿಷ್ಠ ಬೆಂಬಲ ಬೆಲೆ (MSP) ಖರೀದಿ.",
        "hi": "बहुत कम समय (100 दिन) में तैयार, कम पानी की जरूरत और सुनिश्चित एमएसपी (MSP) खरीद।",
    },
    "zero extra land footprint when trailed on arecanut/silver oak trunks; premium global value.": {
        "kn": "ಅಡಿಕೆ ಅಥವಾ ಸಿಲ್ವರ್ ಓಕ್ ಮರಗಳ ಮೇಲೆ ಹಬ್ಬಿಸುವುದರಿಂದ ಹೆಚ್ಚುವರಿ ಜಮೀನು ಬೇಕಿಲ್ಲ; ಜಾಗತಿಕ ಮಾರುಕಟ್ಟೆಯಲ್ಲಿ ಉತ್ತಮ ಬೆಲೆ.",
        "hi": "सुपारी या सिल्वर ओक के पेड़ों पर चढ़ाने से अतिरिक्त जमीन नहीं लगती; वैश्विक बाजार में प्रीमियम दाम।",
    },
    "fixes 40kg nitrogen/acre in soil naturally; thrives in semi-arid and low-rainfall spells.": {
        "kn": "ಮಣ್ಣಿನಲ್ಲಿ ಎಕರೆಗೆ 40 ಕೆಜಿ ಸಾರಜನಕವನ್ನು ನೈಸರ್ಗಿಕವಾಗಿ ಸ್ಥಿರೀಕರಿಸುತ್ತದೆ; ಕಡಿಮೆ ಮಳೆ ಮತ್ತು ಒಣ ಹವಾಮಾನದಲ್ಲೂ ಚೆನ್ನಾಗಿ ಬೆಳೆಯುತ್ತದೆ.",
        "hi": "मिट्टी में प्रति एकड़ 40 किलो नाइट्रोजन प्राकृतिक रूप से बढ़ाता है; कम बारिश व शुष्क मौसम में भी खूब उगता है।",
    },
    "staple food security, reliable local apmc procurement and straw byproduct for cattle feed.": {
        "kn": "ಪ್ರಮುಖ ಆಹಾರ ಭದ್ರತೆ, ಸ್ಥಳೀಯ ಎಪಿಎಂಸಿಯಲ್ಲಿ ನಂಬಲರ್ಹ ಖರೀದಿ ಹಾಗೂ ಜಾನುವಾರು ಮೇವಿಗೆ ಭತ್ತದ ಹುಲ್ಲು ಲಭ್ಯ.",
        "hi": "मुख्य खाद्य सुरक्षा, स्थानीय एपीएमसी मंडी में भरोसेमंद खरीद और मवेशियों के चारे के लिए पुआल उपलब्ध।",
    },
    "perennial high-cash yield spanning 25+ productive years; strong cooperative auction support.": {
        "kn": "25+ ವರ್ಷಗಳವರೆಗೆ ನಿರಂತರ ಅಧಿಕ ನಗದು ಆದಾಯ ನೀಡುವ ಬಹುವಾರ್ಷಿಕ ಬೆಳೆ; ಸಹಕಾರಿ ಹರಾಜು ಮಾರುಕಟ್ಟೆಯ ಬಲವಾದ ಬೆಂಬಲ.",
        "hi": "25+ वर्षों तक लगातार उच्च नकद आय देने वाली बहुवर्षीय फसल; सहकारी नीलामी बाजार का मजबूत सहारा।",
    },
    "assured frp/sap mill payout per tonne plus ratoon crop savings and jaggery/bagasse value.": {
        "kn": "ಪ್ರತಿ ಟನ್‌ಗೆ ಕಾರ್ಖಾನೆಗಳಿಂದ ಖಚಿತ FRP/SAP ಪಾವತಿ, ಜೊತೆಗೆ ಕೂಳೆ ಬೆಳೆ ಉಳಿತಾಯ ಮತ್ತು ಬೆಲ್ಲ/ಸಿಪ್ಪೆ ಆದಾಯ.",
        "hi": "चीनी मिलों से प्रति टन सुनिश्चित FRP/SAP भुगतान, साथ ही पेड़ी फसल में बचत और गुड़/खोई से अतिरिक्त आमदनी।",
    },
    "rapid 115-day cashflow; triple-disease resistant hybrids cut spray costs by 35%.": {
        "kn": "115 ದಿನಗಳಲ್ಲಿ ವೇಗದ ನಗದು ಆದಾಯ; ಮೂರು-ರೋಗ ನಿರೋಧಕ ಹೈಬ್ರಿಡ್ ತಳಿಗಳಿಂದ ಸಿಂಪಡಣೆ ವೆಚ್ಚ 35% ಕಡಿಮೆಯಾಗುತ್ತದೆ.",
        "hi": "115 दिनों में तेज नकद आमदनी; तिहरे रोग-प्रतिरोधी हाइब्रिड बीज से छिड़काव खर्च 35% कम होता है।",
    },
    "strong aug–oct arbitrage when cured rabi bulbs are held in ventilated chawls.": {
        "kn": "ಒಣಗಿಸಿದ ಹಿಂಗಾರು ಈರುಳ್ಳಿಯನ್ನು ಗಾಳಿಯಾಡುವ ಶೇಖರಣಾ ಘಟಕಗಳಲ್ಲಿ ಇಟ್ಟರೆ ಆಗಸ್ಟ್–ಅಕ್ಟೋಬರ್‌ನಲ್ಲಿ ಹೆಚ್ಚಿನ ಬೆಲೆ ಲಭ್ಯ.",
        "hi": "रबी प्याज को हवादार भंडारगृह (चॉल) में सुरक्षित रखने पर अगस्त–अक्टूबर में शानदार भाव मिलता है।",
    },
    "year-round festival demand; tissue-culture plants synchronize bunch harvest & ratoon crop.": {
        "kn": "ವರ್ಷಪೂರ್ತಿ ಹಬ್ಬಗಳ ಬೇಡಿಕೆ; ಟಿಶ್ಯೂ-ಕಲ್ಚರ್ ಸಸಿಗಳಿಂದ ಒಂದೇ ಸಮಯಕ್ಕೆ ಗೊನೆ ಕಟಾವು ಮತ್ತು ಉತ್ತಮ ಕೂಳೆ ಬೆಳೆ ಸಾಧ್ಯ.",
        "hi": "साल भर त्योहारों की मांग; टिश्यू-कल्चर पौधों से एक साथ घौद कटाई और पेड़ी फसल का लाभ मिलता है।",
    },
    "drought-hardy perennial orchard with high export & aseptic pulp processing demand.": {
        "kn": "ಬರ ತಡೆದುಕೊಳ್ಳುವ ಬಹುವಾರ್ಷಿಕ ತೋಟ; ರಫ್ತು ಮತ್ತು ಪಲ್ಪ್ ಸಂಸ್ಕರಣಾ ಉದ್ಯಮದಿಂದ ಭಾರೀ ಬೇಡಿಕೆ ಇದೆ.",
        "hi": "सूखा सहने वाला बहुवर्षीय बाग; निर्यात और मैंगो पल्प प्रसंस्करण उद्योग में इसकी भारी मांग है।",
    },
    "short 110-day oilseed enriching soil nitrogen; high cold-pressed oil & cattle-cake demand.": {
        "kn": "ಮಣ್ಣಿನ ಸಾರಜನಕ ಹೆಚ್ಚಿಸುವ 110 ದಿನಗಳ ಎಣ್ಣೆಕಾಳು ಬೆಳೆ; ಗಾಣದ ಎಣ್ಣೆ ಮತ್ತು ಹಿಂಡಿಗೆ ಉತ್ತಮ ಬೇಡಿಕೆ.",
        "hi": "मिट्टी में नाइट्रोजन बढ़ाने वाली 110 दिन की तिलहन फसल; कोल्ड-प्रेस्ड तेल और खली की अच्छी मांग।",
    },
    "thrives in deep black cotton soil with msp support and high-protein cottonseed cake.": {
        "kn": "ಆಳವಾದ ಕಪ್ಪು ಹತ್ತಿ ಮಣ್ಣಿನಲ್ಲಿ ಉತ್ತಮ ಬೆಳವಣಿಗೆ, MSP ಬೆಂಬಲ ಹಾಗೂ ಅಧಿಕ ಪ್ರೋಟೀನ್‌ಯುಕ್ತ ಹತ್ತಿ ಬೀಜದ ಹಿಂಡಿ ಲಭ್ಯ.",
        "hi": "गहरी काली कपास मिट्टी में बेहतरीन उपज, MSP समर्थन और उच्च प्रोटीन युक्त बिनौला खली का लाभ।",
    },
}

_MATCH_LEVEL_I18N: Dict[str, Dict[str, str]] = {
    "high suitability": {
        "kn": "ಅತಿ ಸೂಕ್ತ",
        "hi": "अत्यधिक उपयुक्त",
    },
    "moderate suitability": {
        "kn": "ಮಧ್ಯಮ ಸೂಕ್ತ",
        "hi": "मध्यम उपयुक्त",
    },
}


def localize_soil_name(
    soil_name: Optional[str],
    language: str = "en",
) -> Optional[str]:
    """Return localized Kannada ('kn') or Hindi ('hi') soil name, or None for 'en'/unmapped."""
    if not soil_name or not isinstance(soil_name, str):
        return None
    short = _short_lang(language)
    if short not in SUPPORTED_LOCALES:
        return None
    entry = _SOILS_I18N.get(soil_name.strip().lower())
    return entry.get(short) if entry else None


def localize_soil_map(
    soils: List[str],
    language: str = "en",
) -> Dict[str, str]:
    """Return {canonical_soil: localized_soil} for 'kn'/'hi', or {} for 'en'/unmapped."""
    if not soils:
        return {}
    short = _short_lang(language)
    if short not in SUPPORTED_LOCALES:
        return {}
    out: Dict[str, str] = {}
    for soil in soils:
        loc = localize_soil_name(soil, language)
        if loc:
            out[soil] = loc
    return out


def _localize_yield_range(
    yield_text: Optional[str],
    language: str = "en",
) -> Optional[str]:
    """Translate '<min> - <max> Quintals (Dry)', 'Quintals', or 'Tonnes' into kn/hi."""
    if not yield_text or not isinstance(yield_text, str):
        return None
    short = _short_lang(language)
    if short not in SUPPORTED_LOCALES:
        return None
    m = _YIELD_RANGE_RE.match(yield_text)
    if not m:
        return None
    unit_key = re.sub(r"\s+", " ", m.group(3).strip().lower())
    unit_entry = _YIELD_UNIT_I18N.get(unit_key)
    if not unit_entry:
        return None
    return f"{m.group(1)} - {m.group(2)} {unit_entry[short]}"


def _lookup_i18n(
    mapping: Dict[str, Dict[str, str]],
    value: Optional[str],
    short: str,
) -> Optional[str]:
    if not value or not isinstance(value, str) or short not in SUPPORTED_LOCALES:
        return None
    entry = mapping.get(value.strip().lower())
    return entry.get(short) if entry else None


def localize_profit_benchmark(
    item: Dict[str, Any],
    language: str = "en",
) -> Dict[str, Any]:
    """
    Return a new benchmark dict preserving all canonical English fields unchanged
    and adding `localized_*` fields for 'kn'/'hi' (or None when language is 'en'/unmapped).
    """
    short = _short_lang(language)
    result = dict(item)

    if short not in SUPPORTED_LOCALES:
        result.update({
            "localized_crop_name": None,
            "localized_water_demand": None,
            "localized_avg_yield": None,
            "localized_risk_factor": None,
            "localized_advantages": None,
            "localized_match_level": None,
        })
        return result

    crop_name = item.get("crop_name")
    if short == "kn":
        crop_kn = item.get("crop_kannada")
        loc_crop = (
            crop_kn.strip()
            if isinstance(crop_kn, str) and crop_kn.strip()
            else _lookup_i18n(_BENCHMARK_CROP_NAMES_I18N, crop_name, "kn")
        )
    else:
        loc_crop = _lookup_i18n(_BENCHMARK_CROP_NAMES_I18N, crop_name, short)

    result.update({
        "localized_crop_name": loc_crop,
        "localized_water_demand": _lookup_i18n(_WATER_DEMAND_I18N, item.get("water_demand"), short),
        "localized_avg_yield": _localize_yield_range(item.get("avg_yield_per_acre"), language),
        "localized_risk_factor": _lookup_i18n(_RISK_FACTOR_I18N, item.get("risk_factor"), short),
        "localized_advantages": _lookup_i18n(_ADVANTAGES_I18N, item.get("advantages"), short),
        "localized_match_level": _lookup_i18n(_MATCH_LEVEL_I18N, item.get("match_level"), short),
    })
    return result
