"""
Automated tests for RTC Landholding & Scheme Eligibility Engine:
- POST /api/profile/land (upsert, hectare math, farmer category slabs, validation)
- GET /api/schemes/eligible (eligibility rules, ineligibility reasons, capped benefit estimates, status badges, saved checklists)
- POST /api/schemes/{scheme_id}/checklist (toggle persistence, ready_count/total_count)
- Backward compatibility for GET /api/schemes/ and GET /api/notifications
"""
import asyncio
from datetime import date
import sys
import httpx
import pytest

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from main import app
from database import SessionLocal, hash_pin_salted
import eligibility_engine
import models
from eligibility_engine import compute_land_hectares, classify_farmer_category
from routers.auth import create_access_token


class ASGISyncClient:
    """In-process ASGI client using httpx.ASGITransport (avoids Windows socketpair portal hangs)."""

    def _request(self, method: str, url: str, **kwargs):
        async def _run():
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                return await ac.request(method, url, **kwargs)
        return asyncio.run(_run())

    def get(self, url: str, **kwargs):
        return self._request("GET", url, **kwargs)

    def post(self, url: str, **kwargs):
        return self._request("POST", url, **kwargs)


client = ASGISyncClient()

TEST_IDS = [
    "test_small_owner",
    "test_medium_owner",
    "test_lease_tenant",
    "test_landless",
    "test_marginal_owner",
    "test_semi_medium_owner",
    "test_large_owner",
]


def _farmer_headers_for(uid: str) -> dict:
    """Ensure a test farmer User exists for `uid` and return Bearer auth headers."""
    db = SessionLocal()
    try:
        user = (
            db.query(models.User)
            .filter(models.User.role == "farmer", models.User.linked_entity_id == uid)
            .first()
        )
        if not user:
            idx = TEST_IDS.index(uid) + 1 if uid in TEST_IDS else 99
            user = models.User(
                role="farmer",
                full_name=f"Test Farmer {uid}",
                phone_number=f"+9199990000{idx:02d}",
                pin_hash=hash_pin_salted("1234"),
                village_or_city="Test Village",
                linked_entity_id=uid,
                is_verified=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        return {"Authorization": f"Bearer {create_access_token(user)}"}
    finally:
        db.close()


@pytest.fixture(autouse=True)
def cleanup_test_profiles():
    yield
    db = SessionLocal()
    try:
        db.query(models.FarmerSchemeChecklist).filter(
            models.FarmerSchemeChecklist.farmer_id.in_(TEST_IDS)
        ).delete(synchronize_session=False)
        db.query(models.UserLocation).filter(
            models.UserLocation.user_id.in_(TEST_IDS)
        ).delete(synchronize_session=False)
        db.query(models.User).filter(
            models.User.linked_entity_id.in_(TEST_IDS)
        ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def test_land_conversion_and_farmer_categories():
    assert compute_land_hectares(0, 0) == 0.0
    assert classify_farmer_category(0.0) == "landless"
    assert classify_farmer_category(0.99) == "marginal"
    assert classify_farmer_category(1.0) == "small"
    assert classify_farmer_category(2.0) == "small"
    assert classify_farmer_category(2.5) == "semi_medium"
    assert classify_farmer_category(4.0) == "semi_medium"
    assert classify_farmer_category(5.0) == "medium"
    assert classify_farmer_category(10.0) == "medium"
    assert classify_farmer_category(10.01) == "large"


@pytest.mark.parametrize("uid,ownership,acres,guntas,expected_cat", [
    ("test_landless", "landless", 0.0, 0.0, "landless"),
    ("test_marginal_owner", "sole_owner", 1.0, 20.0, "marginal"),       # 1.5 * 0.404686 = 0.607 ha
    ("test_small_owner", "sole_owner", 3.0, 10.5, "small"),           # 3.2625 * 0.404686 = 1.3203 ha
    ("test_semi_medium_owner", "joint_family", 6.0, 0.0, "semi_medium"),  # 2.4281 ha
    ("test_medium_owner", "sole_owner", 12.0, 0.0, "medium"),         # 4.8562 ha
    ("test_large_owner", "sole_owner", 26.0, 0.0, "large"),           # 10.5218 ha
])
def test_upsert_land_profile_categories(uid, ownership, acres, guntas, expected_cat):
    headers = _farmer_headers_for(uid)
    resp = client.post(
        "/api/profile/land",
        json={
            "user_id": uid,
            "rtc_ownership_type": ownership,
            "land_acres": acres,
            "land_guntas": guntas,
            "has_fruits_id": True,
            "social_category": "general",
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["success"] is True
    assert data["farmer_category"] == expected_cat
    expected_ha = round((acres + guntas / 40.0) * 0.404686, 4) if ownership != "landless" else 0.0
    assert data["land_hectares"] == pytest.approx(expected_ha, abs=1e-4)

    # Verify persisted via GET
    get_resp = client.get("/api/profile/land", params={"user_id": uid}, headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["exists"] is True
    assert get_resp.json()["farmer_category"] == expected_cat


def test_upsert_land_profile_validation():
    headers = _farmer_headers_for("test_landless")
    bad_own = client.post(
        "/api/profile/land",
        json={"user_id": "test_landless", "rtc_ownership_type": "invalid_type"},
        headers=headers,
    )
    assert bad_own.status_code == 422

    bad_social = client.post(
        "/api/profile/land",
        json={"user_id": "test_landless", "rtc_ownership_type": "sole_owner", "social_category": "obc_invalid"},
        headers=headers,
    )
    assert bad_social.status_code == 422


def test_eligible_schemes_small_sole_owner_and_benefit_math(monkeypatch):
    # Freeze reference date inside the seeded scheme windows so status badges stay deterministic
    class _FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 1)

    monkeypatch.setattr(eligibility_engine, "date", _FixedDate)

    # 3 acres 10.5 guntas = 3.2625 acres = 1.3203 ha
    client.post(
        "/api/profile/land",
        json={
            "user_id": "test_small_owner",
            "rtc_ownership_type": "sole_owner",
            "land_acres": 3.0,
            "land_guntas": 10.5,
            "has_fruits_id": True,
            "social_category": "sc",
        },
        headers=_farmer_headers_for("test_small_owner"),
    )

    resp = client.get("/api/schemes/eligible", params={"user_id": "test_small_owner"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["profile_found"] is True
    assert data["total"] >= 8
    assert data["eligible_count"] == data["total"]
    assert data["ineligible_count"] == 0

    by_code = {s["scheme_code"]: s for s in data["schemes"]}
    for required_code in [
        "ka-parihara",
        "ka-raitha-siri",
        "ka-krishi-bhagya",
        "ka-ganga-kalyana",
        "central-pm-kisan",
        "central-pmfby",
        "central-smam",
        "central-icar-fellowship",
    ]:
        assert required_code in by_code, f"Missing scheme {required_code}"

    raitha_siri = by_code["ka-raitha-siri"]
    assert raitha_siri["is_eligible"] is True
    assert raitha_siri["ineligibility_reason"] is None
    assert "Est. ₹13,20" in raitha_siri["estimated_benefit_text"]
    assert "for 1.32 ha" in raitha_siri["estimated_benefit_text"]
    assert raitha_siri["status_badge"] == "Open Now"

    parihara = by_code["ka-parihara"]
    assert parihara["status_badge"] == "Closing Soon"
    assert parihara["days_left"] <= 7

    ganga = by_code["ka-ganga-kalyana"]
    assert ganga["status_badge"] == "Upcoming"
    assert ganga["days_to_start"] > 0


def test_eligible_schemes_capped_benefit_and_max_hectares():
    # 6 acres = 2.4281 ha (> 2.0 ha cap)
    client.post(
        "/api/profile/land",
        json={
            "user_id": "test_semi_medium_owner",
            "rtc_ownership_type": "sole_owner",
            "land_acres": 6.0,
            "land_guntas": 0.0,
            "has_fruits_id": True,
            "social_category": "general",
        },
        headers=_farmer_headers_for("test_semi_medium_owner"),
    )
    resp = client.get("/api/schemes/eligible", params={"user_id": "test_semi_medium_owner"})
    assert resp.status_code == 200
    by_code = {s["scheme_code"]: s for s in resp.json()["schemes"]}

    # Ganga Kalyana max_hectares is 2.0 -> ineligible
    ganga = by_code["ka-ganga-kalyana"]
    assert ganga["is_eligible"] is False
    assert "2.00 ha" in ganga["ineligibility_reason"]

    # Raitha Siri benefit capped at max_subsidy_hectares = 2.0 ha -> ₹20,000
    raitha_siri = by_code["ka-raitha-siri"]
    assert raitha_siri["is_eligible"] is True
    assert "Est. ₹20,000 for 2.00 ha" in raitha_siri["estimated_benefit_text"]


def test_eligible_schemes_lease_tenant_and_landless():
    client.post(
        "/api/profile/land",
        json={
            "user_id": "test_lease_tenant",
            "rtc_ownership_type": "lease_tenant",
            "land_acres": 2.0,
            "land_guntas": 0.0,
        },
        headers=_farmer_headers_for("test_lease_tenant"),
    )
    resp = client.get("/api/schemes/eligible", params={"user_id": "test_lease_tenant"})
    assert resp.status_code == 200
    by_code = {s["scheme_code"]: s for s in resp.json()["schemes"]}

    # Lease tenant eligible for PMFBY, SMAM, ICAR
    assert by_code["central-pmfby"]["is_eligible"] is True
    assert by_code["central-smam"]["is_eligible"] is True
    assert by_code["central-icar-fellowship"]["is_eligible"] is True

    # Lease tenant ineligible for RTC-ownership schemes
    assert by_code["ka-parihara"]["is_eligible"] is False
    assert "RTC" in by_code["ka-parihara"]["ineligibility_reason"]
    assert by_code["central-pm-kisan"]["is_eligible"] is False

    # Landless farmer
    client.post(
        "/api/profile/land",
        json={
            "user_id": "test_landless",
            "rtc_ownership_type": "landless",
            "land_acres": 0.0,
            "land_guntas": 0.0,
        },
        headers=_farmer_headers_for("test_landless"),
    )
    landless_resp = client.get("/api/schemes/eligible", params={"user_id": "test_landless"})
    assert landless_resp.status_code == 200
    l_by_code = {s["scheme_code"]: s for s in landless_resp.json()["schemes"]}
    assert l_by_code["central-icar-fellowship"]["is_eligible"] is True
    assert l_by_code["ka-parihara"]["is_eligible"] is False


def test_scheme_checklist_toggle_and_persistence():
    client.post(
        "/api/profile/land",
        json={
            "user_id": "test_small_owner",
            "rtc_ownership_type": "sole_owner",
            "land_acres": 2.0,
            "land_guntas": 0.0,
        },
        headers=_farmer_headers_for("test_small_owner"),
    )

    # Toggle first document ON using scheme_code
    toggle1 = client.post(
        "/api/schemes/ka-parihara/checklist",
        json={"farmer_id": "test_small_owner", "document_name": "Aadhaar Card"},
    )
    assert toggle1.status_code == 200, toggle1.text
    d1 = toggle1.json()
    assert d1["success"] is True
    assert d1["is_checked"] is True
    assert d1["ready_count"] == 1
    assert d1["total_count"] >= 4
    scheme_num_id = d1["scheme_id"]

    # Toggle second document ON using numeric scheme_id
    toggle2 = client.post(
        f"/api/schemes/{scheme_num_id}/checklist",
        json={"farmer_id": "test_small_owner", "document_name": "Bhoomi RTC / Pahani"},
    )
    assert toggle2.status_code == 200
    assert toggle2.json()["ready_count"] == 2

    # Verify saved checked_documents in GET /api/schemes/eligible
    elig = client.get("/api/schemes/eligible", params={"user_id": "test_small_owner"}).json()
    parihara = next(s for s in elig["schemes"] if s["scheme_code"] == "ka-parihara")
    assert set(parihara["checked_documents"]) == {"Aadhaar Card", "Bhoomi RTC / Pahani"}
    assert parihara["ready_count"] == 2

    # Toggle first document OFF
    toggle3 = client.post(
        "/api/schemes/ka-parihara/checklist",
        json={"farmer_id": "test_small_owner", "document_name": "Aadhaar Card"},
    )
    assert toggle3.status_code == 200
    assert toggle3.json()["is_checked"] is False
    assert toggle3.json()["ready_count"] == 1


def test_existing_schemes_and_notifications_endpoints_intact():
    r1 = client.get("/api/schemes/", params={"state": "Karnataka", "language": "en-IN"})
    assert r1.status_code == 200
    assert "schemes" in r1.json()
    assert len(r1.json()["schemes"]) > 0

    r2 = client.get("/api/notifications/", headers=_farmer_headers_for("test_small_owner"))
    assert r2.status_code == 200
    assert "notifications" in r2.json()
    assert len(r2.json()["notifications"]) >= 8
