"""M09 Voice Pipeline: Audio -> STT -> Existing Text Request Path -> TTS (Ashwin)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Awaitable, Callable

from backend.tools.voice.audio_capture import MicrophoneRecorder
from backend.tools.voice.stt import FasterWhisperAdapter, STTAdapter
from backend.tools.voice.tts import TTSAdapter, WindowsSAPITTSAdapter


class VoiceState(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    PROCESSING = "processing"
    SPEAKING = "speaking"
    ERROR = "error"


@dataclass(frozen=True)
class VoiceTurnResult:
    ok: bool
    state: VoiceState
    transcript: str = ""
    reply: str = ""
    spoken: bool = False
    error_code: str | None = None
    error_message: str | None = None


class VoicePipeline:
    """Orchestrates voice capture, STT, shared text-agent dispatch, and TTS."""

    def __init__(
        self,
        recorder: MicrophoneRecorder | None = None,
        stt: STTAdapter | None = None,
        tts: TTSAdapter | None = None,
    ) -> None:
        self.recorder = recorder or MicrophoneRecorder()
        self.stt = stt or FasterWhisperAdapter()
        self.tts = tts or WindowsSAPITTSAdapter()
        self.state = VoiceState.IDLE
        self._cancelled = False

    def cancel(self) -> None:
        """Cancel active listening or speaking cleanly."""
        self._cancelled = True
        self.recorder.cancel()
        self.tts.stop()
        self.state = VoiceState.IDLE

    async def process_voice_turn(
        self,
        submit_text_fn: Callable[[str], Awaitable[str]],
        duration_seconds: float = 5.0,
        speak_reply: bool = True,
    ) -> VoiceTurnResult:
        """Capture voice, transcribe, route to existing text-agent path, and optionally speak."""
        self._cancelled = False
        self.state = VoiceState.LISTENING
        clip, err_code, err_msg = self.recorder.record(duration_seconds=duration_seconds)
        if err_code is not None or clip is None:
            self.state = VoiceState.IDLE if err_code == "recording_cancelled" else VoiceState.ERROR
            return VoiceTurnResult(
                ok=False,
                state=self.state,
                error_code=err_code,
                error_message=err_msg,
            )

        if self._cancelled:
            self.state = VoiceState.IDLE
            return VoiceTurnResult(ok=False, state=VoiceState.IDLE, error_code="cancelled", error_message="Voice turn cancelled.")

        self.state = VoiceState.PROCESSING
        stt_res = self.stt.transcribe(clip)
        if not stt_res.ok or not stt_res.text:
            self.state = VoiceState.ERROR
            return VoiceTurnResult(
                ok=False,
                state=VoiceState.ERROR,
                error_code=stt_res.error_code or "transcription_failed",
                error_message=stt_res.error_message or "Transcription failed.",
            )

        if self._cancelled:
            self.state = VoiceState.IDLE
            return VoiceTurnResult(
                ok=False,
                state=VoiceState.IDLE,
                transcript=stt_res.text,
                error_code="cancelled",
                error_message="Voice turn cancelled.",
            )

        # Route transcript through the exact same text-request pipeline (no second agent).
        reply = await submit_text_fn(stt_res.text)

        spoken = False
        if speak_reply and reply and not self._cancelled:
            self.state = VoiceState.SPEAKING
            tts_res = self.tts.speak(reply)
            # TTS unavailability/failure must not crash the agent or erase the verified text reply.
            spoken = tts_res.ok

        self.state = VoiceState.IDLE
        return VoiceTurnResult(
            ok=True,
            state=VoiceState.IDLE,
            transcript=stt_res.text,
            reply=reply,
            spoken=spoken,
        )
