"""
Unit & Integration Tests for Anonymized Agri-Input Demand & Outbreak Intelligence:
  1. Strict PII exclusion on agri_demand_signals schema & persisted records
  2. Non-blocking BackgroundTasks signal capture from 4-in-1 Scanner, Voice/Text Q&A, and WhatsApp
  3. District/taluk aggregation & privacy generalization (< 5 signals)
  4. 7-day vs. 30-day weekly-average surge detection (>= 1.5x threshold)
  5. Shop inventory Stock-Match Opportunity cross-referencing in /api/insights/demand-radar
"""
from datetime import timedelta
import io
import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock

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
import whatsapp_bot  # noqa: E402


@pytest.fixture()
def demand_env(monkeypatch):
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
        seed_data.seed_catalog_and_success_rates(db)
        seed_data.seed_shop_inventory(db)

        shop_pass = (
            db.query(models.User)
            .filter(models.User.role == "agri_shop", models.User.linked_entity_id == "SHOP-KA-01")
            .first()
        )
        shop_headers = {"Authorization": f"Bearer {auth.create_access_token(shop_pass)}"}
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
    monkeypatch.setattr(whatsapp_bot.database, "SessionLocal", TestingSessionLocal)
    monkeypatch.setenv("ENV", "development")
    monkeypatch.setattr(config, "ENV", "development")
    monkeypatch.setattr(config, "APP_ENV", "development")
    monkeypatch.setattr(config, "DEBUG", True)
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal, shop_pass, shop_headers
    finally:
        auth.reset_rate_limits()
        app.dependency_overrides.clear()
        test_engine.dispose()


def _patch_gemini_scan(monkeypatch, payload_dict: dict):
    import google.genai as genai_pkg

    raw_text = json.dumps(payload_dict)

    class FakeModels:
        def generate_content(self, model, contents, config=None):
            return type("Resp", (), {"text": raw_text})()

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.models = FakeModels()

    monkeypatch.setattr(config, "GEMINI_API_KEY", "test_gemini_key")
    monkeypatch.setattr(genai_pkg, "Client", FakeClient)
    monkeypatch.setattr(
        location_service,
        "fetch_live_weather_sync",
        lambda *a, **kw: {"summary_text": "26C, Humidity 82%, Rain expected"},
    )


def _dummy_upload():
    return {"file": ("leaf.jpg", io.BytesIO(b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"A" * 64), "image/jpeg")}


def test_agri_demand_signals_schema_excludes_all_pii():
    """Verify agri_demand_signals table contains zero farmer PII columns."""
    cols = set(models.AgriDemandSignal.__table__.columns.keys())
    forbidden_pii = {
        "user_id",
        "farmer_id",
        "phone_number",
        "sender_phone",
        "name",
        "farmer_name",
        "owner_name",
        "lat",
        "lon",
        "latitude",
        "longitude",
        "raw_query",
        "image_filename",
    }
    assert cols.isdisjoint(forbidden_pii)
    expected = {
        "id",
        "signal_source",
        "crop_name",
        "detected_issue_or_topic",
        "input_category",
        "recommended_molecule_or_product",
        "district",
        "taluk",
        "created_at",
    }
    assert expected.issubset(cols)


def test_scanner_background_tasks_log_anonymized_signals_and_strip_pii(demand_env, monkeypatch):
    """4-in-1 scanner logs disease, agrochemical & soil signals via BackgroundTasks without PII or blurry/RTC noise."""
    client, SessionLocal, _, _ = demand_env

    # 1. Disease scan (Areca Nut Fruit Rot / Koleroga) with phone/email in question & user_id
    disease_payload = {
        "confidence_score": 0.92,
        "is_clear_image": True,
        "category": "disease",
        "identified_subject": "Areca Nut Fruit Rot (Koleroga)",
        "detected_crop": "Arecanut",
        "disease_name": "Koleroga / Mahali Fruit Rot",
        "summary": "Fungal fruit rot triggered by monsoon humidity.",
        "chemical_treatments": ["Spray 1% Bordeaux Mixture or Copper Oxychloride 3g/L"],
        "action_steps": ["Remove fallen nuts", "Spray 1% Bordeaux Mixture"],
        "safety_and_weather_notes": ["Avoid spraying during heavy rain."],
    }
    _patch_gemini_scan(monkeypatch, disease_payload)

    resp1 = client.post(
        "/api/scan",
        files=_dummy_upload(),
        data={
            "mode": "disease",
            "language": "en-IN",
            "location_name": "Sagara, Shivamogga, Karnataka",
            "user_id": "919876543210",
            "question": "Call me at +919876543210 or mail farmer@test.in about this areca nut rot",
        },
    )
    assert resp1.status_code == 200

    # 2. Agrochemical bottle scan (NPK 19:19:19)
    chem_payload = {
        "confidence_score": 0.95,
        "is_clear_image": True,
        "category": "agrochemical",
        "identified_subject": "NPK 19:19:19 Water Soluble Fertilizer",
        "product_name": "NPK 19:19:19",
        "product_type": "Water Soluble Fertilizer",
        "crops_suitable": ["Paddy", "Ginger"],
        "summary": "Balanced foliar nutrition for vegetative growth.",
        "dosage_per_acre": "1 kg per acre",
        "action_steps": ["Dissolve 5g per litre"],
        "safety_and_weather_notes": ["Spray in morning"],
    }
    _patch_gemini_scan(monkeypatch, chem_payload)
    resp2 = client.post(
        "/api/scan",
        files=_dummy_upload(),
        data={"mode": "agrochemical", "language": "en-IN", "location_name": "Sirsi, Uttara Kannada"},
    )
    assert resp2.status_code == 200

    # 3. Soil scan (Nitrogen / organic matter deficiency)
    soil_payload = {
        "confidence_score": 0.89,
        "is_clear_image": True,
        "category": "soil",
        "identified_subject": "Red Laterite Loam",
        "soil_type": "Red Laterite Loam",
        "deficiencies": ["Nitrogen Deficiency", "Low Organic Matter"],
        "amendments_recommended": ["Apply Neem Cake 200 kg/acre and Vermicompost"],
        "ranked_suitable_crops": [{"rank": 1, "crop": "Ginger", "reason": "Well drained"}],
        "summary": "Slightly acidic red soil needing organic enrichment.",
        "action_steps": ["Incorporate Neem Cake before planting"],
        "safety_and_weather_notes": ["Maintain drainage channels"],
    }
    _patch_gemini_scan(monkeypatch, soil_payload)
    resp3 = client.post(
        "/api/scan",
        files=_dummy_upload(),
        data={"mode": "soil", "language": "en-IN", "location_name": "Thirthahalli, Shivamogga"},
    )
    assert resp3.status_code == 200

    # 4. Blurry scan -> MUST NOT create a signal
    blurry_payload = {
        "confidence_score": 0.25,
        "is_clear_image": False,
        "category": "blurry",
        "retake_reason": "Too blurry",
        "identified_subject": "Unclear Photo",
        "summary": "Too blurry",
    }
    _patch_gemini_scan(monkeypatch, blurry_payload)
    resp4 = client.post(
        "/api/scan",
        files=_dummy_upload(),
        data={"mode": "auto", "language": "en-IN", "location_name": "Hassan"},
    )
    assert resp4.status_code == 200

    db = SessionLocal()
    try:
        rows = db.query(models.AgriDemandSignal).order_by(models.AgriDemandSignal.id.asc()).all()
        assert len(rows) == 3

        s1, s2, s3 = rows
        assert s1.signal_source == "scanner_disease"
        assert s1.crop_name == "Areca Nut"
        assert s1.detected_issue_or_topic == "Fruit Rot / Koleroga"
        assert s1.input_category == "fungicide"
        assert s1.recommended_molecule_or_product == "Bordeaux Mixture / Copper Oxychloride"
        assert s1.district == "Shivamogga"
        assert s1.taluk == "Sagara"

        # Verify PII never leaked into any column
        for row in rows:
            serialized = json.dumps({
                "crop": row.crop_name,
                "issue": row.detected_issue_or_topic,
                "mol": row.recommended_molecule_or_product,
                "dist": row.district,
                "taluk": row.taluk,
            })
            assert "9876543210" not in serialized
            assert "farmer@test.in" not in serialized

        assert s2.signal_source == "scanner_chemical"
        assert s2.crop_name == "Paddy"
        assert s2.input_category == "fertilizer"
        assert s2.recommended_molecule_or_product == "NPK 19:19:19"
        assert s2.district == "Uttara Kannada"
        assert s2.taluk == "Sirsi"

        assert s3.signal_source == "scanner_soil"
        assert s3.crop_name == "Ginger"
        assert s3.detected_issue_or_topic == "Nitrogen Deficiency"
        assert s3.input_category == "manure_organic"
        assert s3.recommended_molecule_or_product == "Neem Cake"
        assert s3.district == "Shivamogga"
        assert s3.taluk == "Thirthahalli"
    finally:
        db.close()


def test_voice_text_and_whatsapp_background_signal_capture(demand_env, monkeypatch):
    """Voice/Text Q&A and WhatsApp query/scan handlers log anonymized demand signals via BackgroundTasks."""
    client, SessionLocal, _, _ = demand_env

    # Patch voice pipeline to avoid external Sarvam/Gemini calls
    async def fake_process_voice_or_text(**kwargs):
        q = kwargs.get("query_text") or ""
        if "leaf blast" in q.lower():
            return {
                "transcript": q,
                "response": "For Paddy Leaf Blast, spray Tricyclazole 75% WP at 0.6 g/L.",
                "reply_text": "For Paddy Leaf Blast, spray Tricyclazole 75% WP at 0.6 g/L.",
                "language": "en-IN",
                "location": {"latitude": 13.92, "longitude": 75.56, "location_name": kwargs.get("location_name") or "Shivamogga"},
                "status": "live",
                "success_rate_cards": [],
            }
        return {
            "transcript": q,
            "response": "Tomorrow weather is sunny at 28C.",
            "reply_text": "Tomorrow weather is sunny at 28C.",
            "language": "en-IN",
            "location": {"latitude": 13.0, "longitude": 76.1, "location_name": "Hassan"},
            "status": "live",
            "success_rate_cards": [],
        }

    monkeypatch.setattr(voice, "process_voice_or_text", fake_process_voice_or_text)

    # 1. Text search query -> logged as text_search
    r_text = client.post(
        "/api/voice/text-query",
        json={
            "text": "My paddy crop has leaf blast, which fungicide to spray?",
            "language": "en-IN",
            "location_name": "Bhadravati, Shivamogga",
            "user_id": "919900112233",
        },
    )
    assert r_text.status_code == 200

    # 2. Pure weather query -> skipped (no agri-input/disease noise)
    r_weather = client.post(
        "/api/voice/text-query",
        json={"text": "What is tomorrow weather?", "language": "en-IN", "location_name": "Hassan"},
    )
    assert r_weather.status_code == 200

    # 3. Completed WhatsApp farmer sending a query -> logged as whatsapp_query
    db = SessionLocal()
    try:
        db.add(
            models.UserLocation(
                user_id="919876500001",
                phone_number="919876500001",
                latitude=13.0033,
                longitude=76.1004,
                district="Hassan",
                state="Karnataka",
                location_name="Sakleshpur, Hassan, Karnataka",
                language_code="en-IN",
                whatsapp_onboarding_step="completed",
            )
        )
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(whatsapp_bot, "_send_voice_note_text", AsyncMock(return_value=None))

    r_wa = client.post(
        "/api/whatsapp/simulate",
        json={
            "type": "text",
            "from": "919876500001",
            "text": "Paddy leaf blast fungal attack, what fungicide?",
        },
    )
    assert r_wa.status_code == 200

    db = SessionLocal()
    try:
        rows = db.query(models.AgriDemandSignal).order_by(models.AgriDemandSignal.id.asc()).all()
        assert len(rows) == 2

        assert rows[0].signal_source == "text_search"
        assert rows[0].crop_name == "Paddy"
        assert rows[0].detected_issue_or_topic == "Leaf Blast"
        assert rows[0].input_category == "fungicide"
        assert rows[0].recommended_molecule_or_product == "Tricyclazole 75% WP"
        assert rows[0].district == "Shivamogga"
        assert rows[0].taluk == "Bhadravati"

        assert rows[1].signal_source == "whatsapp_query"
        assert rows[1].crop_name == "Paddy"
        assert rows[1].detected_issue_or_topic == "Leaf Blast"
        assert rows[1].input_category == "fungicide"
        assert rows[1].district == "Hassan"
        assert rows[1].taluk == "Sakleshpur"
    finally:
        db.close()


def test_privacy_threshold_and_surge_detection_and_shop_stock_match(demand_env):
    """
    Verify:
      - Exact counts < 5 generalize to '< 5' (signal_count=None)
      - 7-day vs 30-day weekly average >= 1.5x flags 'Rising Outbreak / High Demand'
      - Steady (< 1.5x) is NOT flagged as surging
      - Authenticated shop's inventory matches 'In Stock — High Local Demand' vs 'Restock Recommended'
    """
    client, SessionLocal, shop_pass, shop_headers = demand_env
    now = database.utc_now()

    db = SessionLocal()
    try:
        # Update Annapurna Agro Kendra (SHOP-KA-01, Hassan) inventory:
        # 1. Add Bordeaux Mixture IN STOCK (available_stock=12)
        db.add(
            models.ShopInventoryItem(
                seller_user_id=shop_pass.id,
                item_name="Bordeaux Mixture / Copper Oxychloride",
                category="fungicide",
                brand_or_model="Blitox 50% WP",
                unit="kg",
                selling_price_inr=620.0,
                available_stock=12,
                is_out_of_stock=False,
            )
        )
        # 2. Add Tricyclazole OUT OF STOCK (available_stock=0, is_out_of_stock=True)
        db.add(
            models.ShopInventoryItem(
                seller_user_id=shop_pass.id,
                item_name="Tricyclazole 75% WP",
                category="fungicide",
                brand_or_model="Beam 75% WP",
                unit="pack",
                selling_price_inr=340.0,
                available_stock=0,
                is_out_of_stock=True,
            )
        )
        # 3. Neem Cake is MISSING completely from shop inventory

        # A) Surging Areca Nut Koleroga in Hassan:
        # Prior 30 days: 7 signals -> weekly avg = 7 / (30/7) = 1.63/wk
        # Trailing 7 days: 6 signals -> 6 / 1.63 = 3.68x (>= 1.5x -> SURGING!)
        for i in range(7):
            db.add(
                models.AgriDemandSignal(
                    signal_source="scanner_disease",
                    crop_name="Areca Nut",
                    detected_issue_or_topic="Fruit Rot / Koleroga",
                    input_category="fungicide",
                    recommended_molecule_or_product="Bordeaux Mixture / Copper Oxychloride",
                    district="Hassan",
                    taluk="Sakleshpur",
                    created_at=now - timedelta(days=10 + i * 3),
                )
            )
        for i in range(6):
            db.add(
                models.AgriDemandSignal(
                    signal_source="scanner_disease",
                    crop_name="Areca Nut",
                    detected_issue_or_topic="Fruit Rot / Koleroga",
                    input_category="fungicide",
                    recommended_molecule_or_product="Bordeaux Mixture / Copper Oxychloride",
                    district="Hassan",
                    taluk="Sakleshpur",
                    created_at=now - timedelta(days=1 + (i % 5)),
                )
            )

        # B) Surging Paddy Leaf Blast in Hassan (out of stock in shop):
        # Prior 30 days: 0 signals; Trailing 7 days: 5 signals -> SURGING!
        for i in range(5):
            db.add(
                models.AgriDemandSignal(
                    signal_source="whatsapp_query",
                    crop_name="Paddy",
                    detected_issue_or_topic="Leaf Blast",
                    input_category="fungicide",
                    recommended_molecule_or_product="Tricyclazole 75% WP",
                    district="Hassan",
                    taluk="Arkalgud",
                    created_at=now - timedelta(days=1 + i),
                )
            )

        # C) Steady Neem Cake demand in Hassan (missing from shop):
        # Prior 30 days: 14 signals -> weekly avg = 14 / (30/7) = 3.27/wk
        # Trailing 7 days: 3 signals -> 3 / 3.27 = 0.92x (< 1.5x -> Steady Demand, AND < 5 -> generalized!)
        for i in range(14):
            db.add(
                models.AgriDemandSignal(
                    signal_source="text_search",
                    crop_name="Coconut",
                    detected_issue_or_topic="Low Soil Organic Matter",
                    input_category="manure_organic",
                    recommended_molecule_or_product="Neem Cake",
                    district="Hassan",
                    taluk="Arsikere",
                    created_at=now - timedelta(days=9 + i),
                )
            )
        for i in range(3):
            db.add(
                models.AgriDemandSignal(
                    signal_source="scanner_soil",
                    crop_name="Coconut",
                    detected_issue_or_topic="Low Soil Organic Matter",
                    input_category="manure_organic",
                    recommended_molecule_or_product="Neem Cake",
                    district="Hassan",
                    taluk="Arsikere",
                    created_at=now - timedelta(days=1 + i),
                )
            )

        # D) Low-volume cluster (< 5 signals in window) in Dharwad -> privacy generalized
        for i in range(3):
            db.add(
                models.AgriDemandSignal(
                    signal_source="scanner_disease",
                    crop_name="Chilli",
                    detected_issue_or_topic="Leaf Spot",
                    input_category="fungicide",
                    recommended_molecule_or_product="Mancozeb 75% WP",
                    district="Dharwad",
                    taluk="Hubballi",
                    created_at=now - timedelta(days=2 + i),
                )
            )

        db.commit()
    finally:
        db.close()

    # 1. Verify Dharwad privacy generalization (< 5 signals)
    res_dharwad = client.get("/api/insights/demand-radar", params={"district": "Dharwad", "days": 15})
    assert res_dharwad.status_code == 200
    dharwad_data = res_dharwad.json()
    assert dharwad_data["summary"]["total_signals"] is None
    assert dharwad_data["summary"]["total_signals_display"] == "< 5"
    assert dharwad_data["summary"]["is_total_generalized"] is True
    assert len(dharwad_data["top_crop_outbreaks"]) == 1
    assert dharwad_data["top_crop_outbreaks"][0]["signal_count"] is None
    assert dharwad_data["top_crop_outbreaks"][0]["display_count"] == "< 5"
    assert dharwad_data["top_crop_outbreaks"][0]["is_count_generalized"] is True

    # 2. Verify Hassan surge detection + privacy + authenticated shop stock-match
    res_hassan = client.get(
        "/api/insights/demand-radar",
        params={"district": "Hassan", "days": 15},
        headers=shop_headers,
    )
    assert res_hassan.status_code == 200
    data = res_hassan.json()
    assert data["district"] == "Hassan"
    assert data["shop_authenticated"] is True
    assert data["summary"]["surging_outbreaks_count"] == 2

    outbreaks = {
        (o["crop_name"], o["detected_issue_or_topic"]): o
        for o in data["top_crop_outbreaks"]
    }

    koleroga = outbreaks[("Areca Nut", "Fruit Rot / Koleroga")]
    assert koleroga["is_surging"] is True
    assert koleroga["surge_status"] == "Rising Outbreak / High Demand"
    assert koleroga["growth_multiplier"] >= 1.5
    assert koleroga["trailing_7d_count"] == 6
    assert koleroga["is_count_generalized"] is False

    blast = outbreaks[("Paddy", "Leaf Blast")]
    assert blast["is_surging"] is True
    assert blast["surge_status"] == "Rising Outbreak / High Demand"
    assert blast["trailing_7d_count"] == 5

    organic = outbreaks[("Coconut", "Low Soil Organic Matter")]
    assert organic["is_surging"] is False
    assert organic["surge_status"] == "Steady Demand"
    assert organic["trailing_7d_count"] is None
    assert organic["trailing_7d_display"] == "< 5"

    # 3. Verify Stock-Match Opportunity statuses
    stock_by_mol = {
        r["recommended_molecule_or_product"]: r
        for r in data["stock_recommendations"]
    }
    bordeaux_rec = stock_by_mol["Bordeaux Mixture / Copper Oxychloride"]
    assert bordeaux_rec["stock_status"] == "in_stock"
    assert bordeaux_rec["recommendation_label"] == "In Stock — High Local Demand"
    assert bordeaux_rec["matched_inventory_items"][0]["available_stock"] == 12

    tricyclazole_rec = stock_by_mol["Tricyclazole 75% WP"]
    assert tricyclazole_rec["stock_status"] == "out_of_stock"
    assert tricyclazole_rec["recommendation_label"] == "Restock Recommended"

    neem_cake_rec = stock_by_mol["Neem Cake"]
    assert neem_cake_rec["stock_status"] == "missing"
    assert neem_cake_rec["recommendation_label"] == "Restock Recommended"

    # 4. Unauthenticated request still returns radar insights without leaking shop stock
    res_public = client.get("/api/insights/demand-radar", params={"district": "Hassan", "days": 15})
    assert res_public.status_code == 200
    pub_data = res_public.json()
    assert pub_data["shop_authenticated"] is False
    assert pub_data["shop_inventory_count"] == 0


def test_voice_audio_crop_scan_and_whatsapp_webhook_capture(demand_env, monkeypatch):
    """Verify voice audio (/api/voice/query), crop-mode scan, and Meta /api/whatsapp/webhook signal capture."""
    client, SessionLocal, _, _ = demand_env

    # 1. Crop-mode scan recommending fertilizer
    crop_payload = {
        "confidence_score": 0.91,
        "is_clear_image": True,
        "category": "crop",
        "identified_subject": "Coconut",
        "detected_crop": "Coconut",
        "recommended_fertilizers": "Apply NPK 19:19:19 with Boron",
        "summary": "Healthy coconut palm; maintain balanced NPK nutrition.",
        "action_steps": ["Apply recommended fertilizer around basin"],
        "safety_and_weather_notes": ["Irrigate after application"],
    }
    _patch_gemini_scan(monkeypatch, crop_payload)
    r_crop = client.post(
        "/api/scan",
        files=_dummy_upload(),
        data={"mode": "crop", "language": "en-IN", "location_name": "Tiptur, Tumakuru"},
    )
    assert r_crop.status_code == 200

    # 2. Voice audio query (/api/voice/query) -> voice_search
    async def fake_voice_audio(**kwargs):
        return {
            "transcript": "Need Neem Cake for Areca Nut root health",
            "response": "Apply Neem Cake at 2 kg per Areca Nut palm.",
            "reply_text": "Apply Neem Cake at 2 kg per Areca Nut palm.",
            "language": "en-IN",
            "location": {"latitude": 13.9, "longitude": 75.5, "location_name": "Sagara, Shivamogga"},
            "status": "live",
            "success_rate_cards": [],
        }

    monkeypatch.setattr(voice, "process_voice_or_text", fake_voice_audio)
    r_voice = client.post(
        "/api/voice/query",
        files={"audio": ("voice.webm", io.BytesIO(b"RIFF" + b"0" * 2048), "audio/webm")},
        data={"language": "en-IN", "browser_transcript": "Need Neem Cake for Areca Nut", "location_name": "Sagara, Shivamogga"},
    )
    assert r_voice.status_code == 200

    # 3. Meta WhatsApp Cloud API incoming webhook (/api/whatsapp/webhook)
    db = SessionLocal()
    try:
        db.add(
            models.UserLocation(
                user_id="919876500002",
                phone_number="919876500002",
                latitude=14.4644,
                longitude=75.9218,
                district="Davanagere",
                state="Karnataka",
                location_name="Channagiri, Davanagere, Karnataka",
                language_code="en-IN",
                whatsapp_onboarding_step="completed",
            )
        )
        db.commit()
    finally:
        db.close()

    monkeypatch.setenv("WHATSAPP_APP_SECRET", "")
    monkeypatch.setattr(config, "WHATSAPP_APP_SECRET", "")
    monkeypatch.setattr(whatsapp_bot, "_deliver_text", AsyncMock(return_value={"dry_run": True}))

    webhook_body = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "id": "wamid.demand_test_001",
                                    "from": "919876500002",
                                    "type": "text",
                                    "text": {"body": "Need Neem Cake for Areca Nut"},
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }
    r_hook = client.post("/api/whatsapp/webhook", json=webhook_body)
    assert r_hook.status_code == 200
    assert r_hook.json()["status"] == "received"

    db = SessionLocal()
    try:
        rows = db.query(models.AgriDemandSignal).order_by(models.AgriDemandSignal.id.asc()).all()
        assert len(rows) == 3

        assert rows[0].crop_name == "Coconut"
        assert rows[0].district == "Tumakuru"
        assert rows[0].taluk == "Tiptur"
        assert rows[0].input_category == "fertilizer"

        assert rows[1].signal_source == "voice_search"
        assert rows[1].crop_name == "Areca Nut"
        assert rows[1].input_category == "manure_organic"
        assert rows[1].recommended_molecule_or_product == "Neem Cake"
        assert rows[1].district == "Shivamogga"
        assert rows[1].taluk == "Sagara"

        assert rows[2].signal_source == "whatsapp_query"
        assert rows[2].crop_name == "Areca Nut"
        assert rows[2].input_category == "manure_organic"
        assert rows[2].recommended_molecule_or_product == "Neem Cake"
        assert rows[2].district == "Davanagere"
        assert rows[2].taluk == "Channagiri"
    finally:
        db.close()
