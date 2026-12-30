"""Local English transcription for authenticated desktop recordings."""
import io
import os
import threading
import wave
from pathlib import Path

_model = None
_lock = threading.Lock()
_tts = None
_tts_lock = threading.Lock()


def synthesize_audio(text: str) -> bytes:
    global _tts
    with _tts_lock:
        if _tts is None:
            from kokoro_onnx import Kokoro

            directory = Path(__file__).resolve().parents[1] / "models" / "kokoro"
            _tts = Kokoro(str(directory / "kokoro-v1.0.onnx"), str(directory / "voices-v1.0.bin"))
        samples, rate = _tts.create(text, voice="af_heart", lang="en-us")
        output = io.BytesIO()
        with wave.open(output, "wb") as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(rate)
            audio.writeframes((samples.clip(-1, 1) * 32767).astype("<i2").tobytes())
        return output.getvalue()


def transcribe_audio(audio: bytes) -> str:
    global _model
    # Serialize model initialization and inference on the local CPU.
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel

            _model = WhisperModel(
                os.environ.get("DEVMATE_WHISPER_MODEL", "base.en"),
                device="cpu",
                compute_type="int8",
            )
        segments, _ = _model.transcribe(
            io.BytesIO(audio), language="en", beam_size=3, vad_filter=True
        )
        return " ".join(segment.text.strip() for segment in segments).strip()
