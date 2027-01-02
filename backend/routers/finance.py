"""
Whole-Year Farm & Household Balance Sheet, Crop Profit-Ratio Engine,
and Agricultural Financing Advisory Hub Router.
"""
from typing import Any, Optional, List, Dict
from datetime import datetime
import json
from collections import defaultdict
from fastapi import APIRouter, Depends, Header, Query, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from database import get_db
import models
from routers.auth import _bearer_scheme, get_current_user, require_role
from services import diversification_service, ledger_scanner_service
from services.finance_i18n import (
    localize_credit_advisory,
    localize_kcc_result,
    localize_ledger_description,
    localize_profit_benchmark,
    localize_soil_map,
    localize_soil_name,
)

router = APIRouter(prefix="/api/finance", tags=["finance"])


class LedgerEntryCreate(BaseModel):
    entry_date: str
    crop_tag: str
    entry_type: str  # 'expense' or 'revenue'
    category: str    # 'cultivation', 'irrigation', 'harvest', 'household', 'crop_sales'
    sub_category: Optional[str] = None
    description: str
    amount: float
    notes: Optional[str] = None
    entity_id: Optional[int] = None
    product_or_provider_name: Optional[str] = None
    detected_products: Optional[List[Dict[str, Any]]] = None
    unreadable_count: Optional[int] = 0
    entry_source: Optional[str] = "manual"
    district: Optional[str] = None
    client_mutation_id: Optional[str] = None


REVIEW_ELIGIBLE_SUBCATEGORIES = {
    "machinery",
    "tools",
    "water pumps",
    "service providers",
    "pump & power",
    "combine harvester",
}


def _is_review_eligible_entry(e: models.FarmLedgerEntry) -> bool:
    if e.entry_type != "expense":
        return False
    if e.entity_id is not None or (e.product_or_provider_name and e.product_or_provider_name.strip()):
        return True
    sub = (e.sub_category or "").strip().lower()
    return sub in REVIEW_ELIGIBLE_SUBCATEGORIES


@router.get("/ledger")
def get_ledger(
    crop_tag: Optional[str] = Query(None, description="Paddy, Areca, Ginger, Corn, General/Household"),
    entry_type: Optional[str] = Query(None, description="expense or revenue"),
    language: str = Query("en-IN", description="Response language code"),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("farmer", "admin")),
):
    """
    Returns ledger entries and computes the comprehensive Whole-Year Farm & Household Balance Sheet.
    Computes:
    - Total Cultivation Cost
    - Total Irrigation Cost
    - Total Harvest Expense
    - Household Cashflow Summary (living expenses vs non-farm income)
    - Gross Crop Revenue
    - Net Farm Profit/Loss
    - Monthly income-vs-expense breakdown for charts
    """
    uid = current_user["id"]
    q = db.query(models.FarmLedgerEntry).filter(models.FarmLedgerEntry.user_id == uid)
    if crop_tag and crop_tag != "All":
        q = q.filter(models.FarmLedgerEntry.crop_tag == crop_tag)
    if entry_type and entry_type != "All":
        q = q.filter(models.FarmLedgerEntry.entry_type == entry_type)

    entries = q.order_by(models.FarmLedgerEntry.entry_date.desc()).all()

    # Load all entries for this user for annual balance sheet computation
    all_entries = db.query(models.FarmLedgerEntry).filter(models.FarmLedgerEntry.user_id == uid).all()

    cultivation_cost = 0.0
    irrigation_cost = 0.0
    harvest_cost = 0.0
    crop_revenue = 0.0
    household_expense = 0.0
    household_income = 0.0

    monthly_summary = defaultdict(lambda: {"month": "", "income": 0.0, "expense": 0.0, "farm_income": 0.0, "farm_expense": 0.0})
    crop_breakdown = defaultdict(lambda: {"cost": 0.0, "revenue": 0.0, "net": 0.0})

    for e in all_entries:
        month_key = e.entry_date[:7] if len(e.entry_date) >= 7 else "2026-01"
        monthly_summary[month_key]["month"] = month_key

        if e.category == "cultivation":
            cultivation_cost += e.amount
            monthly_summary[month_key]["expense"] += e.amount
            monthly_summary[month_key]["farm_expense"] += e.amount
            crop_breakdown[e.crop_tag]["cost"] += e.amount
        elif e.category == "irrigation":
            irrigation_cost += e.amount
            monthly_summary[month_key]["expense"] += e.amount
            monthly_summary[month_key]["farm_expense"] += e.amount
            crop_breakdown[e.crop_tag]["cost"] += e.amount
        elif e.category == "harvest":
            harvest_cost += e.amount
            monthly_summary[month_key]["expense"] += e.amount
            monthly_summary[month_key]["farm_expense"] += e.amount
            crop_breakdown[e.crop_tag]["cost"] += e.amount
        elif e.category == "crop_sales" or (e.category and e.category.lower() == "dairy" and e.entry_type in ("income", "revenue")):
            crop_revenue += e.amount
            monthly_summary[month_key]["income"] += e.amount
            monthly_summary[month_key]["farm_income"] += e.amount
            crop_breakdown[e.crop_tag]["revenue"] += e.amount
        elif e.category == "household":
            if e.entry_type == "expense":
                household_expense += e.amount
                monthly_summary[month_key]["expense"] += e.amount
            else:
                household_income += e.amount
                monthly_summary[month_key]["income"] += e.amount

    total_farm_operating_cost = cultivation_cost + irrigation_cost + harvest_cost
    net_farm_profit = crop_revenue - total_farm_operating_cost
    net_household_cashflow = household_income - household_expense
    combined_net_cashflow = net_farm_profit + net_household_cashflow

    # Calculate net profit for each crop
    crop_summary = []
    for c_tag, vals in crop_breakdown.items():
        if c_tag == "General/Household":
            continue
        c_net = vals["revenue"] - vals["cost"]
        p_ratio = round(c_net / vals["cost"], 2) if vals["cost"] > 0 else 0.0
        roi_pct = round((c_net / vals["cost"]) * 100, 1) if vals["cost"] > 0 else 0.0
        crop_summary.append({
            "crop": c_tag,
            "cost": round(vals["cost"], 2),
            "revenue": round(vals["revenue"], 2),
            "net_profit": round(c_net, 2),
            "profit_ratio": p_ratio,
            "roi_percent": roi_pct,
        })

    # Sort monthly data for Recharts
    chart_data = []
    for m in sorted(monthly_summary.keys()):
        # Convert YYYY-MM to human label like "Jan", "Feb"
        try:
            m_dt = datetime.strptime(m, "%Y-%m")
            label = m_dt.strftime("%b %y")
        except Exception:
            label = m
        chart_data.append({
            "month_key": m,
            "month": label,
            "income": round(monthly_summary[m]["income"], 2),
            "expense": round(monthly_summary[m]["expense"], 2),
            "net": round(monthly_summary[m]["income"] - monthly_summary[m]["expense"], 2),
            "farm_income": round(monthly_summary[m]["farm_income"], 2),
            "farm_expense": round(monthly_summary[m]["farm_expense"], 2),
        })

    user_entry_ids = [e.id for e in all_entries]
    reviewed_expense_ids = (
        {
            r[0]
            for r in db.query(models.VerifiedReview.linked_expense_id)
            .filter(
                models.VerifiedReview.linked_expense_id.isnot(None),
                models.VerifiedReview.linked_expense_id.in_(user_entry_ids),
            )
            .all()
        }
        if user_entry_ids
        else set()
    )

    entries_data = [
        {
            "id": e.id,
            "entry_date": e.entry_date,
            "crop_tag": e.crop_tag,
            "entry_type": e.entry_type,
            "category": e.category,
            "sub_category": e.sub_category,
            "description": e.description,
            "localized_description": localize_ledger_description(e.description, language),
            "amount": e.amount,
            "notes": e.notes,
            "entity_id": e.entity_id,
            "product_or_provider_name": e.product_or_provider_name,
            "detected_products": e.detected_products or [],
            "unreadable_count": int(e.unreadable_count or 0),
            "entry_source": e.entry_source or "manual",
            "district": e.district,
            "has_review": e.id in reviewed_expense_ids,
            "is_review_eligible": _is_review_eligible_entry(e),
        }
        for e in entries
    ]

    pending_reviews = [
        {
            "id": e.id,
            "entry_date": e.entry_date,
            "crop_tag": e.crop_tag,
            "category": e.category,
            "sub_category": e.sub_category,
            "description": e.description,
            "localized_description": localize_ledger_description(e.description, language),
            "amount": e.amount,
            "entity_id": e.entity_id,
            "product_or_provider_name": e.product_or_provider_name,
        }
        for e in sorted(all_entries, key=lambda x: (x.entry_date, x.id), reverse=True)
        if _is_review_eligible_entry(e) and e.id not in reviewed_expense_ids
    ]

    return {
        "balance_sheet": {
            "total_cultivation_cost": round(cultivation_cost, 2),
            "total_irrigation_cost": round(irrigation_cost, 2),
            "total_harvest_expense": round(harvest_cost, 2),
            "total_farm_operating_cost": round(total_farm_operating_cost, 2),
            "gross_crop_revenue": round(crop_revenue, 2),
            "net_farm_profit": round(net_farm_profit, 2),
            "household_living_expenses": round(household_expense, 2),
            "household_non_farm_income": round(household_income, 2),
            "net_household_cashflow": round(net_household_cashflow, 2),
            "combined_net_cashflow": round(combined_net_cashflow, 2),
            "overall_farm_roi_percent": round((net_farm_profit / total_farm_operating_cost * 100), 1) if total_farm_operating_cost > 0 else 0.0,
            "crop_summary": crop_summary,
        },
        "monthly_chart": chart_data,
        "entries": entries_data,
        "pending_reviews": pending_reviews,
    }


@router.post("/ledger")
def add_ledger_entry(
    entry: LedgerEntryCreate,
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("farmer")),
):
    """Add a new transaction entry into the farm ledger (supports offline idempotent replay)."""
    mutation_id = (
        (entry.client_mutation_id or "").strip()
        or (x_idempotency_key or "").strip()
        or None
    )
    if mutation_id:
        existing = (
            db.query(models.FarmLedgerEntry)
            .filter(models.FarmLedgerEntry.client_mutation_id == mutation_id)
            .first()
        )
        if existing:
            return {
                "success": True,
                "idempotent_replay": True,
                "entry_id": existing.id,
                "client_mutation_id": existing.client_mutation_id,
                "entity_id": existing.entity_id,
                "product_or_provider_name": existing.product_or_provider_name,
                "detected_products": existing.detected_products or [],
                "unreadable_count": int(existing.unreadable_count or 0),
                "entry_source": existing.entry_source,
                "district": existing.district,
                "is_review_eligible": _is_review_eligible_entry(existing),
            }

    resolved_entity_id = entry.entity_id
    clean_prod_name = entry.product_or_provider_name.strip() if entry.product_or_provider_name else None
    if resolved_entity_id is None and clean_prod_name:
        matched = (
            db.query(models.CatalogEntity)
            .filter(models.CatalogEntity.name.ilike(f"%{clean_prod_name}%"))
            .first()
        )
        if matched:
            resolved_entity_id = matched.id

    normalized_products = [
        ledger_scanner_service.normalize_detected_product(p)
        for p in (entry.detected_products or [])
        if p
    ]
    resolved_district = (entry.district or current_user.get("village_or_city") or "").strip() or None
    if not resolved_district:
        user_loc = (
            db.query(models.UserLocation)
            .filter(
                (models.UserLocation.user_id == str(current_user["id"]))
                | (models.UserLocation.phone_number == current_user.get("phone_number"))
            )
            .first()
        )
        if user_loc and (user_loc.district or user_loc.location_name):
            resolved_district = user_loc.district or user_loc.location_name
    if resolved_district:
        resolved_district = diversification_service.normalize_district_name(resolved_district)

    eff_unreadable = max(0, int(entry.unreadable_count or 0))
    eff_source = ledger_scanner_service.normalize_entry_source(entry.entry_source)

    new_entry = models.FarmLedgerEntry(
        user_id=current_user["id"],
        entry_date=entry.entry_date,
        crop_tag=entry.crop_tag,
        entry_type=entry.entry_type,
        category=entry.category,
        sub_category=entry.sub_category,
        description=entry.description,
        amount=entry.amount,
        notes=entry.notes,
        entity_id=resolved_entity_id,
        product_or_provider_name=clean_prod_name,
        detected_products=normalized_products,
        unreadable_count=eff_unreadable,
        entry_source=eff_source,
        district=resolved_district,
        client_mutation_id=mutation_id,
    )
    db.add(new_entry)
    db.commit()
    db.refresh(new_entry)
    return {
        "success": True,
        "idempotent_replay": False,
        "entry_id": new_entry.id,
        "client_mutation_id": new_entry.client_mutation_id,
        "entity_id": new_entry.entity_id,
        "product_or_provider_name": new_entry.product_or_provider_name,
        "detected_products": new_entry.detected_products or [],
        "unreadable_count": new_entry.unreadable_count,
        "entry_source": new_entry.entry_source,
        "district": new_entry.district,
        "is_review_eligible": _is_review_eligible_entry(new_entry),
    }


@router.delete("/ledger/{entry_id}")
def delete_ledger_entry(
    entry_id: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("farmer")),
):
    """Delete a transaction entry owned by the authenticated user."""
    e = (
        db.query(models.FarmLedgerEntry)
        .filter(
            models.FarmLedgerEntry.id == entry_id,
            models.FarmLedgerEntry.user_id == current_user["id"],
        )
        .first()
    )
    if not e:
        raise HTTPException(status_code=404, detail="Entry not found")
    db.delete(e)
    db.commit()
    return {"success": True, "deleted_id": entry_id}


class ProfitComparisonRequest(BaseModel):
    soil_type: Optional[str] = "Red Sandy Loam"
    temp_c: Optional[float] = 27.0
    language: Optional[str] = "en-IN"


class AdvisoryRequest(BaseModel):
    crop: Optional[str] = None
    location: Optional[str] = None
    language: Optional[str] = "en-IN"


@router.get("/profit-comparison")
def get_profit_comparison(
    soil_type: Optional[str] = Query("Red Sandy Loam", description="Selected Soil Type"),
    temp_c: Optional[float] = Query(27.0, description="Ambient or forecast temperature"),
    language: str = Query("en-IN", description="Response language code"),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("farmer", "admin")),
):
    """
    Crop Profit-Ratio Engine & Weather/Soil Alternative Comparator.
    - Calculates recorded crops' actual profit ratio and ROI from the farmer's balance sheet.
    - Recommends 3-4 alternative crops suited to that exact soil and current climate.
    - Compares expected Profit Ratio, water demand, and net profit per acre side-by-side.
    """
    # 1. Fetch farmer's actual crops from ledger
    all_entries = (
        db.query(models.FarmLedgerEntry)
        .filter(models.FarmLedgerEntry.user_id == current_user["id"])
        .all()
    )
    crop_stats = defaultdict(lambda: {"cost": 0.0, "revenue": 0.0})
    for e in all_entries:
        if e.crop_tag != "General/Household":
            if e.entry_type == "expense":
                crop_stats[e.crop_tag]["cost"] += e.amount
            elif e.entry_type == "revenue":
                crop_stats[e.crop_tag]["revenue"] += e.amount

    farmer_crops = []
    for c_name, vals in crop_stats.items():
        cost = vals["cost"]
        rev = vals["revenue"]
        net = rev - cost
        p_ratio = round(net / cost, 2) if cost > 0 else 0.0
        roi = round((net / cost) * 100, 1) if cost > 0 else 0.0
        farmer_crops.append({
            "crop_name": c_name,
            "total_cost": round(cost, 2),
            "gross_revenue": round(rev, 2),
            "net_profit": round(net, 2),
            "profit_ratio": p_ratio,
            "roi_percent": roi,
            "status": "Currently Cultivated",
        })

    # 2. Fetch alternative crop benchmarks matching soil and weather
    benchmarks = db.query(models.AlternativeCropBenchmark).all()
    recommended_alternatives = []

    for b in benchmarks:
        soils = []
        if b.suitable_soil_types:
            try:
                soils = json.loads(b.suitable_soil_types)
            except Exception:
                soils = [b.suitable_soil_types]

        is_soil_match = any(soil_type.lower() in s.lower() for s in soils)
        is_temp_match = b.min_temp_c <= temp_c <= b.max_temp_c

        # Scoring
        match_level = "High Suitability" if (is_soil_match and is_temp_match) else "Moderate Suitability"

        recommended_alternatives.append({
            "id": b.id,
            "crop_name": b.crop_name,
            "crop_category": diversification_service.normalize_crop_and_category(b.crop_name)[1],
            "crop_kannada": b.crop_kannada,
            "suitable_soils": soils,
            "is_soil_match": is_soil_match,
            "is_temp_match": is_temp_match,
            "match_level": match_level,
            "water_demand": b.water_demand_level,
            "water_requirement_mm": b.water_requirement_mm,
            "growth_duration_days": b.growth_duration_days,
            "avg_cost_per_acre": b.avg_cost_per_acre,
            "avg_yield_per_acre": b.avg_yield_per_acre,
            "avg_gross_revenue_per_acre": b.avg_gross_revenue_per_acre,
            "avg_net_profit_per_acre": b.avg_net_profit_per_acre,
            "profit_ratio": b.profit_ratio,
            "roi_percent": b.roi_percent,
            "risk_factor": b.risk_factor,
            "advantages": b.advantages,
        })

    # Sort alternatives by soil match + temp match first, then by profit ratio descending
    recommended_alternatives.sort(key=lambda x: (x["is_soil_match"], x["is_temp_match"], x["profit_ratio"]), reverse=True)
    recommended_alternatives = [
        localize_profit_benchmark(item, language)
        for item in recommended_alternatives
    ]

    available_soils = [
        "Red Sandy Loam",
        "Black Cotton Soil",
        "Laterite Soil",
        "Clay Loam",
        "Alluvial Soil",
    ]

    return {
        "selected_soil": soil_type,
        "localized_selected_soil": localize_soil_name(soil_type, language),
        "current_temp_c": temp_c,
        "language": language,
        "available_soils": available_soils,
        "available_soils_localized": localize_soil_map(available_soils, language),
        "farmer_crops": farmer_crops,
        "recommended_alternatives": recommended_alternatives[:6],  # top 6 matched
        "all_benchmarks": recommended_alternatives,
    }


@router.post("/profit-comparison")
def post_profit_comparison(
    req: Optional[ProfitComparisonRequest] = None,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("farmer")),
):
    """POST endpoint for crop profit comparison."""
    soil_type = req.soil_type if req and req.soil_type else "Red Sandy Loam"
    temp_c = req.temp_c if req and req.temp_c is not None else 27.0
    language = req.language if req and req.language else "en-IN"
    return get_profit_comparison(
        soil_type=soil_type,
        temp_c=temp_c,
        language=language,
        db=db,
        current_user=current_user,
    )


KCC_SCALE_PER_ACRE: Dict[str, float] = {
    "Paddy": 34000,
    "Areca": 85000,
    "Arecanut": 85000,
    "Ginger": 95000,
    "Corn": 26000,
    "Maize": 26000,
    "Sugarcane": 68000,
    "Tomato": 55000,
    "Vegetables": 50000,
    "Onion": 40000,
    "Banana": 85000,
    "Mango": 45000,
    "Tur": 24000,
    "Groundnut": 28000,
    "Cotton": 36000,
    "Plantation": 85000,
}

KCC_LONG_DURATION_CROPS = {
    "sugarcane",
    "banana",
    "areca",
    "arecanut",
    "plantation",
    "coconut",
    "coffee",
    "tea",
    "pepper",
    "black pepper",
    "mango",
    "ginger",
    "turmeric",
    "rubber",
}

KCC_TENANT_OWNERSHIP_TYPES = {"tenant", "sharecropper", "oral_lessee"}


class KccCalculationRequest(BaseModel):
    crop: str = "Paddy"
    acres: Optional[float] = Field(None, ge=0)
    scale_of_finance_per_acre: Optional[float] = Field(None, ge=0)
    allied_limit: float = Field(0.0, ge=0)
    include_insurance_premium: bool = False
    insurance_premium: float = Field(0.0, ge=0)
    farmer_consent_insurance: bool = False
    ownership_type: Optional[str] = None
    phone_number: Optional[str] = None
    language: Optional[str] = "en-IN"


def _get_optional_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> Optional[Dict[str, Any]]:
    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        return None
    try:
        return get_current_user(credentials=credentials, db=db)
    except HTTPException:
        return None


def _resolve_kcc_crop_duration(crop_name: str) -> tuple[str, int]:
    norm = (crop_name or "paddy").strip().lower()
    if any(k in norm for k in KCC_LONG_DURATION_CROPS):
        return "long_duration", 18
    return "short_duration", 12


def _lookup_farmer_rtc_context(
    db: Session,
    current_user: Optional[Dict[str, Any]] = None,
    phone_number: Optional[str] = None,
) -> Dict[str, Any]:
    """Read saved Sprint 2 RTC ownership_type and total_acres from UserLocation or WhatsAppUserSession."""
    ownership: Optional[str] = None
    total_acres: Optional[float] = None
    source: Optional[str] = None

    uid = str(current_user["id"]) if current_user and current_user.get("id") is not None else None
    phone = (phone_number or (current_user.get("phone_number") if current_user else None) or "").strip() or None

    if uid or phone:
        loc_filters = []
        if uid:
            loc_filters.append(models.UserLocation.user_id == uid)
        if phone:
            loc_filters.append(models.UserLocation.phone_number == phone)
        from sqlalchemy import or_ as _or

        loc = db.query(models.UserLocation).filter(_or(*loc_filters)).first()
        if loc:
            if loc.rtc_ownership_type:
                ownership = loc.rtc_ownership_type.strip().lower()
            acres_val = float(loc.land_acres or 0.0) + (float(loc.land_guntas or 0.0) / 40.0)
            if acres_val > 0:
                total_acres = round(acres_val, 2)
            elif loc.land_hectares and float(loc.land_hectares) > 0:
                total_acres = round(float(loc.land_hectares) * 2.47105, 2)
            if ownership or total_acres is not None:
                source = "user_locations"

    if (ownership is None or total_acres is None) and phone:
        wa_session = (
            db.query(models.WhatsAppUserSession)
            .filter(models.WhatsAppUserSession.phone_number == phone)
            .first()
        )
        if wa_session:
            if ownership is None and wa_session.ownership_type:
                ownership = wa_session.ownership_type.strip().lower()
            if total_acres is None and wa_session.total_acres is not None and float(wa_session.total_acres) > 0:
                total_acres = round(float(wa_session.total_acres), 2)
            if source is None and (ownership or total_acres is not None):
                source = "whatsapp_user_sessions"

    return {"ownership_type": ownership, "total_acres": total_acres, "source": source}


def calculate_kcc_2027_eligibility(
    *,
    crop: str,
    acres: float,
    scale_of_finance_per_acre: float,
    allied_limit: float = 0.0,
    insurance_premium: float = 0.0,
    farmer_consent_insurance: bool = False,
    ownership_type: Optional[str] = None,
    rtc_source: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute KCC drawing limit and eligibility per RBI KCC Directions, 2026 (effective Jan 1, 2027)."""
    eff_acres = max(0.0, float(acres or 0.0))
    eff_scale = max(0.0, float(scale_of_finance_per_acre or 0.0))
    eff_allied = max(0.0, float(allied_limit or 0.0))

    base_crop_limit = round(eff_scale * eff_acres, 2)
    # 10% post-harvest & household consumption counted ONLY ONCE even when crop + allied are combined
    post_harvest_consumption_10pct = round(0.10 * base_crop_limit, 2)
    maintenance_and_tech_20pct = round(0.20 * base_crop_limit, 2)

    applied_insurance_premium = (
        round(max(0.0, float(insurance_premium or 0.0)), 2)
        if farmer_consent_insurance and float(insurance_premium or 0.0) > 0
        else 0.0
    )

    raw_total = (
        base_crop_limit
        + post_harvest_consumption_10pct
        + maintenance_and_tech_20pct
        + eff_allied
        + applied_insurance_premium
    )
    sanctioned_limit = int(round(raw_total / 1000.0) * 1000)

    crop_season_type, repayment_window_months = _resolve_kcc_crop_duration(crop)

    norm_ownership = (ownership_type or "owner").strip().lower()
    is_tenant_like = norm_ownership in KCC_TENANT_OWNERSHIP_TYPES
    documentation_pathway = (
        "Panchayat / local administration cultivation certificate (self-affidavit accepted up to ₹50,000 where certification is difficult)"
        if is_tenant_like
        else "Bhoomi RTC / Pahani extract, FRUITS FID, Aadhaar, and bank passbook"
    )

    is_marginal = 0 < eff_acres <= 2.47
    flexi_kcc_range = "₹10,000 – ₹50,000" if is_marginal else None

    if sanctioned_limit <= 200000:
        collateral_note = "Collateral-free up to ₹2,00,000."
    elif sanctioned_limit <= 300000:
        collateral_note = (
            "Collateral-free up to ₹2,00,000; up to ₹3,00,000 with crop hypothecation and recovery tie-up."
        )
    else:
        collateral_note = (
            "Collateral-free up to ₹2,00,000 (₹3,00,000 with crop hypothecation + recovery tie-up); "
            "mortgage/collateral required above ₹3,00,000."
        )

    subvention_note = (
        "4% net effective rate (7% base minus 3% Prompt Repayment Incentive under MISS) "
        "up to ₹3,00,000 (₹2,00,000 for allied-only). Any ₹5 lakh ceiling increase applies only once formally notified."
    )

    return {
        "framework": "RBI KCC Directions, 2026 (effective Jan 1, 2027)",
        "crop": crop,
        "acres": round(eff_acres, 2),
        "scale_of_finance_per_acre": round(eff_scale, 2),
        "base_crop_limit": base_crop_limit,
        "post_harvest_consumption_10pct": post_harvest_consumption_10pct,
        "consumption_counted_once": True,
        "maintenance_and_tech_20pct": maintenance_and_tech_20pct,
        "maintenance_and_tech_covers": [
            "asset maintenance",
            "soil testing",
            "real-time weather/digital advisory",
            "drone spraying",
            "organic/GAP certification",
        ],
        "allied_limit": round(eff_allied, 2),
        "insurance_premium": applied_insurance_premium,
        "insurance_requires_explicit_consent": True,
        "raw_drawing_limit": round(raw_total, 2),
        "sanctioned_limit": sanctioned_limit,
        "rounded_to_nearest_inr": 1000,
        "tenure_years": 6,
        "crop_season_type": crop_season_type,
        "repayment_window_months": repayment_window_months,
        "eligible": True,
        "ownership_type": norm_ownership,
        "rtc_source": rtc_source,
        "documentation_pathway": documentation_pathway,
        "self_affidavit_limit": 50000 if is_tenant_like else None,
        "is_marginal_farmer": is_marginal,
        "flexi_kcc_range": flexi_kcc_range,
        "collateral_free_limit": 200000,
        "collateral_free_with_tie_up_limit": 300000,
        "collateral_note": collateral_note,
        "base_interest_rate_pct": 7.0,
        "prompt_repayment_incentive_pct": 3.0,
        "net_effective_rate_pct": 4.0,
        "subvention_limit_crop": 300000,
        "subvention_limit_allied_only": 200000,
        "subvention_note": subvention_note,
    }


@router.post("/kcc/calculate")
def calculate_kcc_limit(
    req: KccCalculationRequest,
    db: Session = Depends(get_db),
    current_user: Optional[Dict[str, Any]] = Depends(_get_optional_current_user),
):
    """Calculate KCC drawing limit & eligibility under RBI KCC Directions, 2026 (effective Jan 1, 2027)."""
    rtc_ctx = _lookup_farmer_rtc_context(
        db=db,
        current_user=current_user,
        phone_number=req.phone_number,
    )
    eff_acres = req.acres if req.acres is not None else (rtc_ctx["total_acres"] or 0.0)
    eff_ownership = req.ownership_type or rtc_ctx["ownership_type"] or "owner"

    scale = req.scale_of_finance_per_acre
    if scale is None:
        crop_key = next(
            (k for k in KCC_SCALE_PER_ACRE if k.lower() == (req.crop or "").strip().lower()),
            None,
        )
        if crop_key is None:
            crop_key = next(
                (k for k in KCC_SCALE_PER_ACRE if k.lower() in (req.crop or "").strip().lower()),
                None,
            )
        scale = KCC_SCALE_PER_ACRE.get(crop_key, 34000.0) if crop_key else 34000.0

    ins_consent = bool(req.farmer_consent_insurance or req.include_insurance_premium)
    ins_amount = req.insurance_premium if ins_consent else 0.0

    result = calculate_kcc_2027_eligibility(
        crop=req.crop,
        acres=eff_acres,
        scale_of_finance_per_acre=scale,
        allied_limit=req.allied_limit,
        insurance_premium=ins_amount,
        farmer_consent_insurance=ins_consent,
        ownership_type=eff_ownership,
        rtc_source=rtc_ctx["source"],
    )
    return localize_kcc_result(result, req.language or "en-IN")


@router.get("/advisory")
@router.post("/advisory")
def get_credit_advisory(
    req: Optional[AdvisoryRequest] = None,
    language: str = Query("en-IN", description="Response language code"),
):
    """
    Agricultural Financing & Credit Advisory Hub (supports GET & POST).
    Covers strictly the 6 required areas with highlights, document checklists, and calculator parameters:
    1) Short-Term Crop Loans & Kisan Credit Cards (KCC)
    2) Crop Insurance (PMFBY & Weather-Based)
    3) Warehouse Receipt Financing & Post-Harvest Loans
    4) Long-Term Investment Loans for Farm Modernization
    5) Value-Chain & Allied Sector Financing
    6) Solar Energy Financing (PM-KUSUM)
    """
    eff_lang = (req.language if req and req.language else language) or "en-IN"
    payload = {
        "title": "Agricultural Credit, Schemes & Farm Financing Hub",
        "title_kannada": "ಕೃಷಿ ಸಾಲ, ವಿಮೆ ಮತ್ತು ಸರ್ಕಾರದ ಸಬ್ಸಿಡಿ ಮಾರ್ಗದರ್ಶಿ",
        "credit_pillars": [
            {
                "id": "kcc",
                "title": "Short-Term Crop Loans & Kisan Credit Cards (KCC)",
                "title_kannada": "ಕಿಸಾನ್ ಕ್ರೆಡಿಟ್ ಕಾರ್ಡ್ (KCC) ಮತ್ತು ಅಲ್ಪಾವಧಿ ಬೆಳೆ ಸಾಲ",
                "badge": "4% Effective Interest Rate",
                "badge_color": "emerald",
                "description": "Short-term production credit for seasonal farm expenses (seeds, fertilizer, labor) and working capital for dairy and fisheries.",
                "key_highlights": [
                    "7% standard interest subvention rate with 3% Prompt Repayment Incentive (PRI) = 4% net effective rate up to ₹3,00,000 (₹2,00,000 for allied-only; any ₹5 lakh ceiling increase applies only once formally notified)",
                    "Collateral-free crop loan limit up to ₹2,00,000 (up to ₹3,00,000 with crop hypothecation + recovery tie-up)",
                    "RBI KCC Directions, 2026 (effective Jan 1, 2027): base crop limit + 10% post-harvest/consumption (counted once even with allied) + 20% maintenance & tech (soil testing, weather/digital advisory, drone spraying, organic/GAP certification)",
                    "6-year composite KCC tenure; standardized repayment window of 12 months (short-duration) or 18 months (long-duration crops)",
                    "Tenants, sharecroppers & oral lessees eligible via Panchayat cultivation certificate or self-affidavit up to ₹50,000; Marginal farmers (<= 2.47 acres) get Flexi KCC ₹10,000 – ₹50,000"
                ],
                "required_documents": [
                    "Aadhaar Card and Voter ID / Ration Card",
                    "Bhoomi RTC / Pahani with updated Mutation Extract",
                    "FRUITS (Farmer Registration and Unified Beneficiary Information System) FID Number",
                    "No-Objection Certificate (NOC) from nearby PACS / Co-operative bank",
                    "Cropping pattern declaration verified by Village Accountant"
                ],
                "calculator_defaults": {
                    "base_rate": 7.0,
                    "prompt_rebate": 3.0,
                    "net_rate": 4.0,
                    "max_collateral_free": 200000,
                    "max_dairy_sublimit": 200000,
                    "scale_per_acre": {
                        "Paddy": 34000,
                        "Areca": 85000,
                        "Ginger": 95000,
                        "Corn": 26000,
                        "Sugarcane": 68000,
                        "Tomato": 55000,
                        "Onion": 40000,
                        "Banana": 85000,
                        "Mango": 45000,
                        "Tur": 24000,
                        "Groundnut": 28000,
                        "Cotton": 36000,
                    }
                }
            },
            {
                "id": "insurance",
                "title": "Crop Insurance (Reducing Financial & Weather Risks)",
                "title_kannada": "ಬೆಳೆ ವಿಮೆ (ಹವಾಮಾನ & ಪ್ರಾಕೃತಿಕ ನಷ್ಟ ತಗ್ಗಿಸುವಿಕೆ)",
                "badge": "1.5% - 5% Farmer Premium",
                "badge_color": "blue",
                "description": "Comprehensive insurance safety net from pre-sowing to post-harvest across notified drought, unseasonal rainfall, inundation, and cyclone events.",
                "key_highlights": [
                    "Pradhan Mantri Fasal Bima Yojana (PMFBY): Farmers pay only 1.5% for Rabi, 2% for Kharif, and 5% for Annual Commercial/Horticultural crops",
                    "Remaining premium subsidized 50:50 by Central and Karnataka State Governments",
                    "Automatic coverage for mid-season adversity and prevented sowing (>50% deficit)",
                    "Mandatory 72-hour loss reporting via Krishi Rakshak Helpline 14447 or Samrakshane portal for individual field inundation",
                    "Direct Aadhaar-seeded claim settlement straight into bank accounts without middleman delay"
                ],
                "required_documents": [
                    "Aadhaar Card of cultivating farmer",
                    "Bhoomi RTC indicating current crop entry",
                    "Sowing Certificate issued by Village Accountant / RSK",
                    "Aadhaar-seeded bank passbook copy with IFSC code"
                ],
                "calculator_defaults": {
                    "rabi_rate": 1.5,
                    "kharif_rate": 2.0,
                    "horticulture_rate": 5.0,
                    "reporting_window_hours": 72
                }
            },
            {
                "id": "warehouse",
                "title": "Warehouse Receipt Financing & Post-Harvest Loans",
                "title_kannada": "ಉಗ್ರಾಣ ರಸೀದಿ ಸಾಲ (ಇ-ಎನ್‌ಡಬ್ಲ್ಯೂಆರ್ ಅಡಮಾನ ಸಾಲ)",
                "badge": "Avoid Distress Selling",
                "badge_color": "amber",
                "description": "Pledge electronic Negotiable Warehouse Receipts (e-NWR) to borrow immediate cash at 7-9% interest, avoiding panic sales during harvest gluts and timing market peaks.",
                "key_highlights": [
                    "Borrow up to 75% of the current market value of commodities deposited in WDRA-registered warehouses",
                    "Interest subvention of 2% available for small and marginal farmers with active KCC for up to 6 months",
                    "Avoids immediate post-harvest distress selling when mandi rates dip by 20-30%",
                    "Sell stored produce directly on e-NAM digital auctions when seasonal price charts peak in off-season months",
                    "Free insurance against warehouse fire, burglary, rodent infestation, and quality deterioration"
                ],
                "required_documents": [
                    "WDRA Warehouse Deposit Receipt / Electronic e-NWR Certificate",
                    "Kisan Credit Card (KCC) or Bank Account statement",
                    "Farmer Aadhaar and PAN Card",
                    "Quality assaying and grade certificate issued by the warehouse manager"
                ],
                "calculator_defaults": {
                    "max_loan_to_value": 75.0,
                    "standard_tenure_months": 6,
                    "interest_rate": 7.5
                }
            },
            {
                "id": "modernization",
                "title": "Long-Term Investment Loans for Farm Modernization",
                "title_kannada": "ದೀರ್ಘಾವಧಿ ಕೃಷಿ ಆಧುನೀಕರಣ ಸಾಲ (ಯಂತ್ರೋಪಕರಣ & ಹನಿ ನೀರಾವರಿ)",
                "badge": "NABARD Refinanced",
                "badge_color": "purple",
                "description": "Medium and long-term credit (3 to 9 years) for farm asset creation, drip/sprinkler systems, polyhouses, farm ponds, and tractors.",
                "key_highlights": [
                    "Subsidized term loans for drip/sprinkler micro-irrigation systems integrated with PMKSY 90% subsidy",
                    "Tractor and power tiller loans with 15% margin money and up to 7-year repayment tenure",
                    "Polyhouse, shade-net and high-density horticulture project financing through National Horticulture Board (NHB) capital subsidy",
                    "Farm pond lining and borewell groundwater recharge structures",
                    "Moratorium period of 6 to 18 months before principal repayment begins"
                ],
                "required_documents": [
                    "Detailed Project Report (DPR) or authorized dealer quotation",
                    "RTC land records verifying unencumbered land parcel",
                    "FRUITS ID and 3-year IT return / bank statement",
                    "Approved vendor estimate with GST invoice"
                ],
                "calculator_defaults": {
                    "interest_rate": 8.5,
                    "max_tenure_years": 7,
                    "margin_money_pct": 15.0
                }
            },
            {
                "id": "allied",
                "title": "Value-Chain & Allied Sector Financing",
                "title_kannada": "ಹೈನುಗಾರಿಕೆ & ಮೌಲ್ಯವರ್ಧನೆ ಸಾಲ (Animal Husbandry Infrastructure Fund)",
                "badge": "3% Interest Subvention",
                "badge_color": "teal",
                "description": "Dedicated funding for commercial dairy units, milk chilling, cattle feed preparation, primary sorting/grading, and FPO packhouses.",
                "key_highlights": [
                    "Animal Husbandry Infrastructure Development Fund (AHIDF): 3% interest subvention for 8 years",
                    "NABARD Dairying Entrepreneurship Development Scheme (DEDS) back-ended capital subsidy",
                    "Commercial dairy farm setup for 2 to 20 crossbred cows or graded Murrah buffaloes",
                    "Financing for bulk milk coolers (BMC), silage baling machines, and chaff cutters",
                    "Credit guarantee coverage up to 25% of total project cost via NABSanrakshan"
                ],
                "required_documents": [
                    "Veterinary certificate of animal suitability / breed purchase invoice",
                    "Proof of shed land possession or long-term lease agreement",
                    "Dairy cooperative (KMF / Nandini) milk supply agreement letter",
                    "Aadhaar, PAN, and FRUITS registration"
                ],
                "calculator_defaults": {
                    "interest_rate": 6.5,
                    "subvention_rate": 3.0,
                    "max_tenure_years": 8
                }
            },
            {
                "id": "solar",
                "title": "Solar Energy Financing (PM-KUSUM)",
                "title_kannada": "ಸೌರಶಕ್ತಿ ಕೃಷಿ ಸಾಲ ಹಾಗೂ ಕುಸುಮ್ ಸಬ್ಸಿಡಿ (PM-KUSUM)",
                "badge": "80% Combined Subsidy",
                "badge_color": "rose",
                "description": "Solarization of agricultural pump sets under PM-KUSUM Component B & C. Farmer pays only 20%, with remaining 80% covered by State and Central subsidies.",
                "key_highlights": [
                    "Combined 80% capital subsidy (30% Central MNRE + 50% Karnataka Govt through KREDL Souramitra)",
                    "Farmer contribution capped at only 20%, which can also be financed via collateral-free bank loans",
                    "Zero monthly electricity bills and continuous reliable daytime irrigation for 25 years",
                    "Component C (Feeder solarization): Farmers can sell surplus daytime solar energy back to BESCOM/MESCOM grid for extra annual revenue",
                    "5-year comprehensive maintenance, insurance, and remote IoT monitoring included free"
                ],
                "required_documents": [
                    "Bhoomi RTC record proving agricultural land ownership",
                    "Borewell / Openwell water source certificate",
                    "FRUITS Karnataka ID and Aadhaar card",
                    "Bank passbook copy for subsidy crediting"
                ],
                "calculator_defaults": {
                    "total_system_cost_5hp": 260000,
                    "subsidy_pct": 80.0,
                    "farmer_share_pct": 20.0,
                    "annual_power_savings": 32000
                }
            }
        ]
    }
    return localize_credit_advisory(payload, eff_lang)


from routers.finance_wealth import router as wealth_router

router.include_router(wealth_router)
