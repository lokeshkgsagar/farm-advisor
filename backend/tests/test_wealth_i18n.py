"""
Unit and API tests for Kannada (kn) and Hindi (hi) localization of the
Money Management & Wealth endpoints:
- POST /api/finance/wealth/allocate
- POST /api/finance/wealth/invest-plan
- POST /api/finance/wealth/pan-loans
"""
import asyncio
import json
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
from routers.finance_wealth import (  # noqa: E402
    AGRI_BUSINESS_CATALOG,
    COMMITMENT_GUIDANCE_MAP,
    REFINANCING_ALTERNATIVES,
    RISK_ALLOCATIONS,
)
from services.wealth_i18n import (  # noqa: E402
    _short_lang,
    localize_allocate_response,
    localize_invest_plan_response,
    localize_pan_loans_response,
)


KN_RE = re.compile(r"[\u0C80-\u0CFF]")
HI_RE = re.compile(r"[\u0900-\u097F]")

ALL_5_SURPLUS_TIERS = [
    "Reserve Protection Mode (No Surplus Yet)",
    "Micro-Enterprise Tier (Up to ₹75,000)",
    "Value-Addition Tier (₹75,001 – ₹2,50,000)",
    "Mechanization & Infra Tier (₹2,50,001 – ₹5,00,000)",
    "Commercial Agribusiness & Storage Tier (Above ₹5,00,000)",
]


@pytest.fixture()
def wealth_i18n_env(monkeypatch):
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
    assert _short_lang("en") == "en"
    assert _short_lang(None) == "en"
    assert _short_lang("") == "en"


def test_allocate_all_5_tiers_and_all_9_ventures_kn_hi_and_en():
    assert len(AGRI_BUSINESS_CATALOG) == 9

    for tier in ALL_5_SURPLUS_TIERS:
        payload = {
            "surplus_tier": tier,
            "matched_business_ideas": list(AGRI_BUSINESS_CATALOG),
            "stretch_business_ideas": [{"id": "vermicompost_inputs", **AGRI_BUSINESS_CATALOG[0], "risk_level": "High"}],
        }

        for lang, script_re in (("kn", KN_RE), ("kn-IN", KN_RE), ("hi", HI_RE), ("hi-IN", HI_RE)):
            res = localize_allocate_response(payload, language=lang)
            assert res["language"] == lang
            assert res["surplus_tier"] == tier
            assert res["localized_surplus_tier"] and script_re.search(res["localized_surplus_tier"])

            assert len(res["matched_business_ideas"]) == 9
            for idea in res["matched_business_ideas"]:
                for canon_key in ("id", "name", "category", "tier", "payback_period", "risk_level", "subsidy_support", "description"):
                    assert idea[canon_key]
                for loc_key in (
                    "localized_name",
                    "localized_category",
                    "localized_tier",
                    "localized_payback_period",
                    "localized_risk_level",
                    "localized_subsidy_support",
                    "localized_description",
                ):
                    val = idea[loc_key]
                    assert val and script_re.search(val), f"Missing {lang} {loc_key} for {idea['id']}"

            stretch = res["stretch_business_ideas"][0]
            assert stretch["risk_level"] == "High"
            assert script_re.search(stretch["localized_risk_level"])

        # English & unmapped leave localized_* as None and canonical intact
        for en_lang in ("en", "en-IN", "fr-FR"):
            res_en = localize_allocate_response(payload, language=en_lang)
            assert res_en["language"] == en_lang
            assert res_en["surplus_tier"] == tier
            assert res_en["localized_surplus_tier"] is None
            for idea in res_en["matched_business_ideas"]:
                assert idea["localized_name"] is None
                assert idea["localized_category"] is None
                assert idea["localized_tier"] is None
                assert idea["localized_payback_period"] is None
                assert idea["localized_risk_level"] is None
                assert idea["localized_subsidy_support"] is None
                assert idea["localized_description"] is None


def test_invest_plan_all_profiles_buckets_and_commitments_kn_hi_and_en():
    sample_allocations = [
        {
            "key": "insurance",
            "category": "Insurance (PMJJBY, PMSBY, Term & Health)",
            "expected_return_note": "Risk Protection (Zero Asset Loss Shield)",
            "instruments": [
                "PMJJBY (₹436/year for ₹2 Lakh Life Cover)",
                "PMSBY (₹20/year for ₹2 Lakh Accidental Cover)",
                "Family Floater Health Cover / Ayushman Bharat / Yashaswini + Pure Term Life",
            ],
            "rationale": "Protects farm capital and family reserves from sudden medical bills or income loss before chasing returns.",
        },
        {
            "key": "fd",
            "category": "Bank/Post Office FD",
            "expected_return_note": "6.7% – 7.5% p.a. (Guaranteed)",
            "instruments": [
                "Post Office Time Deposit (1–5 yr) & Recurring Deposit",
                "Sweep-in Bank Fixed Deposit for instant harvest/emergency liquidity",
                "Senior Citizen Savings Scheme (if parents are 60+)",
            ],
            "rationale": "Keeps near-term farming, medical, and machinery funds liquid with guaranteed capital safety.",
        },
        {
            "key": "ppf_kvp_sgb",
            "category": "PPF / NSC / SSY & Gold ETFs",
            "expected_return_note": "7.1% – 10.5% p.a. (Sovereign Fixed + Gold ETFs)",
            "instruments": [
                "Public Provident Fund (PPF — 7.1% EEE tax-free sovereign-backed compounding)",
                "National Savings Certificate (NSC) & Sukanya Samriddhi Yojana (SSY) for sovereign-backed fixed returns",
                "Gold ETFs / Gold Mutual Fund SIPs (liquid gold exposure with zero making charges)",
                "Kisan Vikas Patra (KVP — sovereign-backed fixed corpus growth)",
            ],
            "rationale": "Combines sovereign-backed fixed returns (PPF/NSC/SSY) with liquid Gold ETFs / Gold Mutual Fund SIPs for marriage gold planning, children's education, and retirement.",
        },
        {
            "key": "mutual_funds",
            "category": "Mutual Funds (SIP/Index/Hybrid)",
            "expected_return_note": "10.0% – 13.5% p.a. (Market-Linked Long-Term)",
            "instruments": [
                "Nifty 50 Index Fund SIP (low-cost broad equity growth)",
                "Balanced Advantage / Conservative Hybrid Fund (auto-rebalanced)",
                "Flexi-Cap Equity SIP for 7+ year wealth goals",
            ],
            "rationale": "Beats inflation over 5–15 year horizons through disciplined monthly SIP rupee-cost averaging.",
        },
    ]
    sample_commitments = [
        {"commitment": k, **v} for k, v in COMMITMENT_GUIDANCE_MAP.items()
    ] + [
        {
            "commitment": "drip_borewell_upgrade",
            "label": "Drip Borewell Upgrade",
            "horizon": "3 - 7 years",
            "recommended_instruments": [
                "Post Office RD / Bank FD for near-term certainty",
                "Balanced Advantage Mutual Fund SIP for inflation protection",
            ],
            "reason": "Earmark a dedicated recurring transfer for 'drip_borewell_upgrade' so farm operating cashflow stays separated from personal milestone savings.",
        }
    ]

    for risk_key, risk_cfg in RISK_ALLOCATIONS.items():
        payload = {
            "risk_profile": risk_key,
            "risk_label": risk_cfg["label"],
            "risk_summary": risk_cfg["summary"],
            "allocations": sample_allocations,
            "commitment_guidance": sample_commitments,
        }

        for lang, script_re in (("kn", KN_RE), ("hi", HI_RE)):
            res = localize_invest_plan_response(payload, language=lang)
            assert res["language"] == lang
            assert res["risk_label"] == risk_cfg["label"]
            assert res["risk_summary"] == risk_cfg["summary"]
            assert script_re.search(res["localized_risk_label"])
            assert script_re.search(res["localized_risk_summary"])

            serialized = json.dumps(res, ensure_ascii=False)
            assert "Sovereign Gold Bond" not in serialized
            assert "SGB" not in serialized

            assert len(res["allocations"]) == 4
            for bucket in res["allocations"]:
                assert script_re.search(bucket["localized_category"])
                assert script_re.search(bucket["localized_expected_return_note"])
                assert script_re.search(bucket["localized_rationale"])
                assert len(bucket["localized_instruments"]) == len(bucket["instruments"])
                for inst in bucket["localized_instruments"]:
                    assert script_re.search(inst)

            assert len(res["commitment_guidance"]) == 6
            for comm in res["commitment_guidance"]:
                assert script_re.search(comm["localized_label"])
                assert script_re.search(comm["localized_horizon"])
                assert script_re.search(comm["localized_reason"])
                assert len(comm["localized_recommended_instruments"]) == len(comm["recommended_instruments"])
                for inst in comm["localized_recommended_instruments"]:
                    assert script_re.search(inst)

        res_en = localize_invest_plan_response(payload, language="en")
        assert res_en["localized_risk_label"] is None
        assert res_en["localized_risk_summary"] is None
        for bucket in res_en["allocations"]:
            assert bucket["localized_category"] is None
            assert bucket["localized_instruments"] is None
        for comm in res_en["commitment_guidance"]:
            assert comm["localized_label"] is None
            assert comm["localized_recommended_instruments"] is None


def test_pan_loans_debt_avalanche_all_summary_forms_and_refinancing_kn_hi_en():
    active_plan_close = {
        "strategy": "Debt Avalanche (Highest Interest Rate First)",
        "payoff_steps": [
            {"action": "Full Closure", "lender_name": "Local Input Dealer / Informal Sahukar Credit"},
            {"action": "Partial Principal Prepayment", "lender_name": "Shriram Agri Finance (Tractor & Implements)"},
        ],
        "refinancing_alternatives": list(REFINANCING_ALTERNATIVES),
        "summary_note": (
            "Close 'Local Input Dealer / Informal Sahukar Credit' (24.0% p.a.) first using your surplus. "
            "Allocating ₹68,000 saves ₹16,320/year in interest."
        ),
    }
    active_plan_target = {
        "strategy": "Debt Avalanche (Highest Interest Rate First)",
        "payoff_steps": [],
        "refinancing_alternatives": list(REFINANCING_ALTERNATIVES),
        "summary_note": (
            "Target 'Local Input Dealer / Informal Sahukar Credit' (24.0% p.a.) first as surplus builds up, "
            "or refinance high-cost debt (>9.5%) into KCC (4%) / Agri Gold Loan (~9%) to save up to ₹24,475/year."
        ),
    }
    debt_free_plan = {
        "strategy": "Debt-Free / Zero Active Liabilities",
        "payoff_steps": [],
        "refinancing_alternatives": list(REFINANCING_ALTERNATIVES),
        "summary_note": "No active loans found. Allocate investable surplus toward emergency reserves and wealth-compounding investments.",
    }

    for plan_key in ("action_plan", "debt_avalanche_plan"):
        for plan, expected_tokens in (
            (active_plan_close, ("Local Input Dealer / Informal Sahukar Credit", "24.0%", "₹68,000", "₹16,320")),
            (active_plan_target, ("Local Input Dealer / Informal Sahukar Credit", "24.0%", "₹24,475")),
            (debt_free_plan, ()),
        ):
            payload = {plan_key: plan}
            for lang, script_re in (("kn", KN_RE), ("hi", HI_RE)):
                res = localize_pan_loans_response(payload, language=lang)
                loc_plan = res[plan_key]
                assert loc_plan["strategy"] == plan["strategy"]
                assert loc_plan["summary_note"] == plan["summary_note"]
                assert script_re.search(loc_plan["localized_strategy"])
                assert script_re.search(loc_plan["localized_summary_note"])
                for token in expected_tokens:
                    assert token in loc_plan["localized_summary_note"]

                for step in loc_plan["payoff_steps"]:
                    assert script_re.search(step["localized_action"])

                assert len(loc_plan["refinancing_alternatives"]) == 3
                for alt in loc_plan["refinancing_alternatives"]:
                    assert script_re.search(alt["localized_option"])
                    assert script_re.search(alt["localized_typical_range"])
                    assert script_re.search(alt["localized_best_for"])

            res_en = localize_pan_loans_response(payload, language="en")
            loc_en = res_en[plan_key]
            assert loc_en["localized_strategy"] is None
            assert loc_en["localized_summary_note"] is None
            for step in loc_en["payoff_steps"]:
                assert step["localized_action"] is None
            for alt in loc_en["refinancing_alternatives"]:
                assert alt["localized_option"] is None
                assert alt["localized_typical_range"] is None
                assert alt["localized_best_for"] is None


def test_wealth_endpoints_api_kn_hi_and_en(wealth_i18n_env):
    client, farmer_headers = wealth_i18n_env

    # 1. POST /api/finance/wealth/allocate
    alloc_kn = client.post(
        "/api/finance/wealth/allocate",
        json={"net_profit": 400000.0, "household_reserve": 100000.0, "language": "kn"},
        headers=farmer_headers,
    )
    assert alloc_kn.status_code == 200
    d_alloc_kn = alloc_kn.json()
    assert d_alloc_kn["language"] == "kn"
    assert d_alloc_kn["surplus_tier"] == "Mechanization & Infra Tier (₹2,50,001 – ₹5,00,000)"
    assert KN_RE.search(d_alloc_kn["localized_surplus_tier"])
    assert len(d_alloc_kn["matched_business_ideas"]) > 0
    for idea in d_alloc_kn["matched_business_ideas"]:
        assert KN_RE.search(idea["localized_name"])
        assert KN_RE.search(idea["localized_payback_period"])

    alloc_en = client.post(
        "/api/finance/wealth/allocate",
        json={"net_profit": 400000.0, "household_reserve": 100000.0, "language": "en"},
        headers=farmer_headers,
    )
    assert alloc_en.status_code == 200
    d_alloc_en = alloc_en.json()
    assert d_alloc_en["localized_surplus_tier"] is None
    assert all(i["localized_name"] is None for i in d_alloc_en["matched_business_ideas"])

    # 2. POST /api/finance/wealth/invest-plan
    inv_kn = client.post(
        "/api/finance/wealth/invest-plan",
        json={
            "annual_surplus": 300000.0,
            "risk_profile": "moderate",
            "commitments": ["child_education", "marriage", "tractor_shed"],
            "language": "kn",
        },
        headers=farmer_headers,
    )
    assert inv_kn.status_code == 200
    d_inv_kn = inv_kn.json()
    assert d_inv_kn["language"] == "kn"
    assert d_inv_kn["risk_label"] == "Balanced Rural Wealth Builder"
    assert KN_RE.search(d_inv_kn["localized_risk_label"])
    assert KN_RE.search(d_inv_kn["localized_risk_summary"])
    assert len(d_inv_kn["allocations"]) == 4
    assert all(KN_RE.search(b["localized_category"]) for b in d_inv_kn["allocations"])
    assert len(d_inv_kn["commitment_guidance"]) == 3
    assert all(KN_RE.search(c["localized_label"]) for c in d_inv_kn["commitment_guidance"])

    inv_en = client.post(
        "/api/finance/wealth/invest-plan",
        json={
            "annual_surplus": 300000.0,
            "risk_profile": "moderate",
            "commitments": ["child_education"],
            "language": "en",
        },
        headers=farmer_headers,
    )
    assert inv_en.status_code == 200
    d_inv_en = inv_en.json()
    assert d_inv_en["localized_risk_label"] is None
    assert d_inv_en["localized_risk_summary"] is None
    assert all(b["localized_category"] is None for b in d_inv_en["allocations"])

    # 3. POST /api/finance/wealth/pan-loans
    pan_kn = client.post(
        "/api/finance/wealth/pan-loans",
        json={"pan": "ABCDE1234F", "available_surplus": 100000.0, "language": "kn"},
        headers=farmer_headers,
    )
    assert pan_kn.status_code == 200
    d_pan_kn = pan_kn.json()
    assert d_pan_kn["language"] == "kn"
    plan_kn = d_pan_kn["action_plan"]
    assert plan_kn["strategy"] == "Debt Avalanche (Highest Interest Rate First)"
    assert KN_RE.search(plan_kn["localized_strategy"])
    assert KN_RE.search(plan_kn["localized_summary_note"])
    assert "24.0%" in plan_kn["localized_summary_note"]
    assert all(KN_RE.search(s["localized_action"]) for s in plan_kn["payoff_steps"])
    assert all(KN_RE.search(a["localized_option"]) for a in plan_kn["refinancing_alternatives"])

    pan_hi = client.post(
        "/api/finance/wealth/pan-loans",
        json={"pan": "ABCDE1234F", "available_surplus": 0.0, "language": "hi-IN"},
        headers=farmer_headers,
    )
    assert pan_hi.status_code == 200
    plan_hi = pan_hi.json()["action_plan"]
    assert HI_RE.search(plan_hi["localized_strategy"])
    assert HI_RE.search(plan_hi["localized_summary_note"])
    assert "24.0%" in plan_hi["localized_summary_note"]

    pan_en = client.post(
        "/api/finance/wealth/pan-loans",
        json={"pan": "ABCDE1234F", "available_surplus": 100000.0, "language": "en"},
        headers=farmer_headers,
    )
    assert pan_en.status_code == 200
    plan_en = pan_en.json()["action_plan"]
    assert plan_en["localized_strategy"] is None
    assert plan_en["localized_summary_note"] is None
    assert all(s["localized_action"] is None for s in plan_en["payoff_steps"])
    assert all(a["localized_option"] is None for a in plan_en["refinancing_alternatives"])
