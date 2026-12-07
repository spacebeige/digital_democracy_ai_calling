"""Durable background callback worker for pending citizen callback requests."""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import sys
from typing import Any

from sqlalchemy.orm import Session

from app.models import CallbackRequest, ConsentRecord

_AWAAZ_DIR = Path(__file__).resolve().parents[3] / "awaaz"
if str(_AWAAZ_DIR) not in sys.path:
    sys.path.insert(0, str(_AWAAZ_DIR))


def is_within_calling_hours(hour_local: int | None = None) -> bool:
    """Enforce India-friendly calling hours (08:00-21:00) unless bypassed for local SIP tests."""
    if os.getenv("ALLOW_OUTBOUND_ANYTIME", "1").lower() in {"1", "true", "yes"}:
        return True
    hr = hour_local if hour_local is not None else datetime.now().hour
    return 8 <= hr < 21


async def process_callback_request(db: Session, cb: CallbackRequest) -> dict[str, Any]:
    """Validate consent, destination, opt-out, and initiate outbound call via OutboundCallService."""
    if not cb.consent_given:
        cb.status = "CANCELLED"
        cb.last_error = "Explicit callback consent not provided"
        db.commit()
        return {"request_uuid": cb.request_uuid, "status": cb.status, "error": cb.last_error}

    opt = db.query(ConsentRecord).filter(ConsentRecord.phone_number == cb.destination).first()
    if opt and opt.opted_out:
        cb.status = "CANCELLED"
        cb.last_error = "Recipient opted out of automated calls"
        db.commit()
        return {"request_uuid": cb.request_uuid, "status": cb.status, "error": cb.last_error}

    if not is_within_calling_hours():
        return {"request_uuid": cb.request_uuid, "status": cb.status, "deferred": "outside_calling_hours"}

    if cb.attempts >= cb.max_attempts:
        cb.status = "FAILED"
        cb.last_error = "Max retry attempts reached"
        db.commit()
        return {"request_uuid": cb.request_uuid, "status": cb.status, "error": cb.last_error}

    from outbound_call_service import OutboundCallRequest, OutboundCallService

    cb.attempts += 1
    cb.status = "CALLING"
    db.commit()

    svc = OutboundCallService()
    res = await svc.originate(
        OutboundCallRequest(
            destination=cb.destination,
            destination_type=cb.destination_type,
            mode="general",
            language=cb.preferred_language or "auto",
            initial_context=cb.reason,
            campaign_ref=f"callback:{cb.request_uuid}",
        ),
        wait_for_answer=False,
    )
    cb.session_id = res.session_id or cb.session_id
    if res.ok:
        cb.status = "RINGING"
        cb.last_error = None
    else:
        cb.status = "PENDING" if cb.attempts < cb.max_attempts and res.status in {"BUSY", "NO_ANSWER"} else "FAILED"
        cb.last_error = res.error
    db.commit()
    return {
        "request_uuid": cb.request_uuid,
        "status": cb.status,
        "session_id": cb.session_id,
        "channel_id": res.channel_id,
        "error": cb.last_error,
    }
