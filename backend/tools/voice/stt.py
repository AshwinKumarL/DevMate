"""M09 Speech-to-Text (STT) Adapter Interface and faster-whisper Candidate (Ashwin)."""

from __future__ import annotations

from dataclasses import dataclass
import io
import time
from typing import Protocol

from backend.tools.voice.audio_capture import AudioClip


@dataclass(frozen=True)
class TranscriptionResult:
    ok: bool
    text: str = ""
    language: str | None = None
    latency_ms: float = 0.0
    error_code: str | None = None
    error_message: str | None = None


class STTAdapter(Protocol):
    def transcribe(self, clip: AudioClip) -> TranscriptionResult: ...


class FasterWhisperAdapter:
    """STT adapter candidate using faster-whisper; fails honestly if unavailable."""

    def __init__(self, model_size: str = "base.en", device: str = "cpu", compute_type: str = "int8") -> None:
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self._model = None

    def _load_model(self):
        if self._model is None:
            from faster_whisper import WhisperModel  # type: ignore[import-not-found]

            self._model = WhisperModel(self.model_size, device=self.device, compute_type=self.compute_type)
        return self._model

    def transcribe(self, clip: AudioClip) -> TranscriptionResult:
        if not clip.wav_bytes:
            return TranscriptionResult(
                ok=False,
                error_code="empty_audio",
                error_message="Cannot transcribe empty audio clip.",
            )

        started = time.perf_counter()
        try:
            model = self._load_model()
            segments, info = model.transcribe(io.BytesIO(clip.wav_bytes), beam_size=1)
            text = " ".join(seg.text.strip() for seg in segments if getattr(seg, "text", "").strip()).strip()
            elapsed = round((time.perf_counter() - started) * 1000.0, 2)
            if not text:
                return TranscriptionResult(
                    ok=False,
                    latency_ms=elapsed,
                    error_code="no_speech_detected",
                    error_message="No speech could be transcribed from the audio clip.",
                )
            return TranscriptionResult(
                ok=True,
                text=text,
                language=getattr(info, "language", None),
                latency_ms=elapsed,
            )
        except ImportError:
            return TranscriptionResult(
                ok=False,
                error_code="stt_backend_unavailable",
                error_message="faster-whisper is not installed in the current environment.",
            )
        except Exception as exc:
            return TranscriptionResult(
                ok=False,
                error_code="transcription_failed",
                error_message=f"STT transcription failed: {exc}",
            )


def benchmark_stt(adapter: STTAdapter, clip: AudioClip) -> dict[str, object]:
    """Measure STT latency and real-time factor (RTF) on the supplied AudioClip."""
    res = adapter.transcribe(clip)
    rtf = round((res.latency_ms / 1000.0) / clip.duration_seconds, 4) if clip.duration_seconds > 0 else None
    return {
        "ok": res.ok,
        "latency_ms": res.latency_ms,
        "audio_seconds": clip.duration_seconds,
        "real_time_factor": rtf,
        "text": res.text,
        "error_code": res.error_code,
    }
