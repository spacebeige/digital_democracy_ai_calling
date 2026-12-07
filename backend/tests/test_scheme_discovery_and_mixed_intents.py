"""Tests for dynamic government scheme discovery, eligibility, and multi-intent orchestration."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.database import Base, SessionLocal, engine
from app.main import app, startup
from app.models import SchemeRegistry
from app.security import Role, create_access_token, rate_limiter


startup()
client = TestClient(app)


def _auth(role: Role, sub: str = "scheme-tester") -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(subject=sub, role=role.value)}"}


@pytest.fixture(autouse=True)
def _reset_limits():
    rate_limiter.reset()
    yield
    rate_limiter.reset()


class TestSchemeAPIs:
    def test_scheme_search_documents_guidance_and_rbac(self):
        cit = _auth(Role.CITIZEN, "cit-scheme")
        res = client.get("/api/v1/schemes/search?q=build+a+house&state=Maharashtra", headers=cit)
        assert res.status_code == 200
        data = res.json()
        assert data["total"] >= 1
        scheme_ids = [s["scheme_id"] for s in data["schemes"]]
        assert any("pmay" in sid or "ramai" in sid for sid in scheme_ids)

        sid = scheme_ids[0]
        detail = client.get(f"/api/v1/schemes/{sid}", headers=cit)
        assert detail.status_code == 200
        assert detail.json()["official_source_url"].startswith("https://")

        docs = client.get(f"/api/v1/schemes/{sid}/documents", headers=cit)
        assert docs.status_code == 200
        assert len(docs.json()["required_documents"]) >= 1

        guide = client.get(f"/api/v1/schemes/{sid}/application-guidance", headers=cit)
        assert guide.status_code == 200
        assert guide.json()["application_url"].startswith("https://")

        # Citizen cannot trigger source sync (403)
        assert client.post("/api/v1/schemes/sync", headers=cit).status_code == 403
        # Operator can view sources
        srcs = client.get("/api/v1/schemes/sources", headers=_auth(Role.OPERATOR))
        assert srcs.status_code == 200
        assert srcs.json()["total"] >= 4

    def test_eligibility_check_and_outdated_source_guard(self):
        cit = _auth(Role.CITIZEN, "cit-elig")
        elig = client.post(
            "/api/v1/schemes/eligibility/check",
            json={
                "scheme_id": "nsp-pragati-girl-scholarship",
                "state": "Maharashtra",
                "gender": "female",
                "annual_income": 400000,
            },
            headers=cit,
        )
        assert elig.status_code == 200
        assert elig.json()["assessments"][0]["status"] == "Potentially eligible"

        # Ineligible income check
        inelig = client.post(
            "/api/v1/schemes/eligibility/check",
            json={
                "scheme_id": "nsp-pragati-girl-scholarship",
                "gender": "female",
                "annual_income": 1500000,
            },
            headers=cit,
        )
        assert inelig.status_code == 200
        assert inelig.json()["assessments"][0]["status"] == "Appears ineligible based on available criteria"

        # Outdated source guard
        db = SessionLocal()
        try:
            row = db.query(SchemeRegistry).filter(SchemeRegistry.scheme_id == "pm-kisan").first()
            orig_status = row.source_status
            row.source_status = "OUTDATED"
            db.commit()
        finally:
            db.close()

        try:
            out_resp = client.post(
                "/api/v1/schemes/eligibility/check",
                json={"scheme_id": "pm-kisan", "is_farmer": True},
                headers=cit,
            )
            assert out_resp.status_code == 200
            assert out_resp.json()["assessments"][0]["status"] == "Eligibility cannot be verified"
        finally:
            db = SessionLocal()
            try:
                row = db.query(SchemeRegistry).filter(SchemeRegistry.scheme_id == "pm-kisan").first()
                row.source_status = orig_status
                db.commit()
            finally:
                db.close()


class TestDynamicMultiIntentConversations:
    def test_housing_discovery_without_creating_ticket(self):
        hdrs = _auth(Role.CITIZEN, f"cit_house_{uuid4().hex[:6]}")
        sid = client.post("/api/v1/voice/sessions", json={"language": "en"}, headers=hdrs).json()["session_id"]

        t1 = client.post(
            f"/api/v1/voice/sessions/{sid}/turn",
            json={"transcript": "Can I get government assistance to build a house?", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert t1.status_code == 200
        d1 = t1.json()
        assert d1["active_workflow"] == "scheme"
        assert "SCHEME_DISCOVERY" in d1["detected_intents"]
        assert len(d1["scheme_candidates"]) >= 1
        assert d1["ticket_number"] is None

    def test_marathi_pension_and_code_switching_scholarship(self):
        hdrs = _auth(Role.OPERATOR, "op-schemes")

        # Marathi pension query
        s_mr = client.post("/api/v1/voice/sessions", json={"language": "mr"}, headers=hdrs).json()["session_id"]
        r_mr = client.post(
            f"/api/v1/voice/sessions/{s_mr}/turn",
            json={"transcript": "माझ्या आईला पेन्शन मिळू शकते का?", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert r_mr.status_code == 200
        assert r_mr.json()["detected_language"] == "mr"
        assert len(r_mr.json()["scheme_candidates"]) >= 1
        assert r_mr.json()["ticket_number"] is None

        # Hinglish -> Marathi code switching retains scheme context
        s_cs = client.post("/api/v1/voice/sessions", json={"language": "en"}, headers=hdrs).json()["session_id"]
        r1 = client.post(
            f"/api/v1/voice/sessions/{s_cs}/turn",
            json={"transcript": "Mujhe daughter ke liye scholarship scheme chahiye", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert r1.status_code == 200
        assert len(r1.json()["scheme_candidates"]) >= 1

        r2 = client.post(
            f"/api/v1/voice/sessions/{s_cs}/turn",
            json={"transcript": "मी महाराष्ट्रात राहते आणि वार्षिक उत्पन्न 3 लाख आहे", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert r2.status_code == 200
        assert r2.json()["detected_language"] == "mr"
        assert len(r2.json()["scheme_candidates"]) >= 1

    def test_mixed_intents_and_scheme_payment_delay(self):
        hdrs = _auth(Role.CITIZEN, f"cit_mix_{uuid4().hex[:6]}")
        sid = client.post("/api/v1/voice/sessions", json={"language": "en"}, headers=hdrs).json()["session_id"]

        # Mixed utterance: housing scheme + water supply grievance
        r1 = client.post(
            f"/api/v1/voice/sessions/{sid}/turn",
            json={
                "transcript": "I want to know about a housing scheme. Also, the local water supply has been interrupted in Ward 8.",
                "use_llm_phrasing": False,
            },
            headers=hdrs,
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["active_workflow"] == "mixed"
        assert "SCHEME_DISCOVERY" in d1["detected_intents"]
        assert "PUBLIC_GRIEVANCE" in d1["detected_intents"]
        assert len(d1["scheme_candidates"]) >= 1
        assert d1["grievance"]["location"]["ward"] == "Ward 8"
        assert d1["ticket_number"] is None  # not confirmed yet

        # Confirm grievance -> registers ticket while preserving scheme context
        r2 = client.post(
            f"/api/v1/voice/sessions/{sid}/turn",
            json={"transcript": "Yes, please register the water complaint", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert r2.status_code == 200
        assert r2.json()["ticket_number"] is not None

        # Payment delay test in separate session
        sid2 = client.post("/api/v1/voice/sessions", json={"language": "en"}, headers=hdrs).json()["session_id"]
        r_pay = client.post(
            f"/api/v1/voice/sessions/{sid2}/turn",
            json={"transcript": "I applied for a scholarship but haven't received the money.", "use_llm_phrasing": False},
            headers=hdrs,
        )
        assert r_pay.status_code == 200
        assert "SCHEME_PAYMENT_DELAY" in r_pay.json()["detected_intents"]
        assert r_pay.json()["ticket_number"] is None


class TestSchemeGroundingFreshnessAndHallucinationGuard:
    def test_source_grounded_retrieval_and_relevance_ranking(self):
        from app.services.scheme_rag_service import (
            _extract_mahadbt_section,
            _strip_html,
            retrieve_schemes,
        )

        sample_html = (
            "<html><body>"
            "<h3>Overview</h3><p>Merit scholarship for Maharashtra students.</p>"
            "<h3>Benefits</h3><p>Tuition fee reimbursement.</p>"
            "<h3>Eligibility</h3><p>Domicile of Maharashtra.</p>"
            "<h3>Documents Required</h3><ul><li>Domicile Certificate</li><li>Income Certificate</li></ul>"
            "</body></html>"
        )
        clean_txt = _strip_html(sample_html)
        assert "Merit scholarship" in clean_txt
        assert "Domicile of Maharashtra" in _extract_mahadbt_section(
            clean_txt, "Eligibility", ("Renewal Policy", "Documents Required")
        )

        with SessionLocal() as db:
            results = retrieve_schemes(db, query="girl scholarship Maharashtra", state="Maharashtra", limit=3)
            assert len(results) >= 1
            top = results[0]
            assert top["official_source_url"].startswith("https://")
            assert top["last_verified_at"]
            assert top["version"] >= 1
            assert "scholarship" in (top["official_name"] + " " + top["description"]).lower()

    def test_scheme_freshness_excludes_expired_effective_until(self):
        from datetime import datetime, timedelta
        from app.models import SchemeDocument
        from app.services.scheme_rag_service import compute_sparse_embedding, retrieve_schemes
        import json

        with SessionLocal() as db:
            expired_id = f"test-expired-{uuid4().hex[:6]}"
            row = SchemeRegistry(
                scheme_id=expired_id,
                official_name="Expired Test Scholarship",
                administering_ministry="Test Ministry",
                state="Maharashtra",
                eligibility_criteria=json.dumps({"summary": "Test"}),
                description="Expired test scheme for freshness validation",
                benefits="Test benefit",
                application_procedure="Online portal",
                required_documents=json.dumps(["Aadhaar"]),
                application_url="https://mahadbt.maharashtra.gov.in/",
                official_source_url="https://mahadbt.maharashtra.gov.in/",
                source_status="ACTIVE",
                effective_until=datetime.utcnow() - timedelta(days=2),
                version=1,
            )
            db.add(row)
            db.flush()
            doc = SchemeDocument(
                scheme_id=expired_id,
                chunk_index=0,
                chunk_text="Expired Test Scholarship Maharashtra",
                embedding_json=json.dumps(compute_sparse_embedding("Expired Test Scholarship Maharashtra")),
                content_hash="abc123",
                source_url="https://mahadbt.maharashtra.gov.in/",
            )
            db.add(doc)
            db.commit()
            try:
                default_hits = retrieve_schemes(db, query="Expired Test Scholarship", state="Maharashtra", limit=5)
                assert all(h["scheme_id"] != expired_id for h in default_hits)

                with_outdated = retrieve_schemes(
                    db, query="Expired Test Scholarship", state="Maharashtra", limit=5, include_outdated=True
                )
                assert any(h["scheme_id"] == expired_id for h in with_outdated)
            finally:
                db.delete(row)
                db.commit()

    def test_hallucination_resistant_response_for_unknown_scheme(self):
        import os
        from app.services.scheme_rag_service import retrieve_schemes

        with SessionLocal() as db:
            assert retrieve_schemes(db, query="Solar Unicorn Quantum Xyzzy 9999", state="Maharashtra") == []

        hdrs = _auth(Role.CITIZEN, f"cit_ground_{uuid4().hex[:6]}")
        sid = client.post("/api/v1/voice/sessions", json={"language": "en"}, headers=hdrs).json()["session_id"]

        use_llm = bool(os.getenv("GROQ_API_KEY"))
        resp = client.post(
            f"/api/v1/voice/sessions/{sid}/turn",
            json={
                "transcript": "Tell me about Solar Unicorn Quantum Xyzzy 9999 scheme",
                "use_llm_phrasing": use_llm,
            },
            headers=hdrs,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert all("solar unicorn" not in (c.get("official_name") or "").lower() for c in data["scheme_candidates"])
        reply_lower = data["response_text"].lower()
        assert reply_lower
        assert "solar unicorn" not in reply_lower or any(
            kw in reply_lower for kw in ("not found", "couldn't find", "could not find", "no verified", "clarify", "specify")
        )
