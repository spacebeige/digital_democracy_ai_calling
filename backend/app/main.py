from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import CORS_ORIGIN_REGEX, CORS_ORIGINS, EXPOSE_DOCS, QR_IMAGE_DIR, get_integration_status
from app.database import Base, engine, verify_database_connection
from app.middleware.db_middleware import DatabaseSessionMiddleware
from app.middleware.observability_middleware import ObservabilityAndRateLimitMiddleware
from app.routes.analysis_routes import router as analysis_router
from app.routes.auth_routes import router as auth_router
from app.routes.callback_routes import router as callback_router
from app.routes.call_routes import router as call_router
from app.routes.complaint_routes import router as complaint_router
from app.routes.enhanced_grievance_routes import router as enhanced_router
from app.routes.enhanced_grievance_routes_db import router as enhanced_db_router
from app.routes.operations_routes import router as ops_router
from app.routes.router_routes import router as router_router
from app.routes.scheme_routes import router as scheme_router
from app.routes.sms_routes import router as sms_router
from app.routes.voice_session_routes import router as voice_session_router
from app.routes.voip_call_routes import router as voip_call_router
from app.security import Role, require_roles

app = FastAPI(
    title="Digital Democracy AI - Unified Voice & SMS Platform",
    docs_url="/docs" if EXPOSE_DOCS else None,
    redoc_url="/redoc" if EXPOSE_DOCS else None,
    openapi_url="/openapi.json" if EXPOSE_DOCS else None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=CORS_ORIGIN_REGEX or None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID", "X-Bootstrap-Secret"],
)
app.add_middleware(ObservabilityAndRateLimitMiddleware)
app.add_middleware(DatabaseSessionMiddleware)


@app.on_event("startup")
def startup() -> None:
    Base.metadata.create_all(bind=engine)
    # Safe additive column migration for existing voice_sessions tables
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "voice_sessions" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("voice_sessions")}
        if "session_context_json" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE voice_sessions ADD COLUMN session_context_json TEXT"))


@app.get("/")
def health_check():
    return {
        "status": "running",
        "version": "5.1.0-staging-hardened",
        "features": [
            "vulgarity_detection",
            "state_schemes_mapping",
            "enhanced_ai_summary",
            "urgency_detection",
            "multilingual_support_20_plus",
            "code_mixing_hinglish_tanglish",
            "database_persistence",
            "low_latency_caching",
            "ai_voice_calling",
            "twilio_sms_qr_dispatch",
            "jwt_rbac_security",
            "idempotency_and_opt_out",
        ],
        "integrations": get_integration_status(),
    }


@app.get("/health")
def system_health():
    db_ok = True
    try:
        verify_database_connection()
    except Exception:
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "integrations": get_integration_status(),
    }


@app.get(
    "/db-health",
    dependencies=[Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST))],
)
def db_health_check():
    verify_database_connection()
    return {"status": "ok"}


app.include_router(auth_router)
app.include_router(
    complaint_router,
    prefix="/complaints",
    dependencies=[Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.CITIZEN))],
)
app.include_router(
    call_router,
    prefix="/calls",
    dependencies=[Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.CITIZEN))],
)
app.include_router(
    router_router,
    dependencies=[Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST))],
)
app.include_router(
    analysis_router,
    dependencies=[Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST))],
)
app.include_router(
    enhanced_db_router,
    dependencies=[Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST, Role.CITIZEN))],
)
app.include_router(
    enhanced_router,
    dependencies=[Depends(require_roles(Role.ADMIN, Role.OPERATOR, Role.ANALYST, Role.CITIZEN))],
)
app.include_router(sms_router, prefix="/sms")
app.include_router(ops_router)
app.include_router(voice_session_router)
app.include_router(scheme_router)
app.include_router(voip_call_router)
app.include_router(callback_router)

QR_IMAGE_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/public/qr", StaticFiles(directory=str(QR_IMAGE_DIR)), name="qr_public")
