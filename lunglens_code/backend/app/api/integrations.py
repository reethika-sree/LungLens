"""
LungLens — Integrations API Router
Exposes:
  1. Ethereum / Web3 Record Hash Anchoring (/blockchain/*)
  2. ABDM / ABHA & HL7 FHIR R4 Bundle Export (/abdm/*)
  3. Twilio WhatsApp & SMS Notification Service (/notifications/*)
  4. Cough Acoustic Signal Analysis (/audio/*)
"""

import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.api.auth import get_current_user, require_any_role
from app.db.database import patient_records_col, users_col, notifications_col, audio_screenings_col
from app.services.blockchain import (
    anchor_record_hash,
    verify_record_integrity,
    get_blockchain_status,
)
from app.services.abdm_fhir import (
    link_abha_identity,
    serialize_to_fhir_r4,
    get_abdm_status,
)
from app.services.notifications import (
    dispatch_notification,
    get_notification_status,
)
from app.audio.cough_classifier import analyze_cough_acoustics

router = APIRouter()
logger = logging.getLogger("lunglens.integrations")

require_clinician = require_any_role("doctor", "admin", "asha")


# ── 1. Blockchain Hash Anchoring ──────────────────────────────────────────────

@router.get("/blockchain/status")
async def blockchain_status():
    return get_blockchain_status()


@router.post("/blockchain/anchor/{record_id}")
async def blockchain_anchor(
    record_id: str,
    report_type: str = "l1_l2_triage",
    current_user: dict = Depends(require_clinician),
):
    doc = await patient_records_col().find_one({"record_id": record_id})
    if not doc:
        raise HTTPException(404, "Patient record not found")

    result = await anchor_record_hash(doc, report_type=report_type)
    await patient_records_col().update_one(
        {"record_id": record_id},
        {"$set": {
            "blockchain_tx_hash":      result["tx_hash"],
            "blockchain_content_hash": result["content_hash"],
            "blockchain_mode":         result["mode"],
            "blockchain_anchored_at":  result["anchored_at"],
        }},
    )
    return {"success": True, **result}


@router.get("/blockchain/verify/{record_id}")
async def blockchain_verify(
    record_id: str,
    current_user: dict = Depends(get_current_user),
):
    doc = await patient_records_col().find_one({"record_id": record_id})
    if not doc:
        raise HTTPException(404, "Patient record not found")
    return await verify_record_integrity(doc)


# ── 2. ABDM / ABHA & FHIR R4 ─────────────────────────────────────────────────

class ABHALinkRequest(BaseModel):
    phone: str
    abha_number: Optional[str] = None


@router.get("/abdm/status")
async def abdm_status():
    return get_abdm_status()


@router.post("/abdm/link-abha/{record_id}")
async def abdm_link_abha(
    record_id: str,
    body: ABHALinkRequest,
    current_user: dict = Depends(require_clinician),
):
    doc = await patient_records_col().find_one({"record_id": record_id})
    if not doc:
        raise HTTPException(404, "Patient record not found")

    result = await link_abha_identity(record_id, phone=body.phone, abha_number=body.abha_number)
    await patient_records_col().update_one(
        {"record_id": record_id},
        {"$set": {
            "abha_number":        result["abha_number"],
            "abha_consent":       result["consent_artifact"],
            "abha_mode":          result["mode"],
            "abha_linked_at":     result["linked_at"],
            "updated_at":         datetime.utcnow(),
        }},
    )
    return result


@router.get("/abdm/fhir/{record_id}")
async def abdm_export_fhir(
    record_id: str,
    current_user: dict = Depends(get_current_user),
):
    doc = await patient_records_col().find_one({"record_id": record_id})
    if not doc:
        raise HTTPException(404, "Patient record not found")

    if current_user.get("role") == "patient" and doc.get("user_id") != current_user.get("user_id"):
        raise HTTPException(403, "Cannot access another patient's FHIR bundle")

    bundle = serialize_to_fhir_r4(doc)
    return JSONResponse(content=bundle)


# ── 3. Twilio WhatsApp / SMS Notifications ───────────────────────────────────

class NotificationSendRequest(BaseModel):
    patient_id: Optional[str] = None
    phone: Optional[str] = ""
    message: str
    channel: str = "whatsapp"
    language: str = "English"
    category: str = "ticket_update"


@router.get("/notifications/status")
async def notifications_status():
    return get_notification_status()


@router.post("/notifications/send")
async def send_notification_api(
    body: NotificationSendRequest,
    current_user: dict = Depends(get_current_user),
):
    target_phone = (body.phone or "").strip()
    if not target_phone and body.patient_id:
        u = await users_col().find_one({"user_id": body.patient_id})
        if u:
            target_phone = u.get("phone", "")
    result = await dispatch_notification(
        recipient_phone=target_phone,
        message_text=body.message,
        channel=body.channel,
        patient_id=body.patient_id or current_user.get("user_id"),
        language=body.language,
        category=body.category,
    )
    return {"success": True, **result}


@router.get("/notifications/history")
async def notifications_history(current_user: dict = Depends(get_current_user)):
    query = {} if current_user.get("role") in ("doctor", "admin", "asha") else {"patient_id": current_user.get("user_id")}
    items = await notifications_col().find(query, sort=[("dispatched_at", -1)]).to_list(length=50)
    out = []
    for it in items:
        d = {k: v for k, v in it.items() if k != "_id"}
        if isinstance(d.get("dispatched_at"), datetime):
            d["dispatched_at"] = d["dispatched_at"].isoformat()
        out.append(d)
    return {"notifications": out}


# ── 4. Cough Acoustic Signal Classification ───────────────────────────────────

@router.post("/audio/classify-cough")
async def classify_cough_audio(
    audio_file: UploadFile = File(...),
    record_id: Optional[str] = Form(None),
    current_user: Optional[dict] = Depends(get_current_user),
):
    """Analyze uploaded cough WAV/OGG/MP3 audio via spectral & MFCC acoustic features."""
    audio_bytes = await audio_file.read()
    if not audio_bytes:
        raise HTTPException(400, "Empty audio payload")

    try:
        analysis = analyze_cough_acoustics(audio_bytes)
    except ValueError as ve:
        raise HTTPException(400, str(ve))
    except Exception as exc:
        raise HTTPException(500, f"Cough acoustic analysis failed: {exc}")

    now = datetime.utcnow()
    screening_doc = {
        "record_id":        record_id,
        "user_id":          current_user.get("user_id") if current_user else None,
        "filename":         audio_file.filename,
        "classification":   analysis["classification"],
        "confidence":       analysis["confidence"],
        "cough_risk_index": analysis["cough_risk_index"],
        "features":         analysis["features"],
        "analyzed_at":      now,
    }
    await audio_screenings_col().insert_one(dict(screening_doc))

    if record_id:
        await patient_records_col().update_one(
            {"record_id": record_id},
            {"$set": {
                "cough_acoustic": {
                    "classification":   analysis["classification"],
                    "confidence":       analysis["confidence"],
                    "cough_risk_index": analysis["cough_risk_index"],
                    "features":         analysis["features"],
                    "analyzed_at":      now.isoformat(),
                },
                "updated_at": now,
            }},
        )

    return analysis
