"""Operations dashboard aggregation, call history, and audit log routes."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_integration_status
from app.middleware.db_middleware import get_request_db
from app.models import AuditLog, Complaint, ConsentRecord, SMSDeliveryRecord, WebhookEvent
from app.security import AuthenticatedPrincipal, Role, require_roles

router = APIRouter(prefix="/api/v1/ops", tags=["operations"])


@router.get("/overview")
def get_ops_overview(
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST)),
) -> dict:
    db: Session = get_request_db(request)

    total_grievances = db.query(func.count(Complaint.id)).scalar() or 0
    open_grievances = (
        db.query(func.count(Complaint.id))
        .filter(Complaint.status.in_(["pending", "in_progress", "processed"]))
        .scalar()
        or 0
    )
    resolved_grievances = (
        db.query(func.count(Complaint.id)).filter(Complaint.status == "resolved").scalar() or 0
    )
    emergency_escalations = (
        db.query(func.count(Complaint.id)).filter(Complaint.urgency == "CRITICAL").scalar() or 0
    )

    total_calls = (
        db.query(func.count(Complaint.id))
        .filter((Complaint.session_id.isnot(None)) | (Complaint.phone_number.isnot(None)))
        .scalar()
        or 0
    )
    successful_calls = (
        db.query(func.count(Complaint.id))
        .filter(
            ((Complaint.session_id.isnot(None)) | (Complaint.phone_number.isnot(None)))
            & (Complaint.status != "terminated")
        )
        .scalar()
        or 0
    )

    total_sms = db.query(func.count(SMSDeliveryRecord.id)).scalar() or 0
    sms_status_rows = (
        db.query(SMSDeliveryRecord.status, func.count(SMSDeliveryRecord.id))
        .group_by(SMSDeliveryRecord.status)
        .all()
    )
    sms_by_status = {status or "unknown": count for status, count in sms_status_rows}

    opted_out_contacts = (
        db.query(func.count(ConsentRecord.id)).filter(ConsentRecord.opted_out.is_(True)).scalar() or 0
    )
    webhook_events_count = db.query(func.count(WebhookEvent.id)).scalar() or 0

    dept_rows = (
        db.query(Complaint.department, func.count(Complaint.id))
        .group_by(Complaint.department)
        .all()
    )
    lang_rows = (
        db.query(Complaint.language, func.count(Complaint.id))
        .group_by(Complaint.language)
        .all()
    )

    recent_complaints = (
        db.query(Complaint).order_by(Complaint.created_at.desc()).limit(5).all()
    )
    recent_sms = (
        db.query(SMSDeliveryRecord).order_by(SMSDeliveryRecord.created_at.desc()).limit(5).all()
    )

    return {
        "grievances": {
            "total": total_grievances,
            "open": open_grievances,
            "resolved": resolved_grievances,
            "emergency_escalations": emergency_escalations,
        },
        "calls": {
            "total": total_calls,
            "successful": successful_calls,
        },
        "sms": {
            "total": total_sms,
            "by_status": sms_by_status,
            "opted_out_contacts": opted_out_contacts,
            "webhook_events": webhook_events_count,
        },
        "breakdowns": {
            "by_department": {d or "general": c for d, c in dept_rows},
            "by_language": {lang or "unknown": c for lang, c in lang_rows},
        },
        "recent_activity": {
            "complaints": [
                {
                    "id": c.id,
                    "session_id": c.session_id,
                    "department": c.department,
                    "urgency": c.urgency,
                    "status": c.status,
                    "created_at": c.created_at.isoformat() if c.created_at else None,
                }
                for c in recent_complaints
            ],
            "sms": [
                {
                    "id": s.id,
                    "ticket_id": s.ticket_id,
                    "status": s.status,
                    "to_number": s.to_number,
                    "created_at": s.created_at.isoformat() if s.created_at else None,
                }
                for s in recent_sms
            ],
        },
        "integrations": get_integration_status(),
    }


@router.get("/calls")
def list_call_records(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    language: Optional[str] = None,
    urgency: Optional[str] = None,
    department: Optional[str] = None,
    request: Request = None,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST)),
) -> dict:
    db: Session = get_request_db(request)
    query = db.query(Complaint)
    if language:
        query = query.filter(Complaint.language == language)
    if urgency:
        query = query.filter(Complaint.urgency == urgency)
    if department:
        query = query.filter(Complaint.department == department)

    total = query.count()
    rows = query.order_by(Complaint.created_at.desc()).offset(skip).limit(limit).all()
    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": [
            {
                "id": c.id,
                "session_id": c.session_id,
                "phone_number": c.phone_number,
                "issue": c.issue,
                "summary": c.summary,
                "department": c.department,
                "category": c.category,
                "language": c.language,
                "urgency": c.urgency,
                "urgency_score": c.urgency_score,
                "emotion": c.emotion,
                "status": c.status,
                "vulgarity_detected": c.vulgarity_detected,
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for c in rows
        ],
    }


@router.get("/audit-logs")
def list_audit_logs(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    action: Optional[str] = None,
    actor: Optional[str] = None,
    request: Request = None,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN)),
) -> dict:
    db: Session = get_request_db(request)
    query = db.query(AuditLog)
    if action:
        query = query.filter(AuditLog.action.ilike(f"%{action.strip()}%"))
    if actor:
        query = query.filter(AuditLog.actor.ilike(f"%{actor.strip()}%"))

    total = query.count()
    rows = query.order_by(AuditLog.created_at.desc()).offset(skip).limit(limit).all()
    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": [
            {
                "id": a.id,
                "request_id": a.request_id,
                "actor": a.actor,
                "role": a.role,
                "action": a.action,
                "resource": a.resource,
                "status_code": a.status_code,
                "details": a.details,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in rows
        ],
    }
