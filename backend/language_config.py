"""
Unified Pan-Indian Language & State Configuration for Farm Advisor (KrishiMitra).
Provides:
- Canonical language registry (code, English name, native script name, edge-tts neural voice, aliases)
- Language matching from text (English names, native scripts, phonetic spellings)
- State-to-default-language mapping for major Indian states
"""
import re
from typing import Dict, List, Optional

SUPPORTED_LANGUAGES: Dict[str, Dict[str, object]] = {
    "kn-IN": {
        "code": "kn-IN",
        "short_code": "kn",
        "english_name": "Kannada",
        "native_name": "ಕನ್ನಡ",
        "gemini_name": "Kannada (ಕನ್ನಡ)",
        "edge_tts_voice": "kn-IN-SapnaNeural",
        "edge_tts_fallback": "en-IN-NeerjaNeural",
        "aliases": [
            "kn", "kn-in", "kannada", "kanada", "kannad", "karnataka", "ಕನ್ನಡ", "ಕನ್ನಡದಲ್ಲಿ",
        ],
    },
    "hi-IN": {
        "code": "hi-IN",
        "short_code": "hi",
        "english_name": "Hindi",
        "native_name": "हिन्दी",
        "gemini_name": "Hindi (हिन्दी)",
        "edge_tts_voice": "hi-IN-SwaraNeural",
        "edge_tts_fallback": "en-IN-NeerjaNeural",
        "aliases": [
            "hi", "hi-in", "hindi", "hindhi", "hindustani", "हिन्दी", "हिंदी",
        ],
    },
    "te-IN": {
        "code": "te-IN",
        "short_code": "te",
        "english_name": "Telugu",
        "native_name": "తెలుగు",
        "gemini_name": "Telugu (తెలుగు)",
        "edge_tts_voice": "te-IN-ShrutiNeural",
        "edge_tts_fallback": "en-IN-NeerjaNeural",
        "aliases": [
            "te", "te-in", "telugu", "telgu", "telagu", "తెలుగు",
        ],
    },
    "ta-IN": {
        "code": "ta-IN",
        "short_code": "ta",
        "english_name": "Tamil",
        "native_name": "தமிழ்",
        "gemini_name": "Tamil (தமிழ்)",
        "edge_tts_voice": "ta-IN-PallaviNeural",
        "edge_tts_fallback": "en-IN-NeerjaNeural",
        "aliases": [
            "ta", "ta-in", "tamil", "tamizh", "thamil", "தமிழ்",
        ],
    },
    "mr-IN": {
        "code": "mr-IN",
        "short_code": "mr",
        "english_name": "Marathi",
        "native_name": "मराठी",
        "gemini_name": "Marathi (मराठी)",
        "edge_tts_voice": "mr-IN-AarohiNeural",
        "edge_tts_fallback": "hi-IN-SwaraNeural",
        "aliases": [
            "mr", "mr-in", "marathi", "marati", "मराठी",
        ],
    },
    "ml-IN": {
        "code": "ml-IN",
        "short_code": "ml",
        "english_name": "Malayalam",
        "native_name": "മലയാളം",
        "gemini_name": "Malayalam (മലയാളം)",
        "edge_tts_voice": "ml-IN-SobhanaNeural",
        "edge_tts_fallback": "en-IN-NeerjaNeural",
        "aliases": [
            "ml", "ml-in", "malayalam", "malyalam", "മലയാളം",
        ],
    },
    "bn-IN": {
        "code": "bn-IN",
        "short_code": "bn",
        "english_name": "Bengali",
        "native_name": "বাংলা",
        "gemini_name": "Bengali (বাংলা)",
        "edge_tts_voice": "bn-IN-TanishaaNeural",
        "edge_tts_fallback": "hi-IN-SwaraNeural",
        "aliases": [
            "bn", "bn-in", "bengali", "bangla", "bangali", "বাংলা",
        ],
    },
    "gu-IN": {
        "code": "gu-IN",
        "short_code": "gu",
        "english_name": "Gujarati",
        "native_name": "ગુજરાતી",
        "gemini_name": "Gujarati (ગુજરાતી)",
        "edge_tts_voice": "gu-IN-DhwaniNeural",
        "edge_tts_fallback": "hi-IN-SwaraNeural",
        "aliases": [
            "gu", "gu-in", "gujarati", "gujrati", "ગુજરાતી",
        ],
    },
    "pa-IN": {
        "code": "pa-IN",
        "short_code": "pa",
        "english_name": "Punjabi",
        "native_name": "ਪੰਜਾਬੀ",
        "gemini_name": "Punjabi (ਪੰਜਾਬੀ)",
        "edge_tts_voice": "pa-IN-OjasNeural",
        "edge_tts_fallback": "hi-IN-SwaraNeural",
        "aliases": [
            "pa", "pa-in", "punjabi", "panjabi", "ਪੰਜਾਬੀ", "पंजाबी",
        ],
    },
    "en-IN": {
        "code": "en-IN",
        "short_code": "en",
        "english_name": "English",
        "native_name": "English",
        "gemini_name": "English",
        "edge_tts_voice": "en-IN-NeerjaNeural",
        "edge_tts_fallback": "en-IN-NeerjaNeural",
        "aliases": [
            "en", "en-in", "en-us", "en-gb", "english", "angrezi", "inglish",
        ],
    },
}

STATE_DEFAULT_LANGUAGE: Dict[str, str] = {
    "karnataka": "kn-IN",
    "maharashtra": "mr-IN",
    "tamil nadu": "ta-IN",
    "telangana": "te-IN",
    "andhra pradesh": "te-IN",
    "kerala": "ml-IN",
    "uttar pradesh": "hi-IN",
    "punjab": "pa-IN",
    "haryana": "hi-IN",
    "madhya pradesh": "hi-IN",
    "gujarat": "gu-IN",
    "west bengal": "bn-IN",
    "rajasthan": "hi-IN",
    "bihar": "hi-IN",
    "odisha": "en-IN",
    "delhi": "hi-IN",
    "new delhi": "hi-IN",
    "jharkhand": "hi-IN",
    "chhattisgarh": "hi-IN",
    "uttarakhand": "hi-IN",
    "himachal pradesh": "hi-IN",
    "jammu and kashmir": "hi-IN",
    "ladakh": "hi-IN",
    "chandigarh": "pa-IN",
    "puducherry": "ta-IN",
    "goa": "mr-IN",
    "assam": "bn-IN",
    "tripura": "bn-IN",
    "lakshadweep": "ml-IN",
    "dadra and nagar haveli and daman and diu": "gu-IN",
    "daman and diu": "gu-IN",
    "andaman and nicobar islands": "en-IN",
    "sikkim": "en-IN",
    "meghalaya": "en-IN",
    "mizoram": "en-IN",
    "nagaland": "en-IN",
    "manipur": "en-IN",
    "arunachal pradesh": "en-IN",
}

MAJOR_INDIAN_STATES: List[str] = [
    "Karnataka",
    "Maharashtra",
    "Tamil Nadu",
    "Telangana",
    "Andhra Pradesh",
    "Kerala",
    "Uttar Pradesh",
    "Punjab",
    "Haryana",
    "Madhya Pradesh",
    "Gujarat",
    "West Bengal",
    "Rajasthan",
    "Bihar",
    "Odisha",
]


def get_language_config(lang_code: Optional[str], default: str = "en-IN") -> Dict[str, object]:
    """Return the unified config dict for a language code."""
    normalized = normalize_language_code(lang_code, default=default)
    return SUPPORTED_LANGUAGES.get(normalized, SUPPORTED_LANGUAGES[default])


def normalize_language_code(lang: Optional[str], default: str = "en-IN") -> str:
    """Normalize short codes, BCP-47 codes, English names, native scripts, or phonetic spellings."""
    if not lang:
        return default
    cleaned = lang.strip().lower()
    if cleaned in ("auto", "unknown"):
        return "auto"
    if lang.strip() in SUPPORTED_LANGUAGES:
        return lang.strip()
    short = cleaned.split("-")[0]
    for code, cfg in SUPPORTED_LANGUAGES.items():
        if short == cfg["short_code"] or cleaned in cfg["aliases"]:
            return code
    return default


def match_language_from_text(text: Optional[str]) -> Optional[str]:
    """
    Detect if a user's text or voice-note transcript explicitly selects or names a language
    (e.g. 'Hindi', 'हिन्दी', 'Speak in Punjabi', 'मराठी मध्ये बोला').
    Returns canonical BCP-47 code or None.
    """
    if not text:
        return None
    stripped = text.strip()
    lowered = stripped.lower()

    # Exact or near-exact match first
    for code, cfg in SUPPORTED_LANGUAGES.items():
        for alias in cfg["aliases"]:
            if lowered == alias:
                return code

    # Word-boundary / script substring match
    for code, cfg in SUPPORTED_LANGUAGES.items():
        for alias in cfg["aliases"]:
            if len(alias) <= 2:
                # Avoid false positives on 2-letter codes like 'hi', 'pa', 'mr' in normal sentences
                continue
            if alias.isascii():
                if re.search(rf"\b{re.escape(alias)}\b", lowered):
                    return code
            else:
                if alias in stripped:
                    return code
    return None


def get_default_language_for_state(state: Optional[str], default: str = "en-IN") -> str:
    """Return default regional language code for an Indian state or UT."""
    if not state:
        return default
    cleaned = state.strip().lower()
    if cleaned in STATE_DEFAULT_LANGUAGE:
        return STATE_DEFAULT_LANGUAGE[cleaned]
    for state_key, lang_code in STATE_DEFAULT_LANGUAGE.items():
        if state_key in cleaned or cleaned in state_key:
            return lang_code
    return default


def get_state_language(state: Optional[str], default: str = "en-IN") -> str:
    """Alias for get_default_language_for_state."""
    return get_default_language_for_state(state, default=default)


def resolve_language_name(text: Optional[str], default: Optional[str] = None) -> Optional[str]:
    """
    Resolve a spoken or typed language name (English or native script, e.g.
    'Kannada', 'ಕನ್ನಡ', 'Tamil', 'Hindi', 'Telugu', 'Marathi') to its exact
    BCP-47 language code ('kn-IN', 'ta-IN', 'hi-IN', 'te-IN', 'mr-IN', etc.).
    """
    if not text or not text.strip():
        return default
    matched = match_language_from_text(text)
    if matched:
        return matched
    # Also check cross-script Indic language names (e.g. "ಕನ್ನಡ", "हिंदी", "తెలుగు", etc.)
    cross_script_aliases = {
        "kn-IN": ("कन्नड़", "कन्नड", "కన్నడ", "கன்னடம்", "കന്നഡ", "ಕನ್ನಡದಲ್ಲಿ"),
        "hi-IN": ("ಹಿಂದಿ", "హిందీ", "హింది", "ஹிந்தி", "இந்தி", "ഹിന്ദി", "हिंदी में", "हिन्दी में"),
        "te-IN": ("ತೆಲುಗು", "तेलुगु", "तेलुगू", "தெலுங்கு", "തെലുങ്ക്", "తెలుగులో"),
        "ta-IN": ("ತಮಿಳು", "तमिल", "तमिळ", "తమిళం", "തമിഴ്", "தமிழில்"),
        "mr-IN": ("ಮರಾಠಿ", "मराठी", "మరాఠీ", "மராத்தி", "മറാത്തി", "मराठीत"),
        "ml-IN": ("ಮಲಯಾಳಂ", "मलयालम", "మలయాళం", "மலையாளம்", "മലയാളത്തിൽ"),
        "bn-IN": ("ಬಂಗಾಳಿ", "बंगाली", "बांग्ला", "బెంగాలీ", "வங்காளம்", "ബംഗാളി", "বাংলায়"),
        "gu-IN": ("ಗುಜರಾತಿ", "गुजराती", "గుజరాతీ", "குஜராத்தி", "ഗുജറാത്തി", "ગુજરાતીમાં"),
        "pa-IN": ("ಪಂಜಾಬಿ", "पंजाबी", "పంజాబీ", "பஞ்சாபி", "പഞ്ചാബി", "ਪੰਜਾਬੀ ਵਿੱਚ"),
    }
    stripped = text.strip()
    for code, terms in cross_script_aliases.items():
        if any(term in stripped for term in terms):
            return code
    # Try exact code normalization (e.g. 'kn', 'ta-IN')
    norm = normalize_language_code(stripped, default="__UNKNOWN__")
    if norm not in ("__UNKNOWN__", "auto"):
        return norm
    return default


def get_edge_tts_voice(lang_code: Optional[str]) -> str:
    """Return the primary edge-tts neural voice for a language code."""
    cfg = get_language_config(lang_code, default="en-IN")
    return str(cfg["edge_tts_voice"])


def get_edge_tts_fallback(lang_code: Optional[str]) -> str:
    """Return the fallback edge-tts neural voice for a language code."""
    cfg = get_language_config(lang_code, default="en-IN")
    return str(cfg["edge_tts_fallback"])


def build_pure_script_prompt_rule(lang_code: Optional[str]) -> str:
    """
    Build a strict Gemini system-prompt directive requiring 100% pure target-script
    output with zero inline English words, acronyms, or headings, phonetic transliteration
    of chemical/product names, and word-based number ranges when language != 'en'.
    """
    norm = normalize_language_code(lang_code, default="en-IN")
    if norm == "auto":
        return ""
    cfg = get_language_config(norm, default="en-IN")
    short = str(cfg.get("short_code") or "en")
    if short == "en":
        return ""

    lang_name = str(cfg.get("gemini_name") or cfg.get("english_name") or norm)
    examples = {
        "kn": ('"2 ರಿಂದ 3"', '"2-3"', '"ಮ್ಯಾಂಕೋಜೆಬ್"', '"Mancozeb"', '"ಮಿಲಿ ಪ್ರತಿ ಲೀಟರ್"'),
        "hi": ('"2 से 3"', '"2-3"', '"मैंकोज़ेब"', '"Mancozeb"', '"मिली प्रति लीटर"'),
        "mr": ('"2 से 3"', '"2-3"', '"मॅन्कोझेब"', '"Mancozeb"', '"मिली प्रति लिटर"'),
        "ta": ('"2 முதல் 3 வரை"', '"2-3"', '"மேன்கோசெப்"', '"Mancozeb"', '"மில்லி ஒரு லிட்டருக்கு"'),
        "te": ('"2 నుండి 3"', '"2-3"', '"మాంకోజెబ్"', '"Mancozeb"', '"మిల్లీ లీటర్ కు"'),
        "ml": ('"2 മുതൽ 3 വരെ"', '"2-3"', '"മാങ്കോസെബ്"', '"Mancozeb"', '"മില്ലി ലിറ്ററിന്"'),
        "bn": ('"2 থেকে 3"', '"2-3"', '"ম্যানকোজেব"', '"Mancozeb"', '"মিলি প্রতি লিটার"'),
        "gu": ('"2 થી 3"', '"2-3"', '"મેન્કોઝેબ"', '"Mancozeb"', '"મિલી પ્રતિ લિટર"'),
        "pa": ('"2 ਤੋਂ 3"', '"2-3"', '"ਮੈਨਕੋਜ਼ੇਬ"', '"Mancozeb"', '"ਮਿਲੀ ਪ੍ਰਤੀ ਲੀਟਰ"'),
    }
    ex_range, bad_range, ex_chem, bad_chem, ex_unit = examples.get(
        short,
        ('"2 to 3" in target script', '"2-3"', "target-script phonetic spelling", '"Mancozeb"', "target-script units"),
    )
    return (
        f"PURE TARGET-SCRIPT RULE ({lang_name}): "
        f"Write 100% of the response strictly in the {lang_name} native script. "
        f"Use ZERO inline English words, ZERO Latin letters, ZERO English acronyms "
        f"(transliterate NPK, DAP, MOP, PHI, PPE, APMC, PM-KISAN, ml, g, kg, L, acre, barrel into {lang_name} script), "
        f"and ZERO English headings or parenthetical English translations. "
        f"Transliterate ALL chemical, pesticide, fertilizer, product, and crop names phonetically into {lang_name} script "
        f"(e.g., write {ex_chem} instead of {bad_chem}, and {ex_unit} instead of ml/L). "
        f"Write ALL number ranges using {lang_name} words instead of hyphens or dashes "
        f"(e.g., write {ex_range} instead of {bad_range})."
    )

