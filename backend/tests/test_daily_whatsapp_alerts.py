"""Tests for DB-backed daily WhatsApp alert deduplication, pure-script scheme localization, audio attachment, and cron security."""
import asyncio
import base64
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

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
import whatsapp_bot  # noqa: E402
from main import app  # noqa: E402
from routers import alerts, voice  # noqa: E402


@pytest.fixture()
def alerts_test_env(monkeypatch):
    """Isolated in-memory SQLite DB with seeded schemes/commodities for daily alert tests."""
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

    seed_db = TestingSessionLocal()
    try:
        seed_data.seed_notifications(seed_db, reference_now=datetime(2026, 12, 15, 9, 0, 0))
        seed_db.add(
            models.Commodity(
                name="Paddy (Fine)",
                category="grains_pulses",
                unit="quintal",
                current_price=2450.0,
                previous_price=2400.0,
                market="APMC Shimoga",
                state="Karnataka",
            )
        )
        seed_db.commit()
    finally:
        seed_db.close()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    voice.clear_tts_cache()
    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "SARVAM_API_KEY", "")
    monkeypatch.setattr(config, "ENABLE_SARVAM_TTS", False)
    monkeypatch.setattr(config, "DATA_GOV_API_KEY", "")
    monkeypatch.delenv("DATA_GOV_API_KEY", raising=False)
    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "")
    monkeypatch.delenv("CRON_SECRET", raising=False)
    monkeypatch.setattr(config, "CRON_SECRET", "")
    monkeypatch.setattr(
        alerts.agmarknet,
        "fetch_and_sync_agmarknet_prices",
        lambda db=None, state="Karnataka", limit=500, **kwargs: {
            "live": False,
            "key_configured": False,
            "state": state,
            "records_fetched": 0,
            "commodities_updated": 0,
            "synced_count": 0,
            "commodities": [],
            "skipped": True,
            "reason": "offline_test_stub",
        },
    )

    app.dependency_overrides[database.get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def _seed_kannada_farmer_with_session(SessionMaker, phone: str, within_24h: bool = True):
    now_utc = datetime.now(timezone.utc)
    ts = now_utc if within_24h else (now_utc - timedelta(hours=48))
    db = SessionMaker()
    try:
        db.add(
            models.UserLocation(
                user_id=phone,
                phone_number=phone,
                state="Karnataka",
                district="Shivamogga",
                location_name="Shivamogga, Karnataka",
                language_code="kn",
                rtc_ownership_type="sole_owner",
                land_acres=3.0,
                land_guntas=0.0,
                land_hectares=1.2141,
                farmer_category="small",
                has_fruits_id=True,
                whatsapp_onboarding_step="completed",
                updated_at=ts.replace(tzinfo=None),
            )
        )
        db.add(
            models.WhatsAppUserSession(
                phone_number=phone,
                language_code="kn",
                district="Shivamogga",
                updated_at=ts,
            )
        )
        db.commit()
    finally:
        db.close()


def test_daily_alert_dispatcher_10_calls_sends_only_once_per_user(alerts_test_env, monkeypatch):
    """Calling the daily alert dispatcher 10 times on the same IST day sends only 1 alert per user."""
    client, SessionMaker = alerts_test_env
    phone_a = "919845111001"
    phone_b = "919845111002"
    _seed_kannada_farmer_with_session(SessionMaker, phone_a, within_24h=True)
    _seed_kannada_farmer_with_session(SessionMaker, phone_b, within_24h=True)

    sent_text_messages = []
    sent_audio_messages = []

    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "mock_wa_token")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "1234567890")

    async def fake_synthesize(text, language_code="kn-IN"):
        return base64.b64encode(b"ID3" + b"\x00" * 600).decode("ascii")

    async def fake_upload(audio_bytes, mime_type="audio/mpeg"):
        return "media_daily_123"

    async def fake_send_audio(recipient_phone, media_id, is_voice_ogg=False):
        sent_audio_messages.append({"to": recipient_phone, "media_id": media_id, "is_voice_ogg": is_voice_ogg})
        return {"messages": [{"id": "wamid.audio.1"}]}

    async def fake_graph_post(payload, dry_run=False):
        sent_text_messages.append(payload)
        return {"status": "sent", "sent": True}

    monkeypatch.setattr(voice, "synthesize_speech", fake_synthesize)
    monkeypatch.setattr(whatsapp_bot, "upload_whatsapp_media", fake_upload)
    monkeypatch.setattr(whatsapp_bot, "send_whatsapp_audio", fake_send_audio)
    monkeypatch.setattr(alerts, "_send_graph_payload", fake_graph_post)

    # Call the daily dispatcher 10 times on the same IST date (2026-12-02)
    for _ in range(10):
        db = SessionMaker()
        try:
            res = asyncio.run(
                alerts.dispatch_daily_alerts(db=db, target_date="2026-12-02", dry_run=False)
            )
            assert res["status"] == "dispatched"
        finally:
            db.close()

    # Exactly 1 scheme text + 0 mandi texts = 1 text per user (2 total across 2 users)
    scheme_texts = [m for m in sent_text_messages if "ಯೋಜನೆ" in m["text"]["body"]]
    mandi_texts = [m for m in sent_text_messages if "ಮಾರುಕಟ್ಟೆ" in m["text"]["body"]]
    assert len(sent_text_messages) == 2
    assert len(scheme_texts) == 2
    assert len(mandi_texts) == 0
    assert len(sent_audio_messages) == 2

    # Verify DB deduplication state persisted on WhatsAppUserSession and DailyAlertDispatchLog
    db = SessionMaker()
    try:
        sess_a = db.query(models.WhatsAppUserSession).filter_by(phone_number=phone_a).first()
        assert sess_a.last_scheme_alert_date == date(2026, 12, 2)
        logs = db.query(models.DailyAlertDispatchLog).all()
        assert len(logs) == 2  # 2 users x scheme-only
        assert all(l.alert_type == "scheme" for l in logs)
    finally:
        db.close()


def test_kannada_session_receives_pure_kannada_scheme_text_without_english(alerts_test_env, monkeypatch):
    """Kannada (kn) WhatsAppUserSession receives 100% pure Kannada scheme text with zero English words."""
    _, SessionMaker = alerts_test_env
    phone = "919845222001"
    _seed_kannada_farmer_with_session(SessionMaker, phone, within_24h=True)

    async def fake_synthesize(text, language_code="kn-IN"):
        return base64.b64encode(b"ID3" + b"\x00" * 600).decode("ascii")

    monkeypatch.setattr(voice, "synthesize_speech", fake_synthesize)

    db = SessionMaker()
    try:
        res = asyncio.run(
            alerts.dispatch_whatsapp_alerts(db=db, target_date="2026-12-02", dry_run=True)
        )
    finally:
        db.close()

    assert res["dispatched_count"] == 1
    alert = res["alerts"][0]
    assert alert["language_code"] == "kn-IN"
    body_text = alert["payload"]["text"]["body"]

    # Pure Kannada script: zero ASCII English words, no numeric hyphen ranges, and no mandi/commodity rates
    assert "ಕರ್ನಾಟಕ ಪರಿಹಾರ" in body_text
    assert "ಯೋಜನೆ" in body_text
    assert "ಅರ್ಹತೆ" in body_text
    assert "ಕೊನೆಯ ದಿನಾಂಕ" in body_text
    assert "ಮಾರುಕಟ್ಟೆ" not in body_text
    assert "2450" not in body_text
    assert not re.search(r"[A-Za-z]", body_text), f"Unexpected English text found: {body_text}"
    assert not re.search(r"\d+\s*[-–]\s*\d+", body_text), f"Hyphen range found: {body_text}"


def test_scheme_alert_audio_upload_and_whatsapp_audio_payload_triggered(alerts_test_env, monkeypatch):
    """Within 24h CSW, scheme alert runs prepare_text_for_tts -> edge-tts -> /media upload -> type='audio'."""
    _, SessionMaker = alerts_test_env
    phone = "919845333001"
    _seed_kannada_farmer_with_session(SessionMaker, phone, within_24h=True)

    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "mock_wa_token")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "9988776655")

    tts_calls = []
    http_posts = []

    class FakeEdgeCommunicate:
        def __init__(self, text, voice=None):
            tts_calls.append({"text": text, "voice": voice})

        async def stream(self):
            yield {"type": "audio", "data": b"\xff\xfb\x90\x00" + b"\x00" * 2400}

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None, files=None, data=None):
            http_posts.append({"url": url, "json": json, "files": files, "data": data})
            if url.endswith("/media"):
                return type(
                    "Resp",
                    (),
                    {
                        "status_code": 200,
                        "text": '{"id":"wa_media_999"}',
                        "raise_for_status": lambda self: None,
                        "json": lambda self: {"id": "wa_media_999"},
                    },
                )()
            return type(
                "Resp",
                (),
                {
                    "status_code": 200,
                    "text": '{"messages":[{"id":"wamid.1"}]}',
                    "raise_for_status": lambda self: None,
                    "json": lambda self: {"messages": [{"id": "wamid.1"}]},
                },
            )()

    monkeypatch.setattr(voice.edge_tts, "Communicate", FakeEdgeCommunicate)
    monkeypatch.setattr(whatsapp_bot, "convert_audio_to_ogg_opus", lambda b: b"OggS" + b"\x00" * 600)
    monkeypatch.setattr(alerts.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(whatsapp_bot.httpx, "AsyncClient", FakeAsyncClient)

    db = SessionMaker()
    try:
        res = asyncio.run(
            alerts.dispatch_whatsapp_alerts(db=db, target_date="2026-12-02", dry_run=False)
        )
    finally:
        db.close()

    assert res["dispatched_count"] == 1
    assert len(tts_calls) >= 1
    assert all(c["voice"] == "kn-IN-SapnaNeural" for c in tts_calls)
    assert all(not re.search(r"[A-Za-z]", c["text"]) for c in tts_calls)

    # Verify sequence: 1) text message, 2) /media upload, 3) audio message with voice=True
    assert len(http_posts) == 3
    text_call, media_call, audio_call = http_posts
    assert text_call["url"].endswith("/9988776655/messages")
    assert text_call["json"]["type"] == "text"

    assert media_call["url"].endswith("/9988776655/media")
    assert media_call["data"]["messaging_product"] == "whatsapp"

    assert audio_call["url"].endswith("/9988776655/messages")
    assert audio_call["json"]["type"] == "audio"
    assert audio_call["json"]["audio"] == {"id": "wa_media_999", "voice": True}


def test_outside_24h_window_skips_session_audio_cleanly(alerts_test_env, monkeypatch):
    """Farmers outside the 24h window receive template message and skip session audio cleanly."""
    _, SessionMaker = alerts_test_env
    phone = "919845444001"
    _seed_kannada_farmer_with_session(SessionMaker, phone, within_24h=False)

    db = SessionMaker()
    try:
        res = asyncio.run(
            alerts.dispatch_whatsapp_alerts(db=db, target_date="2026-12-02", dry_run=True)
        )
    finally:
        db.close()

    assert res["dispatched_count"] == 1
    alert = res["alerts"][0]
    assert alert["within_24h_window"] is False
    assert alert["delivery_mode"] == "template"
    assert alert["payload"]["type"] == "template"
    assert alert["payload"]["template"]["language"]["code"] == "kn"
    assert alert["audio_result"]["status"] == "skipped_outside_24h_window"


def test_template_language_code_normalization():
    """Verify Meta WhatsApp template language normalization (kn-IN/kn_IN -> kn, hi-IN -> hi, en-IN -> en_US)."""
    assert alerts._map_whatsapp_template_language("kn-IN") == "kn"
    assert alerts._map_whatsapp_template_language("kn_IN") == "kn"
    assert alerts._map_whatsapp_template_language("kn") == "kn"
    assert alerts._map_whatsapp_template_language("hi-IN") == "hi"
    assert alerts._map_whatsapp_template_language("hi_IN") == "hi"
    assert alerts._map_whatsapp_template_language("te-IN") == "te"
    assert alerts._map_whatsapp_template_language("ta-IN") == "ta"
    assert alerts._map_whatsapp_template_language("mr-IN") == "mr"
    assert alerts._map_whatsapp_template_language("en-IN") == "en_US"
    assert alerts._map_whatsapp_template_language("en_US") == "en_US"
    assert alerts._map_whatsapp_template_language("en") == "en_US"

    # Also verify payload generation for a session stored with 'kn_IN'
    payload = alerts._build_whatsapp_alert_payload(
        recipient_phone="919845444099",
        scheme_dict={"title": "PMFBY", "application_end_date": "2026-12-05"},
        alert_reason="Closing in 3 day(s)",
        pending_docs=["Aadhaar Card"],
        within_24h=False,
        language_code="kn_IN",
    )
    assert payload["type"] == "template"
    assert payload["template"]["language"]["code"] == "kn"


def test_within_24h_window_sends_freeform_text_and_audio_without_template(alerts_test_env, monkeypatch):
    """Farmers with an active session within 24h receive free-form WhatsApp text + audio (never template)."""
    client, SessionMaker = alerts_test_env
    phone = "919845990001"
    _seed_kannada_farmer_with_session(SessionMaker, phone, within_24h=True)

    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "mock_wa_token")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    monkeypatch.setenv("CRON_SECRET", "cron-secret-24h-freeform")

    sent_payloads = []

    async def fake_synthesize(text, language_code="kn-IN"):
        return base64.b64encode(b"ID3" + b"\x00" * 600).decode("ascii")

    async def fake_upload(audio_bytes, mime_type="audio/mpeg"):
        return "media_freeform_01"

    async def fake_send_audio(recipient_phone, media_id, is_voice_ogg=False):
        return {"messages": [{"id": "wamid.audio.freeform"}]}

    async def fake_graph_post(payload, dry_run=False):
        sent_payloads.append(payload)
        return {"status": "sent", "sent": True}

    monkeypatch.setattr(voice, "synthesize_speech", fake_synthesize)
    monkeypatch.setattr(whatsapp_bot, "upload_whatsapp_media", fake_upload)
    monkeypatch.setattr(whatsapp_bot, "send_whatsapp_audio", fake_send_audio)
    monkeypatch.setattr(alerts, "_send_graph_payload", fake_graph_post)

    resp = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "cron-secret-24h-freeform"},
        json={"target_date": "2026-12-02", "dry_run": False},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["dispatched"] == 1
    assert body["failed"] == 0
    assert len(sent_payloads) == 1
    assert all(p["type"] == "text" for p in sent_payloads)
    assert "ಯೋಜನೆ" in sent_payloads[0]["text"]["body"]
    assert "ಮಾರುಕಟ್ಟೆ" not in sent_payloads[0]["text"]["body"]
    assert not any(p.get("template", {}).get("name") == "scheme_deadline_alert" for p in sent_payloads)


def test_scheme_alert_uses_freeform_when_phone_normalized_session_within_24h(alerts_test_env, monkeypatch):
    """If UserLocation (+91...) is stale (>24h) but WhatsAppUserSession/ProcessedWhatsAppMessage (91...) is within 24h, Scheme Alert sends free-form text (no template)."""
    client, SessionMaker = alerts_test_env
    old_ts = datetime.now(timezone.utc) - timedelta(hours=72)
    recent_ts = datetime.now(timezone.utc) - timedelta(hours=2)

    db = SessionMaker()
    try:
        db.add(
            models.UserLocation(
                user_id="+919845991111",
                phone_number="+919845991111",
                state="Karnataka",
                district="Hassan",
                language_code="kn",
                rtc_ownership_type="sole_owner",
                land_acres=2.0,
                land_guntas=0.0,
                land_hectares=0.81,
                farmer_category="marginal",
                has_fruits_id=True,
                whatsapp_onboarding_step="completed",
                updated_at=old_ts.replace(tzinfo=None),
            )
        )
        db.add(
            models.WhatsAppUserSession(
                phone_number="919845991111",
                language_code="kn",
                district="Hassan",
                updated_at=recent_ts,
            )
        )
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "mock_wa_token")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    monkeypatch.setenv("CRON_SECRET", "cron-secret-norm-24h")

    sent_payloads = []

    async def fake_synthesize(text, language_code="kn-IN"):
        return base64.b64encode(b"ID3" + b"\x00" * 600).decode("ascii")

    async def fake_upload(audio_bytes, mime_type="audio/mpeg"):
        return "media_norm_01"

    async def fake_send_audio(recipient_phone, media_id, is_voice_ogg=False):
        return {"messages": [{"id": "wamid.audio.norm"}]}

    async def fake_graph_post(payload, dry_run=False):
        sent_payloads.append(payload)
        return {"status": "sent", "sent": True}

    monkeypatch.setattr(voice, "synthesize_speech", fake_synthesize)
    monkeypatch.setattr(whatsapp_bot, "upload_whatsapp_media", fake_upload)
    monkeypatch.setattr(whatsapp_bot, "send_whatsapp_audio", fake_send_audio)
    monkeypatch.setattr(alerts, "_send_graph_payload", fake_graph_post)

    resp = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "cron-secret-norm-24h"},
        json={"target_date": "2026-12-02", "dry_run": False},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["dispatched"] == 1
    assert len(sent_payloads) == 1
    assert all(p["type"] == "text" for p in sent_payloads)
    assert "ಮಾರುಕಟ್ಟೆ" not in sent_payloads[0]["text"]["body"]


def test_dispatch_daily_force_resend_bypasses_deduplication(alerts_test_env, monkeypatch):
    """force_resend=True re-dispatches alerts even when records already exist for target_date."""
    client, SessionMaker = alerts_test_env
    phone = "919845992222"
    _seed_kannada_farmer_with_session(SessionMaker, phone, within_24h=True)

    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "mock_wa_token")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    monkeypatch.setenv("CRON_SECRET", "cron-secret-force-resend")

    sent_payloads = []

    async def fake_synthesize(text, language_code="kn-IN"):
        return base64.b64encode(b"ID3" + b"\x00" * 600).decode("ascii")

    async def fake_upload(audio_bytes, mime_type="audio/mpeg"):
        return "media_force_01"

    async def fake_send_audio(recipient_phone, media_id, is_voice_ogg=False):
        return {"messages": [{"id": "wamid.audio.force"}]}

    async def fake_graph_post(payload, dry_run=False):
        sent_payloads.append(payload)
        return {"status": "sent", "sent": True}

    monkeypatch.setattr(voice, "synthesize_speech", fake_synthesize)
    monkeypatch.setattr(whatsapp_bot, "upload_whatsapp_media", fake_upload)
    monkeypatch.setattr(whatsapp_bot, "send_whatsapp_audio", fake_send_audio)
    monkeypatch.setattr(alerts, "_send_graph_payload", fake_graph_post)

    # 1. Initial scheduled run
    r1 = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "cron-secret-force-resend"},
        json={"target_date": "2026-12-02", "dry_run": False},
    )
    assert r1.status_code == 200
    assert r1.json()["dispatched"] == 1
    assert r1.json()["skipped_duplicates"] == 0

    # 2. Normal repeat (force_resend defaults to False) -> deduplicated
    r2 = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "cron-secret-force-resend"},
        json={"target_date": "2026-12-02", "dry_run": False},
    )
    assert r2.status_code == 200
    assert r2.json()["dispatched"] == 0
    assert r2.json()["skipped_duplicates"] == 1

    # 3. Manual test run with force_resend=True -> re-dispatches without skipping duplicates
    r3 = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "cron-secret-force-resend"},
        json={"target_date": "2026-12-02", "dry_run": False, "force_resend": True},
    )
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["ok"] is True
    assert d3["dispatched"] == 1
    assert d3["skipped_duplicates"] == 0
    assert d3["failed"] == 0
    assert len(sent_payloads) == 2


def test_failed_meta_sends_do_not_block_retries_as_duplicates(alerts_test_env, monkeypatch):
    """Failed Meta API sends (e.g. HTTP 404 / #132001) are NOT skipped as duplicates on retry."""
    client, SessionMaker = alerts_test_env
    phone = "919845990002"
    _seed_kannada_farmer_with_session(SessionMaker, phone, within_24h=False)

    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "mock_wa_token")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    monkeypatch.setenv("CRON_SECRET", "cron-secret-retry-test")

    attempt_state = {"should_fail": True}

    async def fake_graph_post(payload, dry_run=False):
        if attempt_state["should_fail"]:
            return {
                "status": "error",
                "sent": False,
                "error": '{"error":{"message":"(#132001) Template name does not exist in the translation","code":132001}}',
            }
        return {"status": "sent", "sent": True}

    monkeypatch.setattr(alerts, "_send_graph_payload", fake_graph_post)

    # 1st attempt: Meta returns #132001 error -> counted in failed, NOT marked dispatched
    r1 = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "cron-secret-retry-test"},
        json={"target_date": "2026-12-02", "dry_run": False},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["ok"] is False
    assert d1["dispatched"] == 0
    assert d1["skipped_duplicates"] == 0
    assert d1["failed"] == 1

    # 2nd attempt (retry on same IST date after fix): MUST NOT be skipped as duplicate!
    attempt_state["should_fail"] = False
    r2 = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "cron-secret-retry-test"},
        json={"target_date": "2026-12-02", "dry_run": False},
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["ok"] is True
    assert d2["dispatched"] == 1
    assert d2["skipped_duplicates"] == 0
    assert d2["failed"] == 0

    # 3rd attempt (same IST date after successful send): now deduplicated!
    r3 = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "cron-secret-retry-test"},
        json={"target_date": "2026-12-02", "dry_run": False},
    )
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["ok"] is True
    assert d3["dispatched"] == 0
    assert d3["skipped_duplicates"] == 1
    assert d3["failed"] == 0


def test_dispatch_daily_endpoint_cron_secret_and_health_safety(alerts_test_env, monkeypatch):
    """POST /api/alerts/dispatch-daily validates X-Cron-Secret, returns immediately, and /health never sends alerts."""
    client, SessionMaker = alerts_test_env
    phone = "919845555001"
    _seed_kannada_farmer_with_session(SessionMaker, phone, within_24h=True)

    async def fake_synthesize(text, language_code="kn-IN"):
        return base64.b64encode(b"ID3" + b"\x00" * 600).decode("ascii")

    monkeypatch.setattr(voice, "synthesize_speech", fake_synthesize)

    # 1. /health pings must never create dispatch logs or trigger alerts
    for _ in range(3):
        h1 = client.get("/health")
        h2 = client.get("/api/health")
        assert h1.status_code == 200
        assert h2.status_code == 200

    db = SessionMaker()
    try:
        assert db.query(models.DailyAlertDispatchLog).count() == 0
    finally:
        db.close()

    # 2. When CRON_SECRET is configured, missing/wrong X-Cron-Secret is rejected with 403
    monkeypatch.setenv("CRON_SECRET", "super-secret-9am-ist")
    r_missing = client.post("/api/alerts/dispatch-daily", json={"target_date": "2026-12-02", "dry_run": True})
    assert r_missing.status_code == 403

    r_wrong = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "wrong-secret"},
        json={"target_date": "2026-12-02", "dry_run": True},
    )
    assert r_wrong.status_code == 403

    # 3. Valid X-Cron-Secret dispatches alerts and returns a compact (< 2 KB) summary payload
    r_ok = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "super-secret-9am-ist"},
        json={"target_date": "2026-12-02", "dry_run": True},
    )
    assert r_ok.status_code == 200
    assert len(r_ok.content) < 2048
    body = r_ok.json()
    assert set(body.keys()) == {"ok", "alert_date", "dispatched", "skipped_duplicates", "failed", "message"}
    assert body["ok"] is True
    assert body["alert_date"] == "2026-12-02"
    assert body["dispatched"] == 1
    assert body["skipped_duplicates"] == 0
    assert body["failed"] == 0
    assert isinstance(body["message"], str) and body["message"]

    # 4. Repeat trigger on the same IST date deduplicates cleanly with compact summary
    r_repeat = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "super-secret-9am-ist"},
        json={"target_date": "2026-12-02", "dry_run": True},
    )
    assert r_repeat.status_code == 200
    assert len(r_repeat.content) < 2048
    repeat_body = r_repeat.json()
    assert repeat_body["ok"] is True
    assert repeat_body["alert_date"] == "2026-12-02"
    assert repeat_body["dispatched"] == 0
    assert repeat_body["skipped_duplicates"] == 1
    assert repeat_body["failed"] == 0

    db = SessionMaker()
    try:
        logs = db.query(models.DailyAlertDispatchLog).filter_by(phone_number=phone).all()
        assert {l.alert_type for l in logs} == {"scheme"}
    finally:
        db.close()


def test_dispatch_daily_alerts_isolates_agmarknet_db_errors_and_avoids_pending_rollback(alerts_test_env, monkeypatch):
    """If Agmarknet sync hits IntegrityError/DB error, dispatch_daily_alerts rolls back cleanly and still sends alerts."""
    from sqlalchemy.exc import IntegrityError

    _, SessionMaker = alerts_test_env
    phone = "919845666001"
    _seed_kannada_farmer_with_session(SessionMaker, phone, within_24h=True)

    async def fake_synthesize(text, language_code="kn-IN"):
        return base64.b64encode(b"ID3" + b"\x00" * 600).decode("ascii")

    def failing_agmarknet_sync(db=None, state="Karnataka", limit=500, **kwargs):
        # Simulate a broken transaction state on the shared session before raising IntegrityError
        if db is not None:
            db.add(
                models.DailyAlertDispatchLog(
                    phone_number="dup_probe",
                    alert_type="scheme",
                    alert_date_ist=date(2026, 12, 2),
                    delivery_status="probe",
                )
            )
            db.flush()
        raise IntegrityError("INSERT INTO market_price_history", {}, Exception("UNIQUE constraint failed"))

    monkeypatch.setattr(voice, "synthesize_speech", fake_synthesize)
    monkeypatch.setattr(alerts.agmarknet, "fetch_and_sync_agmarknet_prices", failing_agmarknet_sync)

    db = SessionMaker()
    try:
        res = asyncio.run(
            alerts.dispatch_daily_alerts(db=db, target_date="2026-12-02", dry_run=True)
        )
        assert res["status"] == "dispatched"
        assert res["agmarknet_sync"]["live"] is False
        assert res["dispatched"] == 1
        assert res["scheme_alerts"]["dispatched_count"] == 1
        assert "mandi_alerts" not in res
    finally:
        db.close()


def test_dispatch_daily_endpoint_compact_payload_with_many_users_and_dedup(alerts_test_env, monkeypatch):
    """Even with many recipients, /api/alerts/dispatch-daily stays < 2 KB and deduplicates repeats."""
    client, SessionMaker = alerts_test_env
    for idx in range(12):
        _seed_kannada_farmer_with_session(SessionMaker, f"919845770{idx:03d}", within_24h=True)

    async def fake_synthesize(text, language_code="kn-IN"):
        return base64.b64encode(b"ID3" + b"\x00" * 600).decode("ascii")

    monkeypatch.setattr(voice, "synthesize_speech", fake_synthesize)
    monkeypatch.setenv("CRON_SECRET", "cron-secret-many-users")

    r1 = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "cron-secret-many-users"},
        json={"target_date": "2026-12-02", "dry_run": True},
    )
    assert r1.status_code == 200
    assert len(r1.content) < 2048
    d1 = r1.json()
    assert set(d1.keys()) == {"ok", "alert_date", "dispatched", "skipped_duplicates", "failed", "message"}
    assert "alerts" not in d1
    assert d1["ok"] is True
    assert d1["alert_date"] == "2026-12-02"
    assert d1["dispatched"] == 12
    assert d1["skipped_duplicates"] == 0
    assert d1["failed"] == 0

    r2 = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "cron-secret-many-users"},
        json={"target_date": "2026-12-02", "dry_run": True},
    )
    assert r2.status_code == 200
    assert len(r2.content) < 2048
    d2 = r2.json()
    assert d2["ok"] is True
    assert d2["dispatched"] == 0
    assert d2["skipped_duplicates"] == 12
    assert d2["failed"] == 0

    db = SessionMaker()
    try:
        assert db.query(models.DailyAlertDispatchLog).count() == 12
        assert db.query(models.DailyAlertDispatchLog).filter_by(alert_type="mandi").count() == 0
    finally:
        db.close()


def test_dispatch_daily_endpoint_logs_errors_and_returns_compact_failure_summary(alerts_test_env, monkeypatch, caplog):
    """Per-recipient failures are logged server-side and counted in 'failed' without verbose response dumps."""
    client, SessionMaker = alerts_test_env
    phone_ok = "919845880001"
    phone_fail = "919845880002"
    _seed_kannada_farmer_with_session(SessionMaker, phone_ok, within_24h=True)
    _seed_kannada_farmer_with_session(SessionMaker, phone_fail, within_24h=True)

    async def fake_synthesize(text, language_code="kn-IN"):
        return base64.b64encode(b"ID3" + b"\x00" * 600).decode("ascii")

    huge_error_dump = "VERBOSE_META_TRACEBACK_" + ("X" * 5000)

    async def fake_graph_post(payload, dry_run=False):
        if payload.get("to") == phone_fail:
            return {"status": "error", "sent": False, "error": huge_error_dump}
        return {"status": "sent", "sent": True}

    monkeypatch.setattr(voice, "synthesize_speech", fake_synthesize)
    monkeypatch.setattr(alerts, "_send_graph_payload", fake_graph_post)
    monkeypatch.setenv("CRON_SECRET", "cron-secret-fail-probe")

    alerts.logger.disabled = False
    alerts.logger.propagate = True
    with caplog.at_level("INFO", logger=alerts.logger.name):
        resp = client.post(
            "/api/alerts/dispatch-daily",
            headers={"X-Cron-Secret": "cron-secret-fail-probe"},
            json={"target_date": "2026-12-02", "dry_run": False},
        )

    assert resp.status_code == 200
    assert len(resp.content) < 2048
    body = resp.json()
    assert set(body.keys()) == {"ok", "alert_date", "dispatched", "skipped_duplicates", "failed", "message"}
    assert body["ok"] is False
    assert body["alert_date"] == "2026-12-02"
    assert body["dispatched"] == 1
    assert body["failed"] == 1
    assert "VERBOSE_META_TRACEBACK_" not in resp.text

    # Verify detailed error and outcomes were logged server-side and recorded in DB
    assert any("VERBOSE_META_TRACEBACK_" in rec.message for rec in caplog.records)
    db = SessionMaker()
    try:
        failed_logs = db.query(models.DailyAlertDispatchLog).filter_by(phone_number=phone_fail).all()
        assert len(failed_logs) == 1
        assert failed_logs[0].alert_type == "scheme"
        assert failed_logs[0].delivery_status == "failed"
    finally:
        db.close()


def test_daily_dispatch_excludes_commodity_prices_and_tailors_by_location_and_language(alerts_test_env, monkeypatch):
    """Daily dispatch sends only location- and language-tailored scheme/subsidy alerts (zero mandi/commodity prices)."""
    client, SessionMaker = alerts_test_env
    now_utc = datetime.now(timezone.utc)

    # Seed a Karnataka farmer (Kannada) and a Maharashtra farmer (Marathi)
    db = SessionMaker()
    try:
        db.add(
            models.UserLocation(
                user_id="919845100001",
                phone_number="919845100001",
                state="Karnataka",
                district="Shivamogga",
                location_name="Shivamogga, Karnataka",
                language_code="kn",
                rtc_ownership_type="sole_owner",
                land_acres=2.5,
                land_guntas=0.0,
                land_hectares=1.0117,
                farmer_category="small",
                has_fruits_id=True,
                whatsapp_onboarding_step="completed",
                updated_at=now_utc.replace(tzinfo=None),
            )
        )
        db.add(
            models.WhatsAppUserSession(
                phone_number="919845100001",
                language_code="kn",
                district="Shivamogga",
                updated_at=now_utc,
            )
        )
        db.add(
            models.UserLocation(
                user_id="919820200002",
                phone_number="919820200002",
                state="Maharashtra",
                district="Pune",
                location_name="Pune, Maharashtra",
                language_code="mr",
                rtc_ownership_type="sole_owner",
                land_acres=2.5,
                land_guntas=0.0,
                land_hectares=1.0117,
                farmer_category="small",
                has_fruits_id=False,
                whatsapp_onboarding_step="completed",
                updated_at=now_utc.replace(tzinfo=None),
            )
        )
        db.add(
            models.WhatsAppUserSession(
                phone_number="919820200002",
                language_code="mr",
                district="Pune",
                updated_at=now_utc,
            )
        )
        db.commit()
    finally:
        db.close()

    sent_payloads = []
    tts_inputs = []

    monkeypatch.setattr(config, "WHATSAPP_ACCESS_TOKEN", "mock_wa_token")
    monkeypatch.setattr(config, "WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    monkeypatch.setenv("CRON_SECRET", "cron-secret-scheme-only")

    async def fake_synthesize(text, language_code="kn-IN"):
        tts_inputs.append({"text": text, "language_code": language_code})
        return base64.b64encode(b"ID3" + b"\x00" * 600).decode("ascii")

    async def fake_upload(audio_bytes, mime_type="audio/mpeg"):
        return "media_scheme_only"

    async def fake_send_audio(recipient_phone, media_id, is_voice_ogg=False):
        return {"messages": [{"id": "wamid.audio.scheme"}]}

    async def fake_graph_post(payload, dry_run=False):
        sent_payloads.append(payload)
        return {"status": "sent", "sent": True}

    monkeypatch.setattr(voice, "synthesize_speech", fake_synthesize)
    monkeypatch.setattr(whatsapp_bot, "upload_whatsapp_media", fake_upload)
    monkeypatch.setattr(whatsapp_bot, "send_whatsapp_audio", fake_send_audio)
    monkeypatch.setattr(alerts, "_send_graph_payload", fake_graph_post)

    # On 2026-12-10, central-pmfby (All India) closes today, while ka-parihara (Karnataka) already closed.
    resp = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "cron-secret-scheme-only"},
        json={"target_date": "2026-12-10", "dry_run": False},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["dispatched"] == 2
    assert body["failed"] == 0

    by_phone = {p["to"]: p["text"]["body"] for p in sent_payloads}
    assert len(by_phone) == 2

    # Kannada farmer gets Kannada scheme alert; Marathi farmer gets Marathi scheme alert
    assert "ಪ್ರಧಾನ ಮಂತ್ರಿ ಫಸಲ್ ಬಿಮಾ ಯೋಜನೆ" in by_phone["919845100001"]
    assert "प्रधानमंत्री पीक विमा योजना" in by_phone["919820200002"]

    # Neither WhatsApp text nor TTS audio contains commodity/mandi price figures
    for text_body in by_phone.values():
        assert "2450" not in text_body
        assert "ಮಾರುಕಟ್ಟೆ" not in text_body
        assert "मंडी" not in text_body
        assert "बाजारभाव" not in text_body
    for tts in tts_inputs:
        assert "2450" not in tts["text"]
        assert "ಮಾರುಕಟ್ಟೆ" not in tts["text"]
        assert "बाजारभाव" not in tts["text"]

    # On 2026-12-02, ka-parihara (Karnataka) qualifies, so only the Karnataka farmer receives it (not Maharashtra farmer)
    sent_payloads.clear()
    tts_inputs.clear()
    resp_ka = client.post(
        "/api/alerts/dispatch-daily",
        headers={"X-Cron-Secret": "cron-secret-scheme-only"},
        json={"target_date": "2026-12-02", "dry_run": False},
    )
    assert resp_ka.status_code == 200
    assert resp_ka.json()["dispatched"] == 1
    assert len(sent_payloads) == 1
    assert sent_payloads[0]["to"] == "919845100001"
    assert "ಕರ್ನಾಟಕ ಪರಿಹಾರ" in sent_payloads[0]["text"]["body"]

    db = SessionMaker()
    try:
        logs = db.query(models.DailyAlertDispatchLog).all()
        assert len(logs) == 3
        assert all(l.alert_type == "scheme" for l in logs)
    finally:
        db.close()
