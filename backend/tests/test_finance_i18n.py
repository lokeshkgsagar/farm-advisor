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
from services.finance_i18n import (  # noqa: E402
    _short_lang,
    localize_ledger_description,
    localize_profit_benchmark,
    localize_soil_map,
    localize_soil_name,
)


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
        seed_data.seed_alternative_crop_benchmarks(db)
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


ALL_5_SOILS = [
    "Red Sandy Loam",
    "Black Cotton Soil",
    "Laterite Soil",
    "Clay Loam",
    "Alluvial Soil",
]

ALL_13_BENCHMARKS = [
    {
        "crop_name": "Ginger (Maran)",
        "crop_kannada": "ಶುಂಠಿ (ಮಾರಾನ್ ತಳಿ)",
        "water_demand": "Medium-High",
        "avg_yield_per_acre": "80 - 100 Quintals",
        "risk_factor": "Medium (Rhizome Rot)",
        "advantages": "Exceptional ROI in shaded/intercropped groves; high mandi export liquidity.",
        "match_level": "High Suitability",
        "suitable_soils": ["Red Sandy Loam", "Laterite Soil", "Clay Loam"],
    },
    {
        "crop_name": "Maize / Sweet Corn (Hybrid)",
        "crop_kannada": "ಮುಸುಕಿನ ಜೋಳ (ಹೈಬ್ರಿಡ್)",
        "water_demand": "Medium-Low",
        "avg_yield_per_acre": "32 - 38 Quintals",
        "risk_factor": "Low (Fall Armyworm manageable)",
        "advantages": "Very short turnaround (100 days), low water requirement, assured MSP procurement.",
        "match_level": "High Suitability",
        "suitable_soils": ["Red Sandy Loam", "Black Cotton Soil", "Alluvial Soil"],
    },
    {
        "crop_name": "Black Pepper (Panniyur-1)",
        "crop_kannada": "ಕಾಳುಮೆಣಸು (ಪನ್ನಿಯೂರು-1)",
        "water_demand": "Medium",
        "avg_yield_per_acre": "6 - 8 Quintals (Dry)",
        "risk_factor": "Medium (Quick Wilt)",
        "advantages": "Zero extra land footprint when trailed on Arecanut/Silver Oak trunks; premium global value.",
        "match_level": "High Suitability",
        "suitable_soils": ["Laterite Soil", "Red Sandy Loam"],
    },
    {
        "crop_name": "Pigeon Pea / Tur Dal (BRG-4)",
        "crop_kannada": "ತೊಗರಿ ಬೇಳೆ (ಬಿಆರ್‌ಜಿ-4)",
        "water_demand": "Low (Drought Tolerant)",
        "avg_yield_per_acre": "10 - 12 Quintals",
        "risk_factor": "Low",
        "advantages": "Fixes 40kg nitrogen/acre in soil naturally; thrives in semi-arid and low-rainfall spells.",
        "match_level": "High Suitability",
        "suitable_soils": ["Black Cotton Soil", "Red Sandy Loam", "Alluvial Soil"],
    },
    {
        "crop_name": "Paddy (Semi-Dwarf BPT-5204)",
        "crop_kannada": "ಭತ್ತ (ಬಿಪಿಟಿ ಸೋನಾ ಮಸೂರಿ)",
        "water_demand": "High (Flooded / AWD)",
        "avg_yield_per_acre": "24 - 28 Quintals",
        "risk_factor": "Low-Medium (Blast & Stem Borer)",
        "advantages": "Staple food security, reliable local APMC procurement and straw byproduct for cattle feed.",
        "match_level": "High Suitability",
        "suitable_soils": ["Clay Loam", "Alluvial Soil", "Red Sandy Loam"],
    },
    {
        "crop_name": "Areca Nut (Chali Variety)",
        "crop_kannada": "ಅಡಿಕೆ (ಚಾಲಿ ತಳಿ)",
        "water_demand": "High (Regular Irrigation)",
        "avg_yield_per_acre": "14 - 18 Quintals",
        "risk_factor": "Medium (Koleroga & Yellow Leaf Disease)",
        "advantages": "Perennial high-cash yield spanning 25+ productive years; strong cooperative auction support.",
        "match_level": "High Suitability",
        "suitable_soils": ["Laterite Soil", "Red Sandy Loam", "Clay Loam"],
    },
    {
        "crop_name": "Sugarcane (Co-86032 / Co-0238)",
        "crop_kannada": "ಕಬ್ಬು (Co-86032)",
        "water_demand": "High (Drip Recommended)",
        "avg_yield_per_acre": "45 - 55 Tonnes",
        "risk_factor": "Low-Medium (Red Rot & Shoot Borer)",
        "advantages": "Assured FRP/SAP mill payout per tonne plus ratoon crop savings and jaggery/bagasse value.",
        "match_level": "High Suitability",
        "suitable_soils": ["Black Cotton Soil", "Alluvial Soil", "Clay Loam", "Red Sandy Loam"],
    },
    {
        "crop_name": "Tomato (Arka Rakshak Hybrid)",
        "crop_kannada": "ಟೊಮ್ಯಾಟೋ (ಹೈಬ್ರಿಡ್)",
        "water_demand": "Medium (Drip + Mulch)",
        "avg_yield_per_acre": "180 - 220 Quintals",
        "risk_factor": "Medium-High (Late Blight & Price Volatility)",
        "advantages": "Rapid 115-day cashflow; triple-disease resistant hybrids cut spray costs by 35%.",
        "match_level": "High Suitability",
        "suitable_soils": ["Red Sandy Loam", "Alluvial Soil", "Clay Loam"],
    },
    {
        "crop_name": "Onion (Bhima Shakti / Red)",
        "crop_kannada": "ಈರುಳ್ಳಿ (ಕೆಂಪು)",
        "water_demand": "Medium",
        "avg_yield_per_acre": "90 - 110 Quintals",
        "risk_factor": "Medium (Purple Blotch & Storage Rot)",
        "advantages": "Strong Aug–Oct arbitrage when cured Rabi bulbs are held in ventilated chawls.",
        "match_level": "High Suitability",
        "suitable_soils": ["Red Sandy Loam", "Black Cotton Soil", "Alluvial Soil"],
    },
    {
        "crop_name": "Banana (Yelakki / Grand Naine)",
        "crop_kannada": "ಬಾಳೆ (ಏಲಕ್ಕಿ / ಜಿ-9)",
        "water_demand": "High (Drip Fertigation)",
        "avg_yield_per_acre": "260 - 300 Quintals",
        "risk_factor": "Medium (Sigatoka & Panama Wilt)",
        "advantages": "Year-round festival demand; tissue-culture plants synchronize bunch harvest & ratoon crop.",
        "match_level": "High Suitability",
        "suitable_soils": ["Alluvial Soil", "Clay Loam", "Red Sandy Loam"],
    },
    {
        "crop_name": "Mango (Alphonso / Totapuri)",
        "crop_kannada": "ಮಾವು (ಆಲ್ಫೋನ್ಸೊ / ತೋತಾಪುರಿ)",
        "water_demand": "Low-Medium",
        "avg_yield_per_acre": "40 - 55 Quintals",
        "risk_factor": "Medium (Anthracnose & Hopper)",
        "advantages": "Drought-hardy perennial orchard with high export & aseptic pulp processing demand.",
        "match_level": "Moderate Suitability",
        "suitable_soils": ["Red Sandy Loam", "Laterite Soil", "Alluvial Soil"],
    },
    {
        "crop_name": "Groundnut (TMV-2 / G-20)",
        "crop_kannada": "ಶೇಂಗಾ / ನೆಲಗಡಲೆ",
        "water_demand": "Low-Medium",
        "avg_yield_per_acre": "10 - 13 Quintals",
        "risk_factor": "Low-Medium (Tikka Leaf Spot)",
        "advantages": "Short 110-day oilseed enriching soil nitrogen; high cold-pressed oil & cattle-cake demand.",
        "match_level": "High Suitability",
        "suitable_soils": ["Red Sandy Loam", "Alluvial Soil"],
    },
    {
        "crop_name": "Cotton (Bt Kapas High-Density)",
        "crop_kannada": "ಹತ್ತಿ (ಬಿಟಿ ಕಪಾಸ್)",
        "water_demand": "Medium-Low",
        "avg_yield_per_acre": "11 - 14 Quintals",
        "risk_factor": "Medium (Pink Bollworm & Whitefly)",
        "advantages": "Thrives in deep Black Cotton Soil with MSP support and high-protein cottonseed cake.",
        "match_level": "Moderate Suitability",
        "suitable_soils": ["Black Cotton Soil", "Clay Loam", "Red Sandy Loam"],
    },
]


def test_soils_and_all_13_benchmarks_kn_hi():
    # All 5 soils
    soil_map_kn = localize_soil_map(ALL_5_SOILS, "kn")
    soil_map_hi = localize_soil_map(ALL_5_SOILS, "hi")
    assert set(soil_map_kn.keys()) == set(ALL_5_SOILS)
    assert set(soil_map_hi.keys()) == set(ALL_5_SOILS)
    for soil in ALL_5_SOILS:
        kn_soil = localize_soil_name(soil, "kn")
        hi_soil = localize_soil_name(soil, "hi")
        assert kn_soil and KN_RE.search(kn_soil)
        assert hi_soil and HI_RE.search(hi_soil)
        assert soil_map_kn[soil] == kn_soil
        assert soil_map_hi[soil] == hi_soil

    # All 13 benchmark crop names, 10 water-demand strings, 13 risk factors, 13 advantages, yield regexes, match levels
    distinct_water = {b["water_demand"] for b in ALL_13_BENCHMARKS}
    assert len(distinct_water) == 10

    for item in ALL_13_BENCHMARKS:
        for lang, regex in (("kn", KN_RE), ("hi", HI_RE)):
            loc = localize_profit_benchmark(item, lang)
            # Canonical English fields preserved unchanged
            for field in (
                "crop_name",
                "crop_kannada",
                "suitable_soils",
                "water_demand",
                "avg_yield_per_acre",
                "risk_factor",
                "advantages",
                "match_level",
            ):
                assert loc[field] == item[field]

            assert loc["localized_crop_name"] and regex.search(loc["localized_crop_name"])
            assert loc["localized_water_demand"] and regex.search(loc["localized_water_demand"])
            assert loc["localized_avg_yield"] and regex.search(loc["localized_avg_yield"])
            assert loc["localized_risk_factor"] and regex.search(loc["localized_risk_factor"])
            assert loc["localized_advantages"] and regex.search(loc["localized_advantages"])
            assert loc["localized_match_level"] and regex.search(loc["localized_match_level"])

        # Fallback crop_name when crop_kannada is absent
        no_kn_item = {**item, "crop_kannada": None}
        loc_fallback_kn = localize_profit_benchmark(no_kn_item, "kn")
        assert loc_fallback_kn["localized_crop_name"] and KN_RE.search(loc_fallback_kn["localized_crop_name"])

    # Verify exact yield regex translations across all 3 unit patterns
    dry_item = ALL_13_BENCHMARKS[2]  # "6 - 8 Quintals (Dry)"
    assert localize_profit_benchmark(dry_item, "kn")["localized_avg_yield"] == "6 - 8 ಕ್ವಿಂಟಲ್ (ಒಣ)"
    assert localize_profit_benchmark(dry_item, "hi")["localized_avg_yield"] == "6 - 8 क्विंटल (सूखा)"

    quintal_item = ALL_13_BENCHMARKS[0]  # "80 - 100 Quintals"
    assert localize_profit_benchmark(quintal_item, "kn")["localized_avg_yield"] == "80 - 100 ಕ್ವಿಂಟಲ್"
    assert localize_profit_benchmark(quintal_item, "hi")["localized_avg_yield"] == "80 - 100 क्विंटल"

    tonne_item = ALL_13_BENCHMARKS[6]  # "45 - 55 Tonnes"
    assert localize_profit_benchmark(tonne_item, "kn")["localized_avg_yield"] == "45 - 55 ಟನ್"
    assert localize_profit_benchmark(tonne_item, "hi")["localized_avg_yield"] == "45 - 55 टन"


def test_profit_comparison_english_returns_none_and_empty_map():
    assert localize_soil_name("Red Sandy Loam", "en") is None
    assert localize_soil_name("Red Sandy Loam", "fr-FR") is None
    assert localize_soil_map(ALL_5_SOILS, "en") == {}
    assert localize_soil_map(ALL_5_SOILS, "fr-FR") == {}

    sample = ALL_13_BENCHMARKS[0]
    loc_en = localize_profit_benchmark(sample, "en")
    for field in (
        "crop_name",
        "crop_kannada",
        "suitable_soils",
        "water_demand",
        "avg_yield_per_acre",
        "risk_factor",
        "advantages",
        "match_level",
    ):
        assert loc_en[field] == sample[field]

    for loc_field in (
        "localized_crop_name",
        "localized_water_demand",
        "localized_avg_yield",
        "localized_risk_factor",
        "localized_advantages",
        "localized_match_level",
    ):
        assert loc_en[loc_field] is None


def test_profit_comparison_api_kn_hi_en(finance_i18n_env):
    client, farmer_headers = finance_i18n_env

    # Kannada GET
    res_kn = client.get(
        "/api/finance/profit-comparison",
        params={"soil_type": "Red Sandy Loam", "temp_c": 27, "language": "kn"},
        headers=farmer_headers,
    )
    assert res_kn.status_code == 200
    data_kn = res_kn.json()
    assert data_kn["language"] == "kn"
    assert data_kn["selected_soil"] == "Red Sandy Loam"
    assert KN_RE.search(data_kn["localized_selected_soil"])
    assert set(data_kn["available_soils_localized"].keys()) == set(ALL_5_SOILS)
    for soil_val in data_kn["available_soils_localized"].values():
        assert KN_RE.search(soil_val)

    assert len(data_kn["all_benchmarks"]) == 13
    assert len(data_kn["recommended_alternatives"]) == 6
    for bm in data_kn["all_benchmarks"]:
        assert bm["crop_name"]
        assert bm["water_demand"]
        assert bm["avg_yield_per_acre"]
        assert bm["risk_factor"]
        assert bm["advantages"]
        assert bm["match_level"]
        assert KN_RE.search(bm["localized_crop_name"])
        assert KN_RE.search(bm["localized_water_demand"])
        assert KN_RE.search(bm["localized_avg_yield"])
        assert KN_RE.search(bm["localized_risk_factor"])
        assert KN_RE.search(bm["localized_advantages"])
        assert KN_RE.search(bm["localized_match_level"])

    # Hindi POST
    res_hi = client.post(
        "/api/finance/profit-comparison",
        json={"soil_type": "Black Cotton Soil", "temp_c": 28, "language": "hi-IN"},
        headers=farmer_headers,
    )
    assert res_hi.status_code == 200
    data_hi = res_hi.json()
    assert data_hi["language"] == "hi-IN"
    assert HI_RE.search(data_hi["localized_selected_soil"])
    assert set(data_hi["available_soils_localized"].keys()) == set(ALL_5_SOILS)
    for bm in data_hi["recommended_alternatives"]:
        assert HI_RE.search(bm["localized_crop_name"])
        assert HI_RE.search(bm["localized_water_demand"])
        assert HI_RE.search(bm["localized_avg_yield"])
        assert HI_RE.search(bm["localized_risk_factor"])
        assert HI_RE.search(bm["localized_advantages"])
        assert HI_RE.search(bm["localized_match_level"])

    # English GET
    res_en = client.get(
        "/api/finance/profit-comparison",
        params={"soil_type": "Red Sandy Loam", "temp_c": 27, "language": "en"},
        headers=farmer_headers,
    )
    assert res_en.status_code == 200
    data_en = res_en.json()
    assert data_en["localized_selected_soil"] is None
    assert data_en["available_soils_localized"] == {}
    for bm in data_en["all_benchmarks"]:
        assert bm["localized_crop_name"] is None
        assert bm["localized_water_demand"] is None
        assert bm["localized_avg_yield"] is None
        assert bm["localized_risk_factor"] is None
        assert bm["localized_advantages"] is None
        assert bm["localized_match_level"] is None


def test_credit_advisory_api_kn_hi_en(finance_i18n_env):
    client, _ = finance_i18n_env
    expected_ids = {"kcc", "insurance", "warehouse", "modernization", "allied", "solar"}

    # Kannada GET
    res_kn = client.get("/api/finance/advisory", params={"language": "kn"})
    assert res_kn.status_code == 200
    data_kn = res_kn.json()
    assert data_kn["title"] == "Agricultural Credit, Schemes & Farm Financing Hub"
    assert data_kn["title_kannada"]
    assert data_kn["localized_title"] == data_kn["title_kannada"]
    assert KN_RE.search(data_kn["localized_title"])

    pillars_kn = data_kn["credit_pillars"]
    assert {p["id"] for p in pillars_kn} == expected_ids
    for p in pillars_kn:
        assert p["title"]
        assert p["badge"]
        assert p["description"]
        assert len(p["key_highlights"]) == 5
        assert len(p["required_documents"]) >= 4
        assert p["localized_title"] == p["title_kannada"]
        assert KN_RE.search(p["localized_title"])
        assert p["localized_short_title"] and KN_RE.search(p["localized_short_title"])
        assert p["localized_badge"] and KN_RE.search(p["localized_badge"])
        assert p["localized_description"] and KN_RE.search(p["localized_description"])
        assert len(p["localized_key_highlights"]) == len(p["key_highlights"])
        for h in p["localized_key_highlights"]:
            assert KN_RE.search(h)
        assert len(p["localized_required_documents"]) == len(p["required_documents"])
        for d in p["localized_required_documents"]:
            assert KN_RE.search(d)

    # Hindi POST
    res_hi = client.post("/api/finance/advisory", json={"language": "hi-IN"})
    assert res_hi.status_code == 200
    data_hi = res_hi.json()
    assert data_hi["title"] == "Agricultural Credit, Schemes & Farm Financing Hub"
    assert HI_RE.search(data_hi["localized_title"])
    pillars_hi = data_hi["credit_pillars"]
    assert {p["id"] for p in pillars_hi} == expected_ids
    for p in pillars_hi:
        assert HI_RE.search(p["localized_title"])
        assert HI_RE.search(p["localized_short_title"])
        assert HI_RE.search(p["localized_badge"])
        assert HI_RE.search(p["localized_description"])
        assert len(p["localized_key_highlights"]) == len(p["key_highlights"])
        for h in p["localized_key_highlights"]:
            assert HI_RE.search(h)
        assert len(p["localized_required_documents"]) == len(p["required_documents"])
        for d in p["localized_required_documents"]:
            assert HI_RE.search(d)

    # English GET
    res_en = client.get("/api/finance/advisory", params={"language": "en"})
    assert res_en.status_code == 200
    data_en = res_en.json()
    assert data_en["title"] == "Agricultural Credit, Schemes & Farm Financing Hub"
    assert data_en["localized_title"] is None
    for p in data_en["credit_pillars"]:
        assert p["title"]
        assert p["localized_title"] is None
        assert p["localized_short_title"] is None
        assert p["localized_badge"] is None
        assert p["localized_description"] is None
        assert p["localized_key_highlights"] is None
        assert p["localized_required_documents"] is None


def test_kcc_calculate_api_localization_kn_hi_en(finance_i18n_env):
    client, farmer_headers = finance_i18n_env

    # Test all 3 collateral tiers and tenant/owner pathways in kn & hi
    scenarios = [
        {"crop": "Paddy", "acres": 2.0, "ownership_type": "owner"},        # <= 2L
        {"crop": "Areca", "acres": 2.2, "ownership_type": "tenant"},       # 2L..3L
        {"crop": "Ginger", "acres": 4.0, "ownership_type": "owner"},       # > 3L
    ]

    for lang, regex in (("kn", KN_RE), ("hi", HI_RE)):
        for sc in scenarios:
            res = client.post(
                "/api/finance/kcc/calculate",
                json={**sc, "language": lang},
                headers=farmer_headers,
            )
            assert res.status_code == 200
            data = res.json()
            assert data["crop"] == sc["crop"]
            assert isinstance(data["sanctioned_limit"], int) and data["sanctioned_limit"] > 0
            assert data["framework"] == "RBI KCC Directions, 2026 (effective Jan 1, 2027)"
            assert data["documentation_pathway"]
            assert data["collateral_note"]
            assert data["subvention_note"]

            assert data["localized_framework"] and regex.search(data["localized_framework"])
            assert data["localized_documentation_pathway"] and regex.search(data["localized_documentation_pathway"])
            assert data["localized_collateral_note"] and regex.search(data["localized_collateral_note"])
            assert data["localized_subvention_note"] and regex.search(data["localized_subvention_note"])
            assert len(data["localized_maintenance_and_tech_covers"]) == 5
            for item in data["localized_maintenance_and_tech_covers"]:
                assert regex.search(item)

    # English leaves localized_* None while preserving canonical fields
    res_en = client.post(
        "/api/finance/kcc/calculate",
        json={"crop": "Paddy", "acres": 2.0, "language": "en"},
        headers=farmer_headers,
    )
    assert res_en.status_code == 200
    data_en = res_en.json()
    assert data_en["framework"] == "RBI KCC Directions, 2026 (effective Jan 1, 2027)"
    assert data_en["documentation_pathway"]
    assert data_en["collateral_note"]
    assert data_en["subvention_note"]
    assert data_en["localized_framework"] is None
    assert data_en["localized_documentation_pathway"] is None
    assert data_en["localized_collateral_note"] is None
    assert data_en["localized_subvention_note"] is None
    assert data_en["localized_maintenance_and_tech_covers"] is None
