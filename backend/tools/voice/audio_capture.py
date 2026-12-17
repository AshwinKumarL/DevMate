"""M09 Microphone Capture and Audio Lifecycle Handling (Ashwin)."""

from __future__ import annotations

from dataclasses import dataclass
import io
from typing import Any, Protocol
import wave


@dataclass(frozen=True)
class AudioClip:
    wav_bytes: bytes
    sample_rate: int
    channels: int
    duration_seconds: float


class AudioCaptureBackend(Protocol):
    def list_input_devices(self) -> list[str]: ...
    def record_pcm16(self, duration_seconds: float, sample_rate: int, channels: int) -> bytes: ...


class SoundDeviceBackend:
    """Optional sounddevice-backed capture; reports availability honestly."""

    def __init__(self) -> None:
        try:
            import sounddevice as sd  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("sounddevice_not_installed") from exc
        self._sd = sd

    def list_input_devices(self) -> list[str]:
        devices = self._sd.query_devices()
        return [str(d["name"]) for d in devices if int(d.get("max_input_channels", 0)) > 0]

    def record_pcm16(self, duration_seconds: float, sample_rate: int, channels: int) -> bytes:
        frames = int(max(0.1, duration_seconds) * sample_rate)
        data = self._sd.rec(frames, samplerate=sample_rate, channels=channels, dtype="int16")
        self._sd.wait()
        return bytes(data.tobytes())


class MicrophoneRecorder:
    """Manages microphone capture, cancellation, and device/permission errors."""

    def __init__(self, backend: AudioCaptureBackend | None = None, sample_rate: int = 16000, channels: int = 1) -> None:
        self._backend = backend
        self.sample_rate = sample_rate
        self.channels = channels
        self._cancelled = False

    def _get_backend(self) -> AudioCaptureBackend:
        if self._backend is not None:
            return self._backend
        return SoundDeviceBackend()

    def cancel(self) -> None:
        self._cancelled = True

    def record(self, duration_seconds: float = 5.0) -> tuple[AudioClip | None, str | None, str | None]:
        """Record audio and return (clip, error_code, error_message)."""
        self._cancelled = False
        if duration_seconds <= 0 or duration_seconds > 60:
            return None, "invalid_duration", "Recording duration must be between 0 and 60 seconds."

        try:
            backend = self._get_backend()
            devices = backend.list_input_devices()
        except PermissionError as exc:
            return None, "microphone_permission_denied", f"Microphone permission denied: {exc}"
        except Exception as exc:
            return None, "audio_capture_unavailable", f"Microphone backend unavailable: {exc}"

        if not devices:
            return None, "microphone_unavailable", "No microphone input device detected."

        if self._cancelled:
            return None, "recording_cancelled", "Audio recording was cancelled."

        try:
            pcm_bytes = backend.record_pcm16(duration_seconds, self.sample_rate, self.channels)
        except PermissionError as exc:
            return None, "microphone_permission_denied", f"Microphone permission denied: {exc}"
        except Exception as exc:
            return None, "recording_failed", f"Audio capture failed: {exc}"

        if self._cancelled:
            return None, "recording_cancelled", "Audio recording was cancelled."

        if not pcm_bytes:
            return None, "empty_audio", "Captured audio was empty."

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(pcm_bytes)

        actual_duration = len(pcm_bytes) / (self.sample_rate * self.channels * 2)
        return AudioClip(
            wav_bytes=buf.getvalue(),
            sample_rate=self.sample_rate,
            channels=self.channels,
            duration_seconds=round(actual_duration, 3),
        ), None, None
