"""Database-backed idempotency helpers for SMS, complaints, and webhooks."""

from __future__ import annotations

import hashlib
import json
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import IdempotencyRecord


def compute_request_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def get_idempotent_response(
    db: Session,
    *,
    idempotency_key: Optional[str],
    scope: str,
    payload: dict,
) -> Optional[dict]:
    """Return cached response dict if key exists and matches request hash; raise 409 on payload mismatch."""
    key = (idempotency_key or "").strip()
    if not key:
        return None

    scoped_key = f"{scope}:{key}"
    existing = db.query(IdempotencyRecord).filter(IdempotencyRecord.idempotency_key == scoped_key).first()
    if not existing:
        return None

    req_hash = compute_request_hash(payload)
    if existing.request_hash != req_hash:
        raise HTTPException(
            status_code=409,
            detail="Idempotency-Key already used with a different request payload",
        )
    return json.loads(existing.response_json)


def save_idempotent_response(
    db: Session,
    *,
    idempotency_key: Optional[str],
    scope: str,
    payload: dict,
    response_data: dict,
    status_code: int = 200,
) -> None:
    """Persist idempotency record safely under concurrent requests."""
    key = (idempotency_key or "").strip()
    if not key:
        return

    scoped_key = f"{scope}:{key}"
    record = IdempotencyRecord(
        idempotency_key=scoped_key,
        scope=scope,
        request_hash=compute_request_hash(payload),
        response_json=json.dumps(response_data, ensure_ascii=False, default=str),
        status_code=status_code,
    )
    try:
        db.add(record)
        db.commit()
    except IntegrityError:
        db.rollback()
