from __future__ import annotations

"""
Live Offline Speaker Captions for Nova PC v1.0.
Captures Windows system speaker audio via WASAPI loopback (PyAudioWPatch — works on
speakers & Bluetooth headphones with zero virtual audio cables) and transcribes locally
with Vosk in real time.
"""

import json
import logging
import platform
import threading
import time
from typing import Callable, Optional

from src.voice.stt import find_vosk_model_dir

logger = logging.getLogger("NovaPC.Captions")


class LiveSpeakerCaptions:
    def __init__(
        self,
        on_caption: Callable[[str], None],
        on_state: Callable[[bool, str], None],
    ) -> None:
        self.on_caption = on_caption
        self.on_state = on_state
        self._running = False
        self._thread: Optional[threading.Thread] = None

    @property
    def is_active(self) -> bool:
        return self._running

    def toggle(self) -> bool:
        if self._running:
            self.stop()
            return False
        return self.start()

    def start(self) -> bool:
        if self._running:
            return True
        if platform.system() != "Windows":
            self.on_state(False, "Live speaker captions require Windows 10/11 WASAPI loopback.")
            return False
        model_dir = find_vosk_model_dir()
        if not model_dir:
            self.on_state(
                False,
                "Offline Vosk model missing. Drop a Vosk model folder into NovaPC/models/vosk/ to enable offline captions.",
            )
            return False
        self._running = True
        self._thread = threading.Thread(
            target=self._loop, args=(str(model_dir),), name="LiveCaptions", daemon=True
        )
        self._thread.start()
        return True

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self.on_state(False, "Live captions stopped.")

    def _loop(self, model_dir: str) -> None:
        p = None
        stream = None
        try:
            import numpy as np
            import pyaudiowpatch as pyaudio
            from vosk import KaldiRecognizer, Model, SetLogLevel

            SetLogLevel(-1)
            model = Model(model_dir)
            p = pyaudio.PyAudio()
            wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
            default_speakers = p.get_device_info_by_index(wasapi_info["defaultOutputDevice"])
            if not default_speakers.get("isLoopbackDevice"):
                for loopback in p.get_loopback_device_info_generator():
                    if default_speakers["name"] in loopback["name"]:
                        default_speakers = loopback
                        break

            rate = int(default_speakers["defaultSampleRate"])
            channels = max(1, int(default_speakers["maxInputChannels"]))
            rec = KaldiRecognizer(model, 16000)

            stream = p.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=rate,
                frames_per_buffer=2048,
                input=True,
                input_device_index=default_speakers["index"],
            )
            self.on_state(True, f"LIVE CAPTIONS ON ({default_speakers['name'][:28]})")

            while self._running:
                raw = stream.read(2048, exception_on_overflow=False)
                arr = np.frombuffer(raw, dtype=np.int16)
                if channels > 1:
                    arr = arr.reshape(-1, channels).mean(axis=1).astype(np.int16)
                if rate != 16000:
                    step = max(1, int(round(rate / 16000.0)))
                    arr = arr[::step]
                data_16k = arr.tobytes()
                if rec.AcceptWaveform(data_16k):
                    res = json.loads(rec.Result() or "{}")
                    txt = (res.get("text") or "").strip()
                    if txt:
                        self.on_caption(txt)
                else:
                    part = json.loads(rec.PartialResult() or "{}").get("partial", "").strip()
                    if part:
                        self.on_caption(part)
        except Exception as exc:
            logger.warning("LiveSpeakerCaptions error: %s", exc)
            self.on_state(False, f"Live captions unavailable: {exc}")
        finally:
            self._running = False
            try:
                if stream:
                    stream.stop_stream()
                    stream.close()
            except Exception:
                pass
            try:
                if p:
                    p.terminate()
            except Exception:
                pass
