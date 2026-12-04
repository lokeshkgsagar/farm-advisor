"""Tests for hardened /api/scan Pydantic response_schema, structured parsing, and low-confidence retake handling."""
import io
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import config  # noqa: E402
import location_service  # noqa: E402
from main import app  # noqa: E402
from routers import scan  # noqa: E402


def _patch_gemini_vision(monkeypatch, raw_response_text: str):
    """Patch google.genai.Client and weather sync helper, capturing GenerateContentConfig."""
    import google.genai as genai_pkg

    captured = []

    class FakeModels:
        def generate_content(self, model, contents, config=None):
            captured.append({"model": model, "contents": contents, "config": config})
            return type("Resp", (), {"text": raw_response_text})()

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.models = FakeModels()

    monkeypatch.setattr(config, "GEMINI_API_KEY", "test_gemini_key")
    monkeypatch.setattr(genai_pkg, "Client", FakeClient)
    monkeypatch.setattr(
        location_service,
        "fetch_live_weather_sync",
        lambda *a, **kw: {"summary_text": "27C, Humidity 68%, Calm Wind"},
    )
    return captured


def _dummy_upload():
    return {"file": ("leaf.jpg", io.BytesIO(b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"A" * 64), "image/jpeg")}


def test_scan_schema_bounds_validation():
    """ScanResultSchema enforces confidence_score bounds 0.0..1.0."""
    valid = scan.ScanResultSchema(
        confidence_score=0.75,
        is_clear_image=True,
        identified_subject="Paddy",
        summary="Healthy crop",
    )
    assert valid.confidence_score == 0.75

    with pytest.raises(ValidationError):
        scan.ScanResultSchema(
            confidence_score=1.2,
            is_clear_image=True,
            identified_subject="Paddy",
            summary="Invalid score",
        )

    with pytest.raises(ValidationError):
        scan.ScanResultSchema(
            confidence_score=-0.1,
            is_clear_image=True,
            identified_subject="Paddy",
            summary="Invalid score",
        )


def test_scan_passes_pydantic_response_schema_and_parses_structured_output(monkeypatch):
    """Verify /api/scan passes ScanResultSchema as response_schema and maps backward-compatible UI & follow-up fields."""
    payload = {
        "confidence_score": 0.94,
        "is_clear_image": True,
        "retake_reason": None,
        "identified_subject": "Confidor (Imidacloprid 17.8% SL)",
        "summary": "Systemic insecticide effective against sucking pests like aphids, whiteflies, and thrips.",
        "dosage_per_acre": "100 ml per acre in 200L water",
        "dosage_per_barrel": "100 ml per 200L barrel (7.5 ml per 15L knapsack tank)",
        "safety_and_weather_notes": [
            "Wear gloves, mask, and goggles while mixing and spraying.",
            "Highly toxic to honeybees; avoid spraying during peak flowering.",
            "Do not spray if rain is expected within 4 hours.",
        ],
        "action_steps": [
            "Mix 0.5 ml per litre of clean water.",
            "Spray evenly on the underside of leaves in early morning.",
            "Observe 21-day Pre-Harvest Interval before picking.",
        ],
    }
    captured = _patch_gemini_vision(monkeypatch, json.dumps(payload))

    client = TestClient(app)
    resp = client.post(
        "/api/scan",
        files=_dummy_upload(),
        data={"mode": "agrochemical", "language": "en-IN", "question": "How much per barrel?"},
    )
    assert resp.status_code == 200
    assert len(captured) == 1
    cfg = captured[0]["config"]
    assert cfg.response_mime_type == "application/json"
    assert cfg.response_schema is scan.ScanResultSchema

    body = resp.json()
    assert body["mode"] == "agrochemical"
    res = body["result"]
    assert res == body["analysis"]

    # New structured fields
    assert res["confidence_score"] == 0.94
    assert res["is_clear_image"] is True
    assert res["retake_reason"] is None
    assert res["identified_subject"] == "Confidor (Imidacloprid 17.8% SL)"
    assert res["dosage_per_acre"] == "100 ml per acre in 200L water"
    assert res["dosage_per_barrel"] == "100 ml per 200L barrel (7.5 ml per 15L knapsack tank)"
    assert len(res["safety_and_weather_notes"]) == 3
    assert len(res["action_steps"]) == 3

    # Backward-compatible React single-box fields
    assert res["is_blurry_or_unreadable"] is False
    assert res["title"] == "Confidor (Imidacloprid 17.8% SL)"
    assert res["product_name"] == "Confidor (Imidacloprid 17.8% SL)"
    assert res["purpose"] == payload["summary"]
    assert res["uses"] == payload["action_steps"]
    assert res["uses_or_symptoms"] == payload["action_steps"]
    assert res["safety_cautions"] == payload["safety_and_weather_notes"]
    assert res["dosage"]["per_acre"] == "100 ml per acre in 200L water"
    assert res["dosage"]["per_barrel_200L"] == "100 ml per 200L barrel (7.5 ml per 15L knapsack tank)"
    assert "100 ml per acre" in res["dosage_and_method"]

    # Follow-up chat continuation with the returned analysis context
    _patch_gemini_vision(monkeypatch, "Mix 100 ml in 200L barrel (0.5 ml/L) and spray in calm morning weather.")
    followup_resp = client.post(
        "/api/scan/follow-up",
        json={
            "question": "Can I mix this with foliar urea?",
            "mode": body["mode"],
            "language": "en-IN",
            "scan_context": body["analysis"],
            "history": [],
        },
    )
    assert followup_resp.status_code == 200
    assert "200L barrel" in followup_resp.json()["reply"]


def test_scan_blurry_photo_uses_localized_retake_reason_and_clears_dosage(monkeypatch):
    """When is_clear_image is false, /api/scan surfaces localized retake_reason and clears guessed dosages."""
    kannada_retake = "ಫೋಟೋ ತುಂಬಾ ಮಸುಕಾಗಿದೆ. ದಯವಿಟ್ಟು ಹಗಲು ಬೆಳಕಿನಲ್ಲಿ ಎಲೆಯ ಹತ್ತಿರದ ಸ್ಪಷ್ಟ ಫೋಟೋವನ್ನು ಮತ್ತೆ ತೆಗೆಯಿರಿ."
    payload = {
        "confidence_score": 0.28,
        "is_clear_image": False,
        "retake_reason": kannada_retake,
        "identified_subject": "Unclear Leaf",
        "summary": "Blur",
        "dosage_per_acre": "500 ml/acre (guessed)",
        "dosage_per_barrel": "500 ml/barrel (guessed)",
        "safety_and_weather_notes": [],
        "action_steps": ["Guessed step should be suppressed"],
        "category": "blurry",
    }
    _patch_gemini_vision(monkeypatch, json.dumps(payload))

    client = TestClient(app)
    resp = client.post(
        "/api/scan",
        files=_dummy_upload(),
        data={"mode": "auto", "language": "kn-IN"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["mode"] == "blurry"
    res = body["result"]
    assert res["is_clear_image"] is False
    assert res["confidence_score"] == 0.28
    assert res["is_blurry_or_unreadable"] is True
    assert res["needs_retake"] is True
    assert res["retake_reason"] == kannada_retake
    assert res["retake_photo_message"] == kannada_retake
    assert res["formatted_whatsapp_reply"] == kannada_retake
    assert res["dosage_per_acre"] is None
    assert res["dosage_per_barrel"] is None
    assert res["dosage"] is None
    assert res["action_steps"] == []


@pytest.mark.parametrize(
    "lang_code,expected_script_snippet",
    [
        ("hi-IN", "फ़ोटो"),
        ("kn-IN", "ಫೋಟೋ"),
        ("en-IN", "blurry, dark, or unclear"),
    ],
)
def test_scan_low_confidence_below_threshold_triggers_localized_retake(monkeypatch, lang_code, expected_script_snippet):
    """Even if is_clear_image=True and retake_reason=None, confidence_score < 0.55 triggers localized retake prompt."""
    payload = {
        "confidence_score": 0.54,
        "is_clear_image": True,
        "retake_reason": None,
        "identified_subject": "Uncertain Spot",
        "summary": "Low confidence guess",
        "dosage_per_acre": "250 ml per acre",
        "dosage_per_barrel": "250 ml per 200L barrel",
        "safety_and_weather_notes": [],
        "action_steps": ["Tentative spray"],
        "category": "disease",
    }
    _patch_gemini_vision(monkeypatch, json.dumps(payload))

    client = TestClient(app)
    resp = client.post(
        "/api/scan",
        files=_dummy_upload(),
        data={"mode": "disease", "language": lang_code},
    )
    assert resp.status_code == 200
    res = resp.json()["result"]
    assert res["confidence_score"] == 0.54
    assert res["is_blurry_or_unreadable"] is True
    assert res["needs_retake"] is True
    assert res["detected_mode"] == "blurry"
    assert expected_script_snippet in res["retake_reason"]
    assert res["retake_photo_message"] == res["retake_reason"]
    assert res["dosage_per_acre"] is None
    assert res["dosage_per_barrel"] is None
    assert res["dosage"] is None
    assert res["action_steps"] == []


def test_scan_confidence_exactly_at_threshold_is_accepted(monkeypatch):
    """confidence_score == 0.55 with is_clear_image=True is accepted without triggering retake."""
    payload = {
        "confidence_score": 0.55,
        "is_clear_image": True,
        "retake_reason": None,
        "identified_subject": "Black Clay Soil (Vertisol)",
        "summary": "Deep black cotton soil with high moisture retention.",
        "dosage_per_acre": "5 tonnes FYM per acre",
        "dosage_per_barrel": None,
        "safety_and_weather_notes": ["Ensure field drainage channels before heavy monsoon rain."],
        "action_steps": ["Incorporate organic compost prior to sowing."],
    }
    _patch_gemini_vision(monkeypatch, json.dumps(payload))

    client = TestClient(app)
    resp = client.post(
        "/api/scan",
        files=_dummy_upload(),
        data={"mode": "soil", "language": "en-IN"},
    )
    assert resp.status_code == 200
    res = resp.json()["result"]
    assert res["confidence_score"] == 0.55
    assert res["is_clear_image"] is True
    assert res["is_blurry_or_unreadable"] is False
    assert res["soil_type"] == "Black Clay Soil (Vertisol)"


def test_scan_malformed_json_salvage_requests_localized_retake(monkeypatch):
    """Malformed JSON from Gemini safely falls back to 0.0 confidence and localized retake prompt."""
    _patch_gemini_vision(monkeypatch, "{truncated invalid json")

    client = TestClient(app)
    resp = client.post(
        "/api/scan",
        files=_dummy_upload(),
        data={"mode": "auto", "language": "ta-IN"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["mode"] == "blurry"
    res = body["result"]
    assert res["confidence_score"] == 0.0
    assert res["is_clear_image"] is False
    assert res["is_blurry_or_unreadable"] is True
    assert "புகைப்படம்" in res["retake_photo_message"]


def test_scan_low_confidence_rtc_does_not_autofill(monkeypatch):
    """A blurry/low-confidence Bhoomi RTC scan must never mark is_bhoomi_rtc=True or mutate profile."""
    payload = {
        "confidence_score": 0.41,
        "is_clear_image": False,
        "retake_reason": "Document text is too blurry to read Survey No and Acres.",
        "identified_subject": "Bhoomi RTC",
        "summary": "Blurry document",
        "category": "rtc",
        "is_bhoomi_rtc": True,
        "rtc_acres": 5.0,
    }
    _patch_gemini_vision(monkeypatch, json.dumps(payload))

    client = TestClient(app)
    resp = client.post(
        "/api/scan",
        files=_dummy_upload(),
        data={"mode": "auto", "language": "en-IN", "user_id": "low_conf_rtc_user"},
    )
    assert resp.status_code == 200
    res = resp.json()["result"]
    assert res["is_blurry_or_unreadable"] is True
    assert res["is_bhoomi_rtc"] is False
    assert "profile_updated" not in res
