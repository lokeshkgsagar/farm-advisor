"""Unit tests for persistent WhatsAppUserSession, scan context injection, and 2-hour expiration."""
import base64
import sys
from datetime import datetime, timedelta, timezone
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
import whatsapp_bot  # noqa: E402
from main import app  # noqa: E402
from routers import scan, voice  # noqa: E402


@pytest.fixture()
def session_test_env(monkeypatch):
    """Isolated in-memory SQLite DB with fake Gemini & TTS clients for end-to-end session tests."""
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(location_service, "SessionLocal", TestingSessionLocal)
    monkeypatch.delenv("WHATSAPP_APP_SECRET", raising=False)
    monkeypatch.setattr(config, "WHATSAPP_APP_SECRET", "")
    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test_gemini_key")

    async def fake_tts(*args, **kwargs):
        return base64.b64encode(b"ID3" + (b"\x00" * 500)).decode("ascii")

    monkeypatch.setattr(voice, "synthesize_speech", fake_tts)
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        client = TestClient(app)
        yield client, TestingSessionLocal
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def _seed_completed_farmer(SessionMaker, phone: str, district: str = "Shivamogga", lang: str = "kn-IN"):
    db = SessionMaker()
    try:
        db.add(
            models.UserLocation(
                user_id=phone,
                phone_number=phone,
                state="Karnataka",
                district=district,
                location_name=f"{district}, Karnataka",
                latitude=13.9299,
                longitude=75.5681,
                language_code=lang,
                awaiting_language_choice=False,
                whatsapp_onboarding_step="completed",
                rtc_ownership_type="sole_owner",
                land_acres=2.0,
                land_guntas=0.0,
                land_hectares=0.81,
                farmer_category="marginal",
                has_fruits_id=True,
            )
        )
        db.commit()
    finally:
        db.close()


def _capture_gemini_prompts(monkeypatch):
    """Patch google.genai.Client inside routers.voice to capture system_instruction prompts."""
    captured = []

    class FakeModels:
        def generate_content(self, model, contents, config=None):
            sys_inst = getattr(config, "system_instruction", None) if config else None
            captured.append({"model": model, "system_instruction": sys_inst, "contents": contents})
            empty_part = type("Part", (), {"function_call": None, "text": "Use 400 ml per 200L barrel."})()
            cand = type("Candidate", (), {"content": type("Content", (), {"parts": [empty_part]})()})()
            return type(
                "Resp",
                (),
                {"text": "Use 400 ml per 200L barrel.", "candidates": [cand]},
            )()

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.models = FakeModels()

    import google.genai as genai_pkg

    monkeypatch.setattr(genai_pkg, "Client", FakeClient)
    monkeypatch.setattr(
        location_service,
        "fetch_live_weather_async",
        lambda *a, **kw: _async_return({"summary_text": "28C, Clear"}),
    )
    monkeypatch.setattr(
        location_service,
        "fetch_live_weather_sync",
        lambda *a, **kw: {"summary_text": "28C, Clear"},
    )
    return captured


async def _async_return(val):
    return val


def test_session_created_on_first_message_and_language_updated_on_switch(session_test_env, monkeypatch):
    """First message creates WhatsAppUserSession; regional text/voice updates language_code."""
    client, SessionMaker = session_test_env
    phone = "919845001122"

    # 1. First webhook message for new user creates WhatsAppUserSession
    r1 = client.post(
        "/api/whatsapp/webhook",
        json={
            "object": "whatsapp_business_account",
            "entry": [{
                "changes": [{
                    "value": {
                        "messages": [{"from": phone, "id": "wamid.sess.1", "type": "text", "text": {"body": "hi"}}]
                    }
                }]
            }],
        },
    )
    assert r1.status_code == 200

    db = SessionMaker()
    try:
        sess = db.query(models.WhatsAppUserSession).filter_by(phone_number=phone).first()
        assert sess is not None
        assert sess.language_code in ("kn", "kn-IN")
        assert sess.last_scan_summary is None
    finally:
        db.close()

    # 2. Seed completed onboarding with Kannada + Shivamogga, then send Hindi text
    db = SessionMaker()
    try:
        loc = db.query(models.UserLocation).filter_by(phone_number=phone).first()
        loc.district = "Shivamogga"
        loc.state = "Karnataka"
        loc.location_name = "Shivamogga, Karnataka"
        loc.language_code = "kn-IN"
        loc.whatsapp_onboarding_step = "completed"
        db.commit()
    finally:
        db.close()

    captured_prompts = _capture_gemini_prompts(monkeypatch)

    r_hi = client.post(
        "/api/whatsapp/webhook",
        json={
            "object": "whatsapp_business_account",
            "entry": [{
                "changes": [{
                    "value": {
                        "messages": [{
                            "from": phone,
                            "id": "wamid.sess.2",
                            "type": "text",
                            "text": {"body": "मेरी फसल में क्या रोग है?"},
                        }]
                    }
                }]
            }],
        },
    )
    assert r_hi.status_code == 200
    assert len(captured_prompts) == 1

    db = SessionMaker()
    try:
        sess = db.query(models.WhatsAppUserSession).filter_by(phone_number=phone).first()
        assert sess.language_code == "hi-IN"
        assert sess.district == "Shivamogga"
    finally:
        db.close()


def test_scan_context_persisted_and_injected_into_text_and_voice_followups(session_test_env, monkeypatch):
    """Completed image scan persists structured summary and injects it + district into follow-up Gemini prompts."""
    client, SessionMaker = session_test_env
    phone = "919845003344"
    _seed_completed_farmer(SessionMaker, phone, district="Davanagere", lang="kn-IN")

    def fake_process_scan_bytes(**kwargs):
        return {
            "mode": "agrochemical",
            "status": "live",
            "result": {
                "category": "agrochemical",
                "detected_crop": "Paddy",
                "product_name": "Amistar Top (Azoxystrobin + Difenoconazole)",
                "active_ingredient": "Azoxystrobin 18.2% + Difenoconazole 11.4% SC",
                "title": "Amistar Top Fungicide",
                "summary": "Broad-spectrum systemic fungicide for Paddy sheath blight and blast.",
                "dosage": {
                    "per_litre": "1 ml/litre",
                    "per_knapsack_15L": "15 ml/15L tank",
                    "per_barrel_200L": "200 ml/200L barrel",
                    "per_acre": "200 ml/acre in 200L water",
                },
                "safety_cautions": ["Wear gloves and mask", "PHI: 15 days before harvest"],
            },
        }

    monkeypatch.setattr(scan, "process_scan_bytes", fake_process_scan_bytes)
    captured_prompts = _capture_gemini_prompts(monkeypatch)

    dummy_jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF" + (b"X" * 200)
    res_img = whatsapp_bot.asyncio.run(
        whatsapp_bot.process_whatsapp_incoming_message(
            msg={"id": "wamid.img.1", "type": "image", "image": {"id": "media.1", "caption": ""}},
            from_number=phone,
            raw_image_bytes=dummy_jpg,
            dry_run=True,
        )
    )
    assert res_img["mode"] == "agrochemical"

    db = SessionMaker()
    try:
        sess = db.query(models.WhatsAppUserSession).filter_by(phone_number=phone).first()
        assert sess is not None
        assert sess.last_scan_mode == "agrochemical"
        assert sess.district == "Davanagere"
        assert "Paddy" in sess.last_scan_summary
        assert "Amistar Top" in sess.last_scan_summary
        assert "200 ml/acre" in sess.last_scan_summary
        assert "200 ml/200L barrel" in sess.last_scan_summary
        assert "PHI: 15 days before harvest" in sess.last_scan_summary
        assert sess.updated_at is not None
    finally:
        db.close()

    # Follow-up text query within 2 hours
    r_text = client.post(
        "/api/whatsapp/webhook",
        json={
            "object": "whatsapp_business_account",
            "entry": [{
                "changes": [{
                    "value": {
                        "messages": [{
                            "from": phone,
                            "id": "wamid.followup.text.1",
                            "type": "text",
                            "text": {"body": "How much should I mix per barrel?"},
                        }]
                    }
                }]
            }],
        },
    )
    assert r_text.status_code == 200
    assert len(captured_prompts) == 1
    sys_prompt_text = captured_prompts[0]["system_instruction"]
    assert "Davanagere" in sys_prompt_text
    assert "Amistar Top" in sys_prompt_text
    assert "200 ml/200L barrel" in sys_prompt_text

    # Follow-up voice note within 2 hours (also switches to Telugu when transcribed in Telugu)
    async def fake_transcribe(*args, **kwargs):
        return "బ్యారెల్‌కు ఎంత నీరు కలపాలి?", "te-IN"

    monkeypatch.setattr(whatsapp_bot, "_transcribe_whatsapp_audio", fake_transcribe)
    dummy_ogg = b"OggS\x00\x02" + (b"V" * 200)
    res_voice = whatsapp_bot.asyncio.run(
        whatsapp_bot.process_whatsapp_incoming_message(
            msg={"id": "wamid.followup.voice.1", "type": "audio", "audio": {"id": "aud.1"}},
            from_number=phone,
            raw_audio_bytes=dummy_ogg,
            dry_run=True,
        )
    )
    assert res_voice["language"] == "te-IN"
    assert len(captured_prompts) == 2
    sys_prompt_voice = captured_prompts[1]["system_instruction"]
    assert "Davanagere" in sys_prompt_voice
    assert "Amistar Top" in sys_prompt_voice

    db = SessionMaker()
    try:
        sess = db.query(models.WhatsAppUserSession).filter_by(phone_number=phone).first()
        assert sess.language_code == "te-IN"
    finally:
        db.close()


def test_scan_context_expires_after_two_hours(session_test_env, monkeypatch):
    """When updated_at is older than 2 hours, last_scan_summary is NOT injected into Gemini."""
    client, SessionMaker = session_test_env
    phone = "919845005566"
    _seed_completed_farmer(SessionMaker, phone, district="Hassan", lang="kn-IN")

    # Seed a WhatsAppUserSession whose last scan was 2h 10m ago
    expired_ts = datetime.now(timezone.utc) - timedelta(hours=2, minutes=10)
    db = SessionMaker()
    try:
        db.add(
            models.WhatsAppUserSession(
                phone_number=phone,
                language_code="kn-IN",
                district="Hassan",
                last_scan_mode="disease",
                last_scan_summary="Crop: Areca | Issue/Disease: Koleroga | Dosage per acre: 1% Bordeaux",
                updated_at=expired_ts,
            )
        )
        db.commit()
    finally:
        db.close()

    captured_prompts = _capture_gemini_prompts(monkeypatch)

    r_followup = client.post(
        "/api/whatsapp/webhook",
        json={
            "object": "whatsapp_business_account",
            "entry": [{
                "changes": [{
                    "value": {
                        "messages": [{
                            "from": phone,
                            "id": "wamid.expired.followup.1",
                            "type": "text",
                            "text": {"body": "ಅಡಿಕೆಗೆ ಯಾವ ಗೊಬ್ಬರ ಉತ್ತಮ?"},
                        }]
                    }
                }]
            }],
        },
    )
    assert r_followup.status_code == 200
    assert len(captured_prompts) == 1
    sys_prompt = captured_prompts[0]["system_instruction"]
    assert "Koleroga" not in sys_prompt
    assert "Recent WhatsApp Image Scan Context" not in sys_prompt

    # Expired scan context is also cleared in DB
    db = SessionMaker()
    try:
        sess = db.query(models.WhatsAppUserSession).filter_by(phone_number=phone).first()
        assert sess.last_scan_summary is None
        assert sess.last_scan_mode is None
    finally:
        db.close()
