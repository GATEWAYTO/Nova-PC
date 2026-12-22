from __future__ import annotations

import json
import logging
import queue
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from src.config_manager import ConfigManager
from src.paths import VOSK_MODELS_DIR

logger = logging.getLogger("NovaPC.STT")


def list_microphones() -> List[Tuple[Optional[int], str]]:
    """Return available input microphone devices [(index, name), ...]."""
    devices: List[Tuple[Optional[int], str]] = [(None, "System Default Microphone")]
    try:
        import sounddevice as sd

        for idx, dev in enumerate(sd.query_devices()):
            if dev.get("max_input_channels", 0) > 0:
                devices.append((idx, f"[{idx}] {dev.get('name', 'Mic')}"))
        return devices
    except Exception:
        pass
    try:
        import speech_recognition as sr

        for idx, name in enumerate(sr.Microphone.list_microphone_names()):
            devices.append((idx, f"[{idx}] {name}"))
    except Exception:
        pass
    return devices


def find_vosk_model_dir() -> Optional[Path]:
    """Locate an extracted Vosk model directory inside NovaPC/models/vosk/."""
    if not VOSK_MODELS_DIR.exists():
        return None
    if (VOSK_MODELS_DIR / "conf").exists() or (VOSK_MODELS_DIR / "am").exists():
        return VOSK_MODELS_DIR
    for child in VOSK_MODELS_DIR.iterdir():
        if child.is_dir() and ((child / "conf").exists() or (child / "am").exists()):
            return child
    return None


class VoiceListener:
    """
    Handles Push-to-Talk microphone capture and continuous Wake-Word detection.
    Uses offline Vosk (if model exists in NovaPC/models/vosk/) or SpeechRecognition.
    """

    def __init__(
        self,
        config: ConfigManager,
        on_transcript: Callable[[str], None],
        on_status: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.config = config
        self.on_transcript = on_transcript
        self.on_status = on_status or (lambda _s: None)
        self._wake_running = False
        self._wake_thread: Optional[threading.Thread] = None
        self._vosk_model = None

    def _load_vosk_model(self):
        if self._vosk_model is not None:
            return self._vosk_model
        model_dir = find_vosk_model_dir()
        if not model_dir:
            return None
        try:
            from vosk import Model, SetLogLevel

            SetLogLevel(-1)
            self._vosk_model = Model(str(model_dir))
            logger.info("Loaded offline Vosk model from %s", model_dir)
            return self._vosk_model
        except Exception as exc:
            logger.warning("Failed to load Vosk model: %s", exc)
            return None

    def listen_once_async(self, timeout: int = 6, phrase_time_limit: int = 12) -> None:
        threading.Thread(
            target=self._listen_once_worker,
            args=(timeout, phrase_time_limit),
            daemon=True,
        ).start()

    def _listen_once_worker(self, timeout: int, phrase_time_limit: int) -> None:
        self.on_status("Listening...")
        text = self.listen_once(timeout=timeout, phrase_time_limit=phrase_time_limit)
        if text:
            self.on_status("Voice captured")
            self.on_transcript(text)
        else:
            self.on_status("Ready")

    def listen_once(self, timeout: int = 6, phrase_time_limit: int = 12) -> str:
        engine = str(self.config.get("voice", "stt_engine", default="auto"))
        if engine in ("auto", "vosk") and find_vosk_model_dir() is not None:
            res = self._listen_vosk_once(seconds=min(phrase_time_limit, 8))
            if res:
                return res
            if engine == "vosk":
                return ""
        return self._listen_google_once(timeout=timeout, phrase_time_limit=phrase_time_limit)

    def _listen_vosk_once(self, seconds: int = 7) -> str:
        model = self._load_vosk_model()
        if model is None:
            return ""
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer

            samplerate = 16000
            dev_idx = self.config.get("voice", "mic_device_index", default=None)
            q: "queue.Queue[bytes]" = queue.Queue()
            rec = KaldiRecognizer(model, samplerate)

            def cb(indata, _frames, _time_info, _status):
                q.put(bytes(indata))

            chunks: List[str] = []
            with sd.RawInputStream(
                samplerate=samplerate,
                blocksize=8000,
                device=dev_idx,
                dtype="int16",
                channels=1,
                callback=cb,
            ):
                end_at = time.monotonic() + seconds
                silence_started = None
                while time.monotonic() < end_at:
                    try:
                        data = q.get(timeout=0.5)
                    except queue.Empty:
                        continue
                    if rec.AcceptWaveform(data):
                        parsed = json.loads(rec.Result())
                        t = parsed.get("text", "").strip()
                        if t:
                            chunks.append(t)
                            silence_started = time.monotonic()
                    else:
                        partial = json.loads(rec.PartialResult()).get("partial", "").strip()
                        if partial:
                            silence_started = None
                        elif chunks and silence_started and (time.monotonic() - silence_started > 1.5):
                            break
                final_txt = json.loads(rec.FinalResult()).get("text", "").strip()
                if final_txt:
                    chunks.append(final_txt)
            return " ".join(chunks).strip()
        except Exception as exc:
            logger.debug("Vosk single listen failed: %s", exc)
            return ""

    def _listen_google_once(self, timeout: int = 6, phrase_time_limit: int = 12) -> str:
        try:
            import speech_recognition as sr

            rec = sr.Recognizer()
            rec.energy_threshold = 300
            rec.dynamic_energy_threshold = True
            dev_idx = self.config.get("voice", "mic_device_index", default=None)
            lang = str(self.config.get("voice", "stt_language", default="hi-IN"))
            with sr.Microphone(device_index=dev_idx) as source:
                rec.adjust_for_ambient_noise(source, duration=0.4)
                audio = rec.listen(source, timeout=timeout, phrase_time_limit=phrase_time_limit)
            return rec.recognize_google(audio, language=lang).strip()
        except Exception as exc:
            logger.debug("SpeechRecognition failed: %s", exc)
            return ""

    def start_wake_listener(self) -> None:
        if self._wake_running:
            return
        self._wake_running = True
        self._wake_thread = threading.Thread(target=self._wake_loop, name="WakeWordLoop", daemon=True)
        self._wake_thread.start()

    def stop_wake_listener(self) -> None:
        self._wake_running = False

    def _matches_wake(self, text: str) -> Optional[str]:
        low = text.lower().strip()
        wake_words = self.config.get("voice", "wake_words", default=["nova", "namaste nova", "hey nova"])
        for w in wake_words:
            wl = str(w).lower().strip()
            if wl and wl in low:
                idx = low.find(wl)
                remainder = text[idx + len(wl) :].strip(" ,.:-")
                return remainder
        return None

    def _wake_loop(self) -> None:
        logger.info("Wake-word background listener started.")
        while self._wake_running:
            if not self.config.get("voice", "wake_word_enabled", default=False):
                time.sleep(1.5)
                continue

            model = self._load_vosk_model()
            if model is not None:
                self._wake_loop_vosk(model)
            else:
                self._wake_loop_sr()
            time.sleep(0.5)

    def _wake_loop_vosk(self, model) -> None:
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer

            samplerate = 16000
            dev_idx = self.config.get("voice", "mic_device_index", default=None)
            q: "queue.Queue[bytes]" = queue.Queue()
            rec = KaldiRecognizer(model, samplerate)

            def cb(indata, _frames, _time_info, _status):
                q.put(bytes(indata))

            with sd.RawInputStream(
                samplerate=samplerate,
                blocksize=8000,
                device=dev_idx,
                dtype="int16",
                channels=1,
                callback=cb,
            ):
                while self._wake_running and self.config.get("voice", "wake_word_enabled", default=False):
                    try:
                        data = q.get(timeout=0.5)
                    except queue.Empty:
                        continue
                    if rec.AcceptWaveform(data):
                        txt = json.loads(rec.Result()).get("text", "").strip()
                        if not txt:
                            continue
                        rem = self._matches_wake(txt)
                        if rem is not None:
                            if rem:
                                self.on_transcript(rem)
                            else:
                                self.on_status("Wake word heard! Listening...")
                                cmd = self._listen_vosk_once(seconds=7)
                                self.on_status("Ready")
                                if cmd:
                                    self.on_transcript(cmd)
        except Exception as exc:
            logger.debug("Vosk wake loop paused: %s", exc)
            time.sleep(3.0)

    def _wake_loop_sr(self) -> None:
        try:
            txt = self._listen_google_once(timeout=3, phrase_time_limit=4)
            if not txt:
                return
            rem = self._matches_wake(txt)
            if rem is not None:
                if rem:
                    self.on_transcript(rem)
                else:
                    self.on_status("Wake word heard! Listening...")
                    cmd = self._listen_google_once(timeout=5, phrase_time_limit=10)
                    self.on_status("Ready")
                    if cmd:
                        self.on_transcript(cmd)
        except Exception:
            time.sleep(2.0)
