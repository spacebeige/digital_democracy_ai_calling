#!/usr/bin/env python3
"""Lightweight outbound local SIP call trigger using Asterisk ARI -> Zoiper -> live_conversation.py --sip."""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
import sys

from dotenv import load_dotenv

AWAAZ_DIR = Path(__file__).resolve().parent
REPO_ROOT = AWAAZ_DIR.parent
if str(AWAAZ_DIR) not in sys.path:
    sys.path.insert(0, str(AWAAZ_DIR))

load_dotenv(REPO_ROOT / ".env", override=False)

from src.ari_client import ARIClient  # noqa: E402


async def trigger_outbound_call(extension: str, caller_id: str) -> int:
    ari = ARIClient(
        username=os.getenv("ASTERISK_ARI_USERNAME", "awaaz_ari"),
        password=os.getenv("ASTERISK_ARI_PASSWORD", "0aebcb6c6511d36e0e44ab3a"),
        host=os.getenv("ASTERISK_HOST", "127.0.0.1"),
        ari_port=int(os.getenv("ASTERISK_ARI_PORT", "8088")),
        stasis_app=os.getenv("ASTERISK_STASIS_APP", "awaaz"),
    )
    connected = await ari.connect()
    if not connected:
        print("[ERROR] Could not connect to Asterisk ARI at 127.0.0.1:8088")
        return 1
    try:
        resp = await ari.originate_local_sip_call(extension=extension, caller_id=caller_id)
        if resp.get("status", 200) >= 400:
            print(f"[ERROR] Outbound originate failed: {resp}")
            return 1
        print(f"[OK] Originated outbound SIP call to PJSIP/{extension}: channel_id={resp.get('id')}")
        return 0
    finally:
        await ari.disconnect()


def main() -> int:
    parser = argparse.ArgumentParser(description="Originate a local AWAAZ outbound SIP call to Zoiper")
    parser.add_argument("--ext", default="1002", choices=["1001", "1002", "1003"], help="Local Zoiper extension")
    parser.add_argument("--caller-id", default="AWAAZ <3000>", help="Caller ID shown on Zoiper")
    args = parser.parse_args()
    return asyncio.run(trigger_outbound_call(args.ext, args.caller_id))


if __name__ == "__main__":
    raise SystemExit(main())
