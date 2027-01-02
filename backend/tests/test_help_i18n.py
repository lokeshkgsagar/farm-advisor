"""
Unit and API tests for Kannada (kn) and Hindi (hi) localization of Help & Service
Contacts (`/api/help-directory/contacts`, `/api/help/contacts`) and Live Shop
Tool/Machine Offers (`/api/catalog/search-offers`).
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

import config  # noqa: E402
import database  # noqa: E402
import models  # noqa: E402
import seed_data  # noqa: E402
from main import app  # noqa: E402
from routers import auth  # noqa: E402
from routers.business_portal import query_ranked_shop_offers  # noqa: E402
from services.help_i18n import (  # noqa: E402
    _short_lang,
    localize_location_text,
    localize_service_contact,
    localize_shop_offer,
)


KN_RE = re.compile(r"[\u0C80-\u0CFF]")
HI_RE = re.compile(r"[\u0900-\u097F]")


@pytest.fixture()
def help_i18n_env(monkeypatch):
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

    db = TestingSessionLocal()
    try:
        seed_data.seed_users(db)
        seed_data.seed_service_contacts(db)
        seed_data.seed_catalog_and_success_rates(db)
        seed_data.seed_shop_inventory(db)
    finally:
        db.close()

    def override_get_db():
        s = TestingSessionLocal()
        try:
            yield s
        finally:
            s.close()

    auth.reset_rate_limits()
    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", TestingSessionLocal)
    monkeypatch.setenv("ENV", "development")
    monkeypatch.setattr(config, "ENV", "development")
    monkeypatch.setattr(config, "APP_ENV", "development")
    monkeypatch.setattr(config, "DEBUG", True)
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal
    finally:
        auth.reset_rate_limits()
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_short_lang_normalization():
    assert _short_lang("kn-IN") == "kn"
    assert _short_lang("hi-IN") == "hi"
    assert _short_lang("en-IN") == "en"
    assert _short_lang("kn") == "kn"
    assert _short_lang("hi") == "hi"
    assert _short_lang(None) == "en"


def test_all_32_seeded_service_contacts_localized_kn_hi_and_en(help_i18n_env):
    _, SessionLocal = help_i18n_env
    db = SessionLocal()
    try:
        contacts = db.query(models.ServiceContact).order_by(models.ServiceContact.id.asc()).all()
        assert len(contacts) == 32
        agronomists = [c for c in contacts if c.category == "Agronomist"]
        assert len(agronomists) == 12

        for c in contacts:
            for lang, script_re in (("kn", KN_RE), ("kn-IN", KN_RE), ("hi", HI_RE), ("hi-IN", HI_RE)):
                loc = localize_service_contact(c, language=lang)
                assert loc["id"] == c.id
                assert loc["name"] == c.name
                assert loc["category"] == c.category
                assert loc["phone"] == c.phone
                assert loc["location"] == c.location
                assert loc["notes"] == c.notes
                assert loc["specialization"] == c.specialization
                assert loc["qualification_or_reg"] == c.qualification_or_reg

                assert loc["localized_name"] and script_re.search(loc["localized_name"]), f"Missing name {lang} for {c.name}"
                assert loc["localized_location"] and script_re.search(loc["localized_location"]), f"Missing location {lang} for {c.location}"
                assert loc["localized_notes"] and script_re.search(loc["localized_notes"]), f"Missing notes {lang} for {c.name}"
                if c.specialization:
                    assert loc["localized_specialization"] and script_re.search(loc["localized_specialization"])
                else:
                    assert loc["localized_specialization"] is None
                if c.qualification_or_reg:
                    assert loc["localized_qualification_or_reg"] and script_re.search(loc["localized_qualification_or_reg"])
                else:
                    assert loc["localized_qualification_or_reg"] is None

            for en_lang in ("en", "en-IN", "fr-FR"):
                loc_en = localize_service_contact(c, language=en_lang)
                assert loc_en["name"] == c.name
                assert loc_en["localized_name"] is None
                assert loc_en["localized_location"] is None
                assert loc_en["localized_notes"] is None
                assert loc_en["localized_specialization"] is None
                assert loc_en["localized_qualification_or_reg"] is None
    finally:
        db.close()


def test_custom_service_contact_and_location_token_fallback():
    custom_in_karnataka = {
        "id": 999,
        "name": "Custom Local Helper",
        "category": "Electricians",
        "phone": "+91 90000 00001",
        "location": "Main Road, Sirsi, Uttara Kannada",
        "notes": "Custom unseeded note",
        "specialization": None,
        "qualification_or_reg": None,
    }
    kn_custom = localize_service_contact(custom_in_karnataka, "kn")
    assert kn_custom["localized_name"] is None
    assert kn_custom["localized_notes"] is None
    assert KN_RE.search(kn_custom["localized_location"])

    assert localize_location_text("Unknown Place XYZ", "kn") is None
    assert localize_location_text("Shivamogga", "en") is None


def test_all_seeded_shop_offers_categories_and_units_kn_hi_en(help_i18n_env):
    _, SessionLocal = help_i18n_env
    db = SessionLocal()
    try:
        offers = query_ranked_shop_offers(db=db)
        assert len(offers) >= 9

        for offer in offers:
            for lang, script_re in (("kn", KN_RE), ("hi", HI_RE)):
                loc = localize_shop_offer(offer, language=lang)
                assert loc["item_name"] == offer["item_name"]
                assert loc["category"] == offer["category"]
                assert loc["unit"] == offer["unit"]
                assert loc["shop_name"] == offer["shop_name"]
                assert loc["district"] == offer["district"]
                assert loc["selling_price_inr"] == offer["selling_price_inr"]

                assert loc["localized_item_name"] and script_re.search(loc["localized_item_name"])
                assert loc["localized_category"] and script_re.search(loc["localized_category"])
                assert loc["localized_unit"] and script_re.search(loc["localized_unit"])
                assert loc["localized_shop_name"] and script_re.search(loc["localized_shop_name"])
                assert loc["localized_district"] and script_re.search(loc["localized_district"])

            loc_en = localize_shop_offer(offer, language="en")
            assert loc_en["localized_item_name"] is None
            assert loc_en["localized_category"] is None
            assert loc_en["localized_unit"] is None
            assert loc_en["localized_shop_name"] is None
            assert loc_en["localized_district"] is None
    finally:
        db.close()

    # Check all 7 required categories & 7 units
    for cat in ("machinery", "tools", "water_pump", "inputs", "fertilizer", "pesticide", "seeds"):
        for lang, script_re in (("kn", KN_RE), ("hi", HI_RE)):
            loc = localize_shop_offer({"category": cat}, language=lang)
            assert loc["localized_category"] and script_re.search(loc["localized_category"])

    for unit in ("unit", "set", "pipe", "bag", "piece", "litre", "kg"):
        for lang, script_re in (("kn", KN_RE), ("hi", HI_RE)):
            loc = localize_shop_offer({"unit": unit}, language=lang)
            assert loc["localized_unit"] and script_re.search(loc["localized_unit"])


def test_help_and_catalog_endpoints_via_testclient(help_i18n_env):
    client, _ = help_i18n_env

    # 1. GET /api/help-directory/contacts?language=kn
    r_dir_kn = client.get("/api/help-directory/contacts", params={"language": "kn"})
    assert r_dir_kn.status_code == 200
    dir_kn = r_dir_kn.json()
    assert len(dir_kn) == 32
    assert all(KN_RE.search(c["localized_name"]) for c in dir_kn)
    assert all(KN_RE.search(c["localized_location"]) for c in dir_kn)
    assert all(KN_RE.search(c["localized_notes"]) for c in dir_kn)
    agros_kn = [c for c in dir_kn if c["category"] == "Agronomist"]
    assert len(agros_kn) == 12
    assert all(KN_RE.search(c["localized_specialization"]) for c in agros_kn)
    assert all(KN_RE.search(c["localized_qualification_or_reg"]) for c in agros_kn)

    # 2. GET /api/help/contacts?language=hi
    r_help_hi = client.get("/api/help/contacts", params={"language": "hi"})
    assert r_help_hi.status_code == 200
    help_hi = r_help_hi.json()
    assert len(help_hi) == 32
    assert all(HI_RE.search(c["localized_name"]) for c in help_hi)
    assert all(HI_RE.search(c["localized_location"]) for c in help_hi)
    assert all(HI_RE.search(c["localized_notes"]) for c in help_hi)

    # 3. English preserves canonical and returns None for localized_*
    r_help_en = client.get("/api/help/contacts", params={"language": "en"})
    assert r_help_en.status_code == 200
    for c in r_help_en.json():
        assert c["name"]
        assert c["localized_name"] is None
        assert c["localized_location"] is None
        assert c["localized_notes"] is None

    # 4. GET /api/catalog/search-offers?language=kn preserves Monthly Pass priority ranking
    r_cat_kn = client.get("/api/catalog/search-offers", params={"q": "Power Tiller", "language": "kn"})
    assert r_cat_kn.status_code == 200
    offers_kn = r_cat_kn.json()["offers"]
    assert len(offers_kn) >= 2
    assert offers_kn[0]["shop_name"] == "Annapurna Agro Kendra"
    assert offers_kn[0]["is_monthly_pass"] is True
    assert KN_RE.search(offers_kn[0]["localized_item_name"])
    assert KN_RE.search(offers_kn[0]["localized_category"])
    assert KN_RE.search(offers_kn[0]["localized_unit"])
    assert KN_RE.search(offers_kn[0]["localized_shop_name"])
    assert KN_RE.search(offers_kn[0]["localized_district"])

    r_cat_en = client.get("/api/catalog/search-offers", params={"q": "Power Tiller", "language": "en"})
    assert r_cat_en.status_code == 200
    for o in r_cat_en.json()["offers"]:
        assert o["localized_item_name"] is None
        assert o["localized_shop_name"] is None
