# Conversational Grievance & Ticket Lifecycle

## State Machine (`backend/app/services/voice_session_service.py`)

```text
GREETING -> COMPLAINT_CAPTURE -> INTENT_CLASSIFICATION -> CLARIFICATION
  -> DEPARTMENT_MAPPING -> CITIZEN_CONFIRMATION -> TICKET_CREATION
  -> SLA_ESTIMATION -> SMS_NOTIFICATION -> TICKET_CONFIRMATION -> SESSION_CONTINUES_OR_ENDS
```

## Key Guarantees
- **Single-Session Memory**: All turns update `session_context_json` and `grievance_state_json` in the same `VoiceSession` row.
- **No Repeated Confirmation Loops**: Once `submission_status == "submitted"` and `conversation_status == "registered"`, subsequent turns answer follow-up questions without re-prompting to register the ticket.
- **Idempotent Ticket Creation**: `_generate_unique_ticket_number()` checks existing tickets in the database before inserting a new `Grievance`.
- **Department & SLA Mapping** (`voice_session_service.py`):
  - `DEPT_WATER_001` (3 days), `DEPT_ELEC_001` (2 days), `DEPT_SAN_001` (2 days), `DEPT_ROADS_001` (7 days), `DEPT_FOOD_001` (5 days), `DEPT_SOC_001` (7 days), `DEPT_HOUS_001` (10 days), `DEPT_AGRI_001` (7 days), fallback `DEPT_GENERAL_001` (5 days).
- **Citizen Cancellation**: Explicit cancellation resets draft submission without generating a ticket.
