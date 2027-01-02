"""
Agri-Only Live News Router — Neon/SQLite DB-First Read with Multi-State
Central ("All India") vs. State Separation, On-Demand State Backfill,
Bounded TTL Caching, 9-Topic Classification, Guaranteed Thumbnails,
Multilingual Localization, and Secured Cron Sync (`POST /api/news/sync`).
"""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
import re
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
    CENTRAL_STATE_LABEL,
    INDIC_LANGS,
    _MEMORY_CACHE,
    apply_fallback_images_to_articles,
    count_fresh_state_articles,
    fetch_live_agri_news,
    get_or_generate_article_brief,
    get_topic_fallback_image,
    has_indic_script,
    is_translation_effective,
    load_agri_news_from_db,
    localize_db_articles,
    normalize_scope,
    sync_agri_news_to_db,
    sync_state_agri_news_to_db,
)

logger = logging.getLogger("news")
router = APIRouter(prefix="/api/news", tags=["news"])

NEWS_CACHE_TTL_MINUTES = 45
CACHE_STATE_PREFIX = "v4:"
ON_DEMAND_SYNC_TIMEOUT_SECONDS = 12.0
MIN_FRESH_STATE_ROWS = 4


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
            norm_lang = normalize_news_lang(lang)
            if norm_lang != "en" and norm_lang in INDIC_LANGS:
                live_articles = [a for a in parsed if isinstance(a, dict) and bool(a.get("is_live", True))]
                if live_articles and not any(
                    has_indic_script(str(a.get("title") or ""))
                    or has_indic_script(str(a.get("summary") or ""))
                    for a in live_articles
                ):
                    logger.info(
                        "[NewsCache] Cache miss for (%s, %s): stale English live articles in cache",
                        state,
                        lang,
                    )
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
    scope: str = "all",
) -> tuple[List[Dict[str, Any]], str]:
    """
    Keep ALL live articles in their original order (e.g. `published_at DESC`).
    When `scope="all"` (or when a scoped request has 0 live articles), append
    `news_templates.py` fallback items for uncovered topics (1..9).
    """
    norm_scope = normalize_scope(scope)
    default_fb_state = CENTRAL_STATE_LABEL if norm_scope == "central" else state
    normalized_live = apply_fallback_images_to_articles(
        live_articles,
        lang=lang,
        default_state=default_fb_state,
    )
    if norm_scope in ("state", "central") and normalized_live:
        return normalized_live, source_label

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
            item["state"] = default_fb_state
            item["scope"] = "central" if default_fb_state == CENTRAL_STATE_LABEL else "state"
            merged.append(item)
            added_fallback = True

    if not normalized_live:
        return merged, "template_fallback"
    return merged, (f"{source_label}+template_fallback" if added_fallback else source_label)


def _normalize_article_list_for_lang(
    articles: List[Dict[str, Any]],
    lang: str,
    default_state: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Ensure localized category names, read_time, image fallbacks, state/scope, and clean language fields."""
    out = apply_fallback_images_to_articles(articles, lang=lang, default_state=default_state)
    for item in out:
        if lang != "kn":
            item["title_kannada"] = None
            item["summary_kannada"] = None
    return out


def _pub_timestamp(article: Dict[str, Any]) -> float:
    raw = str(article.get("published_at") or "").strip()
    if not raw:
        return 0.0
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def _matches_district(article: Dict[str, Any], district_needle: Optional[str]) -> bool:
    if not district_needle:
        return False
    text = f"{article.get('title') or ''} {article.get('summary') or ''}".lower()
    if len(district_needle) <= 4:
        return bool(re.search(rf"\b{re.escape(district_needle)}\b", text))
    return district_needle in text


def _rank_and_interleave_articles(
    articles: List[Dict[str, Any]],
    resolved_state: str,
    district: Optional[str] = None,
    scope: str = "all",
) -> List[Dict[str, Any]]:
    """
    Boost articles mentioning `district`, preserve `published_at DESC` within each bucket,
    and interleave State and Central live articles (~50/50) when `scope="all"` so
    Central articles never bury state news.
    """
    norm_scope = normalize_scope(scope)
    dist_clean = (district or "").strip().lower()
    if not dist_clean or dist_clean == (resolved_state or "").strip().lower() or len(dist_clean) < 3:
        dist_clean = None

    live_items = [a for a in articles if bool(a.get("is_live", True))]
    fallback_items = [a for a in articles if not bool(a.get("is_live", True))]

    state_live = [a for a in live_items if a.get("scope") == "state"]
    central_live = [a for a in live_items if a.get("scope") == "central"]

    state_live.sort(key=lambda a: (0 if _matches_district(a, dist_clean) else 1, -_pub_timestamp(a)))
    central_live.sort(key=lambda a: (0 if _matches_district(a, dist_clean) else 1, -_pub_timestamp(a)))

    if norm_scope == "state":
        ordered_live = state_live
    elif norm_scope == "central":
        ordered_live = central_live
    else:
        ordered_live = []
        s_idx = 0
        c_idx = 0
        while s_idx < len(state_live) and c_idx < len(central_live):
            ordered_live.append(state_live[s_idx])
            ordered_live.append(central_live[c_idx])
            s_idx += 1
            c_idx += 1
        if s_idx < len(state_live):
            ordered_live.extend(state_live[s_idx:])
        if c_idx < len(central_live):
            ordered_live.extend(central_live[c_idx:])

    return ordered_live + fallback_items


def _compute_scope_counts_from_articles(articles: List[Dict[str, Any]]) -> Dict[str, int]:
    state_cnt = sum(1 for a in articles if a.get("scope") == "state")
    central_cnt = sum(1 for a in articles if a.get("scope") == "central")
    return {
        "all": len(articles),
        "state": state_cnt,
        "central": central_cnt,
    }


def _compute_db_scope_counts(db: Session, state: str) -> Optional[Dict[str, int]]:
    try:
        state_cnt = int(
            db.query(models.AgriNewsArticle)
            .filter(models.AgriNewsArticle.state == state)
            .count()
        )
        central_cnt = int(
            db.query(models.AgriNewsArticle)
            .filter(models.AgriNewsArticle.state == CENTRAL_STATE_LABEL)
            .count()
        )
        if state_cnt == 0 and central_cnt == 0:
            return None
        return {
            "all": state_cnt + central_cnt,
            "state": state_cnt,
            "central": central_cnt,
        }
    except Exception:
        return None


async def _maybe_backfill_state(db: Session, state: str) -> None:
    """
    On-demand state backfill: if `state` has fewer than 4 fresh rows (<12h old),
    run `sync_state_agri_news_to_db(db, state)` once with a bounded timeout and
    non-blocking fallback if external RSS fails.
    """
    if not state or state == CENTRAL_STATE_LABEL:
        return
    try:
        fresh_cnt = count_fresh_state_articles(db, state, max_age_hours=12)
        if fresh_cnt >= MIN_FRESH_STATE_ROWS:
            return
        await asyncio.wait_for(
            sync_state_agri_news_to_db(db, state),
            timeout=ON_DEMAND_SYNC_TIMEOUT_SECONDS,
        )
    except Exception as exc:
        logger.warning("[AgriNews Backfill] Non-blocking fallback for state=%s: %s", state, exc)


async def _get_or_curate_articles(
    db: Session,
    state: str,
    location: str,
    lang: str,
    scope: str = "all",
    district: Optional[str] = None,
    refresh: bool = False,
) -> Dict[str, Any]:
    """
    Return agricultural news for (state, scope, lang):
      1. Fast bounded in-memory cache (when refresh=False)
      2. On-demand state backfill if resolved state has < 4 fresh rows (<12h old)
      3. Persisted `agri_news_articles` table queried by `state IN (resolved_state, "All India")`
         (or strictly `[resolved_state]` / `["All India"]`), ranked & interleaved
      4. Live RSS aggregator fallback ONLY when DB has 0 rows (or refresh=True)
      5. Template fallback only for topics lacking live coverage
    """
    norm_scope = normalize_scope(scope)
    effective_district = (district or (location if location and location.lower() != state.lower() else None) or "").strip() or None
    default_fb_state = CENTRAL_STATE_LABEL if norm_scope == "central" else state

    if not refresh:
        mem_hit = _MEMORY_CACHE.get((state.lower(), norm_scope, lang))
        if mem_hit and mem_hit.get("articles"):
            ranked = _rank_and_interleave_articles(
                mem_hit["articles"],
                state,
                district=effective_district,
                scope=norm_scope,
            )
            normalized = _normalize_article_list_for_lang(ranked, lang, default_state=default_fb_state)
            db_counts = _compute_db_scope_counts(db, state)
            return {
                "articles": normalized,
                "cached": True,
                "generation_source": str(mem_hit.get("generation_source") or "live_rss"),
                "scope_counts": db_counts or mem_hit.get("scope_counts") or _compute_scope_counts_from_articles(normalized),
            }

        if norm_scope in ("all", "state"):
            await _maybe_backfill_state(db, state)

        db_rows = load_agri_news_from_db(db, state=state, lang=lang, scope=norm_scope)
        if db_rows:
            db_counts = _compute_db_scope_counts(db, state)
            cache_key_state = f"{state}:{norm_scope}"
            if lang != "en":
                db_cached = _read_news_cache(db, cache_key_state, lang)
                if db_cached:
                    ranked = _rank_and_interleave_articles(
                        db_cached["articles"],
                        state,
                        district=effective_district,
                        scope=norm_scope,
                    )
                    normalized = _normalize_article_list_for_lang(ranked, lang, default_state=default_fb_state)
                    return {
                        "articles": normalized,
                        "cached": True,
                        "generation_source": db_cached["source"],
                        "scope_counts": db_counts or _compute_scope_counts_from_articles(normalized),
                    }
                pre_localized_rows = _rank_and_interleave_articles(
                    db_rows, state, district=effective_district, scope=norm_scope
                )
                localized_rows = await localize_db_articles(
                    pre_localized_rows, state=state, lang=lang, scope=norm_scope
                )
                merged, gen_src = _merge_with_topic_fallback(
                    localized_rows, state, location, lang, source_label="neon_db", scope=norm_scope
                )
                ranked = _rank_and_interleave_articles(
                    merged, state, district=effective_district, scope=norm_scope
                )
                normalized = _normalize_article_list_for_lang(ranked, lang, default_state=default_fb_state)
                if is_translation_effective(pre_localized_rows, localized_rows, lang):
                    _write_news_cache(db, cache_key_state, lang, normalized, source=gen_src)
                else:
                    logger.warning(
                        "[NewsCache] Skipping news_cache write for (%s, %s): translation ineffective",
                        cache_key_state,
                        lang,
                    )
                return {
                    "articles": normalized,
                    "cached": False,
                    "generation_source": gen_src,
                    "scope_counts": db_counts or _compute_scope_counts_from_articles(normalized),
                }

            merged, gen_src = _merge_with_topic_fallback(
                db_rows, state, location, lang, source_label="neon_db", scope=norm_scope
            )
            ranked = _rank_and_interleave_articles(
                merged, state, district=effective_district, scope=norm_scope
            )
            normalized = _normalize_article_list_for_lang(ranked, lang, default_state=default_fb_state)
            _MEMORY_CACHE.set(
                (state.lower(), norm_scope, "en"),
                {
                    "articles": merged,
                    "cached": False,
                    "generation_source": gen_src,
                    "scope_counts": db_counts or _compute_scope_counts_from_articles(normalized),
                    "topics_covered": sorted({int(a["category_id"]) for a in normalized}),
                    "stats": {},
                },
            )
            return {
                "articles": normalized,
                "cached": False,
                "generation_source": gen_src,
                "scope_counts": db_counts or _compute_scope_counts_from_articles(normalized),
            }

        db_cached = _read_news_cache(db, f"{state}:{norm_scope}", lang)
        if db_cached:
            ranked = _rank_and_interleave_articles(
                db_cached["articles"], state, district=effective_district, scope=norm_scope
            )
            normalized = _normalize_article_list_for_lang(ranked, lang, default_state=default_fb_state)
            return {
                "articles": normalized,
                "cached": True,
                "generation_source": db_cached["source"],
                "scope_counts": _compute_scope_counts_from_articles(normalized),
            }

    # DB has 0 rows (or `refresh=True`): fall back to live RSS ingestion
    live_bundle = await fetch_live_agri_news(
        state=state,
        lang=lang,
        location=location,
        use_cache=not refresh,
        translate_non_english=True,
    )
    raw_live = live_bundle.get("articles") or []
    norm_live_all = _normalize_article_list_for_lang(raw_live, lang, default_state=state)
    all_scope_counts = _compute_scope_counts_from_articles(norm_live_all) if norm_live_all else None

    if norm_scope == "state":
        scoped_live = [a for a in norm_live_all if a.get("scope") == "state"]
    elif norm_scope == "central":
        scoped_live = [a for a in norm_live_all if a.get("scope") == "central"]
    else:
        scoped_live = norm_live_all

    merged, gen_src = _merge_with_topic_fallback(
        scoped_live, state, location, lang, source_label="live_rss", scope=norm_scope
    )
    ranked = _rank_and_interleave_articles(
        merged, state, district=effective_district, scope=norm_scope
    )
    normalized = _normalize_article_list_for_lang(ranked, lang, default_state=default_fb_state)

    should_write_cache = bool(scoped_live) and (
        lang == "en"
        or lang not in INDIC_LANGS
        or any(
            has_indic_script(str(a.get("title") or ""))
            or has_indic_script(str(a.get("summary") or ""))
            for a in scoped_live
        )
    )
    if should_write_cache:
        _write_news_cache(db, f"{state}:{norm_scope}", lang, normalized, source=gen_src)

    return {
        "articles": normalized,
        "cached": bool(live_bundle.get("cached", False)),
        "generation_source": gen_src,
        "scope_counts": all_scope_counts or _compute_scope_counts_from_articles(normalized),
    }


@router.post("/sync")
async def sync_news(
    payload: Optional[SyncNewsRequest] = Body(default=None),
    state: Optional[str] = Query(default=None, description="Optional Indian state to sync (omit to sync All India + core states)"),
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
    raw_state = (payload.state if payload else None) or state
    target_state: Optional[str] = None
    if raw_state and raw_state.strip():
        cleaned = raw_state.strip()
        if cleaned.lower() in ("all india", "india", "central"):
            target_state = CENTRAL_STATE_LABEL
        else:
            target_state, _ = resolve_location_and_state(location=None, state=cleaned)

    summary = await sync_agri_news_to_db(db=db, state=target_state)
    # Clear persisted news_cache rows so localized cache refreshes cleanly
    try:
        if target_state and target_state != CENTRAL_STATE_LABEL:
            db.query(models.NewsCache).filter(
                models.NewsCache.state.like(f"{CACHE_STATE_PREFIX}{target_state}%")
            ).delete(synchronize_session=False)
        else:
            db.query(models.NewsCache).filter(
                models.NewsCache.state.like(f"{CACHE_STATE_PREFIX}%")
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
    district: Optional[str] = Query(None, description="Optional district name (alias for location)"),
    state: Optional[str] = Query(None, description="Optional state name"),
    scope: Optional[str] = Query("all", description="Scope filter: all, state, or central"),
    lang: Optional[str] = Query("en", description="Language code: en, kn, te, ta, hi, mr, ml, gu, pa, bn"),
    db: Session = Depends(get_db),
):
    """Return strictly the 9 curated agricultural news topics localized to `lang` with live counts."""
    norm_lang = normalize_news_lang(lang)
    eff_loc = location or district
    resolved_state, display_loc = resolve_location_and_state(eff_loc, state)
    bundle = await _get_or_curate_articles(
        db, resolved_state, display_loc, norm_lang, scope=scope or "all", district=district, refresh=False
    )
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
    district: Optional[str] = Query(None, description="Optional district name (alias for location; boosts matching articles)"),
    state: Optional[str] = Query(None, description="Optional Indian state name"),
    scope: Optional[str] = Query("all", description="Scope filter: all (default), state, or central"),
    lang: Optional[str] = Query("en", description="Language code: en, kn, te, ta, hi, mr, ml, gu, pa, bn"),
    refresh: bool = Query(False, description="Bypass cache and re-fetch live RSS agricultural news"),
    category_id: Optional[int] = Query(None, description="Category ID 1 to 9"),
    category: Optional[int] = Query(None, description="Alias for category_id (1 to 9)"),
    search: Optional[str] = Query(None, description="Keyword search query"),
    db: Session = Depends(get_db),
):
    """
    Fetch real, genuine agricultural news articles across the 9 essential topics,
    reading from `agri_news_articles` first (`state IN (resolved_state, "All India")`
    or filtered by `scope`), triggering on-demand state backfill when a state has
    fewer than 4 fresh rows, and interleaving State + Central items when `scope="all"`.
    """
    norm_lang = normalize_news_lang(lang)
    norm_scope = normalize_scope(scope)
    eff_loc = location or district
    resolved_state, display_loc = resolve_location_and_state(eff_loc, state)
    eff_category_id = category_id if category_id is not None else category

    bundle = await _get_or_curate_articles(
        db=db,
        state=resolved_state,
        location=display_loc,
        lang=norm_lang,
        scope=norm_scope,
        district=district,
        refresh=refresh,
    )
    all_articles = bundle["articles"]

    counts: Dict[int, int] = {cid: 0 for cid in range(1, 10)}
    for art in all_articles:
        cid = int(art.get("category_id", 0))
        if cid in counts:
            counts[cid] += 1

    filtered = all_articles
    if eff_category_id is not None:
        filtered = [a for a in filtered if int(a.get("category_id", 0)) == eff_category_id]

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
        "selected_category_id": eff_category_id,
        "state": resolved_state,
        "location": display_loc,
        "scope": norm_scope,
        "scope_counts": bundle.get("scope_counts") or _compute_scope_counts_from_articles(all_articles),
        "lang": norm_lang,
        "cached": bundle["cached"],
        "generation_source": bundle["generation_source"],
        "is_live": any(bool(a.get("is_live")) for a in filtered),
        "categories": get_localized_categories(norm_lang, counts=counts),
        "articles": filtered,
    }


@router.get("/{article_id}/brief")
async def get_article_brief(
    article_id: str,
    lang: Optional[str] = Query("en", description="Language code: en, kn, te, ta, hi, mr, ml, gu, pa, bn"),
    db: Session = Depends(get_db),
):
    """
    Return a Farmer Brief (`{id, title, summary, key_takeaways, source, source_url, state, scope, enriched}`)
    for an article in `agri_news_articles` (matching integer `id` or string `url_hash`).
    Reuses persisted enriched English brief when already rich; otherwise extracts article
    body text and enriches via Gemini, persisting back to Neon.
    """
    norm_lang = normalize_news_lang(lang)
    brief = await get_or_generate_article_brief(db=db, article_id=article_id, lang=norm_lang)
    if not brief:
        raise HTTPException(status_code=404, detail="Article not found")
    return brief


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
        rows = load_agri_news_from_db(db, state=db_row.state, lang=norm_lang, scope="all", limit=50)
        match = next((a for a in rows if int(a.get("id", -1)) == article_id), None)
        if match:
            return _normalize_article_list_for_lang([match], norm_lang, default_state=db_row.state)[0]

    mem_hit = _MEMORY_CACHE.get((resolved_state.lower(), "all", norm_lang)) or _MEMORY_CACHE.get((resolved_state.lower(), norm_lang))
    cached_pool: List[Dict[str, Any]] = []
    if mem_hit and mem_hit.get("articles"):
        cached_pool = mem_hit["articles"]
    else:
        db_cached = _read_news_cache(db, f"{resolved_state}:all", norm_lang)
        if db_cached:
            cached_pool = db_cached["articles"]

    if cached_pool:
        match = next((a for a in cached_pool if int(a.get("id", -1)) == article_id), None)
        if not match and 1 <= article_id <= 9:
            match = next((a for a in cached_pool if int(a.get("category_id", 0)) == article_id), None)
        if match:
            return _normalize_article_list_for_lang([match], norm_lang, default_state=resolved_state)[0]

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
            match["state"] = resolved_state
            match["scope"] = "state"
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
        "state": resolved_state,
        "scope": "state",
    }
