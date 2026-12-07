# Inbound Calling Flow (Android Zoiper -> AWAAZ)

1. Android Zoiper (`1002`) dials `3000` over UDP `:5060` to `192.168.68.103`.
2. Asterisk answers and invokes `Stasis(awaaz,inbound)`.
3. `awaaz/live_conversation.py --sip` (`sip_audiosocket_adapter.py`) creates a mixing bridge, attaches `ExternalMedia(audiosocket, slin16, host.docker.internal:8090)`, opens a NeonDB `VoiceSession`, and plays the localized greeting.
4. Caller speech -> `AudioSocketHandler` (`0x01` UUID, `0x10`/`0x12` PCM16) -> `8kHz->16kHz` resample -> per-session `VADProcessor` -> Groq Whisper STT -> `voice_session_service` (Groq `openai/gpt-oss-20b` + Scheme RAG + SmartRouter) -> Sarvam TTS -> ARI `play_sound` -> `PlaybackFinished`.
5. Confirmed grievances generate a `DD-<DEPT>-<YEAR>-<SEQ>` ticket, trigger multilingual SMS (or `PENDING_NO_MOBILE` for local SIP), announce the ticket number, and hang up only after `PlaybackFinished`.
