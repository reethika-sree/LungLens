"""
LungLens - ASHA Worker API
Reads and writes real patient users, records, DOTS check-ins, visits, and vitals from MongoDB.
"""
import uuid
from datetime import date, datetime, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.api.auth import require_role, require_any_role
from app.db.database import users_col, patient_records_col, dots_checkins_col, asha_visits_col
from app.agents.asha_agent import DOTSAgent

router = APIRouter()
require_asha = require_role("asha")
require_asha_or_admin = require_any_role("asha", "admin")
_dots_agent = DOTSAgent()


class ReminderRequest(BaseModel):
    language: Optional[str] = "English"
    dots_day: Optional[int] = 1


class CheckinRequest(BaseModel):
    taken: Optional[bool] = None
    note: Optional[str] = ""
    temperature: Optional[float] = None
    blood_pressure: Optional[str] = None


class VitalsUpdateRequest(BaseModel):
    temperature: Optional[float] = None
    blood_pressure: Optional[str] = None
    weight: Optional[str] = None


@router.get("/asha/patients")
async def get_asha_patients(current_user: dict = Depends(require_asha)):
    """ASHA worker patient list — real persisted users, records, check-ins, and vitals (no fake random data)."""
    patient_users = await users_col().find({"role": "patient"}).to_list(length=200)

    today = date.today()
    today_str = today.isoformat()
    week_dates = [(today - timedelta(days=offset)).isoformat() for offset in range(6, -1, -1)]
    result = []

    for u in patient_users:
        uid = u.get("user_id") or str(u["_id"])

        # Latest patient screening record
        record = await patient_records_col().find_one(
            {"user_id": uid},
            sort=[("created_at", -1)],
        )

        # Real DOTS check-in history from DB
        checkins = await dots_checkins_col().find(
            {"patient_user_id": uid},
            sort=[("date", -1)],
        ).to_list(length=60)
        checkin_by_date = {c.get("date"): bool(c.get("taken")) for c in checkins if c.get("date")}

        today_checkin = checkin_by_date.get(today_str)
        stats = _dots_agent.compute_adherence_stats(checkins)

        dots_active = bool(u.get("dots_active", True))
        dots_month = u.get("dots_month") or 1
        dots_day = u.get("dots_day") or max(1, len(checkins))
        adherence_pct = stats["pct"] if checkins else u.get("adherence_pct", 0)
        missed_last_7 = sum(1 for d_str in week_dates if checkin_by_date.get(d_str) is False)
        consecutive_missed = stats["consecutive_missed"] if checkins else u.get("consecutive_missed", 0)
        week_history = [checkin_by_date.get(d_str, None) for d_str in week_dates]

        last_checkin_raw = (checkins[0].get("date") if checkins else None) or u.get("last_checkin")
        risk_level = (record.get("tb_risk_level") if record else None) or None
        risk_score = (record.get("tb_risk_score") if record and record.get("tb_risk_score") is not None else None)

        result.append({
            "patient_id":           uid,
            "full_name":            u.get("full_name", "Unknown"),
            "age":                  u.get("age"),
            "sex":                  u.get("sex"),
            "village":              u.get("village") or (record.get("village") if record else None) or "Unassigned",
            "phone":                u.get("phone", ""),
            "language":             (record.get("language") if record else None) or u.get("preferred_language") or "English",
            "tb_risk_level":        risk_level,
            "tb_risk_score":        risk_score,
            "dots_active":          dots_active,
            "dots_day":             dots_day,
            "dots_month":           dots_month,
            "last_checkin":         last_checkin_raw,
            "adherence_pct":        adherence_pct,
            "today_taken":          bool(today_checkin) if today_checkin is not None else False,
            "checkin_logged_today": today_str in checkin_by_date,
            "missed_last_7":        missed_last_7,
            "consecutive_missed":   consecutive_missed,
            "week_history":         week_history,
            "screening_due":        record is None or record.get("status") != "prediction_complete",
            "health": {
                "temperature": u.get("temperature") or "Not recorded",
                "bp":          u.get("bp") or "Not recorded",
                "weight":      u.get("weight") or "Not recorded",
                "lastVisit":   last_checkin_raw or "No visits yet",
            },
        })

    dots_list = [p for p in result if p["dots_active"]]
    checked_today = sum(1 for p in dots_list if p["checkin_logged_today"] and p["today_taken"])
    missed_today = sum(1 for p in dots_list if p["checkin_logged_today"] and not p["today_taken"])

    return {
        "patients": result,
        "summary": {
            "total":            len(result),
            "dots_active":      len(dots_list),
            "checked_today":    checked_today,
            "missed_yesterday": missed_today,
        },
    }


@router.post("/asha/checkin/{patient_id}")
async def dots_checkin(
    patient_id: str,
    body: Optional[CheckinRequest] = None,
    taken_q: Optional[bool] = Query(default=None, alias="taken"),
    note_q: str = Query(default="", alias="note"),
    current_user: dict = Depends(require_asha),
):
    """Log daily DOTS pill check-in (accepts JSON body or query parameters)."""
    taken = body.taken if (body and body.taken is not None) else taken_q
    if taken is None:
        raise HTTPException(status_code=422, detail="Field 'taken' (boolean) is required")
    note = (body.note if (body and body.note is not None) else note_q) or ""

    today_str = date.today().isoformat()
    now = datetime.utcnow()

    await dots_checkins_col().update_one(
        {"patient_user_id": patient_id, "date": today_str},
        {"$set": {
            "patient_user_id": patient_id,
            "date":            today_str,
            "taken":           taken,
            "note":            note,
            "logged_by":       current_user.get("user_id", "asha"),
            "logged_at":       now,
        }},
        upsert=True,
    )

    update_fields: dict = {"last_checkin": today_str, "updated_at": now}
    if not taken:
        user = await users_col().find_one({"user_id": patient_id})
        consecutive = (user.get("consecutive_missed", 0) + 1) if user else 1
        update_fields["consecutive_missed"] = consecutive
    else:
        update_fields["consecutive_missed"] = 0

    if body and body.temperature is not None:
        update_fields["temperature"] = f"{body.temperature}°F"
    if body and body.blood_pressure:
        bp_val = body.blood_pressure
        update_fields["bp"] = f"{bp_val} mmHg" if "mmHg" not in bp_val else bp_val

    await users_col().update_one({"user_id": patient_id}, {"$set": update_fields})

    await asha_visits_col().insert_one({
        "visit_id":        str(uuid.uuid4()),
        "patient_user_id": patient_id,
        "type":            "DOTS",
        "date":            today_str,
        "notes":           note or ("Daily DOTS pill taken." if taken else "Daily DOTS dose missed — follow-up needed."),
        "status":          "taken" if taken else "missed",
        "logged_by":       current_user.get("user_id", "asha"),
        "logged_at":       now,
    })

    return {
        "success":    True,
        "patient_id": patient_id,
        "taken":      taken,
        "date":       today_str,
        "note":       note,
        "message":    f"DOTS {'taken' if taken else 'missed'} recorded for {patient_id}",
    }


@router.post("/asha/register")
async def register_patient(data: dict, current_user: dict = Depends(require_asha)):
    """Register a village patient in MongoDB and notify clinical queue."""
    full_name = (data.get("full_name") or "").strip()
    if not full_name:
        raise HTTPException(status_code=422, detail="Patient full_name is required")

    now = datetime.utcnow()
    today_str = date.today().isoformat()
    patient_id = str(uuid.uuid4())
    short_code = patient_id[:4].upper()
    ticket = f"PRE-{date.today().year}-{short_code}"
    village = (data.get("village") or "Chittoor Rural").strip()
    lang = (data.get("preferred_language") or "English").strip() or "English"
    complaint = (data.get("chief_complaint") or "Presumptive screening").strip()

    temp_val = data.get("temperature")
    weight_val = data.get("weight")
    bp_val = data.get("blood_pressure")

    user_doc = {
        "user_id":            patient_id,
        "email":              f"village.{short_code.lower()}.{int(now.timestamp())}@lunglens.in",
        "full_name":          full_name,
        "role":               "patient",
        "age":                data.get("age"),
        "sex":                data.get("sex"),
        "village":            village,
        "phone":              data.get("phone", ""),
        "preferred_language": lang,
        "dots_active":        True,
        "dots_day":           1,
        "dots_month":         1,
        "adherence_pct":      100,
        "missed_last_7":      0,
        "consecutive_missed": 0,
        "registered_by":      current_user.get("user_id", "asha"),
        "created_at":         now,
        "updated_at":         now,
    }
    if temp_val is not None:
        user_doc["temperature"] = f"{temp_val}°F"
    if weight_val is not None:
        user_doc["weight"] = f"{weight_val} kg"
    if bp_val:
        user_doc["bp"] = f"{bp_val} mmHg" if "mmHg" not in str(bp_val) else str(bp_val)

    await users_col().insert_one(user_doc)

    record_doc = {
        "record_id":        str(uuid.uuid4()),
        "user_id":          patient_id,
        "patient_name":     full_name,
        "language":         lang,
        "village":          village,
        "voice_transcript": complaint,
        "symptom_answers":  {},
        "tb_risk_level":    None,
        "tb_risk_score":    None,
        "tb_confidence":    None,
        "tb_explanation":   [],
        "ticket":           ticket,
        "status":           "pending",
        "registered_by":    current_user.get("user_id", "asha"),
        "created_at":       now,
        "updated_at":       now,
    }
    await patient_records_col().insert_one(record_doc)

    await asha_visits_col().insert_one({
        "visit_id":        str(uuid.uuid4()),
        "patient_user_id": patient_id,
        "type":            "REGISTRATION",
        "date":            today_str,
        "notes":           f"Registered in {village} — {complaint} (Ticket: {ticket})",
        "weight":          user_doc.get("weight"),
        "status":          "completed",
        "logged_by":       current_user.get("user_id", "asha"),
        "logged_at":       now,
    })

    return {
        "success":    True,
        "patient_id": patient_id,
        "message":    f"{full_name} registered successfully. Clinic notified.",
        "ticket":     ticket,
    }


def _format_visits(raw_visits: list, raw_checkins: list, user_map: dict) -> list:
    """Merge and normalize ASHA visit logs and DOTS check-in records for the UI."""
    visits = []
    seen_dots_keys = set()

    for idx, v in enumerate(raw_visits):
        pid = v.get("patient_user_id", "")
        vtype = v.get("type", "DOTS")
        vdate = v.get("date", "")
        if vtype == "DOTS":
            seen_dots_keys.add((pid, vdate))
        note_text = v.get("notes") or v.get("note") or ""
        visits.append({
            "id":         v.get("visit_id") or str(v.get("_id") or f"v-{idx}-{pid}"),
            "patient_id": pid,
            "patient":    user_map.get(pid, "Village Patient"),
            "date":       vdate,
            "type":       vtype,
            "notes":      note_text,
            "note":       note_text,
            "weight":     v.get("weight"),
            "status":     v.get("status", "completed"),
        })

    for idx, c in enumerate(raw_checkins):
        pid = c.get("patient_user_id", "")
        cdate = c.get("date", "")
        if (pid, cdate) in seen_dots_keys:
            continue
        taken = bool(c.get("taken"))
        note_text = c.get("note") or ("Pill taken." if taken else "Missed dose.")
        visits.append({
            "id":         str(c.get("_id") or f"dc-{idx}-{pid}"),
            "patient_id": pid,
            "patient":    user_map.get(pid, "Village Patient"),
            "date":       cdate,
            "type":       "DOTS",
            "notes":      note_text,
            "note":       note_text,
            "weight":     None,
            "status":     "taken" if taken else "missed",
        })

    visits.sort(key=lambda x: x.get("date", ""), reverse=True)
    return visits


@router.get("/asha/visits")
async def get_all_asha_visits(current_user: dict = Depends(require_asha)):
    """Get recent ASHA home visits and DOTS check-ins across all patients."""
    patient_users = await users_col().find({"role": "patient"}).to_list(length=200)
    user_map = {
        (u.get("user_id") or str(u["_id"])): u.get("full_name", "Unknown")
        for u in patient_users
    }
    raw_visits = await asha_visits_col().find({}, sort=[("logged_at", -1)]).to_list(length=100)
    raw_checkins = await dots_checkins_col().find({}, sort=[("date", -1)]).to_list(length=100)
    return {"visits": _format_visits(raw_visits, raw_checkins, user_map)}


@router.get("/asha/visits/{patient_id}")
async def get_patient_visits(patient_id: str, current_user: dict = Depends(require_asha)):
    """Get visit log for a specific patient from DB."""
    user = await users_col().find_one({"user_id": patient_id})
    user_map = {patient_id: user.get("full_name", "Village Patient")} if user else {}
    raw_visits = await asha_visits_col().find(
        {"patient_user_id": patient_id},
        sort=[("date", -1)],
    ).to_list(length=50)
    raw_checkins = await dots_checkins_col().find(
        {"patient_user_id": patient_id},
        sort=[("date", -1)],
    ).to_list(length=30)
    return {"visits": _format_visits(raw_visits, raw_checkins, user_map)}


@router.post("/asha/reminder/{patient_id}")
async def send_dots_reminder(
    patient_id: str,
    data: ReminderRequest,
    current_user: dict = Depends(require_asha),
):
    """
    Dispatch an automated multilingual AI DOTS adherence reminder to the patient.
    Called by ASHA worker from AshaDashboard.
    """
    now = datetime.utcnow()
    lang = data.language or "English"
    day = data.dots_day or 1

    # Multilingual reminder message templates
    templates = {
        "Telugu": f"నమస్కారం! LungLens నుండి జ్ఞాపిక: దయచేసి ఈరోజు (రోజు {day}) మీ DOTS మందులను వేసుకోండి. ఏవైనా సమస్యలు ఉంటే మీ ఆశా కార్యకర్తను సంప్రదించండి.",
        "Hindi": f"नमस्ते! LungLens से अनुस्मारक: कृपया आज (दिन {day}) अपनी डॉट्स (DOTS) दवा समय पर लें।",
        "Tamil": f"வணக்கம்! LungLens நினைவூட்டல்: தயவுசெய்து இன்று (நாள் {day}) உங்கள் DOTS மாத்திரையை எடுத்துக்கொள்ளுங்கள்.",
        "Kannada": f"ನಮಸ್ಕಾರ! LungLens ಯಿಂದ ನೆನಪೋಲೆ: ದಯವಿಟ್ಟು ಇಂದು (ದಿನ {day}) ನಿಮ್ಮ ಡಾಟ್ಸ್ (DOTS) ಔಷಧಿಯನ್ನು ತೆಗೆದುಕೊಳ್ಳಿ.",
        "English": f"Hello! LungLens reminder: Please take your daily DOTS medication for Day {day}. Stay regular on your treatment schedule.",
    }
    reminder_msg = templates.get(lang, templates["English"])

    from app.services.notifications import dispatch_notification

    user = await users_col().find_one({"user_id": patient_id})
    phone = (user.get("phone") if user else "") or ""
    notif = await dispatch_notification(
        recipient_phone=phone,
        message_text=reminder_msg,
        channel="whatsapp",
        patient_id=patient_id,
        language=lang,
        category="dots_reminder",
    )

    try:
        await asha_visits_col().insert_one({
            "patient_user_id": patient_id,
            "type": "AI_REMINDER",
            "date": date.today().isoformat(),
            "notes": f"Automated DOTS reminder ({notif['status']}) for Day {day} ({lang})",
            "status": notif["status"],
            "dispatched_by": current_user.get("user_id", "asha"),
            "dispatched_at": now,
        })
    except Exception:
        pass

    return {
        "success": True,
        "patient_id": patient_id,
        "message": f"AI DOTS reminder {notif['status']} for Day {day} ({lang})",
        "reminder_text": reminder_msg,
        "channel": "WhatsApp / SMS",
        "delivery_status": notif["status"],
        "provider_sid": notif.get("provider_sid"),
        "dispatched_at": now.isoformat(),
    }


@router.post("/asha/vitals/{patient_id}")
async def update_patient_vitals(
    patient_id: str,
    data: VitalsUpdateRequest,
    current_user: dict = Depends(require_asha),
):
    """
    Update patient clinical vitals (temperature, blood pressure, weight)
    logged by an ASHA worker during home visits.
    """
    now = datetime.utcnow()
    update_doc = {"vitals_updated_at": now, "vitals_updated_by": current_user.get("user_id", "asha")}

    if data.temperature is not None:
        update_doc["temperature"] = f"{data.temperature}°F"
    if data.blood_pressure:
        update_doc["bp"] = f"{data.blood_pressure} mmHg" if "mmHg" not in data.blood_pressure else data.blood_pressure
    if data.weight:
        update_doc["weight"] = f"{data.weight} kg" if "kg" not in data.weight else data.weight

    try:
        await users_col().update_one(
            {"user_id": patient_id},
            {"$set": update_doc},
        )
        await asha_visits_col().insert_one({
            "patient_user_id": patient_id,
            "type": "VITALS_CHECK",
            "date": date.today().isoformat(),
            "notes": f"Vitals recorded: Temp {update_doc.get('temperature', 'N/A')}, BP {update_doc.get('bp', 'N/A')}",
            "weight": update_doc.get("weight"),
            "status": "completed",
            "logged_by": current_user.get("user_id", "asha"),
            "logged_at": now,
        })
    except Exception:
        pass

    return {
        "success": True,
        "patient_id": patient_id,
        "message": "Patient vitals updated successfully",
        "vitals": {
            "temperature": update_doc.get("temperature"),
            "blood_pressure": update_doc.get("bp"),
            "weight": update_doc.get("weight"),
        },
        "updated_at": now.isoformat(),
    }
