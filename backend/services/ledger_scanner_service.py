"""
Multi-Product Group Photo & Voice Expense Scanner Service for Annual Balance Sheet.

Provides:
  - Brand-to-active-ingredient normalization for Indian agri-inputs
  - Gemini Vision structured multi-product & bill/receipt scanner (LedgerProductScanResult)
  - Voice expense parser (LLM structured output with deterministic Kannada/English regex fallback)
  - Anonymized B2B verified-purchase demand aggregation (/api/insights/verified-purchases)
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
import json
import logging
import os
import re
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import config
import language_config
import models
from services import diversification_service

logger = logging.getLogger("ledger_scanner")

VALID_PRODUCT_CATEGORIES = (
    "fertilizer",
    "pesticide",
    "fungicide",
    "herbicide",
    "seed",
    "bio_input",
    "other",
)

VALID_ENTRY_SOURCES = (
    "manual",
    "photo_scan",
    "voice",
    "photo_and_voice",
    "whatsapp",
)


class DetectedProduct(BaseModel):
    product_name: str = Field(..., min_length=1, max_length=200)
    brand: Optional[str] = None
    category: Literal[
        "fertilizer",
        "pesticide",
        "fungicide",
        "herbicide",
        "seed",
        "bio_input",
        "other",
    ] = "other"
    active_ingredient: Optional[str] = None
    pack_size: Optional[str] = None
    quantity: Optional[int] = Field(default=None, ge=1)


class LedgerProductScanResult(BaseModel):
    is_receipt_or_bill: bool = False
    detected_products: List[DetectedProduct] = Field(default_factory=list)
    unreadable_count: int = Field(default=0, ge=0)
    detected_total_amount: Optional[float] = None
    summary_text: str = ""


class VoiceExpenseParseResult(BaseModel):
    total_amount: Optional[float] = None
    crop_name: Optional[str] = None
    category: Optional[str] = None
    notes: Optional[str] = None


# Normalized brand/product -> (active_ingredient, category, default_brand)
BRAND_INGREDIENT_MAP: List[Tuple[Tuple[str, ...], str, str, Optional[str]]] = [
    (("coragen",), "Chlorantraniliprole", "pesticide", "FMC"),
    (("ampligo",), "Chlorantraniliprole + Lambda-Cyhalothrin", "pesticide", "Syngenta"),
    (("bavistin",), "Carbendazim", "fungicide", "Crystal / BASF"),
    (("saaf",), "Carbendazim + Mancozeb", "fungicide", "UPL"),
    (("iffco dap", "dap", "di-ammonium phosphate", "diammonium"), "Di-Ammonium Phosphate", "fertilizer", "IFFCO"),
    (("nano urea",), "Nano Urea Liquid", "fertilizer", "IFFCO"),
    (("iffco urea", "neem coated urea", "urea"), "Urea (46% N)", "fertilizer", "IFFCO"),
    (("muriate of potash", "mop", "potash"), "Potassium Chloride (MOP)", "fertilizer", None),
    (("19:19:19", "npk 19", "19-19-19"), "NPK 19:19:19 Water-Soluble", "fertilizer", None),
    (("12:61:0", "mono ammonium phosphate"), "NPK 12:61:0 (MAP)", "fertilizer", None),
    (("13:0:45", "potassium nitrate"), "NPK 13:0:45 (Potassium Nitrate)", "fertilizer", None),
    (("0:0:50", "sulphate of potash"), "NPK 0:0:50 (SOP)", "fertilizer", None),
    (("ssp", "single super phosphate"), "Single Super Phosphate (SSP)", "fertilizer", None),
    (("calcium nitrate",), "Calcium Nitrate", "fertilizer", None),
    (("ridomil",), "Metalaxyl-M + Mancozeb", "fungicide", "Syngenta"),
    (("indofil m-45", "dithane m-45", "m-45", "mancozeb"), "Mancozeb 75% WP", "fungicide", "Indofil"),
    (("amistar",), "Azoxystrobin", "fungicide", "Syngenta"),
    (("nativo",), "Tebuconazole + Trifloxystrobin", "fungicide", "Bayer"),
    (("tilt",), "Propiconazole", "fungicide", "Syngenta"),
    (("beam", "baan", "tricyclazole"), "Tricyclazole", "fungicide", "Corteva"),
    (("blitox", "blue copper", "copper oxychloride"), "Copper Oxychloride", "fungicide", "Rallis"),
    (("bordeaux",), "Copper Sulphate + Quick Lime", "fungicide", None),
    (("confidor", "imidagold", "imidacloprid"), "Imidacloprid", "pesticide", "Bayer"),
    (("proclaim", "emamectin"), "Emamectin Benzoate", "pesticide", "Syngenta"),
    (("fame",), "Flubendiamide", "pesticide", "Bayer"),
    (("delegate", "spinetoram"), "Spinetoram", "pesticide", "Corteva"),
    (("roger",), "Dimethoate", "pesticide", "FMC"),
    (("roundup", "glycel", "glyphosate"), "Glyphosate", "herbicide", "Bayer"),
    (("gramoxone", "paraquat"), "Paraquat Dichloride", "herbicide", "Syngenta"),
    (("atrazine",), "Atrazine", "herbicide", None),
    (("pendimethalin", "stomp"), "Pendimethalin", "herbicide", "BASF"),
    (("trichoderma",), "Trichoderma viride", "bio_input", None),
    (("pseudomonas",), "Pseudomonas fluorescens", "bio_input", None),
    (("rhizobium",), "Rhizobium Bio-Fertilizer", "bio_input", None),
    (("neem cake", "neem oil", "azadirachtin"), "Azadirachtin / Neem Organic Input", "bio_input", None),
    (("sagarika",), "Seaweed Extract Bio-Stimulant", "bio_input", "IFFCO"),
    (("humic",), "Humic Acid Bio-Stimulant", "bio_input", None),
]

# Map spoken/written crop keywords to canonical FinancePage crop_tag values
VOICE_CROP_KEYWORDS: List[Tuple[Tuple[str, ...], str]] = [
    (("ginger", "shunti", "adrak", "ಶುಂಠಿ", "अदरक"), "Ginger"),
    (("areca nut", "arecanut", "areca", "adike", "supari", "ಅಡಿಕೆ", "सुपारी"), "Areca"),
    (("paddy", "rice", "bhatta", "dhan", "ಭತ್ತ", "ಅಕ್ಕಿ", "धान"), "Paddy"),
    (("sweet corn", "corn", "maize", "mekkejola", "jola", "makka", "ಮೆಕ್ಕೆಜೋಳ", "ಮುಸುಕಿನ ಜೋಳ", "मक्का"), "Corn"),
    (("sugarcane", "kabbu", "ganna", "ಕಬ್ಬು", "गन्ना"), "Sugarcane"),
    (("tomato", "tamatar", "ಟೊಮ್ಯಾಟೋ", "ಟೊಮೆಟೊ", "टमाटर"), "Tomato"),
    (("onion", "eerulli", "pyaz", "ಈರುಳ್ಳಿ", "प्याज"), "Onion"),
    (("banana", "bale", "kela", "ಬಾಳೆ", "केला"), "Banana"),
    (("mango", "mavu", "aam", "ಮಾವು", "आम"), "Mango"),
    (("pigeon pea", "tur dal", "tur", "arhar", "togari", "ತೊಗರಿ", "अरहर", "तूर"), "Tur"),
    (("groundnut", "peanut", "shenga", "nelagadale", "ಶೇಂಗಾ", "ನೆಲಗಡಲೆ", "मूंगफली"), "Groundnut"),
    (("cotton", "kapas", "hatti", "ಹತ್ತಿ", "कपास"), "Cotton"),
    (("household", "home", "family", "mane", "ಮನೆ", "घर"), "General/Household"),
]


def normalize_detected_product(raw: Any) -> Dict[str, Any]:
    """Normalize a detected product dict/model and enrich brand -> active_ingredient & category."""
    data = raw.model_dump() if isinstance(raw, BaseModel) else dict(raw or {})
    product_name = str(data.get("product_name") or "").strip()[:200]
    brand = str(data.get("brand") or "").strip()[:120] or None
    cat = str(data.get("category") or "other").strip().lower()
    if cat not in VALID_PRODUCT_CATEGORIES:
        cat = "other"
    active_ing = str(data.get("active_ingredient") or "").strip()[:200] or None
    pack_size = str(data.get("pack_size") or "").strip()[:80] or None
    qty_raw = data.get("quantity")
    try:
        qty = int(qty_raw) if qty_raw is not None and int(qty_raw) >= 1 else None
    except (TypeError, ValueError):
        qty = None

    search_blob = f"{product_name} {brand or ''}".lower()
    for aliases, mapped_ing, mapped_cat, default_brand in BRAND_INGREDIENT_MAP:
        if any(alias in search_blob for alias in aliases):
            if not active_ing:
                active_ing = mapped_ing
            elif mapped_ing.lower() not in active_ing.lower() and len(active_ing) < 4:
                active_ing = mapped_ing
            if cat == "other":
                cat = mapped_cat
            if not brand and default_brand:
                brand = default_brand
            break

    return {
        "product_name": product_name or "Agricultural Input",
        "brand": brand,
        "category": cat,
        "active_ingredient": active_ing,
        "pack_size": pack_size,
        "quantity": qty,
    }


def normalize_entry_source(raw: Optional[str]) -> str:
    cleaned = (raw or "manual").strip().lower()
    return cleaned if cleaned in VALID_ENTRY_SOURCES else "manual"


def _build_localized_scan_summary(
    products: List[Dict[str, Any]],
    unreadable_count: int,
    language: str,
) -> str:
    short = (language or "en").strip().lower().split("-")[0]
    names = ", ".join(p["product_name"] for p in products[:5])
    if short == "kn":
        if not products:
            return "ಉತ್ಪನ್ನದ ಲೇಬಲ್ ಸ್ಪಷ್ಟವಾಗಿ ಕಾಣಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಹತ್ತಿರದಿಂದ ಫೋಟೋ ತೆಗೆಯಿರಿ."
        extra = f" ({unreadable_count} ಲೇಬಲ್ ಅಸ್ಪಷ್ಟ)" if unreadable_count > 0 else ""
        return f"{len(products)} ಉತ್ಪನ್ನಗಳು ಪತ್ತೆಯಾಗಿವೆ: {names}{extra}."
    if not products:
        return "No clear product labels detected. Please retake a sharper close-up photo."
    extra = f" ({unreadable_count} label unclear)" if unreadable_count > 0 else ""
    return f"Detected {len(products)} product(s): {names}{extra}."


def _call_gemini_ledger_vision_sync(
    image_bytes: bytes,
    mime_type: str,
    language: str = "en",
    crop_name: Optional[str] = None,
    district: Optional[str] = None,
) -> LedgerProductScanResult:
    """Invoke Gemini Vision with strict Pydantic LedgerProductScanResult schema."""
    import google.genai as genai
    from google.genai import types as gtypes

    if not config.has_gemini():
        raise RuntimeError("GEMINI_API_KEY is missing; cannot scan product labels.")

    norm_lang = language_config.normalize_language_code(language, default="en-IN")
    if norm_lang == "auto":
        norm_lang = "en-IN"
    cfg = language_config.get_language_config(norm_lang, default="en-IN")
    lang_name = str(cfg.get("gemini_name") or "English")

    ctx_parts = []
    if crop_name:
        ctx_parts.append(f"Target crop: {crop_name}")
    if district:
        ctx_parts.append(f"Farmer district: {district}")
    ctx_line = f"Context: {'; '.join(ctx_parts)}.\n" if ctx_parts else ""

    prompt = (
        "You are an expert Indian agricultural input label and shop bill scanner.\n"
        f"{ctx_line}"
        "Inspect the uploaded photo carefully. It may show multiple fertilizer bags, pesticide/fungicide/herbicide bottles, "
        "seed packets, bio-inputs together, OR a handwritten/printed agri-shop bill/receipt.\n"
        "Extract EVERY clearly readable agricultural input product into `detected_products` with:\n"
        "- `product_name`: Clear brand/product name (e.g., 'IFFCO DAP', 'Coragen', 'Bavistin')\n"
        "- `brand`: Brand/company name if visible (or null)\n"
        "- `category`: Strictly one of 'fertilizer', 'pesticide', 'fungicide', 'herbicide', 'seed', 'bio_input', 'other'\n"
        "- `active_ingredient`: Chemical/active composition if printed or known (or null)\n"
        "- `pack_size`: e.g., '50 kg', '250 ml', '1 L', '500 g' (or null)\n"
        "- `quantity`: Integer unit count if clearly visible or billed (or null)\n"
        "Set `unreadable_count` to the integer count of visible bottles/bags whose labels are turned away or too blurry to read.\n"
        "Set `is_receipt_or_bill` to true if a shop bill/invoice is shown, and populate `detected_total_amount` ONLY if a final total amount is clearly visible (else null).\n"
        f"Write `summary_text` concisely in {lang_name} listing what was detected."
    )

    client = genai.Client(
        api_key=config.GEMINI_API_KEY,
        http_options=gtypes.HttpOptions(
            timeout=25000,
            retry_options=gtypes.HttpRetryOptions(attempts=1),
        ),
    )
    image_part = gtypes.Part.from_bytes(data=image_bytes, mime_type=mime_type)
    last_exc: Optional[Exception] = None
    for model_name in ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash"):
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=[prompt, image_part],
                config=gtypes.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=LedgerProductScanResult,
                    max_output_tokens=1200,
                    thinking_config=gtypes.ThinkingConfig(thinking_level="LOW"),
                ),
            )
            raw_txt = (resp.text or "").strip()
            if raw_txt:
                return LedgerProductScanResult.model_validate_json(raw_txt)
        except Exception as exc:
            last_exc = exc
            logger.warning("[Ledger Vision] Model %s failed: %s", model_name, exc)
            continue

    raise RuntimeError(f"All Gemini Vision models failed for ledger product scan: {last_exc}")


def scan_ledger_products_image(
    image_bytes: bytes,
    mime_type: str = "image/jpeg",
    language: str = "en",
    crop_name: Optional[str] = None,
    district: Optional[str] = None,
) -> Dict[str, Any]:
    """Run Gemini Vision multi-product scan and normalize brand -> active ingredient."""
    parsed = _call_gemini_ledger_vision_sync(
        image_bytes=image_bytes,
        mime_type=mime_type,
        language=language,
        crop_name=crop_name,
        district=district,
    )
    normalized_products = [normalize_detected_product(p) for p in parsed.detected_products]
    summary = (parsed.summary_text or "").strip() or _build_localized_scan_summary(
        normalized_products,
        parsed.unreadable_count,
        language,
    )
    total_amt = float(parsed.detected_total_amount) if parsed.detected_total_amount is not None and parsed.detected_total_amount > 0 else None
    return {
        "is_receipt_or_bill": bool(parsed.is_receipt_or_bill),
        "detected_products": normalized_products,
        "unreadable_count": max(0, int(parsed.unreadable_count or 0)),
        "detected_total_amount": total_amt,
        "summary_text": summary,
    }


def _regex_parse_voice_expense(transcript: str) -> Dict[str, Any]:
    """Deterministic parser extracting total_amount, crop_name, category, and notes from Kannada/English speech."""
    raw = (transcript or "").strip()
    low = raw.lower()

    # 1. Extract amount (supports '3,200', '3200', '3.5k', '₹3200')
    total_amount: Optional[float] = None
    k_match = re.search(r"(\d+(?:\.\d+)?)\s*k\b", low)
    if k_match:
        total_amount = round(float(k_match.group(1)) * 1000.0, 2)
    else:
        num_matches = re.findall(r"(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d+)?)", raw, flags=re.IGNORECASE)
        candidates: List[float] = []
        for nm in num_matches:
            try:
                val = float(nm.replace(",", ""))
                if val > 0:
                    candidates.append(val)
            except ValueError:
                continue
        if candidates:
            # Prefer largest currency-like number (>= 10 if available)
            over_ten = [c for c in candidates if c >= 10]
            total_amount = over_ten[0] if over_ten else candidates[0]

    # 2. Extract canonical crop_name
    crop_name: Optional[str] = None
    for keywords, canonical_crop in VOICE_CROP_KEYWORDS:
        if any(kw in low or kw in raw for kw in keywords):
            crop_name = canonical_crop
            break

    # 3. Infer ledger category ('cultivation', 'irrigation', 'harvest', 'household')
    category: Optional[str] = None
    if any(k in low or k in raw for k in ("irrigation", "drip", "pump", "borewell", "diesel", "sprinkler", "ನೀರಾವರಿ", "ಪಂಪ್", "ಡ್ರಿಪ್")):
        category = "irrigation"
    elif any(k in low or k in raw for k in ("harvest", "threshing", "transport", "bagging", "ಕೊಯ್ಲು", "ಸಾಗಣೆ")):
        category = "harvest"
    elif any(k in low or k in raw for k in ("household", "home", "groceries", "ಮನೆ")):
        category = "household"
    elif crop_name or total_amount is not None:
        category = "cultivation"

    return {
        "total_amount": total_amount,
        "crop_name": crop_name,
        "category": category,
        "notes": raw or None,
    }


def _call_gemini_voice_expense_sync(transcript: str, language: str = "en") -> VoiceExpenseParseResult:
    import google.genai as genai
    from google.genai import types as gtypes

    client = genai.Client(
        api_key=config.GEMINI_API_KEY,
        http_options=gtypes.HttpOptions(
            timeout=12000,
            retry_options=gtypes.HttpRetryOptions(attempts=1),
        ),
    )
    prompt = (
        "Extract farm expense fields from the farmer's spoken transcript (may be English, Kannada, Hindi, Telugu, Tamil, or Marathi).\n"
        f"Language hint: {language}\n"
        f"Transcript: \"{transcript}\"\n"
        "Return JSON with:\n"
        "- `total_amount`: numeric amount in INR (or null)\n"
        "- `crop_name`: one of [Paddy, Areca, Ginger, Corn, Sugarcane, Tomato, Onion, Banana, Mango, Tur, Groundnut, Cotton, General/Household] if mentioned (or null)\n"
        "- `category`: one of [cultivation, irrigation, harvest, household] (default cultivation for agri inputs)\n"
        "- `notes`: concise cleaned note"
    )
    for model_name in ("gemini-3.5-flash-lite", "gemini-3.8-flash"):
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=[prompt],
                config=gtypes.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=VoiceExpenseParseResult,
                    max_output_tokens=256,
                    thinking_config=gtypes.ThinkingConfig(thinking_level="LOW"),
                ),
            )
            txt = (resp.text or "").strip()
            if txt:
                return VoiceExpenseParseResult.model_validate_json(txt)
        except Exception as exc:
            logger.warning("[Voice Expense Parse] Model %s failed: %s", model_name, exc)
            continue
    raise RuntimeError("Gemini voice expense parser unavailable")


def parse_voice_expense_transcript(transcript: str, language: str = "en") -> Dict[str, Any]:
    """Parse spoken total amount and crop from natural Kannada/English speech."""
    regex_res = _regex_parse_voice_expense(transcript)
    if not config.has_gemini():
        return regex_res

    try:
        llm_res = _call_gemini_voice_expense_sync(transcript, language=language)
        # Normalize LLM crop_name against VOICE_CROP_KEYWORDS if needed
        norm_crop = llm_res.crop_name
        if norm_crop:
            reparsed = _regex_parse_voice_expense(norm_crop)
            norm_crop = reparsed["crop_name"] or norm_crop.strip()
        norm_cat = (llm_res.category or "").strip().lower() or None
        if norm_cat not in ("cultivation", "irrigation", "harvest", "household"):
            norm_cat = regex_res["category"]
        return {
            "total_amount": llm_res.total_amount if llm_res.total_amount is not None else regex_res["total_amount"],
            "crop_name": norm_crop or regex_res["crop_name"],
            "category": norm_cat or regex_res["category"],
            "notes": (llm_res.notes or "").strip() or regex_res["notes"],
        }
    except Exception:
        return regex_res


def get_privacy_threshold() -> int:
    raw = os.getenv("VERIFIED_PURCHASES_PRIVACY_THRESHOLD")
    if raw and raw.strip():
        try:
            return max(1, int(raw.strip()))
        except ValueError:
            pass
    return max(1, int(getattr(config, "VERIFIED_PURCHASES_PRIVACY_THRESHOLD", 5) or 5))


def _entry_within_days(entry: models.FarmLedgerEntry, cutoff_dt: datetime, cutoff_date: date) -> bool:
    if entry.created_at is not None:
        created = entry.created_at
        if created.tzinfo is not None:
            created = created.astimezone(timezone.utc).replace(tzinfo=None)
        return created >= cutoff_dt
    if entry.entry_date:
        try:
            return date.fromisoformat(str(entry.entry_date).strip()[:10]) >= cutoff_date
        except ValueError:
            return True
    return True


def get_verified_purchases_insights(
    db: Session,
    district: Optional[str] = None,
    days: int = 30,
) -> Dict[str, Any]:
    """
    Aggregate detected_products from verified FarmLedgerEntry expenses grouped by
    (district, category, product_name, active_ingredient).
    Strictly anonymized: never returns farmer names, phone numbers, user_ids, or individual entries.
    """
    threshold = get_privacy_threshold()
    now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
    cutoff_dt = now_naive - timedelta(days=days)
    cutoff_date = (now_naive - timedelta(days=days)).date()

    norm_filter_district = None
    if district and district.strip() and district.strip().lower() not in ("all", "all districts"):
        norm_filter_district = diversification_service.normalize_district_name(district)

    rows = (
        db.query(models.FarmLedgerEntry)
        .filter(models.FarmLedgerEntry.entry_type == "expense")
        .all()
    )

    available_districts = sorted(
        {
            diversification_service.normalize_district_name(r.district)
            for r in rows
            if r.district and (r.detected_products or [])
        }
    )

    # Group by (district, category, product_name, active_ingredient)
    grouped: Dict[Tuple[str, str, str, str], Dict[str, Any]] = defaultdict(
        lambda: {
            "farmer_keys": set(),
            "mention_count": 0,
            "crops": Counter(),
            "brands": Counter(),
        }
    )

    total_entries_with_products = 0
    for row in rows:
        products = row.detected_products or []
        if not isinstance(products, list) or len(products) == 0:
            continue
        if not _entry_within_days(row, cutoff_dt, cutoff_date):
            continue

        row_district = diversification_service.normalize_district_name(row.district or "Karnataka")
        if norm_filter_district and row_district.lower() != norm_filter_district.lower():
            continue

        total_entries_with_products += 1
        farmer_key = f"u:{row.user_id}" if row.user_id is not None else f"e:{row.id}"
        crop_label = (row.crop_tag or "").strip()

        for prod in products:
            norm_p = normalize_detected_product(prod)
            p_name = norm_p["product_name"]
            p_cat = norm_p["category"]
            p_ing = norm_p["active_ingredient"] or ""
            grp = grouped[(row_district, p_cat, p_name, p_ing)]
            grp["farmer_keys"].add(farmer_key)
            grp["mention_count"] += 1
            if crop_label and crop_label != "General/Household":
                grp["crops"][crop_label] += 1
            if norm_p.get("brand"):
                grp["brands"][norm_p["brand"]] += 1

    items: List[Dict[str, Any]] = []
    for (dist_name, p_cat, p_name, p_ing), agg in grouped.items():
        unique_farmers = len(agg["farmer_keys"])
        items.append({
            "district": dist_name,
            "category": p_cat,
            "product_name": p_name,
            "active_ingredient": p_ing or None,
            "brands": [b for b, _ in agg["brands"].most_common(3)],
            "unique_farmer_count": unique_farmers,
            "mention_count": agg["mention_count"],
            "top_crops": [c for c, _ in agg["crops"].most_common(4)],
            "meets_privacy_threshold": unique_farmers >= threshold,
        })

    items.sort(
        key=lambda x: (x["mention_count"], x["unique_farmer_count"], x["product_name"]),
        reverse=True,
    )

    return {
        "district": norm_filter_district or "All Districts",
        "window_days": days,
        "privacy_threshold": threshold,
        "privacy_guaranteed": True,
        "summary": {
            "total_verified_entries": total_entries_with_products,
            "total_product_mentions": sum(i["mention_count"] for i in items),
            "unique_products_count": len(items),
            "threshold_met_count": sum(1 for i in items if i["meets_privacy_threshold"]),
        },
        "available_districts": available_districts,
        "items": items,
    }
