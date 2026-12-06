"""Unified integration tests for Digital Democracy AI (implementationv5).

Tests Voice/Call routes, SmartRouter, Post-Call Analysis, Enhanced Grievance DB,
SMS + QR dispatch (dry-run and mocked Twilio), Twilio webhook signature validation,
and database persistence.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from pathlib import Path
from types import SimpleNamespace
import sys
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
import pytest

from app.database import Base, engine
from app.main import app


Base.metadata.create_all(bind=engine)
client = TestClient(app)


def _twilio_sig(url: str, params: dict[str, str], token: str) -> str:
    data = url + "".join(f"{k}{params[k]}" for k in sorted(params.keys()))
    digest = hmac.new(token.encode("utf-8"), data.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(digest).decode("utf-8")


class TestSystemHealth:
    def test_root_endpoint_reports_unified_features(self):
        resp = client.get("/")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "running"
        assert "ai_voice_calling" in data["features"]
        assert "twilio_sms_qr_dispatch" in data["features"]
        assert "integrations" in data

    def test_health_and_db_health(self):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"
        assert resp.json()["database"] == "connected"

        db_resp = client.get("/db-health")
        assert db_resp.status_code == 200
        assert db_resp.json()["status"] == "ok"


class TestVoiceAndRouting:
    def test_calls_health(self):
        resp = client.get("/calls/health")
        assert resp.status_code == 200
        data = resp.json()
        assert "services" in data

    def test_call_handle_turn_mocked_pipeline(self):
        with (
            patch("app.routes.call_routes.speech_to_text", return_value={"text": "Water pipe is broken in Sector 4"}),
            patch("app.routes.call_routes.process_query", return_value={"department": "water", "response": "Ticket logged for water department."}),
            patch("app.routes.call_routes.text_to_speech", return_value={"audio_base64": "UklGRg==", "format": "wav"}),
        ):
            resp = client.post(
                "/calls/handle-turn",
                files={"audio_file": ("test.wav", b"RIFFmockaudio", "audio/wav")},
                data={"call_id": "+919876543210"},
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["transcript"] == "Water pipe is broken in Sector 4"
        assert data["department"] == "water"
        assert isinstance(data["complaint_id"], int)

    def test_smart_router_health_and_route(self):
        health = client.get("/v1/router/health")
        assert health.status_code == 200

        resp = client.post(
            "/v1/router/route-call",
            json={
                "transcript": "There is no water supply in my street for three days",
                "language": "en",
                "caller_phone": "+919876543210",
                "location": "Pune",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "department" in data
        assert "session_id" in data


class TestEnhancedGrievanceAndAnalysis:
    def test_grievance_db_process_and_list(self):
        resp = client.post(
            "/api/v1/enhanced/process-complaint",
            json={
                "transcript": "Streetlight not working near school gate for 4 days",
                "language": "en",
                "phone_number": "+919876543211",
                "state_code": "MH",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["db_saved"] is True
        assert data["complaint_id"] is not None

        fetched = client.get(f"/api/v1/enhanced/complaints/{data['complaint_id']}")
        assert fetched.status_code == 200
        assert fetched.json()["id"] == data["complaint_id"]

    def test_post_call_analysis_endpoint(self):
        resp = client.post(
            "/api/v1/analysis/analyze-call",
            json={
                "call_id": "call-test-001",
                "session_id": "sess-test-001",
                "transcript": "Garbage has not been collected in Ward 7 for a week.",
                "call_duration_seconds": 42.5,
                "caller_phone": "+919876543212",
                "detected_language": "en",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["analysis_id"].startswith("pca_")


class TestSMSAndQRIntegration:
    def test_sms_health(self):
        resp = client.get("/sms/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_send_ticket_sms_dry_run_with_qr(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr("app.routes.sms_routes.QR_IMAGE_DIR", tmp_path)
        monkeypatch.setattr("app.services.qr_service.QR_IMAGE_DIR", tmp_path)
        monkeypatch.setattr("app.routes.sms_routes.TWILIO_PUBLIC_BASE_URL", "https://example.ngrok.io")

        resp = client.post(
            "/sms/send-ticket",
            json={
                "to": "9876543210",
                "custom_text": "Your grievance has been registered.",
                "ticket_id": "TKT-UNIT-001",
                "session_id": "sess-qr-001",
                "qr_link": "https://example.gov.in/track/TKT-UNIT-001",
                "include_qr_image": True,
                "dry_run": True,
                "issue": "Water supply disruption",
                "location": "Pune",
                "priority": "HIGH",
                "status": "pending",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["to"] == "+919876543210"
        assert data["status"] == "dry_run"
        assert "TKT-UNIT-001" in data["body"]
        assert list(tmp_path.glob("ticket_TKT-UNIT-001_*.png"))

    def test_send_ticket_sms_mocked_twilio(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr("app.services.sms_service.SMS_DRY_RUN", False)
        monkeypatch.setattr("app.services.sms_service.TWILIO_ACCOUNT_SID", "ACtest123")
        monkeypatch.setattr("app.services.sms_service.TWILIO_AUTH_TOKEN", "test_auth_token")
        monkeypatch.setattr("app.services.sms_service.TWILIO_FROM_NUMBER", "+15005550006")

        mock_msg = SimpleNamespace(sid="SM1234567890", status="queued")
        mock_client_instance = MagicMock()
        mock_client_instance.messages.create.return_value = mock_msg
        mock_client_cls = MagicMock(return_value=mock_client_instance)

        fake_twilio_rest = SimpleNamespace(Client=mock_client_cls)
        fake_twilio_exc = SimpleNamespace(TwilioException=Exception)
        fake_twilio = SimpleNamespace(rest=fake_twilio_rest, base=SimpleNamespace(exceptions=fake_twilio_exc))

        with patch.dict(sys.modules, {
            "twilio": fake_twilio,
            "twilio.rest": fake_twilio_rest,
            "twilio.base": SimpleNamespace(exceptions=fake_twilio_exc),
            "twilio.base.exceptions": fake_twilio_exc,
        }):
            resp = client.post(
                "/sms/send-ticket",
                json={
                    "to": "+919876543210",
                    "custom_text": "Ticket created",
                    "ticket_id": "TKT-LIVE-MOCK-01",
                    "include_qr_image": False,
                    "dry_run": False,
                },
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["sid"] == "SM1234567890"
        assert data["status"] == "queued"

    def test_twilio_webhook_signature_validation(self, monkeypatch: pytest.MonkeyPatch):
        secret = "my_test_twilio_auth_token"
        monkeypatch.setattr("app.routes.sms_routes.TWILIO_AUTH_TOKEN", secret)
        monkeypatch.setattr("app.services.sms_service.TWILIO_AUTH_TOKEN", secret)

        params = {"MessageSid": "SM999", "MessageStatus": "delivered"}
        valid_sig = _twilio_sig("http://testserver/sms/webhook/status", params, secret)

        ok_resp = client.post(
            "/sms/webhook/status",
            data=params,
            headers={"X-Twilio-Signature": valid_sig},
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["status"] == "delivered"

        bad_resp = client.post(
            "/sms/webhook/status",
            data=params,
            headers={"X-Twilio-Signature": "invalid-signature"},
        )
        assert bad_resp.status_code == 403

        inbound_params = {"MessageSid": "SM888", "From": "+919876543210", "Body": "STATUS TKT-1"}
        inbound_sig = _twilio_sig("http://testserver/sms/webhook/inbound", inbound_params, secret)
        in_resp = client.post(
            "/sms/webhook/inbound",
            data=inbound_params,
            headers={"X-Twilio-Signature": inbound_sig},
        )
        assert in_resp.status_code == 200
        assert in_resp.json()["body"] == "STATUS TKT-1"
