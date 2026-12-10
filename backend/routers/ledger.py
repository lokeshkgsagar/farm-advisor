"""
Multi-Product Group Photo & Voice Expense Scanner Router (/api/ledger).

Exposes:
  - POST /api/ledger/scan-products        (Gemini Vision multi-product & bill scanner)
  - POST /api/ledger/parse-voice-expense  (Kannada/English voice expense parser)
"""
import asyncio
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from services import ledger_scanner_service

router = APIRouter(prefix="/api/ledger", tags=["ledger"])


class VoiceExpenseParseRequest(BaseModel):
    transcript: str = Field(..., min_length=1, max_length=1000)
    language: str = "en"


@router.post("/scan-products")
async def scan_ledger_products(
    file: UploadFile = File(...),
    language: str = Form("en"),
    crop_name: Optional[str] = Form(None),
    district: Optional[str] = Form(None),
):
    """
    Scan a photo of multiple fertilizer bags, pesticide/fungicide bottles, seed packets,
    or a shop bill/receipt using Gemini Vision structured output.
    """
    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image file is empty.")

    mime_type = (file.content_type or "image/jpeg").strip().lower()
    if not mime_type.startswith("image/"):
        mime_type = "image/jpeg"

    try:
        return await asyncio.to_thread(
            ledger_scanner_service.scan_ledger_products_image,
            image_bytes=image_bytes,
            mime_type=mime_type,
            language=language,
            crop_name=crop_name,
            district=district,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.post("/parse-voice-expense")
async def parse_voice_expense(req: VoiceExpenseParseRequest):
    """
    Parse spoken expense transcript (Kannada, English, etc.) into
    { total_amount, crop_name, category, notes }.
    """
    cleaned = (req.transcript or "").strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="Transcript cannot be empty.")

    return await asyncio.to_thread(
        ledger_scanner_service.parse_voice_expense_transcript,
        transcript=cleaned,
        language=req.language,
    )
