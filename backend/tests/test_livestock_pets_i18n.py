"""
API and unit tests for Kannada (kn) and Hindi (hi) localization of
`GET /api/livestock-pets` and `backend/services/livestock_pets_i18n.py`.
"""
import asyncio
from pathlib import Path
import re
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import database  # noqa: E402
import models  # noqa: E402
import seed_data  # noqa: E402
from main import app  # noqa: E402
from services.livestock_pets_i18n import (  # noqa: E402
    _short_lang,
    localize_age,
    localize_livestock_pet_listing,
    localize_location,
)


KN_RE = re.compile(r"[\u0C80-\u0CFF]")
HI_RE = re.compile(r"[\u0900-\u097F]")

LOCALIZED_FIELDS = (
    "localized_title",
    "localized_breed_or_type",
    "localized_age",
    "localized_location",
    "localized_owner_name",
    "localized_description",
)

EXPECTED_CATEGORIES = {"Poultry", "Goats & Sheep", "Pets", "Domestic Animals"}


@pytest.fixture()
def livestock_i18n_client(monkeypatch):
    """Isolated in-memory SQLite DB seeded with all livestock & pet listings."""
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

    db = TestingSessionLocal()
    try:
        seed_data.seed_livestock_pet_listings(db)
    finally:
        db.close()

    def override_get_db():
        s = TestingSessionLocal()
        try:
            yield s
        finally:
            s.close()

    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", TestingSessionLocal)
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_short_lang_normalization():
    assert _short_lang("kn-IN") == "kn"
    assert _short_lang("kn_IN") == "kn"
    assert _short_lang("hi-IN") == "hi"
    assert _short_lang("en-IN") == "en"
    assert _short_lang("Kannada") == "kn"
    assert _short_lang("Hindi") == "hi"
    assert _short_lang("") == "en"
    assert _short_lang("ta-IN") == "ta"


def test_localize_age_units_plurality_and_ranges():
    # Singular & plural weeks, months, years, days
    assert localize_age("1 week", "kn") == "1 ವಾರ"
    assert localize_age("7 weeks", "kn") == "7 ವಾರಗಳು"
    assert localize_age("7 weeks", "hi") == "7 सप्ताह"

    assert localize_age("1 month", "kn") == "1 ತಿಂಗಳು"
    assert localize_age("2 months", "kn") == "2 ತಿಂಗಳುಗಳು"
    assert localize_age("1 month", "hi") == "1 महीना"
    assert localize_age("3 months", "hi") == "3 महीने"
    assert localize_age("8 months", "kn-IN") == "8 ತಿಂಗಳುಗಳು"

    assert localize_age("1 year", "kn") == "1 ವರ್ಷ"
    assert localize_age("4 years", "kn") == "4 ವರ್ಷಗಳು"
    assert localize_age("1.5 years", "kn") == "1.5 ವರ್ಷಗಳು"
    assert localize_age("1 year", "hi") == "1 साल"
    assert localize_age("1.5 years", "hi") == "1.5 साल"
    assert localize_age("4 years", "hi") == "4 साल"

    assert localize_age("1 day", "kn") == "1 ದಿನ"
    assert localize_age("10 days", "kn") == "10 ದಿನಗಳು"
    assert localize_age("10 days", "hi") == "10 दिन"

    # Ranges
    assert localize_age("6 - 8 months", "kn") == "6 - 8 ತಿಂಗಳುಗಳು"
    assert localize_age("6 - 8 months", "hi") == "6 - 8 महीने"

    # English / unmapped / empty
    assert localize_age("6 months", "en") is None
    assert localize_age("6 months", "en-IN") is None
    assert localize_age("6 months", "ta") is None
    assert localize_age(None, "kn") is None
    assert localize_age("   ", "hi") is None


def test_localize_location_seeded_and_custom_fallback():
    # Seeded locations
    assert localize_location("Sakleshpur, Hassan", "kn") == "ಸಕಲೇಶಪುರ, ಹಾಸನ"
    assert localize_location("Sakleshpur, Hassan", "hi") == "सकलेशपुर, हासन"
    assert localize_location("Hessarghatta, Bengaluru Rural", "kn") == "ಹೆಸರಘಟ್ಟ, ಬೆಂಗಳೂರು ಗ್ರಾಮಾಂತರ"
    assert localize_location("Hessarghatta, Bengaluru Rural", "hi") == "हेसरघट्टा, बेंगलुरु ग्रामीण"

    # Custom user listing locations via district/taluk token fallback
    assert localize_location("Mandya", "kn") == "ಮಂಡ್ಯ"
    assert localize_location("Mandya", "hi") == "मंड्या"
    assert localize_location("Sagara, Shivamogga", "kn") == "ಸಾಗರ, ಶಿವಮೊಗ್ಗ"
    assert localize_location("Sagara, Shivamogga", "hi") == "सागर, शिवमोग्गा"

    # Unknown location / English / unmapped
    assert localize_location("Mandya", "en") is None
    assert localize_location("Mandya", "fr") is None
    assert localize_location("Unknown Hamlet", "kn") is None
    assert localize_location(None, "kn") is None


def test_custom_listing_localization_and_english_nulls():
    custom = {
        "id": 999,
        "title": "Backyard Kadaknath Rooster",
        "category": "Poultry",
        "breed_or_type": "Kadaknath",
        "quantity": 2,
        "age": "6 - 8 months",
        "price_inr": 2500.0,
        "location": "Sagara, Shivamogga",
        "owner_name": "Raghavendra Rao",
        "owner_phone": "+91 90000 11111",
        "description": "Healthy farm raised birds.",
        "created_at": "2027-01-01T00:00:00",
    }

    kn_out = localize_livestock_pet_listing(custom, "kn")
    assert kn_out["title"] == custom["title"]
    assert kn_out["owner_name"] == custom["owner_name"]
    assert kn_out["localized_title"] is None
    assert kn_out["localized_owner_name"] is None
    assert kn_out["localized_description"] is None
    assert kn_out["localized_age"] == "6 - 8 ತಿಂಗಳುಗಳು"
    assert kn_out["localized_location"] == "ಸಾಗರ, ಶಿವಮೊಗ್ಗ"

    en_out = localize_livestock_pet_listing(custom, "en")
    for field in LOCALIZED_FIELDS:
        assert en_out[field] is None
    for key in ("id", "title", "category", "breed_or_type", "quantity", "age", "price_inr", "location", "owner_name", "owner_phone", "description"):
        assert en_out[key] == custom[key]


def test_api_all_seeded_listings_kannada_and_hindi(livestock_i18n_client):
    client, _ = livestock_i18n_client

    en_resp = client.get("/api/livestock-pets", params={"language": "en"})
    assert en_resp.status_code == 200
    en_items = en_resp.json()
    assert len(en_items) == 10
    assert {item["category"] for item in en_items} == EXPECTED_CATEGORIES

    for item in en_items:
        for field in LOCALIZED_FIELDS:
            assert item[field] is None

    kn_resp = client.get("/api/livestock-pets", params={"language": "kn"})
    assert kn_resp.status_code == 200
    kn_items = kn_resp.json()
    assert len(kn_items) == 10

    for en_item, kn_item in zip(en_items, kn_items):
        for canonical in (
            "id",
            "title",
            "category",
            "breed_or_type",
            "quantity",
            "age",
            "price_inr",
            "location",
            "owner_name",
            "owner_phone",
            "description",
            "created_at",
        ):
            assert kn_item[canonical] == en_item[canonical]

        for field in LOCALIZED_FIELDS:
            assert kn_item[field], f"Missing {field} in kn for {en_item['title']}"
            assert KN_RE.search(kn_item[field]), f"Expected Kannada script in {field}: {kn_item[field]}"

    hi_resp = client.get("/api/livestock-pets", params={"language": "hi"})
    assert hi_resp.status_code == 200
    hi_items = hi_resp.json()
    assert len(hi_items) == 10

    for en_item, hi_item in zip(en_items, hi_items):
        for canonical in (
            "id",
            "title",
            "category",
            "breed_or_type",
            "quantity",
            "age",
            "price_inr",
            "location",
            "owner_name",
            "owner_phone",
            "description",
            "created_at",
        ):
            assert hi_item[canonical] == en_item[canonical]

        for field in LOCALIZED_FIELDS:
            assert hi_item[field], f"Missing {field} in hi for {en_item['title']}"
            assert HI_RE.search(hi_item[field]), f"Expected Devanagari script in {field}: {hi_item[field]}"


def test_api_filters_sorting_and_bcp47_codes_preserved(livestock_i18n_client):
    client, _ = livestock_i18n_client

    # Category filter + price_asc sorting + BCP-47 language code
    resp = client.get(
        "/api/livestock-pets",
        params={"category": "Poultry", "sort_by": "price_asc", "language": "kn-IN"},
    )
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 3
    prices = [x["price_inr"] for x in items]
    assert prices == sorted(prices)
    for item in items:
        assert item["category"] == "Poultry"
        assert KN_RE.search(item["localized_title"])

    # Price range filter + hi-IN
    resp_hi = client.get(
        "/api/livestock-pets",
        params={"min_price": 20000, "max_price": 40000, "language": "hi-IN"},
    )
    assert resp_hi.status_code == 200
    hi_items = resp_hi.json()
    assert len(hi_items) == 2
    for item in hi_items:
        assert 20000 <= item["price_inr"] <= 40000
        assert item["category"] == "Goats & Sheep"
        assert HI_RE.search(item["localized_description"])

    # Default language (omitted) returns None for localized_* fields
    default_resp = client.get("/api/livestock-pets")
    assert default_resp.status_code == 200
    for item in default_resp.json():
        for field in LOCALIZED_FIELDS:
            assert item[field] is None
