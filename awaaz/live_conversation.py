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


async def run_conversation_loop(
    max_turns: Optional[int] = None,
    test_wav: Optional[str] = None,
    citizen_id: str = "voice-citizen",
    resume_ticket: Optional[str] = None,
) -> None:
    Base.metadata.create_all(bind=engine)
    in_idx, in_name, out_idx, out_name = select_audio_devices()

    db = SessionLocal()
    sess = session_svc.create_session(
        db,
        citizen_id=citizen_id,
        language="en",
        channel="voice",
        resume_ticket_number=resume_ticket,
    )
    sess = session_svc.start_session(db, sess.id)

    print("=" * 72)
    print("AWAAZ SESSION-BASED MULTILINGUAL GRIEVANCE REDRESSAL")
    print("=" * 72)
    print(f"Session ID          : {sess.id}")
    print(f"Session Status      : {sess.status}")
    print(f"Selected Microphone : [{in_idx}] {in_name}")
    print(f"Selected Speaker    : [{out_idx}] {out_name}")

    stt = STTProcessor()
    tts = TTSProcessor()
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
                stt_res = await stt.transcribe(wav_path, language="auto")
                if not stt_res or not (stt_res.text or "").strip():
                    print("[INFO] Empty/failed STT transcript; returning to LISTENING...")
                    continue
                transcript = stt_res.text.strip()
                print(
                    f"[STT] provider={stt_res.provider} lang={stt_res.detected_language} "
                    f"conf={stt_res.confidence:.2f}"
                )
                print(f"[SPEAKER_1] {transcript}")

                turn_result = await asyncio.to_thread(
                    session_svc.process_turn,
                    db,
                    session_id=sess.id,
                    transcript=transcript,
                    detected_language=stt_res.detected_language,
                    transcription_provider=stt_res.provider or "groq_whisper",
                    speaker_id="SPEAKER_1",
                )
                reply = turn_result["response_text"]
                reply_lang = turn_result["detected_language"]
                print(f"[AWAAZ ({reply_lang})] {reply}")
                if turn_result.get("ticket_number"):
                    print(f"[TICKET] Registered: {turn_result['ticket_number']}")

                tts_lang = "hi" if reply_lang == "hinglish" else reply_lang
                out_wav = os.path.join(tempfile.gettempdir(), f"awaaz_out_{sess.id[:8]}_{turn}.wav")
                tts_ok = await tts.synthesize(reply, out_wav, language=tts_lang)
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


def main() -> None:
    parser = argparse.ArgumentParser(description="AWAAZ Session-Based Voice Grievance Assistant")
    parser.add_argument("--turns", type=int, default=None, help="Max conversation turns")
    parser.add_argument("--test-wav", type=str, default=None, help="Optional WAV file to simulate turns")
    parser.add_argument("--citizen-id", type=str, default="voice-citizen", help="Citizen identifier")
    parser.add_argument("--resume-ticket", type=str, default=None, help="Existing ticket number to resume")
    args = parser.parse_args()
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
