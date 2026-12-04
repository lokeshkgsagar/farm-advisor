"""Unit tests for prepare_text_for_tts, edge-tts sanitization, and pure-script Gemini prompt rules."""
import asyncio
import re
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import language_config  # noqa: E402
from routers import news, scan, voice  # noqa: E402


@pytest.mark.parametrize("lang_code", ["kn-IN", "kn"])
def test_prepare_text_for_tts_kannada_ranges_and_no_stray_english(lang_code):
    """2-3 and 80-85 convert to '2 ರಿಂದ 3' and '80 ರಿಂದ 85' in Kannada and no ASCII English words remain."""
    raw = (
        "ಟೊಮೆಟೊ ಎಲೆ ಚುಕ್ಕೆ ರೋಗಕ್ಕೆ Mancozeb 2-3 ml/L ಅಥವಾ 15L knapsack ನಲ್ಲಿ ಬೆರೆಸಿ. "
        "ತೇವಾಂಶ 80-85% ಇದ್ದಾಗ 200L barrel ಪ್ರತಿ acre ಗೆ ಸಿಂಪಡಿಸಿ."
    )
    sanitized = voice.prepare_text_for_tts(raw, lang_code)

    assert "2 ರಿಂದ 3" in sanitized
    assert "80 ರಿಂದ 85" in sanitized
    assert "ಮಿಲಿ" in sanitized
    assert "ಲೀಟರ್" in sanitized
    assert "ಬ್ಯಾರೆಲ್" in sanitized
    assert "ಎಕರೆ" in sanitized
    assert "ನ್ಯಾಪ್‌ಸ್ಯಾಕ್" in sanitized
    assert not re.search(r"[A-Za-z]", sanitized), f"Stray ASCII remained: {sanitized}"


def test_prepare_text_for_tts_en_dash_and_slash_separators():
    """En-dash ranges and standalone '/' separators are converted cleanly for regional TTS."""
    raw = "ಬೆಳೆ / ಮಣ್ಣು ಪರೀಕ್ಷೆ ಮಾಡಿ 10–15 ದಿನಗಳಲ್ಲಿ 2-3 kg/acre ಗೊಬ್ಬರ ಹಾಕಿ."
    sanitized = voice.prepare_text_for_tts(raw, "kn-IN")

    assert "10 ರಿಂದ 15" in sanitized
    assert "2 ರಿಂದ 3" in sanitized
    assert "ಕೆಜಿ ಪ್ರತಿ ಎಕರೆ" in sanitized
    assert "/" not in sanitized
    assert not re.search(r"[A-Za-z]", sanitized)


@pytest.mark.parametrize(
    "lang_code,expected_2_3,expected_80_85",
    [
        ("kn-IN", "2 ರಿಂದ 3", "80 ರಿಂದ 85"),
        ("hi-IN", "2 से 3", "80 से 85"),
        ("mr-IN", "2 से 3", "80 से 85"),
        ("ta-IN", "2 முதல் 3 வரை", "80 முதல் 85 வரை"),
        ("te-IN", "2 నుండి 3", "80 నుండి 85"),
        ("en-IN", "2 to 3", "80 to 85"),
    ],
)
def test_prepare_text_for_tts_multilingual_ranges(lang_code, expected_2_3, expected_80_85):
    """Numeric hyphen ranges use the localized range connector across supported languages."""
    raw = "Dosage 2-3 ml/L, humidity 80-85%"
    sanitized = voice.prepare_text_for_tts(raw, lang_code)

    assert expected_2_3 in sanitized
    assert expected_80_85 in sanitized
    if not lang_code.startswith("en"):
        assert not re.search(r"[A-Za-z]", sanitized), f"Stray ASCII in {lang_code}: {sanitized}"
    else:
        assert "ml per L" in sanitized


def test_prepare_text_for_tts_strips_markdown_and_parenthetical_english():
    """Markdown and parenthetical English product names are cleaned cleanly without empty brackets."""
    raw = "**ಮ್ಯಾಂಕೋಜೆಬ್ (Mancozeb)** 2-3 g/L ನೀರಿನಲ್ಲಿ ಬೆರೆಸಿ."
    sanitized = voice.prepare_text_for_tts(raw, "kn-IN")

    assert "()" not in sanitized
    assert "*" not in sanitized
    assert "2 ರಿಂದ 3 ಗ್ರಾಂ ಪ್ರತಿ ಲೀಟರ್" in sanitized
    assert not re.search(r"[A-Za-z]", sanitized)


def test_edge_tts_passes_text_through_prepare_text_for_tts(monkeypatch):
    """_edge_tts sanitizes text with prepare_text_for_tts immediately before calling edge_tts.Communicate."""
    voice.clear_tts_cache()
    captured = {}

    class FakeCommunicate:
        def __init__(self, text, voice=None):
            captured["text"] = text
            captured["voice"] = voice

        async def stream(self):
            yield {"type": "audio", "data": b"\xff\xfb\x90\x00" + b"\x00" * 2400}

    monkeypatch.setattr(voice.edge_tts, "Communicate", FakeCommunicate)

    raw_input = "Mancozeb 2-3 ml/L, humidity 80-85% ಇದೆ."
    audio_b64 = asyncio.run(voice._edge_tts(raw_input, "kn-IN"))

    assert audio_b64 is not None
    assert captured["voice"] == "kn-IN-SapnaNeural"
    assert "2 ರಿಂದ 3" in captured["text"]
    assert "80 ರಿಂದ 85" in captured["text"]
    assert "ಮಿಲಿ ಪ್ರತಿ ಲೀಟರ್" in captured["text"]
    assert not re.search(r"[A-Za-z]", captured["text"])


def test_tts_rejects_small_streams_retries_3_times_and_returns_502(monkeypatch):
    """Streams < 2048 bytes are rejected and retried up to 3 times; /api/voice/tts returns 502 instead of 200."""
    from fastapi.testclient import TestClient
    from main import app
    import config

    voice.clear_tts_cache()
    monkeypatch.setattr(config, "SARVAM_API_KEY", "")
    monkeypatch.setattr(voice, "_EDGE_TTS_RETRY_DELAYS", (0.0, 0.0, 0.0))

    attempts = []

    class SmallStreamCommunicate:
        def __init__(self, text, voice=None):
            attempts.append(text)

        async def stream(self):
            yield {"type": "audio", "data": b"\xff\xfb\x90\x00" + b"\x00" * 1200}  # < 2048 bytes

    monkeypatch.setattr(voice.edge_tts, "Communicate", SmallStreamCommunicate)

    client = TestClient(app)
    resp = client.post("/api/voice/tts", json={"text": "ಬೆಳೆಗೆ ನೀರು ಹಾಕಿ", "language": "kn-IN"})
    assert resp.status_code == 502
    assert len(attempts) == 4  # 1 initial + 3 retries


def test_tts_recovers_on_retry_and_caches_by_language_and_text(monkeypatch):
    """If retry returns >= 2048 bytes, /api/voice/tts returns 200 and caches subsequent identical calls."""
    from fastapi.testclient import TestClient
    from main import app
    import config

    voice.clear_tts_cache()
    monkeypatch.setattr(config, "SARVAM_API_KEY", "")
    monkeypatch.setattr(voice, "_EDGE_TTS_RETRY_DELAYS", (0.0, 0.0, 0.0))

    call_count = 0

    class FlakyThenGoodCommunicate:
        def __init__(self, text, voice=None):
            nonlocal call_count
            call_count += 1
            self.attempt_num = call_count

        async def stream(self):
            if self.attempt_num == 1:
                yield {"type": "audio", "data": b"\xff\xfb\x90\x00" + b"\x00" * 500}
            else:
                yield {"type": "audio", "data": b"\xff\xfb\x90\x00" + b"\x00" * 3000}

    monkeypatch.setattr(voice.edge_tts, "Communicate", FlakyThenGoodCommunicate)

    client = TestClient(app)
    r1 = client.post("/api/voice/tts", json={"text": "ಬೆಳೆಗೆ ಗೊಬ್ಬರ ಹಾಕಿ", "language": "kn-IN"})
    assert r1.status_code == 200
    assert call_count == 2  # 1 failed + 1 retry

    # Repeated request with extra whitespace hits the in-memory cache immediately
    r2 = client.post("/api/voice/tts", json={"text": "  ಬೆಳೆಗೆ   ಗೊಬ್ಬರ ಹಾಕಿ  ", "language": "kn-IN"})
    assert r2.status_code == 200
    assert r2.json()["audio_base64"] == r1.json()["audio_base64"]
    assert call_count == 2  # no extra edge-tts call


def test_tts_chunks_long_text_and_concatenates_valid_mp3(monkeypatch):
    """Texts > 250 chars are split into sentence chunks, synthesized, and concatenated without ID3 glitches."""
    import base64

    voice.clear_tts_cache()
    monkeypatch.setattr(voice, "_EDGE_TTS_RETRY_DELAYS", (0.0, 0.0, 0.0))

    seen_chunks = []

    class ChunkedCommunicate:
        def __init__(self, text, voice=None):
            seen_chunks.append(text)

        async def stream(self):
            # Include a valid 10-byte ID3v2 header (size 0) followed by MPEG frame bytes
            yield {"type": "audio", "data": b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\xff\xfb\x90\x00" + b"\x11" * 1200}

    monkeypatch.setattr(voice.edge_tts, "Communicate", ChunkedCommunicate)

    long_kannada = (
        "ಟೊಮೆಟೊ ಬೆಳೆಗೆ ಎಲೆ ಚುಕ್ಕೆ ರೋಗ ತಡೆಗಟ್ಟಲು ಬೆಳಿಗ್ಗೆ ಸಮಯದಲ್ಲಿ ಸಿಂಪಡಣೆ ಮಾಡಿ. "
        "ಪ್ರತಿ ಲೀಟರ್ ನೀರಿಗೆ 2 ಗ್ರಾಂ ಮ್ಯಾಂಕೋಜೆಬ್ ಬೆರೆಸಿ ಎಲೆಗಳ ಕೆಳಭಾಗಕ್ಕೂ ತಲುಪುವಂತೆ ಸಿಂಪಡಿಸಿ. "
        "ಮಳೆಯ ಮುನ್ಸೂಚನೆ ಇದ್ದರೆ ಸಿಂಪಡಣೆಯನ್ನು ಮುಂದೂಡಿ ಮತ್ತು ಹೊಲದಲ್ಲಿ ನೀರು ನಿಲ್ಲದಂತೆ ನೋಡಿಕೊಳ್ಳಿ. "
        "ಕೊಯ್ಲು ಮಾಡುವ ಮುನ್ನ ಕನಿಷ್ಠ 7 ದಿನಗಳ ಕಾಯುವ ಅವಧಿಯನ್ನು ಪಾಲಿಸಿ ಮತ್ತು ಕೈಗವಸು ಧರಿಸಿ."
    )
    assert len(long_kannada) > 250

    b64 = asyncio.run(voice._edge_tts(long_kannada, "kn-IN"))
    assert b64 is not None
    raw_mp3 = base64.b64decode(b64)
    assert len(seen_chunks) >= 2
    assert all(len(c) <= 310 for c in seen_chunks)
    assert len(raw_mp3) >= 2048
    # Subsequent chunk ID3 headers stripped so 'ID3' appears at most once (at byte 0)
    assert raw_mp3.count(b"ID3") == 1


def test_pure_script_prompt_rules_present_for_indic_and_empty_for_english():
    """Gemini prompt helper enforces pure target-script output for Indic languages and skips for English."""
    kn_rule = language_config.build_pure_script_prompt_rule("kn-IN")
    assert "Kannada" in kn_rule
    assert "ZERO inline English words" in kn_rule
    assert "ಮ್ಯಾಂಕೋಜೆಬ್" in kn_rule
    assert "2 ರಿಂದ 3" in kn_rule

    assert language_config.build_pure_script_prompt_rule("en-IN") == ""

    vision_prompt = scan._build_vision_prompt(
        mode_hint="disease",
        question=None,
        language_label="Kannada (ಕನ್ನಡ)",
        weather_summary="27C",
        mandi_summary="Paddy 2200",
        language_code="kn-IN",
    )
    assert "PURE TARGET-SCRIPT RULE" in vision_prompt
    assert "ಮ್ಯಾಂಕೋಜೆಬ್" in vision_prompt

    news_prompt = news._build_gemini_prompt("Karnataka", "Mandya", "kn")
    assert "PURE TARGET-SCRIPT RULE" in news_prompt
    assert "common official acronyms" not in news_prompt
