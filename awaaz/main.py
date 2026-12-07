"""Main orchestrator for AWAAZ - starts ARI listener and AudioSocket server."""

import asyncio
import logging
import os
import sys
import tempfile
from typing import Optional
import uuid
from pathlib import Path

import numpy as np
import yaml

logger = logging.getLogger(__name__)

# Import AWAAZ modules
from src.ari_client import ARIClient
from src.session_store import SessionStore, AWAAZSession
from src.audiosocket_handler import AudioSocketHandler
from src.vad import VADProcessor
from src.playback_manager import PlaybackManager, pcm16_to_ulaw, write_pcm16_wav
from src.barge_in_gate import BargeInGate
from src.pipeline.stt import STTProcessor
from src.pipeline.nlp import ModelProcessor, check_emergency, update_session_from_nlp, parse_llm_output
from src.pipeline.tts import TTSProcessor
from src.hooks.pre_call import pre_call, hash_phone
from src.hooks.in_call import in_call
from src.hooks.post_call import post_call

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)


class AWAAZEngine:
    """Main AWAAZ orchestrator."""

    def __init__(self, config_path: Optional[str] = None):
        resolved_cfg = (
            Path(config_path)
            if config_path
            else Path(__file__).resolve().parent / "config.yaml"
        )
        self.config = self._load_config(str(resolved_cfg))
        self.sessions = SessionStore()
        self.audio_queue = asyncio.Queue()
        self.ari = None
        self.playback_mgr = None
        self._db_sessions: dict[str, str] = {}
        self._call_resources: dict[str, dict[str, str]] = {}  # session_id -> {bridge_id, ext_channel_id, call_uuid}

        # Pipeline singletons (load once at startup)
        self.vad = None
        self.stt = None
        self.model = None
        self.tts = None

    def _load_config(self, config_path: str) -> dict:
        """Load root .env and YAML configuration with ${VAR:default} expansion."""
        import re
        try:
            from dotenv import load_dotenv
            load_dotenv(Path(__file__).resolve().parent.parent / ".env")
        except Exception:
            pass

        def _expand(obj):
            if isinstance(obj, dict):
                return {k: _expand(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [_expand(v) for v in obj]
            if isinstance(obj, str):
                def _sub(m):
                    return os.getenv(m.group(1), m.group(2) if m.group(2) is not None else "")
                return re.sub(r"\$\{([^:}]+)(?::([^}]*))?\}", _sub, obj)
            return obj

        try:
            with open(config_path) as f:
                raw = yaml.safe_load(f) or {}
                return _expand(raw)
        except Exception as e:
            logger.error(f"Failed to load config: {e}")
            return {}

    async def initialize(self):
        """Initialize all components."""
        logger.info("Initializing AWAAZ engine...")

        # Initialize pipeline models
        self.vad = VADProcessor(
            aggressiveness=self.config.get("vad", {}).get("aggressiveness", 2),
            silence_ms=self.config.get("vad", {}).get("silence_ms", 700),
        )

        self.stt = STTProcessor(
            model_size=self.config.get("stt", {}).get("model", "small")
        )
        await self.stt.load()


        self.model = ModelProcessor()
        await self.model.load()

        self.tts = TTSProcessor()
        await self.tts.load()

        default_media_dir = Path(__file__).resolve().parent / "media"
        self.playback_mgr = PlaybackManager(
            media_dir=self.config.get("playback", {}).get("media_dir") or default_media_dir
        )

        # Initialize ARI
        aster_cfg = self.config.get("asterisk", {})
        self.ari = ARIClient(
            username=aster_cfg.get("ari_username", "asterisk"),
            password=aster_cfg.get("ari_password", "asterisk"),
            host=aster_cfg.get("host", "127.0.0.1"),
            ari_port=aster_cfg.get("ari_port", 8088),
            stasis_app=aster_cfg.get("stasis_app", "awaaz"),
        )

        await self.ari.connect()
        logger.info("AWAAZ engine initialized")

    async def run(self):
        """Start AWAAZ services."""
        await self.initialize()

        # Start ARI event listener
        ari_task = asyncio.create_task(self._ari_listener())

        # Start AudioSocket server
        socket_task = asyncio.create_task(self._audiosocket_server())

        # Start call processor worker pool
        processor_tasks = [
            asyncio.create_task(self._call_processor_worker(i))
            for i in range(5)  # 5 concurrent call processors
        ]

        logger.info("[AWAAZ] Ready. Listening on :8090 (AudioSocket) and ARI")

        try:
            await asyncio.gather(ari_task, socket_task, *processor_tasks)
        except KeyboardInterrupt:
            logger.info("Shutdown requested")

    async def _ari_listener(self):
        """Listen to ARI events."""
        async def handler(event_type: str, event: dict):
            if event_type == "StasisStart":
                await self._on_stasis_start(event)
            elif event_type == "StasisEnd":
                await self._on_stasis_end(event)

        await self.ari.listen_events(handler)

    async def _on_stasis_start(self, event: dict):
        """Handle incoming or originated call entering Stasis."""
        channel = event.get("channel", {})
        channel_id = channel.get("id")
        channel_name = channel.get("name", "")
        if channel_name.startswith(("AudioSocket/", "UnicastRTP/")):
            logger.debug(f"Ignoring media bridge channel StasisStart: {channel_name}")
            return

        app_args = event.get("args") or []
        direction = "outbound" if "outbound" in app_args else "inbound"
        caller_num = (channel.get("caller") or {}).get("number") or ""
        logger.info(f"StasisStart ({direction}): channel={channel_id} caller={caller_num}")

        try:
            # Answer channel
            await self.ari.answer_channel(channel_id)

            # Get caller ANI
            ani = caller_num or await self.ari.get_caller_ani(channel_id)
            call_uuid = str(uuid.uuid4())

            # Create session & bind call UUID for AudioSocket attachment
            session = await self.sessions.create(channel_id)
            session.caller_ani = ani
            await self.sessions.bind_uuid(session.session_id, call_uuid)

            # Create mixing bridge + ExternalMedia AudioSocket leg
            bridge_id = await self.ari.create_bridge("mixing")
            ext_channel_id = None
            if bridge_id:
                await self.ari.add_channel_to_bridge(bridge_id, channel_id)
                ext_host = os.getenv(
                    "ASTERISK_EXTERNAL_MEDIA_HOST",
                    f"{self.config.get('audiosocket', {}).get('external_host', 'host.docker.internal')}:{self.config.get('audiosocket', {}).get('port', 8090)}",
                )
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

            # Create independent persistent VoiceSession in NeonDB
            self._start_db_voice_session(session, ani, channel_type=f"asterisk_{direction}")

            # Run pre-call hook
            await pre_call(session)

            # Play greeting (awaits actual PlaybackFinished event)
            await self._play_greeting(session)

        except Exception as e:
            logger.error(f"Stasis start error: {e}", exc_info=True)

    async def _cleanup_call_resources(self, session: AWAAZSession):
        """Hang up externalMedia leg, destroy mixing bridge, and clean up session audio."""
        res = self._call_resources.pop(session.session_id, None)
        if res:
            if res.get("ext_channel_id"):
                await self.ari.hangup_channel(res["ext_channel_id"])
            if res.get("bridge_id"):
                await self.ari.destroy_bridge(res["bridge_id"])
        if self.playback_mgr:
            self.playback_mgr.cleanup_session_files(session.session_id)

    async def _on_stasis_end(self, event: dict):
        """Handle call hangup."""
        channel = event.get("channel", {})
        channel_id = channel.get("id")
        channel_name = channel.get("name", "")
        if channel_name.startswith(("AudioSocket/", "UnicastRTP/")):
            return
        logger.info(f"Call ended: {channel_id}")

        session = await self.sessions.get_by_channel(channel_id)
        if session:
            self._end_db_voice_session(session, interrupted=(session.state != "CLOSING"))
            await self._cleanup_call_resources(session)
            await post_call(session)
            await self.sessions.remove(session.session_id)

    async def _play_greeting(self, session):
        """Play greeting message."""
        greeting_text = {
            "hi": "नमस्ते। आपकी समस्या का समाधान करने में मदद करने के लिए आपका स्वागत है।",
            "en": "Hello. Welcome to AWAAZ. How can we help you today?",
            "ta": "வணக்கம்.தயவுசெய்து உங்கள் பிரச்சினை பற்றி சொல்லவும்.",
        }

        default_greeting = greeting_text.get(session.lang, greeting_text["en"])
        audio = self.tts.synthesize_to_bytes(default_greeting, session)

        if audio:
            session.turn_number += 1
            await self.playback_mgr.play_tts_file(session, audio, self.ari)

    async def _audiosocket_server(self):
        """Start TCP server for AudioSocket."""
        async def handle_client(reader, writer):
            handler = AudioSocketHandler(reader, writer, self.sessions, self.audio_queue)
            await handler.handle()

        socket_cfg = self.config.get("audiosocket", {})
        host = socket_cfg.get("host", "0.0.0.0")
        port = socket_cfg.get("port", 8090)

        server = await asyncio.start_server(handle_client, host, port)
        logger.info(f"AudioSocket server listening on {host}:{port}")

        async with server:
            await server.serve_forever()

    async def _call_processor_worker(self, worker_id: int):
        """Process audio uttera nces from audio queue."""
        logger.info(f"Call processor worker {worker_id} started")

        while True:
            try:
                session_id, audio_bytes = await self.audio_queue.get()

                session = await self.sessions.get(session_id)
                if not session or not session.is_active:
                    continue

                await self._process_utterance(session, audio_bytes)

            except Exception as e:
                logger.error(f"Processor error: {e}", exc_info=True)

    async def _process_utterance(self, session: AWAAZSession, audio_bytes: bytes):
        """Process single utterance through full pipeline."""
        try:
            # ── VAD + audio buffering ────────────────────────────────────────
            utterance = self.vad.process_chunk(audio_bytes)
            if not utterance or len(utterance) == 0:
                return

            # Save temp WAV file with valid RIFF/WAV header for Whisper STT
            temp_wav = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
            temp_wav.close()
            write_pcm16_wav(temp_wav.name, utterance.tobytes(), sample_rate=16000, channels=1)

            # ── STT ──────────────────────────────────────────────────────────
            # STT transcribes and natively detects language
            stt_result = await self.stt.transcribe(temp_wav.name, "auto" if session.turn_number == 1 else session.lang)
            text = stt_result.text if stt_result else ""
            
            if stt_result and stt_result.detected_language:
                detected_lang = stt_result.detected_language or "hi"
                # Keep language synchronized with current utterance detection
                # while preserving code-mix behavior for mixed speech.
                if detected_lang in ("hi", "mr", "gu", "ta", "te", "kn", "ml", "pa", "bn") and "eng" in text.lower():
                    session.lang = f"{detected_lang}-en"
                else:
                    session.lang = detected_lang
                session.confidence = stt_result.confidence
                
            if not text:
                logger.warning(f"No transcription for {session.session_id}")
                os.unlink(temp_wav.name)
                return

            logger.info(f"[{session.session_id}] Citizen ({session.lang}): {text[:100]}")

            # ── In-call hook ─────────────────────────────────────────────────
            await in_call(session, text, self.model)

            # ── State update ─────────────────────────────────────────────────
            self._update_state(session, text)

            # ── LLM / VoiceSessionService reply ──────────────────────────────
            llm_input_text = (getattr(stt_result, "native_script_text", None) or text)
            reply = None
            db_turn = self._process_db_voice_turn(session, llm_input_text)
            if db_turn and db_turn.get("response_text"):
                reply = db_turn["response_text"]
                if db_turn.get("ticket_number"):
                    session.ticket_id = db_turn["ticket_number"]
                    session.state = "CLOSING"
                elif db_turn.get("should_end"):
                    session.state = "CLOSING"
            else:
                raw_reply = await self.model.generate(llm_input_text, session)
                # Parse structured JSON if present
                reply, meta = parse_llm_output(raw_reply)
                if meta:
                    update_session_from_nlp(meta, session)

            reply_for_tts = await self.stt.to_native_script_text(reply, session.lang)
            logger.info(f"[{session.session_id}] AWAAZ ({session.lang}): {reply_for_tts[:100]}")

            # ── TTS ──────────────────────────────────────────────────────────
            audio = self.tts.synthesize_to_bytes(reply_for_tts, session)
            if audio:
                session.turn_number += 1
                gate = BargeInGate(session)
                await gate.enable()
                await self.playback_mgr.play_tts_file(session, audio, self.ari)
                await gate.disable()

            # ── Post-call check (only after PlaybackFinished completes!) ──────
            if session.state in ("CLOSING", "EMERGENCY"):
                self._end_db_voice_session(session, interrupted=(session.state == "EMERGENCY"))
                await post_call(session)
                await self.ari.hangup_channel(session.channel_id)
                await self._cleanup_call_resources(session)

            # Update history
            session.history.append({
                "citizen": text,
                "assistant": reply_for_tts,
                "turn": session.turn_number,
            })

        except Exception as e:
            logger.error(f"Utterance processing error: {e}", exc_info=True)
        finally:
            if 'temp_wav' in locals():
                try:
                    os.unlink(temp_wav.name)
                except:
                    pass

    def _update_state(self, session: AWAAZSession, text: str):
        """Update call state machine."""
        if session.is_emergency:
            session.state = "EMERGENCY"
            return

        if session.state == "GREETING":
            session.state = "GATHERING"
        elif session.state == "GATHERING":
            if len(text) > 50:  # Sufficient detail
                session.state = "CONFIRMING"
        elif session.state == "CONFIRMING":
            session.state = "FILING"
        elif session.state == "FILING":
            session.state = "CLOSING"

    def _get_backend_session_helpers(self):
        """Lazily import backend DB and voice_session_service."""
        backend_dir = str(Path(__file__).resolve().parent.parent / "backend")
        if backend_dir not in sys.path:
            sys.path.insert(0, backend_dir)
        from app.database import SessionLocal
        from app.services import voice_session_service
        return SessionLocal, voice_session_service

    def _start_db_voice_session(
        self, session: AWAAZSession, caller_ani: str = "", channel_type: str = "asterisk_sip"
    ):
        """Create and start an independent VoiceSession row for this Asterisk call."""
        try:
            SessionLocal, voice_session_service = self._get_backend_session_helpers()
            with SessionLocal() as db:
                db_sess = voice_session_service.create_session(
                    db,
                    citizen_id=caller_ani or None,
                    language=session.lang or "en",
                    channel=channel_type,
                )
                voice_session_service.start_session(db, db_sess.id)
                self._db_sessions[session.session_id] = db_sess.id
        except Exception as exc:
            logger.warning(f"Failed to start DB voice session for {session.session_id}: {exc}")

    def _process_db_voice_turn(self, session: AWAAZSession, transcript: str) -> dict | None:
        """Process a conversational turn through voice_session_service."""
        db_sid = self._db_sessions.get(session.session_id)
        if not db_sid:
            return None
        try:
            SessionLocal, voice_session_service = self._get_backend_session_helpers()
            with SessionLocal() as db:
                return voice_session_service.process_turn(
                    db,
                    session_id=db_sid,
                    transcript=transcript,
                    detected_language=session.lang,
                    transcription_provider="groq_whisper",
                    use_llm_phrasing=True,
                )
        except Exception as exc:
            logger.warning(f"DB voice turn fallback for {session.session_id}: {exc}")
            return None

    def _end_db_voice_session(self, session: AWAAZSession, interrupted: bool = False):
        """Close the persistent VoiceSession cleanly when the call ends."""
        db_sid = self._db_sessions.pop(session.session_id, None)
        if not db_sid:
            return
        try:
            SessionLocal, voice_session_service = self._get_backend_session_helpers()
            with SessionLocal() as db:
                voice_session_service.end_session(db, db_sid, interrupted=interrupted)
        except Exception as exc:
            logger.warning(f"Failed to end DB voice session {db_sid}: {exc}")


async def main():
    """Entry point."""
    engine = AWAAZEngine()
    await engine.run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Shutting down...")
