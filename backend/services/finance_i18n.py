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
from typing import Dict, Optional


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
