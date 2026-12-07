"""Idempotent citizen callback request routes (supports offline IndexedDB sync)."""

from __future__ import annotations

from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.middleware.db_middleware import get_request_db
from app.models import CallbackRequest
from app.security import AuthenticatedPrincipal, Role, record_audit_event, require_roles
from app.workers.callback_worker import process_callback_request

router = APIRouter(prefix="/api/v1/callbacks", tags=["callbacks"])


class CreateCallbackRequest(BaseModel):
    request_uuid: str = Field(default_factory=lambda: str(uuid4()), max_length=64)
    idempotency_key: str = Field(default_factory=lambda: str(uuid4()), max_length=128)
    destination: str = Field(..., min_length=3, max_length=64)
    destination_type: str = Field(default="mobile_number", pattern="^(sip_extension|mobile_number)$")
    preferred_language: str = Field(default="en", max_length=16)
    reason: Optional[str] = Field(default=None, max_length=500)
    preferred_time: Optional[str] = Field(default=None, max_length=64)
    consent_given: bool = Field(...)


@router.post("", status_code=201)
def create_callback_request(
    payload: CreateCallbackRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.CITIZEN)),
) -> dict:
    if not payload.consent_given:
        raise HTTPException(status_code=400, detail="Explicit callback consent is required")

    db: Session = get_request_db(request)
    existing = (
        db.query(CallbackRequest)
        .filter(
            (CallbackRequest.idempotency_key == payload.idempotency_key)
            | (CallbackRequest.request_uuid == payload.request_uuid)
        )
        .first()
    )
    if existing:
        return {
            "request_uuid": existing.request_uuid,
            "idempotency_key": existing.idempotency_key,
            "status": existing.status,
            "session_id": existing.session_id,
            "deduplicated": True,
        }

    row = CallbackRequest(
        request_uuid=payload.request_uuid,
        idempotency_key=payload.idempotency_key,
        citizen_id=principal.username,
        destination=payload.destination.strip(),
        destination_type=payload.destination_type,
        preferred_language=payload.preferred_language,
        reason=payload.reason,
        preferred_time=payload.preferred_time,
        consent_given=True,
        status="PENDING",
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    record_audit_event(
        db,
        request_id=getattr(request.state, "request_id", None),
        actor=principal.username,
        role=principal.role,
        action="CALLBACK_REQUEST_CREATED",
        resource=f"/api/v1/callbacks/{row.request_uuid}",
        status_code=201,
    )
    return {
        "request_uuid": row.request_uuid,
        "idempotency_key": row.idempotency_key,
        "status": row.status,
        "session_id": row.session_id,
        "deduplicated": False,
    }


@router.get("")
def list_callback_requests(
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.DEPARTMENT_OFFICER, Role.CITIZEN)),
) -> dict:
    db: Session = get_request_db(request)
    q = db.query(CallbackRequest)
    if principal.role == Role.CITIZEN.value:
        q = q.filter(CallbackRequest.citizen_id == principal.username)
    rows = q.order_by(CallbackRequest.created_at.desc()).limit(100).all()
    return {
        "total": len(rows),
        "items": [
            {
                "request_uuid": r.request_uuid,
                "destination": r.destination,
                "destination_type": r.destination_type,
                "preferred_language": r.preferred_language,
                "reason": r.reason,
                "preferred_time": r.preferred_time,
                "consent_given": r.consent_given,
                "status": r.status,
                "attempts": r.attempts,
                "session_id": r.session_id,
                "last_error": r.last_error,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.post("/{request_uuid}/process")
async def trigger_callback_processing(
    request_uuid: str,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR)),
) -> dict:
    db: Session = get_request_db(request)
    row = db.query(CallbackRequest).filter(CallbackRequest.request_uuid == request_uuid).first()
    if not row:
        raise HTTPException(status_code=404, detail="Callback request not found")
    return await process_callback_request(db, row)
