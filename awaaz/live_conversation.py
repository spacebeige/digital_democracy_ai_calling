#!/usr/bin/env python3
"""AWAAZ Live Session-Based Multilingual Grievance Redressal Loop.

Preserves and integrates:
- awaaz_recorder (MicCalibrator, VADEngine, NoiseReducer, Recorder, save_wav, TARGET_SR)
- src.pipeline.stt.STTProcessor (Groq Whisper STT)
- src.pipeline.tts.TTSProcessor (Sarvam AI TTS)
- backend.app.services.voice_session_service (VoiceSession, ConversationMessage, Grievance, SmartRouter)
- sounddevice + soundfile for half-duplex MacBook Air Microphone & Speakers
"""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
import signal
import sys
import tempfile
from typing import Optional

from dotenv import load_dotenv
import numpy as np
import sounddevice as sd
import soundfile as sf

AWAAZ_DIR = Path(__file__).resolve().parent
REPO_ROOT = AWAAZ_DIR.parent
BACKEND_DIR = REPO_ROOT / "backend"
for p in (str(BACKEND_DIR), str(REPO_ROOT), str(AWAAZ_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

load_dotenv(REPO_ROOT / ".env", override=False)
load_dotenv(AWAAZ_DIR / ".env", override=False)

from awaaz_recorder import (  # noqa: E402
    CALIBRATION_SECS,
    MicCalibrator,
    NoiseReducer,
    Recorder,
    TARGET_SR,
    VADEngine,
    save_wav,
)
from src.pipeline.stt import STTProcessor  # noqa: E402
from src.pipeline.tts import TTSProcessor  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.services import voice_session_service as session_svc  # noqa: E402


def select_audio_devices() -> tuple[Optional[int], str, Optional[int], str]:
    """Select input (prefer MacBook Air Microphone, fallback AB13X USB Audio) and output (prefer MacBook Air Speakers)."""
    devs = sd.query_devices()

    def _pick(kind: str, preferred: tuple[str, ...]) -> tuple[Optional[int], str]:
        cap_key = "max_input_channels" if kind == "input" else "max_output_channels"
        candidates = [(i, d) for i, d in enumerate(devs) if d[cap_key] > 0]
        for pref in preferred:
            for i, d in candidates:
                if pref.lower() in d["name"].lower():
                    return i, d["name"]
        if candidates:
            i, d = candidates[0]
            return i, d["name"]
        return None, "None"

    in_idx, in_name = _pick("input", ("MacBook Air Microphone", "AB13X USB Audio"))
    out_idx, out_name = _pick("output", ("MacBook Air Speakers", "AB13X USB Audio"))
    return in_idx, in_name, out_idx, out_name


def play_wav_to_device(wav_path: str, output_device: Optional[int]) -> None:
    """Play WAV audio synchronously (half-duplex) through the selected output device."""
    data, sr = sf.read(wav_path, dtype="float32")
    sd.play(data, sr, device=output_device)
    sd.wait()


class LiveConversationEngine:
    """Canonical AWAAZ voice/NLP engine shared by local mic CLI and SIP AudioSocket adapter."""

    def __init__(self) -> None:
        Base.metadata.create_all(bind=engine)
        self.stt = STTProcessor()
        self.tts = TTSProcessor()

    def open_session(
        self,
        *,
        citizen_id: str = "voice-citizen",
        language: str = "en",
        channel: str = "voice",
        resume_ticket: Optional[str] = None,
    ):
        db = SessionLocal()
        sess = session_svc.create_session(
            db,
            citizen_id=citizen_id,
            language=language,
            channel=channel,
            resume_ticket_number=resume_ticket,
        )
        sess = session_svc.start_session(db, sess.id)
        return db, sess

    async def process_wav_turn(
        self,
        db,
        *,
        session_id: str,
        wav_path: str,
        out_wav_path: str,
        speaker_id: str = "SPEAKER_1",
    ) -> Optional[dict]:
        """Run Groq Whisper STT -> voice_session_service (Groq NLP + SmartRouter + DB) -> Sarvam TTS."""
        stt_res = await self.stt.transcribe(wav_path, language="auto")
        if not stt_res or not (stt_res.text or "").strip():
            return None

        transcript = stt_res.text.strip()
        turn_result = await asyncio.to_thread(
            session_svc.process_turn,
            db,
            session_id=session_id,
            transcript=transcript,
            detected_language=stt_res.detected_language,
            transcription_provider=stt_res.provider or "groq_whisper",
            speaker_id=speaker_id,
        )
        reply = turn_result["response_text"]
        reply_lang = turn_result["detected_language"]
        tts_lang = "hi" if reply_lang == "hinglish" else reply_lang
        tts_ok = await self.tts.synthesize(reply, out_wav_path, language=tts_lang)

        return {
            **turn_result,
            "stt_provider": stt_res.provider,
            "stt_confidence": stt_res.confidence,
            "tts_lang": tts_lang,
            "tts_ok": bool(tts_ok and os.path.exists(out_wav_path)),
            "out_wav_path": out_wav_path,
        }

    async def synthesize_greeting(self, text: str, out_wav_path: str, language: str = "en") -> bool:
        ok = await self.tts.synthesize(text, out_wav_path, language=language)
        return bool(ok and os.path.exists(out_wav_path))

    def close_session(self, db, session_id: str, *, interrupted: bool = False):
        return session_svc.end_session(db, session_id, interrupted=interrupted)


async def run_conversation_loop(
    max_turns: Optional[int] = None,
    test_wav: Optional[str] = None,
    citizen_id: str = "voice-citizen",
    resume_ticket: Optional[str] = None,
) -> None:
    engine_core = LiveConversationEngine()
    in_idx, in_name, out_idx, out_name = select_audio_devices()
    db, sess = engine_core.open_session(
        citizen_id=citizen_id,
        language="en",
        channel="voice",
        resume_ticket=resume_ticket,
    )

    print("=" * 72)
    print("AWAAZ SESSION-BASED MULTILINGUAL GRIEVANCE REDRESSAL")
    print("=" * 72)
    print(f"Session ID          : {sess.id}")
    print(f"Session Status      : {sess.status}")
    print(f"Selected Microphone : [{in_idx}] {in_name}")
    print(f"Selected Speaker    : [{out_idx}] {out_name}")

    stt = engine_core.stt
    print(f"STT Providers       : {[getattr(p, 'name', type(p).__name__) for p in stt.providers]}")
    print("NLP Engine          : Groq openai/gpt-oss-20b + SmartRouter Layer 3")
    print("TTS Primary         : Sarvam AI")
    print("=" * 72)

    calibration = None
    recorder = None
    denoiser = None
    if not test_wav:
        if in_idx is None:
            session_svc.end_session(db, sess.id, interrupted=True)
            db.close()
            raise RuntimeError("No input microphone device found")
        print("[CALIBRATING] Sampling ambient noise floor (1.5s)...")
        calibrator = MicCalibrator()
        calibration = calibrator.calibrate(device_index=in_idx, duration_s=CALIBRATION_SECS)
        print(
            f"[CALIBRATED] noise_floor_rms={calibration.noise_floor_rms:.6f} "
            f"quality={calibration.quality_label}"
        )
        vad = VADEngine(aggressiveness=2)
        denoiser = NoiseReducer()
        recorder = Recorder(vad=vad, device_index=in_idx)

    running = True
    interrupted = False

    def _handle_sigint(_sig, _frame):
        nonlocal running, interrupted
        running = False
        interrupted = True
        print("\n[SHUTDOWN] Interrupt received, persisting session state...")

    signal.signal(signal.SIGINT, _handle_sigint)

    turn = 0
    try:
        while running:
            if max_turns is not None and turn >= max_turns:
                break
            turn += 1
            print(f"\n--- Session {sess.id[:8]} | Turn {turn} ---")
            print("[STATE] LISTENING")

            if test_wav:
                wav_path = test_wav
                cleanup_input = False
            else:
                audio = recorder.record(max_duration_s=20, silence_ms=800, calibration=calibration)
                if not running:
                    break
                if audio is None or len(audio) == 0:
                    print("[INFO] No speech captured; returning to LISTENING...")
                    continue
                if float(np.max(np.abs(audio))) == 0.0:
                    print("[WARN] Captured all-zero audio (mic permission or muted); skipping turn.")
                    await asyncio.sleep(1.0)
                    continue
                if denoiser is not None:
                    audio = denoiser.reduce(audio, TARGET_SR)
                wav_path = os.path.join(tempfile.gettempdir(), f"awaaz_in_{sess.id[:8]}_{turn}.wav")
                save_wav(audio, TARGET_SR, wav_path)
                cleanup_input = True

            print("[STATE] PROCESSING (Groq STT → LangID → Groq NLP → SmartRouter → DB)")
            try:
                out_wav = os.path.join(tempfile.gettempdir(), f"awaaz_out_{sess.id[:8]}_{turn}.wav")
                turn_result = await engine_core.process_wav_turn(
                    db,
                    session_id=sess.id,
                    wav_path=wav_path,
                    out_wav_path=out_wav,
                )
                if not turn_result:
                    print("[INFO] Empty/failed STT transcript; returning to LISTENING...")
                    continue
                transcript = turn_result["transcript"]
                print(
                    f"[STT] provider={turn_result['stt_provider']} lang={turn_result['detected_language']} "
                    f"conf={turn_result['stt_confidence']:.2f}"
                )
                print(f"[SPEAKER_1] {transcript}")

                reply = turn_result["response_text"]
                reply_lang = turn_result["detected_language"]
                print(f"[AWAAZ ({reply_lang})] {reply}")
                if turn_result.get("ticket_number"):
                    print(f"[TICKET] Registered: {turn_result['ticket_number']}")

                tts_ok = turn_result["tts_ok"]
                print(f"[TTS] status={'OK' if tts_ok else 'FAILED'}")

                if tts_ok and os.path.exists(out_wav):
                    print(f"[STATE] SPEAKING -> [{out_idx}] {out_name}")
                    play_wav_to_device(out_wav, out_idx)
                    print("[PLAYBACK] Completed")
                    try:
                        os.remove(out_wav)
                    except OSError:
                        pass

                if turn_result["session_status"] in {"COMPLETED", "INTERRUPTED", "FAILED"}:
                    running = False
                    break
            finally:
                if cleanup_input and os.path.exists(wav_path):
                    try:
                        os.remove(wav_path)
                    except OSError:
                        pass
    finally:
        final_sess = session_svc.end_session(db, sess.id, interrupted=interrupted)
        print(f"[SESSION ENDED] id={final_sess.id} status={final_sess.status}")
        db.close()


def _check_sip_status() -> int:
    import socket
    import time
    from src.ari_client import ARIClient
    from sip_audiosocket_adapter import SingleInstanceLock

    lock = SingleInstanceLock(AWAAZ_DIR / ".sip_adapter.pid")
    locked, meta = lock.is_locked_by_live_process()
    pid = meta.get("pid")

    # Check AudioSocket TCP 8090
    port = int(os.getenv("AUDIOSOCKET_PORT", "8090"))
    sock_ok = False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1.0)
        sock_ok = s.connect_ex(("127.0.0.1", port)) == 0

    async def _ari_checks():
        ari = ARIClient(
            username=os.getenv("ASTERISK_ARI_USERNAME", "awaaz_ari"),
            password=os.getenv("ASTERISK_ARI_PASSWORD", "0aebcb6c6511d36e0e44ab3a"),
            host=os.getenv("ASTERISK_HOST", "127.0.0.1"),
            ari_port=int(os.getenv("ASTERISK_ARI_PORT", "8088")),
            stasis_app=os.getenv("ASTERISK_STASIS_APP", "awaaz"),
        )
        auth_ok, auth_msg = await ari.verify_auth()
        app_ok = False
        if auth_ok and await ari.connect():
            app_ok = await ari.is_app_registered()
            await ari.disconnect()
        return auth_ok, auth_msg, app_ok

    auth_ok, auth_msg, app_ok = asyncio.run(_ari_checks())
    active_sessions = 0
    try:
        from app.models import VoiceSession
        with SessionLocal() as db:
            active_sessions = (
                db.query(VoiceSession)
                .filter(VoiceSession.status.in_(["CREATED", "LISTENING", "PROCESSING", "SPEAKING", "WAITING_FOR_INPUT"]))
                .count()
            )
    except Exception:
        pass

    print("=== AWAAZ Canonical Voice Engine Status ===")
    print(f"PID                 : {pid or 'None'} ({'RUNNING' if locked else 'STOPPED'})")
    print(f"Process Health      : {'HEALTHY' if (locked and sock_ok) else 'DEGRADED' if locked else 'STOPPED'}")
    print(f"ARI Connection      : {auth_msg}")
    print(f"ARI App Registered  : {app_ok}")
    print(f"AudioSocket (:{port}) : {'LISTENING' if sock_ok else 'DOWN'}")
    print(f"Active DB Sessions  : {active_sessions}")
    print(f"Last Health Check   : {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}")
    return 0 if (locked and sock_ok and auth_ok) else 1


def _stop_sip_engine() -> int:
    import time
    from sip_audiosocket_adapter import SingleInstanceLock

    lock = SingleInstanceLock(AWAAZ_DIR / ".sip_adapter.pid")
    locked, meta = lock.is_locked_by_live_process()
    pid = meta.get("pid")
    if not locked or not pid:
        print("[STOP] No running AWAAZ SIP engine found.")
        return 0
    print(f"[STOP] Sending SIGTERM to AWAAZ SIP engine (PID={pid})...")
    os.kill(pid, signal.SIGTERM)
    for _ in range(25):
        if not lock.is_pid_alive(pid):
            print(f"[STOP] AWAAZ SIP engine (PID={pid}) stopped cleanly.")
            return 0
        time.sleep(0.2)
    print(f"[WARN] PID={pid} did not exit within 5s.")
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="AWAAZ Session-Based Voice Grievance Assistant")
    parser.add_argument("--sip", action="store_true", help="Run Asterisk AudioSocket + ARI SIP adapter using live_conversation engine")
    parser.add_argument("--status", action="store_true", help="Inspect canonical SIP voice engine health and active sessions")
    parser.add_argument("--stop", action="store_true", help="Gracefully stop the running canonical SIP voice engine")
    parser.add_argument("--restart", action="store_true", help="Gracefully restart the canonical SIP voice engine")
    parser.add_argument("--turns", type=int, default=None, help="Max conversation turns")
    parser.add_argument("--test-wav", type=str, default=None, help="Optional WAV file to simulate turns")
    parser.add_argument("--citizen-id", type=str, default="voice-citizen", help="Citizen identifier")
    parser.add_argument("--resume-ticket", type=str, default=None, help="Existing ticket number to resume")
    args = parser.parse_args()
    if args.status:
        raise SystemExit(_check_sip_status())
    if args.stop:
        raise SystemExit(_stop_sip_engine())
    if args.restart:
        _stop_sip_engine()
        from sip_audiosocket_adapter import run_sip_adapter
        asyncio.run(run_sip_adapter())
        return
    if args.sip:
        from sip_audiosocket_adapter import run_sip_adapter
        asyncio.run(run_sip_adapter())
        return
    asyncio.run(
        run_conversation_loop(
            max_turns=args.turns,
            test_wav=args.test_wav,
            citizen_id=args.citizen_id,
            resume_ticket=args.resume_ticket,
        )
    )


if __name__ == "__main__":
    main()
