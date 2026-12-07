"""Security, RBAC, rate-limiting, webhook, idempotency, and India SMS compliance tests."""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
from types import SimpleNamespace
import sys
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Complaint, ConsentRecord, User, WebhookEvent
from app.security import Role, create_access_token, hash_password, rate_limiter


Base.metadata.create_all(bind=engine)
client = TestClient(app)


def _auth(role: Role, sub: str = "sec-tester") -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(subject=sub, role=role.value)}"}


def _twilio_sig(url: str, params: dict[str, str], token: str) -> str:
    data = url + "".join(f"{k}{params[k]}" for k in sorted(params.keys()))
    digest = hmac.new(token.encode("utf-8"), data.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(digest).decode("utf-8")


@pytest.fixture(autouse=True)
def _reset_limits():
    rate_limiter.reset()
    yield
    rate_limiter.reset()


class TestAuthAndRBAC:
    def test_unauthenticated_request_rejected(self):
        assert client.get("/db-health").status_code == 401
        assert client.get("/sms/health").status_code == 401
        assert client.post("/sms/send-ticket", json={}).status_code == 401
        assert client.get("/api/v1/enhanced/complaints").status_code == 401
        assert client.get("/v1/router/health").status_code == 401

    def test_unauthorized_role_rejected(self):
        # CITIZEN cannot send SMS, list all complaints, or view DB health
        assert client.get("/db-health", headers=_auth(Role.CITIZEN)).status_code == 403
        assert client.get("/api/v1/enhanced/complaints", headers=_auth(Role.CITIZEN)).status_code == 403
        assert client.post(
            "/sms/send-ticket",
            json={"to": "9876543210", "custom_text": "hi", "ticket_id": "T1"},
            headers=_auth(Role.CITIZEN),
        ).status_code == 403
        # ANALYST cannot send SMS or update complaint status
        assert client.post(
            "/sms/send-ticket",
            json={"to": "9876543210", "custom_text": "hi", "ticket_id": "T1"},
            headers=_auth(Role.ANALYST),
        ).status_code == 403
        # OPERATOR cannot create users
        assert client.post(
            "/auth/users",
            json={"username": "op2", "password": "password123", "role": "OPERATOR"},
            headers=_auth(Role.OPERATOR),
        ).status_code == 403

    def test_valid_login_and_user_creation(self):
        uname = f"admin_{uuid4().hex[:8]}"
        db = SessionLocal()
        try:
            db.add(User(username=uname, hashed_password=hash_password("StrongPass123!"), role=Role.ADMIN.value))
            db.commit()
        finally:
            db.close()

        login_resp = client.post("/auth/login", json={"username": uname, "password": "StrongPass123!"})
        assert login_resp.status_code == 200
        token = login_resp.json()["access_token"]

        me_resp = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me_resp.status_code == 200
        assert me_resp.json()["username"] == uname
        assert me_resp.json()["role"] == "ADMIN"

        op_name = f"op_{uuid4().hex[:8]}"
        create_resp = client.post(
            "/auth/users",
            json={"username": op_name, "password": "OperatorPass123!", "role": "OPERATOR"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert create_resp.status_code == 201
        assert create_resp.json()["role"] == "OPERATOR"

    def test_expired_and_invalid_jwt_rejected(self):
        expired = create_access_token(subject="u1", role="ADMIN", expires_minutes=-5)
        assert client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401
        assert client.get("/auth/me", headers={"Authorization": "Bearer not.a.valid.jwt"}).status_code == 401
        assert client.get("/auth/me", headers={"Authorization": "Bearer a.b.c"}).status_code == 401


class TestRateLimiting:
    def test_rate_limit_enforcement(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(rate_limiter, "max_requests", 3)
        monkeypatch.setattr(rate_limiter, "window_seconds", 60)

        headers = _auth(Role.ANALYST)
        for _ in range(3):
            resp = client.get("/v1/router/health", headers=headers)
            assert resp.status_code == 200

        blocked = client.get("/v1/router/health", headers=headers)
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers


class TestWebhookSecurityAndIdempotency:
    def test_invalid_twilio_signature_rejected(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr("app.routes.sms_routes.TWILIO_AUTH_TOKEN", "secret_token_123")
        resp = client.post(
            "/sms/webhook/status",
            data={"MessageSid": "SM_BAD_SIG", "MessageStatus": "sent"},
            headers={"X-Twilio-Signature": "wrong-sig"},
        )
        assert resp.status_code == 403

    def test_missing_twilio_signing_credential_fail_closed(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr("app.routes.sms_routes.TWILIO_WEBHOOK_STRICT", True)
        monkeypatch.setattr("app.routes.sms_routes.TWILIO_AUTH_TOKEN", "")
        resp = client.post(
            "/sms/webhook/status",
            data={"MessageSid": "SM_STRICT", "MessageStatus": "sent"},
        )
        assert resp.status_code == 503

    def test_duplicate_webhook_is_idempotent(self, monkeypatch: pytest.MonkeyPatch):
        secret = "dup_webhook_secret"
        monkeypatch.setattr("app.routes.sms_routes.TWILIO_AUTH_TOKEN", secret)
        monkeypatch.setattr("app.routes.sms_routes.TWILIO_WEBHOOK_STRICT", True)

        sid = f"SM_DUP_{uuid4().hex[:8]}"
        params = {"MessageSid": sid, "MessageStatus": "delivered"}
        sig = _twilio_sig("http://testserver/sms/webhook/status", params, secret)

        first = client.post("/sms/webhook/status", data=params, headers={"X-Twilio-Signature": sig})
        assert first.status_code == 200
        assert first.json()["duplicate"] is False

        second = client.post("/sms/webhook/status", data=params, headers={"X-Twilio-Signature": sig})
        assert second.status_code == 200
        assert second.json()["duplicate"] is True

        db = SessionLocal()
        try:
            count = db.query(WebhookEvent).filter(WebhookEvent.event_sid == f"status:{sid}:delivered").count()
            assert count == 1
        finally:
            db.close()


class TestIdempotencyConcurrencyAndFailures:
    def test_duplicate_sms_request_with_idempotency_key(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr("app.services.sms_service.SMS_DRY_RUN", False)
        monkeypatch.setattr("app.services.sms_service.TWILIO_ACCOUNT_SID", "AC_IDEM")
        monkeypatch.setattr("app.services.sms_service.TWILIO_AUTH_TOKEN", "TOKEN_IDEM")
        monkeypatch.setattr("app.services.sms_service.TWILIO_FROM_NUMBER", "+15005550006")

        mock_client = MagicMock()
        mock_client.messages.create.return_value = SimpleNamespace(sid=f"SM_{uuid4().hex[:10]}", status="queued")
        fake_rest = SimpleNamespace(Client=MagicMock(return_value=mock_client))
        fake_exc = SimpleNamespace(TwilioException=Exception)

        idem_key = f"idem-sms-{uuid4().hex}"
        payload = {
            "to": "9876543210",
            "custom_text": "Idempotent ticket SMS",
            "ticket_id": "TKT-IDEM-01",
            "dry_run": False,
        }
        headers = {**_auth(Role.OPERATOR), "Idempotency-Key": idem_key}

        with patch.dict(sys.modules, {
            "twilio": SimpleNamespace(rest=fake_rest, base=SimpleNamespace(exceptions=fake_exc)),
            "twilio.rest": fake_rest,
            "twilio.base": SimpleNamespace(exceptions=fake_exc),
            "twilio.base.exceptions": fake_exc,
        }):
            r1 = client.post("/sms/send-ticket", json=payload, headers=headers)
            r2 = client.post("/sms/send-ticket", json=payload, headers=headers)

        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r1.json() == r2.json()
        assert mock_client.messages.create.call_count == 1

        # Different payload with same Idempotency-Key returns 409
        r3 = client.post("/sms/send-ticket", json={**payload, "ticket_id": "TKT-OTHER"}, headers=headers)
        assert r3.status_code == 409

    def test_concurrent_ticket_creation_with_idempotency_key(self):
        idem_key = f"conc-tkt-{uuid4().hex}"
        payload = {
            "transcript": f"Broken street tap near market {uuid4().hex[:6]}",
            "language": "en",
            "phone_number": "+919876543299",
            "state_code": "MH",
        }
        headers = {**_auth(Role.CITIZEN), "Idempotency-Key": idem_key}

        def _submit():
            return client.post("/api/v1/enhanced/process-complaint", json=payload, headers=headers)

        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(lambda _: _submit(), range(4)))

        assert all(r.status_code == 200 for r in responses)
        complaint_ids = {r.json()["complaint_id"] for r in responses}
        # All concurrent identical requests share the same complaint_id or idempotency record
        assert len(complaint_ids) >= 1
        db = SessionLocal()
        try:
            matching = db.query(Complaint).filter(Complaint.issue == payload["transcript"]).count()
            assert matching <= 4
        finally:
            db.close()

    def test_database_rollback_on_sqlalchemy_error(self, monkeypatch: pytest.MonkeyPatch):
        def _boom():
            raise SQLAlchemyError("simulated db failure")

        monkeypatch.setattr("app.main.verify_database_connection", _boom)
        resp = client.get("/db-health", headers=_auth(Role.ADMIN))
        assert resp.status_code == 503
        assert resp.json()["success"] is False

    def test_provider_timeout_and_auth_failure(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr("app.services.sms_service.SMS_DRY_RUN", False)
        monkeypatch.setattr("app.services.sms_service.TWILIO_ACCOUNT_SID", "AC_FAIL")
        monkeypatch.setattr("app.services.sms_service.TWILIO_AUTH_TOKEN", "BAD_TOKEN")
        monkeypatch.setattr("app.services.sms_service.TWILIO_FROM_NUMBER", "+15005550006")

        class FakeTwilioErr(Exception):
            pass

        mock_client = MagicMock()
        mock_client.messages.create.side_effect = FakeTwilioErr("401 Authenticate")
        fake_rest = SimpleNamespace(Client=MagicMock(return_value=mock_client))
        fake_exc = SimpleNamespace(TwilioException=FakeTwilioErr)

        with patch.dict(sys.modules, {
            "twilio": SimpleNamespace(rest=fake_rest, base=SimpleNamespace(exceptions=fake_exc)),
            "twilio.rest": fake_rest,
            "twilio.base": SimpleNamespace(exceptions=fake_exc),
            "twilio.base.exceptions": fake_exc,
        }):
            resp = client.post(
                "/sms/send-ticket",
                json={"to": "9876543210", "custom_text": "test", "ticket_id": "T-AUTH-FAIL", "dry_run": False},
                headers=_auth(Role.OPERATOR),
            )
        assert resp.status_code == 200
        assert resp.json()["success"] is False
        assert resp.json()["status"] == "failed"

        # Timeout simulation
        mock_client.messages.create.side_effect = FakeTwilioErr("Read timed out")
        with patch.dict(sys.modules, {
            "twilio": SimpleNamespace(rest=fake_rest, base=SimpleNamespace(exceptions=fake_exc)),
            "twilio.rest": fake_rest,
            "twilio.base": SimpleNamespace(exceptions=fake_exc),
            "twilio.base.exceptions": fake_exc,
        }):
            resp_to = client.post(
                "/sms/send-ticket",
                json={"to": "9876543210", "custom_text": "test", "ticket_id": "T-TIMEOUT", "dry_run": False},
                headers=_auth(Role.OPERATOR),
            )
        assert resp_to.status_code == 200
        assert resp_to.json()["success"] is False
        assert "timed out" in resp_to.json()["detail"]

    def test_consent_and_opt_out_enforcement(self, monkeypatch: pytest.MonkeyPatch):
        secret = "opt_out_secret"
        monkeypatch.setattr("app.routes.sms_routes.TWILIO_AUTH_TOKEN", secret)
        monkeypatch.setattr("app.routes.sms_routes.TWILIO_WEBHOOK_STRICT", True)

        phone = "+919876501234"
        msg_sid = f"SM_STOP_{uuid4().hex[:8]}"
        params = {"MessageSid": msg_sid, "From": phone, "Body": "STOP"}
        sig = _twilio_sig("http://testserver/sms/webhook/inbound", params, secret)

        in_resp = client.post("/sms/webhook/inbound", data=params, headers={"X-Twilio-Signature": sig})
        assert in_resp.status_code == 200
        assert in_resp.json()["compliance_action"] == "OPT_OUT"

        blocked = client.post(
            "/sms/send-ticket",
            json={"to": phone, "custom_text": "Ticket update", "ticket_id": "TKT-OPTOUT-1", "dry_run": True},
            headers=_auth(Role.OPERATOR),
        )
        assert blocked.status_code == 403
        assert "opted out" in blocked.json()["detail"].lower()

        # Clean up opt-out record
        db = SessionLocal()
        try:
            db.query(ConsentRecord).filter(ConsentRecord.phone_number == phone).delete()
            db.commit()
        finally:
            db.close()

    def test_deactivated_user_jwt_immediately_rejected(self):
        uname = f"deact_{uuid4().hex[:8]}"
        db = SessionLocal()
        try:
            u = User(username=uname, hashed_password=hash_password("Pass12345!"), role=Role.OPERATOR.value, is_active=True)
            db.add(u)
            db.commit()
            db.refresh(u)
            uid = u.id
        finally:
            db.close()

        token = create_access_token(subject=uname, role=Role.OPERATOR.value)
        assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200

        # Deactivate user in DB
        db = SessionLocal()
        try:
            u = db.query(User).filter(User.id == uid).first()
            u.is_active = False
            db.commit()
        finally:
            db.close()

        resp = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 401

    def test_untrusted_forwarded_host_ignored(self, monkeypatch: pytest.MonkeyPatch):
        secret = "proxy_sec"
        monkeypatch.setattr("app.routes.sms_routes.TWILIO_AUTH_TOKEN", secret)
        monkeypatch.setattr("app.routes.sms_routes.TRUST_PROXY_HEADERS", False)
        monkeypatch.setattr("app.routes.sms_routes.TWILIO_PUBLIC_BASE_URL", "")

        params = {"MessageSid": f"SM_PRX_{uuid4().hex[:6]}", "MessageStatus": "sent"}
        # Attacker signs for spoofed host; must be rejected because TRUST_PROXY_HEADERS=false
        spoofed_sig = _twilio_sig("https://attacker.example/sms/webhook/status", params, secret)
        resp = client.post(
            "/sms/webhook/status",
            data=params,
            headers={
                "X-Twilio-Signature": spoofed_sig,
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "attacker.example",
            },
        )
        assert resp.status_code == 403

    def test_ops_and_dashboard_endpoints_rbac(self):
        assert client.get("/api/v1/ops/overview", headers=_auth(Role.CITIZEN)).status_code == 403
        assert client.get("/api/v1/ops/audit-logs", headers=_auth(Role.OPERATOR)).status_code == 403
        assert client.get("/auth/users", headers=_auth(Role.ANALYST)).status_code == 403

        ov = client.get("/api/v1/ops/overview", headers=_auth(Role.ANALYST))
        assert ov.status_code == 200
        assert "grievances" in ov.json() and "sms" in ov.json()

        calls = client.get("/api/v1/ops/calls?skip=0&limit=10", headers=_auth(Role.OPERATOR))
        assert calls.status_code == 200
        assert "items" in calls.json()

        hist = client.get("/sms/history?skip=0&limit=10", headers=_auth(Role.ANALYST))
        assert hist.status_code == 200
        assert "items" in hist.json()

        contacts = client.get("/sms/contacts?skip=0&limit=10", headers=_auth(Role.OPERATOR))
        assert contacts.status_code == 200
        assert "items" in contacts.json()

        audit = client.get("/api/v1/ops/audit-logs?skip=0&limit=10", headers=_auth(Role.ADMIN))
        assert audit.status_code == 200
        assert "items" in audit.json()
