"""
Isolated pytest suite for WhatsApp Strict Sequential Onboarding Pipeline:
  hi -> awaiting_location -> awaiting_language_confirm / awaiting_custom_language
     -> awaiting_rtc_ownership -> awaiting_land_extent -> awaiting_fruits_id -> completed
plus Voice/Text Land Parsing, Bhoomi RTC (Pahani) Photo Auto-Fill,
Normal Multimodal Advisory after completion, and Start/End Date Alert Dispatcher.

Uses an isolated :memory: SQLite database with StaticPool and `with TestClient(app) as client:`
so tests never lock or mutate the on-disk farm_advisor.db.
"""
import asyncio
import base64
import io
import json
import sys
from datetime import datetime, timedelta, timezone

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import config
import database
import language_config
import location_service
import models
import seed_data
import whatsapp_bot
from main import app
from routers import alerts, scan
from routers import voice as voice_router


@pytest.fixture()
def isolated_client(monkeypatch):
    """Provide a TestClient backed by an isolated :memory: SQLite DB (StaticPool)."""
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    models.Base.metadata.create_all(bind=test_engine)

    # Seed schemes/notifications into the isolated in-memory DB using a deterministic reference timestamp
    seed_db = TestingSessionLocal()
    try:
        seed_data.seed_notifications(seed_db, reference_now=datetime(2026, 12, 15, 9, 0, 0))
    finally:
        seed_db.close()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    tts_calls = []

    async def fake_sarvam_tts(text, language_code="kn-IN"):
        tts_calls.append({"text": text, "language_code": language_code})
        fake_wav = b"RIFF" + (b"\x00" * 600)
        return base64.b64encode(fake_wav).decode("ascii")

    async def fake_edge_tts(text, language_code="kn-IN"):
        tts_calls.append({"text": text, "language_code": language_code, "fallback": True})
        fake_mp3 = b"ID3" + (b"\x00" * 600)
        return base64.b64encode(fake_mp3).decode("ascii")

    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(location_service, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(alerts, "_LAST_DAILY_CHECK_DATE", "2099-01-01")
    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "")
    monkeypatch.setattr(config, "SARVAM_API_KEY", "mock_sarvam_key")
    monkeypatch.setattr(voice_router, "_sarvam_tts", fake_sarvam_tts)
    monkeypatch.setattr(voice_router, "synthesize_speech", fake_edge_tts)

    app.dependency_overrides[database.get_db] = override_get_db
    try:
        with TestClient(app) as client:
            client.tts_calls = tts_calls  # type: ignore[attr-defined]
            yield client, TestingSessionLocal
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def _webhook_message_payload(from_number: str, msg_obj: dict) -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA_TEST",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {"phone_number_id": "1234567890"},
                            "messages": [{"from": from_number, "id": "wamid.test.1", **msg_obj}],
                        },
                    }
                ],
            }
        ],
    }


def _mock_location_gemini(monkeypatch, state: str, district: str):
    class FakeLocModels:
        def generate_content(self, model, contents, config=None):
            return type("Resp", (), {"text": json.dumps({"state": state, "district": district})})()

    class FakeLocGenaiClient:
        def __init__(self, *args, **kwargs):
            self.models = FakeLocModels()

    monkeypatch.setattr(config, "GEMINI_API_KEY", "mock_gemini_key")
    monkeypatch.setattr(whatsapp_bot.genai, "Client", FakeLocGenaiClient)


def test_strict_sequential_onboarding_hi_location_lang_rtc_land_schemes(isolated_client, monkeypatch):
    """
    Assert the strict deterministic sequential onboarding order:
      (guard: cannot skip to schemes or Q&A before onboarding)
      -> hi -> awaiting_location (Sarvam TTS voice note)
      -> voice location -> awaiting_language_confirm (native voice + 2 buttons <= 20 chars)
      -> lang_confirm_native -> awaiting_rtc_ownership (thank-you voice + 3 RTC buttons <= 20 chars)
      -> rtc_sole -> awaiting_land_extent (voice + text in confirmed language)
      -> text land extent -> awaiting_fruits_id (2 FID buttons <= 20 chars)
      -> fruits_yes (via webhook) -> completed (top 3 schemes text + voice note)
      -> normal KrishiMitra AI advisory in saved language & district
      -> 'reset' restarts at Stage 1 (awaiting_location)
    """
    client, SessionMaker = isolated_client
    phone = "919800112233"

    # 0. Guard: unstarted user sending 'schemes' or a farming query MUST route to Stage 1 (awaiting_location)
    r_guard = client.post(
        "/api/whatsapp/simulate",
        json={"type": "text", "text": "schemes", "from": phone},
    )
    assert r_guard.status_code == 200
    guard_res = r_guard.json()["result"]
    assert guard_res["whatsapp_onboarding_step"] == "awaiting_location"
    assert guard_res["voice"] is True
    assert guard_res.get("interactive") is None  # did NOT skip to RTC or schemes

    # 1. Stage 1: 'Hi' -> awaiting_location + Sarvam TTS voice note
    r_hi = client.post(
        "/api/whatsapp/simulate",
        json={"type": "text", "text": "Hi", "from": phone},
    )
    assert r_hi.status_code == 200
    res_hi = r_hi.json()["result"]
    assert res_hi["whatsapp_onboarding_step"] == "awaiting_location"
    assert res_hi["voice"] is True
    assert len(client.tts_calls) >= 1

    # 2. Stage 2: Voice note giving location -> Sarvam saaras:v4 + Gemini JSON -> awaiting_language_confirm
    async def fake_sarvam_saaras(audio_bytes, language_code="unknown", ext=".ogg"):
        return "I am from Shivamogga, Karnataka", "en-IN"

    monkeypatch.setattr(whatsapp_bot, "_sarvam_stt_saaras", fake_sarvam_saaras)
    _mock_location_gemini(monkeypatch, "Karnataka", "Shivamogga")

    dummy_ogg = b"OggS\x00\x02" + (b"L" * 150)
    r_loc = client.post(
        "/api/whatsapp/simulate",
        json={"type": "audio", "from": phone, "audio_base64": base64.b64encode(dummy_ogg).decode("ascii")},
    )
    assert r_loc.status_code == 200
    res_loc = r_loc.json()["result"]
    assert res_loc["whatsapp_onboarding_step"] == "awaiting_language_confirm"
    assert res_loc["state"] == "Karnataka"
    assert res_loc["district"] == "Shivamogga"
    assert res_loc["suggested_lang"] == "kn-IN"
    assert res_loc["voice"] is True
    assert client.tts_calls[-1]["language_code"] == "kn-IN"

    lang_btns = res_loc["interactive"]["action"]["buttons"]
    assert len(lang_btns) == 2
    assert [b["reply"]["id"] for b in lang_btns] == ["lang_confirm_native", "lang_other_voice"]
    assert lang_btns[0]["reply"]["title"] == "Yes, Kannada"
    assert lang_btns[1]["reply"]["title"] == "Other (Voice Note)"
    for b in lang_btns:
        assert len(b["reply"]["title"]) <= 20

    # 3. Stage 3: Click lang_confirm_native -> saves kn-IN, thank-you voice, advances to awaiting_rtc_ownership
    r_lang = client.post(
        "/api/whatsapp/simulate",
        json={"type": "interactive", "button_id": "lang_confirm_native", "from": phone},
    )
    assert r_lang.status_code == 200
    res_lang = r_lang.json()["result"]
    assert res_lang["language"] == "kn-IN"
    assert res_lang["whatsapp_onboarding_step"] == "awaiting_rtc_ownership"
    assert res_lang["voice"] is True
    assert client.tts_calls[-1]["language_code"] == "kn-IN"
    rtc_btns = res_lang["interactive"]["action"]["buttons"]
    assert [b["reply"]["id"] for b in rtc_btns] == ["rtc_sole", "rtc_joint", "rtc_lease"]
    for b in rtc_btns:
        assert len(b["reply"]["title"]) <= 20

    # 4a. Stage 4a: Click rtc_sole -> awaiting_land_extent (voice + text in kn-IN)
    r_rtc = client.post(
        "/api/whatsapp/simulate",
        json={"type": "interactive", "button_id": "rtc_sole", "from": phone},
    )
    assert r_rtc.status_code == 200
    res_rtc = r_rtc.json()["result"]
    assert res_rtc["whatsapp_onboarding_step"] == "awaiting_land_extent"
    assert res_rtc["profile"]["rtc_ownership_type"] == "sole_owner"
    assert res_rtc["voice"] is True
    assert client.tts_calls[-1]["language_code"] == "kn-IN"

    # 4b. Stage 4b: Text land extent -> awaiting_fruits_id
    class FakeLandModels:
        def generate_content(self, model, contents, config=None):
            return type("Resp", (), {"text": json.dumps({"acres": 3.0, "guntas": 10.5})})()

    class FakeLandGenaiClient:
        def __init__(self, *args, **kwargs):
            self.models = FakeLandModels()

    monkeypatch.setattr(whatsapp_bot.genai, "Client", FakeLandGenaiClient)

    r_land = client.post(
        "/api/whatsapp/simulate",
        json={"type": "text", "text": "3 acres 10.5 guntas", "from": phone},
    )
    assert r_land.status_code == 200
    res_land = r_land.json()["result"]
    assert res_land["whatsapp_onboarding_step"] == "awaiting_fruits_id"
    assert res_land["profile"]["land_acres"] == 3.0
    assert res_land["profile"]["land_guntas"] == 10.5
    assert res_land["profile"]["farmer_category"] == "small"
    assert res_land["voice"] is True
    fruits_btns = res_land["interactive"]["action"]["buttons"]
    assert [b["reply"]["id"] for b in fruits_btns] == ["fruits_yes", "fruits_no"]
    for b in fruits_btns:
        assert len(b["reply"]["title"]) <= 20

    # 4c. Stage 4c: Click fruits_yes via Meta webhook -> completed
    webhook_body = _webhook_message_payload(
        phone,
        {
            "type": "interactive",
            "interactive": {"type": "button_reply", "button_reply": {"id": "fruits_yes", "title": "Yes, Have FID"}},
        },
    )
    r_done = client.post("/api/whatsapp/webhook", json=webhook_body)
    assert r_done.status_code == 200
    assert r_done.json()["status"] == "received"

    elig_resp = client.get("/api/schemes/eligible", params={"user_id": phone})
    assert elig_resp.status_code == 200
    elig_data = elig_resp.json()
    assert elig_data["profile"]["whatsapp_onboarding_step"] == "completed"
    assert elig_data["profile"]["has_fruits_id"] is True
    assert elig_data["profile"]["rtc_ownership_type"] == "sole_owner"
    assert elig_data["profile"]["language"] == "kn-IN"
    assert elig_data["eligible_count"] >= 3

    # 5. Completed: subsequent farming query routes to normal KrishiMitra AI in saved language & district
    advisor_calls = []

    async def fake_process_voice_or_text(**kwargs):
        advisor_calls.append(kwargs)
        return {
            "response": "ಅಡಿಕೆಗೆ ಈಗ 10:26:26 ಗೊಬ್ಬರ ಬಳಸಿ.",
            "language": kwargs.get("language", "kn-IN"),
        }

    monkeypatch.setattr(voice_router, "process_voice_or_text", fake_process_voice_or_text)

    r_qa = client.post(
        "/api/whatsapp/simulate",
        json={"type": "text", "text": "ಅಡಿಕೆ ತೋಟಕ್ಕೆ ಯಾವ ಗೊಬ್ಬರ ಹಾಕಬೇಕು?", "from": phone},
    )
    assert r_qa.status_code == 200
    qa_res = r_qa.json()["result"]
    assert qa_res["whatsapp_onboarding_step"] == "completed"
    assert qa_res["status"] == "live"
    assert len(advisor_calls) == 1
    assert advisor_calls[0]["language"] == "kn-IN"
    assert "Shivamogga" in (advisor_calls[0]["location_name"] or "")

    # 6. Reset restarts cleanly at Stage 1 (awaiting_location)
    r_reset = client.post(
        "/api/whatsapp/simulate",
        json={"type": "text", "text": "reset", "from": phone},
    )
    assert r_reset.status_code == 200
    assert r_reset.json()["result"]["whatsapp_onboarding_step"] == "awaiting_location"


def test_whatsapp_lease_tenant_skips_land_extent_to_fruits_id_and_schemes(isolated_client, monkeypatch):
    """
    Verify:
    - Lease / No RTC (rtc_lease) sets land_acres=0, land_guntas=0 and jumps directly to awaiting_fruits_id
    - Selecting fruits_no marks completed, returns schemes summary + voice note + Step 0 Priority FID alert
    """
    client, _ = isolated_client
    phone = "919800112244"

    _mock_location_gemini(monkeypatch, "Karnataka", "Mandya")

    client.post("/api/whatsapp/simulate", json={"type": "text", "text": "hi", "from": phone})
    client.post("/api/whatsapp/simulate", json={"type": "text", "text": "Mandya, Karnataka", "from": phone})
    client.post("/api/whatsapp/simulate", json={"type": "interactive", "button_id": "lang_confirm_native", "from": phone})

    r_lease = client.post(
        "/api/whatsapp/simulate",
        json={"type": "interactive", "button_id": "rtc_lease", "from": phone},
    )
    assert r_lease.status_code == 200
    lease_res = r_lease.json()["result"]
    assert lease_res["whatsapp_onboarding_step"] == "awaiting_fruits_id"
    assert lease_res["profile"]["rtc_ownership_type"] == "lease_tenant"
    assert lease_res["profile"]["land_acres"] == 0.0
    assert lease_res["profile"]["land_guntas"] == 0.0
    assert [b["reply"]["id"] for b in lease_res["interactive"]["action"]["buttons"]] == ["fruits_yes", "fruits_no"]

    r_done = client.post(
        "/api/whatsapp/simulate",
        json={"type": "interactive", "button_id": "fruits_no", "from": phone},
    )
    assert r_done.status_code == 200
    done_res = r_done.json()["result"]
    assert done_res["onboarding"] == "completed"
    assert done_res["whatsapp_onboarding_step"] == "completed"
    assert done_res["voice"] is True
    assert client.tts_calls[-1]["language_code"] == "kn-IN"
    assert len(done_res["eligible_schemes"]) >= 1
    assert "Eligible Schemes" in done_res["reply_text"]
    assert "Step 0 Priority" in done_res["reply_text"]


def test_whatsapp_location_pin_and_custom_language_voice_to_rtc(isolated_client, monkeypatch):
    """
    Verify:
    - Stage 1 ('Namaskara') -> awaiting_location
    - Stage 2 via WhatsApp location object -> Maharashtra -> suggested_lang mr-IN, buttons 'Yes, Marathi' / 'Other (Voice Note)'
    - Clicking lang_other_voice -> sets awaiting_custom_language + sends voice prompt
    - Sending voice note 'தமிழ்' -> Sarvam saaras:v4 transcribes -> resolves ta-IN ->
      saves farmer.language = 'ta-IN', sends thank-you voice note in ta-IN,
      and advances to awaiting_rtc_ownership
    """
    client, SessionMaker = isolated_client
    phone = "919866778899"

    async def fake_reverse_geocode(lat: float, lon: float):
        return "Pune", "Maharashtra"

    async def fake_sarvam_saaras(audio_bytes, language_code="unknown", ext=".ogg"):
        return "தமிழ்", "ta-IN"

    monkeypatch.setattr(whatsapp_bot, "_reverse_geocode_nominatim", fake_reverse_geocode)
    monkeypatch.setattr(whatsapp_bot, "_sarvam_stt_saaras", fake_sarvam_saaras)

    # 1. Greeting -> awaiting_location
    r0 = client.post("/api/whatsapp/simulate", json={"type": "text", "text": "Namaskara", "from": phone})
    assert r0.status_code == 200
    assert r0.json()["result"]["whatsapp_onboarding_step"] == "awaiting_location"

    # 2. WhatsApp GPS location object -> Maharashtra (mr-IN) -> awaiting_language_confirm
    r_loc = client.post(
        "/api/whatsapp/simulate",
        json={"type": "location", "latitude": 18.5204, "longitude": 73.8567, "from": phone},
    )
    assert r_loc.status_code == 200
    loc_res = r_loc.json()["result"]
    assert loc_res["whatsapp_onboarding_step"] == "awaiting_language_confirm"
    assert loc_res["suggested_lang"] == "mr-IN"
    assert loc_res["voice"] is True
    assert client.tts_calls[-1]["language_code"] == "mr-IN"
    assert loc_res["interactive"]["action"]["buttons"][0]["reply"]["title"] == "Yes, Marathi"
    assert loc_res["interactive"]["action"]["buttons"][1]["reply"]["title"] == "Other (Voice Note)"

    # 3. Click lang_other_voice -> awaiting_custom_language
    r_other = client.post(
        "/api/whatsapp/simulate",
        json={"type": "interactive", "button_id": "lang_other_voice", "from": phone},
    )
    assert r_other.status_code == 200
    res_other = r_other.json()["result"]
    assert res_other["whatsapp_onboarding_step"] == "awaiting_custom_language"
    assert res_other["voice"] is True

    # 4. Voice note naming custom language ('தமிழ்') -> ta-IN -> advances to awaiting_rtc_ownership
    dummy_ogg = b"OggS\x00\x02" + (b"M" * 150)
    r_lang = client.post(
        "/api/whatsapp/simulate",
        json={"type": "audio", "from": phone, "audio_base64": base64.b64encode(dummy_ogg).decode("ascii")},
    )
    assert r_lang.status_code == 200
    res_lang = r_lang.json()["result"]
    assert res_lang["language"] == "ta-IN"
    assert res_lang["whatsapp_onboarding_step"] == "awaiting_rtc_ownership"
    assert res_lang["voice"] is True
    assert client.tts_calls[-1]["language_code"] == "ta-IN"

    db = SessionMaker()
    try:
        farmer = db.query(models.UserLocation).filter(models.UserLocation.user_id == phone).first()
        assert farmer is not None
        assert farmer.language == "ta-IN"
        assert farmer.state == "Maharashtra"
        assert farmer.district == "Pune"
        assert farmer.whatsapp_onboarding_step == "awaiting_rtc_ownership"
    finally:
        db.close()


def test_whatsapp_land_extent_voice_note_sarvam_and_gemini_json_parsing(isolated_client, monkeypatch):
    """
    Verify awaiting_land_extent accepts a voice note, transcribes with Sarvam AI,
    and parses {"acres": float, "guntas": float} via Gemini structured JSON output.
    """
    client, _ = isolated_client
    phone = "919811223344"

    _mock_location_gemini(monkeypatch, "Karnataka", "Hassan")
    client.post("/api/whatsapp/simulate", json={"type": "text", "text": "hi", "from": phone})
    client.post("/api/whatsapp/simulate", json={"type": "text", "text": "Hassan, Karnataka", "from": phone})
    client.post("/api/whatsapp/simulate", json={"type": "interactive", "button_id": "lang_confirm_native", "from": phone})
    client.post("/api/whatsapp/simulate", json={"type": "interactive", "button_id": "rtc_sole", "from": phone})

    sarvam_calls = []

    async def fake_sarvam_saaras(audio_bytes, language_code="kn-IN", ext=".ogg"):
        sarvam_calls.append({"bytes_len": len(audio_bytes), "language_code": language_code})
        return "ನನ್ನ ಬಳಿ ಎರಡು ಎಕರೆ ಇಪ್ಪತ್ತು ಗುಂಟೆ ಜಮೀನು ಇದೆ", "kn-IN"

    monkeypatch.setattr(whatsapp_bot, "_sarvam_stt_saaras", fake_sarvam_saaras)

    gemini_calls = []

    class FakeModels:
        def generate_content(self, model, contents, config=None):
            gemini_calls.append({"model": model, "contents": contents})
            return type("Resp", (), {"text": json.dumps({"acres": 2.0, "guntas": 20.0})})()

    class FakeGenaiClient:
        def __init__(self, *args, **kwargs):
            self.models = FakeModels()

    monkeypatch.setattr(config, "GEMINI_API_KEY", "mock_gemini_key")
    monkeypatch.setattr(whatsapp_bot.genai, "Client", FakeGenaiClient)

    dummy_ogg = b"OggS\x00\x02" + (b"A" * 150)
    r_audio = client.post(
        "/api/whatsapp/simulate",
        json={
            "type": "audio",
            "from": phone,
            "audio_base64": base64.b64encode(dummy_ogg).decode("ascii"),
        },
    )
    assert r_audio.status_code == 200
    res = r_audio.json()["result"]
    assert len(sarvam_calls) == 1
    assert len(gemini_calls) == 1
    assert res["whatsapp_onboarding_step"] == "awaiting_fruits_id"
    assert res["parsed_land"] == {"acres": 2.0, "guntas": 20.0}
    assert res["profile"]["land_acres"] == 2.0
    assert res["profile"]["land_guntas"] == 20.0
    # (2 + 20/40) * 0.404686 = 1.0117 ha -> "small"
    assert res["profile"]["farmer_category"] == "small"


def test_bhoomi_rtc_photo_autofill_whatsapp_and_web(isolated_client, monkeypatch):
    """
    Verify sending a Bhoomi RTC (Pahani) photo during awaiting_land_extent (WhatsApp)
    or via Web Scanner (/api/scan) extracts Acres/Guntas, updates farmer land profile,
    marks 'Digitally Signed RTC' checked, and advances WhatsApp onboarding to awaiting_fruits_id.
    """
    client, _ = isolated_client
    wa_phone = "919844556677"

    _mock_location_gemini(monkeypatch, "Karnataka", "Bengaluru")
    client.post("/api/whatsapp/simulate", json={"type": "text", "text": "hi", "from": wa_phone})
    client.post("/api/whatsapp/simulate", json={"type": "text", "text": "Bengaluru, Karnataka", "from": wa_phone})
    client.post("/api/whatsapp/simulate", json={"type": "interactive", "button_id": "lang_confirm_native", "from": wa_phone})
    client.post("/api/whatsapp/simulate", json={"type": "interactive", "button_id": "rtc_sole", "from": wa_phone})

    def fake_gemini_vision(**kwargs):
        return {
            "category": "rtc",
            "detected_mode": "rtc",
            "is_bhoomi_rtc": True,
            "is_blurry_or_unreadable": False,
            "title": "Karnataka Bhoomi RTC (Pahani)",
            "summary": "Survey No 42/2A: 4 Acres 0 Guntas owned by Ramesh Gowda.",
            "rtc_acres": 4.0,
            "rtc_guntas": 0.0,
            "rtc_survey_number": "42/2A",
            "rtc_owner_name": "Ramesh Gowda",
            "rtc_ownership_type": "sole_owner",
            "_model_used": "gemini-3.6-flash",
            "_weather_context": "Bengaluru",
        }

    monkeypatch.setattr(scan, "_call_gemini_vision", fake_gemini_vision)

    # 1. WhatsApp RTC Photo during awaiting_land_extent -> awaiting_fruits_id
    dummy_jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF" + (b"B" * 150)
    r_wa = client.post(
        "/api/whatsapp/simulate",
        json={
            "type": "image",
            "from": wa_phone,
            "caption": "My Bhoomi RTC pahani",
            "image_base64": base64.b64encode(dummy_jpg).decode("ascii"),
        },
    )
    assert r_wa.status_code == 200
    wa_res = r_wa.json()["result"]
    assert wa_res["mode"] == "rtc"
    assert wa_res["whatsapp_onboarding_step"] == "awaiting_fruits_id"
    assert wa_res["scan_result"]["rtc_checklist_marked"] is True
    assert wa_res["scan_result"]["profile_updated"]["land_acres"] == 4.0
    assert "Digitally Signed RTC" in wa_res["reply_text"]
    assert [b["reply"]["id"] for b in wa_res["interactive"]["action"]["buttons"]] == ["fruits_yes", "fruits_no"]

    elig_wa = client.get("/api/schemes/eligible", params={"user_id": wa_phone}).json()
    assert elig_wa["profile"]["land_acres"] == 4.0
    assert elig_wa["profile"]["rtc_ownership_type"] == "sole_owner"
    parihara_wa = next(s for s in elig_wa["schemes"] if s["scheme_code"] == "ka-parihara")
    assert "Digitally Signed RTC" in parihara_wa["checked_documents"]
    assert "Bhoomi RTC / Pahani" in parihara_wa["checked_documents"]

    # 2. Web Scanner RTC Upload (/api/scan)
    r_web = client.post(
        "/api/scan",
        files={"file": ("rtc_pahani.jpg", io.BytesIO(dummy_jpg), "image/jpeg")},
        data={"mode": "auto", "user_id": "web_rtc_farmer"},
    )
    assert r_web.status_code == 200
    web_data = r_web.json()
    assert web_data["mode"] == "rtc"
    assert web_data["result"]["profile_updated"]["land_acres"] == 4.0
    assert web_data["result"]["rtc_checklist_marked"] is True

    elig_web = client.get("/api/schemes/eligible", params={"user_id": "web_rtc_farmer"}).json()
    parihara_web = next(s for s in elig_web["schemes"] if s["scheme_code"] == "ka-parihara")
    assert "Digitally Signed RTC" in parihara_web["checked_documents"]


def test_deadline_alert_dispatcher_filtering_and_24h_window(isolated_client):
    """
    Verify POST /api/alerts/dispatch-whatsapp:
    - Finds schemes opening today or closing within 5 days
    - Filters strictly to eligible farmers
    - Lists deadline & pending documents
    - Respects 24h customer service window (text inside 24h, template outside 24h)
    """
    client, SessionMaker = isolated_client

    from routers.auth import create_access_token

    db = SessionMaker()
    try:
        u1 = models.User(
            role="farmer",
            full_name="Alert Farmer 1",
            phone_number="919900112233",
            pin_hash=database.hash_pin_salted("1234"),
            linked_entity_id="919900112233",
            is_verified=True,
        )
        u2 = models.User(
            role="farmer",
            full_name="Alert Farmer 2",
            phone_number="919900445566",
            pin_hash=database.hash_pin_salted("1234"),
            linked_entity_id="919900445566",
            is_verified=True,
        )
        db.add_all([u1, u2])
        db.commit()
        db.refresh(u1)
        db.refresh(u2)
        h1 = {"Authorization": f"Bearer {create_access_token(u1)}"}
        h2 = {"Authorization": f"Bearer {create_access_token(u2)}"}
    finally:
        db.close()

    r_p1 = client.post(
        "/api/profile/land",
        json={
            "user_id": "919900112233",
            "phone_number": "919900112233",
            "rtc_ownership_type": "sole_owner",
            "land_acres": 3.0,
            "land_guntas": 0.0,
            "has_fruits_id": True,
        },
        headers=h1,
    )
    assert r_p1.status_code == 200
    r_p2 = client.post(
        "/api/profile/land",
        json={
            "user_id": "919900445566",
            "phone_number": "919900445566",
            "rtc_ownership_type": "lease_tenant",
            "land_acres": 3.0,
            "land_guntas": 0.0,
            "has_fruits_id": False,
        },
        headers=h2,
    )
    assert r_p2.status_code == 200
    client.post(
        "/api/schemes/ka-parihara/checklist",
        json={"farmer_id": "919900112233", "document_name": "Aadhaar Card"},
    )

    db = SessionMaker()
    try:
        old_time = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=48)
        f2 = db.query(models.UserLocation).filter(models.UserLocation.user_id == "919900445566").first()
        f2.updated_at = old_time
        db.commit()
    finally:
        db.close()

    resp_a = client.post(
        "/api/alerts/dispatch-whatsapp",
        json={"target_date": "2026-12-02", "dry_run": True},
    )
    assert resp_a.status_code == 200
    data_a = resp_a.json()
    assert data_a["qualifying_schemes_count"] == 1
    assert data_a["dispatched_count"] == 1
    alert_a = data_a["alerts"][0]
    assert alert_a["phone_number"] == "919900112233"
    assert alert_a["scheme_code"] == "ka-parihara"
    assert alert_a["delivery_mode"] == "text"
    assert alert_a["within_24h_window"] is True
    assert alert_a["deadline"] == "2026-12-05"
    assert "Aadhaar Card" not in alert_a["pending_documents"]
    assert "Bhoomi RTC / Pahani" in alert_a["pending_documents"]

    resp_b = client.post(
        "/api/alerts/dispatch-whatsapp",
        json={"target_date": "2026-12-10", "dry_run": True},
    )
    assert resp_b.status_code == 200
    data_b = resp_b.json()

    f2_alerts = [a for a in data_b["alerts"] if a["phone_number"] == "919900445566"]
    f2_codes = {a["scheme_code"] for a in f2_alerts}
    assert "ka-ganga-kalyana" not in f2_codes
    assert "central-pmfby" in f2_codes
    for al in f2_alerts:
        assert al["within_24h_window"] is False
        assert al["delivery_mode"] == "template"
        assert al["payload"]["type"] == "template"
        assert al["payload"]["template"]["name"] == "scheme_deadline_alert"


def test_state_to_language_and_resolve_language_name():
    """Verify state-to-language mapping and spoken/typed language name resolution."""
    assert language_config.get_state_language("Karnataka") == "kn-IN"
    assert language_config.get_state_language("Uttar Pradesh") == "hi-IN"
    assert language_config.get_state_language("Madhya Pradesh") == "hi-IN"
    assert language_config.get_state_language("Andhra Pradesh") == "te-IN"
    assert language_config.get_state_language("Telangana") == "te-IN"
    assert language_config.get_state_language("Tamil Nadu") == "ta-IN"
    assert language_config.get_state_language("Maharashtra") == "mr-IN"
    assert language_config.get_state_language("Kerala") == "ml-IN"
    assert language_config.get_state_language("West Bengal") == "bn-IN"
    assert language_config.get_state_language("Gujarat") == "gu-IN"
    assert language_config.get_state_language("Punjab") == "pa-IN"
    assert language_config.get_state_language("Odisha") == "en-IN"

    assert language_config.resolve_language_name("Kannada") == "kn-IN"
    assert language_config.resolve_language_name("ಕನ್ನಡ") == "kn-IN"
    assert language_config.resolve_language_name("Tamil") == "ta-IN"
    assert language_config.resolve_language_name("தமிழ்") == "ta-IN"
    assert language_config.resolve_language_name("Hindi") == "hi-IN"
    assert language_config.resolve_language_name("हिन्दी") == "hi-IN"
    assert language_config.resolve_language_name("Telugu") == "te-IN"
    assert language_config.resolve_language_name("Marathi") == "mr-IN"
    assert language_config.resolve_language_name("Bengali") == "bn-IN"
    assert language_config.resolve_language_name("Gujarati") == "gu-IN"
    assert language_config.resolve_language_name("Punjabi") == "pa-IN"
