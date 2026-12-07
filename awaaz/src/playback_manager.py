"""Playback manager for AWAAZ - handles cross-platform media storage, WAV/μ-law conversion, and ARI playback."""

import asyncio
import audioop
import logging
import os
from pathlib import Path
from typing import Optional, Union
import uuid
import wave

import numpy as np
from scipy.signal import resample_poly

logger = logging.getLogger(__name__)

AWAAZ_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MEDIA_DIR = AWAAZ_ROOT / "media"


def resolve_media_dir(media_dir: Optional[Union[str, Path]] = None) -> Path:
    """Resolve and validate the writable media directory across macOS and Linux."""
    raw = media_dir if media_dir is not None else os.getenv("AWAAZ_MEDIA_DIR")
    if raw:
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = AWAAZ_ROOT / candidate
    else:
        candidate = DEFAULT_MEDIA_DIR
    return candidate.resolve()


def write_pcm16_wav(
    filepath: Union[str, Path],
    pcm_bytes: bytes,
    sample_rate: int = 16000,
    channels: int = 1,
) -> Path:
    """Write PCM16 bytes into a standard RIFF WAV file."""
    out_path = Path(filepath)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)  # 16-bit PCM
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return out_path


def pcm16_to_ulaw(pcm_bytes: bytes, src_rate: int = 16000, target_rate: int = 8000) -> bytes:
    """Resample PCM16 audio and convert to μ-law 8kHz mono for Asterisk playback."""
    audio = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)

    if src_rate != target_rate and len(audio) > 0:
        audio = resample_poly(audio, target_rate, src_rate)

    audio = np.clip(audio, -32768, 32767).astype(np.int16)
    return audioop.lin2ulaw(audio.tobytes(), 2)


class PlaybackManager:
    """Manages TTS audio storage and ARI playback on Asterisk channels."""

    def __init__(self, media_dir: Optional[Union[str, Path]] = None):
        self.media_dir: Path = resolve_media_dir(media_dir)
        self._ensure_writable_dir()

    def _ensure_writable_dir(self) -> None:
        try:
            self.media_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise RuntimeError(
                f"PlaybackManager failed to create media directory '{self.media_dir}': {exc}"
            ) from exc

        probe = self.media_dir / f".write_probe_{uuid.uuid4().hex[:8]}"
        try:
            probe.write_bytes(b"ok")
            probe.unlink()
        except OSError as exc:
            raise RuntimeError(
                f"PlaybackManager media directory '{self.media_dir}' is not writable: {exc}"
            ) from exc

    def build_turn_filepath(self, session_id: str, turn_number: int, ext: str = "ulaw") -> Path:
        """Generate a collision-free per-call, per-turn audio filename."""
        safe_sid = "".join(c for c in str(session_id) if c.isalnum() or c in ("-", "_")) or "session"
        unique_suffix = uuid.uuid4().hex[:8]
        return self.media_dir / f"{safe_sid}_{turn_number:03d}_{unique_suffix}.{ext.lstrip('.')}"

    def cleanup_session_files(self, session_id: str) -> int:
        """Remove temporary generated audio files belonging to a finished session."""
        safe_sid = "".join(c for c in str(session_id) if c.isalnum() or c in ("-", "_"))
        if not safe_sid or not self.media_dir.exists():
            return 0
        removed = 0
        for item in self.media_dir.glob(f"{safe_sid}_*"):
            try:
                if item.is_file():
                    item.unlink()
                    removed += 1
            except OSError as exc:
                logger.warning(f"Failed to remove media file {item}: {exc}")
        return removed

    async def play_tts_file(
        self,
        session,
        audio_bytes: bytes,
        ari_client,
        src_rate: int = 16000,
    ) -> Optional[str]:
        """Convert PCM16 TTS audio to μ-law 8kHz, store it, play via ARI, and wait for PlaybackFinished."""
        try:
            ulaw_audio = pcm16_to_ulaw(audio_bytes, src_rate, 8000)
            filepath = self.build_turn_filepath(session.session_id, session.turn_number, ext="ulaw")
            filepath.write_bytes(ulaw_audio)
            logger.info(f"TTS audio written to {filepath}")

            sound_file = f"ai-generated/{filepath.stem}"
            playback_id = await ari_client.play_sound(session.channel_id, sound_file)

            if playback_id:
                logger.info(f"[PLAYBACK_STARTED] session_id={session.session_id} playback_id={playback_id}")
                duration_sec = len(ulaw_audio) / 8000.0
                await ari_client.wait_for_playback(
                    playback_id,
                    timeout=max(duration_sec + 5.0, 10.0),
                )
                logger.info(f"[PLAYBACK_DONE] session_id={session.session_id} playback_id={playback_id}")
                return playback_id

            logger.error("Play sound returned no playback_id")
            return None

        except Exception as e:
            logger.error(f"Error playing TTS audio: {e}", exc_info=True)
            return None
