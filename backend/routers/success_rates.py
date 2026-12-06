"""
Product & Service Success Rate Engine + Shop Owner & Service Provider Business Ledger API.
"""
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from database import get_db, utc_now
import models
from routers.auth import require_role
import success_rate_service

router = APIRouter(prefix="/api", tags=["success-rates"])


class ReviewCreate(BaseModel):
    entity_id: Optional[int] = None
    entity_name: Optional[str] = None
    entity_type: Optional[str] = "product"
    entity_category: Optional[str] = "machinery"
    contact_phone: Optional[str] = None
    reviewer_role: str = Field("farmer", pattern="^(farmer|shop_owner)$")
    farmer_name: str = Field(..., min_length=1, max_length=150)
    district: Optional[str] = "Karnataka"
    linked_expense_id: Optional[int] = None
    outcome_status: str = Field("success", pattern="^(success|average|complaint)$")
    rating_score: int = Field(5, ge=1, le=5)
    tags: List[str] = Field(default_factory=list)
    comment_text: Optional[str] = None

    @field_validator("farmer_name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Reviewer name cannot be empty")
        return cleaned


class BusinessLedgerCreate(BaseModel):
    business_role: str = Field(..., pattern="^(shop_owner|service_provider)$")
    business_name: str = Field(..., min_length=1, max_length=200)
    district: Optional[str] = "Karnataka"
    entry_date: str = Field(default_factory=lambda: utc_now().strftime("%Y-%m-%d"))
    item_or_service_name: str = Field(..., min_length=1, max_length=200)
    entity_id: Optional[int] = None
    quantity_or_units: float = Field(1.0, gt=0)
    revenue_amount: float = Field(0.0, ge=0)
    expense_cost: float = Field(0.0, ge=0)
    credit_pending: float = Field(0.0, ge=0)
    customer_impression: str = Field("positive", pattern="^(positive|neutral|complaint)$")
    notes: Optional[str] = None


@router.get("/success-rates")
def list_success_rates(
    entity_type: Optional[str] = Query(None, description="product or service_provider"),
    category: Optional[str] = Query(None, description="water_pump, machinery, tools, borewell, mechanic, electrician, contract_service"),
    district: Optional[str] = Query(None, description="Filter by district or state"),
    q: Optional[str] = Query(None, description="Search product, brand, or provider name"),
    limit: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Return ranked products and service providers with weighted success_rate_pct, breakdown, and top tags."""
    items = success_rate_service.query_success_rates(
        db=db,
        entity_type=entity_type,
        category=category,
        district=district,
        q=q,
        limit=limit,
    )
    return {
        "total": len(items),
        "weights": {"farmer_reviews_pct": 60, "shop_logs_pct": 25, "provider_completion_pct": 15},
        "items": items,
    }


@router.get("/success-rates/{entity_id}")
def get_success_rate_detail(entity_id: int, db: Session = Depends(get_db)):
    """Get full weighted success rate metrics and recent reviews for one catalog entity."""
    item = success_rate_service.get_entity_metrics_by_id(db, entity_id)
    if not item:
        raise HTTPException(status_code=404, detail="Catalog entity not found")
    return item


@router.post("/reviews", status_code=201)
def create_verified_review(payload: ReviewCreate, db: Session = Depends(get_db)):
    """
    Submit a farmer or shopkeeper review (optionally linked to a farm expense entry)
    and return the recalculated weighted success_rate_pct.
    """
    entity: Optional[models.CatalogEntity] = None

    if payload.entity_id is not None:
        entity = db.query(models.CatalogEntity).filter(models.CatalogEntity.id == payload.entity_id).first()
        if not entity:
            raise HTTPException(status_code=404, detail="Catalog entity not found")
    elif payload.entity_name and payload.entity_name.strip():
        clean_ename = payload.entity_name.strip()
        entity = (
            db.query(models.CatalogEntity)
            .filter(models.CatalogEntity.name.ilike(clean_ename))
            .first()
        )
        if not entity:
            entity = models.CatalogEntity(
                entity_type=payload.entity_type or "product",
                name=clean_ename,
                category=payload.entity_category or "machinery",
                brand_or_specialty=clean_ename,
                district=payload.district or "Karnataka",
                state="Karnataka",
                contact_phone=payload.contact_phone,
            )
            db.add(entity)
            db.commit()
            db.refresh(entity)
    else:
        raise HTTPException(status_code=400, detail="Either entity_id or entity_name must be provided")

    # If linked to a farm expense, also attach entity_id back onto the expense entry
    if payload.linked_expense_id is not None:
        expense = (
            db.query(models.FarmLedgerEntry)
            .filter(models.FarmLedgerEntry.id == payload.linked_expense_id)
            .first()
        )
        if expense:
            expense.entity_id = entity.id
            if not expense.product_or_provider_name:
                expense.product_or_provider_name = entity.name

    cleaned_tags = [str(t).strip() for t in payload.tags if str(t).strip()]
    review = models.VerifiedReview(
        entity_id=entity.id,
        reviewer_role=payload.reviewer_role,
        farmer_name=payload.farmer_name,
        district=payload.district or entity.district or "Karnataka",
        linked_expense_id=payload.linked_expense_id,
        outcome_status=payload.outcome_status,
        rating_score=payload.rating_score,
        tags=cleaned_tags,
        comment_text=payload.comment_text.strip() if payload.comment_text else None,
    )
    db.add(review)
    db.commit()
    db.refresh(review)

    updated_entity = success_rate_service.get_entity_metrics_by_id(db, entity.id)
    return {
        "success": True,
        "review": success_rate_service._serialize_review(review),
        "entity": updated_entity,
    }


@router.get("/business-ledger")
def get_business_ledger(
    business_role: Optional[str] = Query(None, description="shop_owner or service_provider"),
    business_name: Optional[str] = Query(None),
    district: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _user: Dict[str, Any] = Depends(require_role("agri_shop", "service_provider", "admin")),
):
    """Return daily sales/job entries, profit balance sheet summary, and public success metrics."""
    q = db.query(models.BusinessLedgerEntry)
    if business_role and business_role != "all":
        q = q.filter(models.BusinessLedgerEntry.business_role == business_role)
    if business_name and business_name.strip():
        q = q.filter(models.BusinessLedgerEntry.business_name.ilike(f"%{business_name.strip()}%"))
    if district and district.strip() and district.strip().lower() != "all":
        q = q.filter(models.BusinessLedgerEntry.district.ilike(f"%{district.strip()}%"))

    entries = q.order_by(
        models.BusinessLedgerEntry.entry_date.desc(),
        models.BusinessLedgerEntry.id.desc(),
    ).all()

    total_revenue = sum(float(e.revenue_amount or 0.0) for e in entries)
    total_expense = sum(float(e.expense_cost or 0.0) for e in entries)
    net_profit = total_revenue - total_expense
    total_credit_pending = sum(float(e.credit_pending or 0.0) for e in entries)
    total_units = sum(float(e.quantity_or_units or 0.0) for e in entries)
    positive_count = sum(1 for e in entries if e.customer_impression == "positive")
    neutral_count = sum(1 for e in entries if e.customer_impression == "neutral")
    complaint_count = sum(1 for e in entries if e.customer_impression == "complaint")

    daily_map = defaultdict(lambda: {"date": "", "revenue": 0.0, "expense": 0.0, "net_profit": 0.0, "credit_pending": 0.0})
    product_map = defaultdict(lambda: {"name": "", "entity_id": None, "units": 0.0, "revenue": 0.0, "positive": 0, "neutral": 0, "complaint": 0})

    for e in entries:
        d_key = e.entry_date
        daily_map[d_key]["date"] = d_key
        daily_map[d_key]["revenue"] += float(e.revenue_amount or 0.0)
        daily_map[d_key]["expense"] += float(e.expense_cost or 0.0)
        daily_map[d_key]["net_profit"] += float(e.revenue_amount or 0.0) - float(e.expense_cost or 0.0)
        daily_map[d_key]["credit_pending"] += float(e.credit_pending or 0.0)

        p_key = e.item_or_service_name
        product_map[p_key]["name"] = p_key
        if e.entity_id and product_map[p_key]["entity_id"] is None:
            product_map[p_key]["entity_id"] = e.entity_id
        product_map[p_key]["units"] += float(e.quantity_or_units or 0.0)
        product_map[p_key]["revenue"] += float(e.revenue_amount or 0.0)
        imp = e.customer_impression if e.customer_impression in ("positive", "neutral", "complaint") else "neutral"
        product_map[p_key][imp] += 1

    daily_chart = [
        {
            "date": k,
            "revenue": round(v["revenue"], 2),
            "expense": round(v["expense"], 2),
            "net_profit": round(v["net_profit"], 2),
            "credit_pending": round(v["credit_pending"], 2),
        }
        for k, v in sorted(daily_map.items())
    ]

    # Lookup linked public entity profile(s) for service provider portal
    linked_entity_ids = list({e.entity_id for e in entries if e.entity_id is not None})
    linked_entities = []
    for eid in linked_entity_ids[:10]:
        metrics = success_rate_service.get_entity_metrics_by_id(db, eid)
        if metrics:
            linked_entities.append(metrics)

    return {
        "summary": {
            "total_revenue": round(total_revenue, 2),
            "total_expense": round(total_expense, 2),
            "net_profit": round(net_profit, 2),
            "total_credit_pending": round(total_credit_pending, 2),
            "total_units_or_jobs": round(total_units, 1),
            "positive_count": positive_count,
            "neutral_count": neutral_count,
            "complaint_count": complaint_count,
            "entries_count": len(entries),
        },
        "daily_chart": daily_chart,
        "item_summary": list(product_map.values()),
        "linked_entities": linked_entities,
        "entries": [
            {
                "id": e.id,
                "business_role": e.business_role,
                "business_name": e.business_name,
                "district": e.district,
                "entry_date": e.entry_date,
                "item_or_service_name": e.item_or_service_name,
                "entity_id": e.entity_id,
                "quantity_or_units": e.quantity_or_units,
                "revenue_amount": e.revenue_amount,
                "expense_cost": e.expense_cost,
                "net_profit": round(float(e.revenue_amount or 0.0) - float(e.expense_cost or 0.0), 2),
                "credit_pending": e.credit_pending,
                "customer_impression": e.customer_impression,
                "notes": e.notes,
            }
            for e in entries
        ],
    }


@router.post("/business-ledger", status_code=201)
def create_business_ledger_entry(
    payload: BusinessLedgerCreate,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("agri_shop", "service_provider")),
):
    """Save a daily shop sale or service job entry, update inventory stock if matched, and recalculate success rate."""
    resolved_entity_id = payload.entity_id
    if resolved_entity_id is None:
        # Auto-match catalog entity by business_name (for service providers) or item_or_service_name (for shop products)
        lookup_name = payload.business_name if payload.business_role == "service_provider" else payload.item_or_service_name
        matched = (
            db.query(models.CatalogEntity)
            .filter(models.CatalogEntity.name.ilike(f"%{lookup_name.strip()}%"))
            .first()
        )
        if matched:
            resolved_entity_id = matched.id

    entry = models.BusinessLedgerEntry(
        business_role=payload.business_role,
        business_name=payload.business_name.strip(),
        district=(payload.district or "Karnataka").strip(),
        entry_date=payload.entry_date.strip(),
        item_or_service_name=payload.item_or_service_name.strip(),
        entity_id=resolved_entity_id,
        quantity_or_units=payload.quantity_or_units,
        revenue_amount=payload.revenue_amount,
        expense_cost=payload.expense_cost,
        credit_pending=payload.credit_pending,
        customer_impression=payload.customer_impression,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(entry)

    # Optionally decrement matching ShopInventoryItem stock for the logged-in seller
    updated_inventory_item = None
    inv_q = db.query(models.ShopInventoryItem).filter(
        models.ShopInventoryItem.seller_user_id == current_user["id"]
    )
    clean_item_name = payload.item_or_service_name.strip()
    inv_item = inv_q.filter(models.ShopInventoryItem.item_name.ilike(clean_item_name)).first()
    if inv_item is None and resolved_entity_id is not None:
        inv_item = inv_q.filter(
            models.ShopInventoryItem.catalog_entity_id == resolved_entity_id
        ).first()
    if inv_item is not None and payload.business_role == "shop_owner":
        units_sold = max(1, int(round(float(payload.quantity_or_units or 1))))
        new_stock = max(0, int(inv_item.available_stock or 0) - units_sold)
        inv_item.available_stock = new_stock
        inv_item.is_out_of_stock = new_stock <= 0
        inv_item.updated_at = utc_now()
        updated_inventory_item = inv_item

    db.commit()
    db.refresh(entry)
    if updated_inventory_item is not None:
        db.refresh(updated_inventory_item)

    updated_entity = (
        success_rate_service.get_entity_metrics_by_id(db, resolved_entity_id)
        if resolved_entity_id is not None
        else None
    )

    return {
        "success": True,
        "entry": {
            "id": entry.id,
            "business_role": entry.business_role,
            "business_name": entry.business_name,
            "district": entry.district,
            "entry_date": entry.entry_date,
            "item_or_service_name": entry.item_or_service_name,
            "entity_id": entry.entity_id,
            "quantity_or_units": entry.quantity_or_units,
            "revenue_amount": entry.revenue_amount,
            "expense_cost": entry.expense_cost,
            "net_profit": round(float(entry.revenue_amount or 0.0) - float(entry.expense_cost or 0.0), 2),
            "credit_pending": entry.credit_pending,
            "customer_impression": entry.customer_impression,
            "notes": entry.notes,
        },
        "updated_entity": updated_entity,
        "updated_inventory_item": (
            {
                "id": updated_inventory_item.id,
                "item_name": updated_inventory_item.item_name,
                "available_stock": updated_inventory_item.available_stock,
                "is_out_of_stock": updated_inventory_item.is_out_of_stock,
            }
            if updated_inventory_item is not None
            else None
        ),
    }


@router.delete("/business-ledger/{entry_id}")
def delete_business_ledger_entry(
    entry_id: int,
    db: Session = Depends(get_db),
    _user: Dict[str, Any] = Depends(require_role("agri_shop", "service_provider")),
):
    entry = db.query(models.BusinessLedgerEntry).filter(models.BusinessLedgerEntry.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Business ledger entry not found")
    db.delete(entry)
    db.commit()
    return {"success": True, "deleted_id": entry_id}
