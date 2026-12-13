"""
Sprint 2 Verification Suite:
1. RTC (Pahani) Landholding API (GET/PUT /api/profile/landholding), Gemini Vision OCR
   (/api/profile/landholding/extract-rtc), and dynamic /api/schemes/eligible recalculation.
2. WhatsApp 3-step RTC Onboarding State Machine (IDLE -> AWAITING_LOCATION -> AWAITING_LANDHOLDING
   -> AWAITING_CROPS -> COMPLETED) and profile-filtered daily scheme dispatch (/api/alerts/dispatch-daily).
3. Closed-loop telemetry: Vision/Voice -> anonymized AgriDemandSignal -> Demand Radar
   (Hassan, Karnataka regional fix, rising_outbreaks_7d, restock_recommended, in_stock_high_demand,
   <5 k-anonymity) + GET /api/shops/match-for-scan.
4. Automated Agmarknet 2.0 daily delta ingestion (POST /api/markets/sync-daily):
   district & APMC alias normalization, non-positive/inverted price rejection,
   rolling IQR/MAD outlier quarantine, idempotent upsert, and stale warning clearance.
5. Idempotent Alembic migration verification.
"""
import asyncio
import base64
from datetime import date, datetime, timedelta, timezone
import io
import json
import sys
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import config  # noqa: E402
import database  # noqa: E402
import eligibility_engine  # noqa: E402
import location_service  # noqa: E402
import models  # noqa: E402
import seed_data  # noqa: E402
import whatsapp_bot  # noqa: E402
from database import hash_pin_salted, utc_now  # noqa: E402
from main import app  # noqa: E402
from routers import alerts, auth, voice  # noqa: E402
from services import agmarknet, demand_intelligence  # noqa: E402


@pytest.fixture()
def sprint2_env(monkeypatch):
    """Isolated in-memory SQLite DB with seeded users, schemes, commodities, and shop inventory."""
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

    db = TestingSessionLocal()
    try:
        farmer_a = models.User(
            role="farmer",
            full_name="Basavaraj Gowda",
            phone_number="+919845101010",
            pin_hash=hash_pin_salted("1234"),
            village_or_city="Belur, Hassan",
            linked_entity_id="FARMER-KA-S2-01",
            is_verified=True,
        )
        farmer_b = models.User(
            role="farmer",
            full_name="Manjula Devi",
            phone_number="+919845202020",
            pin_hash=hash_pin_salted("1234"),
            village_or_city="Sagara, Shivamogga",
            linked_entity_id="FARMER-KA-S2-02",
            is_verified=True,
        )
        db.add_all([farmer_a, farmer_b])
        db.commit()
        db.refresh(farmer_a)
        db.refresh(farmer_b)

        seed_data.seed_users(db)
        seed_data.seed_catalog_and_success_rates(db)
        seed_data.seed_shop_inventory(db)
        seed_data.seed_notifications(db, reference_now=datetime(2026, 12, 15, 9, 0, 0))

        # Seed a commodity entry for Areca Nut and Paddy (Fine) so ticker refresh is verifiable
        areca = models.Commodity(
            name="Areca Nut",
            category="oilseeds_plantation",
            unit="quintal",
            current_price=46000.0,
            previous_price=45500.0,
            min_price=44000.0,
            max_price=48000.0,
            market="Sagar APMC",
            state="Karnataka",
        )
        paddy = models.Commodity(
            name="Paddy (Fine)",
            category="grains_pulses",
            unit="quintal",
            current_price=2400.0,
            previous_price=2350.0,
            min_price=2200.0,
            max_price=2600.0,
            market="Shivamogga APMC",
            state="Karnataka",
        )
        db.add_all([areca, paddy])
        db.commit()

        shop_user = (
            db.query(models.User)
            .filter(models.User.role == "agri_shop", models.User.linked_entity_id == "SHOP-KA-01")
            .first()
        )
        headers = {
            "farmer_a": {"Authorization": f"Bearer {auth.create_access_token(farmer_a)}"},
            "farmer_b": {"Authorization": f"Bearer {auth.create_access_token(farmer_b)}"},
            "shop": {"Authorization": f"Bearer {auth.create_access_token(shop_user)}"},
        }
    finally:
        db.close()

    def override_get_db():
        s = TestingSessionLocal()
        try:
            yield s
        finally:
            s.close()

    auth.reset_rate_limits()
    voice.clear_tts_cache()
    agmarknet.reset_data_gov_circuit_breaker()
    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(location_service, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(whatsapp_bot.database, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "")
    monkeypatch.setattr(config, "WHATSAPP_APP_SECRET", "")
    monkeypatch.setattr(config, "SARVAM_API_KEY", "")
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "")
    monkeypatch.delenv("DATA_GOV_API_KEY", raising=False)
    monkeypatch.delenv("CRON_SECRET", raising=False)
    monkeypatch.setattr(config, "CRON_SECRET", "")

    async def fake_tts(text, language_code="kn-IN"):
        return base64.b64encode(b"ID3" + b"\x00" * 600).decode("ascii")

    monkeypatch.setattr(voice, "synthesize_speech", fake_tts)
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal, headers, shop_user
    finally:
        agmarknet.reset_data_gov_circuit_breaker()
        auth.reset_rate_limits()
        app.dependency_overrides.clear()
        test_engine.dispose()


# ---------------------------------------------------------------------------
# 1. RTC LANDHOLDING API + DYNAMIC SCHEME ELIGIBILITY RECALCULATION
# ---------------------------------------------------------------------------

def test_rtc_landholding_put_get_and_dynamic_scheme_eligibility(sprint2_env, monkeypatch):
    client, _, headers, _ = sprint2_env

    class _FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 1)

    monkeypatch.setattr(eligibility_engine, "date", _FixedDate)

    # Initial GET returns unsaved defaults
    r_init = client.get("/api/profile/landholding", headers=headers["farmer_a"])
    assert r_init.status_code == 200
    assert r_init.json()["exists"] is False

    # Validation rejects unsupported ownership_type
    r_bad = client.put(
        "/api/profile/landholding",
        json={"district": "Hassan", "total_acres": 2.0, "ownership_type": "invalid_owner"},
        headers=headers["farmer_a"],
    )
    assert r_bad.status_code == 422

    # 1. Marginal sole_owner (2.0 acres <= 2.47 ac) in Shimoga -> normalized to Shivamogga
    r_marginal = client.put(
        "/api/profile/landholding",
        json={
            "district": "Shimoga",
            "taluk": "Sagara",
            "hobli": "Anandapura",
            "village": "Kerekoppa",
            "survey_number": "42",
            "hissa_number": "2A",
            "total_acres": 2.0,
            "ownership_type": "sole_owner",
            "irrigation_type": "borewell",
            "soil_type": "red_loam",
            "fruits_fid": "FID-KA-998811",
            "primary_crops": ["Areca Nut", "Paddy"],
        },
        headers=headers["farmer_a"],
    )
    assert r_marginal.status_code == 200, r_marginal.text
    m_data = r_marginal.json()
    assert m_data["district"] == "Shivamogga"
    assert m_data["taluk"] == "Sagara"
    assert m_data["hobli"] == "Anandapura"
    assert m_data["village"] == "Kerekoppa"
    assert m_data["survey_number"] == "42"
    assert m_data["hissa_number"] == "2A"
    assert m_data["total_acres"] == 2.0
    assert m_data["ownership_type"] == "sole_owner"
    assert m_data["irrigation_type"] == "borewell"
    assert m_data["soil_type"] == "red_loam"
    assert m_data["fruits_fid"] == "FID-KA-998811"
    assert m_data["farmer_category"] == "Marginal"
    assert m_data["land_hectares"] == pytest.approx(2.0 * 0.404686, abs=1e-4)

    # GET returns saved normalized RTC fields
    r_get = client.get("/api/profile/landholding", headers=headers["farmer_a"])
    assert r_get.status_code == 200
    assert r_get.json()["exists"] is True
    assert r_get.json()["district"] == "Shivamogga"
    assert r_get.json()["farmer_category"] == "Marginal"

    # /api/schemes/eligible dynamically computes rupee benefit math using authenticated farmer's DB profile
    elig_m = client.get("/api/schemes/eligible", headers=headers["farmer_a"]).json()
    assert elig_m["profile_found"] is True
    by_code_m = {s["scheme_code"]: s for s in elig_m["schemes"]}
    raitha_m = by_code_m["ka-raitha-siri"]
    assert raitha_m["is_eligible"] is True
    # 2.0 acres = 0.8094 ha * Rs. 10,000/ha = Rs. 8,094
    assert raitha_m["estimated_benefit_inr"] == 8094
    assert "8,094" in raitha_m["estimated_benefit_text"]
    assert raitha_m["district_tailored"] is True
    assert raitha_m["soil_profile_match"] is True
    assert by_code_m["ka-parihara"]["is_eligible"] is True

    # 2. Upgrade to Small joint_holder (4.0 acres <= 4.94 ac) -> benefit & eligibility update dynamically
    r_small = client.put(
        "/api/profile/landholding",
        json={
            "district": "Hassan",
            "taluk": "Belur",
            "total_acres": 4.0,
            "ownership_type": "joint_holder",
            "irrigation_type": "rainfed",
            "soil_type": "black_cotton",
            "fruits_fid": "FID-KA-998811",
        },
        headers=headers["farmer_a"],
    )
    assert r_small.status_code == 200
    assert r_small.json()["farmer_category"] == "Small"

    elig_s = client.get("/api/schemes/eligible", headers=headers["farmer_a"]).json()
    by_code_s = {s["scheme_code"]: s for s in elig_s["schemes"]}
    # 4.0 acres = 1.6187 ha * Rs. 10,000/ha = Rs. 16,187
    assert by_code_s["ka-raitha-siri"]["is_eligible"] is True
    assert by_code_s["ka-raitha-siri"]["estimated_benefit_inr"] == 16187
    assert by_code_s["ka-parihara"]["is_eligible"] is True  # joint_holder has RTC rights

    # 3. Medium/Large (> 4.94 ac) tenant profile -> excluded from RTC-only schemes
    r_tenant = client.put(
        "/api/profile/landholding",
        json={
            "district": "Mysore",
            "taluk": "Nanjangud",
            "total_acres": 6.0,
            "ownership_type": "tenant",
            "irrigation_type": "canal",
            "soil_type": "alluvial",
        },
        headers=headers["farmer_b"],
    )
    assert r_tenant.status_code == 200
    assert r_tenant.json()["district"] == "Mysuru"
    assert r_tenant.json()["farmer_category"] == "Medium/Large"

    elig_t = client.get("/api/schemes/eligible", headers=headers["farmer_b"]).json()
    by_code_t = {s["scheme_code"]: s for s in elig_t["schemes"]}
    assert by_code_t["central-pmfby"]["is_eligible"] is True
    assert by_code_t["central-smam"]["is_eligible"] is True
    assert by_code_t["ka-parihara"]["is_eligible"] is False
    assert "RTC" in by_code_t["ka-parihara"]["ineligibility_reason"]
    assert by_code_t["central-pm-kisan"]["is_eligible"] is False


# ---------------------------------------------------------------------------
# 2. GEMINI VISION RTC OCR EXTRACTION (DRAFT WITHOUT AUTO-SAVE + RETAKE)
# ---------------------------------------------------------------------------

def test_rtc_ocr_extraction_valid_draft_and_blurry_retake(sprint2_env, monkeypatch):
    client, SessionLocal, headers, _ = sprint2_env
    import google.genai as genai_pkg

    dummy_jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF" + (b"R" * 200)

    # A) Valid RTC extraction -> returns draft without auto-saving to DB
    valid_payload = {
        "district": "Chickmagalur",
        "taluk": "Koppa",
        "village": "Hariharapura",
        "survey_number": "118",
        "hissa_number": "1B",
        "total_acres": 3.25,
        "ownership_type": "joint_holder",
        "crops": ["Arecanut", "Black Pepper"],
        "confidence": 0.93,
        "retake_reason": None,
    }

    class FakeModelsValid:
        def generate_content(self, model, contents, config=None):
            return type("Resp", (), {"text": json.dumps(valid_payload)})()

    class FakeClientValid:
        def __init__(self, *args, **kwargs):
            self.models = FakeModelsValid()

    monkeypatch.setattr(config, "GEMINI_API_KEY", "mock-gemini-key")
    monkeypatch.setattr(genai_pkg, "Client", FakeClientValid)

    resp_ok = client.post(
        "/api/profile/landholding/extract-rtc",
        files={"file": ("rtc.jpg", io.BytesIO(dummy_jpg), "image/jpeg")},
        data={"language": "en-IN"},
        headers=headers["farmer_a"],
    )
    assert resp_ok.status_code == 200, resp_ok.text
    d = resp_ok.json()
    assert d["auto_saved"] is False
    assert d["needs_retake"] is False
    assert d["district"] == "Chikkamagaluru"
    assert d["taluk"] == "Koppa"
    assert d["village"] == "Hariharapura"
    assert d["survey_number"] == "118"
    assert d["hissa_number"] == "1B"
    assert d["total_acres"] == 3.25
    assert d["ownership_type"] == "joint_holder"
    assert d["crops"] == ["Areca Nut", "Black Pepper"]
    assert d["confidence"] == 0.93
    assert d["retake_reason"] is None

    # Confirm nothing was auto-saved to UserLocation!
    db = SessionLocal()
    try:
        saved = db.query(models.UserLocation).filter_by(user_id="FARMER-KA-S2-01").first()
        assert saved is None
    finally:
        db.close()

    # B) Blurry/unreadable RTC extraction -> returns needs_retake=True & retake_reason
    blurry_payload = {
        "district": None,
        "taluk": None,
        "village": None,
        "survey_number": None,
        "hissa_number": None,
        "total_acres": None,
        "ownership_type": None,
        "crops": [],
        "confidence": 0.28,
        "retake_reason": "The Pahani text is out of focus. Please retake in bright daylight.",
    }

    class FakeModelsBlurry:
        def generate_content(self, model, contents, config=None):
            return type("Resp", (), {"text": json.dumps(blurry_payload)})()

    class FakeClientBlurry:
        def __init__(self, *args, **kwargs):
            self.models = FakeModelsBlurry()

    monkeypatch.setattr(genai_pkg, "Client", FakeClientBlurry)

    resp_blur = client.post(
        "/api/profile/landholding/extract-rtc",
        files={"file": ("blurry.jpg", io.BytesIO(dummy_jpg), "image/jpeg")},
        data={"language": "en-IN"},
    )
    assert resp_blur.status_code == 200
    b = resp_blur.json()
    assert b["auto_saved"] is False
    assert b["needs_retake"] is True
    assert b["confidence"] == 0.28
    assert "out of focus" in b["retake_reason"]


# ---------------------------------------------------------------------------
# 3. WHATSAPP 3-STEP ONBOARDING STATE MACHINE & PROFILE-FILTERED DAILY ALERTS
# ---------------------------------------------------------------------------

def test_whatsapp_3step_onboarding_state_machine_en_and_kn_and_daily_dispatch(sprint2_env, monkeypatch):
    client, SessionLocal, _, _ = sprint2_env

    # A) English 3-step onboarding triggered by "rtc":
    # IDLE -> AWAITING_LOCATION -> AWAITING_LANDHOLDING -> AWAITING_CROPS -> COMPLETED
    phone_en = "919800770001"
    r1 = client.post("/api/whatsapp/simulate", json={"type": "text", "text": "rtc", "from": phone_en})
    assert r1.status_code == 200
    assert r1.json()["result"]["onboarding_state"] == "AWAITING_LOCATION"

    r2 = client.post("/api/whatsapp/simulate", json={"type": "text", "text": "Belur, Hassan", "from": phone_en})
    assert r2.status_code == 200
    d2 = r2.json()["result"]
    assert d2["onboarding_state"] == "AWAITING_LANDHOLDING"
    assert d2["district"] == "Hassan"
    assert d2["village"] == "Belur"

    r3 = client.post("/api/whatsapp/simulate", json={"type": "text", "text": "3.5 acres sole", "from": phone_en})
    assert r3.status_code == 200
    d3 = r3.json()["result"]
    assert d3["onboarding_state"] == "AWAITING_CROPS"
    assert d3["total_acres"] == 3.5
    assert d3["ownership_type"] == "sole_owner"

    r4 = client.post("/api/whatsapp/simulate", json={"type": "text", "text": "Areca Nut, Paddy", "from": phone_en})
    assert r4.status_code == 200
    d4 = r4.json()["result"]
    assert d4["onboarding_state"] == "COMPLETED"
    assert d4["primary_crops"] == ["Areca Nut", "Paddy"]
    assert len(d4["eligible_schemes"]) >= 1

    # B) Kannada 3-step onboarding triggered by "ಪಹಣಿ" -> tenant profile (ineligible for ka-parihara)
    phone_kn = "919800770002"
    rk1 = client.post("/api/whatsapp/simulate", json={"type": "text", "text": "ಪಹಣಿ", "from": phone_kn})
    assert rk1.status_code == 200
    assert rk1.json()["result"]["onboarding_state"] == "AWAITING_LOCATION"
    assert rk1.json()["result"]["language"] == "kn-IN"

    rk2 = client.post("/api/whatsapp/simulate", json={"type": "text", "text": "ಹಾಸನ, ಸಕಲೇಶಪುರ", "from": phone_kn})
    assert rk2.status_code == 200
    assert rk2.json()["result"]["onboarding_state"] == "AWAITING_LANDHOLDING"
    assert rk2.json()["result"]["district"] == "Hassan"

    rk3 = client.post("/api/whatsapp/simulate", json={"type": "text", "text": "2 ಎಕರೆ ಗೇಣಿ", "from": phone_kn})
    assert rk3.status_code == 200
    assert rk3.json()["result"]["onboarding_state"] == "AWAITING_CROPS"
    assert rk3.json()["result"]["ownership_type"] == "tenant"

    rk4 = client.post("/api/whatsapp/simulate", json={"type": "text", "text": "ಅಡಿಕೆ, ಕಾಳುಮೆಣಸು", "from": phone_kn})
    assert rk4.status_code == 200
    assert rk4.json()["result"]["onboarding_state"] == "COMPLETED"

    # C) Incomplete user stuck in AWAITING_LANDHOLDING MUST NOT receive daily alerts
    phone_incomplete = "919800770003"
    client.post("/api/whatsapp/simulate", json={"type": "text", "text": "profile", "from": phone_incomplete})
    client.post("/api/whatsapp/simulate", json={"type": "text", "text": "Hassan", "from": phone_incomplete})

    # Verify WhatsAppUserSession state persisted cleanly
    db = SessionLocal()
    try:
        sess_en = db.query(models.WhatsAppUserSession).filter_by(phone_number=phone_en).first()
        sess_kn = db.query(models.WhatsAppUserSession).filter_by(phone_number=phone_kn).first()
        sess_inc = db.query(models.WhatsAppUserSession).filter_by(phone_number=phone_incomplete).first()
        assert sess_en.onboarding_state == "COMPLETED"
        assert sess_en.total_acres == 3.5
        assert sess_en.ownership_type == "sole_owner"
        assert sess_en.primary_crops == ["Areca Nut", "Paddy"]

        assert sess_kn.onboarding_state == "COMPLETED"
        assert sess_kn.ownership_type == "tenant"
        assert sess_inc.onboarding_state == "AWAITING_LANDHOLDING"

        # Age tenant session > 24h so template sanitization is also exercised on dispatch
        old_ts = datetime.now(timezone.utc) - timedelta(hours=36)
        sess_kn.updated_at = old_ts
        loc_kn = db.query(models.UserLocation).filter_by(user_id=phone_kn).first()
        loc_kn.updated_at = old_ts.replace(tzinfo=None)
        db.commit()
    finally:
        db.close()

    # D) Profile-filtered daily dispatch on 2026-12-02 (only ka-parihara closes within 5 days):
    # - phone_en (sole_owner) is eligible -> receives 1 alert (zero commodity prices)
    # - phone_kn (tenant) is INELIGIBLE for ka-parihara -> receives 0 alerts
    # - phone_incomplete (AWAITING_LANDHOLDING) -> skipped!
    sent_payloads = []
    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "mock_wa_token")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    monkeypatch.setenv("CRON_SECRET", "sprint2-cron-secret")

    async def fake_upload(audio_bytes, mime_type="audio/mpeg"):
        return "wa_media_s2"

    async def fake_send_audio(recipient_phone, media_id, is_voice_ogg=False):
        return {"messages": [{"id": "wamid.aud.s2"}]}

    async def fake_graph_post(payload, dry_run=False):
        sent_payloads.append(payload)
        return {"status": "sent", "sent": True}

    monkeypatch.setattr(whatsapp_bot, "upload_whatsapp_media", fake_upload)
    monkeypatch.setattr(whatsapp_bot, "send_whatsapp_audio", fake_send_audio)
    monkeypatch.setattr(alerts, "_send_graph_payload", fake_graph_post)
    monkeypatch.setattr(
        alerts.agmarknet,
        "fetch_and_sync_agmarknet_prices",
        lambda **kw: {"live": False, "synced_count": 0},
    )

    resp_d = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "sprint2-cron-secret"},
        json={"target_date": "2026-12-02", "dry_run": False},
    )
    assert resp_d.status_code == 200
    assert resp_d.json()["dispatched"] == 1
    assert len(sent_payloads) == 1
    assert sent_payloads[0]["to"] == phone_en
    assert "46000" not in sent_payloads[0]["text"]["body"]
    assert "2400" not in sent_payloads[0]["text"]["body"]

    # E) On 2026-12-10, central-pmfby (tenant-eligible!) closes today -> phone_kn receives safe Meta template
    sent_payloads.clear()
    resp_d2 = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "sprint2-cron-secret"},
        json={"target_date": "2026-12-10", "dry_run": False},
    )
    assert resp_d2.status_code == 200
    tmpl_msgs = [p for p in sent_payloads if p["to"] == phone_kn]
    assert len(tmpl_msgs) == 1
    assert tmpl_msgs[0]["type"] == "template"
    for param in tmpl_msgs[0]["template"]["components"][0]["parameters"]:
        val = param["text"]
        assert val != ""
        assert "\n" not in val and "\r" not in val and "\t" not in val
        assert "    " not in val
        assert "http" not in val.lower()

    # F) compact=1 on /api/alerts/dispatch-daily returns < 500 bytes minimal summary
    r_compact_alert = client.post(
        "/api/alerts/dispatch-daily?compact=1",
        headers={"X-Cron-Secret": "sprint2-cron-secret"},
        json={"target_date": "2026-12-10", "dry_run": False},
    )
    assert r_compact_alert.status_code == 200
    assert len(r_compact_alert.content) < 500
    ca = r_compact_alert.json()
    assert set(ca.keys()) == {"ok", "status", "sent", "skipped", "failed"}
    assert ca["ok"] is True
    assert ca["status"] == "dispatched"
    assert isinstance(ca["sent"], int)
    assert isinstance(ca["skipped"], int)
    assert isinstance(ca["failed"], int)


# ---------------------------------------------------------------------------
# 4. VISION SCAN -> DEMAND RADAR ("Hassan, Karnataka") + SHOP MATCH
# ---------------------------------------------------------------------------

def test_closed_loop_telemetry_hassan_radar_and_shop_match(sprint2_env, monkeypatch):
    client, SessionLocal, headers, shop_user = sprint2_env
    import google.genai as genai_pkg

    # Add Bordeaux Mixture (in stock) and Tricyclazole (out of stock) to SHOP-KA-01 (Hassan, Karnataka)
    db = SessionLocal()
    try:
        db.add_all([
            models.ShopInventoryItem(
                seller_user_id=shop_user.id,
                item_name="Bordeaux Mixture / Copper Oxychloride",
                category="fungicide",
                brand_or_model="Blitox 50% WP",
                unit="kg",
                selling_price_inr=620.0,
                available_stock=15,
                is_out_of_stock=False,
            ),
            models.ShopInventoryItem(
                seller_user_id=shop_user.id,
                item_name="Tricyclazole 75% WP",
                category="fungicide",
                brand_or_model="Beam 75% WP",
                unit="pack",
                selling_price_inr=340.0,
                available_stock=0,
                is_out_of_stock=True,
            ),
        ])
        db.commit()
    finally:
        db.close()

    # Run 5 live Vision Scans in Hassan -> triggers anonymized demand signal insertion
    scan_payload = {
        "confidence_score": 0.94,
        "is_clear_image": True,
        "category": "disease",
        "identified_subject": "Areca Nut Fruit Rot (Koleroga)",
        "detected_crop": "Arecanut",
        "disease_name": "Koleroga / Mahali Fruit Rot",
        "summary": "Fungal fruit rot caused by heavy monsoon.",
        "chemical_treatments": ["Spray Bordeaux Mixture / Copper Oxychloride"],
        "action_steps": ["Spray Bordeaux Mixture"],
        "safety_and_weather_notes": ["Spray before rain"],
    }

    class FakeScanModels:
        def generate_content(self, model, contents, config=None):
            return type("Resp", (), {"text": json.dumps(scan_payload)})()

    class FakeScanClient:
        def __init__(self, *args, **kwargs):
            self.models = FakeScanModels()

    monkeypatch.setattr(config, "GEMINI_API_KEY", "mock-gemini-key")
    monkeypatch.setattr(genai_pkg, "Client", FakeScanClient)
    monkeypatch.setattr(
        location_service,
        "fetch_live_weather_sync",
        lambda *a, **kw: {"summary_text": "24C, High Humidity"},
    )

    dummy_jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF" + (b"S" * 64)
    for idx in range(5):
        r_scan = client.post(
            "/api/scan",
            files={"file": ("areca.jpg", io.BytesIO(dummy_jpg), "image/jpeg")},
            data={
                "mode": "disease",
                "language": "en-IN",
                "location_name": "Sakleshpur, Hassan, Karnataka",
                "user_id": f"+91998877660{idx}",
            },
        )
        assert r_scan.status_code == 200

    # Also add 3 < 5 signals for Tomato Leaf Spot (k-anonymity) and 2 for Paddy Leaf Blast (out-of-stock restock)
    now = database.utc_now()
    db = SessionLocal()
    try:
        for i in range(3):
            db.add(
                models.AgriDemandSignal(
                    signal_source="scanner_disease",
                    crop_name="Tomato",
                    detected_issue_or_topic="Leaf Spot",
                    input_category="fungicide",
                    recommended_molecule_or_product="Mancozeb 75% WP",
                    district="Hassan",
                    taluk="Belur",
                    created_at=now - timedelta(days=1),
                )
            )
        for i in range(2):
            db.add(
                models.AgriDemandSignal(
                    signal_source="voice_search",
                    crop_name="Paddy",
                    detected_issue_or_topic="Leaf Blast",
                    input_category="fungicide",
                    recommended_molecule_or_product="Tricyclazole 75% WP",
                    district="Hassan",
                    taluk="Arkalgud",
                    created_at=now - timedelta(days=1),
                )
            )
        db.commit()
    finally:
        db.close()

    # Query Demand Radar with "Hassan, Karnataka" (must NOT return 0 signals!)
    r_radar = client.get(
        "/api/insights/demand-radar",
        params={"district": "Hassan, Karnataka", "days": 15},
        headers=headers["shop"],
    )
    assert r_radar.status_code == 200, r_radar.text
    radar = r_radar.json()
    assert radar["district"] == "Hassan"
    assert radar["summary"]["total_signals"] == 10
    assert len(radar["rising_outbreaks_7d"]) >= 2

    outbreaks = {(o["crop_name"], o["detected_issue_or_topic"]): o for o in radar["top_crop_outbreaks"]}
    assert outbreaks[("Areca Nut", "Fruit Rot / Koleroga")]["signal_count"] == 5
    assert outbreaks[("Areca Nut", "Fruit Rot / Koleroga")]["is_surging"] is True
    # < 5 k-anonymity check
    tomato_cluster = outbreaks[("Tomato", "Leaf Spot")]
    assert tomato_cluster["signal_count"] is None
    assert tomato_cluster["display_count"] == "< 5"
    assert tomato_cluster["is_count_generalized"] is True

    # Restock recommended vs In-stock high demand buckets
    in_stock_mols = {r["recommended_molecule_or_product"] for r in radar["in_stock_high_demand"]}
    restock_mols = {r["recommended_molecule_or_product"] for r in radar["restock_recommended"]}
    assert "Bordeaux Mixture / Copper Oxychloride" in in_stock_mols
    assert "Tricyclazole 75% WP" in restock_mols
    assert "Mancozeb 75% WP" in restock_mols

    # GET /api/shops/match-for-scan returns verified Agri-Shop with price, stock, phone, and WhatsApp
    r_match = client.get(
        "/api/shops/match-for-scan",
        params={
            "district": "Hassan, Karnataka",
            "recommended_input": "Bordeaux Mixture / Copper Oxychloride",
            "crop": "Areca Nut",
        },
    )
    assert r_match.status_code == 200, r_match.text
    m_data = r_match.json()
    assert m_data["district"] == "Hassan"
    assert m_data["total"] >= 1
    top_shop = m_data["shops"][0]
    assert top_shop["verified"] is True
    assert top_shop["price_inr"] == 620.0
    assert top_shop["stock_status"] == "in_stock"
    assert top_shop["available_stock"] == 15
    assert top_shop["phone"]
    assert top_shop["whatsapp_number"]
    assert top_shop["whatsapp_url"].startswith("https://wa.me/")


# ---------------------------------------------------------------------------
# 5. AGMARKNET DAILY DELTA INGESTION & DATA QUALITY GATE
# ---------------------------------------------------------------------------

def test_agmarknet_sync_daily_aliases_quality_gate_and_idempotency(sprint2_env, monkeypatch):
    client, SessionLocal, _, _ = sprint2_env
    monkeypatch.setenv("CRON_SECRET", "agmarknet-daily-cron-secret")

    # Reject unauthenticated or wrong cron secret
    assert client.post("/api/markets/sync-daily").status_code == 403
    assert client.post(
        "/api/markets/sync-daily",
        headers={"X-Cron-Secret": "wrong-secret"},
    ).status_code == 403

    # Seed 6 historical points for (Areca Nut, Rashi Idi) around ~50,000 AND stale date (> 7 days old)
    db = SessionLocal()
    try:
        stale_base = agmarknet.get_ist_today() - timedelta(days=20)
        for i in range(6):
            d = stale_base + timedelta(days=i)
            db.add(
                models.MarketPriceHistory(
                    commodity="Areca Nut",
                    variety="Rashi Idi",
                    market_name="Sagar APMC",
                    district="Shivamogga",
                    state="Karnataka",
                    arrival_date=d,
                    year=d.year,
                    month=d.month,
                    modal_price_inr=50000.0 + i * 200.0,
                    min_price_inr=48000.0,
                    max_price_inr=52000.0,
                    source="agmarknet_live",
                    recorded_at=utc_now() - timedelta(days=15),
                )
            )
        db.commit()
    finally:
        db.close()

    # Before fresh sync, history reports is_stale=True
    stale_hist = client.get(
        "/api/markets/history",
        params={"commodity": "Areca Nut", "variety": "Rashi Idi", "sync_live": False},
    ).json()
    assert stale_hist["is_stale"] is True
    assert stale_hist["stale_warning"] is not None

    today_str = agmarknet.get_ist_today().strftime("%d/%m/%Y")
    delta_records = [
        # Valid record with legacy district & APMC aliases ("Shimoga" -> "Shivamogga", "Sagara APMC" -> "Sagar APMC")
        {
            "state": "Karnataka",
            "district": "Shimoga",
            "market": "Sagara APMC",
            "commodity": "Arecanut(Betelnut/Supari)",
            "variety": "Rashi Idi",
            "arrival_date": today_str,
            "min_price": "49200",
            "max_price": "53200",
            "modal_price": "51500",
        },
        # Valid record with Chickmagalur -> Chikkamagaluru alias
        {
            "state": "Karnataka",
            "district": "Chickmagalur",
            "market": "Chickmagalur APMC",
            "commodity": "Arecanut(Betelnut/Supari)",
            "variety": "Chali",
            "arrival_date": today_str,
            "min_price": "36000",
            "max_price": "40000",
            "modal_price": "38500",
        },
        # REJECT: non-positive min_price (0)
        {
            "state": "Karnataka",
            "district": "Mysore",
            "market": "Mysore APMC",
            "commodity": "Paddy(Common)",
            "variety": "Sona",
            "arrival_date": today_str,
            "min_price": "0",
            "max_price": "2600",
            "modal_price": "2400",
        },
        # REJECT: non-positive modal_price (-100)
        {
            "state": "Karnataka",
            "district": "Belgaum",
            "market": "Belgaum APMC",
            "commodity": "Paddy(Common)",
            "variety": "Sona",
            "arrival_date": today_str,
            "min_price": "2200",
            "max_price": "2600",
            "modal_price": "-100",
        },
        # REJECT: inverted prices (min > max)
        {
            "state": "Karnataka",
            "district": "Tumkur",
            "market": "Tumkur APMC",
            "commodity": "Paddy(Common)",
            "variety": "Sona",
            "arrival_date": today_str,
            "min_price": "2900",
            "max_price": "2200",
            "modal_price": "2500",
        },
        # QUARANTINE: extreme IQR/MAD modal outlier for (Areca Nut, Rashi Idi) vs ~50,500 history
        {
            "state": "Karnataka",
            "district": "Shimoga",
            "market": "Shimoga APMC",
            "commodity": "Arecanut(Betelnut/Supari)",
            "variety": "Rashi Idi",
            "arrival_date": today_str,
            "min_price": "490000",
            "max_price": "510000",
            "modal_price": "500000",
        },
    ]

    r_sync1 = client.post(
        "/api/markets/sync-daily",
        headers={"X-Cron-Secret": "agmarknet-daily-cron-secret"},
        json={"state": "Karnataka", "records": delta_records},
    )
    assert r_sync1.status_code == 200, r_sync1.text
    s1 = r_sync1.json()
    assert s1["ok"] is True
    assert s1["live"] is True
    assert s1["synced_count"] == 2
    assert s1["rejected_count"] == 3
    assert s1["quarantined_count"] == 1
    assert s1["last_synced_at"] is not None

    # Idempotent re-sync for the same day updates rather than duplicating rows
    delta_records[0]["modal_price"] = "51800"
    r_sync2 = client.post(
        "/api/markets/sync-daily",
        headers={"X-Cron-Secret": "agmarknet-daily-cron-secret"},
        json={"state": "Karnataka", "records": delta_records},
    )
    assert r_sync2.status_code == 200
    assert r_sync2.json()["synced_count"] == 2

    db = SessionLocal()
    try:
        today_dt = agmarknet.get_ist_today()
        sagar_rows = (
            db.query(models.MarketPriceHistory)
            .filter(
                models.MarketPriceHistory.commodity == "Areca Nut",
                models.MarketPriceHistory.market_name == "Sagar APMC",
                models.MarketPriceHistory.variety == "Rashi Idi",
                models.MarketPriceHistory.arrival_date == today_dt,
            )
            .all()
        )
        assert len(sagar_rows) == 1
        assert sagar_rows[0].district == "Shivamogga"
        assert sagar_rows[0].modal_price_inr == 51800.0

        ckm_row = (
            db.query(models.MarketPriceHistory)
            .filter(
                models.MarketPriceHistory.commodity == "Areca Nut",
                models.MarketPriceHistory.market_name == "Chikkamagaluru APMC",
                models.MarketPriceHistory.arrival_date == today_dt,
            )
            .first()
        )
        assert ckm_row is not None
        assert ckm_row.district == "Chikkamagaluru"

        # Outlier and rejected rows were never persisted
        outlier_row = (
            db.query(models.MarketPriceHistory)
            .filter(models.MarketPriceHistory.modal_price_inr == 500000.0)
            .first()
        )
        assert outlier_row is None

        # Cached Commodity ticker summary was refreshed
        comm = db.query(models.Commodity).filter_by(name="Areca Nut").first()
        assert comm.current_price != 46000.0
    finally:
        db.close()

    # Stale warning clears automatically once fresh data lands!
    fresh_hist = client.get(
        "/api/markets/history",
        params={"commodity": "Areca Nut", "variety": "Rashi Idi", "sync_live": False},
    ).json()
    assert fresh_hist["is_stale"] is False
    assert fresh_hist["stale_warning"] is None

    # Verify all requested Karnataka district & APMC aliases normalize consistently
    for raw_val, expected_dist in [
        ("Shimoga", "Shivamogga"),
        ("Mysore", "Mysuru"),
        ("Belgaum", "Belagavi"),
        ("Gulbarga", "Kalaburagi"),
        ("Hubli", "Dharwad"),
        ("Bellary", "Ballari"),
        ("Tumkur", "Tumakuru"),
        ("Chickmagalur", "Chikkamagaluru"),
    ]:
        assert agmarknet.normalize_district(raw_val) == expected_dist
    assert agmarknet.normalize_market_name("Sagara APMC") == "Sagar APMC"
    assert agmarknet.normalize_market_name("Hubli APMC") == "Hubballi APMC"
    assert agmarknet.normalize_market_name("Chickmagalur APMC") == "Chikkamagaluru APMC"


def test_sync_daily_live_on_demand_returns_synced_and_upstream_blocked_statuses(sprint2_env, monkeypatch):
    """POST /api/markets/sync-daily attempts live fetch on demand and returns structured synced vs upstream_blocked JSON."""
    client, _SessionLocal, _, _ = sprint2_env
    monkeypatch.setenv("CRON_SECRET", "agmarknet-daily-cron-secret")
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "test-sync-daily-key")

    upstream_state = {"blocked": True}

    class FakeOkResp:
        status_code = 200

        def json(self):
            return {
                "records": [
                    {
                        "state": "Karnataka",
                        "district": "Shimoga",
                        "market": "Sagara APMC",
                        "commodity": "Arecanut(Betelnut/Supari)",
                        "variety": "Rashi Idi",
                        "arrival_date": agmarknet.get_ist_today().strftime("%d/%m/%Y"),
                        "min_price": "49500",
                        "max_price": "53500",
                        "modal_price": "51800",
                    }
                ]
            }

    class FakeHttpxClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None):
            if upstream_state["blocked"]:
                raise agmarknet.httpx.ConnectError("[Errno 111] Connection refused")
            return FakeOkResp()

        def post(self, url, data=None):
            raise agmarknet.httpx.ConnectError("[Errno 111] e-NAM Connection refused")

    monkeypatch.setattr(agmarknet.httpx, "Client", FakeHttpxClient)

    # 1. Upstream refuses connection -> returns structured JSON status='upstream_blocked' without crashing
    r_blocked = client.post(
        "/api/markets/sync-daily",
        headers={"X-Cron-Secret": "agmarknet-daily-cron-secret"},
    )
    assert r_blocked.status_code == 200
    d_blocked = r_blocked.json()
    assert d_blocked["ok"] is False
    assert d_blocked["live"] is False
    assert d_blocked["status"] == "upstream_blocked"
    assert d_blocked["circuit_breaker_open"] is True
    assert agmarknet.is_data_gov_circuit_open() is True

    # 2. Even while circuit breaker is open, on-demand POST /api/markets/sync-daily still attempts live fetch
    upstream_state["blocked"] = False
    r_synced = client.post(
        "/api/markets/sync-daily",
        headers={"X-Cron-Secret": "agmarknet-daily-cron-secret"},
    )
    assert r_synced.status_code == 200
    d_synced = r_synced.json()
    assert d_synced["ok"] is True
    assert d_synced["live"] is True
    assert d_synced["status"] == "synced"
    assert d_synced["synced_count"] == 1
    assert agmarknet.is_data_gov_circuit_open() is False

    # 3. compact=1 on /api/markets/sync-daily returns < 500 bytes for both synced and upstream_blocked
    r_compact_synced = client.post(
        "/api/markets/sync-daily?compact=1",
        headers={"X-Cron-Secret": "agmarknet-daily-cron-secret"},
    )
    assert r_compact_synced.status_code == 200
    assert len(r_compact_synced.content) < 500
    cs = r_compact_synced.json()
    assert set(cs.keys()) == {"ok", "status", "records_fetched", "synced_count", "commodities_updated", "error"}
    assert cs["ok"] is True
    assert cs["status"] == "synced"
    assert cs["synced_count"] == 1
    assert cs["error"] is None

    upstream_state["blocked"] = True
    r_compact_blocked = client.post(
        "/api/markets/sync-daily?compact=1",
        headers={"X-Cron-Secret": "agmarknet-daily-cron-secret"},
    )
    assert r_compact_blocked.status_code == 200
    assert len(r_compact_blocked.content) < 500
    cb = r_compact_blocked.json()
    assert set(cb.keys()) == {"ok", "status", "records_fetched", "synced_count", "commodities_updated", "error"}
    assert cb["ok"] is False
    assert cb["status"] == "upstream_blocked"
    assert isinstance(cb["error"], str)


def test_sprint2_alembic_migration_is_strictly_idempotent(tmp_path, monkeypatch):
    """Running upgrade -> downgrade -> upgrade twice passes cleanly without duplicate-column errors."""
    db_path = tmp_path / "sprint2_idempotent.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    command.upgrade(cfg, "head")
    command.check(cfg)

    # Downgrade one revision and re-upgrade, then also run Sprint 2 upgrade() directly on already-upgraded DB
    command.downgrade(cfg, "k7a8b9c0d1e2")
    command.upgrade(cfg, "head")
    command.check(cfg)

    import importlib.util
    mig_path = BACKEND_DIR / "alembic" / "versions" / "l8b9c0d1e2f3_sprint2_rtc_landholding_and_wa_onboarding.py"
    spec = importlib.util.spec_from_file_location("sprint2_mig", str(mig_path))
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    engine = create_engine(db_url)
    try:
        with engine.begin() as conn:
            mc = MigrationContext.configure(conn)
            with Operations.context(mc):
                mig.upgrade()
        insp = inspect(engine)
        ul_cols = {c["name"] for c in insp.get_columns("user_locations")}
        wa_cols = {c["name"] for c in insp.get_columns("whatsapp_user_sessions")}
        assert {"taluk", "hobli", "village", "survey_number", "hissa_number", "irrigation_type", "soil_type", "fruits_fid", "primary_crops"}.issubset(ul_cols)
        assert {"onboarding_state", "village", "total_acres", "ownership_type", "primary_crops"}.issubset(wa_cols)
    finally:
        engine.dispose()
