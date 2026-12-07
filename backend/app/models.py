from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import relationship
from app.database import Base


class Complaint(Base):
    __tablename__ = "complaints"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String, index=True, nullable=True)
    phone_number = Column(String, index=True, nullable=True)
    issue = Column(Text)  # Changed to Text for longer complaints
    department = Column(String, index=True)
    status = Column(String, default="pending", index=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    
    # Enhanced fields
    language = Column(String, nullable=True)
    urgency = Column(String, nullable=True, index=True)  # CRITICAL, HIGH, MEDIUM, LOW
    urgency_score = Column(Float, nullable=True)
    emotion = Column(String, nullable=True)  # angry, frustrated, neutral, satisfied
    summary = Column(Text, nullable=True)
    category = Column(String, nullable=True)  # Water, Electricity, etc.
    state_code = Column(String, nullable=True)  # MH, DL, etc.
    vulgarity_detected = Column(Boolean, default=False)
    warning_count = Column(Integer, default=0)
    affected_area = Column(String, nullable=True)
    response_time = Column(String, nullable=True)  # e.g., "within 4 hours"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(128), unique=True, index=True, nullable=False)
    hashed_password = Column(String(256), nullable=False)
    role = Column(String(32), nullable=False, default="CITIZEN", index=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"

    id = Column(Integer, primary_key=True, index=True)
    idempotency_key = Column(String(256), unique=True, index=True, nullable=False)
    scope = Column(String(64), nullable=False, index=True)
    request_hash = Column(String(64), nullable=False)
    response_json = Column(Text, nullable=False)
    status_code = Column(Integer, nullable=False, default=200)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class SMSDeliveryRecord(Base):
    __tablename__ = "sms_delivery_records"

    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(String(128), index=True, nullable=False)
    session_id = Column(String(128), index=True, nullable=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id", ondelete="SET NULL"), nullable=True)
    to_number = Column(String(32), index=True, nullable=False)
    message_sid = Column(String(128), unique=True, index=True, nullable=True)
    status = Column(String(32), nullable=False, default="queued", index=True)
    error_code = Column(String(64), nullable=True)
    idempotency_key = Column(String(256), unique=True, index=True, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    id = Column(Integer, primary_key=True, index=True)
    provider = Column(String(32), nullable=False, default="twilio")
    event_sid = Column(String(256), unique=True, index=True, nullable=False)
    event_type = Column(String(32), nullable=False, index=True)
    status = Column(String(32), nullable=True)
    payload_json = Column(Text, nullable=True)
    processed_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class ConsentRecord(Base):
    __tablename__ = "consent_records"

    id = Column(Integer, primary_key=True, index=True)
    phone_number = Column(String(32), unique=True, index=True, nullable=False)
    opted_in = Column(Boolean, default=True, nullable=False)
    opted_out = Column(Boolean, default=False, nullable=False)
    opt_out_reason = Column(String(128), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(String(64), index=True, nullable=True)
    actor = Column(String(128), index=True, nullable=True)
    role = Column(String(32), nullable=True)
    action = Column(String(128), index=True, nullable=False)
    resource = Column(String(256), nullable=True)
    status_code = Column(Integer, nullable=True)
    details = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    __table_args__ = (
        Index("ix_audit_actor_created", "actor", "created_at"),
    )


class Department(Base):
    __tablename__ = "departments"

    id = Column(Integer, primary_key=True, index=True)
    department_name = Column(String(128), nullable=False)
    department_code = Column(String(64), unique=True, index=True, nullable=False)
    jurisdiction = Column(String(128), nullable=False, default="municipal")
    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class VoiceSession(Base):
    __tablename__ = "voice_sessions"

    id = Column(String(64), primary_key=True, index=True)
    citizen_id = Column(String(128), index=True, nullable=True)
    status = Column(String(32), nullable=False, default="CREATED", index=True)
    started_at = Column(DateTime, nullable=True)
    ended_at = Column(DateTime, nullable=True)
    language = Column(String(32), nullable=False, default="en")
    channel = Column(String(32), nullable=False, default="voice")
    summary = Column(Text, nullable=True)
    grievance_state_json = Column(Text, nullable=True)
    session_context_json = Column(Text, nullable=True)
    previous_grievance_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    messages = relationship(
        "ConversationMessage",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ConversationMessage.turn_number",
    )
    grievances = relationship("Grievance", back_populates="session")
    events = relationship(
        "SessionEvent",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="SessionEvent.timestamp",
    )


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(64), ForeignKey("voice_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    turn_number = Column(Integer, nullable=False)
    speaker = Column(String(32), nullable=False, default="CITIZEN")
    speaker_id = Column(String(64), nullable=False, default="SPEAKER_1")
    original_transcript = Column(Text, nullable=False)
    normalized_transcript = Column(Text, nullable=True)
    response_text = Column(Text, nullable=True)
    detected_language = Column(String(32), nullable=True)
    transcription_provider = Column(String(64), nullable=True)
    processing_status = Column(String(32), nullable=False, default="COMPLETED")
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    session = relationship("VoiceSession", back_populates="messages")

    __table_args__ = (
        Index("ix_conv_msg_session_turn", "session_id", "turn_number"),
    )


class Grievance(Base):
    __tablename__ = "grievances"

    id = Column(Integer, primary_key=True, index=True)
    ticket_number = Column(String(64), unique=True, index=True, nullable=False)
    citizen_id = Column(String(128), index=True, nullable=True)
    session_id = Column(String(64), ForeignKey("voice_sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    category = Column(String(64), nullable=False, index=True)
    description = Column(Text, nullable=False)
    location = Column(String(256), nullable=True)
    ward = Column(String(64), nullable=True)
    duration = Column(String(64), nullable=True)
    urgency = Column(String(32), nullable=False, default="MEDIUM", index=True)
    department_id = Column(String(64), ForeignKey("departments.department_code", ondelete="SET NULL"), nullable=True, index=True)
    routing_status = Column(String(32), nullable=False, default="ROUTED")
    routing_confidence = Column(Float, nullable=True)
    routing_reason = Column(String(256), nullable=True)
    routed_at = Column(DateTime, nullable=True)
    submission_status = Column(String(32), nullable=False, default="SUBMITTED", index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    session = relationship("VoiceSession", back_populates="grievances")


class SessionEvent(Base):
    __tablename__ = "session_events"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(64), ForeignKey("voice_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type = Column(String(64), nullable=False, index=True)
    event_data = Column(Text, nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    session = relationship("VoiceSession", back_populates="events")


class SchemeSourceRegistry(Base):
    __tablename__ = "scheme_source_registry"

    id = Column(Integer, primary_key=True, index=True)
    source_name = Column(String(128), nullable=False)
    source_url = Column(String(512), unique=True, nullable=False)
    source_type = Column(String(64), nullable=False, index=True)
    government_level = Column(String(32), nullable=False, default="central")
    state = Column(String(64), nullable=True, index=True)
    enabled = Column(Boolean, default=True, nullable=False)
    last_synced_at = Column(DateTime, nullable=True)
    last_status = Column(String(32), nullable=False, default="PENDING")
    last_error = Column(Text, nullable=True)
    content_hash = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class SchemeRegistry(Base):
    __tablename__ = "scheme_registry"

    id = Column(Integer, primary_key=True, index=True)
    scheme_id = Column(String(128), unique=True, index=True, nullable=False)
    official_name = Column(String(256), nullable=False, index=True)
    alternate_names = Column(Text, nullable=True)  # JSON list
    description = Column(Text, nullable=False)
    administering_ministry = Column(String(256), nullable=True)
    department = Column(String(256), nullable=True, index=True)
    government_level = Column(String(32), nullable=False, default="central", index=True)
    state = Column(String(64), nullable=True, index=True)
    district_scope = Column(String(128), nullable=True)
    beneficiary_categories = Column(Text, nullable=True)  # JSON list
    eligibility_criteria = Column(Text, nullable=False)  # JSON structured rules + summary
    income_requirements = Column(String(256), nullable=True)
    age_requirements = Column(String(128), nullable=True)
    gender_requirements = Column(String(64), nullable=True)
    education_requirements = Column(String(128), nullable=True)
    occupation_requirements = Column(String(128), nullable=True)
    benefits = Column(Text, nullable=False)
    benefit_amount = Column(String(128), nullable=True)
    application_procedure = Column(Text, nullable=False)
    required_documents = Column(Text, nullable=False)  # JSON list
    application_url = Column(String(512), nullable=False)
    official_source_url = Column(String(512), nullable=False)
    source_type = Column(String(64), nullable=False, default="myscheme")
    effective_from = Column(DateTime, nullable=True)
    effective_until = Column(DateTime, nullable=True)
    last_verified_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    source_status = Column(String(32), nullable=False, default="ACTIVE", index=True)
    version = Column(Integer, default=1, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    documents = relationship(
        "SchemeDocument",
        back_populates="scheme",
        cascade="all, delete-orphan",
    )


class SchemeDocument(Base):
    __tablename__ = "scheme_documents"

    id = Column(Integer, primary_key=True, index=True)
    scheme_id = Column(String(128), ForeignKey("scheme_registry.scheme_id", ondelete="CASCADE"), nullable=False, index=True)
    chunk_index = Column(Integer, nullable=False, default=0)
    chunk_text = Column(Text, nullable=False)
    content_hash = Column(String(64), nullable=False, index=True)
    embedding_json = Column(Text, nullable=True)  # JSON sparse/hashed semantic vector
    source_url = Column(String(512), nullable=False)
    version = Column(Integer, default=1, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    scheme = relationship("SchemeRegistry", back_populates="documents")


class CallbackRequest(Base):
    __tablename__ = "callback_requests"

    id = Column(Integer, primary_key=True, index=True)
    request_uuid = Column(String(64), unique=True, index=True, nullable=False)
    idempotency_key = Column(String(128), unique=True, index=True, nullable=False)
    citizen_id = Column(String(128), index=True, nullable=True)
    destination = Column(String(64), nullable=False)
    destination_type = Column(String(32), nullable=False, default="mobile_number")
    preferred_language = Column(String(16), nullable=False, default="en")
    reason = Column(Text, nullable=True)
    preferred_time = Column(String(64), nullable=True)
    consent_given = Column(Boolean, default=False, nullable=False)
    status = Column(String(32), nullable=False, default="PENDING", index=True)
    attempts = Column(Integer, default=0, nullable=False)
    max_attempts = Column(Integer, default=3, nullable=False)
    last_error = Column(Text, nullable=True)
    session_id = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class CitizenProfile(Base):
    __tablename__ = "citizen_profiles"

    id = Column(Integer, primary_key=True, index=True)
    citizen_id = Column(String(128), unique=True, index=True, nullable=False)
    state = Column(String(64), nullable=True)
    district = Column(String(128), nullable=True)
    age = Column(Integer, nullable=True)
    occupation = Column(String(128), nullable=True)
    education = Column(String(128), nullable=True)
    income_range = Column(String(128), nullable=True)
    employment_status = Column(String(64), nullable=True)
    is_farmer = Column(Boolean, nullable=True)
    beneficiary_category = Column(String(64), nullable=True)
    gender = Column(String(32), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)