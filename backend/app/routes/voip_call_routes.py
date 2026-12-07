"""Authenticated local Asterisk ARI VoIP call orchestration & telemetry routes."""

from __future__ import annotations

from datetime import datetime
import json
import os
import threading
from typing import Any, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
import httpx
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.middleware.db_middleware import get_request_db
from app.models import VoiceSession
from app.security import AuthenticatedPrincipal, Role, record_audit_event, require_roles
from app.services import voice_session_service

router = APIRouter(prefix="/api/v1/calls", tags=["voip_calls"])

_ALLOWED_LOCAL_EXTENSIONS = {"1001", "1002", "1003"}
_TERMINAL_STATES = {"COMPLETED", "BUSY", "NO_ANSWER", "FAILED", "CANCELLED"}

_calls_lock = threading.Lock()
_calls_store: dict[str, dict[str, Any]] = {}


def _ari_config() -> tuple[str, tuple[str, str], str]:
    host = os.getenv("ASTERISK_HOST", "127.0.0.1")
    port = os.getenv("ASTERISK_ARI_PORT", "8088")
    user = os.getenv("ASTERISK_ARI_USERNAME", "awaaz_ari")
    password = os.getenv("ASTERISK_ARI_PASSWORD", "0aebcb6c6511d36e0e44ab3a")
    stasis_app = os.getenv("ASTERISK_STASIS_APP", "awaaz")
    return f"http://{host}:{port}/ari", (user, password), stasis_app


def _ari_request(method: str, path: str, json_body: Optional[dict] = None) -> tuple[int, Any]:
    base_url, auth, _ = _ari_config()
    with httpx.Client(timeout=5.0, trust_env=False) as client:
        resp = client.request(method, f"{base_url}/{path.lstrip('/')}", auth=auth, json=json_body)
        if resp.status_code == 204 or not resp.content:
            return resp.status_code, {}
        try:
            return resp.status_code, resp.json()
        except Exception:
            return resp.status_code, {"raw": resp.text}


class OriginateCallRequest(BaseModel):
    destination_extension: str = Field(..., min_length=3, max_length=16)
    conversation_mode: str = Field(default="multilingual_assistant", max_length=64)
    session_metadata: dict[str, Any] = Field(default_factory=dict)
    initial_context: Optional[str] = Field(default=None, max_length=500)
    idempotency_key: Optional[str] = Field(default=None, max_length=128)


def _refresh_call_from_ari_and_db(call_rec: dict[str, Any], db: Session) -> dict[str, Any]:
    """Sync live channel state from Asterisk ARI and workflow/ticket from VoiceSession."""
    ch_id = call_rec.get("channel_id")
    if ch_id and call_rec["state"] not in _TERMINAL_STATES:
        try:
            status_code, data = _ari_request("GET", f"channels/{ch_id}")
            if status_code == 200 and isinstance(data, dict):
                ari_state = (data.get("state") or "").lower()
                if ari_state in {"ring", "ringing", "down"}:
                    call_rec["state"] = "RINGING"
                elif ari_state == "up":
                    call_rec["state"] = "ACTIVE" if call_rec.get("answered_at") else "ANSWERED"
                    if not call_rec.get("answered_at"):
                        call_rec["answered_at"] = datetime.utcnow().isoformat()
            elif status_code == 404:
                if call_rec["state"] in {"INITIATING", "RINGING"}:
                    call_rec["state"] = "NO_ANSWER"
                elif call_rec["state"] in {"ANSWERED", "ACTIVE"}:
                    call_rec["state"] = "COMPLETED"
                call_rec["ended_at"] = call_rec["ended_at"] or datetime.utcnow().isoformat()
        except Exception:
            pass

    sess = db.query(VoiceSession).filter(VoiceSession.id == call_rec["session_id"]).first()
    if sess:
        call_rec["language"] = sess.language
        ctx = json.loads(sess.session_context_json or "{}")
        grievance = json.loads(sess.grievance_state_json or "{}")
        call_rec["workflow"] = ctx.get("active_workflow") or "general"
        call_rec["intent"] = ctx.get("active_intent")
        call_rec["department"] = grievance.get("department")
        call_rec["ticket_number"] = grievance.get("ticket_number")
        if grievance.get("ticket_number"):
            from app.models import SMSDeliveryRecord
            sms_rec = db.query(SMSDeliveryRecord).filter(SMSDeliveryRecord.ticket_id == grievance["ticket_number"]).order_by(SMSDeliveryRecord.id.desc()).first()
            call_rec["sms_status"] = sms_rec.status if sms_rec else "PENDING_NO_MOBILE"
        if sess.status == "COMPLETED" and call_rec["state"] not in _TERMINAL_STATES:
            call_rec["state"] = "COMPLETED"
            call_rec["ended_at"] = sess.ended_at.isoformat() if sess.ended_at else datetime.utcnow().isoformat()

    started = datetime.fromisoformat(call_rec["started_at"])
    ended = datetime.fromisoformat(call_rec["ended_at"]) if call_rec.get("ended_at") else datetime.utcnow()
    call_rec["duration_seconds"] = max(0, int((ended - started).total_seconds()))
    return call_rec


@router.get("/status")
def get_voip_status(
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST)),
) -> dict[str, Any]:
    """Return live Asterisk ARI status, registered PJSIP extensions, and active channel count."""
    asterisk_reachable = False
    ari_connected = False
    asterisk_version = None
    extensions: list[dict[str, Any]] = []
    ari_channels: list[dict[str, Any]] = []

    try:
        code, info = _ari_request("GET", "asterisk/info")
        if code == 200 and isinstance(info, dict):
            asterisk_reachable = True
            ari_connected = True
            asterisk_version = (info.get("system") or {}).get("version")

        ep_code, ep_data = _ari_request("GET", "endpoints/PJSIP")
        if ep_code == 200 and isinstance(ep_data, list):
            for ep in ep_data:
                res = str(ep.get("resource") or "")
                if res in _ALLOWED_LOCAL_EXTENSIONS:
                    extensions.append(
                        {
                            "extension": res,
                            "technology": ep.get("technology", "PJSIP"),
                            "state": ep.get("state", "offline"),
                            "channel_ids": ep.get("channel_ids", []),
                        }
                    )

        ch_code, ch_data = _ari_request("GET", "channels")
        if ch_code == 200 and isinstance(ch_data, list):
            ari_channels = [
                {
                    "id": c.get("id"),
                    "name": c.get("name"),
                    "state": c.get("state"),
                    "caller": (c.get("caller") or {}).get("number"),
                }
                for c in ch_data
            ]
    except Exception as exc:
        return {
            "asterisk_reachable": False,
            "ari_connected": False,
            "error": f"{type(exc).__name__}: {str(exc)[:180]}",
            "registered_extensions": [],
            "active_ari_channels": [],
        }

    extensions.sort(key=lambda item: item["extension"])
    return {
        "asterisk_reachable": asterisk_reachable,
        "ari_connected": ari_connected,
        "asterisk_version": asterisk_version,
        "registered_extensions": extensions,
        "active_ari_channels": ari_channels,
    }


@router.post("/originate", status_code=201)
def originate_outbound_call(
    payload: OriginateCallRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR)),
) -> dict[str, Any]:
    """Originate an outbound local PJSIP call to a registered Zoiper extension via Asterisk ARI."""
    ext = payload.destination_extension.strip()
    if ext not in _ALLOWED_LOCAL_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid destination_extension '{ext}'. Only local extensions {sorted(_ALLOWED_LOCAL_EXTENSIONS)} are permitted.",
        )

    if payload.idempotency_key:
        with _calls_lock:
            for existing in _calls_store.values():
                if existing.get("idempotency_key") == payload.idempotency_key:
                    return dict(existing)

    # Validate endpoint reachability when ARI reports endpoint state
    try:
        ep_code, ep_data = _ari_request("GET", f"endpoints/PJSIP/{ext}")
        if ep_code == 200 and isinstance(ep_data, dict):
            ep_state = str(ep_data.get("state") or "").lower()
            if ep_state != "online":
                raise HTTPException(
                    status_code=409,
                    detail=f"PJSIP/{ext} is currently '{ep_state}'. Register the SIP client before originating.",
                )
    except HTTPException:
        raise
    except Exception:
        pass

    db: Session = get_request_db(request)
    call_id = f"call-{uuid4().hex[:12]}"
    call_uuid = str(uuid4())
    channel_id = f"awaaz-out-{uuid4().hex[:10]}"

    # Create independent VoiceSession for this outbound call
    lang = str((payload.session_metadata or {}).get("language") or "en")
    sess = voice_session_service.create_session(
        db,
        citizen_id=ext,
        language=lang,
        channel="asterisk_outbound",
    )
    voice_session_service.start_session(db, sess.id)
    if payload.initial_context:
        ctx = json.loads(sess.session_context_json or "{}")
        ctx["initial_context"] = payload.initial_context
        ctx["conversation_mode"] = payload.conversation_mode
        sess.session_context_json = json.dumps(ctx)
        db.commit()

    _, _, stasis_app = _ari_config()
    ari_payload = {
        "endpoint": f"PJSIP/{ext}",
        "app": stasis_app,
        "appArgs": "outbound",
        "callerId": "AWAAZ <3000>",
        "channelId": channel_id,
        "timeout": 30,
        "variables": {
            "AWAAZ_CALL_ID": call_id,
            "AWAAZ_CALL_UUID": call_uuid,
            "AWAAZ_SESSION_ID": sess.id,
            "AWAAZ_DB_SESSION_ID": sess.id,
        },
    }

    now_iso = datetime.utcnow().isoformat()
    record = {
        "call_id": call_id,
        "call_uuid": call_uuid,
        "channel_id": channel_id,
        "session_id": sess.id,
        "caller_extension": "3000",
        "destination_extension": ext,
        "direction": "outbound",
        "idempotency_key": payload.idempotency_key,
        "conversation_mode": payload.conversation_mode,
        "state": "INITIATING",
        "started_at": now_iso,
        "answered_at": None,
        "ended_at": None,
        "duration_seconds": 0,
        "language": sess.language,
        "workflow": "general",
        "department": None,
        "ticket_number": None,
        "initiated_by": principal.username,
    }

    try:
        code, ari_resp = _ari_request("POST", "channels", json_body=ari_payload)
        if code >= 400:
            detail = ari_resp.get("message") or ari_resp.get("error") or f"ARI error {code}"
            record["state"] = "BUSY" if "busy" in str(detail).lower() else "FAILED"
            record["ended_at"] = datetime.utcnow().isoformat()
            voice_session_service.end_session(db, sess.id, interrupted=True)
            with _calls_lock:
                _calls_store[call_id] = record
            raise HTTPException(status_code=502, detail=f"Asterisk originate failed: {detail}")
        record["state"] = "RINGING"
    except HTTPException:
        raise
    except Exception as exc:
        record["state"] = "FAILED"
        record["ended_at"] = datetime.utcnow().isoformat()
        voice_session_service.end_session(db, sess.id, interrupted=True)
        with _calls_lock:
            _calls_store[call_id] = record
        raise HTTPException(status_code=503, detail=f"Asterisk ARI unreachable: {exc}") from exc

    with _calls_lock:
        _calls_store[call_id] = record

    record_audit_event(
        db,
        request_id=getattr(request.state, "request_id", None),
        actor=principal.username,
        role=principal.role,
        action="VOIP_OUTBOUND_ORIGINATE",
        resource=f"/api/v1/calls/{call_id}",
        status_code=201,
        details=f"destination=PJSIP/{ext} session_id={sess.id}",
    )
    return record


@router.get("/active")
def list_active_calls(
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST)),
) -> dict[str, Any]:
    """List tracked VoIP calls enriched with live ARI channel state and VoiceSession data."""
    db: Session = get_request_db(request)
    with _calls_lock:
        items = [dict(v) for v in _calls_store.values()]

    refreshed = [_refresh_call_from_ari_and_db(item, db) for item in items]
    refreshed.sort(key=lambda c: c["started_at"], reverse=True)
    return {"total": len(refreshed), "items": refreshed}


@router.get("/{call_id}")
def get_call_detail(
    call_id: str,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST)),
) -> dict[str, Any]:
    """Get live state and session metadata for a specific VoIP call."""
    db: Session = get_request_db(request)
    with _calls_lock:
        rec = _calls_store.get(call_id)
        if not rec:
            raise HTTPException(status_code=404, detail="Call not found")
        copy_rec = dict(rec)
    return _refresh_call_from_ari_and_db(copy_rec, db)


@router.post("/{call_id}/hangup")
def hangup_call(
    call_id: str,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR)),
) -> dict[str, Any]:
    """Terminate an active or ringing VoIP call via Asterisk ARI."""
    db: Session = get_request_db(request)
    with _calls_lock:
        rec = _calls_store.get(call_id)
        if not rec:
            raise HTTPException(status_code=404, detail="Call not found")

    ch_id = rec["channel_id"]
    was_pre_answer = rec["state"] in {"INITIATING", "RINGING"}
    try:
        _ari_request("DELETE", f"channels/{ch_id}")
    except Exception:
        pass

    rec["state"] = "CANCELLED" if was_pre_answer else "COMPLETED"
    rec["ended_at"] = datetime.utcnow().isoformat()
    try:
        voice_session_service.end_session(db, rec["session_id"], interrupted=was_pre_answer)
    except Exception:
        pass

    record_audit_event(
        db,
        request_id=getattr(request.state, "request_id", None),
        actor=principal.username,
        role=principal.role,
        action="VOIP_CALL_HANGUP",
        resource=f"/api/v1/calls/{call_id}/hangup",
        status_code=200,
        details=f"final_state={rec['state']}",
    )
    return _refresh_call_from_ari_and_db(dict(rec), db)


@router.get("/webrtc-config")
def get_webrtc_config(
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.ADMIN, Role.OPERATOR, Role.DEPARTMENT_OFFICER, Role.ANALYST, Role.CITIZEN)
    ),
) -> dict[str, Any]:
    """Return WebRTC SIP-over-WS/WSS connection config for authenticated browser calling."""
    ws_url = os.getenv("WEBRTC_WS_URL", "ws://127.0.0.1:8088/ws")
    sip_domain = os.getenv("WEBRTC_SIP_DOMAIN", os.getenv("ASTERISK_HOST", "127.0.0.1"))
    ext = os.getenv("WEBRTC_SIP_EXTENSION", "2001")
    secret = os.getenv("WEBRTC_SIP_PASSWORD", "browser_webrtc_local_2001")
    stun_url = os.getenv("WEBRTC_STUN_URL", "stun:stun.l.google.com:19302")
    return {
        "ws_url": ws_url,
        "sip_domain": sip_domain,
        "extension": ext,
        "authorization_user": ext,
        "password": secret,
        "target_uri": f"sip:3000@{sip_domain}",
        "ice_servers": [{"urls": stun_url}],
        "user": principal.username,
    }
