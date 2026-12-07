# Voice Ticket Lifecycle & Hangup Sequence

1. Citizen explains problem over multiple turns; `voice_session_service` retains full `ConversationMessage` history and detected language.
2. Department routing (`SmartRouter` / category rules) identifies the target department and asks for any missing details (ward/locality/duration).
3. AWAAZ summarizes the grievance and asks for explicit citizen confirmation.
4. On confirmation, `Grievance` is committed to NeonDB with a unique `DD-<DEPT>-<YEAR>-<SEQ>` ticket number linked to `VoiceSession.id`.
5. Scheme enquiries without a grievance never create a ticket and never trigger automatic hangup.
6. When a ticket is created, Sarvam TTS synthesizes the localized confirmation containing the real ticket number, plays it via ARI, **waits for the ARI `PlaybackFinished` event**, and then hangs up the channel and finalizes `VoiceSession` (`COMPLETED`).
7. Early caller hangup triggers `_on_stasis_end`, finalizing `VoiceSession` (`INTERRUPTED`) while preserving any committed ticket.
