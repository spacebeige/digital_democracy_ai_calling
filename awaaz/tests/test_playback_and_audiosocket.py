"""Regression tests for cross-platform PlaybackManager, WAV/ulaw audio, ARI PlaybackFinished, and AudioSocket."""

from __future__ import annotations

import asyncio
from pathlib import Path
import struct
import sys
import uuid
import wave

import pytest

AWAAZ_DIR = Path(__file__).resolve().parents[1]
if str(AWAAZ_DIR) not in sys.path:
    sys.path.insert(0, str(AWAAZ_DIR))

from src.ari_client import ARIClient
from src.audiosocket_handler import AudioSocketHandler
from src.playback_manager import (
    DEFAULT_MEDIA_DIR,
    PlaybackManager,
    pcm16_to_ulaw,
    write_pcm16_wav,
)
from src.session_store import AWAAZSession, SessionStore


class TestPlaybackManagerCrossPlatform:
    def test_default_media_dir_is_not_mnt_and_is_writable(self):
        assert "/mnt" not in str(DEFAULT_MEDIA_DIR)
        assert DEFAULT_MEDIA_DIR == (AWAAZ_DIR / "media").resolve()

        mgr = PlaybackManager()
        assert mgr.media_dir == DEFAULT_MEDIA_DIR
        assert mgr.media_dir.exists()
        assert mgr.media_dir.is_dir()

    def test_auto_creates_missing_nested_dir_and_rejects_unwritable_path(self, tmp_path):
        nested = tmp_path / "nested" / "media"
        mgr = PlaybackManager(media_dir=nested)
        assert nested.exists()

        # Passing a regular file as media_dir must raise RuntimeError (not silently suppressed)
        file_as_dir = tmp_path / "not_a_dir"
        file_as_dir.write_text("x")
        with pytest.raises(RuntimeError):
            PlaybackManager(media_dir=file_as_dir)

    def test_wav_creation_resampling_concurrent_filenames_and_cleanup(self, tmp_path):
        mgr = PlaybackManager(media_dir=tmp_path)

        # 16kHz mono PCM16 silence/tone (0.1s = 1600 samples = 3200 bytes)
        pcm_16k = b"\x00\x01" * 1600
        wav_path = write_pcm16_wav(tmp_path / "sample.wav", pcm_16k, sample_rate=16000, channels=1)
        assert wav_path.exists()
        with wave.open(str(wav_path), "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == 16000
            assert len(wf.readframes(1600)) == 3200

        ulaw_8k = pcm16_to_ulaw(pcm_16k, src_rate=16000, target_rate=8000)
        assert len(ulaw_8k) == 800  # 0.1s at 8kHz, 1 byte per sample

        p1 = mgr.build_turn_filepath("sess-a", 1)
        p2 = mgr.build_turn_filepath("sess-a", 1)
        p3 = mgr.build_turn_filepath("sess-b", 1)
        assert p1 != p2 != p3

        p1.write_bytes(ulaw_8k)
        p2.write_bytes(ulaw_8k)
        p3.write_bytes(ulaw_8k)
        removed = mgr.cleanup_session_files("sess-a")
        assert removed == 2
        assert not p1.exists()
        assert not p2.exists()
        assert p3.exists()

    def test_playback_waits_for_ari_playback_finished_event(self, tmp_path):
        mgr = PlaybackManager(media_dir=tmp_path)
        ari = ARIClient("user", "pass", "127.0.0.1", 8088, "awaaz")

        async def _fake_play(channel_id: str, sound_file: str):
            pb_id = "pb-test-123"
            asyncio.get_running_loop().call_later(0.05, ari.notify_playback_finished, pb_id)
            return pb_id

        ari.play_sound = _fake_play  # type: ignore[method-assign]
        sess = AWAAZSession(session_id="sess-pb", channel_id="ch-1", turn_number=1)
        pcm_16k = b"\x00\x00" * 1600
        pb = asyncio.run(mgr.play_tts_file(sess, pcm_16k, ari, src_rate=16000))
        assert pb == "pb-test-123"
        assert mgr.cleanup_session_files("sess-pb") == 1


class TestAudioSocketProtocol:
    def test_audiosocket_uuid_bind_and_audio_frame_queueing(self):
        async def _run():
            store = SessionStore()
            sess = await store.create("ch-as-1")
            call_uuid = str(uuid.uuid4())
            await store.bind_uuid(sess.session_id, call_uuid)

            q: asyncio.Queue = asyncio.Queue()
            reader = asyncio.StreamReader()

            # Frame 1: Asterisk standard UUID (type 0x01, len 16)
            u_bytes = uuid.UUID(call_uuid).bytes
            reader.feed_data(struct.pack(">BH", 0x01, len(u_bytes)) + u_bytes)

            # Frame 2: Audio PCM16 (type 0x10, len 640)
            pcm_chunk = b"\x01\x02" * 320
            reader.feed_data(struct.pack(">BH", 0x10, len(pcm_chunk)) + pcm_chunk)

            # Frame 3: Hangup (type 0x00, len 0)
            reader.feed_data(struct.pack(">BH", 0x00, 0))
            reader.feed_eof()

            class _DummyWriter:
                def __init__(self):
                    self.written = []
                def write(self, data):
                    self.written.append(data)
                async def drain(self): pass
                def close(self): pass
                async def wait_closed(self): pass

            writer = _DummyWriter()
            handler = AudioSocketHandler(reader, writer, store, q)
            await handler.handle()
            sid, queued_pcm = await q.get()
            assert sid == sess.session_id
            assert queued_pcm == pcm_chunk
            # Must NEVER echo 0x00 (Asterisk hangup) back on handshake
            assert writer.written == []
            assert sess.is_active is True

        asyncio.run(_run())

    def test_8khz_to_16khz_resampling_helper(self):
        from sip_audiosocket_adapter import SIPAudioSocketAdapter

        adapter = SIPAudioSocketAdapter.__new__(SIPAudioSocketAdapter)
        adapter._ratecv_states = {}
        pcm_8k_20ms = b"\x00\x01" * 160  # 320 bytes = 20ms @ 8kHz
        pcm_16k_1 = adapter._normalize_pcm_to_16k("sess-rate", pcm_8k_20ms)
        pcm_16k_2 = adapter._normalize_pcm_to_16k("sess-rate", pcm_8k_20ms)
        assert 636 <= len(pcm_16k_1) <= 640
        assert len(pcm_16k_2) == 640  # subsequent 20ms chunks @ 16kHz

    def test_audiosocket_partial_tcp_reads_and_multiple_frames_in_one_chunk(self):
        async def _run():
            store = SessionStore()
            sess = await store.create("ch-partial")
            call_uuid = str(uuid.uuid4())
            await store.bind_uuid(sess.session_id, call_uuid)

            q: asyncio.Queue = asyncio.Queue()
            reader = asyncio.StreamReader()

            u_bytes = uuid.UUID(call_uuid).bytes
            f1 = struct.pack(">BH", 0x01, len(u_bytes)) + u_bytes
            pcm1 = b"\x11\x22" * 160
            pcm2 = b"\x33\x44" * 160
            f2 = struct.pack(">BH", 0x10, len(pcm1)) + pcm1
            f3 = struct.pack(">BH", 0x10, len(pcm2)) + pcm2
            f4 = struct.pack(">BH", 0x00, 0)

            # Feed partial UUID header first, then combined frames + hangup
            reader.feed_data(f1[:5])
            reader.feed_data(f1[5:] + f2 + f3 + f4)
            reader.feed_eof()

            class _DummyWriter:
                def write(self, data): pass
                async def drain(self): pass
                def close(self): pass
                async def wait_closed(self): pass

            await AudioSocketHandler(reader, _DummyWriter(), store, q).handle()
            s1, d1 = await q.get()
            s2, d2 = await q.get()
            assert s1 == s2 == sess.session_id
            assert d1 == pcm1 and d2 == pcm2

        asyncio.run(_run())

    def test_per_session_vad_isolation(self):
        from src.vad import VADProcessor

        v1 = VADProcessor(aggressiveness=2, silence_ms=700, sample_rate=16000)
        v2 = VADProcessor(aggressiveness=2, silence_ms=700, sample_rate=16000)
        assert v1 is not v2
        assert v1.audio_buffer is not v2.audio_buffer

    def test_audiosocket_outbound_send_audio_pcm_and_diagnostics(self, tmp_path):
        from sip_audiosocket_adapter import SIPAudioSocketAdapter

        async def _run():
            sent_chunks = []

            class _CaptureWriter:
                def write(self, data):
                    sent_chunks.append(data)
                async def drain(self): pass
                def close(self): pass
                async def wait_closed(self): pass

            handler = AudioSocketHandler(asyncio.StreamReader(), _CaptureWriter(), SessionStore(), asyncio.Queue())
            n_frames = await handler.send_audio_pcm(b"\x01\x02" * 320, sample_rate=8000)
            assert n_frames == 2  # 640 bytes = two 320-byte 8kHz frames
            assert sent_chunks[0][0] == 0x10
            assert struct.unpack(">H", sent_chunks[0][1:3])[0] == 320

        asyncio.run(_run())

        adapter = SIPAudioSocketAdapter.__new__(SIPAudioSocketAdapter)
        adapter._diag_enabled = True
        adapter._diag_root = tmp_path / "calls"
        in_w = tmp_path / "in.wav"
        out_w = tmp_path / "out.wav"
        write_pcm16_wav(in_w, b"\x00\x01" * 160, sample_rate=16000, channels=1)
        write_pcm16_wav(out_w, b"\x00\x02" * 160, sample_rate=16000, channels=1)
        adapter._record_turn_diagnostics(
            db_session_id="sess-diag-1",
            call_uuid="call-diag-1",
            caller_ext="1002",
            turn_num=1,
            in_wav=str(in_w),
            out_wav=str(out_w),
            meta_entry={"stt_transcript": "test", "nlp_response": "ok"},
        )
        assert (adapter._diag_root / "sess-diag-1" / "metadata.json").exists()
        assert (adapter._diag_root / "sess-diag-1" / "turn_001_stt_input.wav").exists()
        assert (adapter._diag_root / "sess-diag-1" / "turn_001_tts_raw.wav").exists()

    def test_outbound_destination_validation_and_mobile_guard(self, monkeypatch):
        from outbound_call_service import OutboundCallRequest, validate_outbound_destination

        monkeypatch.delenv("OUTBOUND_SIP_TRUNK", raising=False)
        monkeypatch.delenv("TWILIO_VOICE_ENABLED", raising=False)

        assert validate_outbound_destination(OutboundCallRequest(destination="1002", destination_type="sip_extension")) is None
        assert validate_outbound_destination(OutboundCallRequest(destination="9999", destination_type="sip_extension")) is not None
        err = validate_outbound_destination(OutboundCallRequest(destination="+919876543210", destination_type="mobile_number"))
        assert err is not None and "OUTBOUND_SIP_TRUNK" in err

    def test_single_instance_lock_prevents_duplicate_and_releases_cleanly(self, tmp_path):
        from sip_audiosocket_adapter import SingleInstanceLock

        lock_file = tmp_path / ".sip_adapter.pid"
        l1 = SingleInstanceLock(lock_file)
        l1.acquire()
        locked, meta = l1.is_locked_by_live_process()
        assert locked is True
        assert meta["pid"] > 0

        l2 = SingleInstanceLock(lock_file)
        with pytest.raises(RuntimeError, match="already running"):
            l2.acquire()

        l1.release()
        assert not lock_file.exists()

    def test_outbound_consent_and_trunk_validation(self, monkeypatch):
        from outbound_call_service import OutboundCallRequest, validate_outbound_destination

        monkeypatch.delenv("OUTBOUND_SIP_TRUNK", raising=False)
        monkeypatch.delenv("TWILIO_VOICE_ENABLED", raising=False)

        assert validate_outbound_destination(OutboundCallRequest(destination="1002", destination_type="sip_extension")) is None
        assert validate_outbound_destination(OutboundCallRequest(destination="9999", destination_type="sip_extension")) is not None

        no_consent = validate_outbound_destination(
            OutboundCallRequest(destination="+919876543210", destination_type="mobile_number", consent_given=False)
        )
        assert no_consent and "consent" in no_consent.lower()

        no_trunk = validate_outbound_destination(
            OutboundCallRequest(destination="+919876543210", destination_type="mobile_number", consent_given=True)
        )
        assert no_trunk and "OUTBOUND_SIP_TRUNK" in no_trunk
