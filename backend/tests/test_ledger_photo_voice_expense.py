"""
Tests for Multi-Product Photo & Voice Expense Entry and B2B Verified Purchases Insights:
  1. POST /api/ledger/scan-products with mocked Gemini Vision structured output + brand normalization
  2. POST /api/ledger/parse-voice-expense with English and Kannada transcripts
  3. POST /api/finance/ledger & GET /api/finance/ledger persistence of detected_products, unreadable_count, entry_source, district
  4. GET /api/insights/verified-purchases anonymized aggregation & configurable privacy threshold
"""
import io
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
import models  # noqa: E402
import seed_data  # noqa: E402
from main import app  # noqa: E402
from routers import auth  # noqa: E402
from services import ledger_scanner_service  # noqa: E402


@pytest.fixture()
def ledger_scan_env(monkeypatch):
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


def _patch_gemini_ledger_vision(monkeypatch, payload_dict: dict):
    import google.genai as genai_pkg

    captured = []
    raw_json = json.dumps(payload_dict)

    class FakeModels:
        def generate_content(self, model, contents, config=None):
            captured.append({"model": model, "contents": contents, "config": config})
            return type("Resp", (), {"text": raw_json})()

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.models = FakeModels()

    monkeypatch.setattr(config, "GEMINI_API_KEY", "test_gemini_key")
    monkeypatch.setattr(genai_pkg, "Client", FakeClient)
    return captured


def test_ledger_scan_products_multi_item_and_brand_normalization(ledger_scan_env, monkeypatch):
    client, _, _, _ = ledger_scan_env
    captured = _patch_gemini_ledger_vision(
        monkeypatch,
        {
            "is_receipt_or_bill": True,
            "detected_products": [
                {
                    "product_name": "Coragen",
                    "brand": None,
                    "category": "other",
                    "active_ingredient": None,
                    "pack_size": "150 ml",
                    "quantity": 1,
                },
                {
                    "product_name": "Bavistin",
                    "brand": None,
                    "category": "fungicide",
                    "active_ingredient": None,
                    "pack_size": "500 g",
                    "quantity": 2,
                },
                {
                    "product_name": "IFFCO DAP",
                    "brand": "IFFCO",
                    "category": "fertilizer",
                    "active_ingredient": None,
                    "pack_size": "50 kg",
                    "quantity": 1,
                },
            ],
            "unreadable_count": 1,
            "detected_total_amount": 3200.0,
            "summary_text": "Detected Coragen, Bavistin, and IFFCO DAP (1 label unclear).",
        },
    )

    resp = client.post(
        "/api/ledger/scan-products",
        files={"file": ("inputs.jpg", io.BytesIO(b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"X" * 128), "image/jpeg")},
        data={"language": "en-IN", "crop_name": "Ginger", "district": "Shivamogga"},
    )
    assert resp.status_code == 200
    body = resp.json()

    assert len(captured) == 1
    assert captured[0]["config"].response_schema is ledger_scanner_service.LedgerProductScanResult
    assert body["is_receipt_or_bill"] is True
    assert body["unreadable_count"] == 1
    assert body["detected_total_amount"] == 3200.0
    assert len(body["detected_products"]) == 3

    by_name = {p["product_name"]: p for p in body["detected_products"]}
    assert by_name["Coragen"]["active_ingredient"] == "Chlorantraniliprole"
    assert by_name["Coragen"]["category"] == "pesticide"
    assert by_name["Bavistin"]["active_ingredient"] == "Carbendazim"
    assert by_name["Bavistin"]["category"] == "fungicide"
    assert by_name["IFFCO DAP"]["active_ingredient"] == "Di-Ammonium Phosphate"
    assert by_name["IFFCO DAP"]["category"] == "fertilizer"


def test_parse_voice_expense_english_and_kannada(ledger_scan_env, monkeypatch):
    client, _, _, _ = ledger_scan_env
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")

    r_en = client.post(
        "/api/ledger/parse-voice-expense",
        json={"transcript": "3200 rupees for Ginger", "language": "en-IN"},
    )
    assert r_en.status_code == 200
    d_en = r_en.json()
    assert d_en["total_amount"] == 3200.0
    assert d_en["crop_name"] == "Ginger"
    assert d_en["category"] == "cultivation"

    r_kn = client.post(
        "/api/ledger/parse-voice-expense",
        json={"transcript": "ಶುಂಠಿಗೆ 3200 ರೂಪಾಯಿ ಕೊಟ್ಟೆ", "language": "kn-IN"},
    )
    assert r_kn.status_code == 200
    d_kn = r_kn.json()
    assert d_kn["total_amount"] == 3200.0
    assert d_kn["crop_name"] == "Ginger"
    assert d_kn["category"] == "cultivation"

    r_kn_irr = client.post(
        "/api/ledger/parse-voice-expense",
        json={"transcript": "ಅಡಿಕೆ ಡ್ರಿಪ್ ನೀರಾವರಿಗೆ 4500 ರೂಪಾಯಿ", "language": "kn-IN"},
    )
    assert r_kn_irr.status_code == 200
    d_irr = r_kn_irr.json()
    assert d_irr["total_amount"] == 4500.0
    assert d_irr["crop_name"] == "Areca"
    assert d_irr["category"] == "irrigation"


def test_save_ledger_expense_with_products_and_verified_purchases_aggregation(ledger_scan_env, monkeypatch):
    client, SessionMaker, farmer_headers, shop_headers = ledger_scan_env

    # 1) Farmer saves an expense with detected_products and only main total amount
    post_res = client.post(
        "/api/finance/ledger",
        headers=farmer_headers,
        json={
            "entry_date": "2026-12-10",
            "crop_tag": "Ginger",
            "entry_type": "expense",
            "category": "cultivation",
            "sub_category": "Fertilizers",
            "description": "IFFCO DAP, Coragen, Bavistin",
            "amount": 3200.0,
            "detected_products": [
                {"product_name": "IFFCO DAP", "category": "fertilizer", "pack_size": "50 kg", "quantity": 1},
                {"product_name": "Coragen", "category": "other"},
                {"product_name": "Bavistin", "category": "fungicide"},
            ],
            "unreadable_count": 1,
            "entry_source": "photo_and_voice",
            "district": "Shivamogga",
        },
    )
    assert post_res.status_code == 200
    post_body = post_res.json()
    assert post_body["success"] is True
    assert post_body["entry_source"] == "photo_and_voice"
    assert post_body["unreadable_count"] == 1
    assert post_body["district"] == "Shivamogga"
    assert len(post_body["detected_products"]) == 3

    # Verify persisted on GET /api/finance/ledger
    get_res = client.get("/api/finance/ledger", headers=farmer_headers)
    assert get_res.status_code == 200
    matching_entries = [e for e in get_res.json()["entries"] if e["id"] == post_body["entry_id"]]
    assert len(matching_entries) == 1
    assert matching_entries[0]["entry_source"] == "photo_and_voice"
    assert matching_entries[0]["unreadable_count"] == 1
    assert len(matching_entries[0]["detected_products"]) == 3

    # 2) Add extra distinct farmer ledger rows so we can test privacy threshold & aggregation
    db = SessionMaker()
    try:
        for idx in range(2, 6):
            u = models.User(
                role="farmer",
                full_name=f"Secret Farmer {idx}",
                phone_number=f"+91984500010{idx}",
                pin_hash="hash",
                village_or_city="Shivamogga",
            )
            db.add(u)
            db.flush()
            db.add(
                models.FarmLedgerEntry(
                    user_id=u.id,
                    entry_date="2026-12-10",
                    crop_tag="Areca" if idx % 2 == 0 else "Ginger",
                    entry_type="expense",
                    category="cultivation",
                    sub_category="Fertilizers",
                    description="IFFCO DAP",
                    amount=1500.0,
                    detected_products=[
                        {
                            "product_name": "IFFCO DAP",
                            "brand": "IFFCO",
                            "category": "fertilizer",
                            "active_ingredient": "Di-Ammonium Phosphate",
                            "pack_size": "50 kg",
                            "quantity": 1,
                        }
                    ],
                    unreadable_count=0,
                    entry_source="photo_scan",
                    district="Shivamogga",
                )
            )
        db.commit()
    finally:
        db.close()

    # With default threshold=5: IFFCO DAP has 5 unique farmers (True), Coragen & Bavistin have 1 (False)
    vp_res = client.get(
        "/api/insights/verified-purchases",
        params={"district": "Shivamogga", "days": 30},
        headers=shop_headers,
    )
    assert vp_res.status_code == 200
    vp_body = vp_res.json()
    assert vp_body["privacy_threshold"] == 5
    assert vp_body["privacy_guaranteed"] is True
    assert vp_body["summary"]["total_verified_entries"] == 5

    by_prod = {item["product_name"]: item for item in vp_body["items"]}
    assert by_prod["IFFCO DAP"]["unique_farmer_count"] == 5
    assert by_prod["IFFCO DAP"]["mention_count"] == 5
    assert by_prod["IFFCO DAP"]["active_ingredient"] == "Di-Ammonium Phosphate"
    assert by_prod["IFFCO DAP"]["meets_privacy_threshold"] is True
    assert set(by_prod["IFFCO DAP"]["top_crops"]) == {"Ginger", "Areca"}

    assert by_prod["Coragen"]["unique_farmer_count"] == 1
    assert by_prod["Coragen"]["meets_privacy_threshold"] is False
    assert by_prod["Bavistin"]["unique_farmer_count"] == 1
    assert by_prod["Bavistin"]["meets_privacy_threshold"] is False

    # Configurable env var threshold (e.g., pilot mode threshold=1)
    monkeypatch.setenv("VERIFIED_PURCHASES_PRIVACY_THRESHOLD", "1")
    vp_pilot = client.get("/api/insights/verified-purchases", params={"district": "Shivamogga"})
    assert vp_pilot.status_code == 200
    assert vp_pilot.json()["privacy_threshold"] == 1
    assert all(item["meets_privacy_threshold"] is True for item in vp_pilot.json()["items"])

    # Strictly anonymized: no farmer names, phones, or user_ids
    serialized = json.dumps(vp_body)
    assert "Secret Farmer" not in serialized
    assert "984500010" not in serialized
    assert "user_id" not in serialized
