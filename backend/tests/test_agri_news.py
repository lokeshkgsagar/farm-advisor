"""
Unit tests for real live agricultural news ingestion (`services/agri_news_service.py`)
and the `/api/news` router contract. All HTTP calls are mocked cleanly.
"""
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
import httpx
import pytest

from database import SessionLocal, utc_now
from main import app
import models
from services import agri_news_service as svc


SAMPLE_RSS_MEDIA = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"
     xmlns:media="http://search.yahoo.com/mrss/"
     xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>The Hindu - Agriculture</title>
    <item>
      <title>Karnataka mandi paddy and onion prices rise sharply ahead of harvest</title>
      <link>https://www.thehindu.com/sci-tech/agriculture/mandi-prices-rise/article1.ece?utm_source=rss</link>
      <description><![CDATA[APMC mandi rates for fine paddy and onion jumped 12% across Shivamogga and Mysuru. Higher demand pushed modal prices above MSP levels this week.]]></description>
      <pubDate>Tue, 29 Dec 2026 08:30:00 +0530</pubDate>
      <media:content url="https://th-i.thgim.com/public/incoming/sample-mandi.jpg" medium="image" type="image/jpeg" />
    </item>
    <item>
      <title>PM-KUSUM solar pump subsidy expanded for small farmers in Karnataka</title>
      <link>https://www.thehindu.com/sci-tech/agriculture/pm-kusum-solar/article2.ece</link>
      <description><![CDATA[Farmers can claim 80% subsidy on standalone 5HP solar irrigation pumps under PM-KUSUM Component-B through KREDL.]]></description>
      <pubDate>Tue, 29 Dec 2026 06:00:00 +0530</pubDate>
      <media:thumbnail url="https://th-i.thgim.com/public/incoming/solar-pump.jpg" />
    </item>
    <item>
      <title>IPL auction: Cricket franchise buys star bowler for record bid</title>
      <link>https://www.thehindu.com/sport/cricket/ipl-auction/article3.ece</link>
      <description><![CDATA[T20 franchise breaks record in weekend cricket auction event.]]></description>
      <pubDate>Tue, 29 Dec 2026 05:00:00 +0530</pubDate>
    </item>
    <item>
      <title>Bollywood actor movie trailer crosses 50 million views on OTT</title>
      <link>https://www.thehindu.com/entertainment/movies/trailer/article4.ece</link>
      <description><![CDATA[Celebrity box office release draws huge crowd ahead of festival weekend.]]></description>
      <pubDate>Tue, 29 Dec 2026 04:00:00 +0530</pubDate>
    </item>
    <item>
      <title>IMD issues unseasonal rainfall and hailstorm alert for Malnad farmers</title>
      <link>https://www.thehindu.com/sci-tech/agriculture/imd-rain-alert/article5.ece</link>
      <description><![CDATA[<p><img src="https://th-i.thgim.com/public/incoming/monsoon-clouds.jpg" />Heavy unseasonal showers and hailstorm warning issued for coffee and paddy growers over the next 48 hours.</p>]]></description>
      <pubDate>Mon, 28 Dec 2026 18:00:00 +0530</pubDate>
    </item>
  </channel>
</rss>"""


SAMPLE_PIB_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>PIB Press Releases</title>
    <item>
      <title>Union Cabinet approves higher MSP for Rabi crops benefiting crores of farmers</title>
      <link>https://pib.gov.in/PressReleasePage.aspx?PRID=999001</link>
      <description><![CDATA[Higher minimum support price approved for wheat, mustard, and gram procurement.]]></description>
      <pubDate>Mon, 28 Dec 2026 12:00:00 +0530</pubDate>
    </item>
    <item>
      <title>New metro rail line inaugurated for urban commuters in Delhi</title>
      <link>https://pib.gov.in/PressReleasePage.aspx?PRID=999002</link>
      <description><![CDATA[Urban transport upgrade eases peak-hour traffic across stations.]]></description>
      <pubDate>Mon, 28 Dec 2026 11:00:00 +0530</pubDate>
    </item>
  </channel>
</rss>"""


SAMPLE_ENCLOSURE_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>BusinessLine Agri</title>
    <item>
      <title>PMFBY crop insurance enrollment hits record high ahead of Rabi deadline</title>
      <link>https://www.thehindubusinessline.com/economy/agri-business/pmfby-record/article99.ece</link>
      <description><![CDATA[Over 4 crore farmers enrolled in Pradhan Mantri Fasal Bima Yojana with subsidized 1.5% premium.]]></description>
      <enclosure url="https://bl-i.thgim.com/public/agri/pmfby-field.jpg" type="image/jpeg" length="12345" />
      <pubDate>Tue, 29 Dec 2026 07:00:00 +0530</pubDate>
    </item>
    <item>
      <title>New 5-star submersible irrigation pumpsets cut farmer electricity bills by 30%</title>
      <link>https://www.thehindubusinessline.com/economy/agri-business/pumpset-efficiency/article100.ece</link>
      <description><![CDATA[Budget-friendly borewell water pumps improve discharge during rural low voltage.]]></description>
      <pubDate>Tue, 29 Dec 2026 06:30:00 +0530</pubDate>
    </item>
  </channel>
</rss>"""


def setup_function():
    svc.clear_memory_cache()


def test_parse_rss_xml_extracts_media_thumbnail_enclosure_and_inline_img():
    items = svc.parse_rss_xml(SAMPLE_RSS_MEDIA, feed_source="The Hindu", feed_kind="agri_rss")
    assert len(items) == 3, f"Expected 3 agri items (noise filtered), got {len(items)}"
    by_title = {it["title"]: it for it in items}

    mandi = next(v for k, v in by_title.items() if "mandi paddy" in k.lower())
    assert mandi["image_url"] == "https://th-i.thgim.com/public/incoming/sample-mandi.jpg"
    assert mandi["source"] == "The Hindu"

    solar = next(v for k, v in by_title.items() if "solar pump" in k.lower())
    assert solar["image_url"] == "https://th-i.thgim.com/public/incoming/solar-pump.jpg"

    weather = next(v for k, v in by_title.items() if "rainfall" in k.lower())
    assert weather["image_url"] == "https://th-i.thgim.com/public/incoming/monsoon-clouds.jpg"

    bl_items = svc.parse_rss_xml(SAMPLE_ENCLOSURE_RSS, feed_source="BusinessLine", feed_kind="agri_rss")
    assert len(bl_items) == 2
    pmfby = next(it for it in bl_items if "pmfby" in it["title"].lower())
    assert pmfby["image_url"] == "https://bl-i.thgim.com/public/agri/pmfby-field.jpg"
    assert pmfby["source"] == "BusinessLine"


def test_pib_strict_agriculture_filter_and_noise_rejection():
    pib_items = svc.parse_rss_xml(SAMPLE_PIB_RSS, feed_source="PIB India", feed_kind="pib")
    assert len(pib_items) == 1
    assert "MSP" in pib_items[0]["title"]
    assert pib_items[0]["source"] == "PIB India"

    assert not svc.is_agriculturally_relevant(
        "Cricket star slams century in ODI world cup match",
        "Fans celebrate dramatic win at stadium",
        feed_kind="general",
    )
    assert not svc.is_agriculturally_relevant(
        "Bollywood actor announces new movie release",
        "Celebrity promotion kicks off nationwide",
        feed_kind="general",
    )
    assert not svc.is_agriculturally_relevant(
        "Bitcoin hits new all-time high on crypto exchange",
        "Digital asset rally continues",
        feed_kind="general",
    )
    assert svc.is_agriculturally_relevant(
        "PM-KISAN 19th installment DBT credited to 9 crore farmers",
        "Direct benefit transfer supports smallholders ahead of sowing.",
        feed_kind="pib",
    )
    # Political march / protest headlines must be rejected even if they mention tractor/farmer
    assert not svc.is_agriculturally_relevant(
        "MLA Pawar to launch tractor march during winter session",
        "Opposition MLAs plan tractor rally outside assembly over political demands.",
        feed_kind="general",
    )
    assert not svc.is_agriculturally_relevant(
        "Farmers protest and dharna blocks highway ahead of state election",
        "Party workers join agitation and bandh call.",
        feed_kind="general",
    )
    # Political actor headline announcing an actual scheme/subsidy/MSP rate is still allowed
    assert svc.is_agriculturally_relevant(
        "MP announces PM-KUSUM solar pump subsidy scheme for 10,000 farmers",
        "Subsidy applications open for solar irrigation.",
        feed_kind="general",
    )


def test_topic_1_requires_market_price_anchor_and_rejects_pest_studies():
    # Pest/insecticide study mentioning pepper & tomatoes must NOT land in Topic 1
    topic_pest = svc.classify_topic(
        "A common insecticide makes a pest eat even more pepper, tomatoes",
        "Laboratory research study examines crop pest feeding behaviour after chemical exposure.",
        topic_hint=1,
    )
    assert topic_pest != 1, f"Pest/insecticide study should not land in Topic 1, got {topic_pest}"

    # Actual market/price headline lands in Topic 1
    topic_market = svc.classify_topic(
        "Mandi tomato and pepper prices jump Rs 400 per quintal amid lower arrivals",
        "Wholesale APMC rates firmed up across Karnataka.",
        topic_hint=1,
    )
    assert topic_market == 1


def test_nine_topic_classification():
    cases = [
        (1, "APMC mandi onion and paddy prices hit record high per quintal", "Wholesale arrivals dropped."),
        (2, "SMAM subsidy for farm machinery and Kisan Drone didi custom hiring", "50% tractor subsidy."),
        (3, "IMD issues yellow alert for monsoon rainfall and hailstorm", "Agromet weather advisory."),
        (4, "Tractor price drop and festive discount on lithium battery sprayers", "GST cut reduces equipment price."),
        (5, "PM-KISAN installment DBT released for farmers under welfare scheme", "Kisan Credit Card boost."),
        (6, "PMFBY crop insurance enrollment open with 1.5% Rabi premium", "Fasal Bima claim settlement."),
        (7, "5-star submersible borewell pumpset cuts irrigation pump power use", "Budget water pump."),
        (8, "ICAR launches climate resilient certified seeds and nano urea trials", "Better soil health & fodder."),
        (9, "PM-KUSUM solar pump subsidy drives daytime solar irrigation via KREDL", "Surya Raitha panels."),
    ]
    for expected_cid, title, desc in cases:
        got = svc.classify_topic(title, desc)
        assert got == expected_cid, f"Expected topic {expected_cid} for '{title}', got {got}"


def test_deduplication_by_url_and_title():
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    seen_tokens: list[set[str]] = []

    a1 = {
        "title": "Karnataka announces PM-KUSUM solar pump subsidy for small farmers - The Hindu",
        "source_url": "https://www.thehindu.com/agri/kusum.ece?utm_source=rss&utm_medium=feed",
    }
    a2 = {
        "title": "Karnataka announces PM-KUSUM solar pump subsidy for small farmers - BusinessLine",
        "source_url": "https://www.thehindubusinessline.com/agri/kusum-dup.ece",
    }
    a3 = {
        "title": "Different headline about entirely separate story",
        "source_url": "https://thehindu.com/agri/kusum.ece",  # canonical URL duplicate
    }
    a4 = {
        "title": "PMFBY crop insurance deadline extended for Karnataka Rabi farmers",
        "source_url": "https://deccanherald.com/karnataka/pmfby-extended",
    }

    assert svc.is_duplicate_article(a1, seen_urls, seen_titles, seen_tokens) is False
    assert svc.is_duplicate_article(a2, seen_urls, seen_titles, seen_tokens) is True
    assert svc.is_duplicate_article(a3, seen_urls, seen_titles, seen_tokens) is True
    assert svc.is_duplicate_article(a4, seen_urls, seen_titles, seen_tokens) is False


def test_extract_og_image_from_html():
    html_doc = """
    <html><head>
      <title>Agri Article</title>
      <meta property="og:title" content="Agri Story" />
      <meta content="/media/cover-farm-1200.jpg" property="og:image" />
      <meta name="twitter:image" content="https://cdn.example.com/twitter-fallback.jpg" />
    </head><body><p>Body</p></body></html>
    """
    img = svc.extract_og_image_from_html(html_doc, base_url="https://deccanherald.com/india/story-1")
    assert img == "https://deccanherald.com/media/cover-farm-1200.jpg"

    twitter_only = '<head><meta name="twitter:image" content="https://cdn.example.com/t-img.webp"></head>'
    assert svc.extract_og_image_from_html(twitter_only, base_url="https://example.com") == "https://cdn.example.com/t-img.webp"

    logo_rejected = '<head><meta property="og:image" content="https://example.com/assets/logo.png"></head>'
    assert svc.extract_og_image_from_html(logo_rejected, base_url="https://example.com") is None


def test_enrich_missing_thumbnails_og_fetch_and_guaranteed_fallback():
    html_bytes = b'<html><head><meta property="og:image" content="https://cdn.publisher.in/real-pump.jpg"/></head><body></body></html>'

    def handler(request: httpx.Request) -> httpx.Response:
        if "publisher-ok.in" in str(request.url):
            return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=html_bytes)
        return httpx.Response(404, content=b"Not Found")

    articles = [
        {"category_id": 7, "source_url": "https://publisher-ok.in/pump-story", "image_url": None},
        {"category_id": 4, "source_url": "https://publisher-fail.in/tractor-deal", "image_url": None},
    ]

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await svc.enrich_missing_thumbnails(articles, client=client)

    asyncio.run(run())
    assert articles[0]["image_url"] == "https://cdn.publisher.in/real-pump.jpg"
    assert articles[0]["fallback_image_url"] == "/news-thumbs/topic-7.jpg"
    assert articles[1]["image_url"] == "/news-thumbs/topic-4.jpg"
    assert articles[1]["fallback_image_url"] == "/news-thumbs/topic-4.jpg"


def test_local_fallback_thumbnails_exist_for_all_9_topics():
    thumbs_dir = Path(__file__).resolve().parents[2] / "frontend" / "public" / "news-thumbs"
    for cid in range(1, 10):
        path = thumbs_dir / f"topic-{cid}.jpg"
        assert path.exists(), f"Missing local fallback thumbnail: {path}"
        assert path.stat().st_size > 1024, f"Thumbnail looks empty: {path}"


def test_api_news_live_contract_and_fallback_merge():
    client = TestClient(app)

    fake_live_articles = [
        {
            "id": 500001,
            "topic": 1,
            "category_id": 1,
            "category_name": "Commodity Rates & Market Trends",
            "badge_color": "emerald",
            "icon": "TrendingUp",
            "title": "Mysuru APMC paddy modal price rises to Rs 3,200/quintal",
            "title_kannada": None,
            "summary": "Fine paddy arrivals remained steady at Mysuru APMC this week.",
            "summary_kannada": None,
            "content": "Fine paddy arrivals remained steady at Mysuru APMC this week.",
            "source": "The Hindu",
            "source_url": "https://www.thehindu.com/sci-tech/agriculture/test-1.ece",
            "action_url": "https://www.thehindu.com/sci-tech/agriculture/test-1.ece",
            "published_at": "2026-12-29T08:00:00Z",
            "published_date": "29 Dec 2026",
            "read_time_minutes": 2,
            "read_time": "2 min read",
            "image_url": "https://th-i.thgim.com/public/incoming/sample.jpg",
            "fallback_image_url": "/news-thumbs/topic-1.jpg",
            "key_takeaways": ["Modal price reached Rs 3,200/q", "Steady Mysuru APMC arrivals"],
            "voice_query_prompt": "Tell me more about paddy rates in Mysuru",
            "is_live": True,
        }
    ]

    with patch(
        "routers.news.fetch_live_agri_news",
        new=AsyncMock(return_value={
            "articles": fake_live_articles,
            "cached": False,
            "generation_source": "live_rss",
            "topics_covered": [1],
            "stats": {},
        }),
    ):
        resp = client.get("/api/news/?state=Karnataka&lang=en&refresh=true")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["categories"]) == 9
        assert {c["id"] for c in data["categories"]} == set(range(1, 10))
        assert data["is_live"] is True
        # Topic 1 must contain the real live article and NOT a template article
        topic1 = [a for a in data["articles"] if a["topic"] == 1]
        assert len(topic1) == 1
        assert topic1[0]["is_live"] is True
        assert topic1[0]["source"] == "The Hindu"
        assert topic1[0]["source_url"].startswith("https://www.thehindu.com/")
        # Every single article must have a non-empty image_url
        for art in data["articles"]:
            assert art.get("image_url"), f"Empty image_url on article {art['id']}"
            assert art.get("fallback_image_url", "").startswith("/news-thumbs/topic-")
            assert art.get("published_at")
            assert art.get("read_time")
            assert isinstance(art.get("key_takeaways"), list) and len(art["key_takeaways"]) >= 2


def _make_isolated_session(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    db_url = f"sqlite:///{(tmp_path / 'agri_news_test.db').as_posix()}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    models.Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine, TestingSession


def test_pib_rss_url_uses_regid_3():
    assert svc.PIB_PRESS_RELEASE_RSS == "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3"


def test_sync_agri_news_to_db_idempotent_upsert_and_30_day_pruning(tmp_path):
    engine, TestingSession = _make_isolated_session(tmp_path)
    db = TestingSession()
    try:
        now = utc_now()
        # Seed one expired article (>30 days old) and one recent article that won't be overwritten
        stale_row = models.AgriNewsArticle(
            url_hash=svc.compute_url_hash("https://example.com/old-article"),
            source_url="https://example.com/old-article",
            title="Old 35-day-old agri article",
            summary="Should be pruned after 30 days.",
            key_takeaways_json=json.dumps(["Old takeaway"]),
            topic=1,
            state="Karnataka",
            source="The Hindu",
            image_url="/news-thumbs/topic-1.jpg",
            published_at=now - timedelta(days=35),
            fetched_at=now - timedelta(days=35),
        )
        db.add(stale_row)
        db.commit()

        sample_articles = [
            {
                "id": 1001,
                "topic": 1,
                "category_id": 1,
                "title": "Karnataka paddy modal price rises at Shivamogga APMC",
                "summary": "Modal price reached Rs 3,250 per quintal.",
                "key_takeaways": ["Price Rs 3,250/q", "Steady arrivals"],
                "source": "The Hindu",
                "source_url": "https://www.thehindu.com/sci-tech/agriculture/shivamogga-paddy.ece",
                "image_url": "https://th-i.thgim.com/public/incoming/paddy.jpg",
                "published_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
            {
                "id": 1002,
                "topic": 9,
                "category_id": 9,
                "title": "PM-KUSUM solar pump subsidy expanded in Karnataka",
                "summary": "KREDL targets 15,000 new solar irrigation pumps.",
                "key_takeaways": ["80% subsidy", "Daytime power"],
                "source": "BusinessLine",
                "source_url": "https://www.thehindubusinessline.com/economy/agri-business/kusum-ka.ece",
                "image_url": "/news-thumbs/topic-9.jpg",
                "published_at": (now - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        ]

        with patch(
            "services.agri_news_service.fetch_live_agri_news",
            new=AsyncMock(return_value={"articles": sample_articles, "cached": False}),
        ):
            res1 = asyncio.run(svc.sync_agri_news_to_db(db, state="Karnataka"))

        assert res1["ok"] is True
        assert res1["inserted"] == 2
        assert res1["updated"] == 0
        assert res1["pruned"] == 1
        assert db.query(models.AgriNewsArticle).count() == 2

        # Second sync with updated title on first article must upsert (0 inserts, 2 updates)
        updated_articles = [dict(sample_articles[0], title="Karnataka paddy modal price surges to Rs 3,300/q"), sample_articles[1]]
        with patch(
            "services.agri_news_service.fetch_live_agri_news",
            new=AsyncMock(return_value={"articles": updated_articles, "cached": False}),
        ):
            res2 = asyncio.run(svc.sync_agri_news_to_db(db, state="Karnataka"))

        assert res2["inserted"] == 0
        assert res2["updated"] == 2
        assert res2["pruned"] == 0
        assert db.query(models.AgriNewsArticle).count() == 2
        refreshed = (
            db.query(models.AgriNewsArticle)
            .filter(models.AgriNewsArticle.url_hash == svc.compute_url_hash(sample_articles[0]["source_url"]))
            .first()
        )
        assert refreshed is not None
        assert "Rs 3,300/q" in refreshed.title
    finally:
        db.close()
        engine.dispose()


def test_get_news_reads_db_first_ordered_by_published_at_desc_and_falls_back_when_empty(tmp_path):
    from database import get_db

    engine, TestingSession = _make_isolated_session(tmp_path)
    db = TestingSession()
    try:
        now = utc_now()
        older = models.AgriNewsArticle(
            url_hash=svc.compute_url_hash("https://example.com/older"),
            source_url="https://example.com/older",
            title="Older Karnataka agri report",
            summary="Older summary.",
            key_takeaways_json=json.dumps(["Older point 1", "Older point 2"]),
            topic=2,
            state="Karnataka",
            source="The Hindu",
            image_url="/news-thumbs/topic-2.jpg",
            published_at=now - timedelta(hours=12),
            fetched_at=now,
        )
        newer = models.AgriNewsArticle(
            url_hash=svc.compute_url_hash("https://example.com/newer"),
            source_url="https://example.com/newer",
            title="Newer Karnataka agri report",
            summary="Newer summary.",
            key_takeaways_json=json.dumps(["Newer point 1", "Newer point 2"]),
            topic=5,
            state="Karnataka",
            source="PIB India",
            image_url="/news-thumbs/topic-5.jpg",
            published_at=now - timedelta(hours=1),
            fetched_at=now,
        )
        db.add_all([older, newer])
        db.commit()

        def override_get_db():
            yield db

        app.dependency_overrides[get_db] = override_get_db
        client = TestClient(app)

        # 1. When DB has rows for Karnataka, live RSS fetcher must NOT be called
        with patch("routers.news.fetch_live_agri_news", new=AsyncMock()) as mock_live:
            resp = client.get("/api/news/?state=Karnataka&lang=en")
            assert resp.status_code == 200
            mock_live.assert_not_called()
            data = resp.json()
            live_items = [a for a in data["articles"] if a["is_live"]]
            assert len(live_items) == 2
            assert live_items[0]["title"] == "Newer Karnataka agri report"
            assert live_items[1]["title"] == "Older Karnataka agri report"

        # 2. When DB has 0 rows for Maharashtra, it falls back to fetch_live_agri_news
        svc.clear_memory_cache()
        with patch(
            "routers.news.fetch_live_agri_news",
            new=AsyncMock(return_value={"articles": [], "cached": False, "generation_source": "live_rss"}),
        ) as mock_live_mh:
            resp_mh = client.get("/api/news/?state=Maharashtra&lang=en")
            assert resp_mh.status_code == 200
            mock_live_mh.assert_awaited_once()
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_post_news_sync_requires_cron_secret_and_runs_sync(tmp_path, monkeypatch):
    from database import get_db

    monkeypatch.setenv("CRON_SECRET", "test-news-cron-secret-123")
    engine, TestingSession = _make_isolated_session(tmp_path)
    db = TestingSession()

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app)

        unauth = client.post("/api/news/sync?state=Karnataka")
        assert unauth.status_code in (401, 403)

        with patch(
            "routers.news.sync_agri_news_to_db",
            new=AsyncMock(return_value={"ok": True, "state": "Karnataka", "fetched": 12, "inserted": 12, "updated": 0, "pruned": 0, "dry_run": False}),
        ) as mock_sync:
            ok_resp = client.post(
                "/api/news/sync?state=Karnataka",
                headers={"X-Cron-Secret": "test-news-cron-secret-123"},
            )
            assert ok_resp.status_code == 200
            body = ok_resp.json()
            assert body["ok"] is True
            assert body["inserted"] == 12
            mock_sync.assert_awaited_once()
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()

