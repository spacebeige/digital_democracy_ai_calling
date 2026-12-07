#!/usr/bin/env python3
"""CLI for initiating authorized outbound AWAAZ calls via Asterisk ARI -> live_conversation.py --sip."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import sys

AWAAZ_DIR = Path(__file__).resolve().parent
if str(AWAAZ_DIR) not in sys.path:
    sys.path.insert(0, str(AWAAZ_DIR))

from outbound_call_service import OutboundCallRequest, OutboundCallService  # noqa: E402


def _load_metadata(raw: str | None) -> dict:
    if not raw:
        return {}
    p = Path(raw)
    if p.exists() and p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return json.loads(raw)


def main() -> int:
    parser = argparse.ArgumentParser(description="Originate an outbound AWAAZ call via Asterisk ARI")
    dest_grp = parser.add_mutually_exclusive_group(required=True)
    dest_grp.add_argument("--ext", choices=["1001", "1002", "1003"], help="Local Zoiper SIP extension")
    dest_grp.add_argument("--mobile", help="Verified E.164 mobile number (requires configured SIP trunk/provider)")

    parser.add_argument("--mode", default="grievance", choices=["grievance", "scheme_enquiry", "general"])
    parser.add_argument("--language", default="auto", choices=["auto", "hi", "mr", "en"])
    parser.add_argument("--citizen-name", default=None)
    parser.add_argument("--context", default=None, help="Optional initial grievance or scheme context")
    parser.add_argument("--campaign-ref", default=None)
    parser.add_argument("--metadata", default=None, help="Optional JSON file path or JSON string")
    parser.add_argument("--caller-id", default="AWAAZ <3000>")
    parser.add_argument("--idempotency-key", default=None, help="Optional idempotency key to prevent duplicate calls")
    parser.add_argument("--consent", action="store_true", help="Confirm citizen consent (required for --mobile)")
    parser.add_argument("--no-wait", action="store_true", help="Return immediately after RINGING")
    args = parser.parse_args()

    req = OutboundCallRequest(
        destination=args.ext or args.mobile,
        destination_type="sip_extension" if args.ext else "mobile_number",
        mode=args.mode,
        language=args.language,
        citizen_name=args.citizen_name,
        initial_context=args.context,
        campaign_ref=args.campaign_ref,
        idempotency_key=args.idempotency_key,
        consent_given=True if args.ext else bool(args.consent),
        metadata=_load_metadata(args.metadata),
    )

    svc = OutboundCallService()
    res = asyncio.run(svc.originate(req, caller_id=args.caller_id, wait_for_answer=not args.no_wait))
    print(f"[OUTBOUND] status={res.status} ok={res.ok} session_id={res.session_id} channel_id={res.channel_id} call_uuid={res.call_uuid}")
    if res.error:
        print(f"[OUTBOUND_INFO] {res.error}")
    return 0 if res.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
