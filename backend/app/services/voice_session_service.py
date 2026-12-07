"""Session-based multilingual AI citizen assistance & grievance redressal engine.

Supports:
- Dynamic multi-intent classification (15 intent classes)
- Government Scheme Discovery & Eligibility Workflow (RAG over official sources)
- Public Grievance Redressal Workflow (SmartRouter + DB Ticket Generation)
- Independent dual-workflow state in VoiceSession.session_context_json
"""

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
    CitizenProfile,
    ConversationMessage,
    Department,
    Grievance,
    SessionEvent,
    VoiceSession,
)
from app.services.scheme_eligibility_service import (
    CitizenProfileState,
    check_scheme_eligibility,
    extract_profile_from_text,
    next_eligibility_question,
)
from app.services.scheme_rag_service import retrieve_schemes, seed_official_sources_and_schemes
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


class CitizenIntent(str, Enum):
    SCHEME_DISCOVERY = "SCHEME_DISCOVERY"
    SCHEME_ELIGIBILITY = "SCHEME_ELIGIBILITY"
    SCHEME_BENEFITS = "SCHEME_BENEFITS"
    SCHEME_DOCUMENTATION = "SCHEME_DOCUMENTATION"
    SCHEME_APPLICATION_GUIDANCE = "SCHEME_APPLICATION_GUIDANCE"
    SCHEME_APPLICATION_STATUS = "SCHEME_APPLICATION_STATUS"
    SCHEME_REJECTION = "SCHEME_REJECTION"
    SCHEME_PAYMENT_DELAY = "SCHEME_PAYMENT_DELAY"
    GENERAL_GOVERNMENT_INFORMATION = "GENERAL_GOVERNMENT_INFORMATION"
    PUBLIC_GRIEVANCE = "PUBLIC_GRIEVANCE"
    SERVICE_REQUEST = "SERVICE_REQUEST"
    DEPARTMENT_IDENTIFICATION = "DEPARTMENT_IDENTIFICATION"
    EXISTING_TICKET_TRACKING = "EXISTING_TICKET_TRACKING"
    HUMAN_AGENT_REQUEST = "HUMAN_AGENT_REQUEST"
    GENERAL_CONVERSATION = "GENERAL_CONVERSATION"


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


class SessionContext(BaseModel):
    session_id: str
    active_intent: str = CitizenIntent.GENERAL_CONVERSATION.value
    detected_intents: list[str] = Field(default_factory=list)
    active_workflow: str = "general"  # scheme | grievance | mixed | general
    citizen_profile: CitizenProfileState = Field(default_factory=CitizenProfileState)
    scheme_candidates: list[dict[str, Any]] = Field(default_factory=list)
    scheme_eligibility_state: list[dict[str, Any]] = Field(default_factory=list)
    pending_questions: list[str] = Field(default_factory=list)
    completed_questions: list[str] = Field(default_factory=list)
    ticket_references: list[str] = Field(default_factory=list)
    workflow_history: list[str] = Field(default_factory=list)


_CATEGORY_RULES: list[tuple[str, str, str, list[str]]] = [
    ("water_supply_complaint", "DEPT_WATER_001", "municipal_water", ["water", "pipe", "pipeline", "pani", "paani", "पानी", "पाणी", "नल", "जल"]),
    ("electricity_complaint", "DEPT_ELECTRICITY_001", "electricity_supply", ["electricity", "power", "bijli", "light", "streetlight", "बिजली", "वीज", "खंबा", "transformer"]),
    ("road_damage_complaint", "DEPT_ROADS_001", "roads_and_potholes", ["road", "pothole", "sadak", "rasta", "सड़क", "रस्ता", "खड्डे", "गड्ढे"]),
    ("garbage_collection_complaint", "DEPT_SANITATION_001", "solid_waste_sanitation", ["garbage", "trash", "waste", "kachra", "drain", "drainage", "sewage", "कचरा", "गंदगी", "नाली", "साफ"]),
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

_SCHEME_KWS = (
    "scheme", "yojana", "subsidy", "scholarship", "pension", "grant", "benefit", "assistance",
    "eligible", "eligibility", "qualify", "apply", "documents", "housing", "build a house",
    "irrigation", "loan", "योजना", "शिष्यवृत्ती", "पेन्शन", "अनुदान", "सब्सिडी", "मदत", "मदद", "पात्र",
)

_GRIEVANCE_KWS = (
    "no water", "haven't received water", "water supply", "water problem", "water issue",
    "interrupted", "broken", "leak", "pothole", "garbage", "drain", "drainage",
    "sewage", "electricity", "power cut", "outage", "streetlight", "complaint", "grievance",
    "नहीं आ", "नहीं है", "टूट", "कचरा", "गंदगी", "उचलला जात नाही", "पाणी येत नाही", "नाही", "खड्डे",
)


def classify_intents(transcript: str, ctx: SessionContext, grievance_state: StructuredGrievance) -> list[str]:
    """Context-aware multi-intent classifier supporting simultaneous scheme + grievance queries."""
    low = (transcript or "").lower()
    words = set(re.findall(r"[\w\u0900-\u097F]+", low))
    intents: list[str] = []

    if re.search(r"DD-[A-Z]{3}-\d{4}-\d+", transcript):
        intents.append(CitizenIntent.EXISTING_TICKET_TRACKING.value)

    if any(w in low for w in ("human operator", "human agent", "talk to someone", "officer")):
        intents.append(CitizenIntent.HUMAN_AGENT_REQUEST.value)

    # Scheme-related intents
    if any(w in low for w in ("haven't received the money", "not received", "payment delay", "money not credited", "पैसे आले नाहीत", "पैसा नहीं मिला")):
        intents.append(CitizenIntent.SCHEME_PAYMENT_DELAY.value)
    elif any(w in low for w in ("rejected", "application status", "status of my application", "अर्ज नाकारला")):
        intents.append(CitizenIntent.SCHEME_REJECTION.value if "reject" in low or "नाकार" in low else CitizenIntent.SCHEME_APPLICATION_STATUS.value)

    has_scheme_kw = any((k in words) if len(k) <= 4 else (k in low) for k in _SCHEME_KWS)
    if has_scheme_kw:
        if any(w in low for w in ("document", "papers", "कागदपत्रे", "दस्तावेज")):
            intents.append(CitizenIntent.SCHEME_DOCUMENTATION.value)
        elif any(w in low for w in ("how to apply", "application process", "apply", "अर्ज कसा")):
            intents.append(CitizenIntent.SCHEME_APPLICATION_GUIDANCE.value)
        elif any(w in low for w in ("qualify", "eligible", "eligibility", "पात्र", "मिळू शकते का", "मिल सकती")):
            intents.append(CitizenIntent.SCHEME_ELIGIBILITY.value)
        else:
            intents.append(CitizenIntent.SCHEME_DISCOVERY.value)

    # Grievance-related intents
    has_grievance_kw = any(k in low for k in _GRIEVANCE_KWS)
    # Also continue grievance if we are already collecting grievance info and no new scheme kw
    if has_grievance_kw or (
        ctx.active_workflow in {"grievance", "mixed"}
        and grievance_state.conversation_status in {"collecting_information", "awaiting_confirmation"}
        and not has_scheme_kw
    ):
        intents.append(CitizenIntent.PUBLIC_GRIEVANCE.value)

    # Continue scheme workflow on short follow-up answers (e.g., age/income/state)
    if not intents and ctx.active_workflow == "scheme" and ctx.scheme_candidates:
        intents.append(CitizenIntent.SCHEME_ELIGIBILITY.value)

    if not intents:
        intents.append(CitizenIntent.GENERAL_CONVERSATION.value)

    return list(dict.fromkeys(intents))


def seed_departments(db: Session) -> None:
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
    raw = (text or "").strip()
    if not raw:
        return current_lang or "en"

    low = raw.lower()
    if "speak in english" in low or "english please" in low:
        return "en"
    if "हिंदी में" in raw or "hindi mein" in low:
        return "hi"
    if "मराठीत" in raw or "marathi madhe" in low:
        return "mr"

    if any(0x0A00 <= ord(c) <= 0x0A7F for c in raw):
        return "pa"

    if any(0x0900 <= ord(c) <= 0x097F for c in raw):
        mr_markers = (
            "आहे", "आहेत", "नाही", "माझ", "आमच", "तुमच", "झालं", "पाणी", "मला", "बोलणं",
            "करायचं", "येत", "दिवसांपासून", "होय", "मुलीच्या", "शिक्षणासाठी", "मिळते का", "आईला", "मिळू शकते का",
        )
        if any(m in raw for m in mr_markers):
            return "mr"
        return "hi"

    hinglish_markers = {"hai", "nahi", "paani", "pani", "bijli", "kachra", "mere", "ghar", "haan", "din", "se", "samasya", "mohalle", "chahiye", "milega", "kya", "mujhe"}
    tokens = set(re.findall(r"[a-z]+", low))
    if len(tokens & hinglish_markers) >= 2:
        return "hinglish"

    if hinted_lang and hinted_lang in {"en", "hi", "mr", "hinglish"}:
        if len(tokens) <= 2 and current_lang in {"hi", "mr", "hinglish"}:
            return current_lang
        return hinted_lang

    return current_lang or "en"


def _extract_grievance_entities(transcript: str, state: StructuredGrievance) -> StructuredGrievance:
    low = transcript.lower()
    if state.intent == "general_grievance":
        words = set(re.findall(r"[\w\u0900-\u097F]+", low))
        for intent, dept, svc, kws in _CATEGORY_RULES:
            if any((k in words) if len(k) <= 4 else (k in low) for k in kws):
                state.intent = intent
                state.department = dept
                state.service = svc
                break

    ward_match = re.search(r"(?:ward|वार्ड|प्रभाग)\s*(?:no\.?|number|क्रमांक)?\s*(\d+[a-zA-Z]?)", transcript, re.IGNORECASE)
    if ward_match:
        state.location.ward = f"Ward {ward_match.group(1)}"

    loc_match = re.search(r"(?:in|at|near|locality|sector|area|nagar|colony)\s+([A-Za-z0-9\s\-]{3,35})", transcript, re.IGNORECASE)
    if loc_match and not state.location.locality:
        cand = loc_match.group(1).strip(" .,")
        if not cand.lower().startswith("ward"):
            state.location.locality = cand

    dur_match = re.search(r"(\d+\s*(?:days?|hours?|weeks?|months?|दिन|दिवस|घंटे|तास))", transcript, re.IGNORECASE)
    if dur_match:
        state.duration = dur_match.group(1).strip()

    if any(w in low for w in ("entire locality", "whole locality", "whole area", "entire area", "पूरी कॉलोनी", "संपूर्ण परिसर")):
        state.affected_area = "entire_locality"

    if any(w in low for w in ("fire", "flood", "electrocution", "ambulance", "emergency", "आग", "बाढ़")):
        state.urgency = "CRITICAL"
    elif any(w in low for w in ("3 days", "three days", "week", "no water", "no power", "hospital")):
        state.urgency = "HIGH"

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
            "confirm_summary": "Thank you. Your {service} complaint for {loc}{dur} is ready for registration. Shall I register this complaint?",
            "registered": (
                "Your grievance has been successfully registered. Your ticket number is {ticket}. "
                "It has been forwarded to {dept}. {deadline_phrase}"
            ),
            "confirm_end": "Your grievance has not been registered yet. Would you like to end the session anyway?",
            "ended": "Thank you for contacting Digital Democracy AI. Your session has been saved. Goodbye.",
            "followup": "Your ticket {ticket} is active with {dept} (status: {status}). Do you have any other questions?",
            "no_verified_scheme": "I could not find an active verified government scheme matching that query in our official registry. Please check myscheme.gov.in for the latest listings.",
            "payment_delay": "This sounds like a delayed benefit or application status issue. Please share the scheme name if not mentioned. You can check status on the official portal, or say 'register complaint' if you want me to lodge a grievance.",
        },
        "hi": {
            "ask_issue": "कृपया अपनी समस्या या शिकायत विस्तार से बताएं।",
            "ask_location": "मैं समझ गया। कृपया बताएं यह समस्या किस वार्ड या इलाके में है?",
            "confirm_summary": "धन्यवाद। {loc}{dur} से संबंधित आपकी {service} शिकायत दर्ज करने के लिए तैयार है। क्या मैं इसे दर्ज कर दूँ?",
            "registered": (
                "आपकी शिकायत सफलतापूर्वक दर्ज कर ली गई है। आपका टिकट नंबर {ticket} है। "
                "आपकी शिकायत {dept} विभाग को भेज दी गई है। {deadline_phrase}"
            ),
            "confirm_end": "आपकी शिकायत अभी दर्ज नहीं हुई है। क्या आप वाकई बातचीत बंद करना चाहते हैं?",
            "ended": "डिजिटल डेमोक्रेसी एआई से संपर्क करने के लिए धन्यवाद। आपका सत्र सुरक्षित कर लिया गया है। नमस्ते।",
            "followup": "आपका टिकट {ticket} ({dept}) सक्रिय है। क्या आप कुछ और पूछना चाहते हैं?",
            "no_verified_scheme": "आधिकारिक रजिस्ट्री में इस विषय से जुड़ी कोई सत्यापित सक्रिय योजना नहीं मिली। कृपया नवीनतम जानकारी के लिए myscheme.gov.in देखें।",
            "payment_delay": "यह भुगतान देरी या आवेदन स्थिति की समस्या लगती है। कृपया योजना का नाम बताएं। आप आधिकारिक पोर्टल पर स्थिति देख सकते हैं या शिकायत दर्ज करने के लिए कह सकते हैं।",
        },
        "mr": {
            "ask_issue": "कृपया तुमची तक्रार सविस्तर सांगा.",
            "ask_location": "समजले. ही समस्या कोणत्या वॉर्ड किंवा परिसरात आहे?",
            "confirm_summary": "धन्यवाद. {loc}{dur} मधील तुमची {service} तक्रार नोंदणीसाठी तयार आहे. मी ही तक्रार नोंदवू का?",
            "registered": (
                "आपली तक्रार यशस्वीरीत्या नोंदवली आहे। आपला तिकीट क्रमांक {ticket} आहे। "
                "आपली तक्रार {dept} विभागाकडे पाठवली आहे। {deadline_phrase}"
            ),
            "confirm_end": "तुमची तक्रार अद्याप नोंदवली गेली नाही. तुम्हाला संभाषण बंद करायचे आहे का?",
            "ended": "डिजिटल डेमोक्रसी एआयशी संपर्क साधल्याबद्दल धन्यवाद. तुमचे सत्र जतन केले आहे.",
            "followup": "तुमचा तिकीट क्रमांक {ticket} ({dept}) सक्रिय आहे. आणखी काही प्रश्न आहेत का?",
            "no_verified_scheme": "अधिकृत नोंदणीत या प्रश्नाशी जुळणारी सक्रिय योजना सापडली नाही. कृपया अद्ययावत माहितीसाठी myscheme.gov.in पहा.",
            "payment_delay": "ही लाभाची रक्कम उशिरा मिळण्याची किंवा अर्जाच्या स्थितीची समस्या दिसते. कृपया योजनेचे नाव सांगा; तक्रार नोंदवायची असल्यास मला सांगा.",
        },
        "hinglish": {
            "ask_issue": "Kripya apni samasya ya complaint detail mein batayein.",
            "ask_location": "Samajh gaya. Yeh samasya kis ward ya locality mein hai?",
            "confirm_summary": "Dhanyavaad. {loc}{dur} ki aapki {service} complaint register karne ke liye ready hai. Kya main ise register kar doon?",
            "registered": (
                "Aapki complaint register ho gayi hai. Aapka ticket number {ticket} hai. "
                "Ise {dept} ko bhej diya gaya hai. {deadline_phrase}"
            ),
            "confirm_end": "Aapki complaint abhi register nahi hui hai. Kya aap session band karna chahte hain?",
            "ended": "Digital Democracy AI se sampark karne ke liye dhanyavaad. Session save ho gaya hai.",
            "followup": "Aapka ticket {ticket} ({dept}) active hai. Kya aap kuch aur poochna chahte hain?",
            "no_verified_scheme": "Official registry mein is query ke liye koi verified active scheme nahi mili. Kripya myscheme.gov.in check karein.",
            "payment_delay": "Yeh payment delay ya application status ki samasya lagti hai. Kripya scheme ka naam batayein, ya complaint register karne ke liye bolein.",
        },
    }
    lang_map = templates.get(lang, templates["en"])
    return lang_map.get(key, templates["en"][key]).format(**kwargs)


def _format_scheme_response(
    *,
    lang: str,
    schemes: list[dict[str, Any]],
    assessments: list[dict[str, Any]],
    follow_up_q: Optional[str],
    intents: list[str],
) -> str:
    if not schemes:
        return _localized_reply(lang, "no_verified_scheme")

    top = schemes[0]
    assess = assessments[0] if assessments else {}
    name = top["official_name"]
    benefits = top.get("benefit_amount") or top.get("benefits")
    portal = top.get("application_url") or top.get("official_source_url")
    docs = ", ".join((top.get("required_documents") or [])[:4])
    status = assess.get("status", "More information required")

    if CitizenIntent.SCHEME_DOCUMENTATION.value in intents:
        base = f"{name}: Required documents include {docs}. Apply via {portal} (Source: {top['official_source_url']})."
    elif CitizenIntent.SCHEME_APPLICATION_GUIDANCE.value in intents:
        base = f"{name}: {top['application_procedure']} Official portal: {portal}."
    else:
        base = (
            f"Relevant scheme: {name} ({top['government_level'].title()}, {top['department']}). "
            f"Benefits: {benefits}. Status: {status}. Official portal: {portal}."
        )

    if follow_up_q:
        return f"{base} {follow_up_q}"
    return base


def _try_groq_grounded_reply(
    *,
    transcript: str,
    history: list[ConversationMessage],
    ctx: SessionContext,
    grievance_state: StructuredGrievance,
    lang: str,
    grounded_instruction: str,
) -> Optional[str]:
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
        scheme_facts = [
            {
                "official_name": s["official_name"],
                "department": s["department"],
                "benefits": s.get("benefit_amount") or s.get("benefits"),
                "required_documents": s.get("required_documents"),
                "application_url": s.get("application_url"),
                "official_source_url": s.get("official_source_url"),
                "last_verified_at": s.get("last_verified_at"),
            }
            for s in ctx.scheme_candidates[:2]
        ]
        prompt = (
            f"You are AWAAZ, a polite Government of India & Maharashtra citizen assistance voice agent.\n"
            f"Respond ONLY in {lang_label}. Keep it concise (2-3 spoken sentences).\n"
            f"STRICT RULES:\n"
            f"- NEVER invent scheme names, amounts, documents, URLs, or ticket numbers.\n"
            f"- Use ONLY the grounded facts below.\n"
            f"- NEVER repeat generic greetings or re-ask answered questions.\n\n"
            f"Active Intents: {ctx.detected_intents}\n"
            f"Grounded Schemes: {json.dumps(scheme_facts, ensure_ascii=False)}\n"
            f"Grievance State: {grievance_state.model_dump_json()}\n"
            f"History:\n{hist_text}\n"
            f"Citizen said: {transcript}\n"
            f"Required response content to communicate accurately: {grounded_instruction}"
        )
        model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
        }
        if "gpt-oss" in model.lower():
            kwargs["max_completion_tokens"] = 450
            kwargs["reasoning_effort"] = "low"
        else:
            kwargs["max_tokens"] = 220

        resp = client.chat.completions.create(**kwargs)
        out = (resp.choices[0].message.content or "").strip()
        return out or None
    except Exception as exc:
        logger.warning("Groq grounded phrasing fallback (%s): %s", type(exc).__name__, exc)
        return None


def _upsert_citizen_profile(db: Session, citizen_id: Optional[str], p: CitizenProfileState) -> None:
    if not citizen_id:
        return
    row = db.query(CitizenProfile).filter(CitizenProfile.citizen_id == citizen_id).first()
    if not row:
        row = CitizenProfile(citizen_id=citizen_id)
        db.add(row)
    if p.state:
        row.state = p.state
    if p.district:
        row.district = p.district
    if p.age is not None:
        row.age = p.age
    if p.occupation:
        row.occupation = p.occupation
    if p.education:
        row.education = p.education
    if p.income_range:
        row.income_range = p.income_range
    if p.is_farmer is not None:
        row.is_farmer = p.is_farmer
    if p.gender:
        row.gender = p.gender


def create_session(
    db: Session,
    *,
    citizen_id: Optional[str] = None,
    language: str = "en",
    channel: str = "voice",
    resume_ticket_number: Optional[str] = None,
) -> VoiceSession:
    seed_departments(db)
    seed_official_sources_and_schemes(db)
    session_id = str(uuid4())
    g_state = StructuredGrievance(session_id=session_id)
    ctx = SessionContext(session_id=session_id)
    prev_grievance_id: Optional[int] = None
    summary: Optional[str] = None

    if resume_ticket_number:
        prev = db.query(Grievance).filter(Grievance.ticket_number == resume_ticket_number.strip()).first()
        if not prev:
            raise HTTPException(status_code=404, detail=f"Previous grievance ticket {resume_ticket_number} not found")
        prev_grievance_id = prev.id
        g_state.intent = prev.category
        g_state.department = prev.department_id or "DEPT_GENERAL_001"
        g_state.location.ward = prev.ward
        g_state.location.locality = prev.location
        g_state.duration = prev.duration
        g_state.urgency = prev.urgency
        g_state.issue_summary = prev.description
        g_state.missing_information = []
        g_state.conversation_status = "completed"
        g_state.submission_status = "submitted"
        g_state.ticket_number = prev.ticket_number
        ctx.ticket_references.append(prev.ticket_number)
        ctx.active_workflow = "grievance"
        summary = f"Resumed context from ticket {prev.ticket_number}: {prev.description}"

    sess = VoiceSession(
        id=session_id,
        citizen_id=citizen_id,
        status=SessionState.CREATED.value,
        language=language,
        channel=channel,
        summary=summary,
        grievance_state_json=g_state.model_dump_json(),
        session_context_json=ctx.model_dump_json(),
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

    sess.status = SessionState.LISTENING.value
    if not sess.started_at:
        sess.started_at = datetime.utcnow()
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

    g_state = StructuredGrievance(**json.loads(sess.grievance_state_json or json.dumps({"session_id": session_id})))
    ctx = SessionContext(**json.loads(sess.session_context_json or json.dumps({"session_id": session_id})))

    history = db.query(ConversationMessage).filter(ConversationMessage.session_id == session_id).order_by(ConversationMessage.turn_number.asc()).all()
    next_turn = (history[-1].turn_number + 1) if history else 1

    low = clean_text.lower().strip(" .!?")
    is_stop = any(p == low or p in low for p in _STOP_PHRASES)
    is_confirm = any(p == low or p in re.findall(r"[\w\u0900-\u097F]+", low) for p in _CONFIRM_PHRASES)
    is_neg = any(p == low or p in re.findall(r"[\w\u0900-\u097F]+", low) for p in ("no", "nope", "cancel", "nah", "nahi", "नाही", "नहीं"))

    # Extract profile attributes progressively
    ctx.citizen_profile = extract_profile_from_text(clean_text, ctx.citizen_profile)
    _upsert_citizen_profile(db, sess.citizen_id, ctx.citizen_profile)

    intents = classify_intents(clean_text, ctx, g_state)
    ctx.detected_intents = intents
    ctx.active_intent = intents[0]

    has_scheme_intent = any(i.startswith("SCHEME_") for i in intents)
    has_grievance_intent = any(i in {CitizenIntent.PUBLIC_GRIEVANCE.value, CitizenIntent.SERVICE_REQUEST.value} for i in intents)
    has_payment_or_reject = any(i in {CitizenIntent.SCHEME_PAYMENT_DELAY.value, CitizenIntent.SCHEME_REJECTION.value} for i in intents)

    if is_stop:
        if g_state.submission_status != "submitted" and g_state.issue_summary and g_state.conversation_status != "confirming_end":
            g_state.conversation_status = "confirming_end"
            reply = _localized_reply(lang, "confirm_end")
            sess.status = SessionState.WAITING_FOR_INPUT.value
        else:
            g_state.conversation_status = "ended"
            reply = _localized_reply(lang, "ended")
            sess.status = SessionState.COMPLETED.value
            sess.ended_at = datetime.utcnow()
    elif g_state.conversation_status == "confirming_end" and is_confirm:
        g_state.conversation_status = "ended"
        reply = _localized_reply(lang, "ended")
        sess.status = SessionState.COMPLETED.value
        sess.ended_at = datetime.utcnow()
    elif g_state.conversation_status == "awaiting_confirmation" and is_neg:
        g_state.conversation_status = "cancelled"
        g_state.submission_status = "cancelled"
        reply = {
            "hi": "शिकायत पंजीकरण रद्द कर दिया गया है। क्या मैं आपकी कोई और सहायता कर सकता हूँ?",
            "mr": "तक्रार नोंदणी रद्द केली आहे. मी तुम्हाला आणखी काही मदत करू शकतो का?",
            "hinglish": "Complaint registration cancel kar diya gaya hai. Kya main aapki koi aur madad kar sakta hoon?",
            "en": "Ticket creation has been cancelled. Is there anything else I can help you with?",
        }.get(lang, "Ticket creation has been cancelled. Is there anything else I can help you with?")
        sess.status = SessionState.LISTENING.value
    elif g_state.submission_status == "submitted" and g_state.ticket_number and not has_scheme_intent:
        # Never re-enter AWAITING_CONFIRMATION after a ticket has been created
        g_state.conversation_status = "registered"
        dept_name = DEPT_MAPPING.get(g_state.department, {}).get("name", g_state.department)
        reply = _localized_reply(lang, "followup", ticket=g_state.ticket_number, dept=dept_name, status="SUBMITTED")
    elif g_state.conversation_status == "awaiting_confirmation" and is_confirm and not has_scheme_intent:
        router = SmartRouter(sarvam_api_key=os.getenv("SARVAM_API_KEY"), use_mock=True)
        routing_res = asyncio.run(
            router.process(
                VoiceInput(
                    session_id=session_id,
                    caller_metadata={"phone": sess.citizen_id or "voice-citizen", "location": g_state.location.locality or g_state.location.ward or ""},
                    transcript=g_state.issue_summary or clean_text,
                    language_code=lang,
                    stt_confidence=0.95,
                )
            )
        )
        dept_code = routing_res.routing_data.dept_id or g_state.department
        if dept_code not in DEPT_MAPPING:
            dept_code = g_state.department
        g_state.department = dept_code
        dept_name = DEPT_MAPPING.get(dept_code, {}).get("name", dept_code)

        existing_g = db.query(Grievance).filter(Grievance.session_id == session_id).first()
        if existing_g:
            ticket_row = existing_g
        else:
            ticket_num = _generate_unique_ticket_number(db, dept_code)
            ticket_row = Grievance(
                ticket_number=ticket_num,
                citizen_id=sess.citizen_id,
                session_id=session_id,
                category=g_state.intent,
                description=g_state.issue_summary or clean_text,
                location=g_state.location.locality,
                ward=g_state.location.ward,
                duration=g_state.duration,
                urgency=g_state.urgency,
                department_id=dept_code,
                routing_status="ROUTED",
                routing_confidence=routing_res.confidence,
                routing_reason=f"SmartRouter:{routing_res.issue_category}",
                routed_at=datetime.utcnow(),
                submission_status="SUBMITTED",
            )
            db.add(ticket_row)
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

        g_state.ticket_number = ticket_row.ticket_number
        g_state.submission_status = "submitted"
        g_state.conversation_status = "registered"
        if ticket_row.ticket_number not in ctx.ticket_references:
            ctx.ticket_references.append(ticket_row.ticket_number)

        from datetime import timedelta

        sla_days = {
            "DEPT_WATER_001": 3,
            "DEPT_ELEC_001": 2,
            "DEPT_SAN_001": 2,
            "DEPT_ROADS_001": 7,
            "DEPT_FOOD_001": 5,
            "DEPT_SOC_001": 7,
            "DEPT_HOUS_001": 10,
            "DEPT_AGRI_001": 7,
        }.get(dept_code, 5)
        est_date_str = (datetime.utcnow() + timedelta(days=sla_days)).strftime("%d %B %Y")

        deadline_phrase = {
            "hi": f"अनुमानित समाधान तिथि {est_date_str} है। क्या मैं आपकी कोई और सहायता कर सकता हूँ?",
            "mr": f"अंदाजित निवारण तारीख {est_date_str} आहे. मी तुम्हाला आणखी काही मदत करू शकतो का?",
            "hinglish": f"Estimated resolution date {est_date_str} hai. Kya main aapki koi aur madad kar sakta hoon?",
            "en": f"The estimated resolution date is {est_date_str}. Is there anything else I can help you with?",
        }.get(lang, f"The estimated resolution date is {est_date_str}. Is there anything else I can help you with?")
        reply = _localized_reply(
            lang,
            "registered",
            ticket=ticket_row.ticket_number,
            dept=dept_name,
            deadline_phrase=deadline_phrase,
        )
        sess.status = SessionState.LISTENING.value
        _log_event(
            db,
            session_id,
            "GRIEVANCE_REGISTERED",
            {
                "ticket_number": ticket_row.ticket_number,
                "department": dept_code,
                "estimated_resolution_date": est_date_str,
            },
        )

        # Multilingual SMS notification (never rolls back ticket, never sends to SIP extension)
        try:
            from app.services.sms_service import dispatch_multilingual_ticket_sms, is_valid_mobile_number

            mobile_target = sess.citizen_id if is_valid_mobile_number(sess.citizen_id) else None
            sms_res = dispatch_multilingual_ticket_sms(
                db,
                mobile_number=mobile_target,
                ticket_id=ticket_row.ticket_number,
                session_id=session_id,
                language=lang,
                summary=g_state.issue_summary or ticket_row.description,
                department=dept_name,
                expected_resolution_date=est_date_str,
            )
            _log_event(db, session_id, "SMS_NOTIFICATION", sms_res)
        except Exception:
            pass
    else:
        reply_parts: list[str] = []

        # 1. Scheme Discovery / Eligibility / Payment-Delay Workflow
        if has_scheme_intent or has_payment_or_reject:
            ctx.active_workflow = "mixed" if has_grievance_intent else "scheme"
            if "scheme" not in ctx.workflow_history:
                ctx.workflow_history.append("scheme")

            if has_payment_or_reject:
                # Retrieve any matching scheme if named, and offer grievance workflow
                retrieved = retrieve_schemes(db, query=clean_text, state=ctx.citizen_profile.state or "Maharashtra", limit=3)
                if retrieved:
                    ctx.scheme_candidates = retrieved
                reply_parts.append(_localized_reply(lang, "payment_delay"))
            else:
                # Retrieve schemes if new discovery query or none cached yet
                if CitizenIntent.SCHEME_DISCOVERY.value in intents or not ctx.scheme_candidates:
                    retrieved = retrieve_schemes(db, query=clean_text, state=ctx.citizen_profile.state or "Maharashtra", limit=3)
                    ctx.scheme_candidates = retrieved

                assessments = [check_scheme_eligibility(s, ctx.citizen_profile) for s in ctx.scheme_candidates]
                ctx.scheme_eligibility_state = assessments

                follow_up_q: Optional[str] = None
                if assessments and assessments[0].get("missing_attributes"):
                    next_attr = assessments[0]["missing_attributes"][0]
                    ctx.pending_questions = [next_attr]
                    follow_up_q = next_eligibility_question(lang, next_attr, [s["official_name"] for s in ctx.scheme_candidates])
                else:
                    ctx.pending_questions = []

                reply_parts.append(
                    _format_scheme_response(
                        lang=lang,
                        schemes=ctx.scheme_candidates,
                        assessments=assessments,
                        follow_up_q=follow_up_q,
                        intents=intents,
                    )
                )

        # 2. Public Grievance Workflow (independent state; never re-ask confirmation once submitted)
        if has_grievance_intent and g_state.submission_status != "submitted":
            ctx.active_workflow = "mixed" if has_scheme_intent else "grievance"
            if "grievance" not in ctx.workflow_history:
                ctx.workflow_history.append("grievance")

            g_state = _extract_grievance_entities(clean_text, g_state)
            if "issue_summary" in g_state.missing_information:
                g_state.conversation_status = "collecting_information"
                reply_parts.append(_localized_reply(lang, "ask_issue"))
            elif "location" in g_state.missing_information:
                g_state.conversation_status = "collecting_information"
                reply_parts.append(_localized_reply(lang, "ask_location"))
            else:
                g_state.conversation_status = "awaiting_confirmation"
                loc_str = g_state.location.ward or g_state.location.locality or "your area"
                dur_str = f" ({g_state.duration})" if g_state.duration else ""
                reply_parts.append(_localized_reply(lang, "confirm_summary", service=g_state.service.replace("_", " "), loc=loc_str, dur=dur_str))

        # 3. Follow-up on already submitted ticket
        if not reply_parts and g_state.submission_status == "submitted" and g_state.ticket_number:
            dept_name = DEPT_MAPPING.get(g_state.department, {}).get("name", g_state.department)
            reply_parts.append(_localized_reply(lang, "followup", ticket=g_state.ticket_number, dept=dept_name, status="SUBMITTED"))

        # 4. General conversation fallback
        if not reply_parts:
            reply_parts.append(_localized_reply(lang, "ask_issue"))

        grounded_instruction = " ".join(reply_parts)
        reply = (
            _try_groq_grounded_reply(
                transcript=clean_text,
                history=history,
                ctx=ctx,
                grievance_state=g_state,
                lang=lang,
                grounded_instruction=grounded_instruction,
            )
            if use_llm_phrasing
            else None
        ) or grounded_instruction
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
    sess.grievance_state_json = g_state.model_dump_json()
    sess.session_context_json = ctx.model_dump_json()
    sess.summary = g_state.issue_summary or (ctx.scheme_candidates[0]["official_name"] if ctx.scheme_candidates else sess.summary)
    _log_event(db, session_id, "TURN_PROCESSED", {"turn": next_turn, "language": lang, "intents": intents, "workflow": ctx.active_workflow})
    db.commit()
    db.refresh(sess)

    return {
        "session_id": sess.id,
        "session_status": sess.status,
        "turn_number": next_turn,
        "speaker_id": speaker_id,
        "detected_language": lang,
        "detected_intents": intents,
        "active_workflow": ctx.active_workflow,
        "transcript": clean_text,
        "response_text": reply,
        "scheme_candidates": ctx.scheme_candidates,
        "scheme_eligibility": ctx.scheme_eligibility_state,
        "grievance": g_state.model_dump(),
        "ticket_number": g_state.ticket_number,
        "sms_status": sms_res.get("status") if "sms_res" in locals() else None,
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
