from __future__ import annotations

"""
Nova PC v1.0 — Instant Phrase-by-Phrase Voice Engine + Voice Barge-In.
- Streams Edge-TTS neural audio directly in RAM (io.BytesIO, zero .mp3 files)
  with automatic offline Windows SAPI5 (pyttsx3) fallback.
- PhraseStreamSpeaker flushes sentences immediately as the LLM streams tokens.
- Instant spoken acknowledgment ("Working on it, Malik" / "ठीक है मालिक, कर रहा हूँ").
- BargeInMonitor detects user voice while Nova speaks and interrupts mid-sentence.
"""

import asyncio
import io
import logging
import queue
import re
import threading
import time
from typing import Callable, Dict, List, Optional

from src.config_manager import ConfigManager

logger = logging.getLogger("NovaPC.TTS")

HINDI_OWNER_GREETING = "नमस्ते मालिक"
ACK_EN = "Working on it, Malik."
ACK_HI = "ठीक है मालिक, कर रहा हूँ।"

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_MARKDOWN_CLEAN_RE = re.compile(
    r"(<tool>.*?</tool>|<visual.*?</visual>|<svg.*?</svg>|```.*?```|`+|[*_#~>]+)",
    re.DOTALL | re.IGNORECASE,
)
_PHRASE_BOUNDARY_RE = re.compile(r"(?<=[.!?।])\s+|\n+")
_HINGLISH_HINTS = {
    "malik", "namaste", "kaise", "kya", "hai", "hain", "karo", "kholo", "batao",
    "theek", "acha", "accha", "haan", "nahi", "mera", "meri", "tum", "aap",
    "samajh", "chalu", "band", "khul", "ho", "gaya", "diya", "shukriya",
}


class VoiceSpeaker:
    """Zero-disk-clutter TTS engine with live phrase callbacks & barge-in support."""

    def __init__(self, config: ConfigManager) -> None:
        self.config = config
        self._queue: "queue.Queue[Optional[Dict[str, object]]]" = queue.Queue()
        self._stop_event = threading.Event()
        self._interrupt_event = threading.Event()
        self._speaking_flag = threading.Event()
        self._mixer_ready = False
        self.on_speaking_change: Optional[Callable[[bool], None]] = None
        self.on_phrase_spoken: Optional[Callable[[str], None]] = None
        self.on_queue_drained: Optional[Callable[[], None]] = None
        self._init_mixer()
        self._worker = threading.Thread(target=self._loop, name="TTSWorker", daemon=True)
        self._worker.start()

    @property
    def is_speaking(self) -> bool:
        return self._speaking_flag.is_set()

    def _init_mixer(self) -> None:
        try:
            import pygame

            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=24000, size=-16, channels=1, buffer=2048)
            self._mixer_ready = True
        except Exception as exc:
            logger.warning("pygame.mixer unavailable (will use offline SAPI5 fallback): %s", exc)
            self._mixer_ready = False

    def clean_text_for_speech(self, text: str) -> str:
        cleaned = _MARKDOWN_CLEAN_RE.sub(" ", text or "")
        cleaned = re.sub(r"https?://\S+", "link", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned

    def select_voice(self, text: str, force_hindi: bool = False) -> str:
        hindi_voice = str(self.config.get("voice", "hindi_voice", default="hi-IN-MadhurNeural"))
        english_voice = str(self.config.get("voice", "english_voice", default="en-IN-PrabhatNeural"))
        if force_hindi:
            return hindi_voice

        mode = str(self.config.get("voice", "voice_mode", default="multi_voice"))
        if mode in ("hindi_native", "hinglish"):
            return hindi_voice
        if mode == "english_in":
            return english_voice

        if _DEVANAGARI_RE.search(text):
            return hindi_voice
        words = set(re.findall(r"[a-zA-Z]+", text.lower()))
        if words.intersection(_HINGLISH_HINTS):
            return hindi_voice
        return english_voice

    def speak(
        self,
        text: str,
        force_hindi: bool = False,
        priority: bool = False,
        notify_done: bool = False,
    ) -> None:
        if not self.config.get("voice", "tts_enabled", default=True) and not priority:
            return
        cleaned = self.clean_text_for_speech(text)
        if not cleaned:
            return
        if priority:
            self.stop_speaking()
        self._queue.put(
            {"text": cleaned, "force_hindi": force_hindi, "notify_done": notify_done}
        )

    def speak_phrase(self, phrase: str, force_hindi: bool = False) -> None:
        """Queue a single streamed phrase immediately without clearing earlier phrases."""
        self.speak(phrase, force_hindi=force_hindi, priority=False, notify_done=False)

    def mark_turn_end(self) -> None:
        """Signal the TTS worker to trigger on_queue_drained once all queued phrases finish."""
        self._queue.put({"text": "", "force_hindi": False, "notify_done": True})

    def speak_instant_ack(self, user_text: str = "") -> str:
        """Immediately speak 'Working on it, Malik' (or Hindi equivalent) before heavy planning."""
        vmode = str(self.config.get("voice", "voice_mode", default="multi_voice"))
        use_hi = (
            vmode == "hindi_native"
            or bool(_DEVANAGARI_RE.search(user_text or ""))
            or bool(set(re.findall(r"[a-zA-Z]+", (user_text or "").lower())).intersection(_HINGLISH_HINTS))
        )
        msg = ACK_HI if use_hi else ACK_EN
        if self.config.get("voice", "instant_ack_enabled", default=True):
            self.speak(msg, force_hindi=use_hi, priority=True)
        return msg

    def speak_greeting(self, with_brief: Optional[str] = None) -> None:
        """Speak 'नमस्ते मालिक' in natural Devanagari Hindi voice (RAM streamed, zero MP3 files)."""
        msg = with_brief if with_brief else HINDI_OWNER_GREETING
        self.speak(msg, force_hindi=True, priority=True)

    def stop_speaking(self) -> None:
        self._interrupt_event.set()
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        if self._mixer_ready:
            try:
                import pygame

                if pygame.mixer.music.get_busy():
                    pygame.mixer.music.stop()
            except Exception:
                pass
        if self._speaking_flag.is_set():
            self._speaking_flag.clear()
            if self.on_speaking_change:
                try:
                    self.on_speaking_change(False)
                except Exception:
                    pass

    def shutdown(self) -> None:
        self.stop_speaking()
        self._stop_event.set()
        self._queue.put(None)

    def _set_speaking(self, state: bool) -> None:
        was = self._speaking_flag.is_set()
        if state:
            self._speaking_flag.set()
        else:
            self._speaking_flag.clear()
        if was != state and self.on_speaking_change:
            try:
                self.on_speaking_change(state)
            except Exception:
                pass

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            item = self._queue.get()
            if item is None:
                break
            self._interrupt_event.clear()
            text = str(item.get("text", "")).strip()
            notify_done = bool(item.get("notify_done", False))
            if not text:
                if notify_done and self._queue.empty() and not self._interrupt_event.is_set():
                    self._set_speaking(False)
                    if self.on_queue_drained:
                        try:
                            self.on_queue_drained()
                        except Exception:
                            pass
                continue

            force_hindi = bool(item.get("force_hindi", False))
            voice = self.select_voice(text, force_hindi=force_hindi)
            rate = str(self.config.get("voice", "rate", default="+0%"))
            pitch = str(self.config.get("voice", "pitch", default="+0Hz"))
            volume = float(self.config.get("voice", "volume", default=1.0))

            self._set_speaking(True)
            chunks = self._split_sentences(text)
            for chunk in chunks:
                if self._interrupt_event.is_set() or self._stop_event.is_set():
                    break
                if self.on_phrase_spoken:
                    try:
                        self.on_phrase_spoken(chunk)
                    except Exception:
                        pass
                ok = self._speak_edge_in_memory(chunk, voice, rate, pitch, volume)
                if not ok:
                    self._speak_offline_sapi5(chunk, force_hindi or ("hi-IN" in voice), volume)

            if self._queue.empty():
                self._set_speaking(False)
                if notify_done and not self._interrupt_event.is_set() and self.on_queue_drained:
                    try:
                        self.on_queue_drained()
                    except Exception:
                        pass

    @staticmethod
    def _split_sentences(text: str, max_len: int = 220) -> List[str]:
        parts = _PHRASE_BOUNDARY_RE.split(text)
        out: List[str] = []
        buf = ""
        for p in parts:
            p = p.strip()
            if not p:
                continue
            if len(buf) + len(p) + 1 <= max_len:
                buf = f"{buf} {p}".strip()
            else:
                if buf:
                    out.append(buf)
                buf = p
        if buf:
            out.append(buf)
        return out or [text]

    def _speak_edge_in_memory(
        self, text: str, voice: str, rate: str, pitch: str, volume: float
    ) -> bool:
        if not self._mixer_ready:
            self._init_mixer()
            if not self._mixer_ready:
                return False
        try:
            import edge_tts
            import pygame

            async def _fetch_bytes() -> bytes:
                comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
                buf = io.BytesIO()
                async for chunk in comm.stream():
                    if chunk.get("type") == "audio":
                        buf.write(chunk["data"])
                return buf.getvalue()

            audio_bytes = asyncio.run(_fetch_bytes())
            if not audio_bytes:
                return False

            mem_stream = io.BytesIO(audio_bytes)
            mem_stream.seek(0)
            pygame.mixer.music.set_volume(max(0.0, min(1.0, volume)))
            try:
                pygame.mixer.music.load(mem_stream, "mp3")
            except TypeError:
                pygame.mixer.music.load(mem_stream)
            pygame.mixer.music.play()

            clock = pygame.time.Clock()
            while pygame.mixer.music.get_busy():
                if self._interrupt_event.is_set() or self._stop_event.is_set():
                    pygame.mixer.music.stop()
                    break
                clock.tick(20)
            return True
        except Exception as exc:
            logger.debug("In-memory edge-tts failed, falling back to offline SAPI5: %s", exc)
            return False

    def _speak_offline_sapi5(self, text: str, prefer_hindi: bool, volume: float) -> None:
        """Direct offline Windows SAPI5 synthesis — zero audio files written to disk."""
        try:
            import pyttsx3

            engine = pyttsx3.init()
            engine.setProperty("volume", max(0.0, min(1.0, volume)))
            voices = engine.getProperty("voices") or []
            chosen = None
            for v in voices:
                vname = f"{getattr(v, 'name', '')} {getattr(v, 'id', '')}".lower()
                if prefer_hindi and any(k in vname for k in ("hemant", "kalpana", "hindi", "hi-in")):
                    chosen = v.id
                    break
                if not prefer_hindi and any(k in vname for k in ("ravi", "heera", "en-in", "india")):
                    chosen = v.id
                    break
            if chosen:
                engine.setProperty("voice", chosen)
            engine.say(text)
            engine.runAndWait()
            engine.stop()
        except Exception as exc:
            logger.warning("Offline SAPI5 TTS unavailable: %s", exc)


class PhraseStreamSpeaker:
    """
    Buffers streamed LLM tokens and immediately dispatches finished phrases to VoiceSpeaker
    so Nova PC starts replying aloud in ~1-2 seconds instead of waiting for the full answer.
    """

    def __init__(self, speaker: VoiceSpeaker, enabled: bool = True) -> None:
        self.speaker = speaker
        self.enabled = enabled
        self._buf = ""
        self.spoken_any = False
        self._suppressed = False

    def feed(self, piece: str) -> None:
        if not self.enabled or self._suppressed or not piece:
            return
        self._buf += piece
        if any(tag in self._buf for tag in ("<tool>", "<visual", "<svg")):
            self._suppressed = True
            self._buf = ""
            return

        # Flush on sentence-ending punctuation or newline, or comma after >= 55 chars
        while True:
            m = re.search(r"([.!?।]\s+|\n+|,\s+)", self._buf)
            if not m:
                break
            sep = m.group(1)
            end_idx = m.end()
            candidate = self._buf[:end_idx].strip()
            if sep.startswith(",") and len(candidate) < 55:
                break
            if len(candidate) < 12 and not sep.startswith("\n"):
                break
            self._buf = self._buf[end_idx:]
            self.speaker.speak_phrase(candidate)
            self.spoken_any = True

    def flush(self) -> None:
        if not self.enabled or self._suppressed:
            return
        rem = self._buf.strip()
        self._buf = ""
        if rem:
            self.speaker.speak_phrase(rem)
            self.spoken_any = True
        if self.spoken_any:
            self.speaker.mark_turn_end()


class BargeInMonitor:
    """
    Lightweight microphone RMS energy monitor that detects when the owner speaks over Nova PC
    and immediately interrupts playback to listen (recommended with headphones).
    """

    def __init__(
        self,
        config: ConfigManager,
        speaker: VoiceSpeaker,
        on_barge_in: Callable[[], None],
    ) -> None:
        self.config = config
        self.speaker = speaker
        self.on_barge_in = on_barge_in
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="BargeInVAD", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def _loop(self) -> None:
        while self._running:
            if (
                not self.config.get("voice", "barge_in_enabled", default=False)
                or not self.speaker.is_speaking
            ):
                time.sleep(0.25)
                continue
            try:
                import numpy as np
                import sounddevice as sd

                threshold = float(self.config.get("voice", "barge_in_threshold", default=0.045))
                mic_idx = self.config.get("voice", "mic_device_index", default=None)
                hits = 0
                with sd.InputStream(
                    samplerate=16000,
                    channels=1,
                    dtype="float32",
                    blocksize=1600,
                    device=mic_idx,
                ) as stream:
                    while self._running and self.speaker.is_speaking and self.config.get("voice", "barge_in_enabled", default=False):
                        data, _ = stream.read(1600)
                        rms = float(np.sqrt(np.mean(np.square(data))))
                        if rms >= threshold:
                            hits += 1
                            if hits >= 3:
                                logger.info("Voice barge-in triggered (rms=%.4f)", rms)
                                self.speaker.stop_speaking()
                                self.on_barge_in()
                                time.sleep(0.8)
                                break
                        else:
                            hits = max(0, hits - 1)
            except Exception as exc:
                logger.debug("BargeInMonitor unavailable: %s", exc)
                time.sleep(2.0)
