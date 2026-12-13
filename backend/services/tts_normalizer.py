"""
TTS Text Normalizer for Sarvam AI (bulbul:v3) and edge-tts synthesis.

Strips Markdown formatting and URLs, and expands numeric/percent ranges and
Indian rupee amounts into natural spoken text per target language so hyphens
and symbols are never read awkwardly.
"""
from __future__ import annotations

import re
from typing import Optional

try:
    import language_config
except ImportError:  # pragma: no cover - defensive fallback
    language_config = None  # type: ignore[assignment]


_RANGE_CONNECTORS = {
    "kn": r"\1 ರಿಂದ \2",
    "hi": r"\1 से \2",
    "mr": r"\1 से \2",
    "ta": r"\1 முதல் \2 வரை",
    "te": r"\1 నుండి \2",
    "ml": r"\1 മുതൽ \2 വരെ",
    "bn": r"\1 থেকে \2",
    "gu": r"\1 થી \2",
    "pa": r"\1 ਤੋਂ \2",
    "en": r"\1 to \2",
}

_PERCENT_WORDS = {
    "kn": "ಶೇಕಡಾ",
    "hi": "प्रतिशत",
    "mr": "टक्के",
    "ta": "சதவீதம்",
    "te": "శాతం",
    "ml": "ശതമാനം",
    "bn": "শতাংশ",
    "gu": "ટકા",
    "pa": "ਪ੍ਰਤੀਸ਼ਤ",
    "en": "percent",
}

_LAKH_WORDS = {
    "kn": "ಲಕ್ಷ",
    "hi": "लाख",
    "mr": "लाख",
    "ta": "லட்சம்",
    "te": "లక్ష",
    "ml": "ലക്ഷം",
    "bn": "লক্ষ",
    "gu": "લાખ",
    "pa": "ਲੱਖ",
    "en": "lakh",
}

_RUPEE_WORDS = {
    "kn": "ರೂಪಾಯಿ",
    "hi": "रुपये",
    "mr": "रुपये",
    "ta": "ரூபாய்",
    "te": "రూపాయలు",
    "ml": "രൂപ",
    "bn": "টাকা",
    "gu": "રૂપિયા",
    "pa": "ਰੁਪਏ",
    "en": "rupees",
}

_PER_CONNECTORS = {
    "kn": "ಪ್ರತಿ",
    "hi": "प्रति",
    "mr": "प्रति",
    "ta": "ஒரு",
    "te": "ప్రతి",
    "ml": "ഓരോ",
    "bn": "প্রতি",
    "gu": "પ્રતિ",
    "pa": "ਪ੍ਰਤੀ",
    "en": "per",
}

_CELSIUS_LABELS = {
    "kn": " ಡಿಗ್ರಿ ಸೆಲ್ಸಿಯಸ್",
    "hi": " डिग्री सेल्सियस",
    "mr": " अंश सेल्सिअस",
    "ta": " டிகிரி செல்சியஸ்",
    "te": " డిగ్రీల సెల్సియస్",
    "ml": " ഡിഗ്രി സെൽഷ്യസ്",
    "bn": " ডিগ্রি সেলসিয়াস",
    "gu": " ડિગ્રી સેલ્સિયસ",
    "pa": " ਡਿਗਰੀ ਸੈਲਸੀਅਸ",
    "en": " degrees Celsius",
}

_UNIT_MAPS = {
    "kn": {
        "ml": "ಮಿಲಿ", "mg": "ಮಿಲಿಗ್ರಾಂ", "g": "ಗ್ರಾಂ", "gm": "ಗ್ರಾಂ", "gms": "ಗ್ರಾಂ",
        "gram": "ಗ್ರಾಂ", "grams": "ಗ್ರಾಂ", "kg": "ಕೆಜಿ", "kgs": "ಕೆಜಿ",
        "kilogram": "ಕಿಲೋಗ್ರಾಂ", "kilograms": "ಕಿಲೋಗ್ರಾಂ",
        "l": "ಲೀಟರ್", "ltr": "ಲೀಟರ್", "litre": "ಲೀಟರ್", "litres": "ಲೀಟರ್",
        "liter": "ಲೀಟರ್", "liters": "ಲೀಟರ್",
        "acre": "ಎಕರೆ", "acres": "ಎಕರೆ", "ac": "ಎಕರೆ",
        "hectare": "ಹೆಕ್ಟೇರ್", "hectares": "ಹೆಕ್ಟೇರ್", "ha": "ಹೆಕ್ಟೇರ್",
        "barrel": "ಬ್ಯಾರೆಲ್", "barrels": "ಬ್ಯಾರೆಲ್",
        "knapsack": "ನ್ಯಾಪ್‌ಸ್ಯಾಕ್", "knapsacks": "ನ್ಯಾಪ್‌ಸ್ಯಾಕ್",
        "tank": "ಟ್ಯಾಂಕ್", "tanks": "ಟ್ಯಾಂಕ್",
        "quintal": "ಕ್ವಿಂಟಲ್", "quintals": "ಕ್ವಿಂಟಲ್",
        "tonne": "ಟನ್", "tonnes": "ಟನ್", "ton": "ಟನ್", "tons": "ಟನ್",
        "cm": "ಸೆಂಟಿಮೀಟರ್", "mm": "ಮಿಲಿಮೀಟರ್", "ppm": "ಪಿಪಿಎಂ", "ph": "ಪಿಎಚ್",
        "npk": "ಎನ್‌ಪಿಕೆ", "dap": "ಡಿಎಪಿ", "mop": "ಎಂಒಪಿ", "phi": "ಪಿಎಚ್‌ಐ",
        "ppe": "ಪಿಪಿಇ", "apmc": "ಎಪಿಎಂಸಿ", "msp": "ಎಂಎಸ್‌ಪಿ", "kcc": "ಕೆಸಿಸಿ", "rtc": "ಆರ್‌ಟಿಸಿ",
        "per": "ಪ್ರತಿ", "to": "ರಿಂದ", "or": "ಅಥವಾ",
        "days": "ದಿನಗಳು", "day": "ದಿನ", "hours": "ಗಂಟೆಗಳು", "hour": "ಗಂಟೆ", "hrs": "ಗಂಟೆ", "hr": "ಗಂಟೆ",
        "months": "ತಿಂಗಳು", "month": "ತಿಂಗಳು", "years": "ವರ್ಷಗಳು", "year": "ವರ್ಷ",
        "rs": "ರೂಪಾಯಿ", "inr": "ರೂಪಾಯಿ",
    },
    "hi": {
        "ml": "मिली", "mg": "मिलीग्राम", "g": "ग्राम", "gm": "ग्राम", "gms": "ग्राम",
        "gram": "ग्राम", "grams": "ग्राम", "kg": "किलो", "kgs": "किलो",
        "kilogram": "किलोग्राम", "kilograms": "किलोग्राम",
        "l": "लीटर", "ltr": "लीटर", "litre": "लीटर", "litres": "लीटर",
        "liter": "लीटर", "liters": "लीटर",
        "acre": "एकड़", "acres": "एकड़", "ac": "एकड़",
        "hectare": "हेक्टेयर", "hectares": "हेक्टेयर", "ha": "हेक्टेयर",
        "barrel": "बैरल", "barrels": "बैरल",
        "knapsack": "नैपसैक", "knapsacks": "नैपसैक",
        "tank": "टैंक", "tanks": "टैंक",
        "quintal": "क्विंटल", "quintals": "क्विंटल",
        "tonne": "टन", "tonnes": "टन", "ton": "टन", "tons": "टन",
        "cm": "सेंटीमीटर", "mm": "मिलीमीटर", "ppm": "पीपीएम", "ph": "पीएच",
        "npk": "एनपीके", "dap": "डीएपी", "mop": "एमओपी", "phi": "पीएचआई",
        "ppe": "पीपीई", "apmc": "एपीएमसी", "msp": "एमएसपी", "kcc": "केसीसी", "rtc": "आरटीसी",
        "per": "प्रति", "to": "से", "or": "या",
        "days": "दिन", "day": "दिन", "hours": "घंटे", "hour": "घंटा", "hrs": "घंटे", "hr": "घंटा",
        "months": "महीने", "month": "महीना", "years": "साल", "year": "साल",
        "rs": "रुपये", "inr": "रुपये",
    },
    "mr": {
        "ml": "मिली", "mg": "मिलीग्रॅम", "g": "ग्रॅम", "gm": "ग्रॅम", "gms": "ग्रॅम",
        "gram": "ग्रॅम", "grams": "ग्रॅम", "kg": "किलो", "kgs": "किलो",
        "kilogram": "किलोग्रॅम", "kilograms": "किलोग्रॅम",
        "l": "लिटर", "ltr": "लिटर", "litre": "लिटर", "litres": "लिटर",
        "liter": "लिटर", "liters": "लिटर",
        "acre": "एकर", "acres": "एकर", "ac": "एकर",
        "hectare": "हेक्टर", "hectares": "हेक्टर", "ha": "हेक्टर",
        "barrel": "बॅरेल", "barrels": "बॅरेल",
        "knapsack": "नॅपसॅक", "knapsacks": "नॅपसॅक",
        "tank": "टाकी", "tanks": "टाकी",
        "quintal": "क्विंटल", "quintals": "क्विंटल",
        "tonne": "टन", "tonnes": "टन", "ton": "टन", "tons": "टन",
        "cm": "सेंटीमीटर", "mm": "मिलीमीटर", "ppm": "पीपीएम", "ph": "पीएच",
        "npk": "एनपीके", "dap": "डीएपी", "mop": "एमओपी", "phi": "पीएचआय",
        "ppe": "पीपीई", "apmc": "एपीएमसी", "msp": "एमएसपी", "kcc": "केसीसी", "rtc": "आरटीसी",
        "per": "प्रति", "to": "से", "or": "किंवा",
        "days": "दिवस", "day": "दिवस", "hours": "तास", "hour": "तास", "hrs": "तास", "hr": "तास",
        "rs": "रुपये", "inr": "रुपये",
    },
    "ta": {
        "ml": "மில்லி", "mg": "மில்லிகிராம்", "g": "கிராம்", "gm": "கிராம்", "gms": "கிராம்",
        "gram": "கிராம்", "grams": "கிராம்", "kg": "கிலோ", "kgs": "கிலோ",
        "kilogram": "கிலோகிராம்", "kilograms": "கிலோகிராம்",
        "l": "லிட்டர்", "ltr": "லிட்டர்", "litre": "லிட்டர்", "litres": "லிட்டர்",
        "liter": "லிட்டர்", "liters": "லிட்டர்",
        "acre": "ஏக்கர்", "acres": "ஏக்கர்", "ac": "ஏக்கர்",
        "hectare": "ஹெக்டேர்", "hectares": "ஹெக்டேர்", "ha": "ஹெக்டேர்",
        "barrel": "பேரல்", "barrels": "பேரல்",
        "knapsack": "நேப்சாக்", "knapsacks": "நேப்சாக்",
        "tank": "டேங்க்", "tanks": "டேங்க்",
        "quintal": "குவிண்டால்", "quintals": "குவிண்டால்",
        "tonne": "டன்", "tonnes": "டன்", "ton": "டன்", "tons": "டன்",
        "cm": "சென்டிமீட்டர்", "mm": "மில்லிமீட்டர்", "ppm": "பிபிஎம்", "ph": "பிஎச்",
        "npk": "என்பிகே", "dap": "டிஏபி", "mop": "எம்ஓபி", "phi": "பிஎச்ஐ",
        "ppe": "பிபிஇ", "apmc": "ஏபிஎம்சி", "msp": "எம்எஸ்பி", "kcc": "கேசிசி", "rtc": "ஆர்டிசி",
        "per": "ஒரு", "to": "முதல்", "or": "அல்லது",
        "days": "நாட்கள்", "day": "நாள்", "hours": "மணி", "hour": "மணி", "hrs": "மணி", "hr": "மணி",
        "rs": "ரூபாய்", "inr": "ரூபாய்",
    },
    "te": {
        "ml": "మిల్లీ", "mg": "మిల్లీగ్రామ్", "g": "గ్రాము", "gm": "గ్రాము", "gms": "గ్రాము",
        "gram": "గ్రాము", "grams": "గ్రాములు", "kg": "కిలో", "kgs": "కిలోలు",
        "kilogram": "కిలోగ్రాము", "kilograms": "కిలోగ్రాములు",
        "l": "లీటర్", "ltr": "లీటర్", "litre": "లీటర్", "litres": "లీటర్లు",
        "liter": "లీటర్", "liters": "లీటర్లు",
        "acre": "ఎకరం", "acres": "ఎకరాలు", "ac": "ఎకరం",
        "hectare": "హెక్టారు", "hectares": "హెక్టార్లు", "ha": "హెక్టారు",
        "barrel": "బ్యారెల్", "barrels": "బ్యారెల్",
        "knapsack": "న్యాప్‌శాక్", "knapsacks": "న్యాప్‌శాక్",
        "tank": "ట్యాంక్", "tanks": "ట్యాంక్",
        "quintal": "క్వింటాల్", "quintals": "క్వింటాళ్లు",
        "tonne": "టన్ను", "tonnes": "టన్నులు", "ton": "టన్ను", "tons": "టన్నులు",
        "cm": "సెంటీమీటర్", "mm": "మిల్లీమీటర్", "ppm": "పీపీఎం", "ph": "పీహెచ్",
        "npk": "ఎన్‌పికె", "dap": "డీఏపీ", "mop": "ఎంఓపీ", "phi": "పీహెచ్‌ఐ",
        "ppe": "పీపీఈ", "apmc": "ఏపీఎంసీ", "msp": "ఎంఎస్‌పీ", "kcc": "కేసీసీ", "rtc": "ఆర్‌టీసీ",
        "per": "ప్రతి", "to": "నుండి", "or": "లేదా",
        "days": "రోజులు", "day": "రోజు", "hours": "గంటలు", "hour": "గంట", "hrs": "గంటలు", "hr": "గంట",
        "rs": "రూపాయలు", "inr": "రూపాయలు",
    },
    "ml": {
        "ml": "മില്ലി", "g": "ഗ്രാം", "kg": "കിലോ", "l": "ലിറ്റർ", "litre": "ലിറ്റർ",
        "acre": "ഏക്കർ", "barrel": "ബാരൽ", "knapsack": "നാപ്‌സാക്ക്", "per": "ഓരോ",
    },
    "bn": {
        "ml": "মিলি", "g": "গ্রাম", "kg": "কেজি", "l": "লিটার", "litre": "লিটার",
        "acre": "একর", "barrel": "ব্যারেল", "knapsack": "ন্যাপস্যাক", "per": "প্রতি",
    },
    "gu": {
        "ml": "મિલી", "g": "ગ્રામ", "kg": "કિલો", "l": "લિટર", "litre": "લિટર",
        "acre": "એકર", "barrel": "બેરલ", "knapsack": "નેપસેક", "per": "પ્રતિ",
    },
    "pa": {
        "ml": "ਮਿਲੀ", "g": "ਗ੍ਰਾਮ", "kg": "ਕਿਲੋ", "l": "ਲੀਟਰ", "litre": "ਲੀਟਰ",
        "acre": "ਏਕੜ", "barrel": "ਬੈਰਲ", "knapsack": "ਨੈਪਸੈਕ", "per": "ਪ੍ਰਤੀ",
    },
}

_ATTACHED_UNIT_PATTERN = re.compile(
    r"(?<![A-Za-z])(\d+(?:\.\d+)?)\s*(ml|mg|kg|kgs|kilogram|kilograms|gm|gms|gram|grams|g|l|ltr|litre|litres|liter|liters|cm|mm|ppm|ha|ac|acre|acres)\b",
    flags=re.IGNORECASE,
)

_URL_RE = re.compile(r"(?:https?://|www\.)\S+", flags=re.IGNORECASE)
_SENTENCE_END_PUNCT_RE = re.compile(r"[.!?।]$")
_EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\U00002700-\U000027BF\U00002600-\U000026FF\U0000FE00-\U0000FE0F\u200d]+"
)
_RUPEE_AMOUNT_RE = re.compile(r"₹\s*(\d{1,3}(?:,\d{2,3})*(?:\.\d+)?|\d+(?:\.\d+)?)")
_PERCENT_RANGE_RE = re.compile(
    r"(?<![\d.\-–])(\d+(?:\.\d+)?)\s*%\s*[-–]\s*(\d+(?:\.\d+)?)\s*%"
)
_NUMERIC_RANGE_RE = re.compile(
    r"(?<![\d.\-–])(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)(?!\s*[-–]\s*\d)"
)
_SINGLE_PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")


def _short_lang_code(language_code: Optional[str]) -> str:
    raw = (language_code or "en-IN").strip()
    if language_config is not None:
        norm = language_config.normalize_language_code(raw, default="kn-IN")
        if norm != "auto":
            return norm.split("-")[0].lower()
    return raw.split("-")[0].lower() or "en"


def _format_rupee_amount(raw_num: str, short_lang: str) -> str:
    rupee_word = _RUPEE_WORDS.get(short_lang, _RUPEE_WORDS["en"])
    lakh_word = _LAKH_WORDS.get(short_lang, _LAKH_WORDS["en"])
    numeric_str = raw_num.replace(",", "")
    try:
        value = float(numeric_str)
    except ValueError:
        return f"{rupee_word} {raw_num}"

    if value >= 100000 and value % 100000 == 0:
        lakhs = int(value // 100000)
        return f"{lakhs} {lakh_word} {rupee_word}"
    if value >= 100000 and value % 50000 == 0:
        lakhs_f = value / 100000.0
        return f"{lakhs_f:g} {lakh_word} {rupee_word}"
    return f"{rupee_word} {raw_num}"


def strip_markdown_and_emojis(text: str) -> str:
    """Strip Markdown formatting, bare URLs, and emojis while preserving headings as sentences."""
    if not text:
        return ""

    spoken_lines: list[str] = []
    for raw_line in re.split(r"\r?\n", text):
        line = raw_line.strip()
        if not line:
            continue
        if re.fullmatch(r"[-*_]{3,}", line):
            continue

        # Convert markdown links [label](url) -> label before stripping bare URLs
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
        line = _URL_RE.sub("", line)
        line = re.sub(r"`+", "", line)
        line = re.sub(r"^\s*(?:>\s*)+", "", line)
        line = re.sub(r"^\s*#{1,6}\s*", "", line)
        line = re.sub(r"\s*#+\s*$", "", line)
        line = re.sub(r"#+", "", line)
        line = re.sub(r"^\s*[-*•+]\s+", "", line)
        line = re.sub(r"\*{1,3}|_{1,3}|~~", "", line)
        line = _EMOJI_RE.sub("", line)
        line = re.sub(r"\s+", " ", line).strip()
        if not line:
            continue

        if line.endswith((":", ";")):
            line = re.sub(r"[:;]+$", "", line).strip()
            if not line:
                continue

        if not _SENTENCE_END_PUNCT_RE.search(line):
            line = f"{line}."

        spoken_lines.append(line)

    cleaned = " ".join(spoken_lines)
    cleaned = re.sub(r"\.\s*\.", ".", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def truncate_speech_text(cleaned: str, max_len: int = 2200) -> str:
    """Truncate sanitized speech text safely at a sentence or word boundary."""
    if len(cleaned) <= max_len:
        return cleaned
    candidate = cleaned[:max_len]
    last_boundary = max(
        candidate.rfind("."),
        candidate.rfind("!"),
        candidate.rfind("?"),
        candidate.rfind("।"),
    )
    if last_boundary > 0:
        return candidate[: last_boundary + 1].strip()
    if " " in candidate:
        return candidate.rsplit(" ", 1)[0].strip()
    return candidate


def clean_text_for_speech(text: str) -> str:
    """Strip Markdown symbols, URLs, emojis, and extra whitespace; truncate <= 2200 chars."""
    return truncate_speech_text(strip_markdown_and_emojis(text))


def normalize_text_for_tts(
    text: str,
    language_code: str = "kn-IN",
    *,
    short_lang_override: Optional[str] = None,
) -> str:
    """
    Sanitize text before Sarvam AI or edge-tts synthesis:
    - Strips Markdown formatting, URLs, and emojis.
    - Expands percent ranges (`50%-85%`) and numeric ranges (`12-18 months`).
    - Expands rupee amounts (`₹2,00,000` -> `2 lakh rupees` in EN, localized in KN/HI).
    - Localizes units and strips stray English words for non-English scripts.
    """
    cleaned = strip_markdown_and_emojis(text)
    if not cleaned:
        return ""

    short_lang = (short_lang_override or _short_lang_code(language_code)).lower()
    range_repl = _RANGE_CONNECTORS.get(short_lang, _RANGE_CONNECTORS["en"])
    percent_word = _PERCENT_WORDS.get(short_lang, _PERCENT_WORDS["en"])

    # 1. Expand percent ranges first: 50%-85% -> 50 to 85 percent / 50 ರಿಂದ 85 ಶೇಕಡಾ / 50 से 85 प्रतिशत
    def _expand_percent_range(m: re.Match[str]) -> str:
        expanded = range_repl.replace(r"\1", m.group(1)).replace(r"\2", m.group(2))
        return f"{expanded} {percent_word}"

    cleaned = _PERCENT_RANGE_RE.sub(_expand_percent_range, cleaned)

    # 2. Expand rupee amounts: ₹2,00,000 -> 2 lakh rupees (or localized equivalent)
    cleaned = _RUPEE_AMOUNT_RE.sub(
        lambda m: _format_rupee_amount(m.group(1), short_lang),
        cleaned,
    )

    # 3. Expand numeric hyphen/en-dash ranges: 12-18 -> 12 to 18 / 12 ರಿಂದ 18 / 12 से 18
    cleaned = _NUMERIC_RANGE_RE.sub(range_repl, cleaned)

    # Multi-part numeric codes like 19-19-19 -> 19, 19, 19 (avoids "minus")
    cleaned = re.sub(r"(\d+)\s*[-–]\s*(\d+)\s*[-–]\s*(\d+)", r"\1, \2, \3", cleaned)

    # 4. Expand remaining standalone percentages: 85% -> 85 percent
    cleaned = _SINGLE_PERCENT_RE.sub(rf"\1 {percent_word}", cleaned)

    # 5. Localize temperature degree markers like °C
    celsius_label = _CELSIUS_LABELS.get(short_lang, _CELSIUS_LABELS["en"])
    cleaned = re.sub(r"°\s*[Cc]\b", celsius_label, cleaned)

    # 6. Map common agricultural units and acronyms into target script for non-English voices
    unit_map = _UNIT_MAPS.get(short_lang, {})
    if short_lang != "en" and unit_map:
        cleaned = _ATTACHED_UNIT_PATTERN.sub(
            lambda m: f"{m.group(1)} {unit_map.get(m.group(2).lower(), m.group(2))}",
            cleaned,
        )
        cleaned = re.sub(
            r"\b([A-Za-z]+)\b",
            lambda m: unit_map.get(m.group(1).lower(), m.group(1)),
            cleaned,
        )

    # 7. Replace standalone '/' separators between words or units with localized 'per' or pause
    per_word = _PER_CONNECTORS.get(short_lang, "per")
    unit_denoms = {
        "l", "ltr", "litre", "litres", "liter", "liters",
        "acre", "acres", "ac", "hectare", "hectares", "ha",
        "barrel", "barrels", "knapsack", "knapsacks", "tank", "tanks",
        "quintal", "quintals", "tonne", "tonnes", "ton", "tons",
        "kg", "kgs", "g", "ml", "day", "days", "week", "month",
    }
    if unit_map:
        unit_denoms.update(unit_map.values())
    denom_alts = "|".join(sorted((re.escape(u) for u in unit_denoms), key=len, reverse=True))
    cleaned = re.sub(
        rf"(?<!\d)\s*/\s*(?=(?:\d+\s*)?(?:{denom_alts})(?=\s|$|[.,;:!?)]))",
        f" {per_word} ",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"(?<!\d)\s*/\s*(?!\d)", ", ", cleaned)

    # 8. Strip stray leftover ASCII/English words when non-English is active
    if short_lang != "en":
        cleaned = re.sub(r"[A-Za-z]+", "", cleaned)
        cleaned = re.sub(r"\(\s*\)|\[\s*\]", "", cleaned)
        cleaned = re.sub(r"\s+[—–-]+\s+", ", ", cleaned)
        cleaned = re.sub(r",\s*,+", ",", cleaned)
        cleaned = re.sub(r"\s+([,.;:!?।])", r"\1", cleaned)
        cleaned = re.sub(r"(?:^|\s)[.!?।]+(?=\s|$)", " ", cleaned)
        cleaned = re.sub(r"^[,;:.!?।\s]+", "", cleaned)

    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return truncate_speech_text(cleaned)
