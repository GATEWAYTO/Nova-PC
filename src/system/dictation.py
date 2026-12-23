from __future__ import annotations

"""
Live Hands-Free Dictation Engine for Nova PC v1.0.
Continuously listens to your voice and types directly into whichever app is focused
(WhatsApp, Chrome, Notepad, Word, etc.) using clipboard-paste (supports both English & Hindi!).
Stops when you say 'stop typing', 'stop dictation', 'टाइपिंग बंद करो', or press Ctrl+Alt+D / Ctrl+Alt+X.
"""

import logging
import platform
import threading
import time
from typing import Callable, Optional

from src.config_manager import ConfigManager

logger = logging.getLogger("NovaPC.Dictation")

STOP_PHRASES = (
    "stop typing",
    "stop dictation",
    "end dictation",
    "टाइपिंग बंद करो",
    "लिखना बंद करो",
    "dictation band karo",
)

SEND_PHRASES = ("send message", "press enter", "एंटर दबाओ", "मैसेज भेजो")
NEWLINE_PHRASES = ("new line", "next line", "नई लाइन")
DELETE_PHRASES = ("delete word", "backspace", "मिटाओ")


class LiveDictationManager:
    def __init__(
        self,
        config: ConfigManager,
        on_state_change: Callable[[bool, str], None],
        on_typed_text: Callable[[str], None],
    ) -> None:
        self.config = config
        self.on_state_change = on_state_change
        self.on_typed_text = on_typed_text
        self._active = False
        self._thread: Optional[threading.Thread] = None

    @property
    def is_active(self) -> bool:
        return self._active

    def toggle(self) -> bool:
        if self._active:
            self.stop()
            return False
        self.start()
        return True

    def start(self) -> None:
        if self._active:
            return
        self._active = True
        self.on_state_change(True, "Live Dictation ON — speak naturally; say 'stop typing' to finish.")
        self._thread = threading.Thread(target=self._loop, name="LiveDictation", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if not self._active:
            return
        self._active = False
        self.on_state_change(False, "Live Dictation stopped.")

    def _inject_text(self, text: str) -> None:
        """Type text cleanly into the active window using clipboard paste (works for Hindi & English)."""
        try:
            import pyautogui
            import pyperclip

            pyperclip.copy(text + " ")
            time.sleep(0.04)
            pyautogui.hotkey("ctrl", "v")
        except Exception as exc:
            logger.debug("Clipboard paste failed (%s), falling back to pyautogui.write", exc)
            try:
                import pyautogui

                pyautogui.write(text + " ", interval=0.01)
            except Exception:
                pass

    def _press_key(self, key: str) -> None:
        try:
            import pyautogui

            pyautogui.press(key)
        except Exception:
            pass

    def _loop(self) -> None:
        try:
            import speech_recognition as sr
        except ImportError:
            self._active = False
            self.on_state_change(False, "SpeechRecognition not installed for Live Dictation.")
            return

        rec = sr.Recognizer()
        rec.pause_threshold = 0.7
        rec.dynamic_energy_threshold = True
        lang = self.config.get("voice", "stt_language", default="hi-IN")
        mic_idx = self.config.get("voice", "mic_device_index", default=None)

        try:
            with sr.Microphone(device_index=mic_idx) as source:
                rec.adjust_for_ambient_noise(source, duration=0.4)
                while self._active:
                    try:
                        audio = rec.listen(source, timeout=4, phrase_time_limit=12)
                    except sr.WaitTimeoutError:
                        continue
                    except Exception:
                        continue

                    if not self._active:
                        break
                    try:
                        text = rec.recognize_google(audio, language=lang).strip()
                    except Exception:
                        continue
                    if not text:
                        continue

                    tl = text.lower()
                    if any(p in tl for p in STOP_PHRASES):
                        self.stop()
                        break
                    if any(p == tl for p in SEND_PHRASES):
                        self._press_key("enter")
                        self.on_typed_text("[ENTER]")
                        continue
                    if any(p == tl for p in NEWLINE_PHRASES):
                        self._press_key("enter")
                        self.on_typed_text("[NEW LINE]")
                        continue
                    if any(p == tl for p in DELETE_PHRASES):
                        self._press_key("backspace")
                        self.on_typed_text("[BACKSPACE]")
                        continue

                    self._inject_text(text)
                    self.on_typed_text(text)
        except Exception as exc:
            logger.error("LiveDictation loop error: %s", exc)
            self._active = False
            self.on_state_change(False, f"Dictation error: {exc}")
