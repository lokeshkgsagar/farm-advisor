"""
High-Accuracy Multimodal Photo Scanner Router — Live Gemini Vision Only.
Supports Web UI 4-mode Scanner + WhatsApp Image & Question/Caption analysis.
Never uses canned/mock fallback data; always places the structured text prompt
BEFORE the image in Gemini's contents array and injects live local weather.
"""
import base64
import io
import json
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

import config
import database
import language_config
import location_service
import scheme_service
from services import demand_intelligence

logger = logging.getLogger("scan")

router = APIRouter(prefix="/api/scan", tags=["scanner"])

LANGUAGE_NAMES = {
    cfg["short_code"]: cfg["gemini_name"]
    for cfg in language_config.SUPPORTED_LANGUAGES.values()
}


def _resolve_language_label(language_code: Optional[str]) -> str:
    if not language_code:
        return "English"
    short = language_code.strip().lower().split("-")[0]
    return LANGUAGE_NAMES.get(short, "English")


# ─────────────────────── SCHEMA & RETAKE LOCALIZATION ────────────────────────

LOW_CONFIDENCE_THRESHOLD = 0.55

LOCALIZED_RETAKE_PROMPTS: Dict[str, str] = {
    "en-IN": "The photo is too blurry, dark, or unclear to analyze accurately. Please retake a sharp, well-lit close-up photo in daylight (15–20 cm away from the crop, leaf, label, or soil).",
    "kn-IN": "ಫೋಟೋ ತುಂಬಾ ಮಸುಕಾಗಿದೆ, ಕತ್ತಲಾಗಿದೆ ಅಥವಾ ಸ್ಪಷ್ಟವಾಗಿಲ್ಲ. ದಯವಿಟ್ಟು ಹಗಲು ಬೆಳಕಿನಲ್ಲಿ ಬೆಳೆ, ಎಲೆ, ಲೇಬಲ್ ಅಥವಾ ಮಣ್ಣಿನ ಹತ್ತಿರದ ಸ್ಪಷ್ಟ ಫೋಟೋವನ್ನು ಮತ್ತೆ ತೆಗೆಯಿರಿ.",
    "hi-IN": "फ़ोटो बहुत धुंधली, अंधेरी या अस्पष्ट है। कृपया दिन के उजाले में फसल, पत्ती, लेबल या मिट्टी की पास से साफ़ और स्पष्ट फ़ोटो दोबारा लें।",
    "te-IN": "ఫోటో చాలా అస్పష్టంగా లేదా చీకటిగా ఉంది. దయచేసి పగటి వెలుతురులో పంట, ఆకు, లేబుల్ లేదా మట్టిని దగ్గరగా మరియు స్పష్టంగా మళ్ళీ ఫోటో తీయండి.",
    "ta-IN": "புகைப்படம் மங்கலாகவோ இருட்டாகவோ உள்ளது. தயவுசெய்து பகல் வெளிச்சத்தில் பயிர், இலை, லேபிள் அல்லது மண்ணை அருகிலிருந்து தெளிவாக மீண்டும் படம் எடுக்கவும்.",
    "mr-IN": "फोटो खूप धूसर, अंधारा किंवा अस्पष्ट आहे. कृपया दिवसाच्या उजेडात पीक, पान, लेबल किंवा मातीचा जवळून स्पष्ट फोटो पुन्हा घ्या.",
    "ml-IN": "ഫോട്ടോ വളരെ മങ്ങിയതോ ഇരുണ്ടതോ വ്യക്തമല്ലാത്തതോ ആണ്. ദയവായി പകൽ വെളിച്ചത്തിൽ വിള, ഇല, ലೇബൽ അല്ലെങ്കിൽ മണ്ണിന്റെ അടുത്തുള്ള വ്യക്തമായ ഫോട്ടോ വീണ്ടും എടുക്കുക.",
    "bn-IN": "ছবিটি খুব ঝাপসা, অন্ধকার বা অস্পষ্ট। অনুগ্রহ করে দিনের আলোতে ফসল, পাতা, লেবেল বা মাটির কাছ থেকে স্পষ্ট ছবি আবার তুলুন।",
    "gu-IN": "ફોટો ખૂબ જ ધૂંધળો, અંધારો અથવા અસ્પષ્ટ છે. કૃપા કરીને દિવસના અજવાળામાં પાક, પાન, લેબલ અથવા માટીનો નજીકથી સ્પષ્ટ ફોટો ફરીથી લો.",
    "pa-IN": "ਫ਼ੋਟੋ ਬਹੁਤ ਧੁੰਦਲੀ, ਹਨੇਰੀ ਜਾਂ ਅਸਪਸ਼ਟ ਹੈ। ਕਿਰਪਾ ਕਰਕੇ ਦਿਨ ਦੀ ਰੋਸ਼ਨੀ ਵਿੱਚ ਫ਼ਸਲ, ਪੱਤੇ, ਲੇਬਲ ਜਾਂ ਮਿੱਟੀ ਦੀ ਨੇੜਿਓਂ ਸਾਫ਼ ਫ਼ੋਟੋ ਦੁਬਾਰਾ ਲਓ।",
}


def _get_localized_retake_prompt(language_code: Optional[str]) -> str:
    norm = language_config.normalize_language_code(language_code, default="en-IN")
    if norm == "auto":
        norm = "en-IN"
    return LOCALIZED_RETAKE_PROMPTS.get(norm, LOCALIZED_RETAKE_PROMPTS["en-IN"])


class DosageSchema(BaseModel):
    per_litre: str = ""
    per_knapsack_15L: str = ""
    per_barrel_200L: str = ""
    per_acre: str = ""


class SoilCharacteristicsSchema(BaseModel):
    pH: str = ""
    texture: str = ""
    organic_matter: str = ""
    drainage: str = ""
    water_retention: str = ""
    colour: str = ""


class RankedCropSchema(BaseModel):
    rank: int = 1
    crop: str = ""
    reason: str = ""


class ScanResultSchema(BaseModel):
    confidence_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Visual certainty score from 0.0 (unreadable/off-subject) to 1.0 (crystal clear).",
    )
    is_clear_image: bool = Field(
        ...,
        description="True if photo is sharp, well-lit, and clearly shows a crop, pest/disease, agrochemical label, soil, or Bhoomi RTC; False if blurry, too dark, occluded, or off-subject.",
    )
    retake_reason: Optional[str] = Field(
        default=None,
        description="Explanation in the farmer's selected language of why the photo must be retaken if blurry, too dark, or off-subject; null when clear.",
    )
    identified_subject: str = Field(
        ...,
        description="Crop name, disease/pest name, agrochemical product name, soil type, or RTC document title in the farmer's selected language.",
    )
    summary: str = Field(
        ...,
        description="Concise, farmer-ready diagnosis or overview in the farmer's selected language.",
    )
    dosage_per_acre: Optional[str] = Field(
        default=None,
        description="Recommended dosage or application rate per acre (populated for agrochemical and disease modes, or seed/NPK rate when relevant).",
    )
    dosage_per_barrel: Optional[str] = Field(
        default=None,
        description="Recommended dosage per 200L barrel and/or 15L knapsack sprayer tank (populated for agrochemical and disease modes).",
    )
    safety_and_weather_notes: list[str] = Field(
        default_factory=list,
        description="Safety precautions (PPE, PHI waiting period, toxicity) and local weather-aware advice in the farmer's selected language.",
    )
    action_steps: list[str] = Field(
        default_factory=list,
        description="4-6 clear, step-by-step actionable instructions for the farmer in the selected language.",
    )

    # Mode routing & backward-compatible detail fields
    category: Optional[str] = Field(
        default=None,
        description="One of: crop, disease, agrochemical, soil, rtc, blurry.",
    )
    direct_answer_to_question: Optional[str] = None
    is_bhoomi_rtc: bool = False
    rtc_acres: float = 0.0
    rtc_guntas: float = 0.0
    rtc_survey_number: str = ""
    rtc_owner_name: str = ""
    rtc_ownership_type: str = "sole_owner"

    detected_crop: str = ""
    disease_name: str = ""
    severity: str = ""
    affected_parts: list[str] = Field(default_factory=list)
    symptoms: str = ""
    cause: str = ""
    lifespan: str = ""
    suitable_soil: list[str] = Field(default_factory=list)
    organic_treatments: list[str] = Field(default_factory=list)
    chemical_treatments: list[str] = Field(default_factory=list)
    cultivation_steps: list[str] = Field(default_factory=list)
    recommended_fertilizers: str = ""
    recommended_pesticides: list[str] = Field(default_factory=list)
    spray_frequency: str = ""
    prevention: str = ""
    irrigation_method: str = ""
    harvest_timing: str = ""

    product_name: str = ""
    product_type: str = ""
    manufacturer: str = ""
    active_ingredient: str = ""
    purpose: str = ""
    uses: list[str] = Field(default_factory=list)
    crops_suitable: list[str] = Field(default_factory=list)
    using_method: str = ""
    application_method: str = ""
    suitable_weather: str = ""
    dosage: Optional[DosageSchema] = None
    side_effects: list[str] = Field(default_factory=list)
    mfr_date_check: str = ""

    soil_type: str = ""
    characteristics: Optional[SoilCharacteristicsSchema] = None
    deficiencies: list[str] = Field(default_factory=list)
    amendments_recommended: list[str] = Field(default_factory=list)
    ranked_suitable_crops: list[RankedCropSchema] = Field(default_factory=list)
    not_recommended: list[str] = Field(default_factory=list)


# ─────────────────────── GEMINI PROMPT BUILDER ───────────────────────────────


def _build_vision_prompt(
    mode_hint: str,
    question: Optional[str],
    language_label: str,
    weather_summary: str,
    mandi_summary: str,
    language_code: str = "en-IN",
) -> str:
    pure_script_rule = language_config.build_pure_script_prompt_rule(language_code)
    pure_script_line = f"\n{pure_script_rule}" if pure_script_rule else ""
    dosage_example_hint = (
        f"Write every dosage value and unit strictly in {language_label} words without English units (ml/L) or hyphenated ranges."
        if pure_script_rule
        else 'Specify exact dosage per acre AND per 200L barrel / 15L knapsack tank (e.g., "500 ml per 200L barrel (37.5 ml per 15L knapsack tank)").'
    )
    question_block = (
        f'User Question / Image Caption: "{question.strip()}"\n'
        f"You MUST directly and specifically answer this question in `direct_answer_to_question` and reflect it in `summary`."
        if question and question.strip()
        else "User Question / Image Caption: None provided. Provide full proactive agronomic advisory."
    )

    mode_guidance = (
        f"Requested Scanner Mode Hint: {mode_hint}. "
        f"(First visually verify what is actually in the photo! If the photo is clearly a pesticide/fertilizer bottle/bag, set `category` to `agrochemical` even if the hint was `auto` or `disease`; if it is blurry, too dark, or off-subject, set `is_clear_image` to `false`, `confidence_score` below 0.55, and `category` to `blurry`.)"
    )

    return f"""You are an expert Indian agricultural scientist, horticulturist, plant pathologist, soil agronomist, and agrochemical label specialist covering Pan-Indian crops (Fruits: Mango, Banana, Pomegranate, Grapes, Papaya, Mosambi, Apple; Vegetables: Tomato, Onion, Potato, Chilli, Brinjal, Okra, Cabbage, Cauliflower; Sugarcane & Cash Crops: Sugarcane, Cotton, Turmeric, Ginger; Grains/Pulses/Millets: Paddy, Wheat, Maize, Ragi, Jowar, Tur/Arhar, Chana; Oilseeds & Plantation: Groundnut, Soybean, Mustard, Coconut, Arecanut, Coffee, Black Pepper).

{mode_guidance}
{question_block}
Response Language: {language_label} — ALL descriptive text values (`retake_reason`, `identified_subject`, `summary`, `dosage_per_acre`, `dosage_per_barrel`, `safety_and_weather_notes`, `action_steps`, `direct_answer_to_question`, treatment steps, dosage methods, and cautions) MUST be written STRICTLY in {language_label} (using its native script).{pure_script_line}

=== REAL-TIME LOCAL WEATHER & LOCATION CONTEXT ===
{weather_summary}

=== CACHED APMC MANDI CONTEXT ===
{mandi_summary}

=== STEP 1: IMAGE QUALITY & CONFIDENCE GATE (MANDATORY) ===
Before diagnosing or reading any label, inspect image sharpness, lighting, framing, and agricultural relevance:
- Assign `confidence_score` honestly from `0.0` to `1.0` and `is_clear_image` (`true` or `false`).
- If the photo is blurry, motion-blurred, out-of-focus, too dark/underexposed, washed out by glare, too distant to read label text or inspect lesions, or off-subject (not a crop, pest/disease, agrochemical bottle/bag, soil sample, or Bhoomi RTC land record):
  1. Set `"is_clear_image": false`, `"confidence_score"` < `0.55` (typically `0.10`–`0.45`), and `"category": "blurry"`.
  2. Write a polite, specific `"retake_reason"` in {language_label} explaining why the photo could not be read and how to retake it (daylight, steady hand, 15 to 20 cm distance in {language_label}).
  3. NEVER guess or fabricate a product name, active ingredient, dosage, or disease on an unclear photo. Set `"dosage_per_acre": null`, `"dosage_per_barrel": null`, `"action_steps": []`.

=== STEP 2: STRUCTURED AGRONOMIC REPORT (WHEN `is_clear_image` IS `true` AND `confidence_score >= 0.55`) ===
Do NOT return thin 1-line summaries. Populate BOTH the core structured fields AND the relevant mode-specific fields in {language_label}:
- `identified_subject`: Exact crop/variety, common and scientific disease/pest name, exact label product name, or soil type in {language_label}.
- `summary`: Thorough, concise diagnosis or overview in {language_label}.
- `action_steps`: 4 to 6 clear, practical, step-by-step farmer-ready actions (land prep/sowing/spacing OR integrated organic and chemical treatment protocol OR label uses/mixing OR soil amendments).
- `dosage_per_acre` & `dosage_per_barrel`: REQUIRED for `agrochemical` and `disease` modes (and foliar/fertilizer crop or soil recommendations when applicable). {dosage_example_hint} Also populate `dosage` (`per_litre`, `per_knapsack_15L`, `per_barrel_200L`, `per_acre`) and `using_method` (mixing order, jar test, nozzle, spray timing).
- `safety_and_weather_notes`: 3 to 5 specific bullet points covering Pre-Harvest Interval waiting period in days, protective gear (gloves, mask, goggles, full sleeves), toxicity warnings (bees/fish/livestock), compatibility warnings, and local weather precautions referencing the weather context above (rainfastness, wind, humidity, temperature).

=== MODE-SPECIFIC CLASSIFICATION RULES ===
1. `category = "disease"`: Diseased leaf, fruit, stem, cane, rhizome, or pest-damaged plant. Populate `detected_crop`, `disease_name`, `severity`, `affected_parts`, `symptoms`, `cause` (linked to local weather), `organic_treatments`, `chemical_treatments`, `dosage_per_acre`, `dosage_per_barrel`, `spray_frequency`, `prevention`, `safety_and_weather_notes`, and `action_steps`.
2. `category = "agrochemical"`: Pesticide bottle, fungicide pack, herbicide container, fertilizer bag, or micronutrient label. Read the EXACT `product_name`, `manufacturer`, `active_ingredient`, `product_type`, `uses`, `crops_suitable`, `dosage_per_acre`, `dosage_per_barrel`, `using_method`, `application_method`, `suitable_weather`, `side_effects`, `mfr_date_check`, `safety_and_weather_notes`, and `action_steps`.
3. `category = "crop"`: Healthy crop, fruit orchard, vegetable, sugarcane, pulse, millet, oilseed, or plantation plant. Populate `detected_crop`, `lifespan`, `suitable_soil`, `cultivation_steps`, `recommended_fertilizers`, `irrigation_method`, `harvest_timing`, `dosage_per_acre` (seed/fertilizer rate if relevant), `safety_and_weather_notes`, and `action_steps`.
4. `category = "soil"`: Soil sample / field soil photo. Populate `soil_type`, `characteristics` (`pH`, `texture`, `organic_matter`, `drainage`, `water_retention`, `colour`), `deficiencies`, `amendments_recommended`, `ranked_suitable_crops` (top 4 to 5 crops considering local weather), `not_recommended`, `dosage_per_acre` (compost/gypsum/lime rate per acre), `safety_and_weather_notes`, and `action_steps`.
5. `category = "rtc"`: Karnataka Bhoomi RTC / Pahani document photo. Set `"is_bhoomi_rtc": true`, extract numeric `rtc_acres` (float), `rtc_guntas` (float, 0 to 39.99), `rtc_survey_number`, `rtc_owner_name`, and `rtc_ownership_type` (`"joint_family"` if multiple joint pattadars, else `"sole_owner"`), and summarize in `summary` in {language_label}.

Return ONLY valid JSON matching the configured Pydantic `response_schema`."""


def _clamp_confidence(value: Any, default: float = 0.0) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if num != num:  # NaN check
        return default
    return round(max(0.0, min(1.0, num)), 4)


def _clean_str_list(val: Any) -> list[str]:
    if not isinstance(val, list):
        return []
    return [str(item).strip() for item in val if item is not None and str(item).strip()]


def _normalize_schema_input(raw: dict, language: str = "en-IN") -> dict:
    """Coerce nullable or missing fields so ScanResultSchema validation never fails on edge-case payloads."""
    data = dict(raw) if isinstance(raw, dict) else {}

    explicit_blurry = bool(data.get("is_blurry_or_unreadable")) or str(data.get("category") or "").strip().lower() == "blurry"
    if "is_clear_image" in data and data["is_clear_image"] is not None:
        is_clear = bool(data["is_clear_image"]) and not explicit_blurry
    else:
        is_clear = not explicit_blurry

    default_conf = 0.0 if not is_clear else 0.85
    confidence = _clamp_confidence(data.get("confidence_score"), default=default_conf)
    if not is_clear and confidence >= LOW_CONFIDENCE_THRESHOLD:
        confidence = min(confidence, 0.45) if "confidence_score" in data else 0.0

    data["confidence_score"] = confidence
    data["is_clear_image"] = is_clear
    if data.get("retake_reason") is None and data.get("retake_photo_message"):
        data["retake_reason"] = str(data.get("retake_photo_message"))

    data["identified_subject"] = str(
        data.get("identified_subject")
        or data.get("title")
        or data.get("product_name")
        or data.get("disease_name")
        or data.get("detected_crop")
        or data.get("soil_type")
        or ("Unclear Photo" if not is_clear else "Agricultural Analysis")
    ).strip()
    data["summary"] = str(data.get("summary") or (data.get("retake_reason") or "" if not is_clear else "")).strip()

    for opt_str_key in ("retake_reason", "dosage_per_acre", "dosage_per_barrel", "direct_answer_to_question", "category"):
        if opt_str_key in data and data[opt_str_key] is not None:
            text_val = str(data[opt_str_key]).strip()
            data[opt_str_key] = text_val or None

    for list_key in (
        "safety_and_weather_notes",
        "action_steps",
        "affected_parts",
        "suitable_soil",
        "organic_treatments",
        "chemical_treatments",
        "cultivation_steps",
        "recommended_pesticides",
        "uses",
        "crops_suitable",
        "side_effects",
        "deficiencies",
        "amendments_recommended",
        "not_recommended",
    ):
        if list_key in data:
            data[list_key] = _clean_str_list(data.get(list_key))

    for str_key in (
        "rtc_survey_number",
        "rtc_owner_name",
        "rtc_ownership_type",
        "detected_crop",
        "disease_name",
        "severity",
        "symptoms",
        "cause",
        "lifespan",
        "recommended_fertilizers",
        "spray_frequency",
        "prevention",
        "irrigation_method",
        "harvest_timing",
        "product_name",
        "product_type",
        "manufacturer",
        "active_ingredient",
        "purpose",
        "using_method",
        "application_method",
        "suitable_weather",
        "mfr_date_check",
        "soil_type",
    ):
        if str_key in data and data[str_key] is None:
            data[str_key] = ""

    if "rtc_ownership_type" in data and not data["rtc_ownership_type"]:
        data["rtc_ownership_type"] = "sole_owner"

    for bool_key in ("is_bhoomi_rtc",):
        if bool_key in data and data[bool_key] is None:
            data[bool_key] = False

    for float_key in ("rtc_acres", "rtc_guntas"):
        if float_key in data:
            try:
                data[float_key] = max(0.0, float(data[float_key] or 0.0))
            except (TypeError, ValueError):
                data[float_key] = 0.0

    if not data.get("safety_and_weather_notes") and isinstance(data.get("safety_cautions"), list):
        data["safety_and_weather_notes"] = _clean_str_list(data.get("safety_cautions"))
    if not data.get("action_steps") and isinstance(data.get("uses_or_symptoms"), list):
        data["action_steps"] = _clean_str_list(data.get("uses_or_symptoms"))

    if not data.get("dosage_per_acre") and isinstance(data.get("dosage"), dict):
        per_acre = str(data["dosage"].get("per_acre") or "").strip()
        if per_acre:
            data["dosage_per_acre"] = per_acre
    if not data.get("dosage_per_barrel") and isinstance(data.get("dosage"), dict):
        per_barrel = str(data["dosage"].get("per_barrel_200L") or data["dosage"].get("per_knapsack_15L") or "").strip()
        if per_barrel:
            data["dosage_per_barrel"] = per_barrel

    if isinstance(data.get("dosage"), dict):
        data["dosage"] = {
            k: str(data["dosage"].get(k) or "")
            for k in ("per_litre", "per_knapsack_15L", "per_barrel_200L", "per_acre")
        }
    if isinstance(data.get("characteristics"), dict):
        data["characteristics"] = {
            k: str(data["characteristics"].get(k) or "")
            for k in ("pH", "texture", "organic_matter", "drainage", "water_retention", "colour")
        }
    if isinstance(data.get("ranked_suitable_crops"), list):
        cleaned_ranked = []
        for idx, item in enumerate(data["ranked_suitable_crops"]):
            if isinstance(item, dict):
                try:
                    rank_val = int(item.get("rank") or (idx + 1))
                except (TypeError, ValueError):
                    rank_val = idx + 1
                cleaned_ranked.append({
                    "rank": rank_val,
                    "crop": str(item.get("crop") or ""),
                    "reason": str(item.get("reason") or ""),
                })
        data["ranked_suitable_crops"] = cleaned_ranked

    return data


def _safe_parse_scan_json(raw_text: str, language: str = "en-IN") -> dict:
    """Strip markdown fences, parse JSON, and validate against ScanResultSchema."""
    text = (raw_text or "").strip()
    if text.startswith("```"):
        parts = text.split("```")
        if len(parts) >= 2:
            text = parts[1].strip()
            if text.startswith("json"):
                text = text[4:].strip()
    try:
        parsed_raw = json.loads(text)
        if not isinstance(parsed_raw, dict):
            raise ValueError("Scan JSON root is not an object")
        normalized = _normalize_schema_input(parsed_raw, language=language)
        validated = ScanResultSchema.model_validate(normalized)
        result = validated.model_dump()
        # Preserve extra legacy keys (e.g. weather_note, dosage_and_method, uses_or_symptoms, safety_cautions)
        for extra_key in ("weather_note", "dosage_and_method", "uses_or_symptoms", "safety_cautions", "type", "title", "image_classification", "detected_mode", "is_blurry_or_unreadable", "retake_photo_message"):
            if extra_key in parsed_raw and parsed_raw[extra_key] is not None:
                result[extra_key] = parsed_raw[extra_key]
        return result
    except Exception as exc:
        logger.warning("[Gemini Vision] Structured JSON parse/validation failed (%s); requesting retake", exc)
        retake_msg = _get_localized_retake_prompt(language)
        fallback = ScanResultSchema(
            confidence_score=0.0,
            is_clear_image=False,
            retake_reason=retake_msg,
            identified_subject="Unclear / Partial Scan",
            summary=retake_msg,
            dosage_per_acre=None,
            dosage_per_barrel=None,
            safety_and_weather_notes=[],
            action_steps=[],
            category="blurry",
        ).model_dump()
        fallback["is_blurry_or_unreadable"] = True
        fallback["retake_photo_message"] = retake_msg
        return fallback


def _enrich_scan_dict(parsed: dict, language: str = "en-IN", mode_hint: str = "auto") -> dict:
    """Map ScanResultSchema fields onto backward-compatible UI & WhatsApp response keys."""
    confidence_score = _clamp_confidence(
        parsed.get("confidence_score"),
        default=0.0 if parsed.get("is_blurry_or_unreadable") else 0.85,
    )
    if "is_clear_image" in parsed and parsed.get("is_clear_image") is not None:
        is_clear_image = bool(parsed.get("is_clear_image"))
    else:
        is_clear_image = not bool(parsed.get("is_blurry_or_unreadable"))

    raw_cat = (parsed.get("category") or "").strip().lower()
    if parsed.get("is_bhoomi_rtc") or parsed.get("image_classification") == "bhoomi_rtc":
        cat = "rtc"
    elif raw_cat in ("disease", "agrochemical", "crop", "soil", "rtc", "blurry"):
        cat = raw_cat
    elif mode_hint in ("disease", "agrochemical", "crop", "soil", "rtc"):
        cat = mode_hint
    else:
        cat = "crop"

    needs_retake = (
        (not is_clear_image)
        or (confidence_score < LOW_CONFIDENCE_THRESHOLD)
        or bool(parsed.get("is_blurry_or_unreadable"))
        or (cat == "blurry")
    )

    enriched = dict(parsed)
    enriched["confidence_score"] = confidence_score
    enriched["is_clear_image"] = is_clear_image

    if needs_retake:
        raw_retake = (
            parsed.get("retake_reason")
            or parsed.get("retake_photo_message")
            or ""
        ).strip()
        retake_msg = raw_retake or _get_localized_retake_prompt(language)
        subject = (parsed.get("identified_subject") or parsed.get("title") or "Unclear Photo").strip()
        safety_notes = _clean_str_list(parsed.get("safety_and_weather_notes")) or _clean_str_list(parsed.get("safety_cautions"))

        enriched["category"] = "blurry" if mode_hint == "auto" else cat
        enriched["detected_mode"] = "blurry"
        enriched["is_blurry_or_unreadable"] = True
        enriched["needs_retake"] = True
        enriched["retake_reason"] = retake_msg
        enriched["retake_photo_message"] = retake_msg
        enriched["identified_subject"] = subject
        enriched["title"] = subject
        enriched["summary"] = retake_msg
        enriched["dosage_per_acre"] = None
        enriched["dosage_per_barrel"] = None
        enriched["dosage"] = None
        enriched["dosage_and_method"] = ""
        enriched["action_steps"] = []
        enriched["uses_or_symptoms"] = []
        enriched["safety_and_weather_notes"] = safety_notes
        enriched["safety_cautions"] = safety_notes
        enriched["weather_note"] = ""
        enriched["direct_answer_to_question"] = (parsed.get("direct_answer_to_question") or "").strip()
        enriched["is_bhoomi_rtc"] = False
        enriched["formatted_whatsapp_reply"] = retake_msg
        return enriched

    identified_subject = (
        parsed.get("identified_subject")
        or parsed.get("title")
        or parsed.get("product_name")
        or parsed.get("disease_name")
        or parsed.get("detected_crop")
        or parsed.get("soil_type")
        or ("Bhoomi RTC (Pahani)" if cat == "rtc" else "Analysis Result")
    ).strip()
    summary = (parsed.get("summary") or "").strip()
    action_steps = _clean_str_list(parsed.get("action_steps")) or _clean_str_list(parsed.get("uses_or_symptoms"))
    safety_notes = _clean_str_list(parsed.get("safety_and_weather_notes")) or _clean_str_list(parsed.get("safety_cautions"))
    safety_cautions = _clean_str_list(parsed.get("safety_cautions")) or safety_notes

    dosage_per_acre = (parsed.get("dosage_per_acre") or "").strip() or None
    dosage_per_barrel = (parsed.get("dosage_per_barrel") or "").strip() or None
    existing_dosage = parsed.get("dosage") if isinstance(parsed.get("dosage"), dict) else {}
    per_litre_str = str(existing_dosage.get("per_litre") or "").strip()
    per_knapsack_str = str(existing_dosage.get("per_knapsack_15L") or "").strip()
    per_barrel_str = dosage_per_barrel or str(existing_dosage.get("per_barrel_200L") or "").strip()
    per_acre_str = dosage_per_acre or str(existing_dosage.get("per_acre") or "").strip()

    if per_acre_str or per_barrel_str or per_knapsack_str or per_litre_str:
        enriched["dosage"] = {
            "per_litre": per_litre_str,
            "per_knapsack_15L": per_knapsack_str,
            "per_barrel_200L": per_barrel_str,
            "per_acre": per_acre_str,
        }
        if not dosage_per_acre and per_acre_str:
            dosage_per_acre = per_acre_str
        if not dosage_per_barrel and (per_barrel_str or per_knapsack_str):
            dosage_per_barrel = per_barrel_str or per_knapsack_str

    using_method = (parsed.get("using_method") or "").strip()
    dosage_and_method = (parsed.get("dosage_and_method") or "").strip()
    if not dosage_and_method:
        dosage_parts = [p for p in (per_acre_str, per_barrel_str, using_method) if p]
        dosage_and_method = " | ".join(dosage_parts)

    weather_note = (parsed.get("weather_note") or parsed.get("suitable_weather") or "").strip()
    direct_ans = (parsed.get("direct_answer_to_question") or "").strip()

    enriched["category"] = cat
    enriched["detected_mode"] = cat
    enriched["identified_subject"] = identified_subject
    enriched["title"] = identified_subject
    enriched["summary"] = summary
    enriched["action_steps"] = action_steps
    enriched["uses_or_symptoms"] = action_steps
    enriched["dosage_per_acre"] = dosage_per_acre
    enriched["dosage_per_barrel"] = dosage_per_barrel
    enriched["dosage_and_method"] = dosage_and_method
    enriched["safety_and_weather_notes"] = safety_notes
    enriched["safety_cautions"] = safety_cautions
    enriched["weather_note"] = weather_note
    enriched["is_blurry_or_unreadable"] = False
    enriched["needs_retake"] = False
    enriched["retake_reason"] = None
    enriched["retake_photo_message"] = ""
    enriched["direct_answer_to_question"] = direct_ans
    enriched["is_bhoomi_rtc"] = cat == "rtc"

    if not enriched.get("type") and enriched.get("product_type"):
        enriched["type"] = enriched["product_type"]

    if cat == "rtc":
        try:
            acres_val = max(0.0, float(parsed.get("rtc_acres") or 0.0))
        except (TypeError, ValueError):
            acres_val = 0.0
        try:
            guntas_val = max(0.0, float(parsed.get("rtc_guntas") or 0.0))
        except (TypeError, ValueError):
            guntas_val = 0.0
        ownership_val = (parsed.get("rtc_ownership_type") or "sole_owner").strip().lower()
        if ownership_val not in ("sole_owner", "joint_family"):
            ownership_val = "sole_owner"
        enriched["rtc_acres"] = acres_val
        enriched["rtc_guntas"] = guntas_val
        enriched["rtc_ownership_type"] = ownership_val
        enriched["rtc_survey_number"] = parsed.get("rtc_survey_number") or ""
        enriched["rtc_owner_name"] = parsed.get("rtc_owner_name") or ""
    elif cat == "agrochemical":
        if not enriched.get("product_name"):
            enriched["product_name"] = identified_subject
        if not enriched.get("purpose"):
            enriched["purpose"] = summary
        if not enriched.get("uses"):
            enriched["uses"] = action_steps
        if not enriched.get("using_method"):
            enriched["using_method"] = dosage_and_method
        if not enriched.get("suitable_weather") and weather_note:
            enriched["suitable_weather"] = weather_note
    elif cat == "disease":
        if not enriched.get("disease_name"):
            enriched["disease_name"] = identified_subject
        if not enriched.get("symptoms"):
            enriched["symptoms"] = summary
        if not enriched.get("cause") and weather_note:
            enriched["cause"] = weather_note
        if not enriched.get("organic_treatments") and not enriched.get("chemical_treatments"):
            enriched["organic_treatments"] = action_steps
        if not enriched.get("spray_frequency"):
            enriched["spray_frequency"] = dosage_and_method
        if not enriched.get("suitable_weather") and weather_note:
            enriched["suitable_weather"] = weather_note
    elif cat == "soil":
        if not enriched.get("soil_type"):
            enriched["soil_type"] = identified_subject
        if not enriched.get("current_weather_context"):
            enriched["current_weather_context"] = weather_note or summary
        if not enriched.get("amendments_recommended"):
            enriched["amendments_recommended"] = action_steps
        if not enriched.get("using_method"):
            enriched["using_method"] = dosage_and_method
    else:
        if not enriched.get("detected_crop"):
            enriched["detected_crop"] = identified_subject
        if not enriched.get("cultivation_steps"):
            enriched["cultivation_steps"] = action_steps
        if not enriched.get("using_method"):
            enriched["using_method"] = dosage_and_method
        if not enriched.get("suitable_weather") and weather_note:
            enriched["suitable_weather"] = weather_note

    wa_lines = []
    if direct_ans:
        wa_lines.append(f"💬 {direct_ans}\n")
    wa_lines.append(f"*{identified_subject}*")
    if summary:
        wa_lines.append(summary)
    if action_steps:
        wa_lines.append("\n• " + "\n• ".join(str(x) for x in action_steps[:6]))
    if dosage_and_method:
        wa_lines.append(f"\n💧 {dosage_and_method}")
    if weather_note:
        wa_lines.append(f"\n🌦️ {weather_note}")
    if safety_cautions:
        wa_lines.append("\n⚠️ " + "; ".join(str(x) for x in safety_cautions[:5]))
    enriched["formatted_whatsapp_reply"] = "\n".join(wa_lines)
    return enriched


def _detect_mime(image_bytes: bytes) -> str:
    if image_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


def _compress_image_for_gemini(image_bytes: bytes, max_dim: int = 768, quality: int = 75) -> Tuple[bytes, str]:
    """
    Resize image to a maximum dimension of 768x768 and convert to JPEG (quality=75)
    using Pillow so Gemini Vision upload and inference are fast and reliable.
    """
    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(image_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
                background = Image.new("RGB", img.size, (255, 255, 255))
                rgba_img = img.convert("RGBA")
                background.paste(rgba_img, mask=rgba_img.split()[3])
                img = background
            elif img.mode != "RGB":
                img = img.convert("RGB")

            resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC)
            img.thumbnail((max_dim, max_dim), resample)

            out_buf = io.BytesIO()
            img.save(out_buf, format="JPEG", quality=quality, optimize=True)
            compressed = out_buf.getvalue()
            logger.info(
                "[Image Compress] Resized/compressed %d bytes -> %d bytes (max=%dx%d, JPEG q=%d)",
                len(image_bytes), len(compressed), max_dim, max_dim, quality,
            )
            return compressed, "image/jpeg"
    except Exception as exc:
        logger.warning("[Image Compress] Pillow compression failed (%s); sending original bytes", exc)
        return image_bytes, _detect_mime(image_bytes)


def _call_gemini_vision(
    image_bytes: bytes,
    mode: str,
    question: Optional[str] = None,
    language: str = "en-IN",
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    location_name: Optional[str] = None,
    user_id: Optional[str] = None,
) -> dict:
    """
    Call Gemini Vision (gemini-3.8-flash -> gemini-3.6-flash -> gemini-3.5-flash-lite)
    with the structured text prompt BEFORE the image in `contents`.
    Logs exact exceptions and raises on failure (no mock/canned fallback).
    """
    import google.genai as genai
    from google.genai import errors as gerrors
    from google.genai import types as gtypes

    if not config.has_gemini():
        err_msg = "GEMINI_API_KEY is missing; cannot analyze image."
        logger.error("[Gemini Vision] %s", err_msg)
        print(f"[Gemini Vision ERROR] {err_msg}", flush=True)
        raise RuntimeError(err_msg)

    resolved = location_service.resolve_coordinates(
        lat=lat, lon=lon, location_name=location_name, user_id=user_id
    )
    if resolved["latitude"] is not None and resolved["longitude"] is not None:
        weather_info = location_service.fetch_live_weather_sync(
            resolved["latitude"], resolved["longitude"], resolved["location_name"]
        )
        weather_summary = weather_info["summary_text"]
    else:
        weather_summary = f"Location: {resolved['location_name']}. No GPS coordinates provided for this scan."

    mandi_summary = location_service.get_cached_mandi_prices_context(limit_commodities=6, limit_mandis=6)
    language_label = _resolve_language_label(language)
    pure_script_rule = language_config.build_pure_script_prompt_rule(language)
    pure_script_suffix = f" {pure_script_rule}" if pure_script_rule else ""

    prompt = _build_vision_prompt(
        mode_hint=mode,
        question=question,
        language_label=language_label,
        weather_summary=weather_summary,
        mandi_summary=mandi_summary,
        language_code=language,
    )

    compressed_bytes, mime = _compress_image_for_gemini(image_bytes, max_dim=768, quality=75)
    client = genai.Client(
        api_key=config.GEMINI_API_KEY,
        http_options=gtypes.HttpOptions(
            timeout=40000,
            retry_options=gtypes.HttpRetryOptions(attempts=1),
        ),
    )

    # CRITICAL: Structured text prompt MUST appear BEFORE the image in `contents`
    contents = [
        prompt,
        gtypes.Part.from_bytes(data=compressed_bytes, mime_type=mime),
    ]

    candidate_models = ["gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"]
    last_error: Optional[Exception] = None

    for model_name in candidate_models:
        try:
            t0 = time.perf_counter()
            logger.info(
                "[Gemini Vision] Calling %s (mode=%s, lang=%s, compressed_bytes=%d)...",
                model_name, mode, language, len(compressed_bytes),
            )
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=gtypes.GenerateContentConfig(
                    system_instruction=(
                        f"You are Farm Advisor Multimodal Vision AI. Always reply strictly in {language_label} "
                        f"(using its native script).{pure_script_suffix} If the photo is blurry, too dark, or off-subject, set "
                        f"is_clear_image=false, confidence_score < {LOW_CONFIDENCE_THRESHOLD}, and explain why "
                        f"in retake_reason without guessing. Otherwise provide thorough, practical, farmer-ready "
                        f"agronomic guidance with exact dosages per acre, per 15L knapsack, and per 200L barrel, "
                        f"step-by-step action_steps, and safety_and_weather_notes. "
                        f"Local Context: {weather_summary}"
                    ),
                    response_mime_type="application/json",
                    response_schema=ScanResultSchema,
                    max_output_tokens=4500,
                    thinking_config=gtypes.ThinkingConfig(thinking_level="LOW"),
                ),
            )
            raw_text = response.text or ""
            if not raw_text.strip() and isinstance(getattr(response, "parsed", None), BaseModel):
                raw_text = response.parsed.model_dump_json()
            parsed = _safe_parse_scan_json(raw_text, language=language)
            enriched = _enrich_scan_dict(parsed, language=language, mode_hint=mode)
            logger.info("[Gemini Vision] %s succeeded in %.2fs", model_name, time.perf_counter() - t0)
            enriched["_model_used"] = model_name
            enriched["_weather_context"] = weather_summary
            return enriched
        except gerrors.ServerError as exc:
            last_error = exc
            logger.error("[Gemini Vision] ServerError (503/504) on %s: %s", model_name, exc, exc_info=True)
            print(f"[Gemini Vision SERVER ERROR] Model {model_name} failed: {exc}", flush=True)
            continue
        except Exception as exc:
            last_error = exc
            logger.error("[Gemini Vision] Model %s failed: %s: %s", model_name, type(exc).__name__, exc, exc_info=True)
            print(f"[Gemini Vision ERROR] Model {model_name} failed: {type(exc).__name__}: {exc}", flush=True)
            continue

    raise RuntimeError(f"All Gemini Vision models failed ({candidate_models}): {last_error}")


# ─────────────────────────── ENDPOINTS ───────────────────────────────────────

class ScanModeInfo(BaseModel):
    id: str
    label: str
    icon: str
    description: str


SCAN_MODES = [
    ScanModeInfo(
        id="crop",
        label="Crop Info",
        icon="Sprout",
        description="Identify crop: lifespan, soil, cultivation steps, yield",
    ),
    ScanModeInfo(
        id="disease",
        label="Crop Disease",
        icon="Bug",
        description="Diagnose disease/pest: cause, organic & chemical treatments",
    ),
    ScanModeInfo(
        id="agrochemical",
        label="Fertilizer / Pesticide",
        icon="FlaskConical",
        description="Scan bottle/bag: dosage per acre, per barrel, spraying guide",
    ),
    ScanModeInfo(
        id="soil",
        label="Soil Analysis",
        icon="Mountain",
        description="Identify soil type and get ranked crop recommendations",
    ),
]


MODE_NAMES = {
    "auto": "Smart Auto Analysis",
    "crop": "Crop Info",
    "disease": "Crop Disease",
    "agrochemical": "Fertilizer / Pesticide",
    "soil": "Soil Analysis",
    "rtc": "Bhoomi RTC (Pahani)",
    "blurry": "Unclear / Blurry Photo",
}

MODE_NORMALIZATION = {
    "auto": "auto",
    "1": "crop",
    "crop": "crop",
    "crop info": "crop",
    "2": "disease",
    "disease": "disease",
    "crop disease": "disease",
    "3": "agrochemical",
    "agrochemical": "agrochemical",
    "fertilizer": "agrochemical",
    "pesticide": "agrochemical",
    "fertilizer / pesticide": "agrochemical",
    "4": "soil",
    "soil": "soil",
    "soil analysis": "soil",
    "5": "rtc",
    "rtc": "rtc",
    "pahani": "rtc",
    "bhoomi_rtc": "rtc",
}


def process_scan_bytes(
    image_bytes: bytes,
    mode: str = "auto",
    filename: str = "scan.jpg",
    question: Optional[str] = None,
    language: str = "en-IN",
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    location_name: Optional[str] = None,
    user_id: Optional[str] = None,
) -> dict:
    """Process image scan live via Gemini Vision (no mock/canned fallback)."""
    if not image_bytes:
        raise ValueError("Uploaded image bytes are empty.")

    raw_mode_str = str(mode or "auto").strip().lower()
    norm_mode = MODE_NORMALIZATION.get(raw_mode_str, "auto")
    file_size_kb = round(len(image_bytes) / 1024, 1)

    result = _call_gemini_vision(
        image_bytes=image_bytes,
        mode=norm_mode,
        question=question,
        language=language,
        lat=lat,
        lon=lon,
        location_name=location_name,
        user_id=user_id,
    )

    detected_mode = result.get("detected_mode") or norm_mode
    if detected_mode == "auto":
        cls_map = {
            "diseased_leaf_or_pest": "disease",
            "agrochemical_label": "agrochemical",
            "soil": "soil",
            "crop": "crop",
            "bhoomi_rtc": "rtc",
            "unclear_or_blurry": "blurry",
        }
        detected_mode = cls_map.get(result.get("image_classification", ""), "crop")

    effective_mode = detected_mode if (norm_mode == "auto" or detected_mode in ("crop", "disease", "agrochemical", "soil", "rtc")) else norm_mode
    low_conf = (
        result.get("confidence_score") is not None
        and _clamp_confidence(result.get("confidence_score"), default=1.0) < LOW_CONFIDENCE_THRESHOLD
    )
    if result.get("is_clear_image") is False or low_conf or result.get("is_blurry_or_unreadable"):
        result["is_blurry_or_unreadable"] = True
        result["needs_retake"] = True
        retake_msg = (
            (result.get("retake_reason") or result.get("retake_photo_message") or "").strip()
            or _get_localized_retake_prompt(language)
        )
        result["retake_reason"] = retake_msg
        result["retake_photo_message"] = retake_msg
        result["detected_mode"] = "blurry"
        effective_mode = "blurry" if norm_mode == "auto" else norm_mode

    if "mode_name" not in result:
        result["mode_name"] = MODE_NAMES.get(effective_mode, "Smart Analysis")

    # Bhoomi RTC (Pahani) Auto-Fill: update farmer land profile & check off "Digitally Signed RTC"
    if (effective_mode == "rtc" or result.get("is_bhoomi_rtc")) and not result.get("is_blurry_or_unreadable"):
        effective_farmer_id = (user_id or "default_farmer").strip()
        phone_val = effective_farmer_id if effective_farmer_id.isdigit() else None
        db = database.SessionLocal()
        try:
            rtc_sync = scheme_service.apply_rtc_scan_to_profile(
                db=db,
                farmer_id=effective_farmer_id,
                rtc_acres=float(result.get("rtc_acres") or 0.0),
                rtc_guntas=float(result.get("rtc_guntas") or 0.0),
                rtc_ownership_type=result.get("rtc_ownership_type") or "sole_owner",
                phone_number=phone_val,
            )
            result["profile_updated"] = rtc_sync["profile"]
            result["rtc_checklist_marked"] = rtc_sync["rtc_checklist_marked"]
            result["schemes_marked_count"] = rtc_sync["schemes_marked_count"]
        except Exception as exc:
            logger.error("[RTC Scan Auto-Fill] Failed updating profile for %s: %s", effective_farmer_id, exc, exc_info=True)
        finally:
            db.close()

    model_used = result.pop("_model_used", "gemini-3.8-flash")
    weather_ctx = result.pop("_weather_context", None)

    matched_cards: List[Dict[str, Any]] = []
    if not result.get("is_blurry_or_unreadable"):
        try:
            from routers import voice as voice_router
            lookup_text = " ".join(
                str(part).strip()
                for part in (
                    question,
                    result.get("identified_subject"),
                    result.get("product_name"),
                    result.get("disease_name"),
                )
                if part and str(part).strip()
            )
            if lookup_text:
                detected = voice_router._detect_success_rate_query(
                    lookup_text,
                    location_name=location_name,
                )
                if detected and detected.get("cards"):
                    matched_cards = detected["cards"]
        except Exception as exc:
            logger.warning("[Scan Recommendations] Failed matching shop/provider cards: %s", exc)

    return {
        "mode": effective_mode,
        "requested_mode": norm_mode,
        "status": "live",
        "api": f"Live Gemini Vision ({model_used})",
        "language": language,
        "weather_context": weather_ctx,
        "filename": filename,
        "file_size_kb": file_size_kb,
        "result": result,
        "analysis": result,
        "success_rate_cards": matched_cards,
    }


@router.get("/modes")
def get_scan_modes():
    return [m.model_dump() for m in SCAN_MODES]


@router.post("")
@router.post("/")
async def scan_image(
    background_tasks: BackgroundTasks,
    file: Optional[UploadFile] = File(None),
    image: Optional[UploadFile] = File(None),
    mode: str = Form("auto"),
    question: Optional[str] = Form(None),
    caption: Optional[str] = Form(None),
    language: str = Form("en-IN"),
    lat: Optional[float] = Form(None),
    lon: Optional[float] = Form(None),
    location_name: Optional[str] = Form(None),
    user_id: Optional[str] = Form(None),
):
    """
    Live Multimodal Smart Scanner.
    Accepts image + optional mode, question/caption, language, and lat/lon/location_name.
    """
    upload_file = file or image
    if not upload_file:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    raw_mode_str = str(mode).strip().lower()
    norm_mode = MODE_NORMALIZATION.get(raw_mode_str)
    if not norm_mode:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid mode '{mode}'. Choose: auto, crop, disease, agrochemical, soil (or 1, 2, 3, 4)",
        )

    image_bytes = await upload_file.read()
    if len(image_bytes) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    filename = upload_file.filename or f"scan_{norm_mode}.jpg"
    effective_question = question or caption

    try:
        response_payload = process_scan_bytes(
            image_bytes=image_bytes,
            mode=norm_mode,
            filename=filename,
            question=effective_question,
            language=language,
            lat=lat,
            lon=lon,
            location_name=location_name,
            user_id=user_id,
        )
        background_tasks.add_task(
            demand_intelligence.record_scan_signal_bg,
            scan_payload=response_payload,
            requested_mode=norm_mode,
            question=effective_question,
            lat=lat,
            lon=lon,
            location_name=location_name,
            user_id=user_id,
        )
        return response_payload
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


class FollowUpMessage(BaseModel):
    role: str  # "user" | "assistant"
    content: str


class ScanFollowUpRequest(BaseModel):
    question: str
    mode: str = "crop"
    language: str = "en-IN"
    scan_context: Dict[str, Any] = Field(default_factory=dict)
    history: List[FollowUpMessage] = Field(default_factory=list)
    image_base64: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    location_name: Optional[str] = None
    user_id: Optional[str] = None


def _decode_optional_image(image_base64: Optional[str]) -> Optional[Tuple[bytes, str]]:
    if not image_base64 or not isinstance(image_base64, str):
        return None
    raw = image_base64.strip()
    if not raw:
        return None
    if "," in raw and raw.startswith("data:"):
        raw = raw.split(",", 1)[1]
    try:
        decoded = base64.b64decode(raw, validate=False)
        if not decoded:
            return None
        return _compress_image_for_gemini(decoded, max_dim=768, quality=70)
    except Exception as exc:
        logger.warning("[Scan FollowUp] Failed decoding optional image_base64: %s", exc)
        return None


def _summarize_scan_context(scan_context: Dict[str, Any], mode: str) -> str:
    keys = [
        "title", "identified_subject", "category", "detected_mode", "mode_name",
        "confidence_score", "is_clear_image",
        "detected_crop", "disease_name", "severity", "affected_parts", "symptoms", "cause",
        "product_name", "type", "manufacturer", "active_ingredient", "purpose", "uses", "crops_suitable",
        "soil_type", "characteristics", "deficiencies", "amendments_recommended", "ranked_suitable_crops",
        "summary", "action_steps", "uses_or_symptoms", "organic_treatments", "chemical_treatments", "cultivation_steps",
        "recommended_fertilizers", "dosage", "dosage_per_acre", "dosage_per_barrel",
        "dosage_and_method", "using_method", "application_method",
        "spray_frequency", "suitable_weather", "irrigation_method", "harvest_timing",
        "safety_and_weather_notes", "safety_cautions", "side_effects", "prevention", "weather_note",
        "direct_answer_to_question",
    ]
    compact: Dict[str, Any] = {"mode": mode}
    for key in keys:
        val = scan_context.get(key)
        if val not in (None, "", [], {}):
            compact[key] = val
    return json.dumps(compact, ensure_ascii=False)[:6000]


def _call_gemini_scan_followup(req: ScanFollowUpRequest) -> dict:
    import google.genai as genai
    from google.genai import errors as gerrors
    from google.genai import types as gtypes

    if not config.has_gemini():
        raise RuntimeError("GEMINI_API_KEY is missing; cannot answer follow-up question.")

    question = (req.question or "").strip()
    if not question:
        raise ValueError("Follow-up question cannot be empty.")

    language_label = _resolve_language_label(req.language)
    resolved = location_service.resolve_coordinates(
        lat=req.lat, lon=req.lon, location_name=req.location_name, user_id=req.user_id
    )
    if resolved["latitude"] is not None and resolved["longitude"] is not None:
        weather_info = location_service.fetch_live_weather_sync(
            resolved["latitude"], resolved["longitude"], resolved["location_name"]
        )
        weather_summary = weather_info["summary_text"]
    else:
        weather_summary = str(
            req.scan_context.get("weather_context")
            or f"Location: {resolved['location_name']}."
        )

    scan_summary_json = _summarize_scan_context(req.scan_context or {}, req.mode)
    image_pair = _decode_optional_image(req.image_base64)

    initial_parts: List[Any] = [
        gtypes.Part(
            text=(
                f"Initial Smart Crop Scanner Analysis (Mode: {req.mode}):\n"
                f"{scan_summary_json}\n\n"
                "Please use this scanned photo and initial agronomic diagnosis as the reference context for our conversation."
            )
        )
    ]
    if image_pair is not None:
        img_bytes, img_mime = image_pair
        initial_parts.append(gtypes.Part.from_bytes(data=img_bytes, mime_type=img_mime))

    contents: List[gtypes.Content] = [
        gtypes.Content(role="user", parts=initial_parts),
        gtypes.Content(
            role="model",
            parts=[
                gtypes.Part(
                    text=(
                        str(req.scan_context.get("summary") or req.scan_context.get("title") or "Initial scan analysis ready.")
                    )
                )
            ],
        ),
    ]

    for msg in (req.history or [])[-12:]:
        msg_text = (msg.content or "").strip()
        if not msg_text:
            continue
        role = "model" if msg.role == "assistant" else "user"
        contents.append(gtypes.Content(role=role, parts=[gtypes.Part(text=msg_text)]))

    contents.append(gtypes.Content(role="user", parts=[gtypes.Part(text=question)]))

    client = genai.Client(
        api_key=config.GEMINI_API_KEY,
        http_options=gtypes.HttpOptions(
            timeout=35000,
            retry_options=gtypes.HttpRetryOptions(attempts=1),
        ),
    )

    pure_script_rule = language_config.build_pure_script_prompt_rule(req.language)
    pure_script_suffix = f" {pure_script_rule}" if pure_script_rule else ""
    system_instruction = (
        f"You are an expert Indian agricultural scientist continuing a consultation about the farmer's scanned photo "
        f"(mode: {req.mode}). Always reply strictly in {language_label} (using its native script).{pure_script_suffix} "
        f"Ground your answer in the initial scan diagnosis/label/soil context, the attached photo if present, "
        f"and local weather ({weather_summary}). Give practical, specific, actionable advice including exact "
        f"dosages per acre, per 15L knapsack sprayer, and per 200L barrel, organic alternatives, mixing order, "
        f"spray timing, or PHI safety cautions whenever relevant. Keep formatting clean and easy to read."
    )

    candidate_models = ["gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"]
    last_error: Optional[Exception] = None

    for model_name in candidate_models:
        try:
            t0 = time.perf_counter()
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=gtypes.GenerateContentConfig(
                    system_instruction=system_instruction,
                    max_output_tokens=1600,
                    thinking_config=gtypes.ThinkingConfig(thinking_level="LOW"),
                ),
            )
            reply_text = (response.text or "").strip()
            if not reply_text:
                raise RuntimeError("Gemini returned an empty follow-up response.")
            logger.info("[Scan FollowUp] %s succeeded in %.2fs", model_name, time.perf_counter() - t0)
            return {
                "reply": reply_text,
                "language": req.language,
                "mode": req.mode,
                "model_used": model_name,
                "status": "live",
            }
        except gerrors.ServerError as exc:
            last_error = exc
            logger.error("[Scan FollowUp] ServerError on %s: %s", model_name, exc)
            continue
        except Exception as exc:
            last_error = exc
            logger.error("[Scan FollowUp] Model %s failed: %s", model_name, exc)
            continue

    raise RuntimeError(f"All Gemini models failed on follow-up ({candidate_models}): {last_error}")


@router.post("/follow-up")
async def scan_follow_up(req: ScanFollowUpRequest, background_tasks: BackgroundTasks):
    """Continue a multi-turn agronomic conversation grounded in a completed Smart Crop Scanner result."""
    try:
        res = _call_gemini_scan_followup(req)
        background_tasks.add_task(
            demand_intelligence.record_query_signal_bg,
            signal_source="text_search",
            query_text=req.question,
            response_text=res.get("reply"),
            lat=req.lat,
            lon=req.lon,
            location_name=req.location_name,
            user_id=req.user_id,
            scan_context=json.dumps(req.scan_context or {}, ensure_ascii=False)[:1500],
        )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
