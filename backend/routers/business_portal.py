"""
Shop Inventory Management & Farmer Offer Search API.
Supports:
- Seller inventory CRUD (/api/shop/inventory) for agri_shop & service_provider
- Public farmer offer search (/api/catalog/search-offers) with strict Monthly Pass priority ranking
"""
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from database import get_db, utc_now
import models
from routers.auth import require_role
from services import demand_intelligence
from services.help_i18n import localize_shop_offer

router = APIRouter(prefix="/api", tags=["shop-inventory"])


def is_monthly_pass_active(user: models.User, now: Optional[datetime] = None) -> bool:
    """Return True if the user currently holds an unexpired Monthly Pass."""
    if user is None or getattr(user, "subscription_plan", "free") != "monthly_pass":
        return False
    exp = getattr(user, "subscription_expires_at", None)
    if exp is None:
        return False
    ref_now = (now or utc_now()).replace(tzinfo=None)
    exp_naive = exp.replace(tzinfo=None) if getattr(exp, "tzinfo", None) is not None else exp
    return exp_naive > ref_now


def serialize_inventory_item(item: models.ShopInventoryItem) -> Dict[str, Any]:
    stock = max(0, int(item.available_stock or 0))
    out_of_stock = bool(item.is_out_of_stock or stock <= 0)
    return {
        "id": item.id,
        "seller_user_id": item.seller_user_id,
        "catalog_entity_id": item.catalog_entity_id,
        "item_name": item.item_name,
        "category": item.category,
        "brand_or_model": item.brand_or_model,
        "unit": item.unit,
        "selling_price_inr": float(item.selling_price_inr),
        "mrp_inr": float(item.mrp_inr) if item.mrp_inr is not None else None,
        "available_stock": stock,
        "is_out_of_stock": out_of_stock,
        "updated_at": item.updated_at.isoformat() if item.updated_at else None,
    }


class InventoryItemCreate(BaseModel):
    item_name: str = Field(..., min_length=1, max_length=200)
    category: str = Field("machinery", min_length=1, max_length=100)
    brand_or_model: Optional[str] = Field(None, max_length=150)
    unit: str = Field("unit", min_length=1, max_length=50)
    selling_price_inr: float = Field(..., ge=0)
    mrp_inr: Optional[float] = Field(None, ge=0)
    available_stock: int = Field(0, ge=0)
    catalog_entity_id: Optional[int] = None
    is_out_of_stock: Optional[bool] = None

    @field_validator("item_name", "category", "unit")
    @classmethod
    def strip_required(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty")
        return cleaned

    @field_validator("brand_or_model")
    @classmethod
    def strip_optional(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class InventoryItemUpdate(BaseModel):
    item_name: Optional[str] = Field(None, min_length=1, max_length=200)
    category: Optional[str] = Field(None, min_length=1, max_length=100)
    brand_or_model: Optional[str] = Field(None, max_length=150)
    unit: Optional[str] = Field(None, min_length=1, max_length=50)
    selling_price_inr: Optional[float] = Field(None, ge=0)
    mrp_inr: Optional[float] = Field(None, ge=0)
    available_stock: Optional[int] = Field(None, ge=0)
    is_out_of_stock: Optional[bool] = None


@router.get("/shop/inventory")
def list_seller_inventory(
    seller_user_id: Optional[int] = Query(None, description="Admin-only optional filter by seller user ID"),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("agri_shop", "service_provider", "admin")),
):
    """List inventory items belonging to the authenticated seller (or specified seller for Admin)."""
    target_user_id = (
        seller_user_id
        if current_user.get("role") == "admin" and seller_user_id is not None
        else current_user["id"]
    )
    seller = db.query(models.User).filter(models.User.id == target_user_id).first()

    rows = (
        db.query(models.ShopInventoryItem)
        .filter(models.ShopInventoryItem.seller_user_id == target_user_id)
        .order_by(models.ShopInventoryItem.is_out_of_stock.asc(), models.ShopInventoryItem.id.desc())
        .all()
    )

    return {
        "total": len(rows),
        "items": [serialize_inventory_item(r) for r in rows],
        "subscription": {
            "subscription_plan": seller.subscription_plan if seller else "free",
            "subscription_expires_at": (
                seller.subscription_expires_at.isoformat()
                if seller and seller.subscription_expires_at
                else None
            ),
            "is_monthly_pass": is_monthly_pass_active(seller) if seller else False,
        },
    }


@router.post("/shop/inventory", status_code=201)
def create_seller_inventory_item(
    payload: InventoryItemCreate,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("agri_shop", "service_provider")),
):
    """Add a new machine, tool, or product to the authenticated seller's live inventory."""
    stock = max(0, int(payload.available_stock or 0))
    if payload.is_out_of_stock is True:
        stock = 0
        out_of_stock = True
    else:
        out_of_stock = stock <= 0

    resolved_catalog_id = payload.catalog_entity_id
    if resolved_catalog_id is not None:
        exists = (
            db.query(models.CatalogEntity.id)
            .filter(models.CatalogEntity.id == resolved_catalog_id)
            .first()
        )
        if not exists:
            raise HTTPException(status_code=404, detail="Linked catalog entity not found")

    item = models.ShopInventoryItem(
        seller_user_id=current_user["id"],
        catalog_entity_id=resolved_catalog_id,
        item_name=payload.item_name,
        category=payload.category.lower(),
        brand_or_model=payload.brand_or_model,
        unit=payload.unit,
        selling_price_inr=float(payload.selling_price_inr),
        mrp_inr=float(payload.mrp_inr) if payload.mrp_inr is not None else None,
        available_stock=stock,
        is_out_of_stock=out_of_stock,
        updated_at=utc_now(),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return serialize_inventory_item(item)


@router.patch("/shop/inventory/{item_id}")
def update_seller_inventory_item(
    item_id: int,
    payload: InventoryItemUpdate,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("agri_shop", "service_provider")),
):
    """Update selling price, stock count, or out-of-stock status for a seller-owned item."""
    item = (
        db.query(models.ShopInventoryItem)
        .filter(models.ShopInventoryItem.id == item_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found")
    if item.seller_user_id != current_user["id"]:
        raise HTTPException(status_code=403, detail="You can only modify your own shop inventory")

    if payload.item_name is not None and payload.item_name.strip():
        item.item_name = payload.item_name.strip()
    if payload.category is not None and payload.category.strip():
        item.category = payload.category.strip().lower()
    if payload.brand_or_model is not None:
        item.brand_or_model = payload.brand_or_model.strip() or None
    if payload.unit is not None and payload.unit.strip():
        item.unit = payload.unit.strip()
    if payload.selling_price_inr is not None:
        item.selling_price_inr = float(payload.selling_price_inr)
    if payload.mrp_inr is not None:
        item.mrp_inr = float(payload.mrp_inr)

    # Stock & out-of-stock synchronization rules
    if payload.is_out_of_stock is True:
        item.is_out_of_stock = True
        item.available_stock = 0
    elif payload.available_stock is not None:
        new_stock = max(0, int(payload.available_stock))
        item.available_stock = new_stock
        item.is_out_of_stock = new_stock <= 0
    elif payload.is_out_of_stock is False:
        item.is_out_of_stock = False
        if int(item.available_stock or 0) <= 0:
            item.available_stock = 1

    item.updated_at = utc_now()
    db.commit()
    db.refresh(item)
    return serialize_inventory_item(item)


@router.delete("/shop/inventory/{item_id}")
def delete_seller_inventory_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_role("agri_shop", "service_provider")),
):
    """Remove an item from the seller's inventory."""
    item = (
        db.query(models.ShopInventoryItem)
        .filter(models.ShopInventoryItem.id == item_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found")
    if item.seller_user_id != current_user["id"]:
        raise HTTPException(status_code=403, detail="You can only delete your own shop inventory")

    db.delete(item)
    db.commit()
    return {"success": True, "deleted_id": item_id}


def query_ranked_shop_offers(
    db: Session,
    q: Optional[str] = None,
    district: Optional[str] = None,
    category: Optional[str] = None,
    tokens: Optional[List[str]] = None,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    Query verified Agri-Shop & Service Provider inventory sorted strictly by:
      1. In-stock + Active Monthly Pass
      2. In-stock + Free tier
      3. Out-of-stock (always last)
    """
    query = (
        db.query(models.ShopInventoryItem, models.User)
        .join(models.User, models.ShopInventoryItem.seller_user_id == models.User.id)
        .filter(
            models.User.role.in_(("agri_shop", "service_provider")),
            models.User.is_verified == True,  # noqa: E712
        )
    )

    if district and district.strip() and district.strip().lower() != "all":
        query = query.filter(models.User.village_or_city.ilike(f"%{district.strip()}%"))

    if category and category.strip() and category.strip().lower() != "all":
        query = query.filter(models.ShopInventoryItem.category.ilike(category.strip()))

    rows = None
    if q and q.strip():
        term = f"%{q.strip()}%"
        rows = query.filter(
            or_(
                models.ShopInventoryItem.item_name.ilike(term),
                models.ShopInventoryItem.brand_or_model.ilike(term),
                models.ShopInventoryItem.category.ilike(term),
                models.User.full_name.ilike(term),
            )
        ).all()
    elif tokens:
        clean_tokens = [t.strip() for t in tokens if t and t.strip()]
        if clean_tokens:
            token_filters = []
            for tok in clean_tokens:
                term = f"%{tok}%"
                token_filters.append(
                    or_(
                        models.ShopInventoryItem.item_name.ilike(term),
                        models.ShopInventoryItem.brand_or_model.ilike(term),
                        models.ShopInventoryItem.category.ilike(term),
                        models.User.full_name.ilike(term),
                    )
                )
            if len(token_filters) == 1:
                rows = query.filter(token_filters[0]).all()
            else:
                rows = query.filter(*token_filters).all()
                if not rows:
                    rows = query.filter(or_(*token_filters)).all()
        else:
            rows = query.all()
    else:
        rows = query.all()

    now = utc_now()
    scored_offers = []
    for item, seller in rows:
        stock = max(0, int(item.available_stock or 0))
        out_of_stock = bool(item.is_out_of_stock or stock <= 0)
        monthly_pass = is_monthly_pass_active(seller, now=now)

        if not out_of_stock and monthly_pass:
            priority_tier = 0
        elif not out_of_stock:
            priority_tier = 1
        else:
            priority_tier = 2

        offer = {
            "id": item.id,
            "catalog_entity_id": item.catalog_entity_id,
            "item_name": item.item_name,
            "category": item.category,
            "brand_or_model": item.brand_or_model,
            "unit": item.unit,
            "selling_price_inr": float(item.selling_price_inr),
            "mrp_inr": float(item.mrp_inr) if item.mrp_inr is not None else None,
            "available_stock": stock,
            "is_out_of_stock": out_of_stock,
            "shop_name": seller.full_name,
            "seller_role": seller.role,
            "seller_user_id": seller.id,
            "linked_entity_id": seller.linked_entity_id,
            "district": seller.village_or_city or "Karnataka",
            "phone_number": seller.phone_number,
            "is_monthly_pass": monthly_pass,
            "subscription_plan": "monthly_pass" if monthly_pass else "free",
            "updated_at": item.updated_at.isoformat() if item.updated_at else None,
        }
        scored_offers.append((priority_tier, float(item.selling_price_inr or 0.0), -stock, item.id, offer))

    scored_offers.sort(key=lambda entry: (entry[0], entry[1], entry[2], entry[3]))
    offers: List[Dict[str, Any]] = [entry[4] for entry in scored_offers]
    if limit is not None and limit > 0:
        return offers[:limit]
    return offers


@router.get("/catalog/search-offers")
def search_catalog_offers(
    background_tasks: BackgroundTasks,
    q: Optional[str] = Query(None, description="Search tool, machine, brand, or shop name"),
    district: Optional[str] = Query(None, description="Filter by seller district/city"),
    category: Optional[str] = Query(None, description="Filter by category: machinery, tools, water_pump, inputs"),
    language: str = Query("en-IN", description="Response language code"),
    db: Session = Depends(get_db),
):
    """
    Search live machine/tool/product pricing & stock across verified Agri-Shops and Service Providers.
    Sorted strictly by:
      1. In-stock + Active Monthly Pass
      2. In-stock + Free tier
      3. Out-of-stock (always last)
    """
    offers = query_ranked_shop_offers(
        db=db,
        q=q,
        district=district,
        category=category,
    )
    if q and q.strip():
        background_tasks.add_task(
            demand_intelligence.record_query_signal_bg,
            signal_source="text_search",
            query_text=q.strip(),
            district=district,
        )
    return {
        "total": len(offers),
        "offers": [localize_shop_offer(o, language) for o in offers],
    }


def _format_whatsapp_digits(phone: Optional[str]) -> Optional[str]:
    digits = re.sub(r"\D", "", str(phone or ""))
    if not digits:
        return None
    if len(digits) == 10:
        return f"91{digits}"
    return digits


@router.get("/shops/match-for-scan")
def match_shops_for_scan(
    district: Optional[str] = Query(None, description="Farmer district (e.g., Hassan, Shivamogga)"),
    recommended_input: Optional[str] = Query(None, description="Recommended treatment / molecule / input"),
    query: Optional[str] = Query(None, description="Search query alias for recommended_input"),
    crop: Optional[str] = Query(None, description="Optional crop name"),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    """
    Match nearby verified Agri-Shops that stock treatments/inputs recommended by a Vision Scan or Voice Advisor.
    Returns price, stock status, phone, and WhatsApp contact details.
    """
    search_text = (recommended_input or query or "").strip()
    norm_district = (
        demand_intelligence.normalize_district_name(district)
        if district and district.strip().lower() not in ("", "all")
        else None
    )
    canonical_crop = demand_intelligence.canonicalize_crop_name(crop) if crop and crop.strip() else None

    # Extract meaningful search tokens from recommended_input / query (and canonical molecule if mapped)
    mol_canon, inferred_cat = demand_intelligence.extract_recommended_molecule_or_product(
        [search_text] if search_text else [],
        fallback_text=search_text,
    )
    token_source = " ".join(p for p in (search_text, mol_canon or "") if p)
    raw_tokens = [
        tok for tok in demand_intelligence._tokenize_terms(token_source)
        if tok not in demand_intelligence._GENERIC_INPUT_TOKENS and not tok.isdigit()
    ]
    # Also include generic tokens if no specific molecule token was extracted
    if not raw_tokens and search_text:
        raw_tokens = list(demand_intelligence._tokenize_terms(search_text))

    # Build district match patterns (district + its known taluks)
    district_terms: List[str] = []
    if norm_district:
        district_terms.append(norm_district.lower())
        for taluk_key, (_t_name, d_name) in demand_intelligence.TALUK_TO_DISTRICT.items():
            if d_name.lower() == norm_district.lower():
                district_terms.append(taluk_key.lower())

    rows = (
        db.query(models.ShopInventoryItem, models.User)
        .join(models.User, models.ShopInventoryItem.seller_user_id == models.User.id)
        .filter(
            models.User.role.in_(("agri_shop", "service_provider")),
            models.User.is_verified == True,  # noqa: E712
        )
        .all()
    )

    now = utc_now()
    scored: List[tuple] = []
    for item, seller in rows:
        seller_loc = (seller.village_or_city or "").lower()
        seller_dist_norm = demand_intelligence.normalize_district_name(seller.village_or_city) or ""
        if norm_district:
            matches_dist = (
                seller_dist_norm.lower() == norm_district.lower()
                or any(dt in seller_loc for dt in district_terms)
            )
            if not matches_dist:
                continue

        item_blob = f"{item.item_name or ''} {item.brand_or_model or ''} {item.category or ''}".lower()
        item_tokens = demand_intelligence._tokenize_terms(item_blob)

        token_hits = 0
        if raw_tokens:
            token_hits = sum(1 for tok in raw_tokens if tok in item_tokens or tok in item_blob)
            cat_match = bool(inferred_cat and (item.category or "").lower() == inferred_cat.lower())
            if token_hits == 0 and not cat_match:
                continue
        elif inferred_cat and (item.category or "").lower() != inferred_cat.lower():
            continue

        stock = max(0, int(item.available_stock or 0))
        out_of_stock = bool(item.is_out_of_stock or stock <= 0)
        monthly_pass = is_monthly_pass_active(seller, now=now)
        priority_tier = 0 if (not out_of_stock and monthly_pass) else (1 if not out_of_stock else 2)

        wa_digits = _format_whatsapp_digits(seller.phone_number)
        wa_url = f"https://wa.me/{wa_digits}" if wa_digits else None

        match_entry = {
            "shop_id": seller.id,
            "shop_name": seller.full_name,
            "seller_role": seller.role,
            "linked_entity_id": seller.linked_entity_id,
            "district": seller_dist_norm or seller.village_or_city or "Karnataka",
            "location": seller.village_or_city,
            "verified": bool(seller.is_verified),
            "item_id": item.id,
            "item_name": item.item_name,
            "brand_or_model": item.brand_or_model,
            "category": item.category,
            "unit": item.unit,
            "price_inr": float(item.selling_price_inr),
            "selling_price_inr": float(item.selling_price_inr),
            "mrp_inr": float(item.mrp_inr) if item.mrp_inr is not None else None,
            "available_stock": stock,
            "stock_status": "out_of_stock" if out_of_stock else "in_stock",
            "in_stock": not out_of_stock,
            "phone": seller.phone_number,
            "phone_number": seller.phone_number,
            "whatsapp_number": wa_digits or seller.phone_number,
            "whatsapp_url": wa_url,
            "is_monthly_pass": monthly_pass,
        }
        scored.append((priority_tier, -token_hits, float(item.selling_price_inr or 0.0), -stock, item.id, match_entry))

    scored.sort(key=lambda e: (e[0], e[1], e[2], e[3], e[4]))
    shops = [e[5] for e in scored[:limit]]

    return {
        "district": norm_district or "All Districts",
        "recommended_input": search_text or None,
        "crop": canonical_crop,
        "total": len(shops),
        "shops": shops,
    }
