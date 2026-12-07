"""Lightweight Asterisk ARI + AudioSocket I/O adapter for live_conversation.py.

Contains NO independent STT, NLP, or TTS clients — delegates every turn
directly to LiveConversationEngine in awaaz/live_conversation.py.
"""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
import sys
import tempfile
import uuid

from dotenv import load_dotenv
import numpy as np
import soundfile as sf

AWAAZ_DIR = Path(__file__).resolve().parent
REPO_ROOT = AWAAZ_DIR.parent
if str(AWAAZ_DIR) not in sys.path:
    sys.path.insert(0, str(AWAAZ_DIR))

load_dotenv(REPO_ROOT / ".env", override=False)

from live_conversation import LiveConversationEngine  # noqa: E402
from src.ari_client import ARIClient  # noqa: E402
from src.audiosocket_handler import AudioSocketHandler  # noqa: E402
from src.playback_manager import PlaybackManager, write_pcm16_wav  # noqa: E402
from src.session_store import AWAAZSession, SessionStore  # noqa: E402
from src.vad import VADProcessor  # noqa: E402

logger = logging.getLogger("awaaz.sip_adapter")
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")


class SIPAudioSocketAdapter:
    """Thin Asterisk ARI + AudioSocket bridge driving LiveConversationEngine."""

    def __init__(self) -> None:
        self.engine = LiveConversationEngine()
        self.sessions = SessionStore()
        self.audio_queue: asyncio.Queue = asyncio.Queue()
        self.playback_mgr = PlaybackManager(
            media_dir=os.getenv("AWAAZ_MEDIA_DIR") or (AWAAZ_DIR / "media")
        )
        self.vad = VADProcessor(aggressiveness=2, silence_ms=700, sample_rate=16000)
        self.ari = ARIClient(
            username=os.getenv("ASTERISK_ARI_USERNAME", "awaaz_ari"),
            password=os.getenv("ASTERISK_ARI_PASSWORD", "0aebcb6c6511d36e0e44ab3a"),
            host=os.getenv("ASTERISK_HOST", "127.0.0.1"),
            ari_port=int(os.getenv("ASTERISK_ARI_PORT", "8088")),
            stasis_app=os.getenv("ASTERISK_STASIS_APP", "awaaz"),
        )
        self._db_sessions: dict[str, tuple] = {}  # awaaz_session_id -> (db, db_session_id)
        self._call_resources: dict[str, dict[str, str]] = {}

    async def run(self) -> None:
        ok = await self.ari.connect()
        if not ok:
            raise RuntimeError("Failed to connect to Asterisk ARI")

        async def _on_event(event_type: str, event: dict):
            if event_type == "StasisStart":
                await self._on_stasis_start(event)
            elif event_type == "StasisEnd":
                await self._on_stasis_end(event)

        async def _handle_audiosocket(reader, writer):
            await AudioSocketHandler(reader, writer, self.sessions, self.audio_queue).handle()

        audiosocket_host = os.getenv("AUDIOSOCKET_HOST", "0.0.0.0")
        audiosocket_port = int(os.getenv("AUDIOSOCKET_PORT", "8090"))
        server = await asyncio.start_server(_handle_audiosocket, audiosocket_host, audiosocket_port)
        logger.info(
            "SIPAudioSocketAdapter ready (engine=live_conversation.py, media_dir=%s, AudioSocket=%s:%s)",
            self.playback_mgr.media_dir,
            audiosocket_host,
            audiosocket_port,
        )

        ari_task = asyncio.create_task(self.ari.listen_events(_on_event))
        workers = [asyncio.create_task(self._worker(i)) for i in range(4)]
        async with server:
            await asyncio.gather(ari_task, server.serve_forever(), *workers)

    async def _play_wav_over_ari(self, session: AWAAZSession, wav_path: str) -> None:
        data, sr = sf.read(wav_path, dtype="int16")
        if data.ndim > 1:
            data = data[:, 0]
        pcm_bytes = np.asarray(data, dtype=np.int16).tobytes()
        session.turn_number += 1
        await self.playback_mgr.play_tts_file(session, pcm_bytes, self.ari, src_rate=int(sr))

    async def _on_stasis_start(self, event: dict) -> None:
        channel = event.get("channel", {})
        channel_id = channel.get("id")
        channel_name = channel.get("name", "")
        if channel_name.startswith(("AudioSocket/", "UnicastRTP/")):
            return

        app_args = event.get("args") or []
        direction = "outbound" if "outbound" in app_args else "inbound"
        caller_num = (channel.get("caller") or {}).get("number") or "sip-citizen"
        logger.info("StasisStart (%s): channel=%s caller=%s", direction, channel_id, caller_num)

        await self.ari.answer_channel(channel_id)
        call_uuid = str(uuid.uuid4())
        session = await self.sessions.create(channel_id)
        session.caller_ani = caller_num
        await self.sessions.bind_uuid(session.session_id, call_uuid)

        bridge_id = await self.ari.create_bridge("mixing")
        ext_channel_id = None
        if bridge_id:
            await self.ari.add_channel_to_bridge(bridge_id, channel_id)
            ext_host = os.getenv("ASTERISK_EXTERNAL_MEDIA_HOST", "host.docker.internal:8090")
            ext_channel_id = await self.ari.create_external_media(
                external_host=ext_host,
                fmt="slin16",
                encapsulation="audiosocket",
                transport="tcp",
                data=call_uuid,
            )
            if ext_channel_id:
                await self.ari.add_channel_to_bridge(bridge_id, ext_channel_id)

        self._call_resources[session.session_id] = {
            "bridge_id": bridge_id or "",
            "ext_channel_id": ext_channel_id or "",
            "call_uuid": call_uuid,
            "direction": direction,
        }

        db, db_sess = self.engine.open_session(
            citizen_id=caller_num,
            language="en",
            channel=f"asterisk_{direction}",
        )
        self._db_sessions[session.session_id] = (db, db_sess.id)

        greeting = (
            "Hello, this is AWAAZ calling from Digital Democracy. How can I assist you with any civic issue or government scheme today?"
            if direction == "outbound"
            else "Hello, welcome to AWAAZ. Please tell me about your civic issue or government scheme question."
        )
        greet_wav = os.path.join(tempfile.gettempdir(), f"awaaz_greet_{session.session_id[:8]}.wav")
        try:
            if await self.engine.synthesize_greeting(greeting, greet_wav, language="en"):
                await self._play_wav_over_ari(session, greet_wav)
        finally:
            if os.path.exists(greet_wav):
                try:
                    os.remove(greet_wav)
                except OSError:
                    pass

    async def _on_stasis_end(self, event: dict) -> None:
        channel = event.get("channel", {})
        channel_id = channel.get("id")
        channel_name = channel.get("name", "")
        if channel_name.startswith(("AudioSocket/", "UnicastRTP/")):
            return

        session = await self.sessions.get_by_channel(channel_id)
        if not session:
            return
        logger.info("StasisEnd: channel=%s session=%s", channel_id, session.session_id)
        await self._finalize_session(session, interrupted=(session.state != "CLOSING"))

    async def _finalize_session(self, session: AWAAZSession, *, interrupted: bool) -> None:
        pair = self._db_sessions.pop(session.session_id, None)
        if pair:
            db, db_sid = pair
            try:
                self.engine.close_session(db, db_sid, interrupted=interrupted)
            finally:
                db.close()

        res = self._call_resources.pop(session.session_id, None)
        if res:
            if res.get("ext_channel_id"):
                await self.ari.hangup_channel(res["ext_channel_id"])
            if res.get("bridge_id"):
                await self.ari.destroy_bridge(res["bridge_id"])

        self.playback_mgr.cleanup_session_files(session.session_id)
        await self.sessions.remove(session.session_id)

    async def _worker(self, worker_id: int) -> None:
        logger.info("SIP audio worker %d started", worker_id)
        while True:
            session_id, audio_bytes = await self.audio_queue.get()
            session = await self.sessions.get(session_id)
            if not session or not session.is_active:
                continue

            utterance = self.vad.process_chunk(audio_bytes)
            if utterance is None or len(utterance) == 0:
                continue

            pair = self._db_sessions.get(session.session_id)
            if not pair:
                continue
            db, db_sid = pair

            in_wav = os.path.join(tempfile.gettempdir(), f"awaaz_sip_in_{session.session_id[:8]}_{uuid.uuid4().hex[:6]}.wav")
            out_wav = os.path.join(tempfile.gettempdir(), f"awaaz_sip_out_{session.session_id[:8]}_{uuid.uuid4().hex[:6]}.wav")
            try:
                write_pcm16_wav(in_wav, utterance.tobytes(), sample_rate=16000, channels=1)
                result = await self.engine.process_wav_turn(
                    db,
                    session_id=db_sid,
                    wav_path=in_wav,
                    out_wav_path=out_wav,
                )
                if not result:
                    continue

                if result.get("tts_ok"):
                    await self._play_wav_over_ari(session, out_wav)

                if result.get("ticket_number") or result.get("session_status") == "COMPLETED":
                    session.ticket_id = result.get("ticket_number") or session.ticket_id
                    session.state = "CLOSING"
                    await self.ari.hangup_channel(session.channel_id)
                    await self._finalize_session(session, interrupted=False)
            except Exception as exc:
                logger.error("SIP turn processing error: %s", exc, exc_info=True)
            finally:
                for path in (in_wav, out_wav):
                    if os.path.exists(path):
                        try:
                            os.remove(path)
                        except OSError:
                            pass


async def run_sip_adapter() -> None:
    adapter = SIPAudioSocketAdapter()
    await adapter.run()


if __name__ == "__main__":
    asyncio.run(run_sip_adapter())
