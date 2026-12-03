"""
LungLens - MongoDB Connection via Motor (async)
Includes seamless in-memory fallback with verified pre-seeded demo users when external MongoDB is offline.
"""
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from app.core.config import get_settings
from datetime import datetime
import uuid

settings = get_settings()

_client: AsyncIOMotorClient = None
_db: AsyncIOMotorDatabase = None
_connected: bool = False

# ── Mock Storage Engine for Offline / Standalone Execution ────────────────────

def _sort_key_val(val):
    if val is None:
        return (0, 0, 0)
    if isinstance(val, datetime):
        return (1, 0, val.timestamp())
    if isinstance(val, (int, float)):
        return (1, 1, float(val))
    return (1, 2, str(val))


def _apply_sort(docs: list, sort_spec) -> list:
    if not sort_spec:
        return docs
    items = sort_spec if isinstance(sort_spec, list) else [sort_spec]
    sorted_docs = list(docs)
    for key, direction in reversed(items):
        sorted_docs.sort(key=lambda d: _sort_key_val(d.get(key)), reverse=(direction == -1))
    return sorted_docs


def _apply_projection(doc: dict, projection: dict | None) -> dict:
    if not projection:
        return dict(doc)
    include_keys = [k for k, v in projection.items() if k != "_id" and v]
    if include_keys:
        out = {k: doc[k] for k in include_keys if k in doc}
        if projection.get("_id", 1) and "_id" in doc:
            out["_id"] = doc["_id"]
        return out
    out = dict(doc)
    for k, v in projection.items():
        if not v:
            out.pop(k, None)
    return out


class MockCursor:
    def __init__(self, docs, projection=None, sort=None, limit=None):
        self._docs = list(docs)
        self._projection = projection
        self._sort_spec = sort
        self._limit_n = limit

    def sort(self, key_or_list, direction=1):
        if isinstance(key_or_list, list):
            self._sort_spec = key_or_list
        else:
            self._sort_spec = [(key_or_list, direction)]
        return self

    def limit(self, n):
        self._limit_n = n
        return self

    async def to_list(self, length=None):
        docs = _apply_sort(self._docs, self._sort_spec)
        if length is not None:
            docs = docs[:length]
        elif self._limit_n is not None:
            docs = docs[:self._limit_n]
        return [_apply_projection(d, self._projection) for d in docs]

class InsertOneResult:
    def __init__(self, inserted_id):
        self.inserted_id = inserted_id

class UpdateResult:
    def __init__(self, matched_count=1, modified_count=1):
        self.matched_count = matched_count
        self.modified_count = modified_count

class MockCollection:
    def __init__(self, name, initial_docs=None):
        self.name = name
        self.docs = list(initial_docs) if initial_docs else []

    def _matches_op(self, doc, key, ops: dict) -> bool:
        val = doc.get(key)
        for op, target in ops.items():
            if op == "$in" and val not in target:
                return False
            elif op == "$ne" and val == target:
                return False
            elif op == "$gt" and (val is None or _sort_key_val(val) <= _sort_key_val(target)):
                return False
            elif op == "$gte" and (val is None or _sort_key_val(val) < _sort_key_val(target)):
                return False
            elif op == "$lt" and (val is None or _sort_key_val(val) >= _sort_key_val(target)):
                return False
            elif op == "$lte" and (val is None or _sort_key_val(val) > _sort_key_val(target)):
                return False
            elif op == "$exists" and ((key in doc) != bool(target)):
                return False
        return True

    def _matches(self, doc, query):
        for k, v in query.items():
            if isinstance(v, dict):
                if not self._matches_op(doc, k, v):
                    return False
            elif doc.get(k) != v:
                return False
        return True

    async def create_index(self, *args, **kwargs):
        return "mock_index"

    async def find_one(self, query=None, projection=None, sort=None):
        query = query or {}
        matches = [d for d in self.docs if self._matches(d, query)]
        if not matches:
            return None
        matches = _apply_sort(matches, sort)
        return _apply_projection(matches[0], projection)

    def find(self, query=None, projection=None, sort=None, limit=None):
        query = query or {}
        matches = [d for d in self.docs if self._matches(d, query)]
        return MockCursor(matches, projection=projection, sort=sort, limit=limit)

    async def insert_one(self, doc):
        d = dict(doc)
        if "_id" not in d:
            d["_id"] = str(uuid.uuid4())
        self.docs.append(d)
        return InsertOneResult(d["_id"])

    async def update_one(self, filter_query, update_dict, upsert=False):
        matched = False
        for i, d in enumerate(self.docs):
            if self._matches(d, filter_query):
                matched = True
                if "$set" in update_dict:
                    self.docs[i].update(update_dict["$set"])
                if "$inc" in update_dict:
                    for k, delta in update_dict["$inc"].items():
                        self.docs[i][k] = (self.docs[i].get(k, 0) or 0) + delta
                if "$push" in update_dict:
                    for k, item in update_dict["$push"].items():
                        self.docs[i].setdefault(k, []).append(item)
                break
        if not matched and upsert:
            new_doc = dict(filter_query)
            if "$set" in update_dict:
                new_doc.update(update_dict["$set"])
            await self.insert_one(new_doc)
            return UpdateResult(0, 1)
        return UpdateResult(1 if matched else 0, 1 if matched else 0)

    async def update_many(self, filter_query, update_dict):
        count = 0
        for i, d in enumerate(self.docs):
            if self._matches(d, filter_query):
                if "$set" in update_dict:
                    self.docs[i].update(update_dict["$set"])
                count += 1
        return UpdateResult(count, count)

    async def delete_one(self, filter_query):
        for i, d in enumerate(self.docs):
            if self._matches(d, filter_query):
                self.docs.pop(i)
                return type("DeleteResult", (), {"deleted_count": 1})()
        return type("DeleteResult", (), {"deleted_count": 0})()

    async def count_documents(self, query=None):
        query = query or {}
        return len([d for d in self.docs if self._matches(d, query)])

# Pre-seeded official demo accounts with verified bcrypt hashes
_DEFAULT_USERS = [
    {
        "user_id": "pt-ramesh-101",
        "email": "patient@lunglens.in",
        "full_name": "Ramesh Kumar (Patient)",
        "role": "patient",
        "age": 46,
        "sex": "M",
        "village": "Kuppam Block",
        "phone": "+91 98480 12345",
        "preferred_language": "Telugu",
        "temperature": "98.8°F",
        "bp": "126/82 mmHg",
        "weight": "58 kg",
        "dots_active": True,
        "dots_day": 14,
        "dots_month": 1,
        "adherence_pct": 86,
        "password_hash": "$2b$12$y06LcSK/KsQsQUA.x7WpTut4LsVq16R6ziePLEMERiRPYn/xqQjre", # patient123
        "email_verified": True,
        "created_at": datetime.utcnow()
    },
    {
        "user_id": "doc-ananya-201",
        "email": "doctor@lunglens.in",
        "full_name": "Dr. Ananya Sharma (Doctor)",
        "role": "doctor",
        "password_hash": "$2b$12$2qDPujYOvmVBtKQuzl4Oqumo2fzSuBSyZeHakXUJ6wROP1KejA6Xe", # doctor123
        "email_verified": True,
        "created_at": datetime.utcnow()
    },
    {
        "user_id": "asha-lakshmi-301",
        "email": "asha@lunglens.in",
        "full_name": "Lakshmi Devi (ASHA Worker)",
        "role": "asha",
        "password_hash": "$2b$12$nvBlVBTV4rhEBzvnPG8zq.Apm2UHiptTOseJ3uG15HW9S6T4e3G0y", # asha123
        "email_verified": True,
        "created_at": datetime.utcnow()
    },
    {
        "user_id": "adm-dho-401",
        "email": "admin@lunglens.in",
        "full_name": "District Health Officer (Admin)",
        "role": "admin",
        "password_hash": "$2b$12$4SNPFFJA9LbREPBKPF615eIhugV5eXycyZc1HQtmAa2EVfq93n2mO", # admin123
        "email_verified": True,
        "created_at": datetime.utcnow()
    }
]

_DEFAULT_PATIENT_RECORDS = [
    {
        "record_id": "rec-pt-001",
        "patient_id": "PT-2026-001",
        "user_id": "pt-ramesh-101",
        "patient_name": "Ramesh Kumar",
        "age": 46,
        "sex": "Male",
        "village": "Kuppam Block",
        "phone": "+91 98480 12345",
        "language": "Telugu",
        "voice_transcript": "నాకు మూడు వారాలుగా దగ్గు ఉంది, రాత్రి వేళల్లో జ్వరం వస్తుంది.",
        "symptom_answers": {"coughPhlegm": "yes", "nightFever": "yes", "weightLoss": "yes"},
        "tb_risk_level": "high",
        "tb_risk_score": 88,
        "tb_confidence": 92.5,
        "priority": "P1",
        "status": "prediction_complete",
        "dots_active": True,
        "dots_day": 14,
        "dots_month": 1,
        "adherence_pct": 92.8,
        "today_taken": True,
        "missed_last_7": 0,
        "consecutive_missed": 0,
        "screening_due": False,
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow()
    },
    {
        "record_id": "rec-pt-002",
        "patient_id": "PT-2026-002",
        "user_id": "pt-suresh-102",
        "patient_name": "Suresh Babu",
        "age": 52,
        "sex": "Male",
        "village": "Tirupati Rural",
        "phone": "+91 98480 54321",
        "language": "Telugu",
        "voice_transcript": "దగ్గు రెండు వారాలుగా ఉంది, రక్తం పడలేదు.",
        "symptom_answers": {"coughPhlegm": "yes", "coughingBlood": "no"},
        "tb_risk_level": "medium",
        "tb_risk_score": 54,
        "tb_confidence": 85.0,
        "priority": "P2",
        "status": "prediction_complete",
        "dots_active": True,
        "dots_day": 28,
        "dots_month": 1,
        "adherence_pct": 89.2,
        "today_taken": False,
        "missed_last_7": 1,
        "consecutive_missed": 1,
        "screening_due": True,
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow()
    }
]

_DEFAULT_DOTS_CHECKINS = [
    {
        "checkin_id": f"chk-ramesh-{d}",
        "patient_user_id": "pt-ramesh-101",
        "date": (datetime.utcnow().date()).isoformat() if d == 0 else __import__("datetime").date.fromordinal(datetime.utcnow().date().toordinal() - d).isoformat(),
        "taken": d != 3,
        "notes": "Seeded DOTS check-in" if d != 3 else "Dose delayed",
        "logged_by": "asha-lakshmi-301",
        "logged_at": datetime.utcnow(),
    }
    for d in range(6, -1, -1)
]

_DEFAULT_SETTINGS = [
    {
        "key": "system_config",
        "ai_confidence_threshold": 0.70,
        "high_risk_threshold": 65,
        "medium_risk_threshold": 40,
        "default_language": "Telugu",
        "whatsapp_reminders_enabled": True,
        "abdm_sandbox_mode": True,
        "blockchain_anchoring_enabled": True,
        "cough_acoustic_enabled": True,
        "updated_at": datetime.utcnow(),
    }
]

_fallback_db = {
    "users": MockCollection("users", _DEFAULT_USERS),
    "patient_records": MockCollection("patient_records", _DEFAULT_PATIENT_RECORDS),
    "dots_checkins": MockCollection("dots_checkins", _DEFAULT_DOTS_CHECKINS),
    "asha_visits": MockCollection("asha_visits", []),
    "sessions": MockCollection("sessions", []),
    "settings": MockCollection("settings", _DEFAULT_SETTINGS),
    "blockchain_records": MockCollection("blockchain_records", []),
    "notifications": MockCollection("notifications", []),
    "audio_screenings": MockCollection("audio_screenings", []),
}


async def _seed_initial_data_if_empty():
    """Ensure baseline demo/reference records exist on fresh MongoDB databases."""
    if await _db.users.count_documents({}) == 0:
        await _db.users.insert_many([{**u} for u in _DEFAULT_USERS])
    else:
        for u in _DEFAULT_USERS:
            await _db.users.update_one(
                {"user_id": u["user_id"], "email": {"$regex": r"@phc\.gov\.in$"}},
                {"$set": {"email": u["email"]}},
            )
            if u["user_id"] == "doc-ananya-201":
                await _db.users.update_one(
                    {"user_id": u["user_id"], "full_name": {"$regex": r"PHC Doctor"}},
                    {"$set": {"full_name": u["full_name"]}},
                )
    if await _db.patient_records.count_documents({}) == 0:
        await _db.patient_records.insert_many([{**r} for r in _DEFAULT_PATIENT_RECORDS])
    if await _db.dots_checkins.count_documents({}) == 0:
        await _db.dots_checkins.insert_many([{**c} for c in _DEFAULT_DOTS_CHECKINS])
    if await _db.settings.count_documents({"key": "system_config"}) == 0:
        await _db.settings.insert_one({**_DEFAULT_SETTINGS[0]})


async def connect_db():
    global _client, _db, _connected
    try:
        _client = AsyncIOMotorClient(settings.MONGODB_URL, serverSelectionTimeoutMS=3000)
        await _client.admin.command("ping")
        _db = _client[settings.MONGODB_DB_NAME]

        # ── Indexes ────────────────────────────────────────────────────────────────
        await _db.users.create_index("email", unique=True)
        await _db.users.create_index("user_id", unique=True)

        await _db.patient_records.create_index("patient_id")
        await _db.patient_records.create_index("user_id")
        await _db.patient_records.create_index("created_at")
        await _db.patient_records.create_index("tb_risk_level")

        await _db.dots_checkins.create_index("patient_user_id")
        await _db.dots_checkins.create_index("date")
        await _db.dots_checkins.create_index([("patient_user_id", 1), ("date", -1)])

        await _db.asha_visits.create_index("patient_user_id")
        await _db.asha_visits.create_index("logged_by")
        await _db.asha_visits.create_index("date")

        await _db.settings.create_index("key", unique=True)
        await _db.blockchain_records.create_index("record_id")
        await _db.notifications.create_index("patient_id")
        await _db.audio_screenings.create_index("record_id")

        await _seed_initial_data_if_empty()
        _connected = True
        print(f"[DB] Connected to persistent MongoDB: {settings.MONGODB_DB_NAME}")
    except Exception as e:
        _connected = False
        allow_fallback = getattr(settings, "ALLOW_INMEMORY_FALLBACK", True)
        if not allow_fallback:
            raise RuntimeError(
                f"Persistent MongoDB required (ALLOW_INMEMORY_FALLBACK=False), connection failed: {e}"
            ) from e
        print(f"[DB] MongoDB unavailable ({e}). Running in explicit dev fallback (ALLOW_INMEMORY_FALLBACK=True).")


async def close_db():
    global _client, _connected
    if _client:
        _client.close()
        _connected = False
        print("[DB] MongoDB connection closed")


def get_db():
    return _db if _connected else _fallback_db


def is_db_connected() -> bool:
    """Check if MongoDB connection is active and responsive."""
    return _connected


# ── Collection helpers ─────────────────────────────────────────────────────────
def users_col():
    return _db["users"] if _connected else _fallback_db["users"]


def sessions_col():
    return _db["sessions"] if _connected else _fallback_db["sessions"]


def patient_records_col():
    return _db["patient_records"] if _connected else _fallback_db["patient_records"]


def dots_checkins_col():
    """Daily DOTS pill check-in records."""
    return _db["dots_checkins"] if _connected else _fallback_db["dots_checkins"]


def asha_visits_col():
    """ASHA worker visit log entries."""
    return _db["asha_visits"] if _connected else _fallback_db["asha_visits"]


def settings_col():
    return _db["settings"] if _connected else _fallback_db["settings"]


def blockchain_records_col():
    return _db["blockchain_records"] if _connected else _fallback_db["blockchain_records"]


def notifications_col():
    return _db["notifications"] if _connected else _fallback_db["notifications"]


def audio_screenings_col():
    return _db["audio_screenings"] if _connected else _fallback_db["audio_screenings"]
