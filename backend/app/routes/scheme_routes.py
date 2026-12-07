"""FastAPI routes for dynamic government scheme discovery, eligibility, and source sync."""

from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.middleware.db_middleware import get_request_db
from app.models import SchemeRegistry, SchemeSourceRegistry
from app.security import AuthenticatedPrincipal, Role, require_roles
from app.services.scheme_eligibility_service import CitizenProfileState, check_scheme_eligibility
from app.services.scheme_rag_service import (
    _serialize_scheme,
    retrieve_schemes,
    seed_official_sources_and_schemes,
    sync_official_sources,
)

router = APIRouter(prefix="/api/v1/schemes", tags=["schemes"])


class EligibilityCheckRequest(BaseModel):
    scheme_id: Optional[str] = None
    query: Optional[str] = None
    state: Optional[str] = None
    district: Optional[str] = None
    age: Optional[int] = Field(default=None, ge=0, le=120)
    occupation: Optional[str] = None
    education: Optional[str] = None
    annual_income: Optional[int] = Field(default=None, ge=0)
    is_farmer: Optional[bool] = None
    owns_pucca_house: Optional[bool] = None
    gender: Optional[str] = None


@router.get("/search")
def search_schemes(
    q: str = Query(..., min_length=2, description="Natural-language scheme query"),
    state: Optional[str] = Query(default="Maharashtra"),
    limit: int = Query(default=5, ge=1, le=20),
    include_outdated: bool = Query(default=False),
    request: Request = None,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST, Role.CITIZEN)
    ),
) -> dict:
    db: Session = get_request_db(request)
    results = retrieve_schemes(
        db,
        query=q,
        state=state,
        limit=limit,
        include_outdated=include_outdated,
    )
    return {"query": q, "state": state, "total": len(results), "schemes": results}


@router.get("/sources")
def list_scheme_sources(
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST)
    ),
) -> dict:
    db: Session = get_request_db(request)
    seed_official_sources_and_schemes(db)
    rows = db.query(SchemeSourceRegistry).order_by(SchemeSourceRegistry.id.asc()).all()
    return {
        "total": len(rows),
        "sources": [
            {
                "id": s.id,
                "source_name": s.source_name,
                "source_url": s.source_url,
                "source_type": s.source_type,
                "government_level": s.government_level,
                "state": s.state,
                "enabled": s.enabled,
                "last_synced_at": s.last_synced_at.isoformat() if s.last_synced_at else None,
                "last_status": s.last_status,
                "last_error": s.last_error,
            }
            for s in rows
        ],
    }


@router.post("/sync")
def sync_scheme_sources(
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN, Role.OPERATOR)),
) -> dict:
    db: Session = get_request_db(request)
    results = sync_official_sources(db)
    return {"synced_sources": len(results), "results": results}


@router.post("/eligibility/check")
def check_eligibility(
    payload: EligibilityCheckRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST, Role.CITIZEN)
    ),
) -> dict:
    db: Session = get_request_db(request)
    seed_official_sources_and_schemes(db)

    profile = CitizenProfileState(
        state=payload.state,
        district=payload.district,
        age=payload.age,
        occupation=payload.occupation,
        education=payload.education,
        annual_income=payload.annual_income,
        is_farmer=payload.is_farmer,
        owns_pucca_house=payload.owns_pucca_house,
        gender=payload.gender,
    )

    candidates: list[dict] = []
    if payload.scheme_id:
        row = db.query(SchemeRegistry).filter(SchemeRegistry.scheme_id == payload.scheme_id).first()
        if not row:
            raise HTTPException(status_code=404, detail="Scheme not found")
        candidates = [_serialize_scheme(row)]
    elif payload.query:
        candidates = retrieve_schemes(db, query=payload.query, state=payload.state or "Maharashtra", limit=3)
    else:
        raise HTTPException(status_code=400, detail="Provide either scheme_id or query")

    assessments = [check_scheme_eligibility(s, profile) for s in candidates]
    return {"profile": profile.model_dump(), "assessments": assessments}


@router.get("/{scheme_id}")
def get_scheme_detail(
    scheme_id: str,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST, Role.CITIZEN)
    ),
) -> dict:
    db: Session = get_request_db(request)
    seed_official_sources_and_schemes(db)
    row = db.query(SchemeRegistry).filter(SchemeRegistry.scheme_id == scheme_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Scheme not found")
    return _serialize_scheme(row)


@router.get("/{scheme_id}/documents")
def get_scheme_documents(
    scheme_id: str,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST, Role.CITIZEN)
    ),
) -> dict:
    db: Session = get_request_db(request)
    seed_official_sources_and_schemes(db)
    row = db.query(SchemeRegistry).filter(SchemeRegistry.scheme_id == scheme_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Scheme not found")
    return {
        "scheme_id": row.scheme_id,
        "official_name": row.official_name,
        "required_documents": json.loads(row.required_documents or "[]"),
        "official_source_url": row.official_source_url,
        "last_verified_at": row.last_verified_at.isoformat() if row.last_verified_at else None,
    }


@router.get("/{scheme_id}/application-guidance")
def get_scheme_application_guidance(
    scheme_id: str,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST, Role.CITIZEN)
    ),
) -> dict:
    db: Session = get_request_db(request)
    seed_official_sources_and_schemes(db)
    row = db.query(SchemeRegistry).filter(SchemeRegistry.scheme_id == scheme_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Scheme not found")
    return {
        "scheme_id": row.scheme_id,
        "official_name": row.official_name,
        "application_procedure": row.application_procedure,
        "application_url": row.application_url,
        "official_source_url": row.official_source_url,
        "source_status": row.source_status,
        "last_verified_at": row.last_verified_at.isoformat() if row.last_verified_at else None,
    }
