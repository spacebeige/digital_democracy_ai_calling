import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from app.config import (
    QR_IMAGE_DIR,
    SMS_DRY_RUN,
    TWILIO_ACCOUNT_SID,
    TWILIO_AUTH_TOKEN,
    TWILIO_FROM_NUMBER,
    TWILIO_PUBLIC_BASE_URL,
    USE_S3_FOR_QR,
)
from app.schemas import SendTicketSMSRequest, SendTicketSMSResponse
from app.services.qr_service import generate_ticket_qr_media
from app.services.sms_service import send_ticket_sms, validate_twilio_signature

logger = logging.getLogger(__name__)


router = APIRouter(tags=["sms"])


def _build_public_media_url(image_path: Path) -> str:
    base_url = (TWILIO_PUBLIC_BASE_URL or "").strip().rstrip("/")
    if not base_url:
        raise RuntimeError("TWILIO_PUBLIC_BASE_URL is required for MMS media_url")

    relative_name = image_path.name
    return f"{base_url}/public/qr/{relative_name}"


@router.post("/send-ticket", response_model=SendTicketSMSResponse)
def send_ticket(payload: SendTicketSMSRequest) -> SendTicketSMSResponse:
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
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"SMS dispatch failed: {exc}")


@router.get("/health")
def sms_health() -> dict:
    configured = bool(TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER)
    return {
        "status": "ok",
        "twilio_configured": configured,
        "dry_run": SMS_DRY_RUN,
        "s3_qr_enabled": USE_S3_FOR_QR,
        "public_base_url_configured": bool((TWILIO_PUBLIC_BASE_URL or "").strip()),
    }


async def _verify_twilio_webhook(request: Request) -> dict[str, str]:
    form = await request.form()
    params = {k: str(v) for k, v in form.items()}
    if TWILIO_AUTH_TOKEN:
        signature = request.headers.get("X-Twilio-Signature", "")
        if not validate_twilio_signature(str(request.url), params, signature):
            raise HTTPException(status_code=403, detail="Invalid Twilio signature")
    return params


@router.post("/webhook/status")
async def sms_status_webhook(request: Request) -> dict:
    params = await _verify_twilio_webhook(request)
    message_sid = params.get("MessageSid") or params.get("SmsSid")
    message_status = params.get("MessageStatus") or params.get("SmsStatus")
    error_code = params.get("ErrorCode")
    logger.info("SMS status webhook: sid=%s status=%s error=%s", message_sid, message_status, error_code)
    return {
        "received": True,
        "message_sid": message_sid,
        "status": message_status,
        "error_code": error_code,
    }


@router.post("/webhook/inbound")
async def sms_inbound_webhook(request: Request) -> dict:
    params = await _verify_twilio_webhook(request)
    from_number = params.get("From")
    body = (params.get("Body") or "").strip()
    message_sid = params.get("MessageSid") or params.get("SmsSid")
    logger.info("Inbound SMS webhook: sid=%s from=%s len=%d", message_sid, from_number, len(body))
    return {
        "received": True,
        "message_sid": message_sid,
        "from": from_number,
        "body": body,
    }
