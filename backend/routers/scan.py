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

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

import config
import database
import language_config
import location_service
import scheme_service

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


# ─────────────────────── GEMINI PROMPT BUILDER ───────────────────────────────

_UNIFIED_SCHEMA = json.dumps(
    {
        "image_classification": "diseased_leaf_or_pest | crop | agrochemical_label | soil | bhoomi_rtc | unclear_or_blurry",
        "detected_mode": "disease | crop | agrochemical | soil | rtc | blurry",
        "is_blurry_or_unreadable": False,
        "is_bhoomi_rtc": False,
        "rtc_acres": 0.0,
        "rtc_guntas": 0.0,
        "rtc_survey_number": "string",
        "rtc_owner_name": "string",
        "rtc_ownership_type": "sole_owner | joint_family",
        "retake_photo_message": "string (non-empty ONLY if image is blurry/dark/unreadable; ask farmer in native language to retake closer well-lit photo)",
        "direct_answer_to_question": "string (direct answer in native language to user's caption/question if provided, else empty string)",
        "formatted_whatsapp_reply": "string (complete WhatsApp-formatted advisory in native language covering classification, details, weather-aware cause, uses/dosage per L/200L barrel/acre, safety/PHI cautions, or retake request if blurry)",
        "detected_crop": "string (for crop/disease)",
        "lifespan": "string",
        "suitable_soil": ["string"],
        "cultivation_steps": ["string"],
        "crop_height_cm": {"min": 0, "max": 0},
        "spacing_cm": {"row": 0, "plant": 0},
        "water_requirement_mm": {"total": 0},
        "irrigation_method": "string",
        "harvest_timing": "string",
        "expected_yield_tons_per_ha": {"min": 0, "max": 0},
        "msp_rs_per_quintal": 0,
        "disease_name": "string (exact common + scientific name of disease/pest)",
        "affected_parts": ["string"],
        "symptoms": "string (visible symptoms observed in the photo)",
        "cause": "string (why it happened, factoring in user's local weather)",
        "severity": "Low | Moderate | High | Severe",
        "organic_treatments": ["string (step-by-step organic treatment with exact dosage per L / 200L barrel / acre)"],
        "chemical_treatments": ["string (approved chemical treatment with exact dosage per L / 200L barrel / acre)"],
        "recommended_fertilizers": "string",
        "recommended_pesticides": ["string"],
        "spray_frequency": "string",
        "prevention": "string",
        "product_name": "string (exact product name read from label)",
        "type": "string (Insecticide / Fungicide / Herbicide / Fertilizer / Micronutrient)",
        "manufacturer": "string",
        "active_ingredient": "string (active ingredient / NPK ratio read from label)",
        "purpose": "string (uses: which crops, pests, diseases, or deficiencies)",
        "uses": ["string (crops, target pests/diseases, or nutrient deficiencies)"],
        "using_method": "string (step-by-step mixing rules, spray timing, nozzle/application method)",
        "dosage": {
            "per_litre": "string",
            "per_acre": "string",
            "per_barrel_200L": "string",
            "per_knapsack_15L": "string",
        },
        "application_method": "string",
        "suitable_weather": "string",
        "crops_suitable": ["string"],
        "side_effects": ["string"],
        "safety_cautions": ["string (PPE, waiting/PHI period in days, rainfastness, toxicity warnings)"],
        "mfr_date_check": "string",
        "soil_type": "string",
        "characteristics": {
            "pH": "string",
            "texture": "string",
            "organic_matter": "string",
            "drainage": "string",
            "water_retention": "string",
            "colour": "string",
        },
        "deficiencies": ["string"],
        "amendments_recommended": ["string"],
        "current_weather_context": "string",
        "ranked_suitable_crops": [{"rank": 1, "crop": "string", "reason": "string"}],
        "not_recommended": ["string"],
    },
    indent=2,
)


def _build_vision_prompt(
    mode_hint: str,
    question: Optional[str],
    language_label: str,
    weather_summary: str,
    mandi_summary: str,
) -> str:
    question_block = (
        f'User Question / Image Caption: "{question.strip()}"\n'
        f"You MUST directly and specifically answer this question in `direct_answer_to_question` and `formatted_whatsapp_reply`."
        if question and question.strip()
        else "User Question / Image Caption: None provided. Provide full proactive advisory."
    )

    mode_guidance = (
        f"Requested Scanner Mode Hint: {mode_hint}. "
        f"(First visually verify what is actually in the photo! If the photo is clearly a pesticide/fertilizer bottle/bag, classify it as `agrochemical_label` even if the hint was `auto` or `disease`; if it is blurry/unreadable, classify as `unclear_or_blurry`.)"
    )

    return f"""You are an expert Indian agricultural scientist, horticulturist, plant pathologist, soil agronomist, and agrochemical label specialist covering Pan-Indian crops (Fruits: Mango, Banana, Pomegranate, Grapes, Papaya, Mosambi, Apple; Vegetables: Tomato, Onion, Potato, Chilli, Brinjal, Okra, Cabbage, Cauliflower; Sugarcane & Cash Crops: Sugarcane, Cotton, Turmeric, Ginger; Grains/Pulses/Millets: Paddy, Wheat, Maize, Ragi, Jowar, Tur/Arhar, Chana; Oilseeds & Plantation: Groundnut, Soybean, Mustard, Coconut, Arecanut, Coffee, Black Pepper).

{mode_guidance}
{question_block}
Response Language: {language_label} — ALL descriptive text values, advice, treatment steps, dosage methods, safety cautions, `direct_answer_to_question`, `retake_photo_message`, and `formatted_whatsapp_reply` MUST be written STRICTLY in {language_label} (using its native script).

=== REAL-TIME LOCAL WEATHER & LOCATION CONTEXT ===
{weather_summary}

=== CACHED APMC MANDI CONTEXT ===
{mandi_summary}

=== DEPTH & FARMER-READY QUALITY REQUIREMENTS ===
Do NOT return thin 1-line summaries. Unless the photo is `unclear_or_blurry` or `bhoomi_rtc`, every non-empty section MUST deliver thorough, practical, field-ready agronomic guidance in {language_label}:
- **Diagnosis / Product Identified (`title`, `summary`, plus mode-specific fields):** Full crop/variety/growth stage OR exact disease/pest/nutrient/soil diagnosis (common + scientific name) with detailed visible symptoms and likely weather/agronomic causes; OR exact product name, manufacturer, formulation type, and active ingredient/NPK ratio.
- **Uses & Solution — Detailed Action Plan (`uses_or_symptoms`, `cultivation_steps`, `organic_treatments`, `chemical_treatments`, `recommended_fertilizers`, `uses`, `amendments_recommended`, `ranked_suitable_crops`):** Provide 4–6 detailed, numbered/step-by-step actionable points covering land preparation/sowing/spacing OR integrated organic + chemical treatment protocol, recommended varieties/inputs, irrigation schedule, and expected recovery or harvest timeline.
- **Dosage & Method (`dosage` object + `dosage_and_method` + `using_method` + `application_method` + `spray_frequency`):** Specify exact seed rate / NPK fertilizer schedule OR pesticide/fungicide dosage **per acre** AND **per 15L knapsack sprayer** AND **per 200L spray tank/barrel** AND **per litre**, plus tank mixing order (e.g., clean water, jar test, sticker/spreader), nozzle/application method, spray interval, and best application time/weather conditions (`suitable_weather`, `irrigation_method`, `harvest_timing`).
- **Safety Cautions & Weather Advice (`safety_cautions`, `weather_note`, `side_effects`, `prevention`, `not_recommended`):** Include Pre-Harvest Interval (PHI in days), protective gear (gloves, mask, goggles, full sleeves), tank-mix compatibility warnings, toxicity to bees/fish/livestock, and weather precautions (rainfastness window, wind speed, soil moisture, temperature).

=== CRITICAL CLASSIFICATION & ACCURACY RULES ===
1. FIRST classify the image accurately into one of:
   - `diseased_leaf_or_pest`: Diseased leaf, fruit, stem, cane, rhizome, or pest-damaged plant (including Sugarcane Red Rot / Shoot Borer, Tomato/Potato Late Blight, Onion Purple Blotch, Banana Sigatoka, Mango Anthracnose, Cotton Bollworm, Tur Pod Borer, Groundnut Tikka Leaf Spot, Areca Koleroga).
   - `crop`: Healthy crop, fruit orchard, vegetable, sugarcane, pulse, millet, oilseed, or plantation plant identification & cultivation guidance (note FRP in Rs./tonne for Sugarcane; MSP/mandi rate in Rs./quintal for other crops).
   - `agrochemical_label`: Pesticide bottle, fungicide pack, herbicide container, fertilizer bag, or micronutrient label.
   - `soil`: Soil sample / field soil photo.
   - `bhoomi_rtc`: Karnataka Bhoomi RTC / Pahani (Record of Rights, Tenancy and Crops / Form 16) land document photo.
   - `unclear_or_blurry`: Photo is too blurry, dark, distant, out-of-focus, or occluded to read the label text or inspect leaf lesions.
2. IF `bhoomi_rtc` (Karnataka Bhoomi RTC / Pahani document):
   - Set `"category": "rtc"`, `"is_bhoomi_rtc": true`.
   - Extract total land extent from the Extent / A.G. (Acres.Guntas) column into numeric `rtc_acres` (float) and `rtc_guntas` (float, 0-39.99).
   - Extract `rtc_survey_number`, `rtc_owner_name`, and `rtc_ownership_type` (`"joint_family"` if multiple joint pattadars/co-sharers, else `"sole_owner"`).
   - Summarize extracted survey number, land extent in Acres & Guntas, and owner name in `summary` and `formatted_whatsapp_reply` in {language_label}.
3. IF `unclear_or_blurry` (too blurry/dark to read label or inspect leaf):
   - Set `"is_blurry_or_unreadable": true`, `"category": "blurry"`.
   - NEVER guess a product name, active ingredient, or disease, and NEVER return generic placeholder text.
   - Write a clear, polite message in `retake_photo_message` and `summary` in {language_label} asking the farmer to retake a closer, sharper, well-lit photo (e.g., hold camera steady 15–20 cm from the label or affected leaf in daylight).
4. IF `diseased_leaf_or_pest` (or `crop` with symptoms):
   - Set `"category": "disease"`. Populate `detected_crop`, `disease_name`, `severity`, `affected_parts`, `symptoms`, `cause` (explicitly linking local weather above), `organic_treatments` (2–3 points), `chemical_treatments` (2–3 points), `uses_or_symptoms` (4–6 step action plan combining immediate sanitation + organic + chemical + nutrition/recovery timeline), `dosage` (`per_litre`, `per_knapsack_15L`, `per_barrel_200L`, `per_acre`), `dosage_and_method`, `spray_frequency`, `suitable_weather`, `safety_cautions`, `prevention`, and `weather_note`.
5. IF `agrochemical_label` (Pesticide / Fertilizer Bottle, Bag, or Label):
   - Set `"category": "agrochemical"`. Read the EXACT product name, manufacturer, active ingredient, and/or NPK ratio directly from the visible label.
   - Populate `product_name`, `product_type`, `manufacturer`, `active_ingredient`, `purpose`, `uses` (4–6 detailed points), `crops_suitable`, `uses_or_symptoms` (4–6 detailed target uses & action points), `dosage` (`per_litre`, `per_knapsack_15L`, `per_barrel_200L`, `per_acre`), `dosage_and_method`, `using_method` (mixing order, jar test, water volume, spray timing), `application_method`, `suitable_weather`, `safety_cautions` (PPE, PHI waiting period in days, compatibility, bee/fish/human warnings), `side_effects`, `mfr_date_check`, and `weather_note`.
6. IF `crop`:
   - Set `"category": "crop"`. Populate `detected_crop`, `title`, `summary` (crop, variety/type, current growth stage, market/MSP/FRP context), `lifespan`, `suitable_soil`, `cultivation_steps` & `uses_or_symptoms` (4–6 detailed steps: land prep/seed treatment, sowing/spacing, recommended varieties, NPK schedule, irrigation schedule, harvest timeline), `recommended_fertilizers`, `dosage` (seed rate & NPK per acre / per tank if foliar), `dosage_and_method`, `irrigation_method`, `harvest_timing`, `safety_cautions`, `prevention`, and `weather_note`.
7. IF `soil`:
   - Set `"category": "soil"`. Identify `soil_type` from colour/texture/structure, populate `characteristics`, `deficiencies`, `amendments_recommended` & `uses_or_symptoms` (4–6 detailed steps with per-acre FYM/gypsum/lime/micronutrient dosages and moisture conservation), `ranked_suitable_crops` (top 4–5 crops considering local weather), `dosage_and_method`, `safety_cautions`, `not_recommended`, and `weather_note`.
8. Return ONLY a valid JSON object matching the response schema (keep unrelated mode fields empty string/array/null):
{_UNIFIED_SCHEMA}"""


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
    category: str  # "disease" | "agrochemical" | "crop" | "soil" | "rtc" | "blurry"
    title: str
    summary: str
    uses_or_symptoms: list[str]
    dosage_and_method: str
    safety_cautions: list[str]
    weather_note: str
    is_blurry_or_unreadable: bool = False
    retake_photo_message: str = ""
    direct_answer_to_question: str = ""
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


def _safe_parse_scan_json(raw_text: str) -> dict:
    """Strip markdown fences and parse JSON, salvaging partial text on JSONDecodeError."""
    text = (raw_text or "").strip()
    if text.startswith("```"):
        parts = text.split("```")
        if len(parts) >= 2:
            text = parts[1].strip()
            if text.startswith("json"):
                text = text[4:].strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        logger.warning("[Gemini Vision] JSONDecodeError (%s); salvaging partial text", exc)
        cleaned = text.replace("{", " ").replace("}", " ").replace('"', "").strip()
        return {
            "category": "crop",
            "title": "Live Photo Analysis",
            "summary": cleaned[:1200] if cleaned else "Partial analysis received. Please try again with a clearer photo.",
            "uses_or_symptoms": [],
            "dosage_and_method": "",
            "safety_cautions": [],
            "weather_note": "",
            "is_blurry_or_unreadable": False,
            "retake_photo_message": "",
            "direct_answer_to_question": "",
        }


def _enrich_scan_dict(parsed: dict) -> dict:
    """Map ScanResultSchema fields onto the UI & WhatsApp response keys."""
    cat = (parsed.get("category") or "crop").strip().lower()
    if parsed.get("is_bhoomi_rtc") or parsed.get("image_classification") == "bhoomi_rtc":
        cat = "rtc"
    if cat not in ("disease", "agrochemical", "crop", "soil", "rtc", "blurry"):
        cat = "crop"
    title = parsed.get("title") or ("Bhoomi RTC (Pahani)" if cat == "rtc" else "Analysis Result")
    summary = parsed.get("summary") or ""
    uses_or_symptoms = parsed.get("uses_or_symptoms") or []
    dosage_and_method = parsed.get("dosage_and_method") or ""
    safety_cautions = parsed.get("safety_cautions") or []
    weather_note = parsed.get("weather_note") or ""
    is_blurry = bool(parsed.get("is_blurry_or_unreadable")) or cat == "blurry"
    retake_msg = parsed.get("retake_photo_message") or (summary if is_blurry else "")
    direct_ans = parsed.get("direct_answer_to_question") or ""

    enriched = dict(parsed)
    enriched["category"] = cat
    enriched["title"] = title
    enriched["summary"] = summary
    enriched["uses_or_symptoms"] = uses_or_symptoms
    enriched["dosage_and_method"] = dosage_and_method
    enriched["safety_cautions"] = safety_cautions
    enriched["weather_note"] = weather_note
    enriched["detected_mode"] = "blurry" if is_blurry else cat
    enriched["is_blurry_or_unreadable"] = is_blurry
    enriched["retake_photo_message"] = retake_msg
    enriched["direct_answer_to_question"] = direct_ans
    enriched["is_bhoomi_rtc"] = (cat == "rtc") and not is_blurry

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
            enriched["product_name"] = title
        if not enriched.get("purpose"):
            enriched["purpose"] = summary
        if not enriched.get("uses"):
            enriched["uses"] = uses_or_symptoms
        if not enriched.get("using_method"):
            enriched["using_method"] = dosage_and_method
        if not enriched.get("suitable_weather") and weather_note:
            enriched["suitable_weather"] = weather_note
    elif cat == "disease":
        if not enriched.get("disease_name"):
            enriched["disease_name"] = title
        if not enriched.get("symptoms"):
            enriched["symptoms"] = summary
        if not enriched.get("cause"):
            enriched["cause"] = weather_note
        if not enriched.get("organic_treatments") and not enriched.get("chemical_treatments"):
            enriched["organic_treatments"] = uses_or_symptoms
        if not enriched.get("spray_frequency"):
            enriched["spray_frequency"] = dosage_and_method
        if not enriched.get("suitable_weather") and weather_note:
            enriched["suitable_weather"] = weather_note
    elif cat == "soil":
        if not enriched.get("soil_type"):
            enriched["soil_type"] = title
        if not enriched.get("current_weather_context"):
            enriched["current_weather_context"] = weather_note or summary
        if not enriched.get("amendments_recommended"):
            enriched["amendments_recommended"] = uses_or_symptoms
        if not enriched.get("using_method"):
            enriched["using_method"] = dosage_and_method
    else:
        if not enriched.get("detected_crop"):
            enriched["detected_crop"] = title
        if not enriched.get("cultivation_steps"):
            enriched["cultivation_steps"] = uses_or_symptoms
        if not enriched.get("using_method"):
            enriched["using_method"] = dosage_and_method
        if not enriched.get("suitable_weather") and weather_note:
            enriched["suitable_weather"] = weather_note

    wa_lines = []
    if direct_ans:
        wa_lines.append(f"💬 {direct_ans}\n")
    wa_lines.append(f"*{title}*")
    if summary:
        wa_lines.append(summary)
    if uses_or_symptoms:
        wa_lines.append("\n• " + "\n• ".join(str(x) for x in uses_or_symptoms[:6]))
    if dosage_and_method:
        wa_lines.append(f"\n💧 {dosage_and_method}")
    if weather_note:
        wa_lines.append(f"\n🌦️ {weather_note}")
    if safety_cautions:
        wa_lines.append("\n⚠️ " + "; ".join(str(x) for x in safety_cautions[:5]))
    enriched["formatted_whatsapp_reply"] = retake_msg if is_blurry else "\n".join(wa_lines)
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

    prompt = _build_vision_prompt(
        mode_hint=mode,
        question=question,
        language_label=language_label,
        weather_summary=weather_summary,
        mandi_summary=mandi_summary,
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
                        f"(using its native script). Provide thorough, practical, farmer-ready agronomic guidance "
                        f"with exact dosages per acre, per 15L knapsack, and per 200L barrel, step-by-step action plans, "
                        f"and PHI/safety precautions instead of brief 1-line summaries. "
                        f"Local Context: {weather_summary}"
                    ),
                    response_mime_type="application/json",
                    response_schema=ScanResultSchema,
                    max_output_tokens=4500,
                    thinking_config=gtypes.ThinkingConfig(thinking_level="LOW"),
                ),
            )
            parsed = _safe_parse_scan_json(response.text or "")
            enriched = _enrich_scan_dict(parsed)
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
    if result.get("is_blurry_or_unreadable"):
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
    }


@router.get("/modes")
def get_scan_modes():
    return [m.model_dump() for m in SCAN_MODES]


@router.post("")
@router.post("/")
async def scan_image(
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
        return process_scan_bytes(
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
        "title", "category", "detected_mode", "mode_name",
        "detected_crop", "disease_name", "severity", "affected_parts", "symptoms", "cause",
        "product_name", "type", "manufacturer", "active_ingredient", "purpose", "uses", "crops_suitable",
        "soil_type", "characteristics", "deficiencies", "amendments_recommended", "ranked_suitable_crops",
        "summary", "uses_or_symptoms", "organic_treatments", "chemical_treatments", "cultivation_steps",
        "recommended_fertilizers", "dosage", "dosage_and_method", "using_method", "application_method",
        "spray_frequency", "suitable_weather", "irrigation_method", "harvest_timing",
        "safety_cautions", "side_effects", "prevention", "weather_note", "direct_answer_to_question",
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

    system_instruction = (
        f"You are an expert Indian agricultural scientist continuing a consultation about the farmer's scanned photo "
        f"(mode: {req.mode}). Always reply strictly in {language_label} (using its native script). "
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
async def scan_follow_up(req: ScanFollowUpRequest):
    """Continue a multi-turn agronomic conversation grounded in a completed Smart Crop Scanner result."""
    try:
        return _call_gemini_scan_followup(req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
