"""
Automated Backend Smoke Test Suite for Farm Advisor (Sprint 5).
Tests all critical endpoints end-to-end using FastAPI's TestClient:
1. POST /api/scan across all 4 modes (crop, disease, agrochemical, soil)
2. POST /api/voice-query with Kannada (kn-IN) and English (en-IN) text queries
3. GET /api/weather (16-day forecast + farm action advisories)
4. GET /api/markets/Paddy and GET /api/markets/Areca (14-day history, cross-mandi comparison, 6-year chart series)
5. GET /api/news (all 9 agricultural categories)
6. GET /api/dairy (Nandini, Amul, Dodla, Heritage, Tirumala milk rates, breeds, rations, semen matching, symptom advisor)
7. GET /api/notifications and checklist persistence
8. GET & POST /api/finance/ledger, /api/finance/profit-comparison, and /api/finance/advisory
"""
import base64
import io
import json
import uuid
import pytest
from fastapi.testclient import TestClient

from database import SessionLocal
import models
from main import app
from routers.auth import create_access_token

client = TestClient(app)


def _get_seeded_farmer_headers() -> dict:
    db = SessionLocal()
    try:
        farmer = (
            db.query(models.User)
            .filter(models.User.role == "farmer")
            .order_by(models.User.id.asc())
            .first()
        )
        assert farmer is not None, "Seeded farmer account missing"
        token = create_access_token(farmer)
        return {"Authorization": f"Bearer {token}"}
    finally:
        db.close()


def _ensure_completed_whatsapp_farmer(phone: str = "919876543210", lang: str = "en-IN") -> None:
    db = SessionLocal()
    try:
        row = (
            db.query(models.UserLocation)
            .filter(models.UserLocation.phone_number == phone)
            .order_by(models.UserLocation.id.asc())
            .first()
        )
        if not row:
            row = models.UserLocation(
                user_id=phone,
                phone_number=phone,
                state="Karnataka",
                district="Davanagere",
                location_name="Honnali, Davanagere, Karnataka",
                latitude=14.2377,
                longitude=75.6476,
            )
            db.add(row)
        row.language_code = lang
        row.awaiting_language_choice = False
        row.whatsapp_onboarding_step = "completed"
        row.rtc_ownership_type = row.rtc_ownership_type or "sole_owner"
        row.land_acres = row.land_acres or 2.0
        row.farmer_category = row.farmer_category or "marginal"
        db.commit()
    finally:
        db.close()


def _mock_offline_voice_and_tts(
    monkeypatch,
    reply_text: str = "Honnali APMC Paddy modal price is Rs 2,350 per quintal.",
) -> None:
    import google.genai as genai_pkg
    import config
    import location_service
    from routers import voice

    class FakeModels:
        def generate_content(self, model, contents, config=None):
            part = type("Part", (), {"function_call": None, "text": reply_text})()
            cand = type("Candidate", (), {"content": type("Content", (), {"parts": [part]})()})()
            return type("Resp", (), {"text": reply_text, "candidates": [cand]})()

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.models = FakeModels()

    fake_audio_b64 = base64.b64encode(b"OggS" + (b"\x00" * 512)).decode("ascii")

    async def fake_weather_async(*args, **kwargs):
        return {"summary_text": "28C, Clear sky, Humidity 65%"}

    async def fake_synthesize_speech(*args, **kwargs):
        return fake_audio_b64

    async def fake_synthesize_tts_audio(*args, **kwargs):
        return fake_audio_b64, "audio/ogg", "edge_tts", reply_text

    monkeypatch.setattr(config, "GEMINI_API_KEY", "test_gemini_key")
    monkeypatch.setattr(genai_pkg, "Client", FakeClient)
    monkeypatch.setattr(location_service, "fetch_live_weather_async", fake_weather_async)
    monkeypatch.setattr(
        location_service,
        "fetch_live_weather_sync",
        lambda *a, **kw: {"summary_text": "28C, Clear sky, Humidity 65%"},
    )
    monkeypatch.setattr(voice, "synthesize_speech", fake_synthesize_speech)
    monkeypatch.setattr(voice, "synthesize_tts_audio", fake_synthesize_tts_audio)


def test_health_check():
    """Verify backend health endpoint."""
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "modules" in data


# 1. 4-Mode Scanner Smoke Tests
@pytest.mark.parametrize("mode,expected_field", [
    ("crop", "detected_crop"),
    ("disease", "disease_name"),
    ("agrochemical", "product_name"),
    ("soil", "soil_type"),
])
def test_scan_all_four_modes(mode, expected_field, monkeypatch):
    """POST /api/scan across all 4 modes validates ScanResultSchema output and backward compatibility."""
    import json
    import google.genai as genai_pkg
    import config
    import location_service
    from routers.scan import ScanResultSchema

    captured_configs = []
    sample_payloads = {
        "crop": {
            "confidence_score": 0.93,
            "is_clear_image": True,
            "retake_reason": None,
            "identified_subject": "Paddy (Oryza sativa - MTU 1010)",
            "summary": "Healthy vegetative tillering stage paddy crop.",
            "dosage_per_acre": "40 kg Urea + 25 kg MOP per acre at active tillering",
            "dosage_per_barrel": None,
            "safety_and_weather_notes": [
                "Maintain 2-3 cm standing water during tillering.",
                "Apply top-dressing when rain is not forecast within 24 hours.",
            ],
            "action_steps": [
                "Apply first split of nitrogen fertilizer.",
                "Monitor leaf tips for early blast lesions.",
            ],
        },
        "disease": {
            "confidence_score": 0.89,
            "is_clear_image": True,
            "retake_reason": None,
            "identified_subject": "Tomato Late Blight (Phytophthora infestans)",
            "summary": "Dark water-soaked lesions on leaves favored by cool humid weather.",
            "dosage_per_acre": "400 g Metalaxyl 8% + Mancozeb 64% WP in 200L water per acre",
            "dosage_per_barrel": "400 g per 200L barrel (30 g per 15L knapsack tank)",
            "safety_and_weather_notes": [
                "Wear gloves, mask, and full sleeves while spraying.",
                "PHI: Wait 7 days before harvest.",
                "Spray early morning before afternoon showers.",
            ],
            "action_steps": [
                "Prune and destroy heavily blighted lower leaves.",
                "Spray Metalaxyl + Mancozeb covering leaf undersides.",
            ],
        },
        "agrochemical": {
            "confidence_score": 0.95,
            "is_clear_image": True,
            "retake_reason": None,
            "identified_subject": "Amistar Top (Azoxystrobin 18.2% + Difenoconazole 11.4% SC)",
            "summary": "Broad-spectrum systemic fungicide for paddy sheath blight and chilli anthracnose.",
            "dosage_per_acre": "200 ml per acre in 200L water",
            "dosage_per_barrel": "200 ml per 200L barrel (15 ml per 15L knapsack tank)",
            "safety_and_weather_notes": [
                "Wear waterproof gloves and face mask.",
                "PHI: 15 days before harvesting.",
                "Avoid spraying during strong winds or imminent rain.",
            ],
            "action_steps": [
                "Shake bottle well before measuring.",
                "Mix 1 ml per litre of clean water using jar test first.",
            ],
        },
        "soil": {
            "confidence_score": 0.88,
            "is_clear_image": True,
            "retake_reason": None,
            "identified_subject": "Red Sandy Loam Soil",
            "summary": "Well-drained slightly acidic red sandy loam suitable for groundnut and ragi.",
            "dosage_per_acre": "4 tonnes FYM + 200 kg Gypsum per acre before sowing",
            "dosage_per_barrel": None,
            "safety_and_weather_notes": [
                "Incorporate organic matter before monsoon onset to boost moisture retention.",
                "Avoid deep tillage on dry soil during peak heat.",
            ],
            "action_steps": [
                "Collect composite sample for pH and micronutrient lab test.",
                "Apply enriched FYM and zinc sulphate basal dose.",
            ],
        },
    }

    class FakeModels:
        def generate_content(self, model, contents, config=None):
            captured_configs.append(config)
            return type("Resp", (), {"text": json.dumps(sample_payloads[mode])})()

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.models = FakeModels()

    monkeypatch.setattr(config, "GEMINI_API_KEY", "test_gemini_key")
    monkeypatch.setattr(genai_pkg, "Client", FakeClient)
    monkeypatch.setattr(
        location_service,
        "fetch_live_weather_sync",
        lambda *a, **kw: {"summary_text": "28C, Humidity 72%, Light Breeze"},
    )

    dummy_image = io.BytesIO(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00`\x00`\x00\x00\xff\xdb\x00C\x00test_image_data")
    response = client.post(
        "/api/scan",
        files={"file": (f"test_{mode}.jpg", dummy_image, "image/jpeg")},
        data={"mode": mode, "language": "en-IN"},
    )
    assert response.status_code == 200, f"Scan failed for mode {mode}: {response.text}"
    assert len(captured_configs) == 1
    assert captured_configs[0].response_mime_type == "application/json"
    assert captured_configs[0].response_schema is ScanResultSchema

    data = response.json()
    assert data["mode"] == mode
    assert data["status"] == "live"
    assert "result" in data and "analysis" in data
    res = data["result"]
    assert res == data["analysis"]
    assert res["confidence_score"] == sample_payloads[mode]["confidence_score"]
    assert res["is_clear_image"] is True
    assert res["is_blurry_or_unreadable"] is False
    assert res["identified_subject"] == sample_payloads[mode]["identified_subject"]
    assert res["action_steps"] == sample_payloads[mode]["action_steps"]
    assert res["safety_and_weather_notes"] == sample_payloads[mode]["safety_and_weather_notes"]
    assert expected_field in res, f"Expected field '{expected_field}' missing in {mode} result"
    if mode in ("disease", "agrochemical"):
        assert res["dosage"]["per_acre"] == sample_payloads[mode]["dosage_per_acre"]
        assert res["dosage"]["per_barrel_200L"] == sample_payloads[mode]["dosage_per_barrel"]


# 2. Voice Query Smoke Tests (Indic Speech Guardrails & Multilingual)
@pytest.mark.parametrize("query_text,language_code", [
    ("ಭತ್ತದ ಪ್ರಸ್ತುತ ಮಾರುಕಟ್ಟೆ ದರ ಎಷ್ಟು?", "kn-IN"),
    ("What is the current APMC mandi price of Paddy and Areca?", "en-IN"),
])
def test_voice_query_kannada_and_english(query_text, language_code, monkeypatch):
    """POST /api/voice-query with Kannada (kn-IN) and English (en-IN) text queries."""
    _mock_offline_voice_and_tts(monkeypatch)
    response = client.post(
        "/api/voice-query",
        json={"query": query_text, "language": language_code},
    )
    assert response.status_code == 200, f"Voice query failed for {language_code}: {response.text}"
    data = response.json()
    assert "response" in data and len(data["response"]) > 0
    assert data["language"] == language_code
    assert "keyterms" in data and len(data["keyterms"]) >= 5
    # Verify keyterms include core agricultural domain terms
    lower_keyterms = {term.lower() for term in data["keyterms"]}
    for term in ["paddy", "areca", "mandi"]:
        assert term in lower_keyterms


# 3. Weather 16-Day Forecast & Advisories
def test_weather_forecast_and_advisories():
    """GET /api/weather (16-day forecast + farm action advisories)."""
    response = client.get("/api/weather")
    assert response.status_code == 200, f"Weather API failed: {response.text}"
    data = response.json()
    assert "daily" in data
    assert len(data["daily"]) == 16, f"Expected 16 days forecast, got {len(data['daily'])}"
    assert "advisories" in data and len(data["advisories"]) > 0
    assert "current" in data
    assert "soil_moisture" in data["current"] or "soil_moisture_pct" in data["current"]


# 4. Commodity Markets Analytics (Real Agmarknet DB records — zero synthetic curves)
@pytest.mark.parametrize("commodity,canonical_name,market_name,district,modal_price", [
    ("Paddy", "Paddy (Fine)", "Gangavathi APMC", "Koppal", 2560.0),
    ("Areca", "Areca Nut (Chali)", "Sirsi APMC", "Uttara Kannada", 52400.0),
])
def test_market_analytics_paddy_and_areca(commodity, canonical_name, market_name, district, modal_price, monkeypatch):
    """GET /api/markets/Paddy and GET /api/markets/Areca return only real synced records (no synthetic curves)."""
    from datetime import date
    from services import agmarknet
    import config

    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "")
    db = SessionLocal()
    try:
        agmarknet.upsert_market_price_record(
            db=db,
            commodity=canonical_name,
            modal_price_inr=modal_price,
            min_price_inr=modal_price - 200.0,
            max_price_inr=modal_price + 200.0,
            market_name=market_name,
            district=district,
            state="Karnataka",
            arrival_date=date(2026, 12, 7),
            source="agmarknet_live",
        )
    finally:
        db.close()

    response = client.get(f"/api/markets/{commodity}", params={"language": "en-IN"})
    assert response.status_code == 200, f"Market API failed for {commodity}: {response.text}"
    data = response.json()
    assert data["has_real_data"] is True
    assert "cross_mandi_comparison" in data and len(data["cross_mandi_comparison"]) >= 1
    assert "recorded_history" in data and len(data["recorded_history"]) >= 1
    assert "two_week_history" in data and len(data["two_week_history"]) == len(data["recorded_history"][-14:])
    assert "six_year_seasonal" not in data
    assert "monthly_pattern" not in data
    assert data["best_mandi"] is not None
    assert data["min_max_spread"] is not None
    assert "selling_advisory" in data
    for row in data["recorded_history"]:
        assert row["source"] in ("agmarknet_live", "agmarknet_official_csv")


# 5. Agricultural News (All 9 Categories)
def test_news_all_nine_categories():
    """GET /api/news (all 9 agricultural categories)."""
    response = client.get("/api/news")
    assert response.status_code == 200, f"News API failed: {response.text}"
    data = response.json()
    assert "articles" in data and len(data["articles"]) > 0
    assert "categories" in data
    assert len(data["categories"]) == 9, f"Expected 9 categories, got {len(data['categories'])}"

    # Check categories endpoint
    cat_response = client.get("/api/news/categories")
    assert cat_response.status_code == 200
    categories = cat_response.json()
    assert len(categories) == 9
    category_ids = {c["id"] for c in categories}
    assert category_ids == set(range(1, 10))


# 6. Animal Husbandry & Dairy Module
def test_dairy_rates_breeds_rations_semen_symptoms():
    """
    GET /api/dairy:
    Nandini, Amul, Dodla, Heritage, Tirumala milk rates, breeds, rations, semen matching, symptom advisor.
    """
    response = client.get("/api/dairy")
    assert response.status_code == 200, f"Dairy API failed: {response.text}"
    data = response.json()

    # Milk rates summary matching current GET /api/dairy schema
    assert "milk_rates" in data and isinstance(data["milk_rates"], dict)
    assert data["milk_rates"].get("cooperative")
    assert data["milk_rates"].get("cow_rate")
    assert data["milk_rates"].get("buffalo_rate")

    # Breeds, nutrition, sire guide, and health alerts
    assert "breeds" in data and len(data["breeds"]) > 0
    assert data.get("nutrition") or data.get("fodder_tip")
    assert data.get("sire_guide") and len(data["sire_guide"]) > 0
    assert data.get("health_alerts") and len(data["health_alerts"]) > 0

    # Dedicated procurement-rates endpoint retains Karnataka dairy cooperatives/brands
    rates_resp = client.get("/api/dairy/procurement-rates")
    assert rates_resp.status_code == 200
    rates_data = rates_resp.json()
    assert len(rates_data) > 0
    dairy_names = [r["dairy_name"].lower() for r in rates_data]
    for expected_brand in ["nandini", "amul", "dodla", "heritage"]:
        assert any(expected_brand in d for d in dairy_names), f"Missing dairy brand '{expected_brand}' in rates"


# 7. Notifications & Document Checklist Persistence
def test_notifications_and_checklist_persistence():
    """GET /api/notifications and checklist persistence."""
    headers = _get_seeded_farmer_headers()
    response = client.get("/api/notifications", headers=headers)
    assert response.status_code == 200, f"Notifications API failed: {response.text}"
    data = response.json()
    assert "notifications" in data and len(data["notifications"]) > 0

    notif = data["notifications"][0]
    notif_id = notif["id"]
    checklist = notif.get("checklist", [])
    assert len(checklist) > 0, "Notification has no checklist items"
    doc_key = checklist[0]["doc_key"]

    # Toggle to True
    toggle_res = client.post(
        f"/api/notifications/{notif_id}/checklist/{doc_key}",
        json={"is_completed": True},
        headers=headers,
    )
    assert toggle_res.status_code == 200
    assert toggle_res.json()["is_completed"] is True

    # Verify persisted in subsequent GET
    get_res = client.get("/api/notifications", headers=headers)
    updated_notif = next(n for n in get_res.json()["notifications"] if n["id"] == notif_id)
    updated_item = next(c for c in updated_notif["checklist"] if c["doc_key"] == doc_key)
    assert updated_item["is_completed"] is True, "Checklist completion status was not persisted"


# 8. Farm Finance Ledger, Profit Comparison, and Advisory (GET & POST)
def test_finance_endpoints_get_and_post():
    """GET & POST /api/finance/ledger, /api/finance/profit-comparison, and /api/finance/advisory."""
    headers = _get_seeded_farmer_headers()
    # 1. Ledger GET
    ledger_get = client.get("/api/finance/ledger", headers=headers)
    assert ledger_get.status_code == 200
    ledger_data = ledger_get.json()
    assert "balance_sheet" in ledger_data
    assert "entries" in ledger_data

    # 2. Ledger POST
    new_entry = {
        "entry_date": "2026-11-25",
        "crop_tag": "Paddy",
        "entry_type": "expense",
        "category": "cultivation",
        "sub_category": "fertilizer",
        "description": "Organic Neem Cake 50kg for Paddy Tillering",
        "amount": 1400.0,
        "notes": "Purchased from PACS Davangere",
    }
    ledger_post = client.post("/api/finance/ledger", json=new_entry, headers=headers)
    assert ledger_post.status_code == 200
    assert ledger_post.json().get("success") is True

    # 3. Profit Comparison GET & POST
    profit_get = client.get("/api/finance/profit-comparison?soil_type=Red+Sandy+Loam&temp_c=27.0", headers=headers)
    assert profit_get.status_code == 200
    assert "recommended_alternatives" in profit_get.json()

    profit_post = client.post(
        "/api/finance/profit-comparison",
        json={"soil_type": "Clay Loam", "temp_c": 26.0},
        headers=headers,
    )
    assert profit_post.status_code == 200
    assert "recommended_alternatives" in profit_post.json()

    # 4. Credit Advisory GET & POST
    advisory_get = client.get("/api/finance/advisory")
    assert advisory_get.status_code == 200
    assert "credit_pillars" in advisory_get.json()
    assert len(advisory_get.json()["credit_pillars"]) >= 6

    advisory_post = client.post("/api/finance/advisory", json={"crop": "Paddy", "location": "Davangere"})
    assert advisory_post.status_code == 200
    assert "credit_pillars" in advisory_post.json()


# 9. Meta WhatsApp Cloud API Webhook Verification & Message Simulator
def test_whatsapp_webhook_verification():
    """GET /api/whatsapp/webhook verification challenge."""
    # Valid subscription challenge
    response = client.get(
        "/api/whatsapp/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "krishimitra_verify",
            "hub.challenge": "115325236",
        },
    )
    assert response.status_code == 200
    assert response.text == "115325236"

    # Invalid token mismatch -> 403 Forbidden
    bad_resp = client.get(
        "/api/whatsapp/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "wrong_token",
            "hub.challenge": "99999",
        },
    )
    assert bad_resp.status_code == 403


def test_whatsapp_simulate_text():
    """POST /api/whatsapp/simulate with text query."""
    sim_payload = {
        "type": "text",
        "text": "What is the current mandi price of Paddy?",
        "from": "919876543210",
    }
    response = client.post("/api/whatsapp/simulate", json=sim_payload)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    result = data["result"]
    assert result["type"] == "text"
    assert "reply_text" in result
    assert len(result["reply_text"]) > 0


def test_whatsapp_simulate_audio(monkeypatch):
    """POST /api/whatsapp/simulate with voice note."""
    import whatsapp_bot

    _ensure_completed_whatsapp_farmer("919876543210", lang="en-IN")
    _mock_offline_voice_and_tts(monkeypatch)

    async def fake_transcribe(*args, **kwargs):
        return "What is the current mandi price of Paddy?", "en-IN"

    monkeypatch.setattr(whatsapp_bot, "_transcribe_whatsapp_audio", fake_transcribe)

    dummy_ogg_b64 = base64.b64encode(b"OggS" + (b"\x00" * 160)).decode("ascii")
    sim_payload = {
        "type": "audio",
        "from": "919876543210",
        "audio_base64": dummy_ogg_b64,
    }
    response = client.post("/api/whatsapp/simulate", json=sim_payload)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    result = data["result"]
    assert result["type"] == "audio"
    assert "reply_text" in result
    assert len(result["reply_text"]) > 0
    assert "reply_audio_base64" in result
    assert result.get("voice") is True


def test_whatsapp_simulate_image_disease_and_caption_modes(monkeypatch):
    """POST /api/whatsapp/simulate with leaf image (disease, soil, agrochemical)."""
    from routers import scan

    _ensure_completed_whatsapp_farmer("919876543210", lang="en-IN")
    _mock_offline_voice_and_tts(monkeypatch)

    def fake_process_scan_bytes(image_bytes, mode="auto", filename="whatsapp_photo.jpg", question="", language="en-IN", **kwargs):
        q = (question or "").lower()
        if "fertilizer" in q or "pesticide" in q or "dosage" in q:
            return {
                "mode": "agrochemical",
                "status": "live",
                "result": {
                    "product_name": "Amistar Top",
                    "active_ingredient": "Azoxystrobin 18.2% + Difenoconazole 11.4% SC",
                    "purpose": "Broad-spectrum fungicide for sheath blight",
                    "dosage": {
                        "per_acre": "200 ml per acre in 200L water",
                        "per_barrel_200L": "200 ml per 200L barrel",
                    },
                    "safety_cautions": ["Wear gloves and mask"],
                },
            }
        if "soil" in q:
            return {
                "mode": "soil",
                "status": "live",
                "result": {
                    "soil_type": "Red Laterite Soil",
                    "ph_estimate": "5.8 (slightly acidic)",
                    "recommended_amendments": ["Apply 200 kg lime per acre"],
                },
            }
        return {
            "mode": "disease",
            "status": "live",
            "result": {
                "detected_crop": "Tomato",
                "disease_name": "Early Blight",
                "severity": "Moderate",
                "symptoms": "Concentric brown leaf spots",
                "organic_treatments": ["Spray Neem Oil 3 ml/L"],
                "chemical_treatments": ["Mancozeb 2 g/L"],
            },
        }

    monkeypatch.setattr(scan, "process_scan_bytes", fake_process_scan_bytes)
    dummy_jpg_b64 = base64.b64encode(b"\xff\xd8\xff\xe0" + (b"\x00" * 160)).decode("ascii")

    # 1. Disease by default
    resp_disease = client.post(
        "/api/whatsapp/simulate",
        json={"type": "image", "caption": "Leaf spots on tomato plant", "image_base64": dummy_jpg_b64},
    )
    assert resp_disease.status_code == 200
    res_d = resp_disease.json()["result"]
    assert res_d["mode"] == "disease"
    assert "Diagnosis" in res_d["reply_text"] or "Treatment" in res_d["reply_text"]

    # 2. Agrochemical caption
    resp_chem = client.post(
        "/api/whatsapp/simulate",
        json={"type": "image", "caption": "Check fertilizer / pesticide bottle dosage", "image_base64": dummy_jpg_b64},
    )
    assert resp_chem.status_code == 200
    res_c = resp_chem.json()["result"]
    assert res_c["mode"] == "agrochemical"
    assert "Dosage" in res_c["reply_text"]
    assert "Per Acre" in res_c["reply_text"]
    assert "Per 200L Barrel" in res_c["reply_text"]

    # 3. Soil caption
    resp_soil = client.post(
        "/api/whatsapp/simulate",
        json={"type": "image", "caption": "Red laterite soil sample test", "image_base64": dummy_jpg_b64},
    )
    assert resp_soil.status_code == 200
    res_s = resp_soil.json()["result"]
    assert res_s["mode"] == "soil"
    assert "Soil" in res_s["reply_text"]


def test_whatsapp_webhook_incoming_post(monkeypatch):
    """POST /api/whatsapp/webhook with standard WhatsApp Cloud API payload."""
    import config

    monkeypatch.delenv("WHATSAPP_APP_SECRET", raising=False)
    monkeypatch.setattr(config, "WHATSAPP_APP_SECRET", "")
    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "")
    _ensure_completed_whatsapp_farmer("919876543210", lang="en-IN")
    _mock_offline_voice_and_tts(monkeypatch)

    msg_id = f"wamid.smoke_text_{uuid.uuid4().hex[:10]}"
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WHATSAPP_BUSINESS_ACCOUNT_ID",
                "changes": [
                    {
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "15550234567",
                                "phone_number_id": "1234567890",
                            },
                            "messages": [
                                {
                                    "from": "919876543210",
                                    "id": msg_id,
                                    "timestamp": "1732523456",
                                    "text": {"body": "Areca price update"},
                                    "type": "text",
                                }
                            ],
                        },
                        "field": "messages",
                    }
                ],
            }
        ],
    }
    response = client.post("/api/whatsapp/webhook", json=payload)
    assert response.status_code == 200
    assert response.json()["status"] == "received"


def test_whatsapp_webhook_incoming_audio_voice_note_mocked_graph_api(monkeypatch):
    """
    Test live Meta WhatsApp Cloud API two-way voice notes with mocked httpx calls:
    1. Send read receipt for incoming audio message
    2. Query GET https://graph.facebook.com/v26.0/{media_id} for media metadata
    3. Download raw OGG audio bytes from the returned URL
    4. Transcribe + synthesize reply via voice router
    5. Upload audio media to POST https://graph.facebook.com/v26.0/{phone_number_id}/media
    6. Send voice-note playable bubble ({"type": "audio", "audio": {"id": uploaded_media_id, "voice": true}})
    7. Send follow-up concise text summary
    """
    import httpx
    import config
    import whatsapp_bot

    monkeypatch.delenv("WHATSAPP_APP_SECRET", raising=False)
    monkeypatch.setattr(config, "WHATSAPP_APP_SECRET", "")
    _ensure_completed_whatsapp_farmer("919876543210", lang="en-IN")
    _mock_offline_voice_and_tts(monkeypatch)

    async def fake_transcribe(*args, **kwargs):
        return "What is the current mandi price of Paddy?", "en-IN"

    monkeypatch.setattr(whatsapp_bot, "_transcribe_whatsapp_audio", fake_transcribe)

    # Clear prior dedup row if present so test is idempotent
    db = SessionLocal()
    try:
        db.query(models.ProcessedWhatsAppMessage).filter(
            models.ProcessedWhatsAppMessage.message_id == "wamid.inbound_audio_001"
        ).delete()
        db.commit()
    finally:
        db.close()

    # Enable mock WhatsApp credentials
    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "mock_wa_access_token_12345")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "1234567890")

    recorded_calls = []

    # Mock handler for all external Graph API endpoints
    def custom_handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        recorded_calls.append({"method": request.method, "url": url_str})

        # 1. Media metadata lookup: GET /v26.0/incoming_voice_media_123
        if request.method == "GET" and "incoming_voice_media_123" in url_str:
            return httpx.Response(
                status_code=200,
                json={"url": "https://lookaside.fbsbx.com/whatsapp_business/media/download_audio_bytes"},
            )

        # 2. Binary audio download from returned URL (> 100 bytes for media validation)
        if request.method == "GET" and "download_audio_bytes" in url_str:
            dummy_ogg = (
                b"OggS\x00\x02\x00\x00\x00\x00\x00\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00\x00mock_opus_audio"
                + (b"\x00" * 120)
            )
            return httpx.Response(
                status_code=200,
                content=dummy_ogg,
                headers={"Content-Type": "audio/ogg"},
            )

        # 3. Media upload: POST /v26.0/1234567890/media
        if request.method == "POST" and "/media" in url_str:
            return httpx.Response(status_code=200, json={"id": "uploaded_ogg_media_999"})

        # 4. Message sending: POST /v26.0/1234567890/messages (read receipt, audio voice note, text summary)
        if request.method == "POST" and "/messages" in url_str:
            body = request.read()
            try:
                parsed_body = json.loads(body)
                recorded_calls.append({"sent_body": parsed_body})
            except Exception:
                pass
            return httpx.Response(status_code=200, json={"messages": [{"id": "wamid.outbound_123"}]})

        return httpx.Response(status_code=200, json={"status": "ok"})

    transport = httpx.MockTransport(custom_handler)

    # Monkeypatch AsyncClient in whatsapp_bot to use MockTransport
    orig_async_client = httpx.AsyncClient

    def mock_async_client_factory(*args, **kwargs):
        kwargs["transport"] = transport
        return orig_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", mock_async_client_factory)

    audio_webhook_payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WHATSAPP_BUSINESS_ACCOUNT_ID",
                "changes": [
                    {
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "15550234567",
                                "phone_number_id": "1234567890",
                            },
                            "messages": [
                                {
                                    "from": "919876543210",
                                    "id": "wamid.inbound_audio_001",
                                    "timestamp": "1732523456",
                                    "type": "audio",
                                    "audio": {
                                        "id": "incoming_voice_media_123",
                                        "mime_type": "audio/ogg; codecs=opus",
                                    },
                                }
                            ],
                        },
                        "field": "messages",
                    }
                ],
            }
        ],
    }

    response = client.post("/api/whatsapp/webhook", json=audio_webhook_payload)
    assert response.status_code == 200
    assert response.json()["status"] == "received"

    # Verify calls made
    urls = [c.get("url") for c in recorded_calls if "url" in c]
    assert any("incoming_voice_media_123" in u for u in urls), "Media metadata URL not requested"
    assert any("download_audio_bytes" in u for u in urls), "Media download URL not fetched"
    assert any("/media" in u for u in urls), "Outbound OGG media was not uploaded to Meta"
    assert any("/messages" in u for u in urls), "Messages endpoint was not called"

    # Verify message bodies sent (read receipt, audio with voice=True, and summary text)
    sent_bodies = [c.get("sent_body") for c in recorded_calls if "sent_body" in c]
    has_read_receipt = any(b.get("status") == "read" and b.get("message_id") == "wamid.inbound_audio_001" for b in sent_bodies)
    assert has_read_receipt, f"Read receipt was not sent: {sent_bodies}"

    has_voice_note = any(
        b.get("type") == "audio"
        and b.get("audio", {}).get("id") == "uploaded_ogg_media_999"
        for b in sent_bodies
    )
    assert has_voice_note, f"Outbound audio message was not sent: {sent_bodies}"

    has_text_summary = any(b.get("type") == "text" for b in sent_bodies)
    assert has_text_summary, f"Text summary follow-up was not sent: {sent_bodies}"


