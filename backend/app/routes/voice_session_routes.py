"""FastAPI routes for session-based multilingual voice grievance redressal."""

from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.middleware.db_middleware import get_request_db
from app.models import ConversationMessage, Department, Grievance, VoiceSession
from app.security import AuthenticatedPrincipal, Role, require_roles
from app.services import voice_session_service as svc

router = APIRouter(tags=["voice_sessions"])


class CreateSessionRequest(BaseModel):
    language: str = Field(default="en", max_length=32)
    channel: str = Field(default="voice", max_length=32)
    resume_ticket_number: Optional[str] = Field(default=None, max_length=64)


class ProcessTurnRequest(BaseModel):
    transcript: str = Field(..., min_length=1)
    detected_language: Optional[str] = None
    transcription_provider: str = "groq_whisper"
    speaker_id: str = "SPEAKER_1"
    use_llm_phrasing: bool = True


class EndSessionRequest(BaseModel):
    interrupted: bool = False


def _enforce_session_access(sess: VoiceSession, principal: AuthenticatedPrincipal) -> None:
    if principal.role == Role.CITIZEN.value and sess.citizen_id != principal.username:
        raise HTTPException(status_code=403, detail="Not authorized to access another citizen's session")


def _enforce_grievance_access(grievance: Grievance, principal: AuthenticatedPrincipal) -> None:
    if principal.role == Role.CITIZEN.value and grievance.citizen_id != principal.username:
        raise HTTPException(status_code=403, detail="Not authorized to access another citizen's grievance")


@router.post("/api/v1/voice/sessions", status_code=201)
def create_voice_session(
    payload: CreateSessionRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.CITIZEN)),
) -> dict:
    db: Session = get_request_db(request)
    sess = svc.create_session(
        db,
        citizen_id=principal.username,
        language=payload.language,
        channel=payload.channel,
        resume_ticket_number=payload.resume_ticket_number,
    )
    return {
        "session_id": sess.id,
        "status": sess.status,
        "language": sess.language,
        "channel": sess.channel,
        "citizen_id": sess.citizen_id,
        "previous_grievance_id": sess.previous_grievance_id,
        "grievance": json.loads(sess.grievance_state_json or "{}"),
        "created_at": sess.created_at.isoformat() if sess.created_at else None,
    }


@router.post("/api/v1/voice/sessions/{session_id}/start")
def start_voice_session(
    session_id: str,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.CITIZEN)),
) -> dict:
    db: Session = get_request_db(request)
    sess = db.query(VoiceSession).filter(VoiceSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Voice session not found")
    _enforce_session_access(sess, principal)

    sess = svc.start_session(db, session_id)
    return {
        "session_id": sess.id,
        "status": sess.status,
        "language": sess.language,
        "started_at": sess.started_at.isoformat() if sess.started_at else None,
    }


@router.post("/api/v1/voice/sessions/{session_id}/turn")
def submit_voice_turn(
    session_id: str,
    payload: ProcessTurnRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.CITIZEN)),
) -> dict:
    db: Session = get_request_db(request)
    sess = db.query(VoiceSession).filter(VoiceSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Voice session not found")
    _enforce_session_access(sess, principal)

    return svc.process_turn(
        db,
        session_id=session_id,
        transcript=payload.transcript,
        detected_language=payload.detected_language,
        transcription_provider=payload.transcription_provider,
        speaker_id=payload.speaker_id,
        use_llm_phrasing=payload.use_llm_phrasing,
    )


@router.post("/api/v1/voice/sessions/{session_id}/end")
def end_voice_session(
    session_id: str,
    payload: EndSessionRequest = EndSessionRequest(),
    request: Request = None,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.CITIZEN)),
) -> dict:
    db: Session = get_request_db(request)
    sess = db.query(VoiceSession).filter(VoiceSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Voice session not found")
    _enforce_session_access(sess, principal)

    sess = svc.end_session(db, session_id, interrupted=payload.interrupted)
    return {
        "session_id": sess.id,
        "status": sess.status,
        "ended_at": sess.ended_at.isoformat() if sess.ended_at else None,
        "summary": sess.summary,
    }


@router.get("/api/v1/voice/sessions/{session_id}")
def get_voice_session(
    session_id: str,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST, Role.CITIZEN)
    ),
) -> dict:
    db: Session = get_request_db(request)
    sess = db.query(VoiceSession).filter(VoiceSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Voice session not found")
    _enforce_session_access(sess, principal)

    return {
        "session_id": sess.id,
        "citizen_id": sess.citizen_id,
        "status": sess.status,
        "language": sess.language,
        "channel": sess.channel,
        "summary": sess.summary,
        "grievance": json.loads(sess.grievance_state_json or "{}"),
        "session_context": json.loads(sess.session_context_json or "{}"),
        "started_at": sess.started_at.isoformat() if sess.started_at else None,
        "ended_at": sess.ended_at.isoformat() if sess.ended_at else None,
    }


@router.get("/api/v1/voice/sessions/{session_id}/history")
def get_voice_session_history(
    session_id: str,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST, Role.CITIZEN)
    ),
) -> dict:
    db: Session = get_request_db(request)
    sess = db.query(VoiceSession).filter(VoiceSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Voice session not found")
    _enforce_session_access(sess, principal)

    msgs = (
        db.query(ConversationMessage)
        .filter(ConversationMessage.session_id == session_id)
        .order_by(ConversationMessage.turn_number.asc())
        .all()
    )
    return {
        "session_id": sess.id,
        "status": sess.status,
        "total_turns": len(msgs),
        "messages": [
            {
                "id": m.id,
                "turn_number": m.turn_number,
                "speaker": m.speaker,
                "speaker_id": m.speaker_id,
                "original_transcript": m.original_transcript,
                "normalized_transcript": m.normalized_transcript,
                "response_text": m.response_text,
                "detected_language": m.detected_language,
                "transcription_provider": m.transcription_provider,
                "processing_status": m.processing_status,
                "timestamp": m.timestamp.isoformat() if m.timestamp else None,
            }
            for m in msgs
        ],
    }


@router.get("/api/v1/voice/sessions/{session_id}/summary")
def get_voice_session_summary(
    session_id: str,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST, Role.CITIZEN)
    ),
) -> dict:
    db: Session = get_request_db(request)
    sess = db.query(VoiceSession).filter(VoiceSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Voice session not found")
    _enforce_session_access(sess, principal)

    grievance = db.query(Grievance).filter(Grievance.session_id == session_id).first()
    return {
        "session_id": sess.id,
        "status": sess.status,
        "language": sess.language,
        "summary": sess.summary,
        "grievance": json.loads(sess.grievance_state_json or "{}"),
        "ticket_number": grievance.ticket_number if grievance else None,
        "department_id": grievance.department_id if grievance else None,
        "routing_status": grievance.routing_status if grievance else None,
    }


@router.get("/api/v1/grievances/{ticket_number}")
def get_grievance_by_ticket(
    ticket_number: str,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST, Role.CITIZEN)
    ),
) -> dict:
    db: Session = get_request_db(request)
    g = db.query(Grievance).filter(Grievance.ticket_number == ticket_number).first()
    if not g:
        raise HTTPException(status_code=404, detail="Grievance ticket not found")
    _enforce_grievance_access(g, principal)

    dept = db.query(Department).filter(Department.department_code == g.department_id).first()
    return {
        "id": g.id,
        "ticket_number": g.ticket_number,
        "citizen_id": g.citizen_id,
        "session_id": g.session_id,
        "category": g.category,
        "description": g.description,
        "location": g.location,
        "ward": g.ward,
        "duration": g.duration,
        "urgency": g.urgency,
        "department_id": g.department_id,
        "department_name": dept.department_name if dept else g.department_id,
        "routing_status": g.routing_status,
        "routing_confidence": g.routing_confidence,
        "routing_reason": g.routing_reason,
        "submission_status": g.submission_status,
        "created_at": g.created_at.isoformat() if g.created_at else None,
    }


@router.get("/api/v1/grievances/{ticket_number}/status")
def get_grievance_status_by_ticket(
    ticket_number: str,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST, Role.CITIZEN)
    ),
) -> dict:
    db: Session = get_request_db(request)
    g = db.query(Grievance).filter(Grievance.ticket_number == ticket_number).first()
    if not g:
        raise HTTPException(status_code=404, detail="Grievance ticket not found")
    _enforce_grievance_access(g, principal)

    return {
        "ticket_number": g.ticket_number,
        "submission_status": g.submission_status,
        "routing_status": g.routing_status,
        "department_id": g.department_id,
        "urgency": g.urgency,
        "updated_at": g.updated_at.isoformat() if g.updated_at else None,
    }
