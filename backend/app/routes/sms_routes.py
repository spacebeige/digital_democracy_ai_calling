import json
import logging
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import (
    IS_PRODUCTION,
    QR_IMAGE_DIR,
    SMS_DRY_RUN,
    TRUST_PROXY_HEADERS,
    TWILIO_ACCOUNT_SID,
    TWILIO_AUTH_TOKEN,
    TWILIO_FROM_NUMBER,
    TWILIO_PUBLIC_BASE_URL,
    TWILIO_WEBHOOK_STRICT,
    USE_S3_FOR_QR,
)
from app.middleware.db_middleware import get_request_db
from app.models import ConsentRecord, SMSDeliveryRecord, WebhookEvent
from app.schemas import SendTicketSMSRequest, SendTicketSMSResponse
from app.security import (
    AuthenticatedPrincipal,
    Role,
    record_audit_event,
    redact_sensitive,
    require_roles,
)
from app.services.idempotency_service import get_idempotent_response, save_idempotent_response
from app.services.qr_service import generate_ticket_qr_media
from app.services.sms_service import (
    classify_inbound_keyword,
    normalize_sms_number,
    send_ticket_sms,
    validate_twilio_signature,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["sms"])


def _build_public_media_url(image_path: Path) -> str:
    base_url = (TWILIO_PUBLIC_BASE_URL or "").strip().rstrip("/")
    if not base_url:
        raise RuntimeError("TWILIO_PUBLIC_BASE_URL is required for MMS media_url")
    if IS_PRODUCTION and not base_url.startswith("https://"):
        raise RuntimeError("TWILIO_PUBLIC_BASE_URL must use HTTPS in production")

    relative_name = image_path.name
    return f"{base_url}/public/qr/{relative_name}"


@router.post("/send-ticket", response_model=SendTicketSMSResponse)
def send_ticket(
    payload: SendTicketSMSRequest,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR)),
) -> SendTicketSMSResponse:
    db: Session = get_request_db(request)
    payload_dict = payload.model_dump()

    try:
        normalized_to = normalize_sms_number(payload.to)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    # 1. Consent / Opt-out enforcement
    consent = db.query(ConsentRecord).filter(ConsentRecord.phone_number == normalized_to).first()
    if consent and consent.opted_out:
        record_audit_event(
            db,
            request_id=getattr(request.state, "request_id", None),
            actor=principal.username,
            role=principal.role,
            action="SMS_BLOCKED_OPT_OUT",
            resource=f"/sms/send-ticket/{payload.ticket_id}",
            status_code=403,
            details=f"recipient={redact_sensitive(normalized_to)}",
        )
        raise HTTPException(status_code=403, detail="Recipient has opted out of SMS notifications")

    # 2. Idempotency check
    cached = get_idempotent_response(
        db,
        idempotency_key=idempotency_key,
        scope="sms_send_ticket",
        payload=payload_dict,
    )
    if cached is not None:
        return cached

    try:
        ticket_metadata = {
            "id": payload.id,
            "issue": payload.issue,
            "location": payload.location,
            "priority": payload.priority,
            "status": payload.status,
            "created_at": payload.created_at,
            "updated_at": payload.updated_at,
        }

        media_url = None
        if payload.include_qr_image:
            if not payload.qr_link or not payload.qr_link.strip():
                raise ValueError("qr_link is required when include_qr_image is true")
            image_path, s3_media_url = generate_ticket_qr_media(
                payload.ticket_id,
                payload.session_id,
                qr_link=payload.qr_link,
                ticket_metadata=ticket_metadata,
            )
            if QR_IMAGE_DIR not in image_path.parents and image_path.parent != QR_IMAGE_DIR:
                raise RuntimeError("Generated QR path is invalid")
            media_url = s3_media_url or _build_public_media_url(image_path)

        result = send_ticket_sms(
            to=payload.to,
            custom_text=payload.custom_text,
            ticket_id=payload.ticket_id,
            session_id=payload.session_id,
            qr_link=payload.qr_link,
            ticket_metadata=ticket_metadata,
            media_url=media_url,
            dry_run=payload.dry_run,
        )

        # Persist delivery record & idempotency response
        delivery = SMSDeliveryRecord(
            ticket_id=payload.ticket_id,
            session_id=payload.session_id,
            to_number=normalized_to,
            message_sid=result.get("sid"),
            status=result.get("status") or "queued",
            idempotency_key=f"sms_send_ticket:{idempotency_key.strip()}" if idempotency_key else None,
        )
        db.add(delivery)
        db.commit()

        save_idempotent_response(
            db,
            idempotency_key=idempotency_key,
            scope="sms_send_ticket",
            payload=payload_dict,
            response_data=result,
            status_code=200,
        )
        record_audit_event(
            db,
            request_id=getattr(request.state, "request_id", None),
            actor=principal.username,
            role=principal.role,
            action="SMS_DISPATCHED",
            resource=f"/sms/send-ticket/{payload.ticket_id}",
            status_code=200,
            details=f"status={result.get('status')} sid={result.get('sid')}",
        )
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"SMS dispatch failed: {exc}")


@router.get("/health")
def sms_health(
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST)),
) -> dict:
    configured = bool(TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER)
    return {
        "status": "ok",
        "twilio_configured": configured,
        "dry_run": SMS_DRY_RUN,
        "s3_qr_enabled": USE_S3_FOR_QR,
        "public_base_url_configured": bool((TWILIO_PUBLIC_BASE_URL or "").strip()),
        "webhook_strict": TWILIO_WEBHOOK_STRICT,
    }


def _reconstruct_webhook_url(request: Request) -> str:
    """Reconstruct external webhook URL safely without trusting arbitrary client headers."""
    query = f"?{request.url.query}" if request.url.query else ""
    public_base = (TWILIO_PUBLIC_BASE_URL or "").strip().rstrip("/")
    if TRUST_PROXY_HEADERS:
        proto = (request.headers.get("X-Forwarded-Proto") or request.url.scheme).split(",")[0].strip().lower()
        host = (request.headers.get("X-Forwarded-Host") or request.headers.get("Host") or request.url.netloc).split(",")[0].strip()
    elif public_base:
        if IS_PRODUCTION and not public_base.startswith("https://"):
            raise HTTPException(status_code=403, detail="HTTPS is required for production webhooks")
        return f"{public_base}{request.url.path}{query}"
    else:
        proto = request.url.scheme.lower()
        host = request.url.netloc

    if IS_PRODUCTION and proto != "https":
        raise HTTPException(status_code=403, detail="HTTPS is required for production webhooks")
    return f"{proto}://{host}{request.url.path}{query}"


async def _verify_twilio_webhook(request: Request) -> dict[str, str]:
    form = await request.form()
    params = {k: str(v) for k, v in form.items()}

    if TWILIO_WEBHOOK_STRICT and not TWILIO_AUTH_TOKEN:
        raise HTTPException(status_code=503, detail="Twilio webhook signing secret is not configured")

    if TWILIO_AUTH_TOKEN:
        signature = request.headers.get("X-Twilio-Signature", "")
        webhook_url = _reconstruct_webhook_url(request)
        if not validate_twilio_signature(webhook_url, params, signature, auth_token=TWILIO_AUTH_TOKEN):
            raise HTTPException(status_code=403, detail="Invalid Twilio signature")

    if TWILIO_ACCOUNT_SID and params.get("AccountSid"):
        if params["AccountSid"] != TWILIO_ACCOUNT_SID:
            raise HTTPException(status_code=403, detail="Twilio AccountSid mismatch")

    return params


@router.post("/webhook/status")
async def sms_status_webhook(request: Request) -> dict:
    params = await _verify_twilio_webhook(request)
    db: Session = get_request_db(request)

    message_sid = (params.get("MessageSid") or params.get("SmsSid") or "").strip()
    message_status = (params.get("MessageStatus") or params.get("SmsStatus") or "").strip()
    error_code = params.get("ErrorCode")
    if not message_sid or not message_status:
        raise HTTPException(status_code=400, detail="MessageSid and MessageStatus are required")

    event_sid = f"status:{message_sid}:{message_status}"
    event = WebhookEvent(
        provider="twilio",
        event_sid=event_sid,
        event_type="status",
        status=message_status,
        payload_json=json.dumps({"message_sid": message_sid, "status": message_status, "error_code": error_code}),
    )
    try:
        db.add(event)
        db.commit()
    except IntegrityError:
        db.rollback()
        return {
            "received": True,
            "duplicate": True,
            "message_sid": message_sid,
            "status": message_status,
            "error_code": error_code,
        }

    delivery = db.query(SMSDeliveryRecord).filter(SMSDeliveryRecord.message_sid == message_sid).first()
    if delivery:
        delivery.status = message_status
        delivery.error_code = error_code
        db.commit()

    logger.info("SMS status webhook: sid=%s status=%s error=%s", message_sid, message_status, error_code)
    return {
        "received": True,
        "duplicate": False,
        "message_sid": message_sid,
        "status": message_status,
        "error_code": error_code,
    }


@router.post("/webhook/inbound")
async def sms_inbound_webhook(request: Request) -> dict:
    params = await _verify_twilio_webhook(request)
    db: Session = get_request_db(request)

    from_raw = (params.get("From") or "").strip()
    body = (params.get("Body") or "").strip()
    message_sid = (params.get("MessageSid") or params.get("SmsSid") or "").strip()
    if not message_sid or not from_raw:
        raise HTTPException(status_code=400, detail="MessageSid and From are required")

    event_sid = f"inbound:{message_sid}"
    event = WebhookEvent(
        provider="twilio",
        event_sid=event_sid,
        event_type="inbound",
        status="received",
        payload_json=json.dumps({"message_sid": message_sid, "from": redact_sensitive(from_raw)}),
    )
    try:
        db.add(event)
        db.commit()
    except IntegrityError:
        db.rollback()
        return {
            "received": True,
            "duplicate": True,
            "message_sid": message_sid,
            "from": from_raw,
            "body": body,
        }

    classification = classify_inbound_keyword(body)
    try:
        normalized_from = normalize_sms_number(from_raw)
    except ValueError:
        normalized_from = from_raw

    if classification in {"OPT_OUT", "OPT_IN"}:
        consent = db.query(ConsentRecord).filter(ConsentRecord.phone_number == normalized_from).first()
        if not consent:
            consent = ConsentRecord(phone_number=normalized_from)
            db.add(consent)
        if classification == "OPT_OUT":
            consent.opted_out = True
            consent.opted_in = False
            consent.opt_out_reason = f"inbound:{body[:64]}"
        else:
            consent.opted_out = False
            consent.opted_in = True
            consent.opt_out_reason = None
        db.commit()

    logger.info(
        "Inbound SMS webhook: sid=%s from=%s class=%s len=%d",
        message_sid,
        redact_sensitive(normalized_from),
        classification,
        len(body),
    )
    return {
        "received": True,
        "duplicate": False,
        "message_sid": message_sid,
        "from": from_raw,
        "body": body,
        "compliance_action": classification,
    }


@router.get("/history")
def list_sms_history(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    status: Optional[str] = None,
    ticket_id: Optional[str] = None,
    request: Request = None,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST)),
) -> dict:
    db: Session = get_request_db(request)
    query = db.query(SMSDeliveryRecord)
    if status:
        query = query.filter(SMSDeliveryRecord.status == status)
    if ticket_id:
        query = query.filter(SMSDeliveryRecord.ticket_id.ilike(f"%{ticket_id.strip()}%"))
    total = query.count()
    rows = query.order_by(SMSDeliveryRecord.created_at.desc()).offset(skip).limit(limit).all()
    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": [
            {
                "id": r.id,
                "ticket_id": r.ticket_id,
                "session_id": r.session_id,
                "to_number": r.to_number,
                "message_sid": r.message_sid,
                "status": r.status,
                "error_code": r.error_code,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            }
            for r in rows
        ],
    }


class ConsentUpdateRequest(BaseModel):
    phone_number: str
    opted_in: bool
    opted_out: bool
    reason: Optional[str] = None


@router.get("/contacts")
def list_contacts(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    search: Optional[str] = None,
    opted_out: Optional[bool] = None,
    request: Request = None,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST)),
) -> dict:
    db: Session = get_request_db(request)
    query = db.query(ConsentRecord)
    if search:
        query = query.filter(ConsentRecord.phone_number.ilike(f"%{search.strip()}%"))
    if opted_out is not None:
        query = query.filter(ConsentRecord.opted_out == opted_out)
    total = query.count()
    rows = query.order_by(ConsentRecord.updated_at.desc()).offset(skip).limit(limit).all()
    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": [
            {
                "id": c.id,
                "phone_number": c.phone_number,
                "opted_in": c.opted_in,
                "opted_out": c.opted_out,
                "opt_out_reason": c.opt_out_reason,
                "updated_at": c.updated_at.isoformat() if c.updated_at else None,
            }
            for c in rows
        ],
    }


@router.post("/contacts/consent")
def upsert_contact_consent(
    payload: ConsentUpdateRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR)),
) -> dict:
    db: Session = get_request_db(request)
    try:
        normalized = normalize_sms_number(payload.phone_number)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    record = db.query(ConsentRecord).filter(ConsentRecord.phone_number == normalized).first()
    if not record:
        record = ConsentRecord(phone_number=normalized)
        db.add(record)
    record.opted_in = payload.opted_in
    record.opted_out = payload.opted_out
    record.opt_out_reason = payload.reason
    db.commit()
    db.refresh(record)
    record_audit_event(
        db,
        request_id=getattr(request.state, "request_id", None),
        actor=principal.username,
        role=principal.role,
        action="CONSENT_UPDATED",
        resource=f"/sms/contacts/consent",
        status_code=200,
        details=f"phone={redact_sensitive(normalized)} opted_out={record.opted_out}",
    )
    return {
        "id": record.id,
        "phone_number": record.phone_number,
        "opted_in": record.opted_in,
        "opted_out": record.opted_out,
        "opt_out_reason": record.opt_out_reason,
    }
