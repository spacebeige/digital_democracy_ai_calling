"""Session-based multilingual AI citizen grievance redressal engine."""

from __future__ import annotations

import asyncio
from datetime import datetime
from enum import Enum
import json
import logging
import os
import re
from typing import Any, Optional
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    ConversationMessage,
    Department,
    Grievance,
    SessionEvent,
    VoiceSession,
)
from app.services.smart_router import DEPT_MAPPING, SmartRouter, VoiceInput

logger = logging.getLogger(__name__)


class SessionState(str, Enum):
    CREATED = "CREATED"
    INITIALIZING = "INITIALIZING"
    LISTENING = "LISTENING"
    PROCESSING = "PROCESSING"
    SPEAKING = "SPEAKING"
    WAITING_FOR_INPUT = "WAITING_FOR_INPUT"
    ENDING = "ENDING"
    COMPLETED = "COMPLETED"
    INTERRUPTED = "INTERRUPTED"
    FAILED = "FAILED"


_CLOSED_STATES = {
    SessionState.COMPLETED.value,
    SessionState.INTERRUPTED.value,
    SessionState.FAILED.value,
}


class GrievanceLocation(BaseModel):
    ward: Optional[str] = None
    locality: Optional[str] = None
    landmark: Optional[str] = None


class StructuredGrievance(BaseModel):
    session_id: str
    intent: str = "general_grievance"
    department: str = "DEPT_GENERAL_001"
    service: str = "municipal_services"
    location: GrievanceLocation = Field(default_factory=GrievanceLocation)
    duration: Optional[str] = None
    affected_area: Optional[str] = None
    urgency: str = "MEDIUM"
    issue_summary: Optional[str] = None
    missing_information: list[str] = Field(default_factory=lambda: ["issue_summary", "location"])
    conversation_status: str = "collecting_information"
    submission_status: str = "not_submitted"
    ticket_number: Optional[str] = None


_CATEGORY_RULES: list[tuple[str, str, str, list[str]]] = [
    ("water_supply_complaint", "DEPT_WATER_001", "municipal_water", ["water", "pipe", "pipeline", "pani", "paani", "पानी", "पाणी", "नल", "जल"]),
    ("electricity_complaint", "DEPT_ELECTRICITY_001", "electricity_supply", ["electricity", "power", "bijli", "light", "streetlight", "बिजली", "वीज", "खंबा", "transformer"]),
    ("road_damage_complaint", "DEPT_ROADS_001", "roads_and_potholes", ["road", "pothole", "sadak", "rasta", "सड़क", "रस्ता", "खड्डे", "गड्ढे"]),
    ("garbage_collection_complaint", "DEPT_SANITATION_001", "solid_waste_sanitation", ["garbage", "trash", "waste", "kachra", "drain", "sewage", "कचरा", "गंदगी", "नाली", "साफ"]),
    ("healthcare_complaint", "DEPT_HEALTH_001", "public_health", ["hospital", "clinic", "doctor", "medicine", "अस्पताल", "दवा"]),
]

_DEPT_TICKET_PREFIX = {
    "DEPT_WATER_001": "WAT",
    "DEPT_ELECTRICITY_001": "ELC",
    "DEPT_ROADS_001": "RDS",
    "DEPT_SANITATION_001": "SAN",
    "DEPT_HEALTH_001": "HLT",
    "DEPT_GENERAL_001": "GEN",
    "DEPT_EMERGENCY_911": "EMG",
}

_STOP_PHRASES = (
    "stop",
    "end this conversation",
    "end conversation",
    "end session",
    "goodbye",
    "bye",
    "band karo",
    "बंद करो",
    "मला बोलणं बंद करायचं आहे",
    "थांबवा",
)

_CONFIRM_PHRASES = (
    "yes",
    "yeah",
    "yep",
    "confirm",
    "register",
    "please register",
    "submit",
    "ok",
    "okay",
    "haan",
    "ha",
    "हाँ",
    "जी हाँ",
    "हो",
    "होय",
    "दर्ज",
    "नोंदवा",
)


def seed_departments(db: Session) -> None:
    """Ensure standard departments from Layer 3 DEPT_MAPPING exist in DB."""
    existing = {d.department_code for d in db.query(Department).all()}
    added = False
    for code, info in DEPT_MAPPING.items():
        if code not in existing:
            db.add(
                Department(
                    department_code=code,
                    department_name=info.get("name", code),
                    jurisdiction="municipal",
                    active=True,
                )
            )
            added = True
    if added:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()


def _log_event(db: Session, session_id: str, event_type: str, data: Optional[dict] = None) -> None:
    db.add(
        SessionEvent(
            session_id=session_id,
            event_type=event_type,
            event_data=json.dumps(data or {}, ensure_ascii=False, default=str),
        )
    )


def detect_consistent_language(text: str, current_lang: str, hinted_lang: Optional[str] = None) -> str:
    """Detect EN/HI/MR/Hinglish consistently; never confuse Devanagari Hindi with Punjabi."""
    raw = (text or "").strip()
    if not raw:
        return current_lang or "en"

    # Explicit language switch requests
    low = raw.lower()
    if "speak in english" in low or "english please" in low:
        return "en"
    if "हिंदी में" in raw or "hindi mein" in low:
        return "hi"
    if "मराठीत" in raw or "marathi madhe" in low:
        return "mr"

    has_gurmukhi = any(0x0A00 <= ord(c) <= 0x0A7F for c in raw)
    if has_gurmukhi:
        return "pa"

    has_devanagari = any(0x0900 <= ord(c) <= 0x097F for c in raw)
    if has_devanagari:
        mr_markers = ("आहे", "नाही", "माझ", "आमच", "तुमच", "झालं", "पाणी", "मला", "बोलणं", "करायचं", "येत", "दिवसांपासून", "होय")
        if any(m in raw for m in mr_markers):
            return "mr"
        return "hi"

    # Latin script: check Hinglish vs English
    hinglish_markers = {"hai", "nahi", "paani", "pani", "bijli", "kachra", "mere", "ghar", "haan", "din", "se", "samasya", "mohalle"}
    tokens = set(re.findall(r"[a-z]+", low))
    if len(tokens & hinglish_markers) >= 2:
        return "hinglish"

    if hinted_lang and hinted_lang in {"en", "hi", "mr", "hinglish"}:
        # Preserve session language on short confirmation tokens like "yes" / "ward 12"
        if len(tokens) <= 2 and current_lang in {"hi", "mr", "hinglish"}:
            return current_lang
        return hinted_lang

    return current_lang or "en"


def _extract_entities_heuristic(transcript: str, state: StructuredGrievance) -> StructuredGrievance:
    """Progressive deterministic extraction from transcript without overwriting existing fields."""
    low = transcript.lower()

    # Category / department (match whole words/tokens to avoid substring collisions like 'जल' in 'बिजली')
    if state.intent == "general_grievance":
        words = set(re.findall(r"[\w\u0900-\u097F]+", low))
        for intent, dept, svc, kws in _CATEGORY_RULES:
            if any((k in words) if len(k) <= 4 else (k in low) for k in kws):
                state.intent = intent
                state.department = dept
                state.service = svc
                break

    # Ward extraction
    ward_match = re.search(r"(?:ward|वार्ड|प्रभाग)\s*(?:no\.?|number|क्रमांक)?\s*(\d+[a-zA-Z]?)", transcript, re.IGNORECASE)
    if ward_match:
        state.location.ward = f"Ward {ward_match.group(1)}"

    # Locality / area extraction
    loc_match = re.search(r"(?:in|at|near|locality|sector|area|nagar|colony)\s+([A-Za-z0-9\s\-]{3,35})", transcript, re.IGNORECASE)
    if loc_match and not state.location.locality:
        cand = loc_match.group(1).strip(" .,")
        if not cand.lower().startswith("ward"):
            state.location.locality = cand

    # Duration extraction
    dur_match = re.search(r"(\d+\s*(?:days?|hours?|weeks?|months?|दिन|दिवस|घंटे|तास))", transcript, re.IGNORECASE)
    if dur_match:
        state.duration = dur_match.group(1).strip()

    # Affected area
    if any(w in low for w in ("entire locality", "whole locality", "whole area", "entire area", "पूरी कॉलोनी", "संपूर्ण परिसर")):
        state.affected_area = "entire_locality"

    # Urgency
    if any(w in low for w in ("fire", "flood", "electrocution", "ambulance", "emergency", "आग", "बाढ़")):
        state.urgency = "CRITICAL"
    elif any(w in low for w in ("3 days", "three days", "week", "no water", "no power", "hospital")):
        state.urgency = "HIGH"

    # Issue summary: keep substantive complaint text (ignore pure yes/no/stop)
    tokens = re.findall(r"[\w\u0900-\u097F]+", low)
    if len(tokens) >= 4 and not any(p == low.strip(" .!?") for p in _CONFIRM_PHRASES):
        if not state.issue_summary:
            state.issue_summary = transcript.strip()
        elif len(state.issue_summary) < 220 and transcript.strip() not in state.issue_summary:
            state.issue_summary = f"{state.issue_summary}; {transcript.strip()}"

    missing: list[str] = []
    if not state.issue_summary:
        missing.append("issue_summary")
    if not (state.location.ward or state.location.locality):
        missing.append("location")
    state.missing_information = missing
    return state


def _generate_unique_ticket_number(db: Session, dept_code: str) -> str:
    prefix = _DEPT_TICKET_PREFIX.get(dept_code, "GEN")
    year = datetime.utcnow().year
    seq = (db.query(Grievance).count() or 0) + 1
    while True:
        candidate = f"DD-{prefix}-{year}-{seq:06d}"
        if not db.query(Grievance).filter(Grievance.ticket_number == candidate).first():
            return candidate
        seq += 1


def _localized_reply(lang: str, key: str, **kwargs: Any) -> str:
    templates = {
        "en": {
            "ask_issue": "Please describe the civic issue or grievance you would like to report.",
            "ask_location": "I understand. Which ward or locality is this issue in?",
            "confirm_summary": (
                "Thank you. Your {service} complaint for {loc}{dur} is ready for registration. "
                "Shall I register this complaint?"
            ),
            "registered": (
                "Your complaint has been registered. Your ticket number is {ticket}. "
                "It has been routed to the {dept}."
            ),
            "already_registered": (
                "Your complaint is already registered under ticket {ticket} with the {dept}. "
                "How else can I assist you?"
            ),
            "confirm_end": "Your grievance has not been registered yet. Would you like to end the session anyway?",
            "ended": "Thank you for contacting Digital Democracy AI. Your session has been saved. Goodbye.",
            "followup": "Your ticket {ticket} is active with {dept} (status: {status}). Do you have any other questions?",
        },
        "hi": {
            "ask_issue": "कृपया अपनी समस्या या शिकायत विस्तार से बताएं।",
            "ask_location": "मैं समझ गया। कृपया बताएं यह समस्या किस वार्ड या इलाके में है?",
            "confirm_summary": (
                "धन्यवाद। {loc}{dur} से संबंधित आपकी {service} शिकायत दर्ज करने के लिए तैयार है। "
                "क्या मैं इसे दर्ज कर दूँ?"
            ),
            "registered": (
                "आपकी शिकायत सफलतापूर्वक दर्ज कर ली गई है। आपका टिकट नंबर {ticket} है। "
                "इसे {dept} को भेज दिया गया है।"
            ),
            "already_registered": (
                "आपकी शिकायत पहले से टिकट नंबर {ticket} के तहत {dept} में दर्ज है। "
                "क्या आपको कोई और जानकारी चाहिए?"
            ),
            "confirm_end": "आपकी शिकायत अभी दर्ज नहीं हुई है। क्या आप वाकई बातचीत बंद करना चाहते हैं?",
            "ended": "डिजिटल डेमोक्रेसी एआई से संपर्क करने के लिए धन्यवाद। आपका सत्र सुरक्षित कर लिया गया है। नमस्ते।",
            "followup": "आपका टिकट {ticket} ({dept}) सक्रिय है। क्या आप कुछ और पूछना चाहते हैं?",
        },
        "mr": {
            "ask_issue": "कृपया तुमची तक्रार सविस्तर सांगा.",
            "ask_location": "समजले. ही समस्या कोणत्या वॉर्ड किंवा परिसरात आहे?",
            "confirm_summary": (
                "धन्यवाद. {loc}{dur} मधील तुमची {service} तक्रार नोंदणीसाठी तयार आहे. "
                "मी ही तक्रार नोंदवू का?"
            ),
            "registered": (
                "तुमची तक्रार यशस्वीरित्या नोंदवली गेली आहे. तुमचा तिकीट क्रमांक {ticket} आहे. "
                "ही तक्रार {dept} कडे पाठवली आहे."
            ),
            "already_registered": (
                "तुमची तक्रार आधीच {ticket} क्रमांकाखाली {dept} कडे नोंदवली आहे. "
                "तुम्हाला आणखी काही मदत हवी आहे का?"
            ),
            "confirm_end": "तुमची तक्रार अद्याप नोंदवली गेली नाही. तुम्हाला संभाषण बंद करायचे आहे का?",
            "ended": "डिजिटल डेमोक्रसी एआयशी संपर्क साधल्याबद्दल धन्यवाद. तुमचे सत्र जतन केले आहे.",
            "followup": "तुमचा तिकीट क्रमांक {ticket} ({dept}) सक्रिय आहे. आणखी काही प्रश्न आहेत का?",
        },
        "hinglish": {
            "ask_issue": "Kripya apni samasya ya complaint detail mein batayein.",
            "ask_location": "Samajh gaya. Yeh samasya kis ward ya locality mein hai?",
            "confirm_summary": (
                "Dhanyavaad. {loc}{dur} ki aapki {service} complaint register karne ke liye ready hai. "
                "Kya main ise register kar doon?"
            ),
            "registered": (
                "Aapki complaint register ho gayi hai. Aapka ticket number {ticket} hai. "
                "Ise {dept} ko route kar diya gaya hai."
            ),
            "already_registered": (
                "Aapki complaint pehle se ticket {ticket} ke saath {dept} mein registered hai. "
                "Aur koi madad chahiye?"
            ),
            "confirm_end": "Aapki complaint abhi register nahi hui hai. Kya aap session band karna chahte hain?",
            "ended": "Digital Democracy AI se sampark karne ke liye dhanyavaad. Session save ho gaya hai.",
            "followup": "Aapka ticket {ticket} ({dept}) active hai. Kya aap kuch aur poochna chahte hain?",
        },
    }
    lang_map = templates.get(lang, templates["en"])
    tpl = lang_map.get(key, templates["en"][key])
    return tpl.format(**kwargs)


def _try_groq_conversational_reply(
    *,
    transcript: str,
    history: list[ConversationMessage],
    state: StructuredGrievance,
    lang: str,
    next_instruction: str,
) -> Optional[str]:
    """Use Groq openai/gpt-oss-20b to phrase a natural, context-aware spoken reply without inventing tickets."""
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key or os.getenv("USE_MOCK_NLP", "false").lower() == "true":
        return None
    try:
        from groq import Groq

        client = Groq(api_key=api_key, timeout=10.0)
        hist_text = "\n".join(
            f"Citizen: {m.original_transcript}\nAWAAZ: {m.response_text or ''}"
            for m in history[-6:]
        )
        lang_label = {"en": "English", "hi": "Hindi (Devanagari)", "mr": "Marathi (Devanagari)", "hinglish": "Hinglish"}.get(lang, "English")
        prompt = (
            f"You are AWAAZ, a polite civic grievance voice assistant.\n"
            f"Respond ONLY in {lang_label}. Keep it to 1-2 short spoken sentences.\n"
            f"NEVER repeat greetings ('Hello, how can I help you?'). NEVER ask for information already in State.\n"
            f"NEVER invent ticket numbers or department actions.\n\n"
            f"Current State: {state.model_dump_json()}\n"
            f"History:\n{hist_text}\n"
            f"Citizen just said: {transcript}\n"
            f"Required action/message to convey accurately: {next_instruction}"
        )
        model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
        }
        if "gpt-oss" in model.lower():
            kwargs["max_completion_tokens"] = 350
            kwargs["reasoning_effort"] = "low"
        else:
            kwargs["max_tokens"] = 180

        resp = client.chat.completions.create(**kwargs)
        out = (resp.choices[0].message.content or "").strip()
        return out or None
    except Exception as exc:
        logger.warning("Groq conversational phrasing fallback (%s): %s", type(exc).__name__, exc)
        return None


def create_session(
    db: Session,
    *,
    citizen_id: Optional[str] = None,
    language: str = "en",
    channel: str = "voice",
    resume_ticket_number: Optional[str] = None,
) -> VoiceSession:
    seed_departments(db)
    session_id = str(uuid4())
    state = StructuredGrievance(session_id=session_id)
    prev_grievance_id: Optional[int] = None
    summary: Optional[str] = None

    if resume_ticket_number:
        prev = db.query(Grievance).filter(Grievance.ticket_number == resume_ticket_number.strip()).first()
        if not prev:
            raise HTTPException(status_code=404, detail=f"Previous grievance ticket {resume_ticket_number} not found")
        prev_grievance_id = prev.id
        state.intent = prev.category
        state.department = prev.department_id or "DEPT_GENERAL_001"
        state.location.ward = prev.ward
        state.location.locality = prev.location
        state.duration = prev.duration
        state.urgency = prev.urgency
        state.issue_summary = prev.description
        state.missing_information = []
        state.conversation_status = "completed"
        state.submission_status = "submitted"
        state.ticket_number = prev.ticket_number
        summary = f"Resumed context from ticket {prev.ticket_number}: {prev.description}"

    sess = VoiceSession(
        id=session_id,
        citizen_id=citizen_id,
        status=SessionState.CREATED.value,
        language=language,
        channel=channel,
        summary=summary,
        grievance_state_json=state.model_dump_json(),
        previous_grievance_id=prev_grievance_id,
    )
    db.add(sess)
    _log_event(db, session_id, "SESSION_CREATED", {"language": language, "channel": channel, "resume_ticket": resume_ticket_number})
    db.commit()
    db.refresh(sess)
    return sess


def start_session(db: Session, session_id: str) -> VoiceSession:
    sess = db.query(VoiceSession).filter(VoiceSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Voice session not found")
    if sess.status in _CLOSED_STATES:
        raise HTTPException(status_code=409, detail=f"Cannot start closed session ({sess.status})")

    now = datetime.utcnow()
    sess.status = SessionState.LISTENING.value
    if not sess.started_at:
        sess.started_at = now
    _log_event(db, session_id, "SESSION_STARTED", {"status": sess.status})
    db.commit()
    db.refresh(sess)
    return sess


def process_turn(
    db: Session,
    *,
    session_id: str,
    transcript: str,
    detected_language: Optional[str] = None,
    transcription_provider: str = "groq_whisper",
    speaker_id: str = "SPEAKER_1",
    use_llm_phrasing: bool = True,
) -> dict[str, Any]:
    sess = db.query(VoiceSession).filter(VoiceSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Voice session not found")
    if sess.status in _CLOSED_STATES:
        raise HTTPException(status_code=409, detail=f"Session is already {sess.status}")

    clean_text = (transcript or "").strip()
    if not clean_text:
        raise HTTPException(status_code=400, detail="Transcript cannot be empty")

    if not sess.started_at:
        sess.started_at = datetime.utcnow()

    sess.status = SessionState.PROCESSING.value
    lang = detect_consistent_language(clean_text, sess.language, detected_language)
    sess.language = lang

    state = StructuredGrievance(**json.loads(sess.grievance_state_json or json.dumps({"session_id": session_id})))
    history = db.query(ConversationMessage).filter(ConversationMessage.session_id == session_id).order_by(ConversationMessage.turn_number.asc()).all()
    next_turn = (history[-1].turn_number + 1) if history else 1

    low = clean_text.lower().strip(" .!?")
    is_stop = any(p == low or p in low for p in _STOP_PHRASES)
    is_confirm = any(p == low or p in re.findall(r"[\w\u0900-\u097F]+", low) for p in _CONFIRM_PHRASES)

    ticket_created: Optional[Grievance] = None

    # Handle STOP / END intent
    if is_stop:
        if state.submission_status != "submitted" and state.issue_summary and state.conversation_status != "confirming_end":
            state.conversation_status = "confirming_end"
            reply = _localized_reply(lang, "confirm_end")
            sess.status = SessionState.WAITING_FOR_INPUT.value
        else:
            state.conversation_status = "ended"
            reply = _localized_reply(lang, "ended")
            sess.status = SessionState.COMPLETED.value
            sess.ended_at = datetime.utcnow()
    # Handle confirmation when awaiting_end
    elif state.conversation_status == "confirming_end" and is_confirm:
        state.conversation_status = "ended"
        reply = _localized_reply(lang, "ended")
        sess.status = SessionState.COMPLETED.value
        sess.ended_at = datetime.utcnow()
    # Handle already-submitted grievance follow-up
    elif state.submission_status == "submitted" and state.ticket_number:
        dept_name = DEPT_MAPPING.get(state.department, {}).get("name", state.department)
        base_msg = _localized_reply(lang, "followup", ticket=state.ticket_number, dept=dept_name, status="SUBMITTED")
        reply = (
            _try_groq_conversational_reply(
                transcript=clean_text, history=history, state=state, lang=lang, next_instruction=base_msg
            )
            if use_llm_phrasing
            else None
        ) or base_msg
        sess.status = SessionState.LISTENING.value
    # Handle confirmation to register grievance
    elif state.conversation_status == "awaiting_confirmation" and is_confirm:
        # Route via Layer 3 SmartRouter
        router = SmartRouter(sarvam_api_key=os.getenv("SARVAM_API_KEY"), use_mock=True)
        routing_res = asyncio.run(
            router.process(
                VoiceInput(
                    session_id=session_id,
                    caller_metadata={"phone": sess.citizen_id or "voice-citizen", "location": state.location.locality or state.location.ward or ""},
                    transcript=state.issue_summary or clean_text,
                    language_code=lang,
                    stt_confidence=0.95,
                )
            )
        )
        dept_code = routing_res.routing_data.dept_id or state.department
        if dept_code not in DEPT_MAPPING:
            dept_code = state.department
        state.department = dept_code
        dept_name = DEPT_MAPPING.get(dept_code, {}).get("name", dept_code)

        # Idempotent DB ticket creation: never duplicate for same session
        existing_grievance = db.query(Grievance).filter(Grievance.session_id == session_id).first()
        if existing_grievance:
            ticket_created = existing_grievance
        else:
            ticket_num = _generate_unique_ticket_number(db, dept_code)
            ticket_created = Grievance(
                ticket_number=ticket_num,
                citizen_id=sess.citizen_id,
                session_id=session_id,
                category=state.intent,
                description=state.issue_summary or clean_text,
                location=state.location.locality,
                ward=state.location.ward,
                duration=state.duration,
                urgency=state.urgency,
                department_id=dept_code,
                routing_status="ROUTED",
                routing_confidence=routing_res.confidence,
                routing_reason=f"SmartRouter:{routing_res.issue_category}",
                routed_at=datetime.utcnow(),
                submission_status="SUBMITTED",
            )
            db.add(ticket_created)
            db.flush()
            db.add(
                AuditLog(
                    actor=sess.citizen_id or speaker_id,
                    role="CITIZEN",
                    action="GRIEVANCE_REGISTERED",
                    resource=f"/api/v1/grievances/{ticket_num}",
                    status_code=201,
                    details=f"dept={dept_code} session={session_id}",
                )
            )

        state.ticket_number = ticket_created.ticket_number
        state.submission_status = "submitted"
        state.conversation_status = "registered"
        reply = _localized_reply(lang, "registered", ticket=ticket_created.ticket_number, dept=dept_name)
        sess.status = SessionState.LISTENING.value
        _log_event(db, session_id, "GRIEVANCE_REGISTERED", {"ticket_number": ticket_created.ticket_number, "department": dept_code})
    else:
        # Progressive entity extraction
        state = _extract_entities_heuristic(clean_text, state)
        if "issue_summary" in state.missing_information:
            state.conversation_status = "collecting_information"
            base_msg = _localized_reply(lang, "ask_issue")
        elif "location" in state.missing_information:
            state.conversation_status = "collecting_information"
            base_msg = _localized_reply(lang, "ask_location")
        else:
            state.conversation_status = "awaiting_confirmation"
            loc_str = state.location.ward or state.location.locality or "your area"
            dur_str = f" ({state.duration})" if state.duration else ""
            base_msg = _localized_reply(lang, "confirm_summary", service=state.service.replace("_", " "), loc=loc_str, dur=dur_str)

        reply = (
            _try_groq_conversational_reply(
                transcript=clean_text, history=history, state=state, lang=lang, next_instruction=base_msg
            )
            if use_llm_phrasing
            else None
        ) or base_msg
        sess.status = SessionState.LISTENING.value

    msg = ConversationMessage(
        session_id=session_id,
        turn_number=next_turn,
        speaker="CITIZEN",
        speaker_id=speaker_id,
        original_transcript=clean_text,
        normalized_transcript=clean_text,
        response_text=reply,
        detected_language=lang,
        transcription_provider=transcription_provider,
        processing_status="COMPLETED",
    )
    db.add(msg)
    sess.grievance_state_json = state.model_dump_json()
    sess.summary = state.issue_summary or sess.summary
    _log_event(db, session_id, "TURN_PROCESSED", {"turn": next_turn, "language": lang, "status": state.conversation_status})
    db.commit()
    db.refresh(sess)

    return {
        "session_id": sess.id,
        "session_status": sess.status,
        "turn_number": next_turn,
        "speaker_id": speaker_id,
        "detected_language": lang,
        "transcript": clean_text,
        "response_text": reply,
        "grievance": state.model_dump(),
        "ticket_number": state.ticket_number,
    }


def end_session(db: Session, session_id: str, *, interrupted: bool = False) -> VoiceSession:
    sess = db.query(VoiceSession).filter(VoiceSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Voice session not found")
    if sess.status in _CLOSED_STATES:
        return sess

    sess.status = SessionState.INTERRUPTED.value if interrupted else SessionState.COMPLETED.value
    sess.ended_at = datetime.utcnow()
    _log_event(db, session_id, "SESSION_ENDED", {"final_status": sess.status, "interrupted": interrupted})
    db.commit()
    db.refresh(sess)
    return sess
