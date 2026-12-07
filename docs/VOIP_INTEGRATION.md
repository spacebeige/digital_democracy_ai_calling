# AWAAZ + Asterisk VoIP Integration

## Architecture (Single Coherent Control Path)
- **Inbound:** Zoiper -> PJSIP (`3000`) -> `Stasis(awaaz,inbound)` -> AWAAZ ARI (`_on_stasis_start`) -> Mixing Bridge + `externalMedia` (`audiosocket`, `slin16`, `host.docker.internal:8090`).
- **Outbound:** Admin UI / `POST /api/v1/calls/originate` -> ARI `POST /channels` (`PJSIP/1002`, `app=awaaz`, `appArgs=outbound`) -> Zoiper rings -> on answer, enters `_on_stasis_start` using the **same** AWAAZ engine, bridge, AudioSocket, and `voice_session_service`.
- **Audio Pipeline:** Caller PCM16 -> `AudioSocketHandler` -> `VADProcessor` -> Groq Whisper STT -> `voice_session_service` (Groq `openai/gpt-oss-20b` + Scheme RAG + Grievance Router) -> Sarvam TTS -> `.ulaw` in `awaaz/media/` (configurable via `AWAAZ_MEDIA_DIR` or `awaaz/config.yaml` `playback.media_dir`) -> ARI `play_sound` -> awaits ARI `PlaybackFinished` event.
