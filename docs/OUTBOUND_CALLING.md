# Outbound Calling Guide (`awaaz/outbound_call.py` & `outbound_call_service.py`)

## Local SIP Extension Mode (Zoiper `1002`)
```bash
python3 awaaz/outbound_call.py --ext 1002 --mode grievance --language auto
python3 awaaz/outbound_call.py --ext 1002 --mode scheme_enquiry --language hi
```
- Verifies Asterisk ARI connectivity, `awaaz` Stasis registration, PJSIP endpoint `online` status, and no duplicate active channel.
- Creates a `VoiceSession` (`channel="asterisk_outbound"`), originates `PJSIP/1002` into `Stasis(awaaz,outbound)`, and tracks `INITIATING -> RINGING -> ANSWERED -> ACTIVE -> COMPLETED / BUSY / NO_ANSWER / CANCELLED / FAILED`.
- Uses the exact same `LiveConversationEngine` (`live_conversation.py`) as inbound calls.

## Mobile Number Mode (Provider-Backed)
```bash
python3 awaaz/outbound_call.py --mobile "+91XXXXXXXXXX" --mode grievance --language auto
```
Requires `OUTBOUND_SIP_TRUNK` or `TWILIO_VOICE_ENABLED=true`. Fails safely with exit code `1` if no authorized telephony provider is configured.
