"""
Closed-Loop Product & Service Success Rate Calculation Engine.

Weights:
- Farmer Expense-Verified Reviews: 60% (0.60)
- Shop Owner Daily Sales / Return Logs: 25% (0.25)
- Service Provider Repeat / Completion Score: 15% (0.15)
Normalizes cleanly across whichever data sources currently exist for an entity.
"""
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional
from sqlalchemy import or_
from sqlalchemy.orm import Session

import models

FARMER_WEIGHT = 0.60
SHOP_WEIGHT = 0.25
PROVIDER_WEIGHT = 0.15

REVIEW_OUTCOME_SCORE = {
    "success": 100.0,
    "average": 60.0,
    "complaint": 15.0,
}

IMPRESSION_SCORE = {
    "positive": 96.0,
    "neutral": 62.0,
    "complaint": 15.0,
}


def _review_to_score(review: models.VerifiedReview) -> float:
    outcome_val = REVIEW_OUTCOME_SCORE.get((review.outcome_status or "average").lower(), 60.0)
    rating_val = max(1, min(5, int(review.rating_score or 3))) * 20.0
    return round(0.55 * outcome_val + 0.45 * rating_val, 2)


def _serialize_review(r: models.VerifiedReview) -> Dict[str, Any]:
    return {
        "id": r.id,
        "entity_id": r.entity_id,
        "reviewer_role": r.reviewer_role,
        "farmer_name": r.farmer_name,
        "district": r.district,
        "linked_expense_id": r.linked_expense_id,
        "is_expense_verified": r.linked_expense_id is not None,
        "outcome_status": r.outcome_status,
        "rating_score": r.rating_score,
        "tags": r.tags if isinstance(r.tags, list) else [],
        "comment_text": r.comment_text,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


def compute_entity_metrics(
    entity: models.CatalogEntity,
    reviews: List[models.VerifiedReview],
    business_logs: List[models.BusinessLedgerEntry],
) -> Dict[str, Any]:
    """Compute weighted success_rate_pct and breakdown for a single CatalogEntity."""
    farmer_reviews = [r for r in reviews if (r.reviewer_role or "farmer") == "farmer"]
    shop_reviews = [r for r in reviews if r.reviewer_role == "shop_owner"]
    shop_logs = [l for l in business_logs if l.business_role == "shop_owner"]
    provider_logs = [l for l in business_logs if l.business_role == "service_provider"]

    active_buckets: List[tuple[float, float]] = []

    # 1. Farmer Reviews (60% weight) — expense-verified reviews carry 1.25x internal weight
    farmer_score: Optional[float] = None
    if farmer_reviews:
        weighted_sum = 0.0
        total_w = 0.0
        for r in farmer_reviews:
            w = 1.25 if r.linked_expense_id is not None else 1.0
            weighted_sum += _review_to_score(r) * w
            total_w += w
        farmer_score = round(weighted_sum / total_w, 1)
        active_buckets.append((farmer_score, FARMER_WEIGHT))

    # 2. Shop Owner Sales / Return Logs & Shop Reviews (25% weight)
    shop_score: Optional[float] = None
    if shop_reviews or shop_logs:
        s_sum = 0.0
        s_w = 0.0
        for r in shop_reviews:
            s_sum += _review_to_score(r) * 1.2
            s_w += 1.2
        for log in shop_logs:
            units = max(1.0, min(float(log.quantity_or_units or 1.0), 10.0))
            sc = IMPRESSION_SCORE.get((log.customer_impression or "positive").lower(), 62.0)
            s_sum += sc * units
            s_w += units
        if s_w > 0:
            shop_score = round(s_sum / s_w, 1)
            active_buckets.append((shop_score, SHOP_WEIGHT))

    # 3. Service Provider Repeat / Completion Score (15% weight)
    provider_score: Optional[float] = None
    if provider_logs:
        p_sum = 0.0
        p_w = 0.0
        positive_jobs = 0
        for log in provider_logs:
            imp = (log.customer_impression or "positive").lower()
            if imp == "positive":
                positive_jobs += 1
            sc = IMPRESSION_SCORE.get(imp, 62.0)
            units = max(1.0, min(float(log.quantity_or_units or 1.0), 5.0))
            p_sum += sc * units
            p_w += units
        if p_w > 0:
            base_p = p_sum / p_w
            repeat_bonus = min(3.0, positive_jobs * 0.75) if positive_jobs >= 2 else 0.0
            provider_score = round(min(100.0, base_p + repeat_bonus), 1)
            active_buckets.append((provider_score, PROVIDER_WEIGHT))

    if active_buckets:
        total_active_weight = sum(w for _, w in active_buckets)
        raw_pct = sum(score * w for score, w in active_buckets) / total_active_weight
        success_rate_pct = round(max(0.0, min(100.0, raw_pct)), 1)
    else:
        success_rate_pct = 0.0

    # Counts
    expense_verified_count = sum(1 for r in farmer_reviews if r.linked_expense_id is not None)
    complaint_count = sum(
        1 for r in reviews if (r.outcome_status or "").lower() == "complaint"
    ) + sum(
        1 for l in business_logs if (l.customer_impression or "").lower() == "complaint"
    )

    # Tags aggregation
    all_tags: Counter = Counter()
    praise_tags_counter: Counter = Counter()
    complaint_tags_counter: Counter = Counter()
    for r in reviews:
        r_tags = r.tags if isinstance(r.tags, list) else []
        for t in r_tags:
            cleaned = str(t).strip()
            if not cleaned:
                continue
            all_tags[cleaned] += 1
            if (r.outcome_status or "").lower() == "complaint":
                complaint_tags_counter[cleaned] += 1
            else:
                praise_tags_counter[cleaned] += 1

    sorted_reviews = sorted(
        reviews,
        key=lambda r: (r.created_at.isoformat() if r.created_at else "", r.id),
        reverse=True,
    )

    return {
        "id": entity.id,
        "entity_type": entity.entity_type,
        "name": entity.name,
        "category": entity.category,
        "brand_or_specialty": entity.brand_or_specialty,
        "district": entity.district,
        "state": entity.state,
        "contact_phone": entity.contact_phone,
        "success_rate_pct": success_rate_pct,
        "total_reviews": len(reviews),
        "farmer_verified_count": len(farmer_reviews),
        "expense_verified_count": expense_verified_count,
        "shop_log_count": len(shop_reviews) + len(shop_logs),
        "provider_log_count": len(provider_logs),
        "business_log_count": len(business_logs),
        "complaint_count": complaint_count,
        "top_tags": [tag for tag, _ in all_tags.most_common(4)],
        "praise_tags": [tag for tag, _ in praise_tags_counter.most_common(3)],
        "complaint_tags": [tag for tag, _ in complaint_tags_counter.most_common(3)],
        "score_breakdown": {
            "farmer_score": farmer_score,
            "farmer_weight_pct": 60,
            "farmer_count": len(farmer_reviews),
            "shop_score": shop_score,
            "shop_weight_pct": 25,
            "shop_count": len(shop_reviews) + len(shop_logs),
            "provider_score": provider_score,
            "provider_weight_pct": 15,
            "provider_count": len(provider_logs),
        },
        "recent_reviews": [_serialize_review(r) for r in sorted_reviews[:5]],
    }


def query_success_rates(
    db: Session,
    entity_type: Optional[str] = None,
    category: Optional[str] = None,
    district: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    """Query, score, and rank catalog entities with optional filters."""
    query = db.query(models.CatalogEntity)

    if entity_type and entity_type.strip().lower() not in ("", "all"):
        query = query.filter(models.CatalogEntity.entity_type == entity_type.strip())

    if category and category.strip().lower() not in ("", "all"):
        query = query.filter(models.CatalogEntity.category == category.strip())

    if district and district.strip().lower() not in ("", "all"):
        d_term = f"%{district.strip()}%"
        query = query.filter(
            or_(
                models.CatalogEntity.district.ilike(d_term),
                models.CatalogEntity.state.ilike(d_term),
            )
        )

    if q and q.strip():
        tokens = [tok.strip() for tok in q.strip().split() if len(tok.strip()) >= 2]
        if not tokens:
            tokens = [q.strip()]
        # Match any meaningful token across name, brand, category, district
        token_filters = []
        for tok in tokens:
            term = f"%{tok}%"
            token_filters.append(
                or_(
                    models.CatalogEntity.name.ilike(term),
                    models.CatalogEntity.brand_or_specialty.ilike(term),
                    models.CatalogEntity.category.ilike(term),
                    models.CatalogEntity.district.ilike(term),
                    models.CatalogEntity.state.ilike(term),
                )
            )
        if len(token_filters) == 1:
            query = query.filter(token_filters[0])
        else:
            # Prefer entities matching all tokens; fall back to any-token match if empty
            all_match = query.filter(*token_filters).all()
            if all_match:
                entities = all_match
            else:
                entities = query.filter(or_(*token_filters)).all()
            return _score_and_sort_entities(db, entities, limit)

    entities = query.all()
    return _score_and_sort_entities(db, entities, limit)


def _score_and_sort_entities(
    db: Session,
    entities: List[models.CatalogEntity],
    limit: int,
) -> List[Dict[str, Any]]:
    if not entities:
        return []

    entity_ids = [e.id for e in entities]
    reviews = (
        db.query(models.VerifiedReview)
        .filter(models.VerifiedReview.entity_id.in_(entity_ids))
        .all()
    )
    logs = (
        db.query(models.BusinessLedgerEntry)
        .filter(models.BusinessLedgerEntry.entity_id.in_(entity_ids))
        .all()
    )

    reviews_by_entity: Dict[int, List[models.VerifiedReview]] = defaultdict(list)
    for r in reviews:
        reviews_by_entity[r.entity_id].append(r)

    logs_by_entity: Dict[int, List[models.BusinessLedgerEntry]] = defaultdict(list)
    for l in logs:
        if l.entity_id is not None:
            logs_by_entity[l.entity_id].append(l)

    scored = [
        compute_entity_metrics(e, reviews_by_entity[e.id], logs_by_entity[e.id])
        for e in entities
    ]

    scored.sort(
        key=lambda item: (
            item["success_rate_pct"],
            item["total_reviews"] + item["business_log_count"],
            -item["complaint_count"],
        ),
        reverse=True,
    )
    return scored[:limit]


def get_entity_metrics_by_id(db: Session, entity_id: int) -> Optional[Dict[str, Any]]:
    entity = db.query(models.CatalogEntity).filter(models.CatalogEntity.id == entity_id).first()
    if not entity:
        return None
    reviews = (
        db.query(models.VerifiedReview)
        .filter(models.VerifiedReview.entity_id == entity_id)
        .all()
    )
    logs = (
        db.query(models.BusinessLedgerEntry)
        .filter(models.BusinessLedgerEntry.entity_id == entity_id)
        .all()
    )
    return compute_entity_metrics(entity, reviews, logs)
