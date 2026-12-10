"""
Tests for Crop Diversification Agronomist Routing & Pre-Season B2B Demand Insights:
  1. Idempotent seeding of verified crop-specialized agronomists across domains & Karnataka districts
  2. Priority matching in match_crop_agronomist (specific crop + district -> domain + district -> Karnataka fallback)
  3. Voice text-query diversification context attaching matched_agronomist & logging +1 / +2 signals
  4. POST /api/analytics/diversification-event server-side intent scoring (+1, +2, +5)
  5. GET /api/insights/diversification anonymized aggregation & B2B input/irrigation stocking recommendations
"""
import json
import sys
from pathlib import Path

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
import location_service  # noqa: E402
import models  # noqa: E402
import seed_data  # noqa: E402
from main import app  # noqa: E402
from routers import auth, voice  # noqa: E402
from services import diversification_service  # noqa: E402


@pytest.fixture()
def diversification_env(monkeypatch):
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
        seed_data.seed_alternative_crop_benchmarks(db)

        farmer = db.query(models.User).filter(models.User.role == "farmer").first()
        shop = db.query(models.User).filter(models.User.role == "agri_shop").first()
        farmer_headers = {"Authorization": f"Bearer {auth.create_access_token(farmer)}"}
        shop_headers = {"Authorization": f"Bearer {auth.create_access_token(shop)}"}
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
    monkeypatch.setattr(location_service, "SessionLocal", TestingSessionLocal)
    monkeypatch.setenv("ENV", "development")
    monkeypatch.setattr(config, "ENV", "development")
    monkeypatch.setattr(config, "APP_ENV", "development")
    monkeypatch.setattr(config, "DEBUG", True)
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal, farmer_headers, shop_headers
    finally:
        auth.reset_rate_limits()
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_seeded_crop_specialized_agronomists_cover_all_domains_and_districts(diversification_env):
    _, SessionMaker, _, _ = diversification_env
    db = SessionMaker()
    try:
        before_count = (
            db.query(models.ServiceContact)
            .filter(models.ServiceContact.category == "Agronomist")
            .count()
        )
        # Re-run seeding to verify strict idempotency
        seed_data.seed_crop_specialized_agronomists(db)
        after_count = (
            db.query(models.ServiceContact)
            .filter(models.ServiceContact.category == "Agronomist")
            .count()
        )
        assert before_count == after_count
        assert after_count >= 10

        rows = (
            db.query(models.ServiceContact)
            .filter(
                models.ServiceContact.category == "Agronomist",
                models.ServiceContact.verification_status == "approved",
            )
            .all()
        )
        all_domains = {d for r in rows for d in (r.crop_domains or [])}
        for required_domain in ("pulses", "spices", "plantation", "horticulture", "cereals"):
            assert required_domain in all_domains

        all_locations = " ".join((r.location or "").lower() for r in rows)
        for required_city in ("bengaluru", "mysuru", "tumakuru", "shivamogga"):
            assert required_city in all_locations

        assert all(r.is_verified is True for r in rows)
        assert all(bool(r.whatsapp_number) for r in rows)
        assert all(isinstance(r.languages, list) and len(r.languages) >= 1 for r in rows)
    finally:
        db.close()


def test_match_crop_agronomist_priority_exact_domain_and_fallback(diversification_env):
    _, SessionMaker, _, _ = diversification_env
    db = SessionMaker()
    try:
        # 1) Exact specific_crops match + same district (Tumakuru Pigeon Pea -> Dr. Suma N.)
        exact_match = diversification_service.match_crop_agronomist(
            db,
            crop_name="Pigeon Pea / Tur Dal (BRG-4)",
            crop_category="pulses",
            district="Tumakuru",
        )
        assert exact_match is not None
        assert exact_match["name"] == "Dr. Suma N."
        assert "Tumakuru" in exact_match["district"]
        assert set(exact_match.keys()) == {
            "id",
            "name",
            "qualification",
            "phone",
            "whatsapp_number",
            "district",
            "specialization_label",
            "languages",
        }

        # 2) crop_domains match + same district (Bengaluru pulse not explicitly listed -> Bengaluru pulses specialist)
        domain_match = diversification_service.match_crop_agronomist(
            db,
            crop_name="Horse Gram",
            crop_category="pulses",
            district="Bengaluru",
        )
        assert domain_match is not None
        assert domain_match["name"] == "Dr. Anand Kumar M."
        assert "Bengaluru" in domain_match["district"]

        # 3) District without local spice specialist -> Karnataka fallback match
        fallback_match = diversification_service.match_crop_agronomist(
            db,
            crop_name="Black Pepper (Panniyur-1)",
            crop_category="spices",
            district="Kalaburagi",
        )
        assert fallback_match is not None
        assert "Black Pepper" in fallback_match["specialization_label"] or "Pepper" in fallback_match["specialization_label"]
    finally:
        db.close()


def test_diversification_event_endpoint_server_side_intent_scoring(diversification_env):
    client, SessionMaker, farmer_headers, _ = diversification_env

    expected_scores = [
        ("voice_advisor_click", 1),
        ("followup_question", 2),
        ("agronomist_call_click", 5),
        ("agronomist_whatsapp_click", 5),
    ]
    for event_type, expected_score in expected_scores:
        resp = client.post(
            "/api/analytics/diversification-event",
            headers=farmer_headers,
            json={
                "district": "Tumakuru",
                "taluk": "Gubbi",
                "soil_type": "Red Sandy Loam",
                "current_crops": ["Paddy"],
                "target_crop": "Pigeon Pea / Tur Dal (BRG-4)",
                "crop_category": "pulses",
                "water_requirement": "Low (Drought Tolerant)",
                "event_type": event_type,
                "agronomist_id": 1,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is True
        assert body["event_type"] == event_type
        assert body["intent_score"] == expected_score
        assert body["target_crop"] == "Pigeon Pea"
        assert body["district"] == "Tumakuru"

    # Invalid event_type rejected with 422
    bad_resp = client.post(
        "/api/analytics/diversification-event",
        json={
            "district": "Tumakuru",
            "target_crop": "Ginger",
            "event_type": "invalid_event",
        },
    )
    assert bad_resp.status_code == 422

    db = SessionMaker()
    try:
        rows = db.query(models.DiversificationSignal).all()
        assert len(rows) == 4
        assert sum(r.intent_score for r in rows) == 13
    finally:
        db.close()


def test_voice_text_query_attaches_matched_agronomist_and_logs_signal(diversification_env, monkeypatch):
    client, SessionMaker, _, _ = diversification_env

    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(
        voice,
        "_call_gemini_with_tools",
        lambda *args, **kwargs: ("**Ginger Cultivation Guide**\n- Cost: ₹85,000/acre\n- Use drip irrigation.", []),
    )

    async def fake_tts(text, lang):
        return None, "audio/mpeg", "skipped", text

    monkeypatch.setattr(voice, "synthesize_tts_audio", fake_tts)

    # 1) Initial click from Crop Profit Ratio Engine (+1)
    r1 = client.post(
        "/api/voice/text-query",
        json={
            "text": "Ginger ಬೆಳೆಯ ಕೃಷಿ ವೆಚ್ಚ ಮತ್ತು ನೀರಾವರಿ ತಿಳಿಸಿ",
            "language": "kn-IN",
            "location_name": "Shivamogga, Karnataka",
            "source": "crop_profit_engine",
            "crop_name": "Ginger (Maran)",
            "crop_category": "spices",
            "soil_type": "Laterite Soil",
            "water_requirement": "Medium-High",
            "current_crops": ["Paddy"],
            "district": "Shivamogga",
            "is_followup": False,
        },
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["matched_agronomist"] is not None
    assert d1["matched_agronomist"]["name"] == "Dr. Raghavendra Bhat"
    assert "Shivamogga" in d1["matched_agronomist"]["district"]

    # 2) Follow-up question in the same session (+2)
    r2 = client.post(
        "/api/voice/text-query",
        json={
            "text": "How to prevent rhizome rot in drip?",
            "language": "en-IN",
            "location_name": "Shivamogga, Karnataka",
            "source": "crop_profit_engine",
            "crop_name": "Ginger (Maran)",
            "crop_category": "spices",
            "soil_type": "Laterite Soil",
            "water_requirement": "Medium-High",
            "current_crops": ["Paddy"],
            "district": "Shivamogga",
            "is_followup": True,
        },
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["matched_agronomist"] is not None

    db = SessionMaker()
    try:
        rows = db.query(models.DiversificationSignal).order_by(models.DiversificationSignal.id.asc()).all()
        assert len(rows) == 2
        assert rows[0].event_type == "voice_advisor_click"
        assert rows[0].intent_score == 1
        assert rows[1].event_type == "followup_question"
        assert rows[1].intent_score == 2
        assert rows[0].target_crop == "Ginger"
    finally:
        db.close()


def test_diversification_insights_anonymized_aggregation_and_recommendations(diversification_env):
    client, _, farmer_headers, shop_headers = diversification_env

    # Seed Shivamogga -> Ginger with 3 high-intent call/WhatsApp clicks (score = 15, calls = 3 -> Emerging Shift)
    for ev in ("agronomist_call_click", "agronomist_whatsapp_click", "agronomist_call_click"):
        r = client.post(
            "/api/analytics/diversification-event",
            headers=farmer_headers,
            json={
                "district": "Shivamogga",
                "soil_type": "Laterite Soil",
                "current_crops": ["Paddy"],
                "target_crop": "Ginger (Maran)",
                "crop_category": "spices",
                "water_requirement": "Medium-High",
                "event_type": ev,
                "agronomist_id": 1,
            },
        )
        assert r.status_code == 200

    # Seed Bengaluru -> Pigeon Pea with 1 exploration (score = 1, calls = 0 -> NOT emerging)
    r_low = client.post(
        "/api/analytics/diversification-event",
        headers=farmer_headers,
        json={
            "district": "Bengaluru",
            "soil_type": "Red Sandy Loam",
            "current_crops": ["Ragi"],
            "target_crop": "Pigeon Pea / Tur Dal (BRG-4)",
            "crop_category": "pulses",
            "water_requirement": "Low (Drought Tolerant)",
            "event_type": "voice_advisor_click",
        },
    )
    assert r_low.status_code == 200

    res = client.get("/api/insights/diversification", params={"days": 30}, headers=shop_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["privacy_guaranteed"] is True
    assert body["summary"]["emerging_shifts_count"] == 1
    assert body["summary"]["total_high_intent_calls"] == 3
    assert len(body["shifts"]) == 2

    ginger_shift = body["shifts"][0]
    assert ginger_shift["district"] == "Shivamogga"
    assert ginger_shift["target_crop"] == "Ginger"
    assert ginger_shift["total_explorations"] == 3
    assert ginger_shift["high_intent_calls"] == 3
    assert ginger_shift["total_intent_score"] == 15
    assert ginger_shift["is_emerging_shift"] is True
    assert any("Rhizome" in item or "Trichoderma" in item for item in ginger_shift["input_shop_recommendations"])
    assert any("Drip" in item or "Bed-Shaper" in item for item in ginger_shift["machinery_irrigation_recommendations"])

    pigeon_shift = body["shifts"][1]
    assert pigeon_shift["district"] == "Bengaluru"
    assert pigeon_shift["target_crop"] == "Pigeon Pea"
    assert pigeon_shift["is_emerging_shift"] is False
    assert any("Rhizobium" in item or "Pigeon Pea" in item for item in pigeon_shift["input_shop_recommendations"])
    assert any("Sprinkler" in item or "Ridge" in item for item in pigeon_shift["machinery_irrigation_recommendations"])

    # Ensure strictly anonymized output (no PII keys or phone numbers)
    serialized = json.dumps(body)
    assert "farmer_hash" not in serialized
    assert "phone" not in serialized
    assert "98450" not in serialized

    # District filter works
    res_dist = client.get(
        "/api/insights/diversification",
        params={"district": "Shivamogga", "days": 30},
        headers=shop_headers,
    )
    assert res_dist.status_code == 200
    assert len(res_dist.json()["shifts"]) == 1
    assert res_dist.json()["shifts"][0]["district"] == "Shivamogga"
