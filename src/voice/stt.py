from __future__ import annotations

import json
import logging
import queue
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.config_manager import ConfigManager
from src.paths import VOSK_MODELS_DIR, get_user_vosk_dir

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


def find_vosk_model_dir(preferred_name: Optional[str] = None) -> Optional[Path]:
    """Locate an extracted Vosk model directory in portable models/vosk/ or LocalAppData fallback."""
    roots = [VOSK_MODELS_DIR, get_user_vosk_dir()]
    if preferred_name:
        for root in roots:
            cand = root / preferred_name
            if cand.is_dir() and ((cand / "conf").exists() or (cand / "am").exists()):
                return cand
    for root in roots:
        if not root.exists():
            continue
        if (root / "conf").exists() or (root / "am").exists():
            return root
        for child in sorted(root.iterdir()):
            if child.is_dir() and ((child / "conf").exists() or (child / "am").exists()):
                return child
    return None


def capture_pcm_sounddevice(
    device_index: Optional[int] = None,
    timeout: float = 6.0,
    phrase_time_limit: float = 12.0,
    samplerate: int = 16000,
    silence_seconds: float = 1.25,
) -> bytes:
    """
    Record 16kHz 16-bit mono PCM audio directly via sounddevice (no PyAudio needed!).
    Automatically calibrates ambient noise for 0.35s, waits for speech up to `timeout`,
    and stops once the speaker pauses for `silence_seconds`.
    """
    import numpy as np
    import sounddevice as sd

    block_ms = 100
    blocksize = int(samplerate * block_ms / 1000)
    q: "queue.Queue[bytes]" = queue.Queue()

    def cb(indata, _frames, _time_info, _status):
        q.put(bytes(indata))

    frames: List[bytes] = []
    speech_started = False
    speech_start_t = 0.0
    last_voice_t = 0.0
    start_t = time.monotonic()

    with sd.RawInputStream(
        samplerate=samplerate,
        blocksize=blocksize,
        device=device_index,
        dtype="int16",
        channels=1,
        callback=cb,
    ):
        # Quick ambient noise calibration (~0.35s)
        calib_rms: List[float] = []
        calib_end = time.monotonic() + 0.35
        while time.monotonic() < calib_end:
            try:
                chunk = q.get(timeout=0.2)
            except queue.Empty:
                continue
            arr = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
            calib_rms.append(float(np.sqrt(np.mean(arr * arr))) if arr.size else 0.0)
        ambient = (sum(calib_rms) / len(calib_rms)) if calib_rms else 150.0
        threshold = max(240.0, min(2200.0, ambient * 2.2 + 120.0))

        while True:
            now = time.monotonic()
            if not speech_started and (now - start_t) > timeout:
                break
            if speech_started and (now - speech_start_t) > phrase_time_limit:
                break
            if speech_started and (now - last_voice_t) > silence_seconds:
                break
            try:
                chunk = q.get(timeout=0.2)
            except queue.Empty:
                continue
            arr = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
            rms = float(np.sqrt(np.mean(arr * arr))) if arr.size else 0.0
            if rms >= threshold:
                if not speech_started:
                    speech_started = True
                    speech_start_t = time.monotonic()
                last_voice_t = time.monotonic()
                frames.append(chunk)
            elif speech_started:
                frames.append(chunk)

    return b"".join(frames) if speech_started else b""


def probe_microphone(device_index: Optional[int] = None, duration: float = 1.0) -> Dict[str, Any]:
    """
    Open the microphone briefly via sounddevice to:
    1. Trigger Windows 11 to register NovaPC.exe under Desktop Apps Microphone history.
    2. Measure peak mic level so the user sees instant verification.
    """
    try:
        import numpy as np
        import sounddevice as sd

        samplerate = 16000
        rec = sd.rec(
            int(samplerate * duration),
            samplerate=samplerate,
            channels=1,
            dtype="int16",
            device=device_index,
        )
        sd.wait()
        peak = float(np.max(np.abs(rec))) / 32768.0 if rec.size else 0.0
        pct = min(100, int(round(peak * 100)))
        return {
            "ok": True,
            "peak_percent": pct,
            "message": f"Microphone active! Peak input level: {pct}%. Windows has registered NovaPC.exe.",
        }
    except Exception as exc:
        return {
            "ok": False,
            "peak_percent": 0,
            "message": f"Microphone access failed: {exc}",
        }


class VoiceListener:
    """
    Handles Push-to-Talk microphone capture and continuous Wake-Word detection.
    Uses offline Vosk (if installed in NovaPC/models/vosk/) or SpeechRecognition
    powered by sounddevice (works out-of-the-box with zero PyAudio dependency).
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
        self._vosk_model_path: Optional[Path] = None

    def reset_vosk_model(self) -> None:
        """Clear cached Vosk model so a newly downloaded model loads immediately."""
        self._vosk_model = None
        self._vosk_model_path = None

    def _load_vosk_model(self):
        pref = str(self.config.get("voice", "vosk_model", default="") or "").strip() or None
        model_dir = find_vosk_model_dir(preferred_name=pref)
        if not model_dir:
            return None
        if self._vosk_model is not None and self._vosk_model_path == model_dir:
            return self._vosk_model
        try:
            from vosk import Model, SetLogLevel

            SetLogLevel(-1)
            self._vosk_model = Model(str(model_dir))
            self._vosk_model_path = model_dir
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
        pref = str(self.config.get("voice", "vosk_model", default="") or "").strip() or None
        if engine in ("auto", "vosk") and find_vosk_model_dir(preferred_name=pref) is not None:
            res = self._listen_vosk_once(seconds=min(phrase_time_limit, 9))
            if res:
                return res
            if engine == "vosk":
                return ""
        return self._listen_google_once(timeout=timeout, phrase_time_limit=phrase_time_limit)

    def _listen_vosk_once(self, seconds: int = 8) -> str:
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
                        elif chunks and silence_started and (time.monotonic() - silence_started > 1.4):
                            break
                final_txt = json.loads(rec.FinalResult()).get("text", "").strip()
                if final_txt:
                    chunks.append(final_txt)
            return " ".join(chunks).strip()
        except Exception as exc:
            logger.warning("Vosk single listen failed: %s", exc)
            return ""

    def _listen_google_once(self, timeout: int = 6, phrase_time_limit: int = 12) -> str:
        try:
            import speech_recognition as sr

            rec = sr.Recognizer()
            dev_idx = self.config.get("voice", "mic_device_index", default=None)
            lang = str(self.config.get("voice", "stt_language", default="hi-IN"))

            # Primary path: sounddevice (bundled, zero PyAudio needed!)
            try:
                pcm = capture_pcm_sounddevice(
                    device_index=dev_idx,
                    timeout=float(timeout),
                    phrase_time_limit=float(phrase_time_limit),
                )
                if not pcm:
                    return ""
                audio = sr.AudioData(pcm, 16000, 2)
                return rec.recognize_google(audio, language=lang).strip()
            except Exception as sd_exc:
                logger.debug("sounddevice STT fallback (%s), trying sr.Microphone", sd_exc)

            # Secondary fallback if PyAudio happens to be installed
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
                                cmd = self._listen_vosk_once(seconds=8)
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
