"""Independent provider activation and live-connectivity validator.

Never prints or returns secret values. Uses harmless test prompts and
transactional rollbacks/cleanup for temporary test records.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any

import httpx


def _result(
    provider: str,
    credentials: str,
    authentication: str,
    real_api_test: str,
    status: str,
    detail: str = "",
    latency_ms: float | None = None,
) -> dict[str, Any]:
    return {
        "provider": provider,
        "credentials": credentials,
        "authentication": authentication,
        "real_api_test": real_api_test,
        "status": status,
        "detail": detail,
        "latency_ms": round(latency_ms, 2) if latency_ms is not None else None,
    }


def validate_neondb() -> dict[str, Any]:
    db_url = os.getenv("DATABASE_URL", "").strip()
    if not db_url:
        return _result("NeonDB / PostgreSQL", "MISSING", "N/A", "NOT_RUN", "NOT CONFIGURED")

    start = time.perf_counter()
    try:
        from sqlalchemy import inspect, text
        from app.database import Base, engine, is_neon_database_url
        from app.models import AuditLog

        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            ssl_info = ""
            if db_url.startswith("postgresql"):
                try:
                    ssl_row = conn.execute(text("SHOW ssl")).scalar()
                    ssl_info = f"ssl={ssl_row}"
                except Exception:
                    ssl_info = "ssl=managed"

        # Ensure all V5.1 tables exist non-destructively
        Base.metadata.create_all(bind=engine)
        inspector = inspect(engine)
        tables = sorted(inspector.get_table_names())
        required = {
            "complaints",
            "users",
            "idempotency_records",
            "sms_delivery_records",
            "webhook_events",
            "consent_records",
            "audit_logs",
        }
        missing_tables = sorted(required - set(tables))

        # Transaction rollback test (no permanent row left behind)
        with engine.begin() as conn:
            trans = conn.begin_nested()
            conn.execute(
                AuditLog.__table__.insert().values(
                    action="PROVIDER_VALIDATION_ROLLBACK_TEST",
                    resource="/internal/validate",
                    status_code=200,
                )
            )
            trans.rollback()

        latency = (time.perf_counter() - start) * 1000
        if missing_tables:
            return _result(
                "NeonDB / PostgreSQL",
                "SET",
                "PASS",
                "PARTIAL",
                "FAIL",
                f"Missing tables: {missing_tables}",
                latency,
            )
        return _result(
            "NeonDB / PostgreSQL",
            "SET",
            "PASS",
            "PASS",
            "PASS",
            f"neon={is_neon_database_url(db_url)} {ssl_info} tables={len(tables)}",
            latency,
        )
    except Exception as exc:
        return _result(
            "NeonDB / PostgreSQL",
            "SET",
            "FAIL",
            "FAIL",
            "FAIL",
            f"{type(exc).__name__}: {str(exc)[:160]}",
            (time.perf_counter() - start) * 1000,
        )


def validate_groq() -> dict[str, Any]:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b").strip()
    if not api_key:
        return _result("Groq", "MISSING", "N/A", "NOT_RUN", "NOT CONFIGURED")

    start = time.perf_counter()
    try:
        from groq import Groq

        client = Groq(api_key=api_key, timeout=15.0)
        r1 = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": "Reply with exactly: GROQ_OK"}],
            max_completion_tokens=64,
            temperature=0.0,
        )
        text_out = (r1.choices[0].message.content or "").strip()

        r2 = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "user",
                    "content": 'Return JSON only: {"status":"ok","model_verified":true}',
                }
            ],
            response_format={"type": "json_object"},
            max_completion_tokens=128,
            temperature=0.0,
        )
        parsed = json.loads(r2.choices[0].message.content or "{}")
        latency = (time.perf_counter() - start) * 1000
        if parsed.get("status") == "ok":
            return _result(
                "Groq",
                "SET",
                "PASS",
                "PASS",
                "PASS",
                f"model={model} plain={text_out[:20]} json=ok",
                latency,
            )
        return _result("Groq", "SET", "PASS", "FAIL", "FAIL", f"Unexpected JSON: {parsed}", latency)
    except Exception as exc:
        return _result(
            "Groq",
            "SET",
            "FAIL",
            "FAIL",
            "FAIL",
            f"{type(exc).__name__}: {str(exc)[:160]}",
            (time.perf_counter() - start) * 1000,
        )


def validate_sarvam() -> dict[str, Any]:
    api_key = os.getenv("SARVAM_API_KEY", "").strip()
    if not api_key:
        return _result("Sarvam AI", "MISSING", "N/A", "NOT_RUN", "NOT CONFIGURED")

    start = time.perf_counter()
    try:
        from uuid import uuid4
        from app.services.nlp_classifier import NLPClassifier, NLPInput, SarvamLLMClient

        raw_client = SarvamLLMClient(api_key=api_key)
        classifier = NLPClassifier(sarvam_api_key=api_key, use_mock=False)

        async def _run_samples():
            samples = [
                ("en", "Water pipe broken in Sector 4 for two days"),
                ("hi", "मेरे घर के सामने पानी की पाइप टूट गई है"),
                ("mr", "आमच्या भागात दोन दिवसांपासून पाणी येत नाही"),
            ]
            results = []
            for lang, text in samples:
                raw_res = await raw_client.classify(text)
                res = await classifier.classify(NLPInput(session_id=uuid4(), transcript=text))
                results.append(f"{lang}->{raw_res.language}/{res.issue_category.value}")
            return results

        sample_outcomes = asyncio.run(_run_samples())
        latency = (time.perf_counter() - start) * 1000
        return _result(
            "Sarvam AI",
            "SET",
            "PASS",
            "PASS",
            "PASS",
            "; ".join(sample_outcomes),
            latency,
        )
    except Exception as exc:
        return _result(
            "Sarvam AI",
            "SET",
            "FAIL",
            "FAIL",
            "FAIL",
            f"{type(exc).__name__}: {str(exc)[:160]}",
            (time.perf_counter() - start) * 1000,
        )


def validate_grok() -> dict[str, Any]:
    api_key = os.getenv("GROK_API_KEY", "").strip()
    if not api_key:
        return _result("xAI Grok", "MISSING", "N/A", "NOT_RUN", "NOT CONFIGURED")

    start = time.perf_counter()
    try:
        resp = httpx.post(
            "https://api.x.ai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": os.getenv("GROK_MODEL", "grok-3-mini"),
                "messages": [{"role": "user", "content": "Reply with exactly: GROK_OK"}],
                "max_tokens": 16,
                "temperature": 0,
            },
            timeout=15.0,
        )
        latency = (time.perf_counter() - start) * 1000
        if resp.status_code == 200:
            content = resp.json()["choices"][0]["message"]["content"].strip()
            return _result("xAI Grok", "SET", "PASS", "PASS", "PASS", f"reply={content[:30]}", latency)
        return _result(
            "xAI Grok",
            "SET",
            "FAIL",
            "FAIL",
            "FAIL",
            f"HTTP {resp.status_code}: {resp.text[:140]}",
            latency,
        )
    except Exception as exc:
        return _result(
            "xAI Grok",
            "SET",
            "FAIL",
            "FAIL",
            "FAIL",
            f"{type(exc).__name__}: {str(exc)[:160]}",
            (time.perf_counter() - start) * 1000,
        )


def validate_elevenlabs() -> dict[str, Any]:
    api_key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    if not api_key:
        return _result("ElevenLabs", "MISSING", "N/A", "NOT_RUN", "NOT CONFIGURED")
    return _result("ElevenLabs", "SET", "PENDING", "NOT_RUN", "CONFIGURED")


def validate_twilio() -> dict[str, Any]:
    sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    from_num = os.getenv("TWILIO_FROM_NUMBER", "").strip()
    if not (sid and token and from_num):
        return _result(
            "Twilio SMS",
            "MISSING",
            "N/A",
            "NOT_RUN (SMS_DRY_RUN=true)",
            "NOT CONFIGURED",
        )
    return _result("Twilio SMS", "SET", "PENDING", "NOT_RUN", "CONFIGURED")


def validate_s3() -> dict[str, Any]:
    key = os.getenv("AWS_ACCESS_KEY_ID", "").strip()
    sec = os.getenv("AWS_SECRET_ACCESS_KEY", "").strip()
    bucket = os.getenv("AWS_S3_BUCKET_NAME", "").strip()
    if not (key and sec and bucket):
        return _result("AWS S3", "MISSING", "N/A", "NOT_RUN", "NOT CONFIGURED")
    return _result("AWS S3", "SET", "PENDING", "NOT_RUN", "CONFIGURED")


def validate_redis() -> dict[str, Any]:
    redis_url = os.getenv("REDIS_URL", "").strip()
    if not redis_url:
        return _result("Redis", "MISSING", "N/A", "NOT_RUN", "NOT CONFIGURED")
    start = time.perf_counter()
    try:
        import redis

        client = redis.Redis.from_url(redis_url, socket_timeout=2.0)
        pong = client.ping()
        return _result("Redis", "SET", "PASS", "PASS", "PASS", f"PING={pong}", (time.perf_counter() - start) * 1000)
    except Exception as exc:
        return _result(
            "Redis",
            "SET",
            "FAIL",
            "FAIL",
            "BLOCKED",
            f"Unreachable ({type(exc).__name__})",
            (time.perf_counter() - start) * 1000,
        )


def validate_asterisk() -> dict[str, Any]:
    pwd = os.getenv("ASTERISK_ARI_PASSWORD", "").strip()
    host = os.getenv("ASTERISK_HOST", "127.0.0.1").strip()
    port = int(os.getenv("ASTERISK_ARI_PORT", "8088"))
    if not pwd:
        return _result("Asterisk SIP/ARI", "MISSING", "N/A", "NOT_RUN", "NOT CONFIGURED", "asterisk binary not installed")
    start = time.perf_counter()
    try:
        resp = httpx.get(f"http://{host}:{port}/ari/asterisk/info", timeout=2.0)
        return _result(
            "Asterisk SIP/ARI",
            "SET",
            "PASS" if resp.status_code == 200 else "FAIL",
            "PASS" if resp.status_code == 200 else "FAIL",
            "PASS" if resp.status_code == 200 else "BLOCKED",
            f"HTTP {resp.status_code}",
            (time.perf_counter() - start) * 1000,
        )
    except Exception as exc:
        return _result(
            "Asterisk SIP/ARI",
            "SET",
            "FAIL",
            "FAIL",
            "BLOCKED",
            f"Unreachable ({type(exc).__name__})",
            (time.perf_counter() - start) * 1000,
        )


def run_all_validations() -> list[dict[str, Any]]:
    return [
        validate_neondb(),
        validate_groq(),
        validate_sarvam(),
        validate_grok(),
        validate_elevenlabs(),
        validate_twilio(),
        validate_s3(),
        validate_redis(),
        validate_asterisk(),
    ]


if __name__ == "__main__":
    from pathlib import Path
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[3] / ".env", override=False)
    for row in run_all_validations():
        print(json.dumps(row, ensure_ascii=False))
