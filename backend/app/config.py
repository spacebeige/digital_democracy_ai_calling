import os
import logging
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[1]
WORKSPACE_DIR = BASE_DIR.parent

# Prefer backend-local environment variables and allow overriding shell values.
load_dotenv(BASE_DIR / ".env", override=True)
# Workspace-level .env acts only as fallback.
load_dotenv(WORKSPACE_DIR / ".env", override=False)

logger = logging.getLogger(__name__)

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
STT_API = os.getenv("STT_API", "http://localhost:9000")
TTS_API = os.getenv("TTS_API", "http://localhost:9001")
LLM_API = os.getenv("LLM_API", "http://localhost:9002")

# ─────────────────────────────────────────────────────────────────────
# Layer 3: NLP + Sarvam API Configuration
# ─────────────────────────────────────────────────────────────────────

# IMPORTANT: Never hardcode API keys. Always use environment variables.
# Set in .env or export before running:
#   export SARVAM_API_KEY="sk_your_key_here"
#   (Keep this key secret in .env, never commit or share!)

SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", None)

# Warn if API key is not set (will use mock/dev mode)
if not SARVAM_API_KEY:
    logger.warning(
        "SARVAM_API_KEY not set. NLP classifier will use mock mode. "
        "Set SARVAM_API_KEY environment variable for production."
    )

SARVAM_API_ENDPOINT = os.getenv(
    "SARVAM_API_ENDPOINT", 
    "https://api.sarvam.ai/v1/chat/completions"
)
SARVAM_TIMEOUT = float(os.getenv("SARVAM_TIMEOUT", "10.0"))
SARVAM_MAX_RETRIES = int(os.getenv("SARVAM_MAX_RETRIES", "3"))

# NLP Classifier mode (use mock for dev/testing, real for production)
USE_MOCK_NLP = os.getenv("USE_MOCK_NLP", "false").lower() in ("true", "1", "yes")
if USE_MOCK_NLP:
    logger.info("NLP Classifier running in MOCK mode (for development)")
else:
    logger.info("NLP Classifier running in PRODUCTION mode")


def _as_bool(value: str, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER", "")
TWILIO_PUBLIC_BASE_URL = os.getenv("TWILIO_PUBLIC_BASE_URL", "")
SMS_DEFAULT_COUNTRY_CODE = os.getenv("SMS_DEFAULT_COUNTRY_CODE", "+91")
SMS_DRY_RUN = _as_bool(os.getenv("SMS_DRY_RUN", "false"))
SMS_MMS_FALLBACK_TO_TEXT = _as_bool(os.getenv("SMS_MMS_FALLBACK_TO_TEXT", "true"))
QR_IMAGE_DIR = Path(os.getenv("QR_IMAGE_DIR", str(BASE_DIR / "data" / "qr")))
USE_S3_FOR_QR = _as_bool(os.getenv("USE_S3_FOR_QR", "false"))
AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID", "")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY", "")
AWS_S3_BUCKET_NAME = os.getenv("AWS_S3_BUCKET_NAME", "")
AWS_S3_REGION = os.getenv("AWS_S3_REGION", "us-east-1")
AWS_S3_QR_PREFIX = os.getenv("AWS_S3_QR_PREFIX", "qr")
AWS_S3_PUBLIC_BASE_URL = os.getenv("AWS_S3_PUBLIC_BASE_URL", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROK_API_KEY = os.getenv("GROK_API_KEY", "")
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")

# ─────────────────────────────────────────────────────────────────────
# Security, Auth, Rate Limiting & Environment Posture
# ─────────────────────────────────────────────────────────────────────
ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()
IS_PRODUCTION = ENVIRONMENT == "production"
EXPOSE_DOCS = _as_bool(os.getenv("EXPOSE_DOCS", "false" if IS_PRODUCTION else "true"))

_RAW_JWT_SECRET = os.getenv("JWT_SECRET_KEY", "").strip()
if not _RAW_JWT_SECRET:
    if IS_PRODUCTION:
        raise RuntimeError("JWT_SECRET_KEY must be set when ENVIRONMENT=production")
    _RAW_JWT_SECRET = "dev-insecure-jwt-secret-change-in-production"
    logger.warning("JWT_SECRET_KEY not set; using ephemeral development fallback.")

JWT_SECRET_KEY = _RAW_JWT_SECRET
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
JWT_ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "60"))

RATE_LIMIT_ENABLED = _as_bool(os.getenv("RATE_LIMIT_ENABLED", "true"))
RATE_LIMIT_REQUESTS = int(os.getenv("RATE_LIMIT_REQUESTS", "60"))
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))

TWILIO_WEBHOOK_STRICT = _as_bool(
    os.getenv("TWILIO_WEBHOOK_STRICT", "true" if IS_PRODUCTION else "false")
)
TRUST_PROXY_HEADERS = _as_bool(os.getenv("TRUST_PROXY_HEADERS", "false"))
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000",
    ).split(",")
    if origin.strip()
]
CORS_ORIGIN_REGEX = os.getenv("CORS_ORIGIN_REGEX", r"https://[a-zA-Z0-9-]+\.pages\.dev").strip()


def get_integration_status() -> dict:
    """Return non-secret capability readiness flags for health/diagnostics."""
    twilio_ready = bool(TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER)
    s3_ready = bool(AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY and AWS_S3_BUCKET_NAME)
    return {
        "environment": ENVIRONMENT,
        "sarvam_nlp": "configured" if SARVAM_API_KEY and not USE_MOCK_NLP else "mock_mode",
        "groq_llm": "configured" if GROQ_API_KEY else "disabled",
        "grok_schemes": "configured" if GROK_API_KEY else "fallback_local",
        "elevenlabs_voice": "configured" if ELEVENLABS_API_KEY else "disabled",
        "twilio_sms": "dry_run" if SMS_DRY_RUN else ("configured" if twilio_ready else "disabled"),
        "s3_qr_storage": "configured" if (USE_S3_FOR_QR and s3_ready) else ("local_static" if not USE_S3_FOR_QR else "misconfigured"),
    }