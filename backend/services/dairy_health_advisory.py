"""
Pure analytics engine for Dairy Pour Health Advisory & Missed Government Incentive
(Karnataka Ksheera Dhare ₹5/L SNF >= 8.5% scheme).

All functions are side-effect free and work over either SQLAlchemy DairyCollectionLog
ORM objects or plain dicts.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from zoneinfo import ZoneInfo

    IST_TZ = ZoneInfo("Asia/Kolkata")
except Exception:
    IST_TZ = timezone(timedelta(hours=5, minutes=30))

KSHEERA_DHARE_RATE_PER_LITRE: float = 5.0
MIN_INCENTIVE_SNF: float = 8.5
SNF_DROP_TOLERANCE: float = 0.05
YIELD_DROP_TOLERANCE: float = 0.2
YIELD_DROP_PCT_THRESHOLD: float = 10.0


def _today_ist() -> date:
    return datetime.now(IST_TZ).date()


def _get_field(record: Any, *names: str, default: Any = None) -> Any:
    if isinstance(record, dict):
        for name in names:
            if name in record and record[name] is not None:
                return record[name]
        return default
    for name in names:
        val = getattr(record, name, None)
        if val is not None:
            return val
    return default


def _extract_verified_pour(record: Any) -> Optional[Dict[str, Any]]:
    """Normalize a pour ORM object or dict; skip explicitly unverified/unlocked pours."""
    is_locked = _get_field(record, "is_locked", default=None)
    if is_locked is False:
        return None
    confirmed = _get_field(record, "confirmed", default=None)
    if confirmed is False:
        return None

    raw_date = _get_field(record, "pour_date", "collection_date")
    if not raw_date:
        return None
    raw_date_str = str(raw_date).strip()
    pour_date = raw_date_str[:10]
    if len(pour_date) != 10:
        return None

    raw_ts = _get_field(record, "poured_at", "timestamp", default=None)
    if raw_ts is None and len(raw_date_str) > 10:
        raw_ts = raw_date_str
    raw_ts_str = str(raw_ts).strip() if raw_ts is not None else ""

    raw_shift = str(_get_field(record, "shift", default="AM") or "AM").strip().upper()
    shift = raw_shift if raw_shift in ("AM", "PM") else raw_shift

    litres = float(_get_field(record, "litres", default=0.0) or 0.0)
    snf_pct = float(_get_field(record, "snf_pct", "snf", default=0.0) or 0.0)
    fat_pct = float(_get_field(record, "fat_pct", "fat", default=0.0) or 0.0)
    pour_id = _get_field(record, "id", "pour_id", default=None)
    farmer_id = _get_field(record, "farmer_id", default=None)

    return {
        "id": pour_id,
        "farmer_id": str(farmer_id).strip().upper() if farmer_id else None,
        "pour_date": pour_date,
        "shift": shift,
        "litres": round(litres, 4),
        "snf_pct": round(snf_pct, 4),
        "fat_pct": round(fat_pct, 4),
        "_raw_ts": raw_ts_str,
    }


def _shift_sort_key(shift: str) -> int:
    if shift == "AM":
        return 0
    if shift == "PM":
        return 1
    return 2


def normalize_and_sort_pours(pours: Sequence[Any]) -> List[Dict[str, Any]]:
    """Filter verified pours and order chronologically by pour_date and intra-day sequence."""
    by_date: Dict[str, List[Dict[str, Any]]] = {}
    for seq_idx, item in enumerate(pours or ()):
        extracted = _extract_verified_pour(item)
        if extracted is not None:
            extracted["_seq_idx"] = seq_idx
            by_date.setdefault(extracted["pour_date"], []).append(extracted)

    ordered: List[Dict[str, Any]] = []
    for pour_date in sorted(by_date.keys()):
        day_pours = by_date[pour_date]
        distinct_shifts = {p["shift"] for p in day_pours}
        has_explicit_ts = any(p["_raw_ts"] for p in day_pours)
        if len(day_pours) <= 2 and len(distinct_shifts) == len(day_pours) and not has_explicit_ts:
            day_pours.sort(
                key=lambda p: (
                    _shift_sort_key(p["shift"]),
                    int(p["id"]) if p.get("id") is not None else p["_seq_idx"],
                    p["_seq_idx"],
                )
            )
        else:
            day_pours.sort(
                key=lambda p: (
                    p["_raw_ts"],
                    int(p["id"]) if p.get("id") is not None else p["_seq_idx"],
                    p["_seq_idx"],
                )
            )
        for p in day_pours:
            p.pop("_raw_ts", None)
            p.pop("_seq_idx", None)
            ordered.append(p)
    return ordered


def aggregate_daily_pours(pours: Sequence[Any]) -> List[Dict[str, Any]]:
    """
    Group verified pours by pour_date into daily_litres, weighted_snf,
    weighted_fat, and shift_count (distinct shifts logged on that date).
    """
    sorted_pours = normalize_and_sort_pours(pours)
    by_date: Dict[str, List[Dict[str, Any]]] = {}
    for p in sorted_pours:
        by_date.setdefault(p["pour_date"], []).append(p)

    daily: List[Dict[str, Any]] = []
    for pour_date in sorted(by_date.keys()):
        day_pours = by_date[pour_date]
        total_litres = sum(p["litres"] for p in day_pours)
        if total_litres > 0:
            weighted_snf = sum(p["litres"] * p["snf_pct"] for p in day_pours) / total_litres
            weighted_fat = sum(p["litres"] * p["fat_pct"] for p in day_pours) / total_litres
        else:
            weighted_snf = sum(p["snf_pct"] for p in day_pours) / len(day_pours)
            weighted_fat = sum(p["fat_pct"] for p in day_pours) / len(day_pours)

        shifts = sorted({p["shift"] for p in day_pours}, key=_shift_sort_key)
        daily.append({
            "pour_date": pour_date,
            "daily_litres": round(total_litres, 2),
            "weighted_snf": round(weighted_snf, 3),
            "weighted_fat": round(weighted_fat, 3),
            "shift_count": len(shifts),
            "shifts": shifts,
            "pour_count": len(day_pours),
        })
    return daily


def _compute_decline_streak(
    daily_series: List[Dict[str, Any]],
    metric_key: str,
    tolerance: float,
) -> int:
    """
    Count consecutive trailing days where metric_key dropped beyond sensor tolerance:
    round(next - prev, 4) < -tolerance.
    """
    if len(daily_series) < 2:
        return 0
    streak = 0
    for idx in range(len(daily_series) - 1, 0, -1):
        curr_val = float(daily_series[idx][metric_key])
        prev_val = float(daily_series[idx - 1][metric_key])
        delta = round(curr_val - prev_val, 4)
        if delta < -tolerance:
            streak += 1
        else:
            break
    return streak


def _build_advisory_guidance(
    alert_type: str,
    severity: str,
    yield_decline_days: int,
    snf_decline_days: int,
    latest_daily_litres: Optional[float],
    latest_snf: Optional[float],
) -> Dict[str, Any]:
    suspected_causes = [
        {
            "code": "subclinical_mastitis",
            "title": "Subclinical Mastitis (Udder Inflammation)",
            "title_kn": "ರಹಸ್ಯ ಕೆಚ್ಚಲು ಬಾವು (Subclinical Mastitis)",
            "detail": "Reduces lactose synthesis (SNF %) and milk letdown without visible swelling.",
        },
        {
            "code": "energy_protein_deficit",
            "title": "Energy / Protein Deficit in Ration",
            "title_kn": "ಆಹಾರದಲ್ಲಿ ಶಕ್ತಿ ಮತ್ತು ಪ್ರೋಟೀನ್ ಕೊರತೆ",
            "detail": "Negative energy balance or insufficient bypass protein directly lowers SNF below 8.5% and daily yield.",
        },
        {
            "code": "heat_stress",
            "title": "Heat Stress & Dehydration",
            "title_kn": "ಬಿಸಿಲಿನ ಒತ್ತಡ ಮತ್ತು ನೀರಿನ ಕೊರತೆ",
            "detail": "Lowers dry-matter intake and rumination, cutting both milk volume and solids.",
        },
        {
            "code": "parasitic_load",
            "title": "Internal Parasitic Load / Liver Fluke",
            "title_kn": "ಹೊಟ್ಟೆ ಹುಳು / ಪರಾವಲಂಬಿ ಬಾಧೆ",
            "detail": "Chronic nutrient drain depresses body condition, Fat/SNF, and persistency.",
        },
    ]

    immediate_checks = [
        {
            "code": "cmt_mastitis_check",
            "title": "CMT Mastitis Check on All 4 Quarters",
            "title_kn": "ನಾಲ್ಕೂ ಮೊಲೆಗಳಿಗೆ CMT ಕೆಚ್ಚಲು ಬಾವು ಪರೀಕ್ಷೆ",
            "detail": "Run California Mastitis Test (CMT) and strip-cup check for flakes, clots, or salty milk.",
        },
        {
            "code": "temp_rumination_check",
            "title": "Body Temperature & Rumination Check",
            "title_kn": "ಜ್ವರ ಮತ್ತು ಮೆಲುಕು ಹಾಕುವಿಕೆ ಪರಿಶೀಲನೆ",
            "detail": "Check rectal temperature (normal ~101.5°F), appetite, and rumination (45-60 chews/bolus).",
        },
        {
            "code": "deworming_water_check",
            "title": "Deworming Schedule & Clean Water Check",
            "title_kn": "ಜಂತುಹುಳು ನಿವಾರಣೆ ಮತ್ತು ಶುದ್ಧ ಕುಡಿಯುವ ನೀರು",
            "detail": "Verify deworming within last 90 days and provide ad-libitum cool clean drinking water.",
        },
        {
            "code": "vet_helpline_1962",
            "title": "Call Pashu Helpline 1962 / Local Vet",
            "title_kn": "ಪಶು ಸಹಾಯವಾಣಿ 1962 ಅಥವಾ ಪಶುವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ",
            "detail": "Consult veterinarian promptly if fever, udder heat, or 4+ day critical drop is seen.",
        },
    ]

    supplement_recommendations = [
        {
            "priority": 1,
            "code": "bypass_protein",
            "title": "Bypass Protein Supplement",
            "title_kn": "ಬೈಪಾಸ್ ಪ್ರೋಟೀನ್ ಪೂರಕ (Bypass Protein)",
            "dosage": "1 kg/day top feed or 25% bypass-protein cattle feed at 4-5 kg/day",
            "benefit": "Directly lifts SNF % and milk yield by supplying rumen-undegradable amino acids.",
        },
        {
            "priority": 2,
            "code": "chelated_mineral_mixture",
            "title": "Chelated / Area-Specific Mineral Mixture",
            "title_kn": "ಚೀಲೇಟೆಡ್ / ಪ್ರದೇಶ-ನಿರ್ದಿಷ್ಟ ಖನಿಜ ಮಿಶ್ರಣ (50 ಗ್ರಾಂ/ದಿನ)",
            "dosage": "50 g/day mixed in concentrate",
            "benefit": "Supports udder immunity, mastitis recovery, and milk solids synthesis.",
        },
        {
            "priority": 3,
            "code": "bypass_fat",
            "title": "Bypass Fat Supplement",
            "title_kn": "ಬೈಪಾಸ್ ಕೊಬ್ಬು (Bypass Fat) 100-150 ಗ್ರಾಂ/ದಿನ",
            "dosage": "100-150 g/day for high-yielding cows in early lactation",
            "benefit": "Fixes negative energy deficit without disturbing rumen fermentation.",
        },
        {
            "priority": 4,
            "code": "energy_concentrate_rumen_buffer",
            "title": "Energy-Rich Concentrate + Rumen Buffer & Clean Water",
            "title_kn": "ಶಕ್ತಿ-ಭರಿತ ದಾಣಿ + ರೂಮೆನ್ ಬಫರ್ ಮತ್ತು ಶುದ್ಧ ನೀರು",
            "dosage": "Crushed maize/grain + sodium bicarbonate (50 g/day) / live yeast + clean drinking water",
            "benefit": "Stabilizes rumen pH, boosts microbial protein, and restores SNF & volume.",
        },
    ]

    streak_bits = []
    if yield_decline_days >= 3:
        streak_bits.append(f"{yield_decline_days}-day yield drop")
    if snf_decline_days >= 3:
        streak_bits.append(f"{snf_decline_days}-day SNF drop")
    trend_desc = " & ".join(streak_bits) if streak_bits else "decline"
    snf_note = f" (latest SNF {latest_snf:.2f}%)" if latest_snf is not None else ""
    lit_note = f" (latest {latest_daily_litres:.1f} L/day)" if latest_daily_litres is not None else ""
    sev_label = "CRITICAL" if severity == "critical" else "WARNING"

    summary_en = (
        f"{sev_label}: Continuous {trend_desc} detected{lit_note}{snf_note}. "
        "Do CMT mastitis check & call 1962 vet if feverish. "
        "Start Bypass Protein (1 kg/day), Chelated Mineral Mixture (50 g/day), "
        "Bypass Fat (100-150 g/day) & crushed maize + rumen buffer."
    )

    kn_parts = []
    if yield_decline_days >= 3:
        kn_parts.append(f"{yield_decline_days} ದಿನಗಳ ಹಾಲಿನ ಇಳುವರಿ ಇಳಿಕೆ")
    if snf_decline_days >= 3:
        kn_parts.append(f"{snf_decline_days} ದಿನಗಳ SNF ಇಳಿಕೆ")
    kn_trend = " ಮತ್ತು ".join(kn_parts) if kn_parts else "ಇಳಿಕೆ"
    kn_sev = "ತೀವ್ರ ಎಚ್ಚರಿಕೆ" if severity == "critical" else "ಎಚ್ಚರಿಕೆ"

    summary_kn = (
        f"{kn_sev}: ಸತತ {kn_trend} ಕಂಡುಬಂದಿದೆ. "
        "CMT ಕೆಚ್ಚಲು ಬಾವು ಪರೀಕ್ಷೆ ಮಾಡಿ ಮತ್ತು ಅಗತ್ಯವಿದ್ದರೆ 1962 ಪಶುವೈದ್ಯರಿಗೆ ಕರೆ ಮಾಡಿ. "
        "ಬೈಪಾಸ್ ಪ್ರೋಟೀನ್ (1 ಕೆಜಿ/ದಿನ), ಖನಿಜ ಮಿಶ್ರಣ (50 ಗ್ರಾಂ/ದಿನ), ಬೈಪಾಸ್ ಕೊಬ್ಬು ಮತ್ತು ದಾಣಿ-ರೂಮೆನ್ ಬಫರ್ ನೀಡಿ."
    )

    return {
        "suspected_causes": suspected_causes,
        "immediate_checks": immediate_checks,
        "supplement_recommendations": supplement_recommendations,
        "summary_en": summary_en,
        "summary_kn": summary_kn,
    }


def analyze_dairy_health(pours: Sequence[Any]) -> Dict[str, Any]:
    """
    Detect 3-4 day continuous yield and/or SNF declines over a member's verified pours
    with partial-day guard for 2-shift/day members.
    """
    daily = aggregate_daily_pours(pours)
    if not daily:
        return {
            "has_health_alert": False,
            "severity": "none",
            "alert_type": None,
            "yield_decline_days": 0,
            "snf_decline_days": 0,
            "partial_day_excluded": False,
            "partial_day_date": None,
            "latest_pour_date": None,
            "latest_daily_litres": None,
            "latest_weighted_snf": None,
            "latest_weighted_fat": None,
            "days_analyzed": 0,
            "daily_series": [],
            "suspected_causes": [],
            "immediate_checks": [],
            "supplement_recommendations": [],
            "summary_en": "No verified milk pours recorded yet to evaluate herd health trends.",
            "summary_kn": "ಪಶು ಆರೋಗ್ಯ ವಿಶ್ಲೇಷಣೆಗೆ ಇನ್ನೂ ದೃಢೀಕೃತ ಹಾಲಿನ ದಾಖಲೆಗಳು ಲಭ್ಯವಿಲ್ಲ.",
        }

    partial_day_excluded = False
    partial_day_date: Optional[str] = None
    if len(daily) >= 2:
        prior_days = daily[:-1]
        two_shift_prior = sum(1 for d in prior_days if d["shift_count"] >= 2)
        normally_two_shifts = two_shift_prior >= 1 and (two_shift_prior / len(prior_days)) >= 0.5
        if normally_two_shifts and daily[-1]["shift_count"] < 2:
            partial_day_excluded = True
            partial_day_date = daily[-1]["pour_date"]

    yield_series = daily[:-1] if partial_day_excluded else daily
    snf_series = daily

    yield_decline_days = _compute_decline_streak(yield_series, "daily_litres", YIELD_DROP_TOLERANCE)
    snf_decline_days = _compute_decline_streak(snf_series, "weighted_snf", SNF_DROP_TOLERANCE)

    latest_day = daily[-1]
    latest_complete_day = yield_series[-1] if yield_series else latest_day
    latest_snf = float(latest_day["weighted_snf"])
    latest_daily_litres = float(latest_complete_day["daily_litres"])

    has_health_alert = yield_decline_days >= 3 or snf_decline_days >= 3
    if not has_health_alert:
        severity = "none"
        alert_type = None
        if partial_day_excluded:
            summary_en = (
                f"Milk yield and SNF are stable. Today's ({partial_day_date}) single-shift pour "
                "is excluded from yield-trend checks until PM shift is logged."
            )
            summary_kn = (
                f"ಹಾಲಿನ ಇಳುವರಿ ಮತ್ತು SNF ಸ್ಥಿರವಾಗಿದೆ. ಇಂದಿನ ({partial_day_date}) ಒಂದು ಪಾಳಿಯ ದಾಖಲೆ "
                "ಸಂಜೆ ಪಾಳಿಯ ನಂತರ ಪೂರ್ಣಗೊಳ್ಳುತ್ತದೆ."
            )
        else:
            summary_en = "Milk yield and SNF are stable. Continue balanced cattle feed, mineral mixture, and clean water."
            summary_kn = "ಹಾಲಿನ ಇಳುವರಿ ಮತ್ತು SNF ಸ್ಥಿರವಾಗಿದೆ. ಸಮತೋಲಿತ ಪಶು ಆಹಾರ, ಖನಿಜ ಮಿಶ್ರಣ ಮತ್ತು ಶುದ್ಧ ನೀರನ್ನು ಮುಂದುವರಿಸಿ."
        guidance = {
            "suspected_causes": [],
            "immediate_checks": [],
            "supplement_recommendations": [],
            "summary_en": summary_en,
            "summary_kn": summary_kn,
        }
    else:
        if (
            yield_decline_days >= 4
            or snf_decline_days >= 4
            or (yield_decline_days >= 3 and snf_decline_days >= 3 and latest_snf < MIN_INCENTIVE_SNF)
        ):
            severity = "critical"
        else:
            severity = "warning"

        if yield_decline_days >= 3 and snf_decline_days >= 3:
            alert_type = "both_yield_and_snf"
        elif snf_decline_days >= 3:
            alert_type = "snf_drop"
        else:
            alert_type = "yield_drop"

        guidance = _build_advisory_guidance(
            alert_type=alert_type,
            severity=severity,
            yield_decline_days=yield_decline_days,
            snf_decline_days=snf_decline_days,
            latest_daily_litres=latest_daily_litres,
            latest_snf=latest_snf,
        )

    return {
        "has_health_alert": has_health_alert,
        "severity": severity,
        "alert_type": alert_type,
        "yield_decline_days": yield_decline_days,
        "snf_decline_days": snf_decline_days,
        "partial_day_excluded": partial_day_excluded,
        "partial_day_date": partial_day_date,
        "latest_pour_date": latest_day["pour_date"],
        "latest_daily_litres": round(latest_daily_litres, 2),
        "latest_weighted_snf": round(latest_snf, 2),
        "latest_weighted_fat": round(float(latest_day["weighted_fat"]), 2),
        "days_analyzed": len(daily),
        "daily_series": daily[-14:],
        **guidance,
    }


def compute_pour_incentive_status(litres: float, snf_pct: float) -> Tuple[bool, float]:
    """Return (incentive_eligible, missed_incentive_rs) for a single pour."""
    eligible = float(snf_pct) >= MIN_INCENTIVE_SNF
    missed = 0.0 if eligible else round(float(litres) * KSHEERA_DHARE_RATE_PER_LITRE, 2)
    return eligible, missed


def _summarize_incentive_window(window_pours: List[Dict[str, Any]]) -> Dict[str, Any]:
    eligible_litres = round(
        sum(p["litres"] for p in window_pours if p["snf_pct"] >= MIN_INCENTIVE_SNF),
        2,
    )
    earned_incentive_rs = round(eligible_litres * KSHEERA_DHARE_RATE_PER_LITRE, 2)

    low_snf_pours = [p for p in window_pours if p["snf_pct"] < MIN_INCENTIVE_SNF]
    low_snf_litres = round(sum(p["litres"] for p in low_snf_pours), 2)
    low_snf_pour_count = len(low_snf_pours)
    missed_incentive_rs = round(low_snf_litres * KSHEERA_DHARE_RATE_PER_LITRE, 2)
    low_snf_pour_ids = [p["id"] for p in low_snf_pours if p.get("id") is not None]

    if low_snf_pour_count > 0 and window_pours:
        distinct_dates = sorted({p["pour_date"] for p in window_pours})
        try:
            span_days = (date.fromisoformat(distinct_dates[-1]) - date.fromisoformat(distinct_dates[0])).days + 1
        except ValueError:
            span_days = len(distinct_dates)
        observed_days = min(30, max(1, len(distinct_dates), span_days))
        projected_monthly_missed_rs = round((missed_incentive_rs / observed_days) * 30.0, 2)
    else:
        projected_monthly_missed_rs = 0.0

    return {
        "eligible_litres": eligible_litres,
        "earned_incentive_rs": earned_incentive_rs,
        "low_snf_litres": low_snf_litres,
        "low_snf_pour_count": low_snf_pour_count,
        "missed_incentive_rs": missed_incentive_rs,
        "projected_monthly_missed_rs": projected_monthly_missed_rs,
        "low_snf_pour_ids": low_snf_pour_ids,
    }


def _format_pct(val: Optional[float]) -> str:
    if val is None:
        return "0.0"
    if round(val, 1) == round(val, 2):
        return f"{val:.1f}"
    return f"{val:.2f}"


_SUPPORTED_ALERT_LANGS = ("en", "kn", "hi", "te", "ta", "mr")

_LANG_ALIASES: Dict[str, str] = {
    "en": "en",
    "english": "en",
    "eng": "en",
    "kn": "kn",
    "kannada": "kn",
    "kanada": "kn",
    "kannad": "kn",
    "ಕನ್ನಡ": "kn",
    "hi": "hi",
    "hindi": "hi",
    "hindhi": "hi",
    "हिन्दी": "hi",
    "हिंदी": "hi",
    "te": "te",
    "telugu": "te",
    "telgu": "te",
    "telagu": "te",
    "తెలుగు": "te",
    "ta": "ta",
    "tamil": "ta",
    "tamizh": "ta",
    "thamil": "ta",
    "தமிழ்": "ta",
    "mr": "mr",
    "marathi": "mr",
    "marati": "mr",
    "मराठी": "mr",
}


def _normalize_lang(lang: Optional[str]) -> str:
    """Normalize language codes/names (e.g. 'kn-IN', 'Kannada') to en/kn/hi/te/ta/mr, defaulting to 'en'."""
    if not lang:
        return "en"
    cleaned = str(lang).strip().lower()
    if not cleaned:
        return "en"
    if cleaned in _LANG_ALIASES:
        return _LANG_ALIASES[cleaned]
    short = cleaned.replace("_", "-").split("-")[0]
    if short in _SUPPORTED_ALERT_LANGS:
        return short
    return _LANG_ALIASES.get(short, "en")


_SNF_HEALTH_CHECKS: Dict[str, List[str]] = {
    "en": [
        "Subclinical mastitis & udder check: Perform a California Mastitis Test (CMT) on all 4 quarters and check for watery, clotted, or salty milk.",
        "Deworming status: Verify internal parasite / liver fluke deworming was completed within the last 90 days.",
        "Heat stress & water intake: Ensure cool, clean drinking water ad-libitum (70–90 L/day), shade, and shed ventilation to prevent feed-intake drops.",
        "Veterinary consultation: Call Pashu Sanjeevini Helpline 1962 or your local vet promptly if SNF stays below 8.5% for 3+ continuous days or yield keeps falling.",
    ],
    "kn": [
        "ರಹಸ್ಯ ಕೆಚ್ಚಲು ಬಾವು ಮತ್ತು ಕೆಚ್ಚಲು ಪರೀಕ್ಷೆ: ನಾಲ್ಕೂ ಮೊಲೆಗಳಿಗೆ California Mastitis Test (CMT) ಪರೀಕ್ಷೆ ಮಾಡಿ; ಹಾಲು ನೀರಾಗಿದೆಯೇ, ಹೆಪ್ಪುಗಟ್ಟಿದೆಯೇ ಅಥವಾ ಉಪ್ಪಾಗಿದೆಯೇ ಎಂದು ಪರಿಶೀಲಿಸಿ.",
        "ಜಂತುಹುಳು ನಿವಾರಣೆ ಪರಿಶೀಲನೆ: ಕಳೆದ 90 ದಿನಗಳಲ್ಲಿ ಹೊಟ್ಟೆ ಹುಳು / ಲಿವರ್ ಫ್ಲೂಕ್ ಜಂತುಹುಳು ಔಷಧಿ ನೀಡಲಾಗಿದೆಯೇ ಎಂಬುದನ್ನು ಖಚಿತಪಡಿಸಿಕೊಳ್ಳಿ.",
        "ಬಿಸಿಲಿನ ಒತ್ತಡ ಮತ್ತು ಕುಡಿಯುವ ನೀರು: ಮೇವು ಸೇವನೆ ಕಡಿಮೆಯಾಗದಂತೆ ದಿನಕ್ಕೆ 70–90 L ತಂಪಾದ ಶುದ್ಧ ನೀರು, ನೆರಳು ಮತ್ತು ಕೊಟ್ಟಿಗೆಯಲ್ಲಿ ಉತ್ತಮ ಗಾಳಿ-ಬೆಳಕು ಇರುವಂತೆ ನೋಡಿಕೊಳ್ಳಿ.",
        "ಪಶುವೈದ್ಯರ ಸಲಹೆ: ಸತತ 3+ ದಿನಗಳವರೆಗೆ SNF 8.5% ಕ್ಕಿಂತ ಕಡಿಮೆಯಿದ್ದರೆ ಅಥವಾ ಹಾಲಿನ ಇಳುವರಿ ಇಳಿಯುತ್ತಿದ್ದರೆ ತಕ್ಷಣ ಪಶು ಸಂಜೀವಿನಿ ಸಹಾಯವಾಣಿ 1962 ಅಥವಾ ಸ್ಥಳೀಯ ಪಶುವೈದ್ಯರಿಗೆ ಕರೆ ಮಾಡಿ.",
    ],
    "hi": [
        "सबक्लिनिकल थनैला (Mastitis) और अयन की जांच: चारों थनों पर California Mastitis Test (CMT) करें और जांचें कि दूध पतला, थक्केदार या नमकीन तो नहीं है।",
        "कृमिनाशक (डीवर्मिंग) स्थिति: सुनिश्चित करें कि पिछले 90 दिनों के भीतर पेट के कीड़ों और लिवर फ्लूक की दवा दी गई है।",
        "गर्मी का तनाव और पानी: चारे की खपत कम न हो इसके लिए पशु को दिन भर 70–90 L ठंडा व साफ पीने का पानी, छाया और शेड में अच्छी हवा दें।",
        "पशु चिकित्सक से परामर्श: यदि लगातार 3+ दिनों तक SNF 8.5% से कम रहे या दूध उत्पादन लगातार घट रहा हो, तो तुरंत पशु संजीवनी हेल्पलाइन 1962 या नजदीकी पशु डॉक्टर को कॉल करें।",
    ],
    "te": [
        "రహస్య పొదుగు వాపు (Mastitis) పరీక్ష: నాలుగు చనులకు California Mastitis Test (CMT) చేసి, పాలు నీళ్లలా, గడ్డలుగా లేదా ఉప్పగా ఉన్నాయో లేదో తనిఖీ చేయండి.",
        "నట్టల నివారణ (డీవార్మింగ్) స్థితి: గత 90 రోజులలోపు కడుపులోని పురుగులు / లివర్ ఫ్లూక్ నట్టల మందు వేయించారా అని నిర్ధారించుకోండి.",
        "వేడి ఒత్తిడి మరియు తాగునీరు: మేత తగ్గకుండా ఉండటానికి రోజూ 70–90 L చల్లని శుభ్రమైన తాగునీరు, నీడ మరియు పశువుల పాకలో మంచి గాలి ప్రసరణ ఉండేలా చూడండి.",
        "పశువైద్య సంప్రదింపు: వరుసగా 3+ రోజులు SNF 8.5% కంటే తక్కువగా ఉన్నా లేదా పాల దిగుబడి తగ్గుతున్నా వెంటనే పశు సంజీవని హెల్ప్‌లైన్ 1962 కు లేదా స్థానిక పశువైద్యుడికి కాల్ చేయండి.",
    ],
    "ta": [
        "மறைமுக மடிவீக்கப் பரிசோதனை (Mastitis): நான்கு காம்புகளிலும் California Mastitis Test (CMT) செய்து, பால் நீர்த்தோ, கட்டியாகவோ அல்லது உப்பாகவோ உள்ளதா எனச் சோதிக்கவும்.",
        "குடற்புழு நீக்க நிலை: கடந்த 90 நாட்களுக்குள் குடற்புழு மற்றும் கல்லீரல் புழு நீக்க மருந்து (Deworming) கொடுக்கப்பட்டுள்ளதா என்பதை உறுதிப்படுத்தவும்.",
        "வெப்ப அழுத்தம் மற்றும் குடிநீர்: தீவனம் உண்பது குறையாமல் இருக்க தினமும் 70–90 L குளிர்ந்த சுத்தமான குடிநீர், நிழல் மற்றும் கொட்டகையில் நல்ல காற்றோட்டம் கிடைக்கச் செய்யவும்.",
        "கால்நடை மருத்துவர் ஆலோசனை: தொடர்ந்து 3+ நாட்களுக்கு SNF 8.5% க்குக் கீழ் இருந்தால் அல்லது பால் அளவு குறைந்துகொண்டே இருந்தால் உடனே பசு சஞ்சீவனி உதவி எண் 1962 அல்லது உள்ளூர் கால்நடை மருத்துவரை அழைக்கவும்.",
    ],
    "mr": [
        "सुप्त कासदाह (Mastitis) व कासेची तपासणी: चारही सडांवर California Mastitis Test (CMT) करा आणि दूध पाणचट, गुठळ्यांचे किंवा खारट आहे का ते तपासा.",
        "जंतनाशक (डीवर्मिंग) स्थिती: गेल्या 90 दिवसांत पोटातील जंत व लिव्हर फ्लूकसाठी जंतनाशक औषध दिले असल्याची खात्री करा.",
        "उष्णतेचा ताण व पिण्याचे पाणी: चारा खाणे कमी होऊ नये म्हणून जनावरांना दररोज 70–90 L थंड व स्वच्छ पिण्याचे पाणी, सावली आणि गोठ्यात चांगली हवा खेळती ठेवा.",
        "पशुवैद्यकीय सल्ला: सलग 3+ दिवसांपासून SNF 8.5% पेक्षा कमी राहिल्यास किंवा दूध उत्पादन सतत घटत असल्यास त्वरित पशु संजीवनी हेल्पलाइन 1962 किंवा स्थानिक पशुवैद्यकांना संपर्क साधा.",
    ],
}

_SNF_NUTRITION_PLAN: Dict[str, List[Dict[str, str]]] = {
    "en": [
        {
            "nutrient": "Energy (TDN)",
            "supplements": "Crushed maize grain + balanced compound cattle feed (e.g., KMF Nandini Gold / Bypass feed)",
            "dosage_hint": "1–1.5 kg crushed maize/day + 400 g compound feed per litre of milk",
        },
        {
            "nutrient": "Protein (Bypass Protein & DCP)",
            "supplements": "NDDB Samvriddhi SNF booster, bypass protein feed, cottonseed/groundnut oilcake + green leguminous fodder (Lucerne / Berseem)",
            "dosage_hint": "250 g/day Samvriddhi or 0.5–1 kg oilcake",
        },
        {
            "nutrient": "Minerals & Vitamins",
            "supplements": "Area-Specific Mineral Mixture (ASMM, e.g., KMF Nandini Mineral Mixture / chelated Ca, P, Zn, Cu, Vit D3) + UMMB (Urea-Molasses-Mineral Block) lick",
            "dosage_hint": "50 g/day mineral mix",
        },
        {
            "nutrient": "Rumen Buffer & Probiotics",
            "supplements": "Yeast culture / probiotics + Sodium Bicarbonate buffer (under vet advice)",
            "dosage_hint": "10–20 g yeast + 50 g soda bicarb/day for rumen pH & SNF recovery",
        },
    ],
    "kn": [
        {
            "nutrient": "ಶಕ್ತಿ (Energy / TDN)",
            "supplements": "ನಚ್ಚು ಮಾಡಿದ ಮೆಕ್ಕೆಜೋಳ + ಸಮತೋಲಿತ ಸಂಯುಕ್ತ ಪಶು ಆಹಾರ (ಉದಾ., KMF Nandini Gold / ಬೈಪಾಸ್ ಫೀಡ್)",
            "dosage_hint": "ದಿನಕ್ಕೆ 1–1.5 kg ಮೆಕ್ಕೆಜೋಳ ನಚ್ಚು + ಪ್ರತಿ ಲೀಟರ್ ಹಾಲಿಗೆ 400 g ಪಶು ಆಹಾರ",
        },
        {
            "nutrient": "ಪ್ರೋಟೀನ್ (ಬೈಪಾಸ್ ಪ್ರೋಟೀನ್ ಮತ್ತು DCP)",
            "supplements": "NDDB Samvriddhi SNF ಬೂಸ್ಟರ್, ಬೈಪಾಸ್ ಪ್ರೋಟೀನ್ ಆಹಾರ, ಹತ್ತಿಬೀಜ/ಶೇಂಗಾ ಹಿಂಡಿ + ಹಸಿರು ದ್ವಿದಳ ಮೇವು (ಲೂಸರ್ನ್ / ಬರ್ಸೀಮ್)",
            "dosage_hint": "ದಿನಕ್ಕೆ 250 g NDDB Samvriddhi ಅಥವಾ 0.5–1 kg ಹಿಂಡಿ",
        },
        {
            "nutrient": "ಖನಿಜಗಳು ಮತ್ತು ವಿಟಮಿನ್‌ಗಳು",
            "supplements": "ಪ್ರದೇಶ-ನಿರ್ದಿಷ್ಟ ಖನಿಜ ಮಿಶ್ರಣ (ASMM, ಉದಾ., KMF Nandini ಖನಿಜ ಮಿಶ್ರಣ / ಚೀಲೇಟೆಡ್ Ca, P, Zn, Cu, Vit D3) + UMMB ಖನಿಜ ಇಟ್ಟಿಗೆ (ಲಿಕ್)",
            "dosage_hint": "ದಿನಕ್ಕೆ 50 g ಖನಿಜ ಮಿಶ್ರಣ",
        },
        {
            "nutrient": "ರೂಮೆನ್ ಬಫರ್ ಮತ್ತು ಪ್ರೋಬಯಾಟಿಕ್ಸ್",
            "supplements": "ಯೀಸ್ಟ್ ಕಲ್ಚರ್ / ಪ್ರೋಬಯಾಟಿಕ್ಸ್ + ಸೋಡಿಯಂ ಬೈಕಾರ್ಬನೇಟ್ ಬಫರ್ (ಪಶುವೈದ್ಯರ ಸಲಹೆಯಂತೆ)",
            "dosage_hint": "ರೂಮೆನ್ pH ಮತ್ತು SNF ಸುಧಾರಣೆಗೆ ದಿನಕ್ಕೆ 10–20 g ಯೀಸ್ಟ್ + 50 g ಸೋಡಾ ಬೈಕಾರ್ಬ್",
        },
    ],
    "hi": [
        {
            "nutrient": "ऊर्जा (Energy / TDN)",
            "supplements": "दला हुआ मक्का दाना + संतुलित मिश्रित पशु आहार (जैसे KMF Nandini Gold / बाईपास फीड)",
            "dosage_hint": "1–1.5 kg दला मक्का प्रतिदिन + प्रति लीटर दूध के लिए 400 g दाना मिश्रण",
        },
        {
            "nutrient": "प्रोटीन (बाईपास प्रोटीन और DCP)",
            "supplements": "NDDB Samvriddhi SNF बूस्टर, बाईपास प्रोटीन आहार, बिनौला/मूंगफली खली + हरा दलहनी चारा (लूसर्न / बरसीम)",
            "dosage_hint": "250 g प्रतिदिन NDDB Samvriddhi या 0.5–1 kg खली",
        },
        {
            "nutrient": "खनिज और विटामिन (Minerals & Vitamins)",
            "supplements": "क्षेत्र-विशिष्ट खनिज मिश्रण (ASMM, जैसे KMF Nandini मिनरल मिक्सचर / चीलेटेड Ca, P, Zn, Cu, Vit D3) + UMMB खनिज ईंट चाटने के लिए",
            "dosage_hint": "50 g प्रतिदिन खनिज मिश्रण",
        },
        {
            "nutrient": "रूमेन बफर और प्रोबायोटिक्स",
            "supplements": "यीस्ट कल्चर / प्रोबायोटिक्स + सोडियम बाइकार्बोनेट बफर (पशु चिकित्सक की सलाह से)",
            "dosage_hint": "रूमेन pH व SNF सुधार के लिए 10–20 g यीस्ट + 50 g सोडा बाईकार्ब प्रतिदिन",
        },
    ],
    "te": [
        {
            "nutrient": "శక్తి (Energy / TDN)",
            "supplements": "దంచిన మొక్కజొన్న గింజలు + సమతుల్య దాణా (ఉదా., KMF Nandini Gold / బైపాస్ ఫీడ్)",
            "dosage_hint": "రోజుకు 1–1.5 kg దంచిన మొక్కజొన్న + లీటరు పాలకు 400 g సమతుల్య దాణా",
        },
        {
            "nutrient": "ప్రోటీన్ (బైపాస్ ప్రోటీన్ & DCP)",
            "supplements": "NDDB Samvriddhi SNF బూస్టర్, బైపాస్ ప్రోటీన్ దాణా, పత్తిగింజ/వేరుశనగ చెక్క + పచ్చి పప్పుజాతి మేత (లూసర్న్ / బెర్సీమ్)",
            "dosage_hint": "రోజుకు 250 g NDDB Samvriddhi లేదా 0.5–1 kg చెక్క",
        },
        {
            "nutrient": "ఖనిజాలు మరియు విటమిన్లు",
            "supplements": "ప్రాంతీయ ఖనిజ మిశ్రమం (ASMM, ఉదా., KMF Nandini ఖనిజ మిశ్రమం / చిలేటెడ్ Ca, P, Zn, Cu, Vit D3) + UMMB ఖనిజ దిమ్మె",
            "dosage_hint": "రోజుకు 50 g ఖనిజ మిశ్రమం",
        },
        {
            "nutrient": "రూమెన్ బఫర్ & ప్రోబయోటిక్స్",
            "supplements": "ఈస్ట్ కల్చర్ / ప్రోబయోటిక్స్ + సోడియం బైకార్బోనేట్ బఫర్ (పశువైద్యుడి సలహా మేరకు)",
            "dosage_hint": "రూమెన్ pH మరియు SNF మెరుగుదలకు రోజుకు 10–20 g ఈస్ట్ + 50 g సోడా బైకార్బ్",
        },
    ],
    "ta": [
        {
            "nutrient": "ஆற்றல் (Energy / TDN)",
            "supplements": "உடைத்த மக்காச்சோள தானியம் + சமச்சீர் கலப்பு மாட்டுத் தீவனம் (உதா., KMF Nandini Gold / பைபாஸ் தீவனம்)",
            "dosage_hint": "நாள் ஒன்றுக்கு 1–1.5 kg உடைத்த மக்காச்சோளம் + ஒரு லிட்டர் பாலுக்கு 400 g கலப்புத் தீவனம்",
        },
        {
            "nutrient": "புரதம் (பைபாஸ் புரதம் & DCP)",
            "supplements": "NDDB Samvriddhi SNF பூஸ்டர், பைபாஸ் புரதத் தீவனம், பருத்திக்கொட்டை/நிலக்கடலைப் புண்ணாக்கு + பசுமைப் பயறுவகைத் தீவனம் (லூசர்ன் / பெர்சீம்)",
            "dosage_hint": "நாள் ஒன்றுக்கு 250 g NDDB Samvriddhi அல்லது 0.5–1 kg புண்ணாக்கு",
        },
        {
            "nutrient": "தாது உப்புகள் மற்றும் வைட்டமின்கள்",
            "supplements": "பகுதி-சார்ந்த தாது உப்பு கலவை (ASMM, உதா., KMF Nandini தாது உப்பு கலவை / கீலேட்டட் Ca, P, Zn, Cu, Vit D3) + UMMB தாது உப்புக் கட்டி",
            "dosage_hint": "நாள் ஒன்றுக்கு 50 g தாது உப்பு கலவை",
        },
        {
            "nutrient": "ரூமென் பஃபர் & புரோபயாடிக்ஸ்",
            "supplements": "ஈஸ்ட் கல்ச்சர் / புரோபயாடிக்ஸ் + சோடியம் பைகார்பனேட் பஃபர் (கால்நடை மருத்துவர் ஆலோசனையுடன்)",
            "dosage_hint": "ரூமென் pH மற்றும் SNF மீட்புக்கு நாள் ஒன்றுக்கு 10–20 g ஈஸ்ட் + 50 g சோடா பைகார்ப்",
        },
    ],
    "mr": [
        {
            "nutrient": "ऊर्जा (Energy / TDN)",
            "supplements": "भरडलेला मका + संतुलित पशुखाद्य (उदा., KMF Nandini Gold / बायपास फीड)",
            "dosage_hint": "दररोज 1–1.5 kg मका भरडा + प्रति लिटर दुधासाठी 400 g पशुखाद्य",
        },
        {
            "nutrient": "प्रथिने (बायपास प्रोटीन आणि DCP)",
            "supplements": "NDDB Samvriddhi SNF बूस्टर, बायपास प्रोटीन खाद्य, सरकी/शेंगदाणा पेंड + हिरवा द्विदल चारा (लसूणघास / बरसीम)",
            "dosage_hint": "दररोज 250 g NDDB Samvriddhi किंवा 0.5–1 kg पेंड",
        },
        {
            "nutrient": "खनिजे आणि जीवनसत्त्वे (Minerals & Vitamins)",
            "supplements": "क्षेत्र-विशिष्ट खनिज मिश्रण (ASMM, उदा., KMF Nandini मिनरल मिक्सचर / चिलेटेड Ca, P, Zn, Cu, Vit D3) + UMMB खनिज वीट (चाटण्यासाठी)",
            "dosage_hint": "दररोज 50 g खनिज मिश्रण",
        },
        {
            "nutrient": "रुमेन बफर आणि प्रोबायोटिक्स",
            "supplements": "यीस्ट कल्चर / प्रोबायोटिक्स + सोडियम बायकार्बोनेट बफर (पशुवैद्यकांच्या सल्ल्याने)",
            "dosage_hint": "रुमेन pH आणि SNF सुधारण्यासाठी दररोज 10–20 g यीस्ट + 50 g सोडा बायकार्ब",
        },
    ],
}

_SNF_HEADLINE_TEMPLATES: Dict[str, Dict[str, str]] = {
    "en": {
        "inactive": "All recent milk pours meet the {snf_thresh}% SNF threshold for Ksheera Dhare incentive.",
        "days_and_yield": (
            "Alert: Your cow's milk SNF has been below {snf_thresh}% for "
            "{days} continuous days (avg {avg_str}%) and milk yield dropped "
            "{drop_pct}% ({baseline} L -> {latest} L) "
            "— check cattle health and improve nutrition."
        ),
        "days_only": (
            "Alert: Your cow's milk SNF has been below {snf_thresh}% for "
            "{days} continuous days (avg {avg_str}%) "
            "— check cattle health and improve nutrition."
        ),
        "pours_and_yield": (
            "Alert: Your cow's milk SNF has been below {snf_thresh}% for "
            "{pours} consecutive pours (avg {avg_str}%) and milk yield dropped "
            "{drop_pct}% ({baseline} L -> {latest} L)."
        ),
        "pours_only": (
            "Alert: Your cow's milk SNF has been below {snf_thresh}% for "
            "{pours} consecutive pours (avg {avg_str}%) "
            "— check cattle health and improve nutrition."
        ),
        "single_and_yield": (
            "Notice: Latest milk pour SNF is below {snf_thresh}% ({avg_str}%) "
            "and milk yield dropped {drop_pct}% "
            "({baseline} L -> {latest} L) — check cattle health and nutrition."
        ),
        "single_only": (
            "Notice: Latest milk pour SNF is below {snf_thresh}% ({avg_str}%) "
            "— check cattle nutrition to protect Ksheera Dhare incentive."
        ),
        "fallback": (
            "Notice: {low_count} recent pour(s) fell below {snf_thresh}% SNF "
            "— maintain balanced nutrition and mineral mixture to sustain Ksheera Dhare eligibility."
        ),
    },
    "kn": {
        "inactive": "ಇತ್ತೀಚಿನ ಎಲ್ಲಾ ಹಾಲಿನ ಪೂರೈಕೆಗಳು ಕ್ಷೀರ ಧಾರೆ ಪ್ರೋತ್ಸಾಹಧನಕ್ಕಾಗಿ {snf_thresh}% SNF ಮಿತಿಯನ್ನು ಪೂರೈಸಿವೆ.",
        "days_and_yield": (
            "ಎಚ್ಚರಿಕೆ: ನಿಮ್ಮ ಹಸುವಿನ ಹಾಲಿನ SNF ಸತತ {days} ದಿನಗಳಿಂದ {snf_thresh}% ಕ್ಕಿಂತ ಕಡಿಮೆಯಿದೆ "
            "(ಸರಾಸರಿ {avg_str}%) ಮತ್ತು ಹಾಲಿನ ಇಳುವರಿ {drop_pct}% ಕುಸಿದಿದೆ ({baseline} L -> {latest} L) "
            "— ಪಶು ಆರೋಗ್ಯ ಪರಿಶೀಲಿಸಿ ಮತ್ತು ಪೋಷಕಾಂಶ ಆಹಾರವನ್ನು ಸುಧಾರಿಸಿ."
        ),
        "days_only": (
            "ಎಚ್ಚರಿಕೆ: ನಿಮ್ಮ ಹಸುವಿನ ಹಾಲಿನ SNF ಸತತ {days} ದಿನಗಳಿಂದ {snf_thresh}% ಕ್ಕಿಂತ ಕಡಿಮೆಯಿದೆ "
            "(ಸರಾಸರಿ {avg_str}%) — ಪಶು ಆರೋಗ್ಯ ಪರಿಶೀಲಿಸಿ ಮತ್ತು ಪೋಷಕಾಂಶ ಆಹಾರವನ್ನು ಸುಧಾರಿಸಿ."
        ),
        "pours_and_yield": (
            "ಎಚ್ಚರಿಕೆ: ನಿಮ್ಮ ಹಸುವಿನ ಹಾಲಿನ SNF ಸತತ {pours} ಪೂರೈಕೆಗಳಲ್ಲಿ {snf_thresh}% ಕ್ಕಿಂತ ಕಡಿಮೆಯಿದೆ "
            "(ಸರಾಸರಿ {avg_str}%) ಮತ್ತು ಹಾಲಿನ ಇಳುವರಿ {drop_pct}% ಕುಸಿದಿದೆ ({baseline} L -> {latest} L)."
        ),
        "pours_only": (
            "ಎಚ್ಚರಿಕೆ: ನಿಮ್ಮ ಹಸುವಿನ ಹಾಲಿನ SNF ಸತತ {pours} ಪೂರೈಕೆಗಳಲ್ಲಿ {snf_thresh}% ಕ್ಕಿಂತ ಕಡಿಮೆಯಿದೆ "
            "(ಸರಾಸರಿ {avg_str}%) — ಪಶು ಆರೋಗ್ಯ ಪರಿಶೀಲಿಸಿ ಮತ್ತು ಪೋಷಕಾಂಶ ಆಹಾರವನ್ನು ಸುಧಾರಿಸಿ."
        ),
        "single_and_yield": (
            "ಸೂಚನೆ: ಇತ್ತೀಚಿನ ಹಾಲಿನ SNF {snf_thresh}% ಕ್ಕಿಂತ ಕಡಿಮೆಯಿದೆ ({avg_str}%) "
            "ಮತ್ತು ಹಾಲಿನ ಇಳುವರಿ {drop_pct}% ಕುಸಿದಿದೆ ({baseline} L -> {latest} L) "
            "— ಪಶು ಆರೋಗ್ಯ ಮತ್ತು ಆಹಾರವನ್ನು ಪರಿಶೀಲಿಸಿ."
        ),
        "single_only": (
            "ಸೂಚನೆ: ಇತ್ತೀಚಿನ ಹಾಲಿನ SNF {snf_thresh}% ಕ್ಕಿಂತ ಕಡಿಮೆಯಿದೆ ({avg_str}%) "
            "— ಕ್ಷೀರ ಧಾರೆ ಪ್ರೋತ್ಸಾಹಧನವನ್ನು ಉಳಿಸಿಕೊಳ್ಳಲು ಪಶು ಆಹಾರವನ್ನು ಪರಿಶೀಲಿಸಿ."
        ),
        "fallback": (
            "ಸೂಚನೆ: ಇತ್ತೀಚಿನ {low_count} ಹಾಲಿನ ಪೂರೈಕೆ(ಗಳು) {snf_thresh}% SNF ಗಿಂತ ಕಡಿಮೆ ದಾಖಲಾಗಿವೆ "
            "— ಕ್ಷೀರ ಧಾರೆ ಅರ್ಹತೆಯನ್ನು ಕಾಪಾಡಿಕೊಳ್ಳಲು ಸಮತೋಲಿತ ಆಹಾರ ಮತ್ತು ಖನಿಜ ಮಿಶ್ರಣವನ್ನು ಮುಂದುವರಿಸಿ."
        ),
    },
    "hi": {
        "inactive": "हाल के सभी दूध संग्रह क्षीर धारे प्रोत्साहन के लिए {snf_thresh}% SNF मानक को पूरा करते हैं।",
        "days_and_yield": (
            "चेतावनी: आपकी गाय के दूध का SNF लगातार {days} दिनों से {snf_thresh}% से कम है "
            "(औसत {avg_str}%) और दूध उत्पादन {drop_pct}% गिरा है ({baseline} L -> {latest} L) "
            "— पशु स्वास्थ्य की जांच करें और पोषण सुधारें।"
        ),
        "days_only": (
            "चेतावनी: आपकी गाय के दूध का SNF लगातार {days} दिनों से {snf_thresh}% से कम है "
            "(औसत {avg_str}%) — पशु स्वास्थ्य की जांच करें और पोषण सुधारें।"
        ),
        "pours_and_yield": (
            "चेतावनी: आपकी गाय के दूध का SNF लगातार {pours} संग्रहों में {snf_thresh}% से कम रहा है "
            "(औसत {avg_str}%) और दूध उत्पादन {drop_pct}% गिरा है ({baseline} L -> {latest} L)।"
        ),
        "pours_only": (
            "चेतावनी: आपकी गाय के दूध का SNF लगातार {pours} संग्रहों में {snf_thresh}% से कम रहा है "
            "(औसत {avg_str}%) — पशु स्वास्थ्य की जांच करें और पोषण सुधारें।"
        ),
        "single_and_yield": (
            "सूचना: ताज़ा दूध संग्रह का SNF {snf_thresh}% से कम ({avg_str}%) है "
            "और दूध उत्पादन {drop_pct}% गिरा है ({baseline} L -> {latest} L) "
            "— पशु स्वास्थ्य व आहार की जांच करें।"
        ),
        "single_only": (
            "सूचना: ताज़ा दूध संग्रह का SNF {snf_thresh}% से कम ({avg_str}%) है "
            "— क्षीर धारे प्रोत्साहन बचाने के लिए पशु आहार की जांच करें।"
        ),
        "fallback": (
            "सूचना: हाल के {low_count} दूध संग्रह {snf_thresh}% SNF से कम रहे हैं "
            "— क्षीर धारे पात्रता बनाए रखने के लिए संतुलित आहार और खनिज मिश्रण देते रहें।"
        ),
    },
    "te": {
        "inactive": "ఇటీవలి అన్ని పాల సేకరణలు క్షీర ధార ప్రోత్సాహకానికి అవసరమైన {snf_thresh}% SNF ప్రమాణాన్ని చేరుకున్నాయి.",
        "days_and_yield": (
            "హెచ్చరిక: మీ ఆవు పాల SNF వరుసగా {days} రోజులుగా {snf_thresh}% కంటే తక్కువగా ఉంది "
            "(సగటు {avg_str}%) మరియు పాల దిగుబడి {drop_pct}% తగ్గింది ({baseline} L -> {latest} L) "
            "— పశు ఆరోగ్యాన్ని తనిఖీ చేసి పోషకాహారాన్ని మెరుగుపరచండి."
        ),
        "days_only": (
            "హెచ్చరిక: మీ ఆవు పాల SNF వరుసగా {days} రోజులుగా {snf_thresh}% కంటే తక్కువగా ఉంది "
            "(సగటు {avg_str}%) — పశు ఆరోగ్యాన్ని తనిఖీ చేసి పోషకాహారాన్ని మెరుగుపరచండి."
        ),
        "pours_and_yield": (
            "హెచ్చరిక: మీ ఆవు పాల SNF వరుసగా {pours} సేకరణలలో {snf_thresh}% కంటే తక్కువగా ఉంది "
            "(సగటు {avg_str}%) మరియు పాల దిగుబడి {drop_pct}% తగ్గింది ({baseline} L -> {latest} L)."
        ),
        "pours_only": (
            "హెచ్చరిక: మీ ఆవు పాల SNF వరుసగా {pours} సేకరణలలో {snf_thresh}% కంటే తక్కువగా ఉంది "
            "(సగటు {avg_str}%) — పశు ఆరోగ్యాన్ని తనిఖీ చేసి పోషకాహారాన్ని మెరుగుపరచండి."
        ),
        "single_and_yield": (
            "గమనిక: తాజా పాల సేకరణ SNF {snf_thresh}% కంటే తక్కువగా ఉంది ({avg_str}%) "
            "మరియు పాల దిగుబడి {drop_pct}% తగ్గింది ({baseline} L -> {latest} L) "
            "— పశు ఆరోగ్యం మరియు దాణాను తనిఖీ చేయండి."
        ),
        "single_only": (
            "గమనిక: తాజా పాల సేకరణ SNF {snf_thresh}% కంటే తక్కువగా ఉంది ({avg_str}%) "
            "— క్షీర ధార ప్రోత్సాహకాన్ని కాపాడుకోవడానికి పశువుల దాణాను తనిఖీ చేయండి."
        ),
        "fallback": (
            "గమనిక: ఇటీవలి {low_count} పాల సేకరణ(లు) {snf_thresh}% SNF కంటే తక్కువగా నమోదయ్యాయి "
            "— క్షీర ధార అర్హతను కొనసాగించడానికి సమతుల్య దాణా మరియు ఖనిజ మిశ్రమాన్ని అందించండి."
        ),
    },
    "ta": {
        "inactive": "சமீபத்திய அனைத்து பால் ஊற்றல்களும் க்ஷீர தாரா ஊக்கத்தொகைக்கான {snf_thresh}% SNF அளவைப் பூர்த்தி செய்கின்றன.",
        "days_and_yield": (
            "எச்சரிக்கை: உங்கள் பசுவின் பாலில் SNF தொடர்ந்து {days} நாட்களாக {snf_thresh}% க்கும் குறைவாக உள்ளது "
            "(சராசரி {avg_str}%) மற்றும் பால் அளவு {drop_pct}% குறைந்துள்ளது ({baseline} L -> {latest} L) "
            "— கால்நடை ஆரோக்கியத்தைச் சோதித்து ஊட்டச்சத்தை மேம்படுத்தவும்."
        ),
        "days_only": (
            "எச்சரிக்கை: உங்கள் பசுவின் பாலில் SNF தொடர்ந்து {days} நாட்களாக {snf_thresh}% க்கும் குறைவாக உள்ளது "
            "(சராசரி {avg_str}%) — கால்நடை ஆரோக்கியத்தைச் சோதித்து ஊட்டச்சத்தை மேம்படுத்தவும்."
        ),
        "pours_and_yield": (
            "எச்சரிக்கை: உங்கள் பசுவின் பாலில் SNF தொடர்ந்து {pours} ஊற்றல்களாக {snf_thresh}% க்கும் குறைவாக உள்ளது "
            "(சராசரி {avg_str}%) மற்றும் பால் அளவு {drop_pct}% குறைந்துள்ளது ({baseline} L -> {latest} L)."
        ),
        "pours_only": (
            "எச்சரிக்கை: உங்கள் பசுவின் பாலில் SNF தொடர்ந்து {pours} ஊற்றல்களாக {snf_thresh}% க்கும் குறைவாக உள்ளது "
            "(சராசரி {avg_str}%) — கால்நடை ஆரோக்கியத்தைச் சோதித்து ஊட்டச்சத்தை மேம்படுத்தவும்."
        ),
        "single_and_yield": (
            "அறிவிப்பு: சமீபத்திய பால் ஊற்றலில் SNF {snf_thresh}% க்கும் குறைவாக உள்ளது ({avg_str}%) "
            "மற்றும் பால் அளவு {drop_pct}% குறைந்துள்ளது ({baseline} L -> {latest} L) "
            "— கால்நடை ஆரோக்கியம் மற்றும் தீவனத்தைச் சரிபார்க்கவும்."
        ),
        "single_only": (
            "அறிவிப்பு: சமீபத்திய பால் ஊற்றலில் SNF {snf_thresh}% க்கும் குறைவாக உள்ளது ({avg_str}%) "
            "— க்ஷீர தாரா ஊக்கத்தொகையைப் பாதுகாக்க கால்நடை தீவனத்தைச் சரிபார்க்கவும்."
        ),
        "fallback": (
            "அறிவிப்பு: சமீபத்திய {low_count} பால் ஊற்றல்(கள்) {snf_thresh}% SNF க்கும் குறைவாகப் பதிவாகியுள்ளன "
            "— க்ஷீர தாரா தகுதியைத் தக்கவைக்க சமச்சீர் தீவனம் மற்றும் தாது உப்பு கலவையைத் தொடர்ந்து வழங்கவும்."
        ),
    },
    "mr": {
        "inactive": "अलीकडील सर्व दूध पुरवठे क्षीर धारे प्रोत्साहनासाठी {snf_thresh}% SNF निकष पूर्ण करतात.",
        "days_and_yield": (
            "इशारा: तुमच्या गाईच्या दुधातील SNF सलग {days} दिवसांपासून {snf_thresh}% पेक्षा कमी आहे "
            "(सरासरी {avg_str}%) आणि दूध उत्पादन {drop_pct}% घटले आहे ({baseline} L -> {latest} L) "
            "— जनावरांचे आरोग्य तपासा आणि पोषण सुधारा."
        ),
        "days_only": (
            "इशारा: तुमच्या गाईच्या दुधातील SNF सलग {days} दिवसांपासून {snf_thresh}% पेक्षा कमी आहे "
            "(सरासरी {avg_str}%) — जनावरांचे आरोग्य तपासा आणि पोषण सुधारा."
        ),
        "pours_and_yield": (
            "इशारा: तुमच्या गाईच्या दुधातील SNF सलग {pours} दूध संकलनांत {snf_thresh}% पेक्षा कमी आहे "
            "(सरासरी {avg_str}%) आणि दूध उत्पादन {drop_pct}% घटले आहे ({baseline} L -> {latest} L)."
        ),
        "pours_only": (
            "इशारा: तुमच्या गाईच्या दुधातील SNF सलग {pours} दूध संकलनांत {snf_thresh}% पेक्षा कमी आहे "
            "(सरासरी {avg_str}%) — जनावरांचे आरोग्य तपासा आणि पोषण सुधारा."
        ),
        "single_and_yield": (
            "सूचना: ताज्या दूध संकलनातील SNF {snf_thresh}% पेक्षा कमी ({avg_str}%) आहे "
            "आणि दूध उत्पादन {drop_pct}% घटले आहे ({baseline} L -> {latest} L) "
            "— जनावरांचे आरोग्य व आहार तपासा."
        ),
        "single_only": (
            "सूचना: ताज्या दूध संकलनातील SNF {snf_thresh}% पेक्षा कमी ({avg_str}%) आहे "
            "— क्षीर धारे प्रोत्साहन टिकवण्यासाठी जनावरांचा आहार तपासा."
        ),
        "fallback": (
            "सूचना: अलीकडील {low_count} दूध संकलन(ने) {snf_thresh}% SNF पेक्षा कमी नोंदवली गेली आहेत "
            "— क्षीर धारे पात्रता टिकवण्यासाठी संतुलित आहार आणि खनिज मिश्रण सुरू ठेवा."
        ),
    },
}


def _build_snf_health_checks(lang: str = "en") -> List[str]:
    norm = _normalize_lang(lang)
    return list(_SNF_HEALTH_CHECKS.get(norm, _SNF_HEALTH_CHECKS["en"]))


def _build_snf_nutrition_plan(lang: str = "en") -> List[Dict[str, str]]:
    norm = _normalize_lang(lang)
    items = _SNF_NUTRITION_PLAN.get(norm, _SNF_NUTRITION_PLAN["en"])
    return [dict(item) for item in items]


def _build_snf_headline(
    lang: str,
    branch: str,
    avg_str: str = "0.0",
    consecutive_low_snf_days: int = 0,
    consecutive_low_snf_pours: int = 0,
    yield_drop_pct: float = 0.0,
    baseline_yield_litres: float = 0.0,
    latest_yield_litres: float = 0.0,
    low_snf_pours_count: int = 0,
) -> str:
    norm = _normalize_lang(lang)
    templates = _SNF_HEADLINE_TEMPLATES.get(norm, _SNF_HEADLINE_TEMPLATES["en"])
    template = templates[branch]
    return template.format(
        snf_thresh=f"{MIN_INCENTIVE_SNF:.1f}",
        days=consecutive_low_snf_days,
        pours=consecutive_low_snf_pours,
        avg_str=avg_str,
        drop_pct=f"{yield_drop_pct:.1f}",
        baseline=f"{baseline_yield_litres:.1f}",
        latest=f"{latest_yield_litres:.1f}",
        low_count=low_snf_pours_count,
    )


def compute_snf_health_alert(
    pours: Sequence[Any],
    mtd_low_snf_count: Optional[int] = None,
    last_30d_low_snf_count: Optional[int] = None,
    mtd_total_count: Optional[int] = None,
    last_30d_total_count: Optional[int] = None,
    lang: str = "en",
) -> Dict[str, Any]:
    """
    Analyze verified pours chronologically (latest first) for continuous low-SNF days,
    consecutive low-SNF pours, and milk yield drops (>= 10%), returning a structured
    cattle health check + nutrient/supplement plan payload.
    """
    norm_lang = _normalize_lang(lang)
    verified = normalize_and_sort_pours(pours)
    if not verified:
        return {
            "active": False,
            "severity": "none",
            "consecutive_low_snf_days": 0,
            "consecutive_low_snf_pours": 0,
            "streak_avg_snf": None,
            "yield_drop_detected": False,
            "yield_drop_pct": 0.0,
            "latest_yield_litres": None,
            "baseline_yield_litres": None,
            "headline": None,
            "health_checks": [],
            "nutrition_plan": [],
        }

    pours_latest_first = list(reversed(verified))

    # a) consecutive_low_snf_days (from latest calendar day backward)
    by_date: Dict[str, List[Dict[str, Any]]] = {}
    for p in verified:
        by_date.setdefault(p["pour_date"], []).append(p)

    consecutive_low_snf_days = 0
    prev_day_obj: Optional[date] = None
    for day_str in sorted(by_date.keys(), reverse=True):
        try:
            curr_day_obj = date.fromisoformat(day_str)
        except ValueError:
            break
        if prev_day_obj is not None and (prev_day_obj - curr_day_obj).days != 1:
            break
        day_pours = by_date[day_str]
        total_litres = sum(p["litres"] for p in day_pours)
        if total_litres > 0:
            day_avg_snf = sum(p["litres"] * p["snf_pct"] for p in day_pours) / total_litres
        else:
            day_avg_snf = sum(p["snf_pct"] for p in day_pours) / len(day_pours)
        day_latest_snf = day_pours[-1]["snf_pct"]
        if day_avg_snf < MIN_INCENTIVE_SNF or day_latest_snf < MIN_INCENTIVE_SNF:
            consecutive_low_snf_days += 1
            prev_day_obj = curr_day_obj
        else:
            break

    # b) consecutive_low_snf_pours + streak_avg_snf (from latest pour backward)
    streak_rev: List[Dict[str, Any]] = []
    for p in pours_latest_first:
        if p["snf_pct"] < MIN_INCENTIVE_SNF:
            streak_rev.append(p)
        else:
            break
    consecutive_low_snf_pours = len(streak_rev)
    streak_pours = list(reversed(streak_rev))
    streak_avg_snf = (
        round(sum(p["snf_pct"] for p in streak_pours) / len(streak_pours), 2)
        if streak_pours
        else None
    )

    # c) yield_drop_detected, yield_drop_pct, latest_yield_litres, baseline_yield_litres
    latest_pour = verified[-1]
    latest_yield_litres = round(float(latest_pour["litres"]), 2)
    prior_before_streak = (
        verified[: len(verified) - consecutive_low_snf_pours]
        if consecutive_low_snf_pours > 0
        else verified[:-1]
    )

    is_regular_two_shift = (
        len(by_date) >= 2
        and all(len(dp) <= 2 for dp in by_date.values())
        and any(len({p["shift"] for p in dp}) >= 2 for dp in by_date.values())
    )

    if is_regular_two_shift:
        latest_shift = latest_pour["shift"]
        same_shift_prior = [p for p in prior_before_streak if p["shift"] == latest_shift]
        normal_same_shift = [p for p in same_shift_prior if p["snf_pct"] >= MIN_INCENTIVE_SNF]
        pool = normal_same_shift[-5:] if normal_same_shift else same_shift_prior[-5:]
        if pool:
            baseline_yield_litres = round(sum(p["litres"] for p in pool) / len(pool), 2)
        else:
            same_shift_streak = [p for p in streak_pours if p["shift"] == latest_shift]
            if len(same_shift_streak) >= 2:
                baseline_yield_litres = round(float(same_shift_streak[0]["litres"]), 2)
            else:
                same_shift_all = [p for p in verified if p["shift"] == latest_shift]
                baseline_yield_litres = (
                    round(float(same_shift_all[0]["litres"]), 2)
                    if len(same_shift_all) >= 2
                    else latest_yield_litres
                )
    else:
        normal_prior = [p for p in prior_before_streak if p["snf_pct"] >= MIN_INCENTIVE_SNF]
        pool = normal_prior[-5:] if normal_prior else prior_before_streak[-5:]
        if pool:
            baseline_yield_litres = round(sum(p["litres"] for p in pool) / len(pool), 2)
        elif len(streak_pours) >= 2:
            baseline_yield_litres = round(float(streak_pours[0]["litres"]), 2)
        elif len(verified) >= 2:
            baseline_yield_litres = round(float(verified[0]["litres"]), 2)
        else:
            baseline_yield_litres = latest_yield_litres

    if baseline_yield_litres > 0 and latest_yield_litres < baseline_yield_litres:
        yield_drop_pct = round(
            ((baseline_yield_litres - latest_yield_litres) / baseline_yield_litres) * 100.0,
            1,
        )
    else:
        yield_drop_pct = 0.0
    yield_drop_detected = yield_drop_pct >= YIELD_DROP_PCT_THRESHOLD

    if mtd_total_count is not None or last_30d_total_count is not None:
        has_window_pours = (mtd_total_count or 0) > 0 or (last_30d_total_count or 0) > 0
        if has_window_pours:
            low_snf_pours_count = max(mtd_low_snf_count or 0, last_30d_low_snf_count or 0)
        else:
            low_snf_pours_count = sum(1 for p in verified if p["snf_pct"] < MIN_INCENTIVE_SNF)
    else:
        low_snf_pours_count = sum(1 for p in verified if p["snf_pct"] < MIN_INCENTIVE_SNF)

    active = bool(
        consecutive_low_snf_days >= 2
        or consecutive_low_snf_pours >= 3
        or low_snf_pours_count > 0
    )

    if not active:
        return {
            "active": False,
            "severity": "none",
            "consecutive_low_snf_days": consecutive_low_snf_days,
            "consecutive_low_snf_pours": consecutive_low_snf_pours,
            "streak_avg_snf": streak_avg_snf,
            "yield_drop_detected": yield_drop_detected,
            "yield_drop_pct": yield_drop_pct,
            "latest_yield_litres": latest_yield_litres,
            "baseline_yield_litres": baseline_yield_litres,
            "headline": _build_snf_headline(norm_lang, "inactive"),
            "health_checks": [],
            "nutrition_plan": [],
        }

    if consecutive_low_snf_days >= 3 or (consecutive_low_snf_pours >= 4 and yield_drop_detected):
        severity = "critical"
    elif consecutive_low_snf_days >= 2 or consecutive_low_snf_pours >= 3:
        severity = "warning"
    else:
        severity = "info"

    avg_str = _format_pct(streak_avg_snf)
    if consecutive_low_snf_days >= 2 and yield_drop_detected:
        branch = "days_and_yield"
    elif consecutive_low_snf_days >= 2:
        branch = "days_only"
    elif consecutive_low_snf_pours >= 2 and yield_drop_detected:
        branch = "pours_and_yield"
    elif consecutive_low_snf_pours >= 2:
        branch = "pours_only"
    elif consecutive_low_snf_pours == 1 and yield_drop_detected:
        branch = "single_and_yield"
    elif consecutive_low_snf_pours == 1:
        branch = "single_only"
    else:
        branch = "fallback"

    headline = _build_snf_headline(
        lang=norm_lang,
        branch=branch,
        avg_str=avg_str,
        consecutive_low_snf_days=consecutive_low_snf_days,
        consecutive_low_snf_pours=consecutive_low_snf_pours,
        yield_drop_pct=yield_drop_pct,
        baseline_yield_litres=baseline_yield_litres,
        latest_yield_litres=latest_yield_litres,
        low_snf_pours_count=low_snf_pours_count,
    )

    return {
        "active": True,
        "severity": severity,
        "consecutive_low_snf_days": consecutive_low_snf_days,
        "consecutive_low_snf_pours": consecutive_low_snf_pours,
        "streak_avg_snf": streak_avg_snf,
        "yield_drop_detected": yield_drop_detected,
        "yield_drop_pct": yield_drop_pct,
        "latest_yield_litres": latest_yield_litres,
        "baseline_yield_litres": baseline_yield_litres,
        "headline": headline,
        "health_checks": _build_snf_health_checks(norm_lang),
        "nutrition_plan": _build_snf_nutrition_plan(norm_lang),
    }


def compute_incentive_summary(
    pours: Sequence[Any],
    reference_date: Optional[date] = None,
    lang: str = "en",
) -> Dict[str, Any]:
    """
    Compute Ksheera Dhare (₹5/L when SNF >= 8.5%) earned vs. missed incentives
    for both current billing month (IST MTD) and last 30 days, along with
    continuous SNF & yield-drop health alert analytics.
    """
    ref_date = reference_date or _today_ist()
    month_prefix = ref_date.strftime("%Y-%m")
    start_30d = (ref_date - timedelta(days=30)).isoformat()
    end_30d = ref_date.isoformat()

    verified = normalize_and_sort_pours(pours)
    mtd_pours = [p for p in verified if p["pour_date"].startswith(month_prefix)]
    last_30d_pours = [p for p in verified if start_30d <= p["pour_date"] <= end_30d]

    mtd_summary = _summarize_incentive_window(mtd_pours)
    mtd_summary["month"] = month_prefix

    last_30d_summary = _summarize_incentive_window(last_30d_pours)
    last_30d_summary["start_date"] = start_30d
    last_30d_summary["end_date"] = end_30d

    snf_health_alert = compute_snf_health_alert(
        verified,
        mtd_low_snf_count=mtd_summary["low_snf_pour_count"],
        last_30d_low_snf_count=last_30d_summary["low_snf_pour_count"],
        mtd_total_count=len(mtd_pours),
        last_30d_total_count=len(last_30d_pours),
        lang=lang,
    )

    return {
        "threshold_snf_pct": MIN_INCENTIVE_SNF,
        "min_incentive_snf": MIN_INCENTIVE_SNF,
        "rate_per_litre_rs": KSHEERA_DHARE_RATE_PER_LITRE,
        "ksheera_dhare_rate_per_litre": KSHEERA_DHARE_RATE_PER_LITRE,
        "current_month": mtd_summary,
        "mtd": mtd_summary,
        "last_30_days": last_30d_summary,
        # Top-level convenience fields reflecting current billing month (IST MTD)
        "eligible_litres": mtd_summary["eligible_litres"],
        "earned_incentive_rs": mtd_summary["earned_incentive_rs"],
        "low_snf_litres": mtd_summary["low_snf_litres"],
        "low_snf_pour_count": mtd_summary["low_snf_pour_count"],
        "missed_incentive_rs": mtd_summary["missed_incentive_rs"],
        "projected_monthly_missed_rs": last_30d_summary["projected_monthly_missed_rs"]
        if last_30d_summary["low_snf_pour_count"] > 0
        else mtd_summary["projected_monthly_missed_rs"],
        "low_snf_pour_ids": mtd_summary["low_snf_pour_ids"],
        "snf_health_alert": snf_health_alert,
    }


def evaluate_member_dairy_analytics(
    pours: Sequence[Any],
    reference_date: Optional[date] = None,
    lang: str = "en",
) -> Dict[str, Any]:
    """Compute health_advisory, incentive_summary, and snf_health_alert for a member's verified pours."""
    incentive_summary = compute_incentive_summary(pours, reference_date=reference_date, lang=lang)
    return {
        "health_advisory": analyze_dairy_health(pours),
        "incentive_summary": incentive_summary,
        "snf_health_alert": incentive_summary["snf_health_alert"],
    }
