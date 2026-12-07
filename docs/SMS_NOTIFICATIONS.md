# SMS Notifications & Ticket Confirmation

- **Service**: `backend/app/services/sms_service.py` (`build_localized_ticket_sms_body`, `dispatch_multilingual_ticket_sms`, E.164 validation).
- **Content**: Ticket ID, department, complaint summary, submission/estimated resolution date, and tracking details in the citizen's detected language.
- **Truthful Statuses**: Distinguishes delivered Twilio SIDs from `dry_run` and `PENDING_NO_MOBILE` in `SMSDeliveryRecord` and the Citizen Portal SMS panel.
