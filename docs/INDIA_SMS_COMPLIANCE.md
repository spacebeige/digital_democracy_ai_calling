# India SMS Regulatory & Provider Compliance (`implementationv5`)

## 1. Regulatory Framework (TRAI / TCCCPR 2018)
Sending application-to-person (A2P) SMS in India via domestic routes requires compliance with TRAI's **Telecom Commercial Communications Customer Preference Regulations (TCCCPR 2018)** and **DLT (Distributed Ledger Technology)** portals (Jio Trueconnect, Airtel DLT, Vodafone Idea, BSNL, Tata):
1. **Principal Entity (PE) Registration:** Register the organization/government entity on a DLT portal to obtain a **Principal Entity ID (PE ID)**.
2. **Sender ID (Header) Registration:** Register a 6-character alphanumeric Header (e.g., `DIGDEM` for Service/Transactional/Government) tied to the PE ID.
3. **Approved Message Templates:** Every outbound SMS text (including grievance ticket confirmations and tracking links) must be pre-approved on DLT with exact variable placeholders (`{#var#}`).
4. **PE-TM Linkage:** Link your Telemarketer (TM) / aggregator chain (e.g., Twilio's Indian DLT partner or domestic gateway such as Fast2SMS/MSG91/Gupshup) to your PE ID on the DLT portal.
5. **Domestic vs International Route:**
   - **Twilio International Route** (e.g., US/UK long-code or alphanumeric sender): Often blocked or filtered by Indian carriers, does not support domestic DLT headers reliably, and MMS (`media_url`) is **not supported** on Indian carrier A2P routes (which is why `SMS_MMS_FALLBACK_TO_TEXT=true` in `sms_service.py` is critical).
   - **Domestic Indian DLT Route:** Required for reliable production delivery in India.
6. **DND, Consent & Timing:**
   - **Transactional / Service Implicit** messages (citizen-initiated grievance ticket confirmations) are exempt from Promotional DND blocks and 9 AM–9 PM timing windows, provided DLT template approval is Service Implicit/Explicit.
   - **Political / Campaign SMS:** Strictly regulated in India (Election Commission / TRAI promotional rules). **Do not** activate any political or promotional SMS campaign without explicit provider authorization and legal review.

## 2. Implemented Technical Controls
- **Consent & Opt-Out (`ConsentRecord` table):**
  - Inbound `POST /sms/webhook/inbound` classifies `STOP`, `STOPALL`, `UNSUBSCRIBE`, `CANCEL`, `END`, `QUIT`, and Hindi/Marathi equivalents (`रोकें`, `बंद`, `बंद करें`) and marks `ConsentRecord.opted_out = True`.
  - `START`, `YES`, `UNSTOP`, `SUBSCRIBE`, `शुरू` re-enables consent (`opted_out = False, opted_in = True`).
  - `HELP`, `INFO`, `मदद`, `सहायता` is classified as `HELP`.
  - Outbound `POST /sms/send-ticket` checks `ConsentRecord` and rejects opted-out recipients with **HTTP `403`**.
- **Delivery Status Tracking:** Successful Twilio API submission returns `queued`, not `delivered`. Final delivery is tracked asynchronously via `POST /sms/webhook/status` into `SMSDeliveryRecord`.
