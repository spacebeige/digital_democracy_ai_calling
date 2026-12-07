"""AudioSocket handler for AWAAZ - TCP server receiving audio from Asterisk."""

import asyncio
import logging
import struct
import uuid as uuid_module
from typing import Callable, Optional

logger = logging.getLogger(__name__)


class AudioSocketHandler:
    """Handles AudioSocket connections from Asterisk."""

    def __init__(self, reader, writer, sessions, audio_queue: asyncio.Queue):
        self.reader = reader
        self.writer = writer
        self.sessions = sessions
        self.audio_queue = audio_queue
        self.session = None
        self.channel_id = None

    async def handle(self):
        """Handle incoming AudioSocket connection."""
        try:
            # First frame: UUID
            uuid_frame = await self._read_frame()
            if not uuid_frame:
                logger.error("Failed to read UUID frame")
                return

            frame_type, frame_data = uuid_frame
            # Asterisk AudioSocket sends 0x01 for UUID (accept 0x00 for legacy tests)
            if frame_type not in (0x00, 0x01):
                logger.error(f"Expected UUID frame (0x01/0x00), got 0x{frame_type:02x}")
                return

            # UUID is 16 bytes
            channel_uuid = (
                str(uuid_module.UUID(bytes=frame_data))
                if len(frame_data) == 16
                else frame_data.hex()
            )
            logger.info(f"[AUDIOSOCKET_CONNECTED] [UUID_RECEIVED] uuid={channel_uuid}")

            # Get or create session (prefer UUID bound in StasisStart)
            self.session = await self.sessions.get_by_uuid(channel_uuid)
            if not self.session:
                self.session = await self.sessions.get_by_channel(channel_uuid)
            if not self.session:
                self.session = await self.sessions.create(channel_uuid)
            
            self.channel_id = self.session.session_id

            # Do NOT send 0x00 on handshake: in Asterisk AudioSocket, 0x00 means HANGUP.
            # Listen for incoming audio frames continuously.
            await self._audio_loop()

        except Exception as e:
            logger.error(f"AudioSocket error: {e}", exc_info=True)
        finally:
            logger.info(f"[AUDIO_SOCKET_CLOSED] session_id={self.channel_id}")
            try:
                self.writer.close()
                await self.writer.wait_closed()
            except Exception:
                pass

    async def _audio_loop(self):
        """Read audio frames continuously."""
        while True:
            try:
                frame = await self._read_frame()
                if not frame:
                    logger.info(f"AudioSocket EOF for {self.channel_id}")
                    break

                frame_type, frame_data = frame

                if frame_type in (0x10, 0x12):  # Audio frame (8kHz slin or 16kHz slin16)
                    # Queue audio for processing
                    await self.audio_queue.put((self.channel_id, frame_data))
                elif frame_type == 0x00 and len(frame_data) == 0:  # Hangup
                    logger.info(f"Hangup received for {self.channel_id}")
                    break
                elif frame_type == 0xFF:  # Error frame
                    logger.warning(f"AudioSocket error frame for {self.channel_id}: {frame_data!r}")
                    break
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Audio frame error: {e}")
                break

    async def _read_frame(self) -> Optional[tuple]:
        """
        Read AudioSocket frame.

        Format: [1 byte type][2 bytes big-endian length][N bytes payload]
        Returns: (frame_type, frame_data) or None on EOF
        """
        try:
            # Read header (3 bytes)
            header = await self.reader.readexactly(3)
            if not header:
                return None

            frame_type = header[0]
            frame_len = struct.unpack(">H", header[1:3])[0]

            # Read payload
            if frame_len > 0:
                payload = await self.reader.readexactly(frame_len)
            else:
                payload = b""

            return (frame_type, payload)

        except asyncio.IncompleteReadError:
            return None
        except Exception as e:
            logger.error(f"Frame read error: {e}")
            return None

    async def _send_frame(self, frame_type: int, payload: bytes):
        """Send AudioSocket frame."""
        try:
            frame_len = len(payload)
            header = bytes([frame_type]) + struct.pack(">H", frame_len)
            self.writer.write(header + payload)
            await self.writer.drain()
        except Exception as e:
            logger.error(f"Frame send error: {e}")

    async def send_audio_pcm(self, pcm_bytes: bytes, sample_rate: int = 8000) -> int:
        """Encode and transmit PCM16 mono frames (0x10=8kHz, 0x12=16kHz) over AudioSocket."""
        frame_type = 0x12 if sample_rate == 16000 else 0x10
        chunk_bytes = 640 if sample_rate == 16000 else 320
        sent = 0
        for offset in range(0, len(pcm_bytes), chunk_bytes):
            chunk = pcm_bytes[offset:offset + chunk_bytes]
            if chunk:
                await self._send_frame(frame_type, chunk)
                sent += 1
        return sent
