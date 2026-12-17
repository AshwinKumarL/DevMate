"""Tests for M09 audio capture, STT, TTS, and unified voice pipeline."""

import asyncio

from backend.tools.voice.audio_capture import AudioClip, MicrophoneRecorder
from backend.tools.voice.pipeline import VoicePipeline, VoiceState
from backend.tools.voice.stt import FasterWhisperAdapter, TranscriptionResult, benchmark_stt
from backend.tools.voice.tts import TTSResult, WindowsSAPITTSAdapter


class _MockCaptureBackend:
    def __init__(self, devices=None, pcm=b"\x01\x00" * 1600, error: Exception | None = None) -> None:
        self._devices = ["Built-in Mic"] if devices is None else devices
        self._pcm = pcm
        self._error = error

    def list_input_devices(self) -> list[str]:
        if self._error is not None:
            raise self._error
        return list(self._devices)

    def record_pcm16(self, duration_seconds: float, sample_rate: int, channels: int) -> bytes:
        if self._error is not None:
            raise self._error
        return self._pcm


class _MockSTT:
    def __init__(self, result: TranscriptionResult) -> None:
        self._result = result

    def transcribe(self, clip: AudioClip) -> TranscriptionResult:
        return self._result


class _MockTTS:
    def __init__(self, ok: bool = True) -> None:
        self.ok = ok
        self.spoken: list[str] = []
        self.stopped = False

    def speak(self, text: str) -> TTSResult:
        self.spoken.append(text)
        if not self.ok:
            return TTSResult(ok=False, error_code="tts_failed", error_message="Speaker error")
        return TTSResult(ok=True, spoken_chars=len(text))

    def stop(self) -> None:
        self.stopped = True


def test_microphone_recorder_handles_valid_missing_and_permission_errors() -> None:
    rec = MicrophoneRecorder(backend=_MockCaptureBackend())
    clip, code, _ = rec.record(duration_seconds=0.5)
    assert code is None and clip is not None and len(clip.wav_bytes) > 44

    no_mic = MicrophoneRecorder(backend=_MockCaptureBackend(devices=[]))
    _, code, _ = no_mic.record(duration_seconds=0.5)
    assert code == "microphone_unavailable"

    denied = MicrophoneRecorder(backend=_MockCaptureBackend(error=PermissionError("OS blocked")))
    _, code, _ = denied.record(duration_seconds=0.5)
    assert code == "microphone_permission_denied"


def test_voice_pipeline_routes_transcript_to_text_path_and_handles_failures() -> None:
    dispatched: list[str] = []

    async def fake_submit(text: str) -> str:
        dispatched.append(text)
        return "Verified Python 3.11.9"

    tts = _MockTTS(ok=True)
    pipe = VoicePipeline(
        recorder=MicrophoneRecorder(backend=_MockCaptureBackend()),
        stt=_MockSTT(TranscriptionResult(ok=True, text="Check Python version", latency_ms=42.0)),
        tts=tts,
    )
    res = asyncio.run(pipe.process_voice_turn(fake_submit, duration_seconds=0.5))
    assert res.ok is True
    assert res.state == VoiceState.IDLE
    assert dispatched == ["Check Python version"]
    assert tts.spoken == ["Verified Python 3.11.9"]

    # TTS failure must not crash or erase verified text reply
    failing_tts = _MockTTS(ok=False)
    pipe_tts_fail = VoicePipeline(
        recorder=MicrophoneRecorder(backend=_MockCaptureBackend()),
        stt=_MockSTT(TranscriptionResult(ok=True, text="List docs", latency_ms=15.0)),
        tts=failing_tts,
    )
    res2 = asyncio.run(pipe_tts_fail.process_voice_turn(fake_submit, duration_seconds=0.5))
    assert res2.ok is True
    assert res2.spoken is False
    assert res2.reply == "Verified Python 3.11.9"

    # Transcription failure transitions to ERROR cleanly
    pipe_stt_fail = VoicePipeline(
        recorder=MicrophoneRecorder(backend=_MockCaptureBackend()),
        stt=_MockSTT(TranscriptionResult(ok=False, error_code="no_speech_detected", error_message="Silent")),
        tts=tts,
    )
    res3 = asyncio.run(pipe_stt_fail.process_voice_turn(fake_submit, duration_seconds=0.5))
    assert res3.ok is False
    assert res3.state == VoiceState.ERROR
    assert res3.error_code == "no_speech_detected"


def test_stt_and_tts_unavailable_and_benchmark_helper() -> None:
    clip = AudioClip(wav_bytes=b"RIFF....", sample_rate=16000, channels=1, duration_seconds=1.0)
    bench = benchmark_stt(_MockSTT(TranscriptionResult(ok=True, text="hello", latency_ms=50.0)), clip)
    assert bench["ok"] is True
    assert bench["real_time_factor"] == 0.05

    # Default FasterWhisperAdapter without faster-whisper installed reports unavailable cleanly
    fw = FasterWhisperAdapter()
    fw_res = fw.transcribe(clip)
    if not fw_res.ok:
        assert fw_res.error_code in {"stt_backend_unavailable", "transcription_failed"}

    # Empty text TTS check
    sapi = WindowsSAPITTSAdapter()
    assert sapi.speak("").error_code == "empty_text"
