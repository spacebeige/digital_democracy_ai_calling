"""Lightweight Asterisk ARI + AudioSocket I/O adapter for live_conversation.py.

Contains NO independent STT, NLP, or TTS clients — delegates every turn
directly to LiveConversationEngine in awaaz/live_conversation.py.
"""

from __future__ import annotations

import asyncio
import audioop
import fcntl
import logging
import os
from pathlib import Path
import sys
import tempfile
import time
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

_FALLBACK_REPLY = {
    "hi": "क्षमा करें, अभी प्रोसेसिंग में समय लग रहा है। कृपया अपनी बात फिर से दोहराएं।",
    "mr": "माफ करा, सध्या प्रक्रिया करण्यात अडचण येत आहे. कृपया पुन्हा सांगा.",
    "en": "Sorry, I am having trouble processing that right now. Please repeat your request.",
}


class SingleInstanceLock:
    """Prevent duplicate SIP/AudioSocket voice engines from running concurrently."""

    def __init__(self, lock_path: Path):
        self.lock_path = lock_path
        self._fp = None

    def acquire(self) -> None:
        self._fp = open(self.lock_path, "w")
        try:
            fcntl.flock(self._fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._fp.write(str(os.getpid()))
            self._fp.flush()
        except BlockingIOError as exc:
            raise RuntimeError(
                f"Another AWAAZ SIP AudioSocket adapter is already running (lock: {self.lock_path})"
            ) from exc

    def release(self) -> None:
        if self._fp:
            try:
                fcntl.flock(self._fp.fileno(), fcntl.LOCK_UN)
                self._fp.close()
            except OSError:
                pass
            self._fp = None


class SIPAudioSocketAdapter:
    """Thin Asterisk ARI + AudioSocket bridge driving LiveConversationEngine."""

    def __init__(self) -> None:
        self.engine = LiveConversationEngine()
        self.sessions = SessionStore()
        self.audio_queue: asyncio.Queue = asyncio.Queue()
        self.playback_mgr = PlaybackManager(
            media_dir=os.getenv("AWAAZ_MEDIA_DIR") or (AWAAZ_DIR / "media")
        )
        self.ari = ARIClient(
            username=os.getenv("ASTERISK_ARI_USERNAME", "awaaz_ari"),
            password=os.getenv("ASTERISK_ARI_PASSWORD", "0aebcb6c6511d36e0e44ab3a"),
            host=os.getenv("ASTERISK_HOST", "127.0.0.1"),
            ari_port=int(os.getenv("ASTERISK_ARI_PORT", "8088")),
            stasis_app=os.getenv("ASTERISK_STASIS_APP", "awaaz"),
        )
        self._db_sessions: dict[str, tuple] = {}  # awaaz_session_id -> (db, db_session_id)
        self._call_resources: dict[str, dict[str, str]] = {}
        self._vads: dict[str, VADProcessor] = {}
        self._ratecv_states: dict[str, tuple] = {}
        self._rx_frame_counts: dict[str, int] = {}
        self._lock = SingleInstanceLock(AWAAZ_DIR / ".sip_adapter.pid")

    async def run(self) -> None:
        self._lock.acquire()
        try:
            async def _handle_audiosocket(reader, writer):
                await AudioSocketHandler(reader, writer, self.sessions, self.audio_queue).handle()

            audiosocket_host = os.getenv("AUDIOSOCKET_HOST", "0.0.0.0")
            audiosocket_port = int(os.getenv("AUDIOSOCKET_PORT", "8090"))
            server = await asyncio.start_server(_handle_audiosocket, audiosocket_host, audiosocket_port)
            logger.info("[AUDIOSOCKET] Listening on %s:%s", audiosocket_host, audiosocket_port)

            ari_task = asyncio.create_task(self._ari_loop())
            workers = [asyncio.create_task(self._worker(i)) for i in range(4)]
            async with server:
                await asyncio.gather(ari_task, server.serve_forever(), *workers)
        finally:
            self._lock.release()
            try:
                (AWAAZ_DIR / ".sip_adapter.pid").unlink(missing_ok=True)
            except OSError:
                pass

    async def _ari_loop(self) -> None:
        """Maintain persistent ARI WebSocket connection with startup validation and reconnect."""
        async def _on_event(event_type: str, event: dict):
            if event_type == "StasisStart":
                await self._on_stasis_start(event)
            elif event_type == "StasisEnd":
                await self._on_stasis_end(event)

        while True:
            try:
                ok = await self.ari.connect()
                if ok:
                    if await self.ari.is_app_registered():
                        logger.info("[ARI] Application %s registered", self.ari.stasis_app)
                        logger.info("[READY] AWAAZ inbound calling ready (engine=live_conversation.py, media_dir=%s)", self.playback_mgr.media_dir)
                    else:
                        logger.error("[ARI] Application %s NOT registered in Asterisk", self.ari.stasis_app)
                    await self.ari.listen_events(_on_event)
                    logger.warning("[ARI] WebSocket stream ended; reconnecting in 3s...")
                else:
                    logger.warning("[ARI] Connection failed; retrying in 3s...")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("[ARI] Loop error (%s); reconnecting in 3s...", exc)
            await self.ari.disconnect()
            await asyncio.sleep(3.0)

    async def _play_wav_over_ari(self, session: AWAAZSession, wav_path: str, call_id: str) -> None:
        data, sr = sf.read(wav_path, dtype="int16")
        if data.ndim > 1:
            data = data[:, 0]
        pcm_bytes = np.asarray(data, dtype=np.int16).tobytes()
        session.turn_number += 1
        t0 = time.monotonic()
        logger.info("[AUDIO_TX] call_id=%s session_id=%s sr=%s bytes=%s", call_id, session.session_id, sr, len(pcm_bytes))
        pb_id = await self.playback_mgr.play_tts_file(session, pcm_bytes, self.ari, src_rate=int(sr))
        logger.info(
            "[PLAYBACK_DONE] call_id=%s session_id=%s playback_id=%s elapsed_ms=%.0f",
            call_id,
            session.session_id,
            pb_id,
            (time.monotonic() - t0) * 1000,
        )

    async def _on_stasis_start(self, event: dict) -> None:
        channel = event.get("channel", {})
        channel_id = channel.get("id")
        channel_name = channel.get("name", "")
        if channel_name.startswith(("AudioSocket/", "UnicastRTP/")):
            return

        app_args = event.get("args") or []
        direction = "outbound" if "outbound" in app_args else "inbound"
        caller_num = (channel.get("caller") or {}).get("number") or "sip-citizen"
        call_uuid = str(uuid.uuid4())

        await self.ari.answer_channel(channel_id)
        session = await self.sessions.create(channel_id)
        session.caller_ani = caller_num
        await self.sessions.bind_uuid(session.session_id, call_uuid)
        self._vads[session.session_id] = VADProcessor(aggressiveness=2, silence_ms=700, sample_rate=16000)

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

        db, db_sess = await asyncio.to_thread(
            self.engine.open_session,
            citizen_id=caller_num,
            language="en",
            channel=f"asterisk_{direction}",
        )
        self._db_sessions[session.session_id] = (db, db_sess.id)
        self._call_resources[session.session_id] = {
            "bridge_id": bridge_id or "",
            "ext_channel_id": ext_channel_id or "",
            "call_uuid": call_uuid,
            "audiosocket_uuid": call_uuid,
            "caller_channel_id": channel_id,
            "voice_session_id": session.session_id,
            "database_session_id": db_sess.id,
            "direction": direction,
        }
        logger.info(
            "[CALL] [SESSION] direction=%s caller_channel_id=%s external_media_channel_id=%s "
            "bridge_id=%s call_uuid=%s audiosocket_uuid=%s voice_session_id=%s database_session_id=%s",
            direction,
            channel_id,
            ext_channel_id,
            bridge_id,
            call_uuid,
            call_uuid,
            session.session_id,
            db_sess.id,
        )

        greeting = (
            "Hello, this is AWAAZ calling from Digital Democracy. How can I assist you with any civic issue or government scheme today?"
            if direction == "outbound"
            else "Hello, welcome to AWAAZ. Please tell me about your civic issue or government scheme question."
        )
        greet_wav = os.path.join(tempfile.gettempdir(), f"awaaz_greet_{session.session_id[:8]}.wav")
        try:
            t_tts = time.monotonic()
            logger.info("[TTS_START] call_id=%s session_id=%s greeting=True", call_uuid, db_sess.id)
            if await asyncio.wait_for(self.engine.synthesize_greeting(greeting, greet_wav, language="en"), timeout=20.0):
                logger.info("[TTS_DONE] call_id=%s session_id=%s elapsed_ms=%.0f", call_uuid, db_sess.id, (time.monotonic() - t_tts) * 1000)
                await self._play_wav_over_ari(session, greet_wav, call_uuid)
        except Exception as exc:
            logger.warning("[TTS_DONE] Greeting TTS failed for %s: %s", db_sess.id, exc)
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
        logger.info("[CALL] StasisEnd channel=%s session_id=%s", channel_id, session.session_id)
        await self._finalize_session(session, interrupted=(session.state != "CLOSING"))

    async def _finalize_session(self, session: AWAAZSession, *, interrupted: bool) -> None:
        self._vads.pop(session.session_id, None)
        self._ratecv_states.pop(session.session_id, None)
        self._rx_frame_counts.pop(session.session_id, None)

        pair = self._db_sessions.pop(session.session_id, None)
        if pair:
            db, db_sid = pair
            try:
                self.engine.close_session(db, db_sid, interrupted=interrupted)
                logger.info("[DB_COMMIT] Finalized session_id=%s interrupted=%s", db_sid, interrupted)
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

    def _normalize_pcm_to_16k(self, session_id: str, audio_bytes: bytes) -> bytes:
        """Resample 8kHz AudioSocket frames (<=320B) to 16kHz PCM16 for VAD/Whisper."""
        if len(audio_bytes) <= 320 and len(audio_bytes) % 2 == 0:
            state = self._ratecv_states.get(session_id)
            converted, new_state = audioop.ratecv(audio_bytes, 2, 1, 8000, 16000, state)
            self._ratecv_states[session_id] = new_state
            return converted
        return audio_bytes

    def _log_sms_status_for_sip_ticket(self, session: AWAAZSession, ticket_number: str) -> None:
        """Never fabricate a phone number from a SIP extension; log dry-run/pending status."""
        ani = (session.caller_ani or "").strip()
        is_e164_mobile = ani.startswith("+") and len(ani) >= 10
        if not is_e164_mobile:
            logger.info(
                "[SESSION] SMS notification pending/dry-run for ticket=%s (local SIP extension '%s' has no mobile number)",
                ticket_number,
                ani,
            )

    async def _worker(self, worker_id: int) -> None:
        logger.info("SIP audio worker %d started", worker_id)
        while True:
            session_id, raw_audio_bytes = await self.audio_queue.get()
            session = await self.sessions.get(session_id)
            if not session or not session.is_active:
                continue

            res = self._call_resources.get(session.session_id, {})
            call_uuid = res.get("call_uuid", session.session_id)
            cnt = self._rx_frame_counts.get(session.session_id, 0) + 1
            self._rx_frame_counts[session.session_id] = cnt
            if cnt == 1 or cnt % 100 == 0:
                samples = np.frombuffer(raw_audio_bytes, dtype=np.int16) if len(raw_audio_bytes) >= 2 else np.array([0], dtype=np.int16)
                rms = float(np.sqrt(np.mean(samples.astype(np.float32) ** 2))) if len(samples) else 0.0
                logger.info(
                    "[AUDIO_RX] call_uuid=%s database_session_id=%s frame_type=0x10 frames=%d bytes=%d rms=%.1f vad_active=%s",
                    call_uuid,
                    (self._db_sessions.get(session.session_id) or (None, None))[1],
                    cnt,
                    len(raw_audio_bytes),
                    rms,
                    getattr(self._vads.get(session.session_id), "in_speech", False),
                )

            pcm_16k = self._normalize_pcm_to_16k(session.session_id, raw_audio_bytes)
            vad = self._vads.get(session.session_id)
            if not vad:
                continue

            utterance = vad.process_chunk(pcm_16k)
            if utterance is None or len(utterance) == 0:
                continue

            pair = self._db_sessions.get(session.session_id)
            if not pair:
                continue
            db, db_sid = pair
            logger.info("[VAD] call_id=%s session_id=%s samples=%s", call_uuid, db_sid, len(utterance))

            in_wav = os.path.join(tempfile.gettempdir(), f"awaaz_sip_in_{session.session_id[:8]}_{uuid.uuid4().hex[:6]}.wav")
            out_wav = os.path.join(tempfile.gettempdir(), f"awaaz_sip_out_{session.session_id[:8]}_{uuid.uuid4().hex[:6]}.wav")
            try:
                write_pcm16_wav(in_wav, utterance.tobytes(), sample_rate=16000, channels=1)

                t_stt = time.monotonic()
                logger.info("[STT_START] call_id=%s session_id=%s", call_uuid, db_sid)
                stt_res = await asyncio.wait_for(self.engine.stt.transcribe(in_wav, language="auto"), timeout=20.0)
                if not stt_res or not (stt_res.text or "").strip():
                    logger.info("[STT_DONE] call_id=%s session_id=%s empty=True", call_uuid, db_sid)
                    continue
                transcript = stt_res.text.strip()
                logger.info(
                    "[STT_DONE] call_id=%s session_id=%s lang=%s elapsed_ms=%.0f text=%r",
                    call_uuid,
                    db_sid,
                    stt_res.detected_language,
                    (time.monotonic() - t_stt) * 1000,
                    transcript[:80],
                )

                if not session.is_active:
                    continue

                t_nlp = time.monotonic()
                logger.info("[NLP_START] call_id=%s session_id=%s", call_uuid, db_sid)
                from app.services import voice_session_service as session_svc

                turn_result = await asyncio.wait_for(
                    asyncio.to_thread(
                        session_svc.process_turn,
                        db,
                        session_id=db_sid,
                        transcript=transcript,
                        detected_language=stt_res.detected_language,
                        transcription_provider=stt_res.provider or "groq_whisper",
                        speaker_id="SPEAKER_1",
                    ),
                    timeout=25.0,
                )
                logger.info(
                    "[NLP_DONE] [DB_COMMIT] call_id=%s session_id=%s workflow=%s ticket=%s elapsed_ms=%.0f",
                    call_uuid,
                    db_sid,
                    turn_result.get("active_workflow"),
                    turn_result.get("ticket_number"),
                    (time.monotonic() - t_nlp) * 1000,
                )

                if not session.is_active:
                    continue

                reply = turn_result["response_text"]
                reply_lang = turn_result["detected_language"]
                tts_lang = "hi" if reply_lang == "hinglish" else reply_lang

                t_tts = time.monotonic()
                logger.info("[TTS_START] call_id=%s session_id=%s lang=%s", call_uuid, db_sid, tts_lang)
                tts_ok = await asyncio.wait_for(
                    self.engine.tts.synthesize(reply, out_wav, language=tts_lang),
                    timeout=20.0,
                )
                logger.info("[TTS_DONE] call_id=%s session_id=%s ok=%s elapsed_ms=%.0f", call_uuid, db_sid, tts_ok, (time.monotonic() - t_tts) * 1000)

                if tts_ok and os.path.exists(out_wav) and session.is_active:
                    await self._play_wav_over_ari(session, out_wav, call_uuid)

                if turn_result.get("ticket_number"):
                    self._log_sms_status_for_sip_ticket(session, turn_result["ticket_number"])
                    session.ticket_id = turn_result["ticket_number"]
                    session.state = "CLOSING"
                    await self.ari.hangup_channel(session.channel_id)
                    await self._finalize_session(session, interrupted=False)
                elif turn_result.get("session_status") == "COMPLETED":
                    session.state = "CLOSING"
                    await self.ari.hangup_channel(session.channel_id)
                    await self._finalize_session(session, interrupted=False)
            except asyncio.TimeoutError:
                logger.warning("[CALL] Provider timeout for call_id=%s session_id=%s", call_uuid, db_sid)
                fb_lang = session.lang if session.lang in _FALLBACK_REPLY else "en"
                if await self.engine.synthesize_greeting(_FALLBACK_REPLY[fb_lang], out_wav, language=fb_lang):
                    await self._play_wav_over_ari(session, out_wav, call_uuid)
            except Exception as exc:
                logger.error("[CALL] SIP turn error call_id=%s session_id=%s: %s", call_uuid, db_sid, exc, exc_info=True)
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
