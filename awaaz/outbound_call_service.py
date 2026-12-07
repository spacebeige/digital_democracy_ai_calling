"""Authorized outbound calling service for AWAAZ via Asterisk ARI -> live_conversation.py --sip."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Optional
from uuid import uuid4

from dotenv import load_dotenv

AWAAZ_DIR = Path(__file__).resolve().parent
REPO_ROOT = AWAAZ_DIR.parent
BACKEND_DIR = REPO_ROOT / "backend"
for p in (str(BACKEND_DIR), str(REPO_ROOT), str(AWAAZ_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

load_dotenv(REPO_ROOT / ".env", override=False)

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.models import ConsentRecord  # noqa: E402
from app.services import voice_session_service as session_svc  # noqa: E402
from src.ari_client import ARIClient  # noqa: E402

ALLOWED_SIP_EXTENSIONS = {"1001", "1002", "1003"}


@dataclass
class OutboundCallRequest:
    destination: str
    destination_type: str = "sip_extension"  # "sip_extension" | "mobile_number"
    mode: str = "grievance"                  # "grievance" | "scheme_enquiry" | "general"
    language: str = "auto"                   # "auto" | "hi" | "mr" | "en"
    citizen_name: Optional[str] = None
    initial_context: Optional[str] = None
    campaign_ref: Optional[str] = None
    idempotency_key: Optional[str] = None
    consent_given: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class OutboundCallResult:
    ok: bool
    status: str  # INITIATING | RINGING | ANSWERED | ACTIVE | COMPLETED | BUSY | FAILED | CANCELLED | NO_ANSWER
    session_id: Optional[str] = None
    channel_id: Optional[str] = None
    call_uuid: Optional[str] = None
    error: Optional[str] = None


def validate_outbound_destination(req: OutboundCallRequest) -> Optional[str]:
    """Validate destination format and safety rules before calling ARI."""
    dest = (req.destination or "").strip()
    if req.destination_type == "sip_extension":
        if dest not in ALLOWED_SIP_EXTENSIONS:
            return f"Invalid SIP extension '{dest}'. Allowed local extensions: {sorted(ALLOWED_SIP_EXTENSIONS)}"
        return None

    if req.destination_type == "mobile_number":
        if not req.consent_given:
            return "Explicit consent is required before originating an outbound call to a mobile number."
        if not re.match(r"^\+[1-9]\d{9,14}$", dest):
            return f"Invalid E.164 mobile number '{dest}'. Expected format: +91XXXXXXXXXX"
        sip_trunk = os.getenv("OUTBOUND_SIP_TRUNK", "").strip()
        twilio_voice = os.getenv("TWILIO_VOICE_ENABLED", "").strip().lower() in {"1", "true", "yes"}
        if not (sip_trunk or twilio_voice):
            return (
                "No authorized SIP trunk (OUTBOUND_SIP_TRUNK) or telephony provider "
                "(TWILIO_VOICE_ENABLED) is configured for mobile_number calling."
            )
        return None

    return f"Unsupported destination_type '{req.destination_type}'"


class OutboundCallService:
    """Originates and tracks outbound calls using existing ARI & NeonDB VoiceSession."""

    _idempotency_cache: dict[str, OutboundCallResult] = {}

    def __init__(self) -> None:
        Base.metadata.create_all(bind=engine)
        self.ari = ARIClient(
            username=os.getenv("ASTERISK_ARI_USERNAME", "awaaz_ari"),
            password=os.getenv("ASTERISK_ARI_PASSWORD", "0aebcb6c6511d36e0e44ab3a"),
            host=os.getenv("ASTERISK_HOST", "127.0.0.1"),
            ari_port=int(os.getenv("ASTERISK_ARI_PORT", "8088")),
            stasis_app=os.getenv("ASTERISK_STASIS_APP", "awaaz"),
        )

    def _check_opt_out(self, db, destination: str) -> bool:
        rec = db.query(ConsentRecord).filter(ConsentRecord.phone_number == destination).first()
        return bool(rec and rec.opted_out)

    async def _has_active_channel_for(self, destination: str) -> bool:
        channels = await self.ari.send_command("GET", "channels")
        if isinstance(channels, list):
            for ch in channels:
                name = str(ch.get("name") or "")
                if f"/{destination}-" in name or name.endswith(f"/{destination}"):
                    return True
        return False

    async def originate(
        self,
        req: OutboundCallRequest,
        *,
        caller_id: str = "AWAAZ <3000>",
        wait_for_answer: bool = True,
        timeout_s: int = 35,
    ) -> OutboundCallResult:
        if req.idempotency_key and req.idempotency_key in self._idempotency_cache:
            return self._idempotency_cache[req.idempotency_key]

        err = validate_outbound_destination(req)
        if err:
            return OutboundCallResult(ok=False, status="FAILED", error=err)

        auth_ok, auth_msg = await self.ari.verify_auth()
        if not auth_ok:
            return OutboundCallResult(ok=False, status="FAILED", error=f"ARI authentication/connectivity failed: {auth_msg}")

        db = SessionLocal()
        sess = None
        channel_id = f"awaaz-out-{uuid4().hex[:10]}"
        call_uuid = str(uuid4())
        try:
            if not await self.ari.connect():
                return OutboundCallResult(ok=False, status="FAILED", error="Could not connect to Asterisk ARI WebSocket")
            if not await self.ari.is_app_registered():
                return OutboundCallResult(
                    ok=False,
                    status="FAILED",
                    error="Stasis app 'awaaz' is not connected. Start 'python3 -u awaaz/live_conversation.py --sip' first.",
                )

            if req.destination_type == "sip_extension":
                ep_state = await self.ari.get_endpoint_state(req.destination, tech="PJSIP")
                if ep_state is None:
                    return OutboundCallResult(ok=False, status="FAILED", error=f"PJSIP endpoint '{req.destination}' not found")
                if str(ep_state).lower() != "online":
                    return OutboundCallResult(
                        ok=False,
                        status="FAILED",
                        error=f"PJSIP/{req.destination} is '{ep_state}' (register Zoiper before originating)",
                    )
            else:
                if self._check_opt_out(db, req.destination):
                    return OutboundCallResult(
                        ok=False,
                        status="CANCELLED",
                        error=f"Destination {req.destination} has opted out of automated calls",
                    )

            if await self._has_active_channel_for(req.destination):
                return OutboundCallResult(
                    ok=False,
                    status="BUSY",
                    error=f"An active call is already in progress for {req.destination}",
                )

            init_lang = "en" if req.language == "auto" else req.language
            sess = session_svc.create_session(
                db,
                citizen_id=req.destination,
                language=init_lang,
                channel="asterisk_outbound",
            )
            session_svc.start_session(db, sess.id)
            ctx = json.loads(sess.session_context_json or "{}")
            ctx["outbound_mode"] = req.mode
            ctx["preferred_language"] = req.language
            if req.citizen_name:
                ctx["citizen_name"] = req.citizen_name
            if req.initial_context:
                ctx["initial_context"] = req.initial_context
            if req.campaign_ref:
                ctx["campaign_ref"] = req.campaign_ref
            if req.metadata:
                ctx["outbound_metadata"] = req.metadata
            sess.session_context_json = json.dumps(ctx)
            db.commit()

            endpoint = (
                f"PJSIP/{req.destination}"
                if req.destination_type == "sip_extension"
                else f"PJSIP/{req.destination}@{os.getenv('OUTBOUND_SIP_TRUNK')}"
            )
            payload = {
                "endpoint": endpoint,
                "app": self.ari.stasis_app,
                "appArgs": "outbound",
                "callerId": caller_id,
                "channelId": channel_id,
                "timeout": 30,
                "variables": {
                    "AWAAZ_CALL_ID": channel_id,
                    "AWAAZ_SESSION_ID": sess.id,
                    "AWAAZ_DB_SESSION_ID": sess.id,
                    "AWAAZ_CALL_UUID": call_uuid,
                    "AWAAZ_CALL_MODE": req.mode,
                    "AWAAZ_PREFERRED_LANG": req.language,
                },
            }
            resp = await self.ari.send_command("POST", "channels", data=payload)
            if resp.get("status", 200) >= 400 or not resp.get("id"):
                detail = str(resp.get("error") or resp)
                final_st = "BUSY" if "busy" in detail.lower() else "FAILED"
                session_svc.end_session(db, sess.id, interrupted=True)
                return OutboundCallResult(
                    ok=False,
                    status=final_st,
                    session_id=sess.id,
                    channel_id=channel_id,
                    call_uuid=call_uuid,
                    error=detail,
                )

            if not wait_for_answer:
                res = OutboundCallResult(
                    ok=True,
                    status="RINGING",
                    session_id=sess.id,
                    channel_id=channel_id,
                    call_uuid=call_uuid,
                )
                if req.idempotency_key:
                    self._idempotency_cache[req.idempotency_key] = res
                return res

            deadline = asyncio.get_running_loop().time() + timeout_s
            while True:
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    break
                if self.ari.websocket:
                    try:
                        raw_msg = await asyncio.wait_for(self.ari.websocket.recv(), timeout=min(1.0, remaining))
                        ev = json.loads(raw_msg)
                        ev_type = ev.get("type")
                        ev_ch = ev.get("channel") or {}
                        if ev_ch.get("id") == channel_id:
                            if ev_type in {"ChannelStateChange", "StasisStart"} and str(ev_ch.get("state") or "") == "Up":
                                res = OutboundCallResult(
                                    ok=True,
                                    status="ANSWERED",
                                    session_id=sess.id,
                                    channel_id=channel_id,
                                    call_uuid=call_uuid,
                                )
                                if req.idempotency_key:
                                    self._idempotency_cache[req.idempotency_key] = res
                                return res
                            if ev_type == "ChannelDestroyed":
                                cause_txt = str(ev.get("cause_txt") or "").lower()
                                final_st = "BUSY" if "busy" in cause_txt else "NO_ANSWER"
                                session_svc.end_session(db, sess.id, interrupted=True)
                                res = OutboundCallResult(
                                    ok=False,
                                    status=final_st,
                                    session_id=sess.id,
                                    channel_id=channel_id,
                                    call_uuid=call_uuid,
                                    error=f"Call ended before answer ({ev.get('cause_txt') or 'unanswered'})",
                                )
                                if req.idempotency_key:
                                    self._idempotency_cache[req.idempotency_key] = res
                                return res
                    except asyncio.TimeoutError:
                        pass
                else:
                    await asyncio.sleep(min(1.0, remaining))

                ch = await self.ari.send_command("GET", f"channels/{channel_id}")
                if ch.get("status", 200) >= 400:
                    session_svc.end_session(db, sess.id, interrupted=True)
                    return OutboundCallResult(
                        ok=False,
                        status="NO_ANSWER",
                        session_id=sess.id,
                        channel_id=channel_id,
                        call_uuid=call_uuid,
                        error="Call was declined, cancelled, or unanswered before answer",
                    )
                if str(ch.get("state") or "") == "Up":
                    res = OutboundCallResult(
                        ok=True,
                        status="ANSWERED",
                        session_id=sess.id,
                        channel_id=channel_id,
                        call_uuid=call_uuid,
                    )
                    if req.idempotency_key:
                        self._idempotency_cache[req.idempotency_key] = res
                    return res

            await self.ari.hangup_channel(channel_id)
            session_svc.end_session(db, sess.id, interrupted=True)
            return OutboundCallResult(
                ok=False,
                status="NO_ANSWER",
                session_id=sess.id,
                channel_id=channel_id,
                call_uuid=call_uuid,
                error="Ring timeout exceeded",
            )
        finally:
            db.close()
            await self.ari.disconnect()
