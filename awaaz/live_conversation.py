#!/usr/bin/env python3
"""AWAAZ Live Half-Duplex Microphone + Speaker Conversation Loop.

Reuses existing AWAAZ modules:
- awaaz_recorder (DeviceManager, MicCalibrator, Recorder, save_wav, TARGET_SR)
- src.pipeline.stt.STTProcessor (Groq Whisper / Sarvam / ElevenLabs)
- src.pipeline.lang_detect.TokenLevelLangDetector
- src.pipeline.nlp.ModelProcessor (Groq openai/gpt-oss-20b)
- src.pipeline.tts.TTSProcessor (Sarvam TTS)
- sounddevice + soundfile for MacBook Air Speakers playback
"""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
import signal
import sys
import tempfile
import time
from typing import Optional

from dotenv import load_dotenv
import numpy as np
import sounddevice as sd
import soundfile as sf

# Ensure repo root and awaaz/ are importable
AWAAZ_DIR = Path(__file__).resolve().parent
REPO_ROOT = AWAAZ_DIR.parent
for p in (str(REPO_ROOT), str(AWAAZ_DIR)):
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
from src.pipeline.lang_detect import TokenLevelLangDetector  # noqa: E402
from src.pipeline.nlp import ModelProcessor  # noqa: E402
from src.pipeline.stt import STTProcessor  # noqa: E402
from src.pipeline.tts import TTSProcessor  # noqa: E402
from src.session_store import AWAAZSession  # noqa: E402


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


def play_wav_to_device(wav_path: str, output_device: Optional[int]) -> bool:
    """Play WAV audio synchronously (half-duplex) through the selected output device."""
    data, sr = sf.read(wav_path, dtype="float32")
    sd.play(data, sr, device=output_device)
    sd.wait()
    return True


async def run_conversation_loop(max_turns: Optional[int] = None, test_wav: Optional[str] = None) -> None:
    in_idx, in_name, out_idx, out_name = select_audio_devices()
    print("=" * 68)
    print("AWAAZ LIVE VOICE CONVERSATION (HALF-DUPLEX)")
    print("=" * 68)
    print(f"Selected Microphone : [{in_idx}] {in_name}")
    print(f"Selected Speaker    : [{out_idx}] {out_name}")

    stt = STTProcessor()
    nlp = ModelProcessor()
    await nlp.load()
    tts = TTSProcessor()
    lang_detector = TokenLevelLangDetector.get()

    print(f"STT Providers       : {[getattr(p, 'name', type(p).__name__) for p in stt.providers]}")
    print(f"NLP Model           : {nlp.model} (client_ready={nlp.client is not None})")
    print("TTS Primary         : Sarvam AI")
    print("=" * 68)

    calibration = None
    recorder = None
    denoiser = None
    if not test_wav:
        if in_idx is None:
            raise RuntimeError("No input microphone device found")
        print("[CALIBRATING] Sampling ambient noise floor (1.5s)...")
        calibrator = MicCalibrator()
        calibration = calibrator.calibrate(device_index=in_idx, duration_s=CALIBRATION_SECS)
        print(
            f"[CALIBRATED] noise_floor_rms={calibration.noise_floor_rms:.6f} "
            f"quality={calibration.quality_label}"
        )
        if calibration.noise_floor_rms == 0.0:
            print(
                "\n⚠️  WARNING: Microphone input returned 0.000000 RMS (silence/zeros).\n"
                "    On macOS, grant Microphone permission to your Terminal app in:\n"
                "    System Settings → Privacy & Security → Microphone\n"
            )
        vad = VADEngine(aggressiveness=2)
        denoiser = NoiseReducer()
        recorder = Recorder(vad=vad, device_index=in_idx)

    session = AWAAZSession(
        session_id=f"live-{int(time.time())}",
        caller_ani="+910000000000",
        lang="hi",
    )

    running = True

    def _handle_sigint(_sig, _frame):
        nonlocal running
        running = False
        print("\n[SHUTDOWN] Ctrl+C received, stopping gracefully...")

    signal.signal(signal.SIGINT, _handle_sigint)

    turn = 0
    while running:
        if max_turns is not None and turn >= max_turns:
            break
        turn += 1
        print(f"\n--- Turn {turn} ---")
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
            peak = float(np.max(np.abs(audio)))
            if peak == 0.0:
                print("[WARN] Captured all-zero audio (mic permission or muted); skipping turn.")
                await asyncio.sleep(1.0)
                continue
            if denoiser is not None:
                audio = denoiser.reduce(audio, TARGET_SR)
            wav_path = os.path.join(tempfile.gettempdir(), f"awaaz_in_{turn}.wav")
            save_wav(audio, wav_path, TARGET_SR)
            cleanup_input = True

        print("[STATE] PROCESSING (STT → LangDetect → Groq NLP → Sarvam TTS)")
        try:
            stt_res = await stt.transcribe(wav_path, language="auto")
            if not stt_res or not (stt_res.text or "").strip():
                print("[INFO] Empty/failed STT transcript; returning to LISTENING...")
                continue
            transcript = stt_res.text.strip()
            print(f"[STT] provider={stt_res.provider} lang={stt_res.detected_language} conf={stt_res.confidence:.2f}")
            print(f"[USER] {transcript}")

            det_lang, _ = lang_detector.detect(transcript)
            reply_lang = (stt_res.detected_language or det_lang or "en").split("-")[0]
            if reply_lang not in {"en", "hi", "mr"}:
                reply_lang = "hi"
            session.lang = reply_lang

            reply = await nlp.generate(transcript, session)
            print(f"[AWAAZ ({reply_lang})] {reply}")

            out_wav = os.path.join(tempfile.gettempdir(), f"awaaz_out_{turn}.wav")
            tts_ok = await tts.synthesize(reply, out_wav, language=reply_lang)
            print(f"[TTS] status={'OK' if tts_ok else 'FAILED'} file={out_wav}")

            if tts_ok and os.path.exists(out_wav):
                print(f"[STATE] SPEAKING -> [{out_idx}] {out_name}")
                play_wav_to_device(out_wav, out_idx)
                print("[PLAYBACK] Completed")
                try:
                    os.remove(out_wav)
                except OSError:
                    pass
        finally:
            if cleanup_input and os.path.exists(wav_path):
                try:
                    os.remove(wav_path)
                except OSError:
                    pass

    print("[STOPPED] AWAAZ live conversation exited cleanly.")


def main() -> None:
    parser = argparse.ArgumentParser(description="AWAAZ Live Mic + Speaker Conversation")
    parser.add_argument("--turns", type=int, default=None, help="Max conversation turns (default: unlimited)")
    parser.add_argument("--test-wav", type=str, default=None, help="Optional WAV file to simulate spoken turns")
    args = parser.parse_args()
    asyncio.run(run_conversation_loop(max_turns=args.turns, test_wav=args.test_wav))


if __name__ == "__main__":
    main()
