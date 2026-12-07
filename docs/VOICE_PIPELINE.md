# Voice Pipeline (`awaaz/live_conversation.py --sip`)

```text
Citizen Mic -> Asterisk RTP -> AudioSocket TCP (:8090) -> PCM16 (8kHz/16kHz)
  -> Per-Session VAD -> Groq Whisper STT -> Groq openai/gpt-oss-20b + voice_session_service
  -> Sarvam AI TTS -> 8kHz μ-law WAV -> ARI Playback -> Citizen Speaker
```

- **AudioSocket Protocol**: `0x01` (or `0x00` legacy) 16-byte UUID handshake, `0x10` (8 kHz slin) and `0x12` (16 kHz slin16) audio frames, partial TCP read buffering, per-session VAD isolation.
- **Process Safety**: `SingleInstanceLock` + `.sip_adapter.state.json` prevents duplicate instances and supports `--status`, `--stop`, and `--restart`.
