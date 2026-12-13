"""Sprint 3A tests: TTS normalizer + audio cache, RBI KCC 2027 calculator, and offline idempotency."""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import config  # noqa: E402
from database import SessionLocal  # noqa: E402
from main import app  # noqa: E402
import models  # noqa: E402
from routers import auth as auth_router, voice  # noqa: E402
from services import tts_cache, tts_normalizer  # noqa: E402


# ---------------------------------------------------------------------------
# 1. TTS Normalizer & Local Audio Cache
# ---------------------------------------------------------------------------

def test_tts_normalizer_ranges_markdown_urls_and_currency():
    # English
    en_raw = "## Advisory\n**Humidity 50%-85%** for 12-18 months, loan ₹2,00,000. See https://example.com/kcc"
    en_out = tts_normalizer.normalize_text_for_tts(en_raw, "en-IN")
    assert "50 to 85 percent" in en_out
    assert "12 to 18 months" in en_out
    assert "2 lakh rupees" in en_out
    assert "#" not in en_out
    assert "*" not in en_out
    assert "https://" not in en_out

    # Kannada
    kn_raw = "- ತೇವಾಂಶ 50%-85% ಮತ್ತು ಅವಧಿ 12-18 ತಿಂಗಳು. https://example.com"
    kn_out = tts_normalizer.normalize_text_for_tts(kn_raw, "kn-IN")
    assert "50 ರಿಂದ 85 ಶೇಕಡಾ" in kn_out
    assert "12 ರಿಂದ 18" in kn_out
    assert "https://" not in kn_out

    # Hindi
    hi_raw = "**नमी 50%-85%** और अवधि 12-18 महीने।"
    hi_out = tts_normalizer.normalize_text_for_tts(hi_raw, "hi-IN")
    assert "50 से 85 प्रतिशत" in hi_out
    assert "12 से 18" in hi_out
    assert "*" not in hi_out


def test_tts_cache_hit_on_second_call_and_x_tts_cache_header(monkeypatch, tmp_path):
    cache_instance = tts_cache.TTSAudioCache(cache_dir=tmp_path / "tts_cache", max_files=200)
    monkeypatch.setattr(tts_cache, "default_tts_cache", cache_instance)
    for key in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME"):
        monkeypatch.delenv(key, raising=False)

    voice.clear_tts_cache()
    voice.reset_sarvam_tts_cooldown()
    monkeypatch.setattr(config, "ENABLE_SARVAM_TTS", False)
    monkeypatch.setattr(voice, "_EDGE_TTS_RETRY_DELAYS", (0.0, 0.0, 0.0))

    edge_calls = []

    class FakeCommunicate:
        def __init__(self, text, voice=None):
            edge_calls.append((voice, text))

        async def stream(self):
            yield {"type": "audio", "data": b"\xff\xfb\x90\x00" + b"\x42" * 2400}

    monkeypatch.setattr(voice.edge_tts, "Communicate", FakeCommunicate)

    client = TestClient(app)
    payload = {"text": "**Humidity 50%-85%** for 12-18 months", "language": "en-IN"}

    r1 = client.post("/api/voice/tts", json=payload)
    assert r1.status_code == 200
    assert r1.headers.get("X-TTS-Cache") == "MISS"
    assert "50 to 85 percent" in r1.json()["speech_text"]
    assert "12 to 18 months" in r1.json()["speech_text"]
    assert len(edge_calls) == 1

    # Clear only in-memory cache so second call proves persistent disk cache HIT
    voice._TTS_AUDIO_CACHE.clear()
    r2 = client.post("/api/voice/tts", json=payload)
    assert r2.status_code == 200
    assert r2.headers.get("X-TTS-Cache") == "HIT"
    assert r2.json()["audio_base64"] == r1.json()["audio_base64"]
    assert len(edge_calls) == 1


def test_tts_disk_cache_lru_eviction(tmp_path):
    cache = tts_cache.TTSAudioCache(cache_dir=tmp_path / "lru", max_files=2)
    cache.set("first", "en-IN", "voice-a", b"1" * 64, "audio/mpeg", "edge_tts")
    cache.set("second", "en-IN", "voice-a", b"2" * 64, "audio/mpeg", "edge_tts")
    # Touch first so it is more recently used than second
    assert cache.get("first", "en-IN", "voice-a") is not None
    # Force distinct mtimes for deterministic LRU ordering
    k1 = tts_cache.build_cache_key("first", "en-IN", "voice-a")
    k2 = tts_cache.build_cache_key("second", "en-IN", "voice-a")
    os.utime(tmp_path / "lru" / f"{k2}.mp3", (1000, 1000))
    os.utime(tmp_path / "lru" / f"{k1}.mp3", (2000, 2000))

    cache.set("third", "en-IN", "voice-a", b"3" * 64, "audio/mpeg", "edge_tts")
    audio_files = list((tmp_path / "lru").glob("*.mp3"))
    assert len(audio_files) == 2
    assert cache.get("second", "en-IN", "voice-a") is None
    assert cache.get("first", "en-IN", "voice-a") is not None
    assert cache.get("third", "en-IN", "voice-a") is not None


# ---------------------------------------------------------------------------
# 2. RBI KCC Directions, 2026 (effective Jan 1, 2027) Calculator
# ---------------------------------------------------------------------------

def test_kcc_2027_formula_rounding_allied_seasons_and_marginal_tenant():
    client = TestClient(app)

    # Short-duration crop (Paddy) with allied limit: 10% consumption counted ONLY once
    r1 = client.post(
        "/api/finance/kcc/calculate",
        json={
            "crop": "Paddy",
            "acres": 2.0,
            "scale_of_finance_per_acre": 34000,
            "allied_limit": 50000,
            "insurance_premium": 4500,
            "farmer_consent_insurance": False,
            "ownership_type": "tenant",
        },
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["base_crop_limit"] == 68000.0
    assert d1["post_harvest_consumption_10pct"] == 6800.0
    assert d1["consumption_counted_once"] is True
    assert d1["maintenance_and_tech_20pct"] == 13600.0
    assert d1["insurance_premium"] == 0.0
    # 68000 + 6800 + 13600 + 50000 = 138400 -> rounded to nearest 1000 = 138000
    assert d1["sanctioned_limit"] == 138000
    assert d1["tenure_years"] == 6
    assert d1["repayment_window_months"] == 12
    assert d1["eligible"] is True
    assert d1["self_affidavit_limit"] == 50000
    assert "self-affidavit" in d1["documentation_pathway"].lower()
    assert d1["is_marginal_farmer"] is True
    assert d1["flexi_kcc_range"] == "₹10,000 – ₹50,000"
    assert d1["net_effective_rate_pct"] == 4.0
    assert "5 lakh" in d1["subvention_note"]

    # Long-duration crop (Arecanut) with explicit insurance consent
    r2 = client.post(
        "/api/finance/kcc/calculate",
        json={
            "crop": "Arecanut",
            "acres": 3.0,
            "scale_of_finance_per_acre": 85000,
            "insurance_premium": 5000,
            "farmer_consent_insurance": True,
            "ownership_type": "owner",
        },
    )
    assert r2.status_code == 200
    d2 = r2.json()
    # base 255000 + 10% 25500 + 20% 51000 + insurance 5000 = 336500 -> nearest 1000 (banker's rounding 336000)
    assert d2["base_crop_limit"] == 255000.0
    assert d2["insurance_premium"] == 5000.0
    assert d2["sanctioned_limit"] % 1000 == 0
    assert d2["repayment_window_months"] == 18
    assert d2["is_marginal_farmer"] is False
    assert d2["flexi_kcc_range"] is None


# ---------------------------------------------------------------------------
# 3. Idempotent Replay for Dairy Pour & Finance Ledger
# ---------------------------------------------------------------------------

def test_idempotent_replay_dairy_pour_and_finance_ledger(monkeypatch):
    from routers import dairy

    monkeypatch.setattr(
        dairy,
        "send_daily_milk_sms",
        lambda phone, msg, db=None: {"status": "dry_run", "to": phone},
    )

    client = TestClient(app)
    db = SessionLocal()
    try:
        farmer = db.query(models.User).filter(models.User.role == "farmer").first()
        if not farmer:
            farmer = models.User(
                phone_number="9900112233",
                role="farmer",
                full_name="Test Farmer",
                is_verified=True,
                is_active=True,
            )
            db.add(farmer)
            db.commit()
            db.refresh(farmer)
        farmer_token = auth_router.create_access_token(farmer)
        farmer_id_val = farmer.id

        # 3a. Dairy pour replay using client_mutation_id
        pour_mut_id = f"pour-{uuid.uuid4().hex[:12]}"
        pour_payload = {
            "collection_date": "2026-12-13",
            "shift": "AM",
            "farmer_id": "DCS-IDEM-01",
            "litres": 10.5,
            "fat_pct": 4.2,
            "snf_pct": 8.5,
            "client_mutation_id": pour_mut_id,
        }
        p1 = client.post("/api/dairy/collection-sync", json=pour_payload)
        assert p1.status_code == 201
        assert p1.json()["idempotent_replay"] is False
        pour_id_1 = p1.json()["collection_log"]["id"]

        p2 = client.post("/api/dairy/collection-sync", json=pour_payload)
        assert p2.status_code == 201
        assert p2.json()["idempotent_replay"] is True
        assert p2.json()["collection_log"]["id"] == pour_id_1

        pour_count = (
            db.query(models.DairyCollectionLog)
            .filter(models.DairyCollectionLog.client_mutation_id == pour_mut_id)
            .count()
        )
        assert pour_count == 1

        # 3b. Finance ledger replay using X-Idempotency-Key header
        ledger_mut_id = f"ledger-{uuid.uuid4().hex[:12]}"
        ledger_payload = {
            "entry_date": "2026-12-13",
            "crop_tag": "Paddy",
            "entry_type": "expense",
            "category": "cultivation",
            "description": "NPK fertilizer offline replay test",
            "amount": 1250.0,
        }
        headers = {
            "Authorization": f"Bearer {farmer_token}",
            "X-Idempotency-Key": ledger_mut_id,
        }
        l1 = client.post("/api/finance/ledger", json=ledger_payload, headers=headers)
        assert l1.status_code == 200
        assert l1.json()["idempotent_replay"] is False
        entry_id_1 = l1.json()["entry_id"]

        l2 = client.post("/api/finance/ledger", json=ledger_payload, headers=headers)
        assert l2.status_code == 200
        assert l2.json()["idempotent_replay"] is True
        assert l2.json()["entry_id"] == entry_id_1

        ledger_count = (
            db.query(models.FarmLedgerEntry)
            .filter(models.FarmLedgerEntry.client_mutation_id == ledger_mut_id)
            .count()
        )
        assert ledger_count == 1

        # Clean up test rows created in SQLite DB
        db.query(models.DairyCollectionLog).filter(
            models.DairyCollectionLog.client_mutation_id == pour_mut_id
        ).delete()
        db.query(models.FarmLedgerEntry).filter(
            models.FarmLedgerEntry.client_mutation_id == ledger_mut_id,
            models.FarmLedgerEntry.user_id == farmer_id_val,
        ).delete()
        db.commit()
    finally:
        db.close()
