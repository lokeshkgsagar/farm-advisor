"""
Anonymized Agri-Input Demand & Outbreak Intelligence Router.

Exposes:
  - GET /api/insights/demand-radar?district={district}&days=15
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from database import get_db
from routers.auth import get_optional_current_user
from services import demand_intelligence, diversification_service, ledger_scanner_service

router = APIRouter(prefix="/api/insights", tags=["insights"])


@router.get("/demand-radar")
def get_demand_radar_insights(
    district: Optional[str] = Query(None, description="District filter (e.g., Shivamogga, Hassan, Dharwad, or All)"),
    taluk: Optional[str] = Query(None, description="Optional taluk filter"),
    days: int = Query(15, ge=1, le=90, description="Lookback window in days (default 15)"),
    seller_user_id: Optional[int] = Query(None, description="Admin-only optional seller user ID for stock matching"),
    db: Session = Depends(get_db),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_current_user),
):
    """
    Return district/taluk-level anonymized demand & outbreak radar:
      - Privacy threshold: exact counts generalize to '< 5' when fewer than 5 signals
      - 7-day vs. 30-day weekly-average surge detection (>= 1.5x flagged 'Rising Outbreak / High Demand')
      - Shop inventory stock-match opportunities when authenticated as an Agri-Shop / Service Provider
    """
    resolved_seller_id: Optional[int] = None
    if current_user:
        role = current_user.get("role")
        if role == "admin" and seller_user_id is not None:
            resolved_seller_id = seller_user_id
        elif role in ("agri_shop", "service_provider"):
            resolved_seller_id = current_user["id"]

    effective_district = district
    if not effective_district and current_user and current_user.get("role") in ("agri_shop", "service_provider"):
        effective_district = current_user.get("village_or_city")

    return demand_intelligence.get_demand_radar(
        db=db,
        district=effective_district,
        taluk=taluk,
        days=days,
        seller_user_id=resolved_seller_id,
    )


@router.get("/diversification")
def get_diversification_insights(
    district: Optional[str] = Query(None, description="Optional district filter (e.g., Bengaluru, Mysuru, Tumakuru, Shivamogga)"),
    days: int = Query(30, ge=1, le=180, description="Lookback window in days (default 30)"),
    db: Session = Depends(get_db),
):
    """
    Return strictly anonymized pre-season crop diversification insights aggregated by district
    and target_crop, mapped to input_shop_recommendations and machinery_irrigation_recommendations.
    """
    return diversification_service.get_diversification_insights(
        db=db,
        district=district,
        days=days,
    )


@router.get("/verified-purchases")
def get_verified_purchases_insights(
    district: Optional[str] = Query(None, description="Optional district filter (e.g., Shivamogga, Hassan, Bengaluru)"),
    days: int = Query(30, ge=1, le=180, description="Lookback window in days (default 30)"),
    db: Session = Depends(get_db),
):
    """
    Aggregate verified agro-input purchases from FarmLedgerEntry.detected_products
    grouped by district, category, product_name, and active_ingredient.
    Strictly anonymized with configurable privacy threshold flag.
    """
    return ledger_scanner_service.get_verified_purchases_insights(
        db=db,
        district=district,
        days=days,
    )
