"""Authentication and user management routes."""

from __future__ import annotations

import os
import threading
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import IS_PRODUCTION

from app.middleware.db_middleware import get_request_db
from app.models import User
from app.security import (
    AuthenticatedPrincipal,
    Role,
    create_access_token,
    get_current_user,
    hash_password,
    record_audit_event,
    require_roles,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=128)
    password: str = Field(..., min_length=6, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str


class CreateUserRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=128)
    password: str = Field(..., min_length=6, max_length=128)
    role: Role = Role.OPERATOR


class BootstrapAdminRequest(BaseModel):
    username: str = Field(default="admin", min_length=2, max_length=128)
    password: str = Field(..., min_length=8, max_length=128)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request) -> TokenResponse:
    db: Session = get_request_db(request)
    user: Optional[User] = db.query(User).filter(User.username == payload.username).first()
    if not user or not user.is_active or not verify_password(payload.password, user.hashed_password):
        record_audit_event(
            db,
            request_id=getattr(request.state, "request_id", None),
            actor=payload.username,
            role=None,
            action="AUTH_LOGIN_FAILED",
            resource="/auth/login",
            status_code=401,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    token = create_access_token(subject=user.username, role=user.role)
    record_audit_event(
        db,
        request_id=getattr(request.state, "request_id", None),
        actor=user.username,
        role=user.role,
        action="AUTH_LOGIN_SUCCESS",
        resource="/auth/login",
        status_code=200,
    )
    return TokenResponse(access_token=token, role=user.role, username=user.username)


@router.get("/me")
def get_me(principal: AuthenticatedPrincipal = Depends(get_current_user)) -> dict:
    return {
        "username": principal.username,
        "role": principal.role,
        "scopes": principal.scopes,
    }


@router.post("/users", status_code=201)
def create_user(
    payload: CreateUserRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN)),
) -> dict:
    db: Session = get_request_db(request)
    existing = db.query(User).filter(User.username == payload.username).first()
    if existing:
        raise HTTPException(status_code=409, detail="Username already exists")

    user = User(
        username=payload.username,
        hashed_password=hash_password(payload.password),
        role=payload.role.value,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    record_audit_event(
        db,
        request_id=getattr(request.state, "request_id", None),
        actor=principal.username,
        role=principal.role,
        action="USER_CREATED",
        resource=f"/auth/users/{user.id}",
        status_code=201,
        details=f"created role={user.role}",
    )
    return {"id": user.id, "username": user.username, "role": user.role, "is_active": user.is_active}


_bootstrap_lock = threading.Lock()


class UpdateUserRequest(BaseModel):
    role: Optional[Role] = None
    is_active: Optional[bool] = None


@router.get("/users")
def list_users(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    request: Request = None,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN)),
) -> dict:
    db: Session = get_request_db(request)
    total = db.query(User).count()
    rows = db.query(User).order_by(User.id.asc()).offset(skip).limit(limit).all()
    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": [
            {
                "id": u.id,
                "username": u.username,
                "role": u.role,
                "is_active": u.is_active,
                "created_at": u.created_at.isoformat() if u.created_at else None,
            }
            for u in rows
        ],
    }


@router.patch("/users/{user_id}")
def update_user(
    user_id: int,
    payload: UpdateUserRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.ADMIN)),
) -> dict:
    db: Session = get_request_db(request)
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if payload.role is not None:
        user.role = payload.role.value
    if payload.is_active is not None:
        if user.username == principal.username and not payload.is_active:
            raise HTTPException(status_code=400, detail="Cannot deactivate your own account")
        user.is_active = payload.is_active
    db.commit()
    db.refresh(user)
    record_audit_event(
        db,
        request_id=getattr(request.state, "request_id", None),
        actor=principal.username,
        role=principal.role,
        action="USER_UPDATED",
        resource=f"/auth/users/{user.id}",
        status_code=200,
        details=f"role={user.role} is_active={user.is_active}",
    )
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "is_active": user.is_active,
    }


@router.post("/bootstrap", status_code=201)
def bootstrap_admin(payload: BootstrapAdminRequest, request: Request) -> dict:
    """Create the initial ADMIN user only when the users table is completely empty."""
    bootstrap_secret = os.getenv("ADMIN_BOOTSTRAP_SECRET", "").strip()
    if IS_PRODUCTION and not bootstrap_secret:
        raise HTTPException(status_code=503, detail="ADMIN_BOOTSTRAP_SECRET must be set in production")
    if bootstrap_secret:
        provided = request.headers.get("X-Bootstrap-Secret", "")
        if provided != bootstrap_secret:
            raise HTTPException(status_code=403, detail="Invalid bootstrap secret")

    db: Session = get_request_db(request)
    with _bootstrap_lock:
        if db.query(User).count() > 0:
            raise HTTPException(status_code=403, detail="Bootstrap disabled: users already exist")

        admin = User(
            username=payload.username,
            hashed_password=hash_password(payload.password),
            role=Role.ADMIN.value,
            is_active=True,
        )
        try:
            db.add(admin)
            db.commit()
            db.refresh(admin)
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=403, detail="Bootstrap disabled: users already exist") from exc
    return {"id": admin.id, "username": admin.username, "role": admin.role}


class GoogleAuthRequest(BaseModel):
    id_token: str = Field(..., min_length=20)


class RegisterCitizenRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=128)
    password: str = Field(..., min_length=8, max_length=128)


@router.post("/register", response_model=TokenResponse, status_code=201)
def register_citizen(payload: RegisterCitizenRequest, request: Request) -> TokenResponse:
    """Public citizen self-registration (strictly Role.CITIZEN only)."""
    db: Session = get_request_db(request)
    uname = payload.username.strip()
    if db.query(User).filter(User.username == uname).first():
        raise HTTPException(status_code=409, detail="Username already exists")

    user = User(
        username=uname,
        hashed_password=hash_password(payload.password),
        role=Role.CITIZEN.value,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(subject=user.username, role=user.role)
    record_audit_event(
        db,
        request_id=getattr(request.state, "request_id", None),
        actor=user.username,
        role=user.role,
        action="AUTH_CITIZEN_REGISTERED",
        resource=f"/auth/users/{user.id}",
        status_code=201,
    )
    return TokenResponse(access_token=token, role=user.role, username=user.username)


@router.post("/google", response_model=TokenResponse)
def google_sign_in(payload: GoogleAuthRequest, request: Request) -> TokenResponse:
    """Verify Google OAuth ID token (when GOOGLE_CLIENT_ID is configured) and issue a CITIZEN JWT."""
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    if not client_id:
        raise HTTPException(status_code=503, detail="Google sign-in is not configured (GOOGLE_CLIENT_ID missing)")

    import httpx

    try:
        resp = httpx.get(
            "https://oauth2.googleapis.com/tokeninfo",
            params={"id_token": payload.id_token},
            timeout=5.0,
        )
        if resp.status_code != 200:
            raise HTTPException(status_code=401, detail="Invalid Google ID token")
        info = resp.json()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Google token verification unavailable: {exc}") from exc

    if info.get("aud") != client_id or info.get("email_verified") not in {"true", True}:
        raise HTTPException(status_code=401, detail="Google token audience or email verification failed")

    email = str(info.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(status_code=401, detail="Google token missing email")

    db: Session = get_request_db(request)
    user = db.query(User).filter(User.username == email).first()
    if not user:
        import secrets

        user = User(
            username=email,
            hashed_password=hash_password(secrets.token_urlsafe(24)),
            role=Role.CITIZEN.value,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    elif not user.is_active:
        raise HTTPException(status_code=401, detail="User account is deactivated")

    token = create_access_token(subject=user.username, role=user.role)
    record_audit_event(
        db,
        request_id=getattr(request.state, "request_id", None),
        actor=user.username,
        role=user.role,
        action="AUTH_GOOGLE_LOGIN_SUCCESS",
        resource="/auth/google",
        status_code=200,
    )
    return TokenResponse(access_token=token, role=user.role, username=user.username)
