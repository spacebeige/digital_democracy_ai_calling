"""Authentication and user management routes."""

from __future__ import annotations

import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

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


@router.post("/bootstrap", status_code=201)
def bootstrap_admin(payload: BootstrapAdminRequest, request: Request) -> dict:
    """Create the initial ADMIN user only when the users table is completely empty."""
    db: Session = get_request_db(request)
    if db.query(User).count() > 0:
        raise HTTPException(status_code=403, detail="Bootstrap disabled: users already exist")

    bootstrap_secret = os.getenv("ADMIN_BOOTSTRAP_SECRET", "").strip()
    if bootstrap_secret:
        provided = request.headers.get("X-Bootstrap-Secret", "")
        if provided != bootstrap_secret:
            raise HTTPException(status_code=403, detail="Invalid bootstrap secret")

    admin = User(
        username=payload.username,
        hashed_password=hash_password(payload.password),
        role=Role.ADMIN.value,
        is_active=True,
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    return {"id": admin.id, "username": admin.username, "role": admin.role}
