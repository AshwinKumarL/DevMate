"""M09 Voice Interaction and Speech Pipeline (Ashwin)."""

from backend.tools.voice.audio_capture import AudioClip, MicrophoneRecorder
from backend.tools.voice.pipeline import VoicePipeline, VoiceState, VoiceTurnResult
from backend.tools.voice.stt import FasterWhisperAdapter, STTAdapter, TranscriptionResult, benchmark_stt
from backend.tools.voice.tts import TTSAdapter, TTSResult, WindowsSAPITTSAdapter

__all__ = [
    "AudioClip",
    "FasterWhisperAdapter",
    "MicrophoneRecorder",
    "STTAdapter",
    "TTSAdapter",
    "TTSResult",
    "TranscriptionResult",
    "VoicePipeline",
    "VoiceState",
    "VoiceTurnResult",
    "WindowsSAPITTSAdapter",
    "benchmark_stt",
]
