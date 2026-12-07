"""Lightweight Asterisk ARI + AudioSocket I/O adapter for live_conversation.py.

Contains NO independent STT, NLP, or TTS clients — delegates every turn
directly to LiveConversationEngine in awaaz/live_conversation.py.
"""

from __future__ import annotations

import asyncio
import audioop
import fcntl
import json
import logging
import os
from pathlib import Path
import shutil
import signal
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
    """Prevent duplicate SIP/AudioSocket voice engines and manage PID/health metadata."""

    def __init__(self, lock_path: Path):
        self.lock_path = lock_path
        self.meta_path = lock_path.with_suffix(".state.json")
        self._fp = None

    def read_metadata(self) -> dict:
        if self.meta_path.exists():
            try:
                return json.loads(self.meta_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        if self.lock_path.exists():
            try:
                txt = self.lock_path.read_text(encoding="utf-8").strip()
                if txt.isdigit():
                    return {"pid": int(txt)}
            except Exception:
                pass
        return {}

    @staticmethod
    def is_pid_alive(pid: int | None) -> bool:
        if not pid or pid <= 0:
            return False
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def is_locked_by_live_process(self) -> tuple[bool, dict]:
        meta = self.read_metadata()
        pid = meta.get("pid")
        if not self.lock_path.exists():
            return False, meta
        fp = open(self.lock_path, "a+")
        try:
            fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            # Lock succeeded -> previous owner died
            fcntl.flock(fp.fileno(), fcntl.LOCK_UN)
            return False, meta
        except BlockingIOError:
            return self.is_pid_alive(pid), meta
        finally:
            fp.close()

    def acquire(self) -> None:
        self._fp = open(self.lock_path, "a+")
        try:
            fcntl.flock(self._fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._fp.seek(0)
            self._fp.truncate()
            self._fp.write(str(os.getpid()))
            self._fp.flush()
            self.meta_path.write_text(
                json.dumps(
                    {
                        "pid": os.getpid(),
                        "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "command": " ".join(sys.argv),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        except BlockingIOError as exc:
            meta = self.read_metadata()
            pid = meta.get("pid")
            self._fp.close()
            self._fp = None
            raise RuntimeError(
                f"AWAAZ SIP AudioSocket adapter is already running (PID={pid}, lock={self.lock_path})"
            ) from exc

    def release(self) -> None:
        if self._fp:
            try:
                fcntl.flock(self._fp.fileno(), fcntl.LOCK_UN)
                self._fp.close()
            except OSError:
                pass
            self._fp = None
        for p in (self.lock_path, self.meta_path):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass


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
        self._rx_byte_counts: dict[str, int] = {}
        self._diag_enabled = os.getenv("AWAAZ_DIAGNOSTIC_RECORDINGS", "1").lower() in {"1", "true", "yes"}
        self._diag_root = Path(self.playback_mgr.media_dir) / "calls"
        self._lock = SingleInstanceLock(AWAAZ_DIR / ".sip_adapter.pid")

    async def run(self) -> None:
        locked, meta = self._lock.is_locked_by_live_process()
        if locked:
            logger.info(
                "[READY] AWAAZ canonical SIP engine is already running cleanly (PID=%s). "
                "Use --status, --stop, or --restart.",
                meta.get("pid"),
            )
            return

        self._lock.acquire()
        loop = asyncio.get_running_loop()
        stop_event = asyncio.Event()

        def _request_shutdown(sig_name: str):
            logger.info("[SHUTDOWN] Received %s; releasing lock and shutting down cleanly...", sig_name)
            stop_event.set()

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, _request_shutdown, sig.name)
            except NotImplementedError:
                pass

        try:
            async def _handle_audiosocket(reader, writer):
                await AudioSocketHandler(reader, writer, self.sessions, self.audio_queue).handle()

            audiosocket_host = os.getenv("AUDIOSOCKET_HOST", "0.0.0.0")
            audiosocket_port = int(os.getenv("AUDIOSOCKET_PORT", "8090"))
            server = await asyncio.start_server(_handle_audiosocket, audiosocket_host, audiosocket_port)
            logger.info("[AUDIOSOCKET] Listening on %s:%s", audiosocket_host, audiosocket_port)

            ari_task = asyncio.create_task(self._ari_loop())
            workers = [asyncio.create_task(self._worker(i)) for i in range(4)]
            stop_task = asyncio.create_task(stop_event.wait())
            async with server:
                done, pending = await asyncio.wait(
                    [ari_task, stop_task, *workers],
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                await self.ari.disconnect()
        finally:
            self._lock.release()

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

        existing_db_sid = None
        pref_lang = "en"
        if direction == "outbound":
            existing_db_sid = (await self.ari.send_command("GET", f"channels/{channel_id}/variable?variable=AWAAZ_DB_SESSION_ID")).get("value") or None
            pref = (await self.ari.send_command("GET", f"channels/{channel_id}/variable?variable=AWAAZ_PREFERRED_LANG")).get("value") or "en"
            pref_lang = "en" if pref == "auto" else pref

        if existing_db_sid:
            from app.database import SessionLocal
            from app.models import VoiceSession
            db = SessionLocal()
            db_sess = db.query(VoiceSession).filter(VoiceSession.id == existing_db_sid).first()
            if not db_sess:
                db.close()
                db, db_sess = await asyncio.to_thread(
                    self.engine.open_session,
                    citizen_id=caller_num,
                    language=pref_lang,
                    channel=f"asterisk_{direction}",
                )
        else:
            db, db_sess = await asyncio.to_thread(
                self.engine.open_session,
                citizen_id=caller_num,
                language=pref_lang,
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

        outbound_greetings = {
            "hi": "नमस्ते, मैं AWAAZ नागरिक सहायता प्रणाली से बोल रहा हूँ। क्या अभी बात करने का सही समय है? कृपया बताएं मैं आपकी क्या मदद कर सकता हूँ।",
            "mr": "नमस्कार, मी AWAAZ नागरिक सहाय्य प्रणालीतून बोलत आहे. आता बोलणे सोयीचे आहे का? कृपया सांगा मी तुम्हाला कशी मदत करू शकेन.",
            "en": "Hello, this is AWAAZ, the citizen assistance system. Is this a convenient time to speak? Please tell me what issue or government service you need help with.",
        }
        greeting = (
            outbound_greetings.get(pref_lang, outbound_greetings["en"])
            if direction == "outbound"
            else "Hello, welcome to AWAAZ. Please tell me about your civic issue or government scheme question."
        )
        greet_wav = os.path.join(tempfile.gettempdir(), f"awaaz_greet_{session.session_id[:8]}.wav")
        try:
            t_tts = time.monotonic()
            logger.info("[TTS_START] call_id=%s session_id=%s greeting=True", call_uuid, db_sess.id)
            if await asyncio.wait_for(self.engine.synthesize_greeting(greeting, greet_wav, language=pref_lang), timeout=20.0):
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
        self._rx_byte_counts.pop(session.session_id, None)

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

    def _record_turn_diagnostics(
        self,
        *,
        db_session_id: str,
        call_uuid: str,
        caller_ext: str,
        turn_num: int,
        in_wav: str,
        out_wav: str,
        meta_entry: dict,
    ) -> None:
        """Persist optional per-turn diagnostic audio & latency metadata under awaaz/media/calls/{session_id}/."""
        if not self._diag_enabled:
            return
        try:
            call_dir = self._diag_root / db_session_id
            call_dir.mkdir(parents=True, exist_ok=True)
            if in_wav and os.path.exists(in_wav):
                shutil.copy2(in_wav, call_dir / f"turn_{turn_num:03d}_stt_input.wav")
            if out_wav and os.path.exists(out_wav):
                shutil.copy2(out_wav, call_dir / f"turn_{turn_num:03d}_tts_raw.wav")

            meta_path = call_dir / "metadata.json"
            if meta_path.exists():
                doc = json.loads(meta_path.read_text(encoding="utf-8"))
            else:
                doc = {
                    "session_id": db_session_id,
                    "call_uuid": call_uuid,
                    "caller_extension": caller_ext,
                    "turns": [],
                }
            doc["turns"].append({"turn": turn_num, **meta_entry})
            meta_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

            # Retention: keep at most 20 most recent call diagnostic folders
            dirs = sorted(
                [p for p in self._diag_root.iterdir() if p.is_dir()],
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for old_dir in dirs[20:]:
                shutil.rmtree(old_dir, ignore_errors=True)
        except Exception as exc:
            logger.warning("Diagnostic recording write skipped: %s", exc)

    def _normalize_pcm_to_16k(self, session_id: str, audio_bytes: bytes) -> bytes:
        """Resample 8kHz AudioSocket frames (<=320B) to 16kHz PCM16 for VAD/Whisper."""
        if len(audio_bytes) <= 320 and len(audio_bytes) % 2 == 0:
            state = self._ratecv_states.get(session_id)
            converted, new_state = audioop.ratecv(audio_bytes, 2, 1, 8000, 16000, state)
            self._ratecv_states[session_id] = new_state
            if getattr(self, "_rx_frame_counts", {}).get(session_id, 0) == 1:
                logger.info("[AUDIO_RESAMPLE] session_id=%s src_sr=8000 dst_sr=16000 in_bytes=%d out_bytes=%d", session_id, len(audio_bytes), len(converted))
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
            total_bytes = self._rx_byte_counts.get(session.session_id, 0) + len(raw_audio_bytes)
            self._rx_byte_counts[session.session_id] = total_bytes
            if cnt == 1 or cnt % 100 == 0:
                samples = np.frombuffer(raw_audio_bytes, dtype=np.int16) if len(raw_audio_bytes) >= 2 else np.array([0], dtype=np.int16)
                rms = float(np.sqrt(np.mean(samples.astype(np.float32) ** 2))) if len(samples) else 0.0
                peak = int(np.max(np.abs(samples))) if len(samples) else 0
                vad_active = getattr(self._vads.get(session.session_id), "in_speech", False)
                state_tag = "[AUDIO_RX_ACTIVE]" if rms > 50.0 else "[AUDIO_RX_SILENCE]"
                logger.info(
                    "[AUDIO_RX] [AUDIO_RX_RMS] %s call_uuid=%s database_session_id=%s frame_type=0x10 frames=%d total_bytes=%d rms=%.1f peak=%d vad_active=%s",
                    state_tag,
                    call_uuid,
                    (self._db_sessions.get(session.session_id) or (None, None))[1],
                    cnt,
                    total_bytes,
                    rms,
                    peak,
                    vad_active,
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
                speech_dur_s = len(utterance) / 16000.0
                logger.info(
                    "[STT_START] [STT_AUDIO_READY] call_id=%s session_id=%s sr=16000 duration_s=%.2f bytes=%d",
                    call_uuid,
                    db_sid,
                    speech_dur_s,
                    os.path.getsize(in_wav),
                )

                t_stt = time.monotonic()
                stt_res = await asyncio.wait_for(self.engine.stt.transcribe(in_wav, language="auto"), timeout=20.0)
                stt_ms = (time.monotonic() - t_stt) * 1000
                if not stt_res or not (stt_res.text or "").strip():
                    logger.info("[STT_DONE] call_id=%s session_id=%s empty=True elapsed_ms=%.0f", call_uuid, db_sid, stt_ms)
                    continue
                transcript = stt_res.text.strip()
                logger.info(
                    "[STT_DONE] [STT_LANGUAGE] [STT_TEXT] call_id=%s session_id=%s lang=%s elapsed_ms=%.0f text=%r",
                    call_uuid,
                    db_sid,
                    stt_res.detected_language,
                    stt_ms,
                    transcript[:120],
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
                nlp_ms = (time.monotonic() - t_nlp) * 1000
                logger.info(
                    "[NLP_DONE] [DB_COMMIT] call_id=%s session_id=%s workflow=%s ticket=%s elapsed_ms=%.0f",
                    call_uuid,
                    db_sid,
                    turn_result.get("active_workflow"),
                    turn_result.get("ticket_number"),
                    nlp_ms,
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
                tts_ms = (time.monotonic() - t_tts) * 1000
                logger.info("[TTS_DONE] call_id=%s session_id=%s ok=%s elapsed_ms=%.0f", call_uuid, db_sid, tts_ok, tts_ms)

                pb_ms = 0.0
                if tts_ok and os.path.exists(out_wav) and session.is_active:
                    data_info, sr_info = sf.read(out_wav, dtype="int16")
                    ch_info = 1 if data_info.ndim == 1 else data_info.shape[1]
                    logger.info("[TTS_FORMAT] call_id=%s session_id=%s sr=%d channels=%d samples=%d", call_uuid, db_sid, sr_info, ch_info, len(data_info))
                    t_pb = time.monotonic()
                    await self._play_wav_over_ari(session, out_wav, call_uuid)
                    pb_ms = (time.monotonic() - t_pb) * 1000

                self._record_turn_diagnostics(
                    db_session_id=db_sid,
                    call_uuid=call_uuid,
                    caller_ext=session.caller_ani,
                    turn_num=session.turn_number,
                    in_wav=in_wav,
                    out_wav=out_wav,
                    meta_entry={
                        "audio_format": "pcm16",
                        "sample_rate": 16000,
                        "speech_duration_s": round(speech_dur_s, 3),
                        "stt_transcript": transcript,
                        "nlp_response": reply,
                        "detected_language": reply_lang,
                        "stt_latency_ms": round(stt_ms, 1),
                        "nlp_latency_ms": round(nlp_ms, 1),
                        "tts_latency_ms": round(tts_ms, 1),
                        "playback_ms": round(pb_ms, 1),
                        "playback_completed": bool(tts_ok),
                    },
                )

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
