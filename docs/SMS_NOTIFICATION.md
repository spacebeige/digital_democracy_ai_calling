# Multilingual SMS Notification (`sms_service.py`)

- Templates supported in Hindi (`hi`), Marathi (`mr`), and English (`en`), including ticket number, issue summary, department, expected resolution date (if confirmed, else pending), and AWAAZ identification.
- **Local SIP Safety:** Never sends SMS to short SIP extensions (`1001`, `1002`, `1003`). Records `SMSDeliveryRecord` with `status="PENDING_NO_MOBILE"`.
- **Real Mobile Numbers:** Dispatches via `send_ticket_sms(...)` when Twilio credentials are configured (`SMS_DRY_RUN=false`), persisting `SMSDeliveryRecord` with `provider_sid` and submission status.
- **Atomicity:** SMS failures never roll back a committed grievance ticket.
