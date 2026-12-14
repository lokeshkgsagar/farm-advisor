"""Targeted regression tests verifying unlimited daily advice for Voice Assistant and WhatsApp."""
import base64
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
import whatsapp_bot  # noqa: E402
from main import app  # noqa: E402
from routers import voice  # noqa: E402


async def _async_return(val):
    return val


@pytest.fixture()
def unlimited_env(monkeypatch):
    """Isolated in-memory SQLite DB with mocked Gemini/TTS and legacy quota env vars set."""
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

    # Ensure legacy daily-limit env vars cannot silently re-enable a cap
    monkeypatch.setenv("DAILY_ADVICE_LIMIT", "2")
    monkeypatch.setenv("VOICE_DAILY_LIMIT", "2")
    monkeypatch.setenv("WHATSAPP_DAILY_LIMIT", "2")

    monkeypatch.delenv("WHATSAPP_APP_SECRET", raising=False)
    monkeypatch.setattr(config, "WHATSAPP_APP_SECRET", "")
    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test_gemini_key")

    class FakeModels:
        def generate_content(self, model, contents, config=None):
            text = "Apply neem oil spray in the evening for pest control."
            part = type("Part", (), {"function_call": None, "text": text})()
            cand = type("Candidate", (), {"content": type("Content", (), {"parts": [part]})()})()
            return type("Resp", (), {"text": text, "candidates": [cand]})()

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

    fake_audio = base64.b64encode(b"ID3" + (b"\x00" * 500)).decode("ascii")

    async def fake_tts(*args, **kwargs):
        return fake_audio

    async def fake_synthesize_tts_audio(text, language_code="kn-IN"):
        return fake_audio, "audio/mpeg", "edge_tts", text

    monkeypatch.setattr(voice, "synthesize_speech", fake_tts)
    monkeypatch.setattr(voice, "synthesize_tts_audio", fake_synthesize_tts_audio)
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        client = TestClient(app)
        yield client, TestingSessionLocal
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def _seed_completed_farmer(SessionMaker, phone: str, district: str = "Shivamogga", lang: str = "en-IN"):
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


def test_voice_assistant_unlimited_daily_advice(unlimited_env):
    """Voice Assistant / AI Advice endpoints allow unlimited daily queries without 429 or quota blocks."""
    client, _ = unlimited_env

    for i in range(12):
        resp = client.post(
            "/api/voice/text-query",
            json={
                "query": f"How to protect my paddy crop from stem borer? #{i}",
                "language": "en-IN",
                "user_id": "farmer_unlimited_1",
                "location_name": "Shivamogga, Karnataka",
            },
        )
        assert resp.status_code == 200, f"Request #{i} failed: {resp.status_code} {resp.text}"
        data = resp.json()
        assert data["status"] == "live"
        assert "neem oil" in data["response"].lower()
        assert "daily quota" not in data["response"].lower()

    # Also verify /api/voice-query alias works beyond any old cap
    resp_alias = client.post(
        "/api/voice-query",
        json={
            "query": "Best fertilizer schedule for arecanut?",
            "language": "en-IN",
            "user_id": "farmer_unlimited_1",
            "location_name": "Shivamogga, Karnataka",
        },
    )
    assert resp_alias.status_code == 200
    assert resp_alias.json()["status"] == "live"


def test_whatsapp_bot_unlimited_daily_advice_and_dedup_preserved(unlimited_env):
    """WhatsApp simulate flow allows unlimited daily advice, while webhook message_id dedup remains intact."""
    client, SessionMaker = unlimited_env
    phone = "919845009988"
    _seed_completed_farmer(SessionMaker, phone=phone, district="Shivamogga", lang="en-IN")

    for i in range(12):
        resp = client.post(
            "/api/whatsapp/simulate",
            json={
                "from_number": phone,
                "type": "text",
                "text": f"What pesticide should I use for paddy leaf folder? #{i}",
            },
        )
        assert resp.status_code == 200, f"WhatsApp request #{i} failed: {resp.status_code} {resp.text}"
        body = resp.json()
        assert body["status"] == "success"
        result = body.get("result") or {}
        reply = (result.get("reply_text") or result.get("response") or "").lower()
        assert "neem oil" in reply
        assert "daily quota" not in reply
        assert "limit reached" not in reply

    # Verify WhatsApp message_id deduplication is NOT disabled
    webhook_payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "id": "wamid.dedup_check_001",
                                    "from": phone,
                                    "type": "text",
                                    "text": {"body": "Tell me about paddy blast"},
                                }
                            ]
                        }
                    }
                ]
            }
        ],
    }
    r1 = client.post("/api/whatsapp/webhook", json=webhook_payload)
    r2 = client.post("/api/whatsapp/webhook", json=webhook_payload)
    assert r1.status_code == 200
    assert r2.status_code == 200

    db = SessionMaker()
    try:
        dedup_count = (
            db.query(models.ProcessedWhatsAppMessage)
            .filter(models.ProcessedWhatsAppMessage.message_id == "wamid.dedup_check_001")
            .count()
        )
        assert dedup_count == 1
    finally:
        db.close()
