from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Text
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