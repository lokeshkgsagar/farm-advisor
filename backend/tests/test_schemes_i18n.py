"""
API and unit tests for Kannada (kn) and Hindi (hi) localization of `/api/schemes/eligible`
and `backend/services/schemes_i18n.py`.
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
from services.schemes_i18n import (  # noqa: E402
    _AUTHORITIES_I18N,
    _DOCUMENTS_I18N,
    _FALLBACK_BENEFIT_I18N,
    _SCHEME_SUMMARIES_I18N,
    _SCHEME_TITLES_I18N,
    localize_benefit_text,
    localize_ineligibility_reason,
    localize_scheme_item,
    normalize_scheme_language,
)

KN_RE = re.compile(r"[\u0C80-\u0CFF]")
HI_RE = re.compile(r"[\u0900-\u097F]")

ALL_13_CODES = [
    "central-icar-fellowship",
    "ka-pm-kusum",
    "ka-pmksy",
    "central-pmfby",
    "ka-parihara",
    "ka-raitha-siri",
    "ka-krishi-bhagya",
    "ka-ganga-kalyana",
    "central-pm-kisan",
    "central-smam",
    "central-nlm-cattle-insurance",
    "ka-kmf-cattle-yashaswini",
    "central-pashu-aadhaar-renewal",
]

ALL_29_DOCUMENTS = [
    "12-Digit Pashu Aadhaar (Bharat Pashudhan Tag)",
    "12-Digit Pashu Aadhaar Ear-Tag ID",
    "Aadhaar Card",
    "Aadhaar-Seeded Bank Passbook",
    "Bhoomi RTC / Lease Agreement",
    "Bhoomi RTC / Pahani",
    "Bhoomi RTC / Pahani (Land Ownership)",
    "Bhoomi RTC / Pahani or Lease Agreement",
    "Caste & Income Certificate",
    "Caste Certificate (for 90% SC/ST slab)",
    "Caste Certificate (if SC/ST)",
    "Crop Loss Joint Survey Panchanama",
    "Dairy Society Member Card (DCS ID)",
    "Educational / KVK Certificate",
    "Empaneled Dealer Quotation",
    "Empaneled Vendor Quotation",
    "FRUITS ID",
    "KMF / DCS Farmer ID",
    "Milk Union Passbook",
    "PM-KISAN e-KYC Receipt",
    "Previous Cattle Insurance Policy",
    "Rural Residence Proof",
    "Small / Marginal Farmer Certificate",
    "Sowing Certificate",
    "Sowing Certificate (Millet Crop)",
    "Vet Vaccination / FMD Certificate",
    "Veterinary Health Certificate",
    "Water Source Proof",
    "Yashaswini Enrollment Form",
]


@pytest.fixture()
def schemes_i18n_client(monkeypatch):
    """Isolated in-memory SQLite DB seeded with all 13 schemes and two test farmer profiles."""
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

    db = TestingSessionLocal()
    try:
        seed_data.seed_notifications(db)
        # Farmer 1: 6 acres sole_owner (2.43 ha) -> eligible for most, ineligible for Ganga Kalyana (max 2.0 ha)
        db.add(
            models.UserLocation(
                user_id="i18n_sole_farmer",
                state="Karnataka",
                district="Mandya",
                rtc_ownership_type="sole_owner",
                land_acres=6.0,
                land_guntas=0.0,
                land_hectares=2.4281,
                farmer_category="semi_medium",
                social_category="general",
            )
        )
        # Farmer 2: lease_tenant 2 acres -> ineligible for RTC-required schemes
        db.add(
            models.UserLocation(
                user_id="i18n_tenant_farmer",
                state="Karnataka",
                district="Hassan",
                rtc_ownership_type="lease_tenant",
                land_acres=2.0,
                land_guntas=0.0,
                land_hectares=0.8094,
                farmer_category="marginal",
                social_category="general",
            )
        )
        db.commit()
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
            yield client
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_language_normalization():
    assert normalize_scheme_language("kn-IN") == "kn"
    assert normalize_scheme_language("kn") == "kn"
    assert normalize_scheme_language("hi-IN") == "hi"
    assert normalize_scheme_language("hi") == "hi"
    assert normalize_scheme_language("en-IN") == "en"
    assert normalize_scheme_language("en") == "en"
    assert normalize_scheme_language("") == "en"
    assert normalize_scheme_language(None) == "en"


def test_api_eligible_schemes_kannada_preserves_canonical_fields(schemes_i18n_client):
    resp = schemes_i18n_client.get(
        "/api/schemes/eligible",
        params={"user_id": "i18n_sole_farmer", "state": "Karnataka", "language": "kn"},
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["language"] == "kn"
    assert payload["total"] >= 13

    by_code = {s["scheme_code"]: s for s in payload["schemes"]}
    for code in ALL_13_CODES:
        assert code in by_code
        s = by_code[code]

        # Canonical English fields stay intact
        assert s["title"].isascii() or "—" in s["title"] or "₹" in s["title"]
        assert not KN_RE.search(s["title"])
        assert not KN_RE.search(s["summary"])
        assert not KN_RE.search(s["description"])
        assert s["category"] in ("training", "subsidies", "insurance", "relief", "cow_insurance")
        assert s["status_badge"] in ("Closed", "Upcoming", "Open Now", "Closing Soon")
        assert all(not KN_RE.search(doc) for doc in s["required_documents"])

        # Kannada localized fields populated
        assert KN_RE.search(s["localized_title"])
        assert KN_RE.search(s["localized_summary"])
        assert KN_RE.search(s["localized_authority"])
        assert set(s["required_documents_localized"].keys()) == set(s["required_documents"])
        for doc_en, doc_kn in s["required_documents_localized"].items():
            assert KN_RE.search(doc_kn), f"Missing Kannada script for doc {doc_en}: {doc_kn}"

        if s["is_eligible"]:
            assert s["estimated_benefit_text"] is not None
            assert not KN_RE.search(s["estimated_benefit_text"])
            assert KN_RE.search(s["localized_benefit_text"])
            assert s["localized_ineligibility_reason"] is None
        else:
            assert s["ineligibility_reason"] is not None
            assert not KN_RE.search(s["ineligibility_reason"])
            assert KN_RE.search(s["localized_ineligibility_reason"])

    # Checklist toggle still works with canonical English document_name
    parihara = by_code["ka-parihara"]
    canonical_doc = parihara["required_documents"][0]
    toggle = schemes_i18n_client.post(
        "/api/schemes/ka-parihara/checklist",
        json={"farmer_id": "i18n_sole_farmer", "document_name": canonical_doc},
    )
    assert toggle.status_code == 200
    assert toggle.json()["is_checked"] is True
    assert toggle.json()["ready_count"] == 1


def test_api_eligible_schemes_hindi_and_english(schemes_i18n_client):
    hi_resp = schemes_i18n_client.get(
        "/api/schemes/eligible",
        params={"user_id": "i18n_tenant_farmer", "state": "Karnataka", "language": "hi-IN"},
    )
    assert hi_resp.status_code == 200, hi_resp.text
    hi_payload = hi_resp.json()
    assert hi_payload["language"] == "hi-IN"
    assert hi_payload["ineligible_count"] > 0

    for s in hi_payload["schemes"]:
        assert not HI_RE.search(s["title"])
        assert not HI_RE.search(s["summary"])
        assert s["category"] in ("training", "subsidies", "insurance", "relief", "cow_insurance")
        assert s["status_badge"] in ("Closed", "Upcoming", "Open Now", "Closing Soon")
        assert all(not HI_RE.search(doc) for doc in s["required_documents"])

        assert HI_RE.search(s["localized_title"])
        assert HI_RE.search(s["localized_summary"])
        assert HI_RE.search(s["localized_authority"])
        assert set(s["required_documents_localized"].keys()) == set(s["required_documents"])
        for doc_en, doc_hi in s["required_documents_localized"].items():
            assert HI_RE.search(doc_hi), f"Missing Devanagari script for doc {doc_en}: {doc_hi}"

        if s["is_eligible"]:
            assert HI_RE.search(s["localized_benefit_text"])
            assert s["localized_ineligibility_reason"] is None
        else:
            assert HI_RE.search(s["localized_ineligibility_reason"])

    en_resp = schemes_i18n_client.get(
        "/api/schemes/eligible",
        params={"user_id": "i18n_tenant_farmer", "state": "Karnataka", "language": "en-IN"},
    )
    assert en_resp.status_code == 200
    for s in en_resp.json()["schemes"]:
        assert s["localized_title"] is None
        assert s["localized_summary"] is None
        assert s["localized_benefit_text"] is None
        assert s["localized_authority"] is None
        assert s["localized_ineligibility_reason"] is None
        assert s["required_documents_localized"] == {}
        assert not KN_RE.search(s["title"]) and not HI_RE.search(s["title"])


def test_all_13_schemes_and_29_documents_coverage():
    assert set(_SCHEME_TITLES_I18N.keys()) == set(ALL_13_CODES)
    assert set(_SCHEME_SUMMARIES_I18N.keys()) == set(ALL_13_CODES)
    assert len(_AUTHORITIES_I18N) == 13
    assert len(_FALLBACK_BENEFIT_I18N) == 13
    assert set(_DOCUMENTS_I18N.keys()) == set(ALL_29_DOCUMENTS)

    for code in ALL_13_CODES:
        # Test fallback when title_kannada / summary_kannada are missing
        raw = {
            "scheme_code": code,
            "title": "Fallback Title",
            "summary": "Fallback Summary",
            "required_documents": ALL_29_DOCUMENTS,
        }
        kn_item = localize_scheme_item(raw, "kn-IN")
        hi_item = localize_scheme_item(raw, "hi-IN")
        assert KN_RE.search(kn_item["localized_title"])
        assert KN_RE.search(kn_item["localized_summary"])
        assert HI_RE.search(hi_item["localized_title"])
        assert HI_RE.search(hi_item["localized_summary"])
        assert len(kn_item["required_documents_localized"]) == 29
        assert len(hi_item["required_documents_localized"]) == 29
        for doc in ALL_29_DOCUMENTS:
            assert KN_RE.search(kn_item["required_documents_localized"][doc])
            assert HI_RE.search(hi_item["required_documents_localized"][doc])

        # Verify input dict was not mutated
        assert "localized_title" not in raw

    for auth in _AUTHORITIES_I18N:
        assert KN_RE.search(_AUTHORITIES_I18N[auth]["kn"])
        assert HI_RE.search(_AUTHORITIES_I18N[auth]["hi"])


def test_benefit_patterns_and_fallbacks_in_kn_and_hi():
    dynamic_samples = [
        "Est. ₹20,000 for 2.00 ha (capped at 2.0 ha)",
        "Est. ₹13,203 for 1.32 ha",
        "Est. ₹6,000/year DBT",
        "Est. ₹12,000/month stipend",
        "Est. 80% subsidy (up to ₹280,000)",
        "Est. 50% subsidy",
    ]
    for sample in dynamic_samples + list(_FALLBACK_BENEFIT_I18N.keys()):
        kn_val = localize_benefit_text(sample, "kn")
        hi_val = localize_benefit_text(sample, "hi")
        assert kn_val and KN_RE.search(kn_val), f"Failed kn for: {sample}"
        assert hi_val and HI_RE.search(hi_val), f"Failed hi for: {sample}"
        assert localize_benefit_text(sample, "en") is None


def test_ineligibility_reason_localization_templates_and_joined():
    reasons = [
        "Requires RTC land ownership (Sole Owner or Joint Family); current status is Lease / Tenant Cultivator",
        "Ownership type 'Landless' is not eligible (requires: Sole RTC Owner, Joint Family RTC)",
        "Minimum landholding of 0.40 ha required (your holding: 0.00 ha)",
        "Maximum landholding limit is 2.00 ha (your holding: 2.43 ha)",
        (
            "Requires RTC land ownership (Sole Owner or Joint Family); current status is Landless; "
            "Minimum landholding of 0.40 ha required (your holding: 0.00 ha)"
        ),
        (
            "Ownership type 'Tenant Cultivator' is not eligible (requires: Sole RTC Owner); "
            "Maximum landholding limit is 2.00 ha (your holding: 3.10 ha)"
        ),
    ]
    for reason in reasons:
        kn_r = localize_ineligibility_reason(reason, "kn")
        hi_r = localize_ineligibility_reason(reason, "hi")
        assert kn_r and KN_RE.search(kn_r), f"Failed kn for: {reason}"
        assert hi_r and HI_RE.search(hi_r), f"Failed hi for: {reason}"
        assert "Requires RTC" not in kn_r and "Minimum landholding" not in kn_r
        assert "Requires RTC" not in hi_r and "Minimum landholding" not in hi_r
        assert localize_ineligibility_reason(reason, "en") is None
