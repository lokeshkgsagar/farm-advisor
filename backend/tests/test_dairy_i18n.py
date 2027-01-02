"""
API and unit tests for Kannada (kn) and Hindi (hi) localization across all 8 Dairy
read endpoints in backend/routers/dairy.py.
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
from routers import dairy  # noqa: E402


KN_RE = re.compile(r"[\u0C80-\u0CFF]")
HI_RE = re.compile(r"[\u0900-\u097F]")


@pytest.fixture()
def dairy_i18n_client(monkeypatch):
    """Isolated in-memory SQLite DB seeded with all Dairy tables, doctors, and cattle."""
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

    db = TestingSessionLocal()
    try:
        seed_data.seed_dairy_module(db)
        seed_data.seed_vet_doctors(db)
        seed_data.seed_cattle_listings(db)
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
    monkeypatch.setattr(dairy, "engine", test_engine)
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_dairy_endpoints_kannada_localization(dairy_i18n_client):
    """language=kn returns Kannada script across all 8 endpoints and keeps canonical fields."""
    # 1. Advisory
    adv = dairy_i18n_client.get(
        "/api/dairy/advisory",
        params={"state": "Karnataka", "location_name": "Bengaluru", "language": "kn-IN"},
    )
    assert adv.status_code == 200
    adv_json = adv.json()
    assert KN_RE.search(adv_json["title"])
    assert KN_RE.search(adv_json["subtitle"])
    assert "Bengaluru" not in adv_json["subtitle"]
    assert "ಬೆಂಗಳೂರು" in adv_json["subtitle"]

    # 2. Procurement rates
    rates = dairy_i18n_client.get(
        "/api/dairy/procurement-rates",
        params={"state": "Karnataka", "language": "kn"},
    )
    assert rates.status_code == 200
    rate_rows = rates.json()
    assert len(rate_rows) > 0
    for row in rate_rows:
        assert row["milk_type"] in ("Cow", "Buffalo")
        assert KN_RE.search(row["milk_type_localized"])
        assert KN_RE.search(row["slab_name"])
        assert KN_RE.search(row["notes"])

    # 3. Breeds
    breeds = dairy_i18n_client.get(
        "/api/dairy/breeds",
        params={"state": "Karnataka", "language": "kn"},
    )
    assert breeds.status_code == 200
    breed_rows = breeds.json()
    assert len(breed_rows) >= 7
    for b in breed_rows:
        assert b["animal_type"] in ("Cow", "Buffalo")
        assert KN_RE.search(b["breed_localized"])
        assert KN_RE.search(b["description"])
        assert KN_RE.search(b["voice_query_text"])
        assert b["breed_localized"] in b["voice_query_text"]

    # 4. Feed plans
    feeds = dairy_i18n_client.get(
        "/api/dairy/feed-plans",
        params={"state": "Karnataka", "language": "kn"},
    )
    assert feeds.status_code == 200
    feed_rows = feeds.json()
    assert len(feed_rows) >= 4
    for fp in feed_rows:
        assert KN_RE.search(fp["plan_title_localized"])
        assert KN_RE.search(fp["schedule_tips"])
        assert KN_RE.search(fp["regional_fodder_tip"])

    # 5. Sire / Breeding guide
    sires = dairy_i18n_client.get(
        "/api/dairy/breeding-guide",
        params={"state": "Karnataka", "language": "kn"},
    )
    assert sires.status_code == 200
    sire_rows = sires.json()
    assert len(sire_rows) >= 9
    for sg in sire_rows:
        assert KN_RE.search(sg["dam_breed_localized"])
        assert KN_RE.search(sg["recommended_sire_localized"])
        assert KN_RE.search(sg["purpose"])
        assert KN_RE.search(sg["expected_gain"])
        assert KN_RE.search(sg["inbreeding_caution"])

    # 6. Disease advisor
    diseases = dairy_i18n_client.get(
        "/api/dairy/disease-advisor",
        params={"state": "Karnataka", "language": "kn"},
    )
    assert diseases.status_code == 200
    disease_rows = diseases.json()
    assert len(disease_rows) >= 7
    for d in disease_rows:
        assert d["urgency_level"] in ("Emergency", "High", "Medium", "Low")
        assert d["symptom_key"].isascii()
        assert KN_RE.search(d["symptom_localized"])
        assert KN_RE.search(d["suspected_localized"])
        assert KN_RE.search(d["immediate_first_aid"])
        assert KN_RE.search(d["avoid_doing"])
        assert KN_RE.search(d["recommended_query"])
        assert all(KN_RE.search(a) for a in d["state_seasonal_alerts"])

    # 7. Vet doctors
    doctors = dairy_i18n_client.get(
        "/api/dairy/doctors",
        params={"language": "kn"},
    )
    assert doctors.status_code == 200
    doctor_rows = doctors.json()
    assert len(doctor_rows) >= 8
    for doc in doctor_rows:
        assert doc["doctor_type"] in ("Local Cow Doctor", "Veterinary Doctor")
        assert doc["phone"]
        assert KN_RE.search(doc["specialization"])
        assert KN_RE.search(doc["location"])

    # 8. Cattle listings
    cattle = dairy_i18n_client.get(
        "/api/dairy/cattle",
        params={"state": "Karnataka", "language": "kn"},
    )
    assert cattle.status_code == 200
    cattle_rows = cattle.json()
    assert len(cattle_rows) >= 5
    for item in cattle_rows:
        assert item["animal_type"] in ("Cow", "Buffalo", "Heifer", "Calf")
        assert item["breed"].isascii()
        assert KN_RE.search(item["title"])
        assert KN_RE.search(item["description"])
        assert KN_RE.search(item["location"])


def test_dairy_endpoints_english_preserves_canonical_and_text(dairy_i18n_client):
    """language=en returns English text without Kannada/Devanagari and preserves canonical fields."""
    adv = dairy_i18n_client.get(
        "/api/dairy/advisory",
        params={"state": "Karnataka", "location_name": "Bengaluru", "language": "en-IN"},
    ).json()
    assert "Bengaluru" in adv["subtitle"]
    assert not KN_RE.search(adv["subtitle"]) and not HI_RE.search(adv["subtitle"])

    rates = dairy_i18n_client.get(
        "/api/dairy/procurement-rates",
        params={"state": "Karnataka", "language": "en"},
    ).json()
    assert all(r["milk_type"] in ("Cow", "Buffalo") for r in rates)
    assert all(r["slab_name"] == "Karnataka Standard" for r in rates)
    assert all(not KN_RE.search(r["notes"]) and not HI_RE.search(r["notes"]) for r in rates)

    breeds = dairy_i18n_client.get("/api/dairy/breeds", params={"language": "en"}).json()
    assert all(b["breed_localized"] is None for b in breeds)
    assert all(not KN_RE.search(b["description"]) for b in breeds)

    feeds = dairy_i18n_client.get("/api/dairy/feed-plans", params={"language": "en"}).json()
    assert all(fp["plan_title_localized"] is None for fp in feeds)
    assert all(not KN_RE.search(fp["schedule_tips"]) for fp in feeds)

    sires = dairy_i18n_client.get("/api/dairy/breeding-guide", params={"language": "en"}).json()
    assert all(sg["dam_breed_localized"] is None for sg in sires)
    assert all(not KN_RE.search(sg["purpose"]) for sg in sires)

    diseases = dairy_i18n_client.get("/api/dairy/disease-advisor", params={"language": "en"}).json()
    assert all(d["urgency_level"] in ("Emergency", "High", "Medium", "Low") for d in diseases)
    assert all(not KN_RE.search(d["immediate_first_aid"]) for d in diseases)

    doctors = dairy_i18n_client.get("/api/dairy/doctors", params={"language": "en"}).json()
    assert all(d["doctor_type"] in ("Local Cow Doctor", "Veterinary Doctor") for d in doctors)
    assert all(not KN_RE.search(d["location"]) and not HI_RE.search(d["location"]) for d in doctors)

    cattle = dairy_i18n_client.get("/api/dairy/cattle", params={"state": "Karnataka", "language": "en"}).json()
    assert all(c["animal_type"] in ("Cow", "Buffalo", "Heifer", "Calf") for c in cattle)
    assert all(not KN_RE.search(c["title"]) and not HI_RE.search(c["title"]) for c in cattle)


def test_dairy_endpoints_hindi_localization(dairy_i18n_client):
    """language=hi returns Devanagari script across core dairy endpoints."""
    adv = dairy_i18n_client.get(
        "/api/dairy/advisory",
        params={"state": "Karnataka", "location_name": "Bengaluru", "language": "hi-IN"},
    ).json()
    assert HI_RE.search(adv["title"])
    assert HI_RE.search(adv["subtitle"])
    assert "बेंगलुरु" in adv["subtitle"]

    rates = dairy_i18n_client.get(
        "/api/dairy/procurement-rates",
        params={"state": "Karnataka", "language": "hi"},
    ).json()
    assert all(r["milk_type"] in ("Cow", "Buffalo") for r in rates)
    assert all(HI_RE.search(r["slab_name"]) and HI_RE.search(r["notes"]) for r in rates)

    breeds = dairy_i18n_client.get("/api/dairy/breeds", params={"language": "hi"}).json()
    assert all(HI_RE.search(b["breed_localized"]) and HI_RE.search(b["description"]) for b in breeds)
    assert all(HI_RE.search(b["voice_query_text"]) for b in breeds)

    feeds = dairy_i18n_client.get("/api/dairy/feed-plans", params={"language": "hi"}).json()
    assert all(HI_RE.search(fp["plan_title_localized"]) and HI_RE.search(fp["schedule_tips"]) for fp in feeds)

    sires = dairy_i18n_client.get("/api/dairy/breeding-guide", params={"language": "hi"}).json()
    assert all(HI_RE.search(sg["purpose"]) and HI_RE.search(sg["expected_gain"]) for sg in sires)

    diseases = dairy_i18n_client.get("/api/dairy/disease-advisor", params={"language": "hi"}).json()
    assert all(
        HI_RE.search(d["immediate_first_aid"]) and HI_RE.search(d["recommended_query"])
        for d in diseases
    )

    doctors = dairy_i18n_client.get("/api/dairy/doctors", params={"language": "hi"}).json()
    assert all(d["doctor_type"] in ("Local Cow Doctor", "Veterinary Doctor") for d in doctors)
    assert all(HI_RE.search(doc["specialization"]) and HI_RE.search(doc["location"]) for doc in doctors)

    cattle = dairy_i18n_client.get("/api/dairy/cattle", params={"state": "Karnataka", "language": "hi"}).json()
    assert all(c["animal_type"] in ("Cow", "Buffalo", "Heifer", "Calf") for c in cattle)
    assert all(HI_RE.search(c["title"]) and HI_RE.search(c["location"]) for c in cattle)
