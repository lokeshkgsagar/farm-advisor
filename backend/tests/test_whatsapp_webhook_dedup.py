"""Unit tests for WhatsApp Cloud API webhook deduplication, signature verification, and background execution."""
import hashlib
import hmac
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

import database  # noqa: E402
import models  # noqa: E402
import whatsapp_bot  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture()
def webhook_client(monkeypatch):
    """Isolated TestClient backed by an in-memory SQLite database."""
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

    monkeypatch.setattr(database, "SessionLocal", TestingSessionLocal)
    monkeypatch.delenv("WHATSAPP_APP_SECRET", raising=False)
    monkeypatch.setattr("config.WHATSAPP_APP_SECRET", "")
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        client = TestClient(app)
        yield client, TestingSessionLocal
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def _meta_payload(message_id: str, sender_phone: str = "919876543210", text_body: str = "Areca price?") -> dict:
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
                            "messages": [
                                {
                                    "from": sender_phone,
                                    "id": message_id,
                                    "timestamp": "1732523456",
                                    "type": "text",
                                    "text": {"body": text_body},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


def test_duplicate_message_id_processed_once_and_returns_200(webhook_client, monkeypatch):
    """Sending the same message_id twice returns 200 both times but runs background processing once."""
    client, TestingSessionLocal = webhook_client
    processed_calls = []
    session_events = []

    orig_session_local = TestingSessionLocal

    def tracked_session_local():
        sess = orig_session_local()
        orig_close = sess.close
        session_events.append("opened")

        def tracked_close():
            session_events.append("closed")
            return orig_close()

        sess.close = tracked_close
        return sess

    monkeypatch.setattr(database, "SessionLocal", tracked_session_local)

    async def fake_process_message(msg, from_number):
        processed_calls.append({"message_id": msg.get("id"), "from": from_number})
        return {"status": "ok"}

    monkeypatch.setattr(whatsapp_bot, "process_whatsapp_incoming_message", fake_process_message)

    payload = _meta_payload("wamid.duplicate.test.001", sender_phone="919845011223")

    first = client.post("/api/whatsapp/webhook", json=payload)
    second = client.post("/api/whatsapp/webhook", json=payload)

    assert first.status_code == 200
    assert first.json() == {"status": "received"}
    assert second.status_code == 200
    assert second.json() == {"status": "received"}

    assert processed_calls == [{"message_id": "wamid.duplicate.test.001", "from": "919845011223"}]
    assert session_events == ["opened", "closed"]

    db = TestingSessionLocal()
    try:
        rows = db.query(models.ProcessedWhatsAppMessage).all()
        assert len(rows) == 1
        assert rows[0].message_id == "wamid.duplicate.test.001"
        assert rows[0].sender_phone == "919845011223"
        assert rows[0].created_at is not None
    finally:
        db.close()


def test_distinct_message_ids_each_processed(webhook_client, monkeypatch):
    """Distinct message_ids are each accepted and processed once."""
    client, _ = webhook_client
    processed_ids = []

    async def fake_process_message(msg, from_number):
        processed_ids.append(msg.get("id"))
        return {"status": "ok"}

    monkeypatch.setattr(whatsapp_bot, "process_whatsapp_incoming_message", fake_process_message)

    r1 = client.post("/api/whatsapp/webhook", json=_meta_payload("wamid.unique.1"))
    r2 = client.post("/api/whatsapp/webhook", json=_meta_payload("wamid.unique.2"))

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert processed_ids == ["wamid.unique.1", "wamid.unique.2"]


def test_webhook_signature_verification(webhook_client, monkeypatch):
    """When WHATSAPP_APP_SECRET is set, invalid/missing signatures return 403 and valid ones succeed."""
    client, _ = webhook_client
    app_secret = "test_meta_app_secret_123"
    monkeypatch.setenv("WHATSAPP_APP_SECRET", app_secret)

    processed_ids = []

    async def fake_process_message(msg, from_number):
        processed_ids.append(msg.get("id"))
        return {"status": "ok"}

    monkeypatch.setattr(whatsapp_bot, "process_whatsapp_incoming_message", fake_process_message)

    raw_body = json.dumps(_meta_payload("wamid.signed.001")).encode("utf-8")

    # Missing signature -> 403
    missing_resp = client.post(
        "/api/whatsapp/webhook",
        content=raw_body,
        headers={"Content-Type": "application/json"},
    )
    assert missing_resp.status_code == 403

    # Invalid signature -> 403
    bad_resp = client.post(
        "/api/whatsapp/webhook",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": "sha256=deadbeef",
        },
    )
    assert bad_resp.status_code == 403
    assert processed_ids == []

    # Valid signature -> 200 and processes once; retry -> 200 and skipped
    valid_sig = "sha256=" + hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    ok_resp = client.post(
        "/api/whatsapp/webhook",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": valid_sig,
        },
    )
    retry_resp = client.post(
        "/api/whatsapp/webhook",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": valid_sig,
        },
    )

    assert ok_resp.status_code == 200
    assert ok_resp.json() == {"status": "received"}
    assert retry_resp.status_code == 200
    assert retry_resp.json() == {"status": "received"}
    assert processed_ids == ["wamid.signed.001"]
