"""
Agri-Only Live News Router — Neon/SQLite DB-First Read with Live RSS Fallback,
Bounded TTL Caching, 9-Topic Classification, Guaranteed Thumbnails,
Multilingual Localization, and Secured Cron Sync (`POST /api/news/sync`).
"""
from datetime import timedelta
import json
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import get_db, utc_now
import models
from news_templates import (
    build_state_fallback_articles,
    format_read_time,
    get_localized_categories,
    normalize_news_lang,
    resolve_location_and_state,
)
from services.agri_news_service import (
    _MEMORY_CACHE,
    apply_fallback_images_to_articles,
    fetch_live_agri_news,
    get_topic_fallback_image,
    load_agri_news_from_db,
    localize_db_articles,
    sync_agri_news_to_db,
)

logger = logging.getLogger("news")
router = APIRouter(prefix="/api/news", tags=["news"])

NEWS_CACHE_TTL_MINUTES = 45
CACHE_STATE_PREFIX = "v2:"


class SyncNewsRequest(BaseModel):
    state: Optional[str] = None


def _cache_state_key(state: str) -> str:
    return f"{CACHE_STATE_PREFIX}{state}"


def _read_news_cache(db: Session, state: str, lang: str) -> Optional[Dict[str, Any]]:
    """Return unexpired cached live payload for (state, lang) if present in `news_cache`."""
    try:
        row = (
            db.query(models.NewsCache)
            .filter(
                models.NewsCache.state == _cache_state_key(state),
                models.NewsCache.lang == lang,
            )
            .first()
        )
        if not row or not row.articles_json:
            return None
        if row.expires_at and row.expires_at < utc_now():
            return None
        parsed = json.loads(row.articles_json)
        if isinstance(parsed, list) and len(parsed) > 0:
            if row.source == "template_fallback":
                return None
            return {
                "articles": parsed,
                "source": row.source or "live_rss",
            }
    except Exception as exc:
        logger.warning("[NewsCache] Read failed for (%s, %s): %s", state, lang, exc)
    return None


def _write_news_cache(
    db: Session,
    state: str,
    lang: str,
    articles: List[Dict[str, Any]],
    source: str,
) -> None:
    """Upsert news payload into `news_cache` keyed by (v2:state, lang) with 45-min TTL."""
    now = utc_now()
    expires_at = now + timedelta(minutes=NEWS_CACHE_TTL_MINUTES)
    payload_json = json.dumps(articles, ensure_ascii=False)
    key = _cache_state_key(state)
    try:
        row = (
            db.query(models.NewsCache)
            .filter(
                models.NewsCache.state == key,
                models.NewsCache.lang == lang,
            )
            .first()
        )
        if row:
            row.articles_json = payload_json
            row.source = source
            row.updated_at = now
            row.expires_at = expires_at
        else:
            row = models.NewsCache(
                state=key,
                lang=lang,
                articles_json=payload_json,
                source=source,
                created_at=now,
                updated_at=now,
                expires_at=expires_at,
            )
            db.add(row)
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.warning("[NewsCache] Write failed for (%s, %s): %s", state, lang, exc)


def _merge_with_topic_fallback(
    live_articles: List[Dict[str, Any]],
    state: str,
    location: str,
    lang: str,
    source_label: str = "live_rss",
) -> tuple[List[Dict[str, Any]], str]:
    """
    Keep ALL live articles in their original order (e.g. `published_at DESC`).
    Only append `news_templates.py` fallback items for topics (1..9) that have zero live articles.
    """
    normalized_live = apply_fallback_images_to_articles(live_articles, lang=lang)
    covered_topics = {int(a["category_id"]) for a in normalized_live}

    if len(covered_topics) == 9 and normalized_live:
        return normalized_live, source_label

    fallback_all = build_state_fallback_articles(state, location, lang)
    merged: List[Dict[str, Any]] = list(normalized_live)
    added_fallback = False

    for fb in fallback_all:
        cid = int(fb["category_id"])
        if cid not in covered_topics:
            item = dict(fb)
            item["topic"] = cid
            item["is_live"] = False
            item["source_url"] = None
            item["action_url"] = None
            item["published_at"] = utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")
            item["image_url"] = get_topic_fallback_image(cid)
            item["fallback_image_url"] = get_topic_fallback_image(cid)
            merged.append(item)
            added_fallback = True

    if not normalized_live:
        return merged, "template_fallback"
    return merged, (f"{source_label}+template_fallback" if added_fallback else source_label)


def _normalize_article_list_for_lang(articles: List[Dict[str, Any]], lang: str) -> List[Dict[str, Any]]:
    """Ensure localized category names, read_time, image fallbacks, and clean language fields."""
    out = apply_fallback_images_to_articles(articles, lang=lang)
    for item in out:
        if lang != "kn":
            item["title_kannada"] = None
            item["summary_kannada"] = None
    return out


async def _get_or_curate_articles(
    db: Session,
    state: str,
    location: str,
    lang: str,
    refresh: bool = False,
) -> Dict[str, Any]:
    """
    Return agricultural news for (state, lang):
      1. Fast bounded in-memory cache (when refresh=False)
      2. Persisted `agri_news_articles` table ordered by `published_at DESC`
      3. Live RSS aggregator fallback ONLY when DB has 0 rows for `state` (or refresh=True)
      4. Template fallback only for any topics lacking live coverage
    """
    if not refresh:
        mem_hit = _MEMORY_CACHE.get((state.lower(), lang))
        if mem_hit and mem_hit.get("articles"):
            merged, gen_src = _merge_with_topic_fallback(
                mem_hit["articles"],
                state,
                location,
                lang,
                source_label=str(mem_hit.get("generation_source") or "live_rss"),
            )
            return {
                "articles": _normalize_article_list_for_lang(merged, lang),
                "cached": True,
                "generation_source": gen_src,
            }

        db_rows = load_agri_news_from_db(db, state=state, lang=lang)
        if db_rows:
            if lang != "en":
                db_cached = _read_news_cache(db, state, lang)
                if db_cached:
                    return {
                        "articles": _normalize_article_list_for_lang(db_cached["articles"], lang),
                        "cached": True,
                        "generation_source": db_cached["source"],
                    }
                localized_rows = await localize_db_articles(db_rows, state=state, lang=lang)
                merged, gen_src = _merge_with_topic_fallback(
                    localized_rows, state, location, lang, source_label="neon_db"
                )
                normalized = _normalize_article_list_for_lang(merged, lang)
                _write_news_cache(db, state, lang, normalized, source=gen_src)
                return {
                    "articles": normalized,
                    "cached": False,
                    "generation_source": gen_src,
                }

            merged, gen_src = _merge_with_topic_fallback(
                db_rows, state, location, lang, source_label="neon_db"
            )
            normalized = _normalize_article_list_for_lang(merged, lang)
            _MEMORY_CACHE.set(
                (state.lower(), "en"),
                {
                    "articles": db_rows,
                    "cached": False,
                    "generation_source": "neon_db",
                    "topics_covered": sorted({int(a["category_id"]) for a in db_rows}),
                    "stats": {},
                },
            )
            return {
                "articles": normalized,
                "cached": False,
                "generation_source": gen_src,
            }

        db_cached = _read_news_cache(db, state, lang)
        if db_cached:
            return {
                "articles": _normalize_article_list_for_lang(db_cached["articles"], lang),
                "cached": True,
                "generation_source": db_cached["source"],
            }

    # DB has 0 rows for `state` (or `refresh=True`): fall back to live RSS ingestion
    live_bundle = await fetch_live_agri_news(
        state=state,
        lang=lang,
        location=location,
        use_cache=not refresh,
        translate_non_english=True,
    )
    live_articles = live_bundle.get("articles") or []
    merged, gen_src = _merge_with_topic_fallback(live_articles, state, location, lang, source_label="live_rss")
    normalized = _normalize_article_list_for_lang(merged, lang)

    if live_articles:
        _write_news_cache(db, state, lang, normalized, source=gen_src)

    return {
        "articles": normalized,
        "cached": bool(live_bundle.get("cached", False)),
        "generation_source": gen_src,
    }


@router.post("/sync")
async def sync_news(
    payload: Optional[SyncNewsRequest] = Body(default=None),
    state: Optional[str] = Query(default=None, description="Indian state to sync (default Karnataka)"),
    x_cron_secret: Optional[str] = Header(default=None, alias="X-Cron-Secret"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    cron_secret: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    """
    Secured cron trigger for syncing live RSS agricultural news into `agri_news_articles`.
    Protected by CRON_SECRET via X-Cron-Secret header, Authorization: Bearer token, or cron_secret query param.
    """
    from routers import alerts as alerts_router

    alerts_router._verify_cron_secret(
        x_cron_secret=x_cron_secret,
        authorization=authorization,
        cron_secret_query=cron_secret,
    )
    raw_state = (payload.state if payload else None) or state or "Karnataka"
    resolved_state, _ = resolve_location_and_state(location=None, state=raw_state)
    summary = await sync_agri_news_to_db(db=db, state=resolved_state)
    # Also clear persisted news_cache rows for this state so localized cache refreshes cleanly
    try:
        db.query(models.NewsCache).filter(
            models.NewsCache.state == _cache_state_key(resolved_state)
        ).delete(synchronize_session=False)
        db.commit()
    except Exception:
        db.rollback()
    logger.info(
        "[AgriNews Sync] state=%s fetched=%d inserted=%d updated=%d pruned=%d",
        summary["state"],
        summary["fetched"],
        summary["inserted"],
        summary["updated"],
        summary["pruned"],
    )
    return summary


@router.get("/categories")
async def list_categories(
    location: Optional[str] = Query(None, description="City or district name"),
    state: Optional[str] = Query(None, description="Optional state name"),
    lang: Optional[str] = Query("en", description="Language code: en, kn, te, ta, hi, mr, ml, gu, pa, bn"),
    db: Session = Depends(get_db),
):
    """Return strictly the 9 curated agricultural news topics localized to `lang` with live counts."""
    norm_lang = normalize_news_lang(lang)
    resolved_state, display_loc = resolve_location_and_state(location, state)
    bundle = await _get_or_curate_articles(db, resolved_state, display_loc, norm_lang, refresh=False)
    counts: Dict[int, int] = {cid: 0 for cid in range(1, 10)}
    for art in bundle["articles"]:
        cid = int(art.get("category_id", 0))
        if cid in counts:
            counts[cid] += 1
    return get_localized_categories(norm_lang, counts=counts)


@router.get("")
@router.get("/")
async def get_articles(
    location: Optional[str] = Query(None, description="City or district name (e.g. Bengaluru, Hyderabad, Pune)"),
    state: Optional[str] = Query(None, description="Optional Indian state name"),
    lang: Optional[str] = Query("en", description="Language code: en, kn, te, ta, hi, mr, ml, gu, pa, bn"),
    refresh: bool = Query(False, description="Bypass cache and re-fetch live RSS agricultural news"),
    category_id: Optional[int] = Query(None, description="Category ID 1 to 9"),
    search: Optional[str] = Query(None, description="Keyword search query"),
    db: Session = Depends(get_db),
):
    """
    Fetch real, genuine agricultural news articles across the 9 essential topics,
    reading from `agri_news_articles` first (ordered by `published_at DESC`),
    and falling back to live RSS ingestion when the DB has 0 rows for the requested state.
    """
    norm_lang = normalize_news_lang(lang)
    resolved_state, display_loc = resolve_location_and_state(location, state)

    bundle = await _get_or_curate_articles(
        db=db,
        state=resolved_state,
        location=display_loc,
        lang=norm_lang,
        refresh=refresh,
    )
    all_articles = bundle["articles"]

    counts: Dict[int, int] = {cid: 0 for cid in range(1, 10)}
    for art in all_articles:
        cid = int(art.get("category_id", 0))
        if cid in counts:
            counts[cid] += 1

    filtered = all_articles
    if category_id is not None:
        filtered = [a for a in filtered if int(a.get("category_id", 0)) == category_id]

    if search and search.strip():
        needle = search.strip().lower()
        filtered = [
            a for a in filtered
            if needle in (a.get("title") or "").lower()
            or needle in (a.get("summary") or "").lower()
            or needle in (a.get("content") or "").lower()
            or needle in (a.get("category_name") or "").lower()
            or needle in (a.get("source") or "").lower()
            or any(needle in str(tk).lower() for tk in (a.get("key_takeaways") or []))
        ]

    return {
        "total": len(filtered),
        "selected_category_id": category_id,
        "state": resolved_state,
        "location": display_loc,
        "lang": norm_lang,
        "cached": bundle["cached"],
        "generation_source": bundle["generation_source"],
        "is_live": any(bool(a.get("is_live")) for a in filtered),
        "categories": get_localized_categories(norm_lang, counts=counts),
        "articles": filtered,
    }


@router.get("/{article_id}")
def get_article_detail(
    article_id: int,
    location: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    lang: Optional[str] = Query("en"),
    db: Session = Depends(get_db),
):
    """Fetch complete detail for a specific agricultural news article."""
    norm_lang = normalize_news_lang(lang)
    resolved_state, display_loc = resolve_location_and_state(location, state)

    # Check persisted agri_news_articles by primary key id first
    db_row = db.query(models.AgriNewsArticle).filter(models.AgriNewsArticle.id == article_id).first()
    if db_row:
        rows = load_agri_news_from_db(db, state=db_row.state, lang=norm_lang, limit=50)
        match = next((a for a in rows if int(a.get("id", -1)) == article_id), None)
        if match:
            return _normalize_article_list_for_lang([match], norm_lang)[0]

    mem_hit = _MEMORY_CACHE.get((resolved_state.lower(), norm_lang))
    cached_pool: List[Dict[str, Any]] = []
    if mem_hit and mem_hit.get("articles"):
        cached_pool = mem_hit["articles"]
    else:
        db_cached = _read_news_cache(db, resolved_state, norm_lang)
        if db_cached:
            cached_pool = db_cached["articles"]

    if cached_pool:
        match = next((a for a in cached_pool if int(a.get("id", -1)) == article_id), None)
        if not match and 1 <= article_id <= 9:
            match = next((a for a in cached_pool if int(a.get("category_id", 0)) == article_id), None)
        if match:
            return _normalize_article_list_for_lang([match], norm_lang)[0]

    if 1 <= article_id <= 9:
        fallback_pool = build_state_fallback_articles(resolved_state, display_loc, norm_lang)
        match = next((a for a in fallback_pool if int(a.get("category_id", 0)) == article_id), None)
        if match:
            match["is_live"] = False
            match["topic"] = article_id
            match["source_url"] = None
            match["published_at"] = utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")
            match["image_url"] = get_topic_fallback_image(article_id)
            match["fallback_image_url"] = get_topic_fallback_image(article_id)
            return match

    a = db.query(models.NewsArticle).filter(models.NewsArticle.id == article_id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Article not found")

    takeaways = []
    if a.key_takeaways:
        try:
            takeaways = json.loads(a.key_takeaways)
        except Exception:
            takeaways = [a.key_takeaways]

    cats = get_localized_categories(norm_lang)
    cat_meta = next((c for c in cats if c["id"] == a.category_id), cats[0])
    fallback_img = get_topic_fallback_image(a.category_id)

    return {
        "id": a.id,
        "topic": a.category_id,
        "category_id": a.category_id,
        "category_name": cat_meta["name"],
        "badge_color": cat_meta.get("badge_color", "emerald"),
        "icon": cat_meta.get("icon", "Newspaper"),
        "title": a.title,
        "title_kannada": a.title_kannada if norm_lang == "kn" else None,
        "summary": a.summary,
        "summary_kannada": a.summary_kannada if norm_lang == "kn" else None,
        "content": a.content,
        "source": a.source,
        "source_url": a.action_url,
        "read_time": a.read_time or format_read_time(3, norm_lang),
        "published_date": a.published_date,
        "published_at": utc_now().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "image_url": a.image_url or fallback_img,
        "fallback_image_url": fallback_img,
        "key_takeaways": takeaways,
        "action_url": a.action_url,
        "voice_query_prompt": a.voice_query_prompt,
        "is_live": False,
    }
