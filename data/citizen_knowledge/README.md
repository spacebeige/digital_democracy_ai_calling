# AWAAZ Citizen Knowledge Repository

Structured, source-grounded repository for verified government scheme records, official source registries, and jurisdiction-specific grievance department mappings.

- **Security:** Never store API keys, database URLs, OAuth secrets, or credentials in this directory.
- **Prompt-Injection Guard:** Scraped HTML/PDF documents are normalized into structured JSON records only; raw page content is never executed as AI instructions.
- **Integration:** Consumed by `backend/app/services/scheme_rag_service.py` and `scheme_eligibility_service.py`.
