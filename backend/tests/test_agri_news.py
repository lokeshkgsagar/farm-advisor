"""
Unit tests for real live agricultural news ingestion (`services/agri_news_service.py`)
and the `/api/news` router contract. All HTTP calls are mocked cleanly.
"""
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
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
            published_at=now - timedelta(hours=10),
            fetched_at=now,
        )
        mid1 = models.AgriNewsArticle(
            url_hash=svc.compute_url_hash("https://example.com/mid1"),
            source_url="https://example.com/mid1",
            title="Mid-1 Karnataka agri report",
            summary="Mid-1 summary.",
            key_takeaways_json=json.dumps(["Mid point 1", "Mid point 2"]),
            topic=3,
            state="Karnataka",
            source="The Hindu",
            image_url="/news-thumbs/topic-3.jpg",
            published_at=now - timedelta(hours=6),
            fetched_at=now,
        )
        mid2 = models.AgriNewsArticle(
            url_hash=svc.compute_url_hash("https://example.com/mid2"),
            source_url="https://example.com/mid2",
            title="Mid-2 Karnataka agri report",
            summary="Mid-2 summary.",
            key_takeaways_json=json.dumps(["Mid2 point 1", "Mid2 point 2"]),
            topic=4,
            state="Karnataka",
            source="BusinessLine",
            image_url="/news-thumbs/topic-4.jpg",
            published_at=now - timedelta(hours=3),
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
        db.add_all([older, mid1, mid2, newer])
        db.commit()

        def override_get_db():
            yield db

        app.dependency_overrides[get_db] = override_get_db
        client = TestClient(app)

        # 1. When DB has >= 4 fresh rows for Karnataka, neither backfill nor live RSS fetcher is called
        with (
            patch("routers.news.sync_state_agri_news_to_db", new=AsyncMock()) as mock_backfill,
            patch("routers.news.fetch_live_agri_news", new=AsyncMock()) as mock_live,
        ):
            resp = client.get("/api/news/?state=Karnataka&lang=en")
            assert resp.status_code == 200
            mock_backfill.assert_not_called()
            mock_live.assert_not_called()
            data = resp.json()
            live_items = [a for a in data["articles"] if a["is_live"]]
            assert len(live_items) == 4
            assert live_items[0]["title"] == "Newer Karnataka agri report"
            assert live_items[-1]["title"] == "Older Karnataka agri report"

        # 2. When DB has 0 rows for Maharashtra, on-demand backfill runs once and falls back to fetch_live_agri_news if DB remains empty
        svc.clear_memory_cache()
        with (
            patch(
                "routers.news.sync_state_agri_news_to_db",
                new=AsyncMock(return_value={"ok": True, "state": "Maharashtra", "fetched": 0, "inserted": 0, "updated": 0, "pruned": 0}),
            ) as mock_backfill_mh,
            patch(
                "routers.news.fetch_live_agri_news",
                new=AsyncMock(return_value={"articles": [], "cached": False, "generation_source": "live_rss"}),
            ) as mock_live_mh,
        ):
            resp_mh = client.get("/api/news/?state=Maharashtra&lang=en")
            assert resp_mh.status_code == 200
            mock_backfill_mh.assert_awaited_once()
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


def test_central_vs_state_classification_and_no_cross_state_leakage(tmp_path):
    # Central national items -> ("central", "All India")
    central_cases = [
        ("Union Cabinet approves higher MSP for Rabi wheat and mustard", "Central government hike benefits farmers nationwide.", "PIB India", "https://pib.gov.in/PressReleasePage.aspx?PRID=101", "pib"),
        ("PM-KISAN 19th installment DBT credited to crores of farmers", "Direct benefit transfer released across India.", "The Hindu", "https://www.thehindu.com/sci-tech/agriculture/pmkisan.ece", "agri_rss"),
        ("PMFBY crop insurance enrollment hits record high nationwide", "Ministry of Agriculture expands Fasal Bima coverage.", "BusinessLine", "https://www.thehindubusinessline.com/economy/agri-business/pmfby.ece", "agri_rss"),
        ("Centre extends nutrient based fertilizer subsidy for DAP and urea", "All-India import and export policy review completed.", "BusinessLine", "https://www.thehindubusinessline.com/economy/agri-business/fert.ece", "agri_rss"),
        ("CWC reports all-India reservoir storage above 10-year average", "Pan-India monsoon rainfall boosted major reservoirs.", "The Hindu", "https://www.thehindu.com/sci-tech/agriculture/reservoirs.ece", "agri_rss"),
    ]
    for title, desc, src, url, kind in central_cases:
        scope, st = svc.classify_article_scope_and_state(title, desc, source=src, source_url=url, feed_kind=kind)
        assert scope == "central" and st == "All India", f"Expected central/All India for '{title}', got ({scope}, {st})"

    # State-specific items across 28-state geography & DISCOM keywords -> ("state", "<DetectedState>")
    state_cases = [
        ("BESCOM and HESCOM upgrade rural agricultural feeders for KRS command area", "Farmers in Karnataka get steady 3-phase power.", "Karnataka"),
        ("MSEDCL announces daytime solar feeder tariff for Vidarbha cotton farmers", "Maharashtra electricity board expands Saur Krishi Vahini.", "Maharashtra"),
        ("TANGEDCO extends free farm power as Cauvery delta samba paddy thrives", "Thanjavur and Mettur irrigation schedules released.", "Tamil Nadu"),
        ("APSPDCL launches new transformer subsidy under Annadata Sukhibhava", "Guntur and Vijayawada farmers benefit.", "Andhra Pradesh"),
        ("TSSPDCL solarization push alongside Rythu Bandhu assistance in Warangal", "Telangana farmers receive timely support.", "Telangana"),
        ("PSPCL ensures uninterrupted paddy power supply in Ludhiana and Patiala", "Punjab agri feeders upgraded.", "Punjab"),
        ("PGVCL rolls out i-Khedut solar pump subsidy in Saurashtra and Unjha", "Gujarat farmers apply online.", "Gujarat"),
        ("APDCL expands agri power lines for Jorhat and Dibrugarh tea growers", "Assam horticulture mission supports farmers.", "Assam"),
        ("KALIA assistance and Hirakud canal maintenance announced for Cuttack farmers", "Odisha agriculture department update.", "Odisha"),
    ]
    for title, desc, expected_state in state_cases:
        scope, st = svc.classify_article_scope_and_state(title, desc)
        assert scope == "state" and st == expected_state, f"Expected state/{expected_state} for '{title}', got ({scope}, {st})"

    # Verify sync_central_agri_news_to_db routes Central -> "All India" & State -> detected state,
    # and sync_state_agri_news_to_db("Maharashtra") rejects Karnataka/Central leakage.
    engine, TestingSession = _make_isolated_session(tmp_path)
    db = TestingSession()
    try:
        mixed_central_feed = [
            {
                "topic": 5,
                "category_id": 5,
                "title": "PM-KISAN 20th installment released by Union Cabinet",
                "summary": "Nationwide DBT scheme transfer.",
                "key_takeaways": ["Nationwide DBT", "Union Cabinet approval"],
                "source": "PIB India",
                "source_url": "https://pib.gov.in/PressReleasePage.aspx?PRID=5001",
                "image_url": "/news-thumbs/topic-5.jpg",
                "published_at": utc_now().strftime("%Y-%m-%dT%H:%M:%SZ"),
                "scope": "central",
                "state": "All India",
            },
            {
                "topic": 9,
                "category_id": 9,
                "title": "BESCOM launches solar feeder upgrade in Bengaluru Rural",
                "summary": "Karnataka farmers get daytime agri power.",
                "key_takeaways": ["BESCOM feeder", "Bengaluru Rural"],
                "source": "The Hindu",
                "source_url": "https://www.thehindu.com/news/national/karnataka/bescom-1.ece",
                "image_url": "/news-thumbs/topic-9.jpg",
                "published_at": utc_now().strftime("%Y-%m-%dT%H:%M:%SZ"),
                "scope": "state",
                "state": "Karnataka",
            },
        ]
        with patch(
            "services.agri_news_service.fetch_live_agri_news",
            new=AsyncMock(return_value={"articles": mixed_central_feed, "cached": False}),
        ):
            c_res = asyncio.run(svc.sync_central_agri_news_to_db(db))
        assert c_res["inserted"] == 2
        all_india_rows = db.query(models.AgriNewsArticle).filter(models.AgriNewsArticle.state == "All India").all()
        ka_rows = db.query(models.AgriNewsArticle).filter(models.AgriNewsArticle.state == "Karnataka").all()
        assert len(all_india_rows) == 1
        assert len(ka_rows) == 1

        # Now sync Maharashtra with mixed articles containing Karnataka + Central + Maharashtra items:
        # only the genuine Maharashtra article should be upserted under Maharashtra.
        mh_feed_with_leakage = [
            {
                "topic": 1,
                "category_id": 1,
                "title": "Lasalgaon and Nashik onion mandi prices stabilize",
                "summary": "Maharashtra APMC arrivals increased.",
                "key_takeaways": ["Nashik mandi", "Steady onion rates"],
                "source": "BusinessLine",
                "source_url": "https://example.com/mh-nashik-onion",
                "image_url": "/news-thumbs/topic-1.jpg",
                "published_at": utc_now().strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
            {
                "topic": 9,
                "category_id": 9,
                "title": "HESCOM announces pump subsidy in Belagavi",
                "summary": "Karnataka utility notification.",
                "key_takeaways": ["HESCOM", "Belagavi"],
                "source": "Deccan Herald",
                "source_url": "https://example.com/ka-hescom-leak",
                "image_url": "/news-thumbs/topic-9.jpg",
                "published_at": utc_now().strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
            {
                "topic": 6,
                "category_id": 6,
                "title": "PMFBY national portal crosses 4 crore enrollments",
                "summary": "Central agriculture ministry data.",
                "key_takeaways": ["PMFBY", "National data"],
                "source": "PIB India",
                "source_url": "https://pib.gov.in/PressReleasePage.aspx?PRID=5002",
                "image_url": "/news-thumbs/topic-6.jpg",
                "published_at": utc_now().strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        ]
        with patch(
            "services.agri_news_service.fetch_live_agri_news",
            new=AsyncMock(return_value={"articles": mh_feed_with_leakage, "cached": False}),
        ):
            mh_res = asyncio.run(svc.sync_state_agri_news_to_db(db, "Maharashtra"))
        assert mh_res["inserted"] == 1
        mh_rows = db.query(models.AgriNewsArticle).filter(models.AgriNewsArticle.state == "Maharashtra").all()
        assert len(mh_rows) == 1
        assert "Nashik" in mh_rows[0].title

        # Also verify sync_agri_news_to_db(db, state=None) syncs Central + DEFAULT_CORE_STATES
        with patch(
            "services.agri_news_service.fetch_live_agri_news",
            new=AsyncMock(return_value={"articles": [], "cached": False}),
        ):
            full_res = asyncio.run(svc.sync_agri_news_to_db(db, state=None))
        assert full_res["ok"] is True
        assert set(full_res["states"].keys()) == set(svc.DEFAULT_CORE_STATES)
    finally:
        db.close()
        engine.dispose()


def test_scope_filtering_and_non_blank_state_scope_fields(tmp_path):
    from database import get_db

    engine, TestingSession = _make_isolated_session(tmp_path)
    db = TestingSession()
    try:
        now = utc_now()
        rows = []
        for idx in range(5):
            rows.append(
                models.AgriNewsArticle(
                    url_hash=svc.compute_url_hash(f"https://example.com/mh-{idx}"),
                    source_url=f"https://example.com/mh-{idx}",
                    title=f"Maharashtra MSEDCL Vidarbha agri update {idx}",
                    summary=f"Maharashtra farmer news {idx}.",
                    key_takeaways_json=json.dumps(["MH point 1", "MH point 2"]),
                    topic=(idx % 9) + 1,
                    state="Maharashtra",
                    source="Sakal",
                    image_url=f"/news-thumbs/topic-{(idx % 9) + 1}.jpg",
                    published_at=now - timedelta(hours=idx + 1),
                    fetched_at=now,
                )
            )
            rows.append(
                models.AgriNewsArticle(
                    url_hash=svc.compute_url_hash(f"https://example.com/central-{idx}"),
                    source_url=f"https://example.com/central-{idx}",
                    title=f"Union Cabinet PM-KISAN national update {idx}",
                    summary=f"All India policy update {idx}.",
                    key_takeaways_json=json.dumps(["Central point 1", "Central point 2"]),
                    topic=((idx + 2) % 9) + 1,
                    state="All India",
                    source="PIB India",
                    image_url=f"/news-thumbs/topic-{((idx + 2) % 9) + 1}.jpg",
                    published_at=now - timedelta(hours=idx + 1),
                    fetched_at=now,
                )
            )
        for idx in range(3):
            rows.append(
                models.AgriNewsArticle(
                    url_hash=svc.compute_url_hash(f"https://example.com/ka-{idx}"),
                    source_url=f"https://example.com/ka-{idx}",
                    title=f"Karnataka BESCOM Mysuru agri news {idx}",
                    summary=f"Karnataka news {idx}.",
                    key_takeaways_json=json.dumps(["KA point 1", "KA point 2"]),
                    topic=1,
                    state="Karnataka",
                    source="Deccan Herald",
                    image_url="/news-thumbs/topic-1.jpg",
                    published_at=now - timedelta(hours=idx + 1),
                    fetched_at=now,
                )
            )
        db.add_all(rows)
        db.commit()

        def override_get_db():
            yield db

        app.dependency_overrides[get_db] = override_get_db
        client = TestClient(app)

        # scope=all -> Maharashtra + All India only (zero Karnataka leakage)
        r_all = client.get("/api/news?state=Maharashtra&scope=all")
        assert r_all.status_code == 200
        d_all = r_all.json()
        assert d_all["state"] == "Maharashtra"
        assert d_all["scope"] == "all"
        assert d_all["scope_counts"] == {"all": 10, "state": 5, "central": 5}
        for art in d_all["articles"]:
            assert art.get("state") in ("Maharashtra", "All India")
            assert art.get("scope") in ("state", "central")
            assert art["state"] != "Karnataka"

        # scope=state -> strictly Maharashtra
        r_state = client.get("/api/news?state=Maharashtra&scope=state")
        assert r_state.status_code == 200
        d_state = r_state.json()
        assert d_state["scope"] == "state"
        assert d_state["scope_counts"] == {"all": 10, "state": 5, "central": 5}
        assert len(d_state["articles"]) == 5
        for art in d_state["articles"]:
            assert art["state"] == "Maharashtra"
            assert art["scope"] == "state"

        # scope=central -> strictly All India
        r_central = client.get("/api/news?state=Maharashtra&scope=central")
        assert r_central.status_code == 200
        d_central = r_central.json()
        assert d_central["scope"] == "central"
        assert d_central["scope_counts"] == {"all": 10, "state": 5, "central": 5}
        assert len(d_central["articles"]) == 5
        for art in d_central["articles"]:
            assert art["state"] == "All India"
            assert art["scope"] == "central"

        # Detail endpoint preserves non-blank state & scope
        sample_id = d_state["articles"][0]["id"]
        r_detail = client.get(f"/api/news/{sample_id}?state=Maharashtra")
        assert r_detail.status_code == 200
        detail = r_detail.json()
        assert detail["state"] == "Maharashtra"
        assert detail["scope"] == "state"
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_maharashtra_balanced_interleaving_district_boost_and_on_demand_backfill(tmp_path):
    from database import get_db

    engine, TestingSession = _make_isolated_session(tmp_path)
    db = TestingSession()
    try:
        now = utc_now()
        # Seed 6 newer Central articles (1..6 hours old) and 4 slightly older Maharashtra articles (8..11 hours old),
        # with the oldest Maharashtra article mentioning "Nashik".
        for idx in range(6):
            db.add(
                models.AgriNewsArticle(
                    url_hash=svc.compute_url_hash(f"https://example.com/c-new-{idx}"),
                    source_url=f"https://example.com/c-new-{idx}",
                    title=f"National MSP and PM-KISAN bulletin {idx}",
                    summary="All India central agriculture announcement.",
                    key_takeaways_json=json.dumps(["Central 1", "Central 2"]),
                    topic=5,
                    state="All India",
                    source="PIB India",
                    image_url="/news-thumbs/topic-5.jpg",
                    published_at=now - timedelta(hours=idx + 1),
                    fetched_at=now,
                )
            )
        mh_specs = [
            ("Pune sugarcane crushing update", "Pune sugar mills increase FRP.", 8),
            ("Nagpur Vidarbha cotton arrivals rise", "Vidarbha mandi trading active.", 9),
            ("Kolhapur dairy cooperative bonus", "Kolhapur milk rate revised.", 10),
            ("Nashik onion growers get cold storage subsidy", "Nashik APMC infrastructure boost.", 11),
        ]
        for idx, (title, summary, hrs_ago) in enumerate(mh_specs):
            db.add(
                models.AgriNewsArticle(
                    url_hash=svc.compute_url_hash(f"https://example.com/mh-old-{idx}"),
                    source_url=f"https://example.com/mh-old-{idx}",
                    title=title,
                    summary=summary,
                    key_takeaways_json=json.dumps(["MH point 1", "MH point 2"]),
                    topic=1,
                    state="Maharashtra",
                    source="Lokmat",
                    image_url="/news-thumbs/topic-1.jpg",
                    published_at=now - timedelta(hours=hrs_ago),
                    fetched_at=now,
                )
            )
        db.commit()

        def override_get_db():
            yield db

        app.dependency_overrides[get_db] = override_get_db
        client = TestClient(app)

        # Even though Central articles are newer, interleaved top 8 live items must balance 4 State + 4 Central (50% State),
        # and "Nashik" must be boosted to the #1 State position!
        resp = client.get("/api/news?state=Maharashtra&district=Nashik&scope=all")
        assert resp.status_code == 200
        data = resp.json()
        live_only = [a for a in data["articles"] if a["is_live"]]
        assert len(live_only) == 10
        top8 = live_only[:8]
        top8_states = [a["scope"] for a in top8]
        assert top8_states.count("state") == 4
        assert top8_states.count("central") == 4
        # Alternating order: state, central, state, central...
        assert top8_states == ["state", "central", "state", "central", "state", "central", "state", "central"]
        assert "Nashik" in live_only[0]["title"]

        # On-demand backfill for a state with < 4 fresh rows (e.g., Punjab has 0 rows):
        svc.clear_memory_cache()

        async def fake_punjab_backfill(session, st):
            assert st == "Punjab"
            session.add(
                models.AgriNewsArticle(
                    url_hash=svc.compute_url_hash("https://example.com/pb-live-1"),
                    source_url="https://example.com/pb-live-1",
                    title="PSPCL ensures 8-hour paddy power supply in Ludhiana",
                    summary="Punjab farmers receive steady power.",
                    key_takeaways_json=json.dumps(["PSPCL", "Ludhiana paddy"]),
                    topic=9,
                    state="Punjab",
                    source="The Tribune",
                    image_url="/news-thumbs/topic-9.jpg",
                    published_at=now - timedelta(minutes=30),
                    fetched_at=now,
                )
            )
            session.commit()
            return {"ok": True, "state": "Punjab", "fetched": 1, "inserted": 1, "updated": 0, "pruned": 0}

        with patch("routers.news.sync_state_agri_news_to_db", side_effect=fake_punjab_backfill) as mock_pb_sync:
            pb_resp = client.get("/api/news?state=Punjab&scope=all")
            assert pb_resp.status_code == 200
            mock_pb_sync.assert_awaited_once()
            pb_data = pb_resp.json()
            pb_live = [a for a in pb_data["articles"] if a["is_live"]]
            assert any(a["state"] == "Punjab" and a["scope"] == "state" for a in pb_live)
            assert any(a["state"] == "All India" and a["scope"] == "central" for a in pb_live)
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_upsert_articles_autoflush_false_no_stale_data_error_on_expired_existing_row(tmp_path):
    engine, TestingSession = _make_isolated_session(tmp_path)
    db = TestingSession()
    assert db.autoflush is False
    try:
        now = utc_now()
        expired_dt = now - timedelta(days=35)
        expired_url = "https://www.thehindu.com/sci-tech/agriculture/expired-existing.ece"
        expired_hash = svc.compute_url_hash(expired_url)

        db.add(
            models.AgriNewsArticle(
                url_hash=expired_hash,
                source_url=expired_url,
                title="Old expired Karnataka paddy report",
                summary="Should be pruned without StaleDataError.",
                key_takeaways_json=json.dumps(["Old point"]),
                topic=1,
                state="Karnataka",
                source="The Hindu",
                image_url="/news-thumbs/topic-1.jpg",
                published_at=expired_dt,
                fetched_at=expired_dt,
            )
        )
        db.commit()

        incoming = [
            {
                "topic": 1,
                "category_id": 1,
                "title": "Old expired Karnataka paddy report (updated title)",
                "summary": "Still older than 30 days cutoff.",
                "key_takeaways": ["Expired item"],
                "source": "The Hindu",
                "source_url": expired_url,
                "image_url": "/news-thumbs/topic-1.jpg",
                "published_at": expired_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "scope": "state",
                "state": "Karnataka",
            },
            {
                "topic": 5,
                "category_id": 5,
                "title": "Fresh PM-KISAN installment national bulletin",
                "summary": "Recent article that must be kept.",
                "key_takeaways": ["Fresh item"],
                "source": "PIB India",
                "source_url": "https://pib.gov.in/PressReleasePage.aspx?PRID=888001",
                "image_url": "/news-thumbs/topic-5.jpg",
                "published_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "scope": "central",
                "state": "All India",
            },
        ]

        res = svc._upsert_articles_to_db(
            db,
            incoming,
            default_state="All India",
            dry_run=False,
            retention_days=30,
            prune_expired=True,
        )

        assert res["ok"] is True
        assert res["inserted"] == 1
        assert res["updated"] == 0
        assert res["pruned"] == 1
        assert res["topic_counts"][1] == 0
        assert res["topic_counts"][5] == 1

        remaining = db.query(models.AgriNewsArticle).all()
        assert len(remaining) == 1
        assert remaining[0].source_url == "https://pib.gov.in/PressReleasePage.aspx?PRID=888001"
        assert (
            db.query(models.AgriNewsArticle)
            .filter(models.AgriNewsArticle.url_hash == expired_hash)
            .first()
            is None
        )
    finally:
        db.close()
        engine.dispose()


def test_build_summary_and_takeaways_zero_placeholders_and_dedup():
    # 1. Stub / title-echo RSS description: no placeholders, no duplicated title/source bullets
    summary_stub, content_stub, tk_stub, _ = svc.build_summary_and_takeaways(
        title="Karnataka announces solar pump subsidy for small farmers - The Hindu",
        raw_description="Karnataka announces solar pump subsidy for small farmers",
        source="The Hindu",
        published_date="29 Dec 2026",
        category_name="Solar Energy Utilization & Govt Subsidy Schemes",
    )
    assert "open the original article" not in summary_stub.lower()
    assert "open original article" not in summary_stub.lower()
    assert content_stub == ""
    assert tk_stub == []
    assert svc._needs_brief_enrichment(summary_stub, tk_stub) is True

    # 2. Multi-sentence RSS with repeated lines: disjoint normalized sentences across summary/content/takeaways
    raw_desc = (
        "APMC mandi paddy rates rose 12% across Shivamogga and Mysuru this week. "
        "Higher mill demand pushed modal prices above Rs 3,250 per quintal. "
        "Farmers should clean and dry grain to 14% moisture before e-NAM auction. "
        "APMC mandi paddy rates rose 12% across Shivamogga and Mysuru this week. "
        "Kharif arrivals are expected to stay steady through January across southern districts. "
        "Cooperative societies opened additional procurement desks for smallholders."
    )
    summary, content, takeaways, _ = svc.build_summary_and_takeaways(
        title="Shivamogga paddy rates rise 12% - BusinessLine",
        raw_description=raw_desc,
        source="BusinessLine",
        published_date="29 Dec 2026",
        category_name="Commodity Rates & Market Trends",
    )
    all_parts = [summary, content, *takeaways]
    for part in all_parts:
        assert "open the original article" not in part.lower()
        assert "source:" not in part.lower()

    # Check sentence-level normalized uniqueness across summary, content, and key_takeaways
    seen_norms = set()
    for block in ([summary] + ([content] if content else []) + takeaways):
        for sent in [s.strip() for s in block.split(".") if len(s.strip()) >= 20]:
            norm = svc._normalize_sentence_key(sent)
            assert norm not in seen_norms, f"Duplicate normalized sentence found: {sent}"
            seen_norms.add(norm)

    # 3. _needs_brief_enrichment checks
    assert svc._needs_brief_enrichment("Valid summary.", ["Short bullet", "Another short"]) is True
    assert svc._needs_brief_enrichment(
        "Valid summary.",
        [
            "Wheat MSP rises by Rs 150 per quintal for the 2026-27 Rabi season.",
            "All registered farmers at APMC centres are eligible for procurement.",
            "Source: The Hindu (29 Dec 2026)",
        ],
    ) is True
    assert svc._needs_brief_enrichment(
        "Valid summary.",
        [
            "Wheat MSP rises by Rs 150 per quintal for the 2026-27 Rabi season.",
            "All registered farmers at APMC centres are eligible for procurement.",
            "Complete Aadhaar bank seeding and land record verification before April.",
        ],
    ) is False


def test_fetch_article_body_text_extracts_paragraphs_and_handles_failures():
    sample_html = (
        "<html><head><script>var x=1;</script><style>.ad{display:none}</style></head>"
        "<body>"
        "<nav><p>Home Markets Weather Subscribe Now Login</p></nav>"
        "<div class='advert-banner'><p>Buy Tractor Insurance Today Limited Offer!</p></div>"
        "<article>"
        "<p>The Union Cabinet raised the Minimum Support Price for Rabi wheat by Rs 150 to Rs 2,425 per quintal for 2026-27.</p>"
        "<p>Small and marginal farmers registered on the state e-procurement portal can sell up to 25 quintals per acre from April 1.</p>"
        "</article>"
        "<footer><p>Copyright 2026 All rights reserved terms and conditions apply.</p></footer>"
        "</body></html>"
    ).encode("utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        if "ok-article.in" in str(request.url):
            return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=sample_html)
        if "paywall.in" in str(request.url):
            return httpx.Response(403, content=b"Forbidden")
        raise httpx.ReadTimeout("Timed out", request=request)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ok_text = await svc._fetch_article_body_text("https://ok-article.in/wheat-msp", client=client)
            pw_text = await svc._fetch_article_body_text("https://paywall.in/locked", client=client)
            to_text = await svc._fetch_article_body_text("https://timeout.in/slow", client=client)
            return ok_text, pw_text, to_text

    ok_text, pw_text, to_text = asyncio.run(run())
    assert "Rs 2,425 per quintal" in ok_text
    assert "25 quintals per acre" in ok_text
    assert "Subscribe Now" not in ok_text
    assert "Buy Tractor Insurance" not in ok_text
    assert "var x=1" not in ok_text
    assert pw_text == ""
    assert to_text == ""


def test_get_article_brief_generates_persists_and_reuses_cached_db_brief(tmp_path, monkeypatch):
    import config
    from database import get_db

    engine, TestingSession = _make_isolated_session(tmp_path)
    db = TestingSession()
    try:
        now = utc_now()
        url = "https://www.thehindu.com/sci-tech/agriculture/rabi-wheat-msp-2026.ece"
        u_hash = svc.compute_url_hash(url)
        # Seed 4 Karnataka rows so GET /api/news serves directly from DB without RSS backfill
        target_row = models.AgriNewsArticle(
            url_hash=u_hash,
            source_url=url,
            title="Cabinet raises Rabi wheat MSP by Rs 150 per quintal",
            summary="Reported by The Hindu on 29 Dec 2026. Open the original article for full details.",
            key_takeaways_json=json.dumps(["Source: The Hindu (29 Dec 2026)"]),
            topic=1,
            state="Karnataka",
            source="The Hindu",
            image_url="/news-thumbs/topic-1.jpg",
            published_at=now - timedelta(minutes=30),
            fetched_at=now,
        )
        db.add(target_row)
        for i in range(3):
            db.add(
                models.AgriNewsArticle(
                    url_hash=svc.compute_url_hash(f"https://example.com/ka-seed-{i}"),
                    source_url=f"https://example.com/ka-seed-{i}",
                    title=f"Karnataka drip irrigation update {i}",
                    summary="Farmers in Karnataka get 90% subsidy on micro-irrigation kits.",
                    key_takeaways_json=json.dumps([
                        "Small and marginal farmers get up to 90% subsidy on drip kits.",
                        "Apply online via state agriculture portal before January 31.",
                        "Submit Aadhaar, RTC land record, and bank passbook copy.",
                    ]),
                    topic=7,
                    state="Karnataka",
                    source="Deccan Herald",
                    image_url="/news-thumbs/topic-7.jpg",
                    published_at=now - timedelta(hours=i + 1),
                    fetched_at=now,
                )
            )
        db.commit()
        db.refresh(target_row)
        art_id = target_row.id

        def override_get_db():
            yield db

        app.dependency_overrides[get_db] = override_get_db
        client = TestClient(app)

        # GET /api/news marks un-enriched article as needs_brief=True
        list_resp1 = client.get("/api/news?state=Karnataka&scope=state&lang=en")
        assert list_resp1.status_code == 200
        art_card1 = next(a for a in list_resp1.json()["articles"] if a["id"] == art_id)
        assert art_card1["needs_brief"] is True

        # Mock HTTP body fetch + Gemini brief generation
        monkeypatch.setattr(config, "GEMINI_API_KEY", "test_gemini_key_brief")
        call_counter = {"gemini": 0}
        gemini_payload = {
            "summary": (
                "The Union Cabinet increased Rabi wheat MSP by Rs 150 to Rs 2,425 per quintal for the 2026-27 marketing season. "
                "Procurement centres will open across major mandis from April 1 with direct bank transfer within 48 hours."
            ),
            "key_takeaways": [
                "Wheat MSP rises by Rs 150 to Rs 2,425 per quintal for Rabi 2026-27.",
                "All registered farmers selling fair-average-quality wheat at APMC or FCI centres qualify.",
                "Complete land record verification and Aadhaar bank seeding before April 1 procurement.",
            ],
        }

        class FakeResp:
            text = json.dumps(gemini_payload)

        class FakeModels:
            def generate_content(self, **kwargs):
                call_counter["gemini"] += 1
                return FakeResp()

        class FakeGenaiClient:
            def __init__(self, **kwargs):
                self.models = FakeModels()

        with (
            patch(
                "services.agri_news_service._fetch_article_body_text",
                new=AsyncMock(return_value="Full publisher text: MSP raised by Rs 150 to Rs 2,425 per quintal from April 1."),
            ) as mock_body,
            patch("services.agri_news_service.genai.Client", FakeGenaiClient),
        ):
            # First call generates & persists enriched brief
            brief_resp1 = client.get(f"/api/news/{art_id}/brief?lang=en")
            assert brief_resp1.status_code == 200
            b1 = brief_resp1.json()
            assert b1["id"] == art_id
            assert b1["enriched"] is True
            assert "Rs 2,425 per quintal" in b1["summary"]
            assert len(b1["key_takeaways"]) == 3
            assert call_counter["gemini"] == 1
            mock_body.assert_awaited_once()

            # Second call by int id reuses persisted DB brief -> ZERO second Gemini call & zero HTTP body fetch
            brief_resp2 = client.get(f"/api/news/{art_id}/brief?lang=en")
            assert brief_resp2.status_code == 200
            assert brief_resp2.json()["summary"] == b1["summary"]
            assert brief_resp2.json()["enriched"] is True
            assert call_counter["gemini"] == 1
            mock_body.assert_awaited_once()

            # Lookup by url_hash also works and reuses DB brief
            brief_hash = client.get(f"/api/news/{u_hash}/brief?lang=en")
            assert brief_hash.status_code == 200
            assert brief_hash.json()["id"] == art_id
            assert call_counter["gemini"] == 1

        # Subsequent GET /api/news sees persisted brief and sets needs_brief=False
        list_resp2 = client.get("/api/news?state=Karnataka&scope=state&lang=en")
        assert list_resp2.status_code == 200
        art_card2 = next(a for a in list_resp2.json()["articles"] if a["id"] == art_id)
        assert art_card2["needs_brief"] is False
        assert "Rs 2,425 per quintal" in art_card2["summary"]
        assert len(art_card2["key_takeaways"]) == 3
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_get_article_brief_graceful_fallback_when_gemini_fails(tmp_path, monkeypatch):
    import config
    from database import get_db

    engine, TestingSession = _make_isolated_session(tmp_path)
    db = TestingSession()
    try:
        now = utc_now()
        row = models.AgriNewsArticle(
            url_hash=svc.compute_url_hash("https://example.com/fallback-brief"),
            source_url="https://example.com/fallback-brief",
            title="PMFBY crop insurance enrollment opens for Kharif paddy",
            summary="Farmers can insure paddy crops at 2% premium before July 31. Open the original article for full details.",
            key_takeaways_json=json.dumps([
                "Farmers can insure paddy crops at 2% premium before July 31.",
                "Source: BusinessLine (29 Dec 2026)",
                "Apply through local CSC centre or bank branch with land documents.",
            ]),
            topic=6,
            state="Karnataka",
            source="BusinessLine",
            image_url="/news-thumbs/topic-6.jpg",
            published_at=now,
            fetched_at=now,
        )
        db.add(row)
        db.commit()
        db.refresh(row)

        def override_get_db():
            yield db

        app.dependency_overrides[get_db] = override_get_db
        client = TestClient(app)

        monkeypatch.setattr(config, "GEMINI_API_KEY", "test_gemini_key_fail")

        class FailingModels:
            def generate_content(self, **kwargs):
                raise RuntimeError("Simulated Gemini outage")

        class FailingGenaiClient:
            def __init__(self, **kwargs):
                self.models = FailingModels()

        with (
            patch("services.agri_news_service._fetch_article_body_text", new=AsyncMock(return_value="")),
            patch("services.agri_news_service.genai.Client", FailingGenaiClient),
        ):
            resp = client.get(f"/api/news/{row.id}/brief?lang=en")
            assert resp.status_code == 200
            data = resp.json()
            assert data["enriched"] is False
            assert "open the original article" not in data["summary"].lower()
            assert "2% premium" in data["summary"]
            for tk in data["key_takeaways"]:
                assert "source:" not in tk.lower()
                assert "open the original article" not in tk.lower()
                assert svc._normalize_sentence_key(tk) != svc._normalize_sentence_key(data["summary"])

        # Missing article returns 404
        missing_resp = client.get("/api/news/999999/brief?lang=en")
        assert missing_resp.status_code == 404
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_sync_agri_news_batch_enrichment_and_non_fatal_failure(tmp_path, monkeypatch):
    import config

    engine, TestingSession = _make_isolated_session(tmp_path)
    db = TestingSession()
    try:
        now = utc_now()
        row = models.AgriNewsArticle(
            url_hash=svc.compute_url_hash("https://example.com/batch-1"),
            source_url="https://example.com/batch-1",
            title="KREDL expands PM-KUSUM solar pump subsidy in Karnataka",
            summary="Small farmers get solar pump subsidy.",
            key_takeaways_json=json.dumps(["Source: Deccan Herald"]),
            topic=9,
            state="Karnataka",
            source="Deccan Herald",
            image_url="/news-thumbs/topic-9.jpg",
            published_at=now,
            fetched_at=now,
        )
        db.add(row)
        db.commit()
        db.refresh(row)

        monkeypatch.setattr(config, "GEMINI_API_KEY", "test_batch_key")
        batch_resp_json = json.dumps({
            "items": [{
                "id": row.id,
                "summary": (
                    "KREDL has expanded PM-KUSUM Component-B solar pump installations across Karnataka districts. "
                    "Eligible farmers receive up to 80% combined central and state subsidy for standalone 5HP pumps."
                ),
                "key_takeaways": [
                    "Up to 80% subsidy available for 5HP standalone solar irrigation pumps.",
                    "Small and marginal farmers in off-grid areas are prioritized for approval.",
                    "Apply on the KREDL portal with RTC land record and Aadhaar details.",
                ],
            }]
        })

        class BatchFakeResp:
            text = batch_resp_json

        class BatchFakeModels:
            def generate_content(self, **kwargs):
                return BatchFakeResp()

        class BatchFakeClient:
            def __init__(self, **kwargs):
                self.models = BatchFakeModels()

        with patch("services.agri_news_service.genai.Client", BatchFakeClient):
            enriched_cnt = asyncio.run(svc._batch_enrich_newest_articles(db, max_articles=10, timeout_seconds=5.0))

        assert enriched_cnt == 1
        db.refresh(row)
        assert not svc._needs_brief_enrichment(row.summary, row.key_takeaways_json)

        # Non-fatal when Gemini raises
        row2 = models.AgriNewsArticle(
            url_hash=svc.compute_url_hash("https://example.com/batch-2"),
            source_url="https://example.com/batch-2",
            title="New drip irrigation scheme announced",
            summary="Short summary.",
            key_takeaways_json=json.dumps([]),
            topic=7,
            state="Karnataka",
            source="The Hindu",
            image_url="/news-thumbs/topic-7.jpg",
            published_at=now,
            fetched_at=now,
        )
        db.add(row2)
        db.commit()

        class FailingBatchModels:
            def generate_content(self, **kwargs):
                raise RuntimeError("Batch timeout")

        class FailingBatchClient:
            def __init__(self, **kwargs):
                self.models = FailingBatchModels()

        with patch("services.agri_news_service.genai.Client", FailingBatchClient):
            failed_cnt = asyncio.run(svc._batch_enrich_newest_articles(db, max_articles=10, timeout_seconds=5.0))
        assert failed_cnt == 0
    finally:
        db.close()
        engine.dispose()


def test_get_news_serializer_strips_all_legacy_placeholders(tmp_path):
    from database import get_db

    assert svc._is_placeholder_text("Open the original article for full details.") is True
    assert svc._is_placeholder_text("Topic: Commodity Rates — open original article for complete details") is True
    assert svc._is_placeholder_text("Source: The Hindu (29 Dec 2026)") is True
    assert svc._is_placeholder_text("Reported by The Hindu on 29 Dec 2026. Open the original article for full details.") is True
    assert svc._is_placeholder_text("Wheat MSP rises by Rs 150 per quintal for Rabi 2026-27.") is False

    engine, TestingSession = _make_isolated_session(tmp_path)
    db = TestingSession()
    try:
        now = utc_now()
        legacy_row = models.AgriNewsArticle(
            url_hash=svc.compute_url_hash("https://example.com/legacy-junk"),
            source_url="https://example.com/legacy-junk",
            title="Karnataka announces paddy procurement centres",
            summary="Reported by The Hindu on 29 Dec 2026 under Commodity Rates. Open the original article for full details.",
            key_takeaways_json=json.dumps([
                "Source: The Hindu (29 Dec 2026)",
                "Topic: Commodity Rates — open original article for complete details",
                "Open the original article for full details.",
            ]),
            topic=1,
            state="Karnataka",
            source="The Hindu",
            image_url="/news-thumbs/topic-1.jpg",
            published_at=now - timedelta(minutes=10),
            fetched_at=now,
        )
        db.add(legacy_row)
        for i in range(3):
            db.add(
                models.AgriNewsArticle(
                    url_hash=svc.compute_url_hash(f"https://example.com/clean-{i}"),
                    source_url=f"https://example.com/clean-{i}",
                    title=f"Karnataka clean article {i}",
                    summary="Farmers get subsidized drip irrigation kits across all districts.",
                    key_takeaways_json=json.dumps([
                        "Up to 90% subsidy available for small and marginal farmers.",
                        "Apply online via state agriculture portal with RTC document.",
                        "Contact nearest Raitha Samparka Kendra for verification.",
                    ]),
                    topic=7,
                    state="Karnataka",
                    source="Deccan Herald",
                    image_url="/news-thumbs/topic-7.jpg",
                    published_at=now - timedelta(hours=i + 1),
                    fetched_at=now,
                )
            )
        db.commit()
        db.refresh(legacy_row)

        def override_get_db():
            yield db

        app.dependency_overrides[get_db] = override_get_db
        client = TestClient(app)

        resp = client.get("/api/news?state=Karnataka&scope=state&lang=en")
        assert resp.status_code == 200
        articles = resp.json()["articles"]
        card = next(a for a in articles if a["id"] == legacy_row.id)
        assert card["needs_brief"] is True
        assert "open the original article" not in card["summary"].lower()
        assert "open original article" not in card["summary"].lower()
        assert card["key_takeaways"] == []
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_enrich_unenriched_articles_in_db_chunked_mapping_and_cli_enrich_only(tmp_path, monkeypatch):
    import config
    from scripts import run_agri_news_sync

    engine, TestingSession = _make_isolated_session(tmp_path)
    db = TestingSession()
    try:
        now = utc_now()
        rows = []
        for idx in range(3):
            r = models.AgriNewsArticle(
                url_hash=svc.compute_url_hash(f"https://example.com/chunk-{idx}"),
                source_url=f"https://example.com/chunk-{idx}",
                title=f"Karnataka agri subsidy announcement {idx}",
                summary="Reported by Deccan Herald on 29 Dec 2026. Open the original article for full details.",
                key_takeaways_json=json.dumps(["Source: Deccan Herald"]),
                topic=5,
                state="Karnataka",
                source="Deccan Herald",
                image_url="/news-thumbs/topic-5.jpg",
                published_at=now - timedelta(minutes=idx * 10),
                fetched_at=now,
            )
            db.add(r)
            rows.append(r)
        db.commit()
        for r in rows:
            db.refresh(r)

        monkeypatch.setattr(config, "GEMINI_API_KEY", "test_chunk_key")
        chunk_calls = {"count": 0}

        class ChunkFakeResp:
            def __init__(self, text):
                self.text = text

        class ChunkFakeModels:
            def generate_content(self, **kwargs):
                chunk_calls["count"] += 1
                # First chunk (2 items with batch_size=2) succeeds using {id: {summary, key_takeaways}};
                # Second chunk (1 item) simulates Gemini failure -> non-fatal!
                if chunk_calls["count"] == 1:
                    payload = {
                        str(rows[0].id): {
                            "summary": "Karnataka expanded farm subsidy support across major districts for Rabi growers. Eligible farmers can claim direct bank transfers before the deadline.",
                            "key_takeaways": [
                                "Smallholders receive up to Rs 10,000 per hectare via direct benefit transfer.",
                                "Landowners with updated RTC records and Aadhaar seeding are eligible.",
                                "Apply at the local Raitha Samparka Kendra before January 31.",
                            ],
                        },
                        str(rows[1].id): {
                            "summary": "State agriculture department opened applications for subsidized farm implements this season. District offices will process verified claims within two weeks.",
                            "key_takeaways": [
                                "Subsidy covers 50% of approved rotavator and seed drill costs.",
                                "Priority is given to SC/ST and small marginal farmers across Karnataka.",
                                "Submit Aadhaar, bank passbook, and quotation on the Krishi portal.",
                            ],
                        },
                    }
                    return ChunkFakeResp(json.dumps(payload))
                raise RuntimeError("Simulated chunk failure")

        class ChunkFakeClient:
            def __init__(self, **kwargs):
                self.models = ChunkFakeModels()

        with patch("services.agri_news_service.genai.Client", ChunkFakeClient):
            enriched_count = asyncio.run(
                svc.enrich_unenriched_articles_in_db(db, limit=10, batch_size=2)
            )

        # Chunk 1 enriched 2 rows; Chunk 2 failed non-fatally (across candidate models)
        assert enriched_count == 2
        db.refresh(rows[0])
        db.refresh(rows[1])
        db.refresh(rows[2])
        assert not svc._needs_brief_enrichment(rows[0].summary, rows[0].key_takeaways_json)
        assert not svc._needs_brief_enrichment(rows[1].summary, rows[1].key_takeaways_json)
        assert svc._needs_brief_enrichment(rows[2].summary, rows[2].key_takeaways_json)

        # Verify CLI --enrich-only --limit runs enrich_unenriched_articles_in_db without calling RSS sync
        with (
            patch.object(run_agri_news_sync, "SessionLocal", return_value=db),
            patch.object(db, "close"),
            patch("scripts.run_agri_news_sync.enrich_unenriched_articles_in_db", new=AsyncMock(return_value=1)) as mock_enrich_cli,
            patch("scripts.run_agri_news_sync.sync_agri_news_to_db", new=AsyncMock()) as mock_rss_sync,
            patch.object(sys, "argv", ["run_agri_news_sync.py", "--enrich-only", "--limit", "120"]),
        ):
            asyncio.run(run_agri_news_sync.main())
            mock_enrich_cli.assert_awaited_once()
            assert mock_enrich_cli.await_args.kwargs["limit"] == 120
            mock_rss_sync.assert_not_called()
    finally:
        db.close()
        engine.dispose()


def test_non_english_translation_failure_does_not_poison_memory_or_news_cache(tmp_path, monkeypatch):
    import config
    from routers import news as news_router

    assert news_router.CACHE_STATE_PREFIX == "v4:"

    engine, TestingSession = _make_isolated_session(tmp_path)
    db = TestingSession()
    try:
        now = utc_now()
        for idx in range(4):
            db.add(
                models.AgriNewsArticle(
                    url_hash=svc.compute_url_hash(f"https://example.com/ka-fail-{idx}"),
                    source_url=f"https://example.com/ka-fail-{idx}",
                    title=f"Karnataka paddy MSP update {idx}",
                    summary=f"APMC procurement centres open for farmers in Mysuru district {idx}.",
                    key_takeaways_json=json.dumps([
                        "MSP procurement begins across Mysuru mandis this week.",
                        "Register Aadhaar and land records before bringing grain.",
                    ]),
                    topic=1,
                    state="Karnataka",
                    source="The Hindu",
                    image_url="/news-thumbs/topic-1.jpg",
                    published_at=now - timedelta(hours=idx + 1),
                    fetched_at=now,
                )
            )
        db.commit()

        monkeypatch.setattr(config, "GEMINI_API_KEY", "test_kn_fail_key")
        db_rows = svc.load_agri_news_from_db(db, state="Karnataka", lang="kn", scope="all")
        assert len(db_rows) == 4

        # 1) Gemini raises 503 UNAVAILABLE (retried once, then falls back to English)
        call_counts = {"503": 0}

        class UnavailableModels:
            def generate_content(self, **kwargs):
                call_counts["503"] += 1
                raise RuntimeError("503 UNAVAILABLE: model overloaded")

        class UnavailableClient:
            def __init__(self, **kwargs):
                self.models = UnavailableModels()

        with (
            patch("services.agri_news_service.genai.Client", UnavailableClient),
            patch("services.agri_news_service.asyncio.sleep", new=AsyncMock()),
        ):
            loc_res = asyncio.run(
                svc.localize_db_articles(db_rows, state="Karnataka", lang="kn", scope="all")
            )
            assert len(loc_res) == 4
            assert loc_res[0]["title"] == db_rows[0]["title"]
            assert call_counts["503"] == 2  # 1 chunk retried once
            assert svc._MEMORY_CACHE.get(("karnataka", "all", "kn")) is None

            curated = asyncio.run(
                news_router._get_or_curate_articles(
                    db=db,
                    state="Karnataka",
                    location="Karnataka",
                    lang="kn",
                    scope="all",
                )
            )
            assert curated["cached"] is False
            assert len(curated["articles"]) >= 4
            assert svc._MEMORY_CACHE.get(("karnataka", "all", "kn")) is None
            assert (
                db.query(models.NewsCache)
                .filter(models.NewsCache.lang == "kn")
                .count()
                == 0
            )

        # 2) Gemini returns untranslated English JSON (no Indic script change)
        class EchoEnglishModels:
            def generate_content(self, **kwargs):
                prompt_text = kwargs["contents"][0]
                raw_json = prompt_text.split("INPUT JSON:\n", 1)[1]
                items = json.loads(raw_json)
                resp_items = [
                    {
                        "id": it["id"],
                        "title": it["title"],
                        "summary": it["summary"],
                        "content": "",
                        "key_takeaways": it.get("key_takeaways") or ["English bullet"],
                        "voice_query_prompt": it.get("voice_query_prompt") or "",
                    }
                    for it in items
                ]

                class Resp:
                    text = json.dumps({"items": resp_items})

                return Resp()

        class EchoEnglishClient:
            def __init__(self, **kwargs):
                self.models = EchoEnglishModels()

        with patch("services.agri_news_service.genai.Client", EchoEnglishClient):
            curated_echo = asyncio.run(
                news_router._get_or_curate_articles(
                    db=db,
                    state="Karnataka",
                    location="Karnataka",
                    lang="kn",
                    scope="all",
                )
            )
            assert curated_echo["cached"] is False
            assert svc._MEMORY_CACHE.get(("karnataka", "all", "kn")) is None
            assert (
                db.query(models.NewsCache)
                .filter(models.NewsCache.lang == "kn")
                .count()
                == 0
            )

        # 3) Stale English-only v4: row in news_cache self-heals as cache miss for Indic langs
        news_router._write_news_cache(
            db,
            "Karnataka:all",
            "kn",
            [{"id": 1, "title": "English title only", "summary": "English summary only", "is_live": True}],
            source="neon_db",
        )
        assert news_router._read_news_cache(db, "Karnataka:all", "kn") is None
    finally:
        db.close()
        engine.dispose()


def test_localize_articles_via_gemini_chunks_merges_and_caches_cleanly(tmp_path, monkeypatch):
    import config
    from routers import news as news_router

    engine, TestingSession = _make_isolated_session(tmp_path)
    db = TestingSession()
    try:
        monkeypatch.setattr(config, "GEMINI_API_KEY", "test_kn_ok_key")

        # 1) Direct chunking & merge test with 26 articles (first 24 in 4 chunks of 6; last 2 untouched)
        articles = []
        for idx in range(26):
            articles.append({
                "id": 9000 + idx,
                "topic": (idx % 9) + 1,
                "category_id": (idx % 9) + 1,
                "title": f"Karnataka drip irrigation update {idx}",
                "title_kannada": None,
                "summary": f"Farmers receive subsidy for solar pumps and drip kits {idx}.",
                "summary_kannada": None,
                "content": "" if idx % 2 == 0 else ("A" * 500),
                "key_takeaways": [f"Takeaway A {idx}", f"Takeaway B {idx}"],
                "voice_query_prompt": f"Tell me about update {idx}",
                "is_live": True,
                "state": "Karnataka",
                "scope": "state",
            })

        observed_chunks = []
        first_chunk_transient_failed = {"done": False}

        class ChunkedKannadaModels:
            def generate_content(self, **kwargs):
                assert kwargs["model"] == "gemini-3.5-flash-lite"
                assert kwargs["config"].max_output_tokens == 4096
                prompt_text = kwargs["contents"][0]
                chunk_items = json.loads(prompt_text.split("INPUT JSON:\n", 1)[1])
                observed_chunks.append(chunk_items)

                # Verify compact payload rules: <=6 items, empty content omitted, non-empty capped at 300
                assert 1 <= len(chunk_items) <= 6
                for ci in chunk_items:
                    if "content" in ci:
                        assert 0 < len(ci["content"]) <= 300

                # Simulate transient 503 once on the very first call to verify 1.5s retry succeeds
                if not first_chunk_transient_failed["done"]:
                    first_chunk_transient_failed["done"] = True
                    raise RuntimeError("503 UNAVAILABLE temporary spike")

                translated_items = [
                    {
                        "id": ci["id"],
                        "title": f"ಕರ್ನಾಟಕ ಹನಿ ನೀರಾವರಿ ಸುದ್ದಿ {ci['id']}",
                        "summary": f"ರೈತರಿಗೆ ಸೋಲಾರ್ ಪಂಪ್ ಸಹಾಯಧನ {ci['id']}.",
                        "content": "",
                        "key_takeaways": [f"ಪ್ರಮುಖ ಅಂಶ {ci['id']}"],
                        "voice_query_prompt": f"ಹೆಚ್ಚಿನ ಮಾಹಿತಿ {ci['id']}",
                    }
                    for ci in chunk_items
                ]

                class Resp:
                    text = json.dumps({"items": translated_items}, ensure_ascii=False)

                return Resp()

        class ChunkedKannadaClient:
            def __init__(self, **kwargs):
                self.models = ChunkedKannadaModels()

        with (
            patch("services.agri_news_service.genai.Client", ChunkedKannadaClient),
            patch("services.agri_news_service.asyncio.sleep", new=AsyncMock()),
        ):
            localized_26 = asyncio.run(svc._localize_articles_via_gemini(articles, "kn"))

        assert len(localized_26) == 26
        # 4 chunks of 6 + 1 retry = 5 calls
        assert len(observed_chunks) == 5
        assert svc.is_translation_effective(articles, localized_26, "kn") is True

        for idx in range(24):
            art = localized_26[idx]
            assert art["title"].startswith("ಕರ್ನಾಟಕ ಹನಿ ನೀರಾವರಿ ಸುದ್ದಿ")
            assert art["summary"].startswith("ರೈತರಿಗೆ ಸೋಲಾರ್ ಪಂಪ್ ಸಹಾಯಧನ")
            assert art["title_kannada"] == art["title"]
            assert art["summary_kannada"] == art["summary"]
        for idx in range(24, 26):
            assert localized_26[idx]["title"] == articles[idx]["title"]
            assert localized_26[idx]["title_kannada"] is None

        # 2) End-to-end DB + _get_or_curate_articles caches cleanly in _MEMORY_CACHE and v4: news_cache
        now = utc_now()
        for idx in range(4):
            db.add(
                models.AgriNewsArticle(
                    url_hash=svc.compute_url_hash(f"https://example.com/ka-ok-{idx}"),
                    source_url=f"https://example.com/ka-ok-{idx}",
                    title=f"Karnataka solar pump subsidy {idx}",
                    summary=f"KREDL expands PM-KUSUM support in Karnataka {idx}.",
                    key_takeaways_json=json.dumps(["80% subsidy", "Apply online"]),
                    topic=9,
                    state="Karnataka",
                    source="Deccan Herald",
                    image_url="/news-thumbs/topic-9.jpg",
                    published_at=now - timedelta(hours=idx + 1),
                    fetched_at=now,
                )
            )
            db.add(
                models.AgriNewsArticle(
                    url_hash=svc.compute_url_hash(f"https://example.com/in-ok-{idx}"),
                    source_url=f"https://example.com/in-ok-{idx}",
                    title=f"PM-KISAN central installment {idx}",
                    summary=f"Union Cabinet approves nationwide disbursement {idx}.",
                    key_takeaways_json=json.dumps(["DBT transfer", "Nationwide"]),
                    topic=5,
                    state="All India",
                    source="PIB India",
                    image_url="/news-thumbs/topic-5.jpg",
                    published_at=now - timedelta(hours=idx + 1),
                    fetched_at=now,
                )
            )
        db.commit()

        with patch("services.agri_news_service.genai.Client", ChunkedKannadaClient):
            res1 = asyncio.run(
                news_router._get_or_curate_articles(
                    db=db,
                    state="Karnataka",
                    location="Karnataka",
                    lang="kn",
                    scope="all",
                )
            )
        assert res1["cached"] is False
        live_1 = [a for a in res1["articles"] if a["is_live"]]
        assert len(live_1) == 8
        assert all(a["title"].startswith("ಕರ್ನಾಟಕ ಹನಿ ನೀರಾವರಿ ಸುದ್ದಿ") for a in live_1)
        assert all(a["title_kannada"] == a["title"] for a in live_1)
        assert svc._MEMORY_CACHE.get(("karnataka", "all", "kn")) is not None

        cache_row = (
            db.query(models.NewsCache)
            .filter(
                models.NewsCache.state == "v4:Karnataka:all",
                models.NewsCache.lang == "kn",
            )
            .first()
        )
        assert cache_row is not None
        assert news_router._read_news_cache(db, "Karnataka:all", "kn") is not None

        # Clear memory cache and verify v4: news_cache serves cleanly without calling Gemini
        svc.clear_memory_cache()
        with patch("services.agri_news_service.genai.Client", side_effect=AssertionError("Should hit v4 news_cache")):
            res2 = asyncio.run(
                news_router._get_or_curate_articles(
                    db=db,
                    state="Karnataka",
                    location="Karnataka",
                    lang="kn",
                    scope="all",
                )
            )
        assert res2["cached"] is True
        live_2 = [a for a in res2["articles"] if a["is_live"]]
        assert len(live_2) == 8
        assert all(a["title"].startswith("ಕರ್ನಾಟಕ ಹನಿ ನೀರಾವರಿ ಸುದ್ದಿ") for a in live_2)
    finally:
        db.close()
        engine.dispose()

