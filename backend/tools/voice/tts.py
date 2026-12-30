"""M09 Text-to-Speech (TTS) Adapter Interface and Windows SAPI Provider (Ashwin)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class TTSResult:
    ok: bool
    spoken_chars: int = 0
    error_code: str | None = None
    error_message: str | None = None


class TTSAdapter(Protocol):
    def speak(self, text: str) -> TTSResult: ...
    def stop(self) -> None: ...


class WindowsSAPITTSAdapter:
    """TTS adapter using pyttsx3 or Windows SAPI COM; fails honestly if unavailable."""

    def __init__(self) -> None:
        self._engine = None
        self._interrupted = False

    def _init_engine(self):
        if self._engine is not None:
            return self._engine
        try:
            import pyttsx3  # type: ignore[import-not-found]

            self._engine = ("pyttsx3", pyttsx3.init())
            return self._engine
        except ImportError:
            pass

        try:
            import win32com.client  # type: ignore[import-not-found]

            self._engine = ("sapi", win32com.client.Dispatch("SAPI.SpVoice"))
            return self._engine
        except Exception:
            return None

    def stop(self) -> None:
        self._interrupted = True
        if self._engine is None:
            return
        kind, engine = self._engine
        try:
            if kind == "pyttsx3":
                engine.stop()
            elif kind == "sapi":
                engine.Speak("", 2)  # SVSFPurgeBeforeSpeak
        except Exception:
            pass

    def speak(self, text: str) -> TTSResult:
        clean = (text or "").strip()
        if not clean:
            return TTSResult(ok=False, error_code="empty_text", error_message="No text to speak.")

        self._interrupted = False
        loaded = self._init_engine()
        if loaded is None:
            return TTSResult(
                ok=False,
                error_code="tts_backend_unavailable",
                error_message="No TTS engine (pyttsx3 or SAPI) is available.",
            )

        kind, engine = loaded
        try:
            if kind == "pyttsx3":
                engine.say(clean)
                engine.runAndWait()
            else:
                engine.Speak(clean)
            if self._interrupted:
                return TTSResult(ok=False, error_code="tts_interrupted", error_message="Speech was interrupted.")
            return TTSResult(ok=True, spoken_chars=len(clean))
        except Exception as exc:
            return TTSResult(ok=False, error_code="tts_failed", error_message=f"TTS failed: {exc}")
