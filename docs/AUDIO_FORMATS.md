# Audio Formats & AudioSocket Wire Protocol

## End-to-End Audio Format Pipeline

| Stage | Format | Sample Rate | Channels | Notes |
|---|---|---|---|---|
| Android Zoiper (`1002`) | `ulaw` / `alaw` (G.711) | 8 kHz | 1 (mono) | Configured in `asterisk/pjsip.conf` |
| Browser WebRTC (`2001`) | `opus` / `ulaw` / `alaw` (DTLS-SRTP) | 48 kHz (Opus) / 8 kHz | 1 (mono) | Transcoded by Asterisk |
| Asterisk → AudioSocket RX | `slin` / `slin16` (PCM16) | 8 kHz or 16 kHz | 1 (mono) | `ExternalMedia` requests `slin16` |
| AWAAZ VAD & Groq Whisper Input | RIFF WAV (`PCM16`) | 16 kHz | 1 (mono) | Written by `write_pcm16_wav()` |
| Groq `openai/gpt-oss-20b` NLP | UTF-8 Text | — | — | Session context + turns in NeonDB |
| Sarvam AI TTS Output | WAV (`PCM16`) | 16 kHz (or provider rate) | 1 (mono) | Synthesized per reply language |
| Asterisk ARI Playback | G.711 `μ-law` (`.ulaw`) | 8 kHz | 1 (mono) | Converted via `pcm16_to_ulaw()` (`resample_poly` + `audioop.lin2ulaw`) |

## AudioSocket Frame Specification

Reference: [Asterisk AudioSocket Documentation](https://docs.asterisk.org/Configuration/Channel-Drivers/AudioSocket/)

Every frame uses a **3-byte header** followed by `N` payload bytes:
`[1-byte frame_type][2-byte big-endian uint16 payload_length][N bytes payload]`

| Frame Type | Meaning |
|---|---|
| `0x00` | Termination / Hangup (do **not** send on handshake) |
| `0x01` | UUID handshake (16-byte binary UUID; `0x00` also accepted for legacy tests) |
| `0x10` | PCM16 mono 8 kHz (`slin`, 320 bytes / 20 ms) |
| `0x12` | PCM16 mono 16 kHz (`slin16`, 640 bytes / 20 ms) |
| `0xFF` | AudioSocket error frame |
