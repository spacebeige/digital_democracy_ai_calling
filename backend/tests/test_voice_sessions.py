"""Comprehensive tests for session-based multilingual voice grievance redressal."""

from __future__ import annotations

import sys
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import ConversationMessage, Grievance, VoiceSession
from app.security import Role, create_access_token, rate_limiter


Base.metadata.create_all(bind=engine)
client = TestClient(app)


def _auth(role: Role, sub: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(subject=sub, role=role.value)}"}


@pytest.fixture(autouse=True)
def _reset_limits():
    rate_limiter.reset()
    yield
    rate_limiter.reset()


class TestVoiceSessionLifecycleAndGrievanceFlow:
    def test_full_water_grievance_lifecycle_and_ticket_registration(self):
        citizen_id = f"cit_{uuid4().hex[:8]}"
        hdrs = _auth(Role.CITIZEN, citizen_id)

        # 1. Create & start session
        c_resp = client.post("/api/v1/voice/sessions", json={"language": "en", "channel": "voice"}, headers=hdrs)
        assert c_resp.status_code == 201
        sid = c_resp.json()["session_id"]
        assert c_resp.json()["status"] == "CREATED"

        s_resp = client.post(f"/api/v1/voice/sessions/{sid}/start", headers=hdrs)
        assert s_resp.status_code == 200
        assert s_resp.json()["status"] == "LISTENING"

        # 2. Turn 1: Water complaint with duration -> asks for missing location
        t1 = client.post(
            f"/api/v1/voice/sessions/{sid}/turn",
            json={"transcript": "I haven't received water for 3 days", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert t1.status_code == 200
        d1 = t1.json()
        assert d1["session_id"] == sid
        assert d1["grievance"]["intent"] == "water_supply_complaint"
        assert d1["grievance"]["duration"] == "3 days"
        assert "location" in d1["grievance"]["missing_information"]
        assert "ward" in d1["response_text"].lower() or "locality" in d1["response_text"].lower()

        # 3. Turn 2: Provide ward -> summarizes & asks confirmation (does NOT re-ask duration)
        t2 = client.post(
            f"/api/v1/voice/sessions/{sid}/turn",
            json={"transcript": "Ward 12 entire locality is affected", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert t2.status_code == 200
        d2 = t2.json()
        assert d2["grievance"]["location"]["ward"] == "Ward 12"
        assert d2["grievance"]["conversation_status"] == "awaiting_confirmation"
        assert d2["ticket_number"] is None
        assert "register" in d2["response_text"].lower()

        # 4. Turn 3: Confirm -> registers DB ticket & routes to Water Supply
        t3 = client.post(
            f"/api/v1/voice/sessions/{sid}/turn",
            json={"transcript": "Yes, please register it", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert t3.status_code == 200
        d3 = t3.json()
        ticket = d3["ticket_number"]
        assert ticket is not None and ticket.startswith("DD-WAT-")
        assert d3["grievance"]["department"] == "DEPT_WATER_001"
        assert d3["grievance"]["submission_status"] == "submitted"

        # 5. Repeated confirmation/follow-up in same session does NOT create duplicate ticket
        t4 = client.post(
            f"/api/v1/voice/sessions/{sid}/turn",
            json={"transcript": "Yes, when will it be fixed?", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert t4.status_code == 200
        assert t4.json()["ticket_number"] == ticket

        # 6. Verify ticket & history endpoints
        g_resp = client.get(f"/api/v1/grievances/{ticket}", headers=hdrs)
        assert g_resp.status_code == 200
        assert g_resp.json()["department_id"] == "DEPT_WATER_001"
        assert g_resp.json()["ward"] == "Ward 12"

        st_resp = client.get(f"/api/v1/grievances/{ticket}/status", headers=hdrs)
        assert st_resp.status_code == 200
        assert st_resp.json()["submission_status"] == "SUBMITTED"

        h_resp = client.get(f"/api/v1/voice/sessions/{sid}/history", headers=hdrs)
        assert h_resp.status_code == 200
        assert h_resp.json()["total_turns"] == 4

        # 7. End session -> COMPLETED, closed session rejects new turns (409)
        e_resp = client.post(f"/api/v1/voice/sessions/{sid}/end", json={"interrupted": False}, headers=hdrs)
        assert e_resp.status_code == 200
        assert e_resp.json()["status"] == "COMPLETED"

        closed_turn = client.post(
            f"/api/v1/voice/sessions/{sid}/turn",
            json={"transcript": "Hello again", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert closed_turn.status_code == 409

        # 8. Resume in a new session -> new session ID, loads previous ticket without duplicating
        res_sess = client.post(
            "/api/v1/voice/sessions",
            json={"language": "en", "resume_ticket_number": ticket},
            headers=hdrs,
        )
        assert res_sess.status_code == 201
        assert res_sess.json()["session_id"] != sid
        assert res_sess.json()["grievance"]["ticket_number"] == ticket

    def test_multilingual_hindi_marathi_hinglish_and_stop_confirmation(self):
        hdrs = _auth(Role.OPERATOR, "op-multi")

        # Hindi
        s_hi = client.post("/api/v1/voice/sessions", json={"language": "hi"}, headers=hdrs).json()["session_id"]
        r_hi = client.post(
            f"/api/v1/voice/sessions/{s_hi}/turn",
            json={"transcript": "मेरे वार्ड 5 में 4 दिन से बिजली नहीं है", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert r_hi.status_code == 200
        assert r_hi.json()["detected_language"] == "hi"
        assert r_hi.json()["grievance"]["intent"] == "electricity_complaint"

        # Marathi STOP phrase when unsubmitted -> asks confirmation, then confirms end
        s_mr = client.post("/api/v1/voice/sessions", json={"language": "mr"}, headers=hdrs).json()["session_id"]
        client.post(
            f"/api/v1/voice/sessions/{s_mr}/turn",
            json={"transcript": "आमच्या भागात कचरा उचलला जात नाही", "use_llm_phrasing": False},
            headers=hdrs,
        )
        stop_mr = client.post(
            f"/api/v1/voice/sessions/{s_mr}/turn",
            json={"transcript": "मला बोलणं बंद करायचं आहे", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert stop_mr.status_code == 200
        assert stop_mr.json()["grievance"]["conversation_status"] == "confirming_end"
        confirm_stop = client.post(
            f"/api/v1/voice/sessions/{s_mr}/turn",
            json={"transcript": "होय", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert confirm_stop.json()["session_status"] == "COMPLETED"

        # Hinglish road complaint
        s_hg = client.post("/api/v1/voice/sessions", json={"language": "en"}, headers=hdrs).json()["session_id"]
        r_hg = client.post(
            f"/api/v1/voice/sessions/{s_hg}/turn",
            json={"transcript": "Mere ghar ke saamne road par bahut bada pothole hai", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert r_hg.json()["detected_language"] == "hinglish"
        assert r_hg.json()["grievance"]["intent"] == "road_damage_complaint"

    def test_interruption_and_ownership_rbac(self):
        cit1 = f"cit1_{uuid4().hex[:6]}"
        cit2 = f"cit2_{uuid4().hex[:6]}"
        sid = client.post("/api/v1/voice/sessions", json={}, headers=_auth(Role.CITIZEN, cit1)).json()["session_id"]

        # Another citizen cannot access cit1's session (403)
        assert client.get(f"/api/v1/voice/sessions/{sid}", headers=_auth(Role.CITIZEN, cit2)).status_code == 403

        # Interrupt session -> marked INTERRUPTED, history preserved
        client.post(
            f"/api/v1/voice/sessions/{sid}/turn",
            json={"transcript": "Garbage not collected in Sector 9", "use_llm_phrasing": False},
            headers=_auth(Role.CITIZEN, cit1),
        )
        end_int = client.post(
            f"/api/v1/voice/sessions/{sid}/end",
            json={"interrupted": True},
            headers=_auth(Role.CITIZEN, cit1),
        )
        assert end_int.status_code == 200
        assert end_int.json()["status"] == "INTERRUPTED"
        assert client.get(f"/api/v1/voice/sessions/{sid}/history", headers=_auth(Role.CITIZEN, cit1)).json()["total_turns"] == 1

    def test_hindi_never_misclassified_as_punjabi(self):
        awaaz_dir = str(Path(__file__).resolve().parents[2] / "awaaz")
        if awaaz_dir not in sys.path:
            sys.path.insert(0, awaaz_dir)
        from src.pipeline.lang_detect import TokenLevelLangDetector

        ld = TokenLevelLangDetector.get()
        lang, _ = ld.detect("मेरे घर के सामने पानी की पाइप टूट गई है")
        assert lang == "hi"
