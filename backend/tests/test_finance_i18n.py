"""
Unit and API tests for Kannada (kn) and Hindi (hi) localization of
GET /api/finance/ledger entries and pending_reviews.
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
from services.finance_i18n import _short_lang, localize_ledger_description  # noqa: E402


KN_RE = re.compile(r"[\u0C80-\u0CFF]")
HI_RE = re.compile(r"[\u0900-\u097F]")

ALL_45_SEEDED_DESCRIPTIONS = [
    "Borax and Zinc sulphate soil booster around palm root-zone",
    "Children school fees and medical checkup",
    "Clearing inter-row rainwater drainage trenches",
    "Compost farmyard manure (4 tractor loads) for areca palms",
    "Copper sulphate + lime Bordeaux mixture for Koleroga prevention",
    "Custom combine harvester machine rental (2 acres)",
    "DAP (2 bags), Urea (3 bags) and Zinc Sulphate",
    "Dairy milk payout",
    "Dairy milk proceeds",
    "Dairy society milk collection",
    "Dairy society milk payout",
    "Dairy society milk payout & poultry egg sales",
    "Dairy society milk proceeds",
    "Deep tractor ploughing and raised bed forming (1 Acre)",
    "Deepavali festival celebrations & family shopping",
    "Diesel generator pumping during canal maintenance",
    "Disease-free Maran/Rio-de-Janeiro ginger seed rhizomes (7 quintals)",
    "Drip emitter cleaning and 5HP pump starter repair",
    "Family household provisions",
    "Green leaf mulching (first split) and manual weeding",
    "Gunny bags, tractor trolley haulage to Shimoga APMC",
    "High-yield Jaya & BPT-5204 certified paddy seeds",
    "Household expenses & festival preparation",
    "Kharif paddy seed treatment & seedling nursery prep",
    "Manual de-husking labor, drying yard mats, sulfur chamber",
    "Manual rhizome digging and sorting labor (10 laborers)",
    "Manual weeding and bund dressing (6 laborers x 2 days)",
    "Micro-sprinkler valve overhaul & filter flushing",
    "Monthly dairy milk collection proceeds",
    "Monthly family groceries",
    "Monthly family groceries and clothing",
    "Monthly grocery, milk, provisions & utility bill",
    "Monthly household grocery and provisions",
    "Monthly living expenses",
    "Monthly living expenses and festival celebrations",
    "Pseudomonas fluorescens & neem cake application",
    "Sale of 18 quintals White Chali Arecanut @ ₹45,200/quintal",
    "Sale of 48 quintals Grade-A Paddy @ ₹2,350/quintal",
    "Sale of 85 quintals Fresh Green Ginger @ ₹5,100/quintal",
    "School reopening books & uniform expenses",
    "Second harvest climbing, sorting and bagging",
    "Second mulching and earthing up around ginger rhizomes",
    "Second round Bordeaux spraying on arecanut bunches",
    "Seed rhizome treating and planting labour (12 work-days)",
    "Skilled tree climbers for first harvest round (Chali & tender)",
]


@pytest.fixture()
def finance_i18n_env(monkeypatch):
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
        farmer = db.query(models.User).filter(models.User.role == "farmer").first()
        farmer_headers = {"Authorization": f"Bearer {auth.create_access_token(farmer)}"}

        db.add_all([
            models.FarmLedgerEntry(
                user_id=farmer.id,
                entry_date="2026-11-10",
                crop_tag="Paddy",
                entry_type="expense",
                category="harvest",
                sub_category="Combine Harvester",
                description="Custom combine harvester machine rental (2 acres)",
                amount=4800.0,
            ),
            models.FarmLedgerEntry(
                user_id=farmer.id,
                entry_date="2026-12-31",
                crop_tag="Dairy",
                entry_type="revenue",
                category="Dairy",
                sub_category="Milk Auto-Sync",
                description="Milk Collection Center Month-End Settlement (Dec 2026 - 30.4 L)",
                amount=1216.0,
            ),
            models.FarmLedgerEntry(
                user_id=farmer.id,
                entry_date="2026-12-15",
                crop_tag="General/Household",
                entry_type="expense",
                category="household",
                sub_category="Groceries",
                description="Custom local shop cash purchase",
                amount=350.0,
            ),
        ])
        db.commit()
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
            yield client, farmer_headers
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


def test_all_seeded_and_dynamic_descriptions_kn_hi():
    assert len(ALL_45_SEEDED_DESCRIPTIONS) == 45
    dynamic_desc = "Milk Collection Center Month-End Settlement (Dec 2026 - 30.4 L)"

    for desc in ALL_45_SEEDED_DESCRIPTIONS + [dynamic_desc]:
        kn_val = localize_ledger_description(desc, "kn")
        hi_val = localize_ledger_description(desc, "hi")
        assert kn_val is not None and KN_RE.search(kn_val), f"Missing kn translation for: {desc}"
        assert hi_val is not None and HI_RE.search(hi_val), f"Missing hi translation for: {desc}"

    assert (
        localize_ledger_description(dynamic_desc, "kn-IN")
        == "ಹಾಲು ಸಂಗ್ರಹಣಾ ಕೇಂದ್ರದ ತಿಂಗಳ ಕೊನೆಯ ಇತ್ಯರ್ಥ (ಡಿಸೆಂ 2026 - 30.4 ಲೀ)"
    )
    assert (
        localize_ledger_description(dynamic_desc, "hi-IN")
        == "दूध संग्रहण केंद्र माह-अंत निपटान (दिसं 2026 - 30.4 ली)"
    )


def test_english_unmapped_and_custom_descriptions_return_none():
    sample = "Custom combine harvester machine rental (2 acres)"
    assert localize_ledger_description(sample, "en") is None
    assert localize_ledger_description(sample, "en-IN") is None
    assert localize_ledger_description(sample, "fr-FR") is None
    assert localize_ledger_description("Custom local shop cash purchase", "kn") is None
    assert localize_ledger_description("Custom local shop cash purchase", "hi") is None


def test_get_ledger_api_localization_and_canonical_preservation(finance_i18n_env):
    client, farmer_headers = finance_i18n_env

    # Kannada
    res_kn = client.get("/api/finance/ledger", params={"language": "kn"}, headers=farmer_headers)
    assert res_kn.status_code == 200
    data_kn = res_kn.json()

    entries_by_desc = {e["description"]: e for e in data_kn["entries"]}
    harvester = entries_by_desc["Custom combine harvester machine rental (2 acres)"]
    assert harvester["crop_tag"] == "Paddy"
    assert harvester["category"] == "harvest"
    assert harvester["sub_category"] == "Combine Harvester"
    assert KN_RE.search(harvester["localized_description"])

    milk = entries_by_desc["Milk Collection Center Month-End Settlement (Dec 2026 - 30.4 L)"]
    assert milk["crop_tag"] == "Dairy"
    assert milk["category"] == "Dairy"
    assert milk["localized_description"] == "ಹಾಲು ಸಂಗ್ರಹಣಾ ಕೇಂದ್ರದ ತಿಂಗಳ ಕೊನೆಯ ಇತ್ಯರ್ಥ (ಡಿಸೆಂ 2026 - 30.4 ಲೀ)"

    custom = entries_by_desc["Custom local shop cash purchase"]
    assert custom["localized_description"] is None

    assert len(data_kn["pending_reviews"]) == 1
    pr_kn = data_kn["pending_reviews"][0]
    assert pr_kn["description"] == "Custom combine harvester machine rental (2 acres)"
    assert pr_kn["crop_tag"] == "Paddy"
    assert pr_kn["category"] == "harvest"
    assert KN_RE.search(pr_kn["localized_description"])

    # Hindi
    res_hi = client.get("/api/finance/ledger", params={"language": "hi-IN"}, headers=farmer_headers)
    assert res_hi.status_code == 200
    data_hi = res_hi.json()
    entries_hi = {e["description"]: e for e in data_hi["entries"]}
    assert HI_RE.search(entries_hi["Custom combine harvester machine rental (2 acres)"]["localized_description"])
    assert (
        entries_hi["Milk Collection Center Month-End Settlement (Dec 2026 - 30.4 L)"]["localized_description"]
        == "दूध संग्रहण केंद्र माह-अंत निपटान (दिसं 2026 - 30.4 ली)"
    )
    assert HI_RE.search(data_hi["pending_reviews"][0]["localized_description"])

    # English keeps description intact and returns None for localized_description
    res_en = client.get("/api/finance/ledger", params={"language": "en"}, headers=farmer_headers)
    assert res_en.status_code == 200
    data_en = res_en.json()
    for e in data_en["entries"]:
        assert e["description"]
        assert e["localized_description"] is None
    for pr in data_en["pending_reviews"]:
        assert pr["description"]
        assert pr["localized_description"] is None
