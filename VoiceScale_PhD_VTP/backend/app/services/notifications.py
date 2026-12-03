"""
LungLens — WhatsApp & SMS Notification Service (Twilio + Explicit Audit Log Fallback)
Reads TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_WHATSAPP_FROM, TWILIO_SMS_FROM from env.
Never fabricates external delivery: reports 'sent_twilio' on real API call or 'logged_unconfigured'
when Twilio credentials are absent.
"""

import logging
from datetime import datetime
from typing import Dict, Any, Optional

from app.core.config import get_settings
from app.db.database import notifications_col

logger = logging.getLogger("lunglens.notifications")

try:
    from twilio.rest import Client as TwilioClient
    TWILIO_AVAILABLE = True
except ImportError:
    TwilioClient = None
    TWILIO_AVAILABLE = False


def get_notification_status() -> Dict[str, Any]:
    s = get_settings()
    creds_set = bool(s.TWILIO_ACCOUNT_SID.strip() and s.TWILIO_AUTH_TOKEN.strip())
    return {
        "twilio_installed":    TWILIO_AVAILABLE,
        "credentials_set":     creds_set,
        "whatsapp_from_set":   bool(s.TWILIO_WHATSAPP_FROM.strip()),
        "sms_from_set":        bool(s.TWILIO_SMS_FROM.strip()),
        "mode":                "twilio_live" if (TWILIO_AVAILABLE and creds_set) else "local_audit_log_only",
    }


async def dispatch_notification(
    recipient_phone: str,
    message_text: str,
    channel: str = "whatsapp",
    patient_id: Optional[str] = None,
    language: str = "English",
    category: str = "general",
) -> Dict[str, Any]:
    """Send SMS/WhatsApp via Twilio when configured, otherwise persist auditable local notification entry."""
    s = get_settings()
    now = datetime.utcnow()
    phone = (recipient_phone or "").strip()
    ch = channel.lower().strip()
    if ch not in ("whatsapp", "sms"):
        ch = "whatsapp"

    status = "logged_unconfigured"
    provider_sid = None
    provider_error = None

    creds_ok = (
        TWILIO_AVAILABLE
        and bool(s.TWILIO_ACCOUNT_SID.strip())
        and bool(s.TWILIO_AUTH_TOKEN.strip())
        and bool(phone)
    )
    from_number = s.TWILIO_WHATSAPP_FROM.strip() if ch == "whatsapp" else s.TWILIO_SMS_FROM.strip()

    if creds_ok and from_number:
        try:
            client = TwilioClient(s.TWILIO_ACCOUNT_SID.strip(), s.TWILIO_AUTH_TOKEN.strip())
            to_addr = f"whatsapp:{phone}" if (ch == "whatsapp" and not phone.startswith("whatsapp:")) else phone
            from_addr = f"whatsapp:{from_number}" if (ch == "whatsapp" and not from_number.startswith("whatsapp:")) else from_number
            msg = client.messages.create(body=message_text, from_=from_addr, to=to_addr)
            status = "sent_twilio"
            provider_sid = msg.sid
        except Exception as e:
            status = "delivery_failed"
            provider_error = str(e)
            logger.warning("Twilio %s delivery failed (%s)", ch, e)
    elif not phone:
        status = "logged_missing_phone"

    doc = {
        "patient_id":      patient_id,
        "recipient_phone": phone,
        "channel":         ch,
        "language":        language,
        "category":        category,
        "message_text":    message_text,
        "status":          status,
        "provider_sid":    provider_sid,
        "provider_error":  provider_error,
        "dispatched_at":   now,
    }
    await notifications_col().insert_one(dict(doc))
    doc["dispatched_at"] = now.isoformat()
    return doc
