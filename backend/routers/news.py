"""
Agri-Only Curated News Router — Location- & Language-Aware with SQLite Caching.
Curates 9 foundational agricultural topics tailored to the farmer's Indian State/Location
and native language, cached by (state, lang) in `news_cache`.
"""
import asyncio
from datetime import datetime, timedelta
import json
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import config
from database import get_db
import language_config
import models
from news_templates import (
    CATEGORY_META,
    LANG_DISPLAY_NAMES,
    build_state_fallback_articles,
    format_read_time,
    get_localized_categories,
    get_state_profile,
    normalize_news_lang,
    resolve_location_and_state,
)

try:
    from google import genai
    from google.genai import types as gtypes
    HAS_GENAI_SDK = True
except ImportError:
    genai = None
    gtypes = None
    HAS_GENAI_SDK = False

logger = logging.getLogger("news")
router = APIRouter(prefix="/api/news", tags=["news"])

NEWS_CACHE_TTL_HOURS = 12
CANDIDATE_MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash"]


class GeneratedNewsItemSchema(BaseModel):
    category_id: int = Field(..., ge=1, le=9)
    title: str
    summary: str
    content: str
    source: str
    read_time_minutes: int = Field(3, ge=1, le=10)
    key_takeaways: List[str] = Field(..., min_length=2, max_length=4)
    voice_query_prompt: str


class CuratedNewsResponseSchema(BaseModel):
    articles: List[GeneratedNewsItemSchema] = Field(..., min_length=1, max_length=9)


def _read_news_cache(db: Session, state: str, lang: str) -> Optional[Dict[str, Any]]:
    """Return unexpired cached 9-article payload for (state, lang) if present."""
    try:
        row = (
            db.query(models.NewsCache)
            .filter(
                models.NewsCache.state == state,
                models.NewsCache.lang == lang,
            )
            .first()
        )
        if not row or not row.articles_json:
            return None
        if row.expires_at and row.expires_at < datetime.utcnow():
            return None
        parsed = json.loads(row.articles_json)
        if isinstance(parsed, list) and len(parsed) >= 9:
            return {
                "articles": parsed,
                "source": row.source or "cache",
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
    """Upsert curated 9-article payload into `news_cache` keyed by (state, lang)."""
    now = datetime.utcnow()
    expires_at = now + timedelta(hours=NEWS_CACHE_TTL_HOURS)
    payload_json = json.dumps(articles, ensure_ascii=False)
    try:
        row = (
            db.query(models.NewsCache)
            .filter(
                models.NewsCache.state == state,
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
                state=state,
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


def _build_gemini_prompt(state: str, location: str, lang: str) -> str:
    profile = get_state_profile(state, location)
    target_lang_name = LANG_DISPLAY_NAMES.get(lang, "English")
    pure_script_rule = language_config.build_pure_script_prompt_rule(lang)
    pure_script_bullet = f"\n- {pure_script_rule}" if pure_script_rule else ""
    topics_lines = "\n".join(
        f"  {c['id']}. {c['names']['en']} (local topic name: {c['names'].get(lang, c['names']['en'])})"
        for c in CATEGORY_META
    )
    place_label = location if location and location.lower() != state.lower() else state

    return f"""You are Farm Advisor's Agricultural News Curator for India.
Curate exactly 9 strictly agricultural news & advisory articles for farmers in **{place_label}, {state}**, covering all 9 topics below (one article per category_id 1 through 9).

TARGET LANGUAGE: **{target_lang_name}** (code: `{lang}`)
CRITICAL LANGUAGE RULES:
- Write EVERY field (`title`, `summary`, `content`, `source`, `key_takeaways`, `voice_query_prompt`) natively and naturally in **{target_lang_name}**.
- Do NOT write Kannada text when `lang` is not `kn`. Do NOT include untranslated English words, acronyms, or paragraphs when `lang` is an Indic language.{pure_script_bullet}

GROUNDING CONTEXT FOR {state} ({place_label}):
- State Agriculture Dept & Portal: {profile['agri_dept']}
- State Dairy Federation & Incentive: {profile['dairy_fed']} ({profile['dairy_scheme']})
- Major Mandi Crops & Markets: {profile['mandi_crops']} at {profile['mandi_centers']} (typical rates: {profile['mandi_rate']})
- Farm Mechanization Scheme: {profile['machinery_scheme']}
- Solar Pump Scheme & Agency: {profile['solar_scheme']} ({profile['solar_agency']})
- Weather & Met Agency: {profile['weather_agency']} ({profile['weather_zone']})
- Crop Insurance Portal: {profile['insurance_portal']}
- Agricultural University / KVK: {profile['agri_university']}
- Farmer Support Scheme: {profile['state_support_scheme']}

STRICT 9 ESSENTIAL AGRICULTURAL TOPICS (generate exactly 1 article for each category_id 1..9):
{topics_lines}

For each article return:
- `category_id`: integer 1 to 9
- `title`: crisp, informative news headline in {target_lang_name} referencing {state}/{place_label} realities
- `summary`: 1-2 sentence practical summary in {target_lang_name}
- `content`: 2-3 sentence actionable farmer brief in {target_lang_name} mentioning real portals, crops, or agencies in {state}
- `source`: credible {state} agency/institution name in {target_lang_name}
- `read_time_minutes`: integer between 2 and 5
- `key_takeaways`: array of exactly 3 concise bullet strings in {target_lang_name}
- `voice_query_prompt`: natural farmer question in {target_lang_name} to ask the voice assistant
"""


async def _generate_news_via_gemini(state: str, location: str, lang: str) -> Optional[List[Dict[str, Any]]]:
    """Call Gemini with structured JSON output to generate all 9 localized state-specific articles."""
    if not HAS_GENAI_SDK or not config.has_gemini():
        return None

    client = genai.Client(
        api_key=config.GEMINI_API_KEY,
        http_options=gtypes.HttpOptions(
            timeout=25000,
            retry_options=gtypes.HttpRetryOptions(attempts=1),
        ),
    )
    prompt = _build_gemini_prompt(state, location, lang)
    target_lang_name = LANG_DISPLAY_NAMES.get(lang, "English")
    pure_script_rule = language_config.build_pure_script_prompt_rule(lang)
    pure_script_suffix = f" {pure_script_rule}" if pure_script_rule else ""

    for model_name in CANDIDATE_MODELS:
        try:
            response = await asyncio.to_thread(
                client.models.generate_content,
                model=model_name,
                contents=[prompt],
                config=gtypes.GenerateContentConfig(
                    system_instruction=(
                        f"You curate verified Indian agricultural news strictly in {target_lang_name}.{pure_script_suffix} "
                        f"Output valid JSON matching the schema with all 9 categories (1..9) tailored to {state}."
                    ),
                    response_mime_type="application/json",
                    response_schema=CuratedNewsResponseSchema,
                    max_output_tokens=6000,
                    thinking_config=gtypes.ThinkingConfig(thinking_level="LOW"),
                ),
            )
            raw_text = (response.text or "").strip()
            if not raw_text:
                continue
            parsed = json.loads(raw_text)
            raw_articles = parsed.get("articles") if isinstance(parsed, dict) else None
            if not isinstance(raw_articles, list) or not raw_articles:
                continue

            # Build baseline fallback map so every category 1..9 is guaranteed present
            fallback_list = build_state_fallback_articles(state, location, lang)
            by_cat: Dict[int, Dict[str, Any]] = {a["category_id"]: a for a in fallback_list}
            cats_by_id = {c["id"]: c for c in get_localized_categories(lang)}
            today_str = datetime.utcnow().strftime("%d %b %Y")

            for item in raw_articles:
                if not isinstance(item, dict):
                    continue
                cid = item.get("category_id")
                if not isinstance(cid, int) or cid < 1 or cid > 9:
                    continue
                cat = cats_by_id[cid]
                minutes = int(item.get("read_time_minutes") or 3)
                minutes = max(1, min(10, minutes))
                takeaways = [str(t).strip() for t in (item.get("key_takeaways") or []) if str(t).strip()]
                if not takeaways:
                    takeaways = by_cat[cid]["key_takeaways"]
                by_cat[cid] = {
                    "id": cid,
                    "category_id": cid,
                    "category_name": cat["name"],
                    "badge_color": cat["badge_color"],
                    "icon": cat["icon"],
                    "title": str(item.get("title") or by_cat[cid]["title"]).strip(),
                    "title_kannada": None,
                    "summary": str(item.get("summary") or by_cat[cid]["summary"]).strip(),
                    "summary_kannada": None,
                    "content": str(item.get("content") or by_cat[cid]["content"]).strip(),
                    "source": str(item.get("source") or by_cat[cid]["source"]).strip(),
                    "read_time_minutes": minutes,
                    "read_time": format_read_time(minutes, lang),
                    "published_date": today_str,
                    "image_url": None,
                    "key_takeaways": takeaways[:4],
                    "action_url": None,
                    "voice_query_prompt": str(
                        item.get("voice_query_prompt") or by_cat[cid]["voice_query_prompt"]
                    ).strip(),
                }

            return [by_cat[cid] for cid in range(1, 10)]
        except Exception as exc:
            logger.warning("[News Gemini] Model %s failed for (%s, %s): %s", model_name, state, lang, exc)
            continue

    return None


async def _get_or_curate_articles(
    db: Session,
    state: str,
    location: str,
    lang: str,
    refresh: bool = False,
) -> Dict[str, Any]:
    """Return all 9 curated articles for (state, lang), hitting `news_cache` unless `refresh=True`."""
    if not refresh:
        cached = _read_news_cache(db, state, lang)
        if cached:
            # Ensure localized category names & no leaked Kannada subtitles on cached rows
            cats_by_id = {c["id"]: c for c in get_localized_categories(lang)}
            normalized_articles = []
            for a in cached["articles"]:
                cid = int(a.get("category_id", 1))
                cat = cats_by_id.get(cid, cats_by_id[1])
                minutes = int(a.get("read_time_minutes") or 3)
                item = dict(a)
                item["category_name"] = cat["name"]
                item["badge_color"] = cat["badge_color"]
                item["icon"] = cat["icon"]
                item["read_time_minutes"] = minutes
                item["read_time"] = a.get("read_time") or format_read_time(minutes, lang)
                if lang != "kn":
                    item["title_kannada"] = None
                    item["summary_kannada"] = None
                normalized_articles.append(item)
            return {
                "articles": normalized_articles,
                "cached": True,
                "generation_source": cached["source"],
            }

    generated = await _generate_news_via_gemini(state, location, lang)
    if generated:
        _write_news_cache(db, state, lang, generated, source="gemini")
        return {
            "articles": generated,
            "cached": False,
            "generation_source": "gemini",
        }

    fallback = build_state_fallback_articles(state, location, lang)
    _write_news_cache(db, state, lang, fallback, source="template_fallback")
    return {
        "articles": fallback,
        "cached": False,
        "generation_source": "template_fallback",
    }


@router.get("/categories")
async def list_categories(
    location: Optional[str] = Query(None, description="City or district name"),
    state: Optional[str] = Query(None, description="Optional state name"),
    lang: Optional[str] = Query("en", description="Language code: en, kn, te, ta, hi, mr, ml, gu, pa, bn"),
    db: Session = Depends(get_db),
):
    """Return strictly the 9 curated agricultural news topics localized to `lang` with counts."""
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
    refresh: bool = Query(False, description="Bypass cache and regenerate curated 9-topic news"),
    category_id: Optional[int] = Query(None, description="Category ID 1 to 9"),
    search: Optional[str] = Query(None, description="Keyword search query"),
    db: Session = Depends(get_db),
):
    """
    Fetch agricultural news articles across the 9 essential topics,
    tailored to the resolved Indian state/location and native language.
    Cached per (state, lang) in `news_cache`.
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

    if 1 <= article_id <= 9:
        cached = _read_news_cache(db, resolved_state, norm_lang)
        pool = cached["articles"] if cached else build_state_fallback_articles(resolved_state, display_loc, norm_lang)
        match = next((a for a in pool if int(a.get("category_id", 0)) == article_id), None)
        if match:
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

    return {
        "id": a.id,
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
        "read_time": a.read_time,
        "published_date": a.published_date,
        "image_url": a.image_url,
        "key_takeaways": takeaways,
        "action_url": a.action_url,
        "voice_query_prompt": a.voice_query_prompt,
    }
