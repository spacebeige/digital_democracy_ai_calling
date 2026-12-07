from __future__ import annotations

import base64
import hashlib
import hmac
import re

from app.config import (
    SMS_DEFAULT_COUNTRY_CODE,
    SMS_DRY_RUN,
    SMS_MMS_FALLBACK_TO_TEXT,
    TWILIO_ACCOUNT_SID,
    TWILIO_AUTH_TOKEN,
    TWILIO_FROM_NUMBER,
)


NON_DIGIT_PATTERN = re.compile(r"[^0-9]")


def _twilio_message_url(message_sid: str | None) -> str | None:
    sid = (message_sid or "").strip()
    if not sid or not TWILIO_ACCOUNT_SID:
        return None
    return f"https://api.twilio.com/2010-04-01/Accounts/{TWILIO_ACCOUNT_SID}/Messages/{sid}.json"


def _normalize_sms_number(phone: str) -> str:
    digits = NON_DIGIT_PATTERN.sub("", phone or "")
    if not digits:
        raise ValueError("Phone number must include digits")

    if phone.strip().startswith("+"):
        return f"+{digits}"

    if len(digits) == 10 and SMS_DEFAULT_COUNTRY_CODE.startswith("+"):
        return f"{SMS_DEFAULT_COUNTRY_CODE}{digits}"

    return f"+{digits}"


def build_ticket_sms_text(
    custom_text: str,
    ticket_id: str,
    session_id: str | None = None,
    qr_link: str | None = None,
) -> str:
    custom = (custom_text or "").strip()
    ticket = (ticket_id or "").strip()
    if not custom:
        raise ValueError("custom_text cannot be empty")
    if not ticket:
        raise ValueError("ticket_id cannot be empty")

    lines = [custom, f"Ticket ID: {ticket}"]
    if session_id and session_id.strip():
        lines.append(f"Session: {session_id.strip()}")
    if qr_link and qr_link.strip():
        lines.append("Click the link below to generate session QR")
        lines.append(f"Track Link: {qr_link.strip()}")
    return "\n".join(lines)


def _append_ticket_metadata(lines: list[str], metadata: dict | None) -> None:
    if not metadata:
        return

    ordered_keys = [
        ("id", "ID"),
        ("issue", "Issue"),
        ("location", "Location"),
        ("priority", "Priority"),
        ("status", "Status"),
        ("created_at", "Created At"),
        ("updated_at", "Updated At"),
    ]
    for key, label in ordered_keys:
        value = metadata.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            lines.append(f"{label}: {text}")


def _create_twilio_message(
    client,
    to: str,
    body: str,
    media_url: str | None = None,
):
    payload = {
        "to": to,
        "from_": TWILIO_FROM_NUMBER,
        "body": body,
    }
    if media_url:
        payload["media_url"] = [media_url]
    return client.messages.create(**payload)


def send_ticket_sms(
    to: str,
    custom_text: str,
    ticket_id: str,
    media_url: str | None = None,
    session_id: str | None = None,
    qr_link: str | None = None,
    ticket_metadata: dict | None = None,
    dry_run: bool = False,
) -> dict:
    normalized_to = _normalize_sms_number(to)
    normalized_qr_link = (qr_link or "").strip() or None
    body_lines = build_ticket_sms_text(
        custom_text,
        ticket_id,
        session_id,
        qr_link=normalized_qr_link,
    ).split("\n")
    _append_ticket_metadata(body_lines, ticket_metadata)
    body = "\n".join(body_lines)

    normalized_media_url = (media_url or "").strip() or None

    effective_dry_run = dry_run or SMS_DRY_RUN
    if effective_dry_run:
        return {
            "success": True,
            "to": normalized_to,
            "ticket_id": ticket_id,
            "body": body,
            "qr_link": normalized_qr_link,
            "media_url": None,
            "status": "dry_run",
            "detail": "dry_run does not create a Twilio message link",
        }

    if not TWILIO_ACCOUNT_SID or not TWILIO_AUTH_TOKEN or not TWILIO_FROM_NUMBER:
        raise RuntimeError("Twilio credentials are missing. Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER")

    try:
        from twilio.base.exceptions import TwilioException
        from twilio.rest import Client
    except ImportError as exc:
        raise RuntimeError("twilio package is required for live SMS dispatch. Install with: pip install twilio") from exc

    client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    try:
        message = _create_twilio_message(
            client=client,
            to=normalized_to,
            body=body,
            media_url=normalized_media_url,
        )
    except TwilioException as exc:
        if normalized_media_url and SMS_MMS_FALLBACK_TO_TEXT:
            try:
                fallback_message = _create_twilio_message(
                    client=client,
                    to=normalized_to,
                    body=body,
                    media_url=None,
                )
                twilio_url = _twilio_message_url(fallback_message.sid)
                return {
                    "success": True,
                    "to": normalized_to,
                    "ticket_id": ticket_id,
                    "body": body,
                    "qr_link": normalized_qr_link,
                    "media_url": twilio_url,
                    "status": fallback_message.status or "queued",
                    "sid": fallback_message.sid,
                    "detail": f"MMS failed and fallback to text SMS was used: {exc}",
                }
            except TwilioException as fallback_exc:
                return {
                    "success": False,
                    "to": normalized_to,
                    "ticket_id": ticket_id,
                    "body": body,
                    "qr_link": normalized_qr_link,
                    "media_url": None,
                    "status": "failed",
                    "detail": f"MMS failed: {exc}; text fallback failed: {fallback_exc}",
                }

        return {
            "success": False,
            "to": normalized_to,
            "ticket_id": ticket_id,
            "body": body,
            "qr_link": normalized_qr_link,
            "media_url": None,
            "status": "failed",
            "detail": str(exc),
        }

    twilio_url = _twilio_message_url(message.sid)

    return {
        "success": True,
        "to": normalized_to,
        "ticket_id": ticket_id,
        "body": body,
        "qr_link": normalized_qr_link,
        "media_url": twilio_url,
        "status": message.status or "queued",
        "sid": message.sid,
    }


def validate_twilio_signature(
    url: str,
    params: dict[str, str],
    signature: str,
    auth_token: str | None = None,
) -> bool:
    """Validate an X-Twilio-Signature header using Twilio's RequestValidator (or HMAC-SHA1 fallback)."""
    token = (auth_token if auth_token is not None else TWILIO_AUTH_TOKEN) or ""
    if not token or not signature:
        return False

    sig = signature.strip()
    try:
        from twilio.request_validator import RequestValidator

        return bool(RequestValidator(token).validate(url, params, sig))
    except ImportError:
        data = url + "".join(f"{k}{params[k]}" for k in sorted(params.keys()))
        digest = hmac.new(token.encode("utf-8"), data.encode("utf-8"), hashlib.sha1).digest()
        expected = base64.b64encode(digest).decode("utf-8")
        return hmac.compare_digest(expected, sig)


_OPT_OUT_KEYWORDS = {
    "stop", "stopall", "unsubscribe", "cancel", "end", "quit",
    "रोकें", "बंद", "बंद करें",
}
_OPT_IN_KEYWORDS = {"start", "yes", "unstop", "subscribe", "शुरू"}
_HELP_KEYWORDS = {"help", "info", "मदद", "सहायता"}


def normalize_sms_number(phone: str) -> str:
    return _normalize_sms_number(phone)


def classify_inbound_keyword(body: str) -> str:
    """Classify inbound SMS compliance keywords: OPT_OUT, OPT_IN, HELP, or MESSAGE."""
    tokens = {tok.strip(".,!?") for tok in (body or "").strip().lower().split() if tok.strip()}
    if tokens & _OPT_OUT_KEYWORDS:
        return "OPT_OUT"
    if tokens & _OPT_IN_KEYWORDS:
        return "OPT_IN"
    if tokens & _HELP_KEYWORDS:
        return "HELP"
    return "MESSAGE"


def is_valid_mobile_number(phone: str | None) -> bool:
    """Return True only for real >=10-digit mobile numbers, never short SIP extensions like 1002."""
    digits = NON_DIGIT_PATTERN.sub("", phone or "")
    return len(digits) >= 10


def build_localized_ticket_sms_body(
    *,
    language: str,
    ticket_id: str,
    summary: str,
    department: str,
    expected_resolution_date: str | None = None,
) -> str:
    """Build multilingual (hi/mr/en) grievance confirmation text with AWAAZ identification."""
    lang = (language or "en").lower()
    deadline_str = expected_resolution_date or {
        "hi": "प्रक्रियाधीन (तिथि शीघ्र सूचित की जाएगी)",
        "mr": "प्रक्रियेत (तारीख लवकरच कळवली जाईल)",
        "en": "Pending confirmation",
    }.get(lang, "Pending confirmation")

    if lang == "hi":
        return (
            f"AWAAZ नागरिक सहायता: आपकी शिकायत सफलतापूर्वक दर्ज कर ली गई है।\n"
            f"सारांश: {summary}\n"
            f"विभाग: {department}\n"
            f"अपेक्षित समाधान तिथि: {deadline_str}"
        )
    if lang == "mr":
        return (
            f"AWAAZ नागरिक सहाय्य: आपली तक्रार यशस्वीरीत्या नोंदवली आहे.\n"
            f"तपशील: {summary}\n"
            f"विभाग: {department}\n"
            f"अपेक्षित निवारण तारीख: {deadline_str}"
        )
    return (
        f"AWAAZ Citizen Assistance: Your grievance has been recorded.\n"
        f"Summary: {summary}\n"
        f"Department: {department}\n"
        f"Expected Resolution Date: {deadline_str}"
    )


def dispatch_multilingual_ticket_sms(
    db,
    *,
    mobile_number: str | None,
    ticket_id: str,
    session_id: str,
    language: str,
    summary: str,
    department: str,
    expected_resolution_date: str | None = None,
) -> dict:
    """Send or safely record pending SMS notification without ever rolling back a ticket."""
    from app.models import SMSDeliveryRecord

    if not is_valid_mobile_number(mobile_number):
        rec = SMSDeliveryRecord(
            ticket_id=ticket_id,
            session_id=session_id,
            to_number=str(mobile_number or "SIP_NO_MOBILE")[:32],
            status="PENDING_NO_MOBILE",
            error_code="NO_MOBILE_ON_LOCAL_SIP",
        )
        db.add(rec)
        db.commit()
        return {"status": "PENDING_NO_MOBILE", "record_id": rec.id, "sent": False}

    custom_text = build_localized_ticket_sms_body(
        language=language,
        ticket_id=ticket_id,
        summary=summary,
        department=department,
        expected_resolution_date=expected_resolution_date,
    )
    try:
        res = send_ticket_sms(
            to=mobile_number or "",
            custom_text=custom_text,
            ticket_id=ticket_id,
            session_id=session_id,
            ticket_metadata={"issue": summary, "status": "REGISTERED"},
        )
        status_val = str(res.get("status") or ("accepted" if res.get("success") else "failed"))
        rec = SMSDeliveryRecord(
            ticket_id=ticket_id,
            session_id=session_id,
            to_number=(res.get("to") or str(mobile_number))[:32],
            message_sid=res.get("sid"),
            status=status_val,
            error_code=None if res.get("success") else "DISPATCH_FAILED",
        )
        db.add(rec)
        db.commit()
        return {"status": status_val, "record_id": rec.id, "sid": res.get("sid"), "sent": bool(res.get("success"))}
    except Exception as exc:
        rec = SMSDeliveryRecord(
            ticket_id=ticket_id,
            session_id=session_id,
            to_number=str(mobile_number)[:32],
            status="FAILED",
            error_code=type(exc).__name__[:64],
        )
        db.add(rec)
        db.commit()
        return {"status": "FAILED", "record_id": rec.id, "error": str(exc), "sent": False}
