"""Tests for Asterisk ARI VoIP call origination, status, RBAC, and hangup."""

from __future__ import annotations

from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.main import app, startup
from app.security import Role, create_access_token, rate_limiter

startup()
client = TestClient(app)


def _auth(role: Role, sub: str = "voip-tester") -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(subject=sub, role=role.value)}"}


@pytest.fixture(autouse=True)
def _reset_limits():
    rate_limiter.reset()
    yield
    rate_limiter.reset()


class TestVoipCallRoutes:
    def test_voip_status_live_ari_and_rbac(self):
        # Unauthenticated rejected
        assert client.get("/api/v1/calls/status").status_code == 401
        # Citizen rejected
        assert client.get("/api/v1/calls/status", headers=_auth(Role.CITIZEN)).status_code == 403

        res = client.get("/api/v1/calls/status", headers=_auth(Role.ADMIN))
        assert res.status_code == 200
        body = res.json()
        assert "asterisk_reachable" in body
        assert "registered_extensions" in body

    def test_originate_rejects_external_numbers_and_tracks_outbound_lifecycle(self):
        adm = _auth(Role.ADMIN, "admin_voip")

        # External / PSTN number blocked
        bad = client.post(
            "/api/v1/calls/originate",
            json={"destination_extension": "+919876543210"},
            headers=adm,
        )
        assert bad.status_code == 400

        # Mock ARI channel originate & hangup
        def fake_ari(method: str, path: str, json_body=None):
            if method == "POST" and path == "channels":
                return 200, {"id": json_body["channelId"], "state": "Ring"}
            if method == "GET" and path.startswith("channels/"):
                return 200, {"id": path.split("/")[1], "state": "Ring"}
            if method == "DELETE" and path.startswith("channels/"):
                return 204, {}
            return 404, {}

        with patch("app.routes.voip_call_routes._ari_request", side_effect=fake_ari):
            orig = client.post(
                "/api/v1/calls/originate",
                json={
                    "destination_extension": "1002",
                    "conversation_mode": "grievance_followup",
                    "session_metadata": {"language": "hi"},
                },
                headers=adm,
            )
            assert orig.status_code == 201
            call = orig.json()
            assert call["state"] == "RINGING"
            assert call["destination_extension"] == "1002"
            assert call["session_id"]

            active = client.get("/api/v1/calls/active", headers=adm)
            assert active.status_code == 200
            assert any(c["call_id"] == call["call_id"] for c in active.json()["items"])

            hang = client.post(f"/api/v1/calls/{call['call_id']}/hangup", headers=adm)
            assert hang.status_code == 200
            assert hang.json()["state"] == "CANCELLED"

    def test_multilingual_sms_templates_and_sip_pending_status(self):
        from app.database import SessionLocal
        from app.services.sms_service import (
            build_localized_ticket_sms_body,
            dispatch_multilingual_ticket_sms,
            is_valid_mobile_number,
        )

        assert is_valid_mobile_number("1002") is False
        assert is_valid_mobile_number("+919876543210") is True

        hi_body = build_localized_ticket_sms_body(
            language="hi",
            ticket_id="DD-WAT-2026-999999",
            summary="Water supply interrupted",
            department="Water Supply Department",
        )
        assert "AWAAZ" in hi_body and "Water Supply Department" in hi_body

        mr_body = build_localized_ticket_sms_body(
            language="mr",
            ticket_id="DD-WAT-2026-999999",
            summary="पाणी पुरवठा बंद",
            department="Water Supply Department",
        )
        assert "AWAAZ" in mr_body

        with SessionLocal() as db:
            res = dispatch_multilingual_ticket_sms(
                db,
                mobile_number="1002",
                ticket_id="DD-WAT-2026-999999",
                session_id="sess-sip-test",
                language="hi",
                summary="Water issue",
                department="Water Supply Department",
            )
            assert res["status"] == "PENDING_NO_MOBILE"
            assert res["sent"] is False

    def test_callback_idempotency_consent_and_ticket_no_repeat(self):
        cit = _auth(Role.CITIZEN, "cit_cb_1")
        # Consent required
        no_consent = client.post(
            "/api/v1/callbacks",
            json={"destination": "1002", "destination_type": "sip_extension", "consent_given": False},
            headers=cit,
        )
        assert no_consent.status_code == 400

        # Idempotent sync (duplicate request_uuid / idempotency_key does not create duplicate)
        req_id = f"cb-test-{uuid4().hex[:8]}"
        idem_id = f"idem-{req_id}"
        r1 = client.post(
            "/api/v1/callbacks",
            json={
                "request_uuid": req_id,
                "idempotency_key": idem_id,
                "destination": "1002",
                "destination_type": "sip_extension",
                "preferred_language": "en",
                "consent_given": True,
            },
            headers=cit,
        )
        assert r1.status_code == 201 and r1.json()["deduplicated"] is False

        r2 = client.post(
            "/api/v1/callbacks",
            json={
                "request_uuid": req_id,
                "idempotency_key": idem_id,
                "destination": "1002",
                "destination_type": "sip_extension",
                "preferred_language": "en",
                "consent_given": True,
            },
            headers=cit,
        )
        assert r2.status_code == 201 and r2.json()["deduplicated"] is True

        # Ticket confirmation must NOT repeat after submission
        sid = client.post("/api/v1/voice/sessions", json={"language": "en"}, headers=cit).json()["session_id"]
        client.post(f"/api/v1/voice/sessions/{sid}/start", headers=cit)
        client.post(
            f"/api/v1/voice/sessions/{sid}/turn",
            json={"transcript": "No water in Ward 8 for 3 days", "use_llm_phrasing": False},
            headers=cit,
        )
        t2 = client.post(
            f"/api/v1/voice/sessions/{sid}/turn",
            json={"transcript": "Yes, register the complaint", "use_llm_phrasing": False},
            headers=cit,
        )
        assert t2.status_code == 200 and t2.json()["ticket_number"] is not None
        t3 = client.post(
            f"/api/v1/voice/sessions/{sid}/turn",
            json={"transcript": "Yes", "use_llm_phrasing": False},
            headers=cit,
        )
        assert t3.status_code == 200
        assert "shall i register" not in t3.json()["response_text"].lower()
        assert t3.json()["grievance"]["conversation_status"] == "registered"

    def test_citizen_self_registration_and_role_isolation(self):
        username = f"citizen_{uuid4().hex[:8]}"
        res = client.post(
            "/auth/register",
            json={"username": username, "password": "StrongPassword123!", "role": "ADMIN"},
        )
        assert res.status_code == 201
        body = res.json()
        assert body["role"] == Role.CITIZEN.value
        assert body["username"] == username
        token_headers = {"Authorization": f"Bearer {body['access_token']}"}

        # Duplicate registration rejected with 409
        dup = client.post(
            "/auth/register",
            json={"username": username, "password": "StrongPassword123!"},
        )
        assert dup.status_code == 409

        # Self-registered citizen cannot access admin endpoints
        assert client.get("/auth/users", headers=token_headers).status_code == 403
        assert client.get("/api/v1/calls/status", headers=token_headers).status_code == 403
