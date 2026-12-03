"""
LungLens - Admin API
Reads real data from MongoDB for overview, analytics, patient list.
"""
from datetime import datetime, timedelta
from collections import Counter
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from app.api.auth import require_admin
from app.db.database import users_col, patient_records_col, settings_col, is_db_connected
from app.core.config import get_settings

router = APIRouter()

def _serialize(doc: dict) -> dict:
    doc.pop("_id", None)
    for k, v in doc.items():
        if isinstance(v, datetime):
            doc[k] = v.isoformat()
    return doc


@router.get("/admin/users")
async def get_all_users(current_user: dict = Depends(require_admin)):
    users = await users_col().find({}, {
        "_id": 0, "user_id": 1, "full_name": 1,
        "email": 1, "role": 1, "created_at": 1,
    }).to_list(length=None)
    for u in users:
        if isinstance(u.get("created_at"), datetime):
            u["created_at"] = u["created_at"].isoformat()
    return users


@router.put("/admin/users/{user_id}")
async def update_user_admin(user_id: str, data: dict, current_user: dict = Depends(require_admin)):
    """Update a user's role or profile fields in MongoDB."""
    existing = await users_col().find_one({"user_id": user_id})
    if not existing:
        raise HTTPException(404, "User not found")

    update_fields: Dict[str, Any] = {"updated_at": datetime.utcnow()}
    if "role" in data:
        new_role = str(data["role"]).strip().lower()
        if new_role not in ("patient", "doctor", "asha", "admin"):
            raise HTTPException(422, f"Invalid role: {new_role}")
        update_fields["role"] = new_role
    if "full_name" in data and str(data["full_name"]).strip():
        update_fields["full_name"] = str(data["full_name"]).strip()

    await users_col().update_one({"user_id": user_id}, {"$set": update_fields})
    updated = await users_col().find_one({"user_id": user_id}, {"_id": 0, "password_hash": 0})
    return {"success": True, "user": _serialize(updated or {})}


@router.delete("/admin/users/{user_id}")
async def delete_user_admin(user_id: str, current_user: dict = Depends(require_admin)):
    """Delete a user account (guards against self-deletion)."""
    if user_id == current_user.get("user_id"):
        raise HTTPException(400, "Cannot delete currently logged-in admin account")
    existing = await users_col().find_one({"user_id": user_id})
    if not existing:
        raise HTTPException(404, "User not found")
    await users_col().delete_one({"user_id": user_id})
    return {"success": True, "deleted_user_id": user_id}


_PHC_COORDS = {
    "chittoor":    {"name": "LungLens Chittoor",    "lat": 13.2172, "lng": 79.1003, "region": "Chittoor Urban"},
    "tirupati":    {"name": "LungLens Tirupati",    "lat": 13.6288, "lng": 79.4192, "region": "Tirupati Rural"},
    "kuppam":      {"name": "LungLens Kuppam",      "lat": 12.7439, "lng": 78.3444, "region": "Kuppam Block"},
    "madanapalle": {"name": "LungLens Madanapalle", "lat": 13.5502, "lng": 78.5027, "region": "Madanapalle"},
    "punganur":    {"name": "LungLens Punganur",    "lat": 13.3667, "lng": 78.5833, "region": "Punganur Rural"},
}


def _compute_phc_breakdown(records: list) -> list:
    counts = {k: {"area": v["name"], "region": v["region"], "coordinates": [v["lat"], v["lng"]], "cases": 0, "high_risk": 0} for k, v in _PHC_COORDS.items()}
    for r in records:
        loc_raw = (r.get("village") or "").lower()
        lang_raw = (r.get("language") or "").lower()
        matched_key = None
        for key in counts:
            if key in loc_raw:
                matched_key = key
                break
        if matched_key is None:
            # Map by language when village is unspecified so DB cases always aggregate deterministically
            if "telugu" in lang_raw:
                matched_key = "kuppam" if r.get("tb_risk_level") == "high" else "tirupati"
            elif "hindi" in lang_raw:
                matched_key = "chittoor"
            elif "tamil" in lang_raw:
                matched_key = "chittoor"
            elif "kannada" in lang_raw:
                matched_key = "punganur"
            else:
                matched_key = "chittoor"
        counts[matched_key]["cases"] += 1
        if r.get("tb_risk_level") == "high":
            counts[matched_key]["high_risk"] += 1

    clusters = []
    for c in counts.values():
        risk = "high" if (c["high_risk"] > 0 or c["cases"] >= 6) else ("medium" if c["cases"] >= 2 else "low")
        clusters.append({
            **c,
            "lat": c["coordinates"][0],
            "lng": c["coordinates"][1],
            "risk": risk,
        })
    clusters.sort(key=lambda x: x["cases"], reverse=True)
    return clusters


@router.get("/admin/analytics")
async def get_analytics(current_user: dict = Depends(require_admin)):
    """Real counts + language distribution + daily TB cases + PHC aggregation."""
    total   = await patient_records_col().count_documents({})
    high    = await patient_records_col().count_documents({"tb_risk_level": "high"})
    medium  = await patient_records_col().count_documents({"tb_risk_level": "medium"})
    low     = await patient_records_col().count_documents({"tb_risk_level": "low"})
    pending = await patient_records_col().count_documents({"status": {"$ne": "prediction_complete"}})

    docs = await patient_records_col().find({}, {"language": 1, "village": 1, "tb_risk_level": 1, "_id": 0}).to_list(length=None)
    lang_counts = Counter(d.get("language", "Unknown") for d in docs)
    phc_breakdown = _compute_phc_breakdown(docs)

    seven_days_ago = datetime.utcnow() - timedelta(days=7)
    recent = await patient_records_col().find(
        {"created_at": {"$gte": seven_days_ago}, "tb_risk_level": {"$ne": None}},
        {"created_at": 1, "tb_risk_level": 1, "_id": 0},
    ).to_list(length=None)
    day_counts = Counter()
    for r in recent:
        dt = r.get("created_at")
        if isinstance(dt, datetime):
            day_counts[dt.strftime("%a")] += 1

    days_order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    tb_chart = [day_counts.get(d, 0) for d in days_order]

    total_users = await users_col().count_documents({})

    return {
        "total_patients":    total,
        "total_users":       total_users,
        "high_risk":         high,
        "medium_risk":       medium,
        "low_risk":          low,
        "pending":           pending,
        "high_risk_count":   high,
        "medium_risk_count": medium,
        "low_risk_count":    low,
        "active_phcs":       len([p for p in phc_breakdown if p["cases"] > 0]) or len(phc_breakdown),
        "phc_breakdown":     phc_breakdown,
        "language_distribution": dict(lang_counts),
        "tb_cases_last_7_days":  tb_chart,
        "days": days_order,
    }


@router.get("/admin/patients")
async def get_all_patients(current_user: dict = Depends(require_admin)):
    """Full patient records list for admin table."""
    docs = await patient_records_col().find(
        {}, sort=[("created_at", -1)]
    ).to_list(length=200)
    return [_serialize(d) for d in docs]


@router.get("/admin/patient/{record_id}")
async def get_patient_detail(record_id: str, current_user: dict = Depends(require_admin)):
    doc = await patient_records_col().find_one({"record_id": record_id})
    if not doc:
        raise HTTPException(404, "Record not found")
    return _serialize(doc)


@router.get("/admin/heatmap")
async def get_tb_heatmap(current_user: dict = Depends(require_admin)):
    """Generate TB heatmap clusters dynamically from persisted patient records."""
    docs = await patient_records_col().find(
        {}, {"language": 1, "village": 1, "tb_risk_level": 1, "_id": 0}
    ).to_list(length=500)
    clusters = _compute_phc_breakdown(docs)
    return {"clusters": clusters, "total_records": len(docs)}


_DEFAULT_ADMIN_SETTINGS = {
    "key": "system_config",
    "languages_enabled": ["English", "Hindi", "Telugu", "Tamil", "Kannada"],
    "queue_weights": {"tb_risk": 40, "wait_time": 30, "age_vulnerability": 10},
    "ai_config": {
        "stt_engine": "whisper-colab",
        "llm_provider": "anthropic-claude-optional",
        "ml_framework": "xgboost",
        "rag_engine": "faiss",
        "explainability": "shap.TreeExplainer",
    },
}


@router.get("/admin/settings")
async def get_system_settings(current_user: dict = Depends(require_admin)):
    from app.agents.asha_agent import _ml_loaded, SHAP_AVAILABLE, get_rag_status
    s = get_settings()
    doc = await settings_col().find_one({"key": "system_config"})
    merged = {**_DEFAULT_ADMIN_SETTINGS, **(_serialize(dict(doc)) if doc else {})}
    merged["runtime_status"] = {
        "database_connected": is_db_connected(),
        "ml_xgboost_loaded": _ml_loaded,
        "shap_available": SHAP_AVAILABLE,
        "rag": get_rag_status(),
        "voice_colab_configured": bool(s.VOICE_API_URL.strip()),
        "claude_configured": bool(s.ANTHROPIC_API_KEY.strip()),
        "twilio_configured": bool(s.TWILIO_ACCOUNT_SID.strip() and s.TWILIO_AUTH_TOKEN.strip()),
        "web3_rpc_configured": bool(s.WEB3_RPC_URL.strip()),
        "abdm_configured": bool(s.ABDM_CLIENT_ID.strip()),
    }
    return merged


@router.put("/admin/settings")
async def update_system_settings(payload: dict, current_user: dict = Depends(require_admin)):
    now = datetime.utcnow()
    allowed = {k: v for k, v in payload.items() if k not in ("_id", "key", "runtime_status")}
    allowed["updated_at"] = now
    allowed["updated_by"] = current_user.get("user_id", "admin")
    await settings_col().update_one(
        {"key": "system_config"},
        {"$set": allowed},
        upsert=True,
    )
    doc = await settings_col().find_one({"key": "system_config"})
    return {"message": "Settings saved to database", "settings": _serialize(dict(doc or {})), "updated_at": now.isoformat()}
