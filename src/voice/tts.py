from __future__ import annotations

import asyncio
import io
import logging
import queue
import re
import threading
from typing import Dict, List, Optional

from src.config_manager import ConfigManager

logger = logging.getLogger("NovaPC.TTS")

# Native Devanagari Hindi greeting for natural pronunciation
HINDI_OWNER_GREETING = "नमस्ते मालिक"

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_MARKDOWN_CLEAN_RE = re.compile(r"(<tool>.*?</tool>|```.*?```|`+|[*_#~>]+)", re.DOTALL)
_HINGLISH_HINTS = {
    "malik", "namaste", "kaise", "kya", "hai", "hain", "karo", "kholo", "batao",
    "theek", "acha", "accha", "haan", "nahi", "mera", "meri", "tum", "aap",
    "samajh", "chalu", "band", "khul", "ho", "gaya", "diya", "shukriya",
}


class VoiceSpeaker:
    """
    Zero-disk-clutter TTS engine.
    Streams neural Hindi/Hinglish/Indian-English audio straight into RAM (io.BytesIO)
    using edge-tts + pygame.mixer — NEVER saves .mp3 files to the PC.
    Falls back seamlessly to offline Windows SAPI5 (pyttsx3) when offline.
    """

    def __init__(self, config: ConfigManager) -> None:
        self.config = config
        self._queue: "queue.Queue[Optional[Dict[str, object]]]" = queue.Queue()
        self._stop_event = threading.Event()
        self._interrupt_event = threading.Event()
        self._mixer_ready = False
        self._init_mixer()
        self._worker = threading.Thread(target=self._loop, name="TTSWorker", daemon=True)
        self._worker.start()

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

    def speak(self, text: str, force_hindi: bool = False, priority: bool = False) -> None:
        if not self.config.get("voice", "tts_enabled", default=True) and not priority:
            return
        cleaned = self.clean_text_for_speech(text)
        if not cleaned:
            return
        if priority:
            self.stop_speaking()
        self._queue.put({"text": cleaned, "force_hindi": force_hindi})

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

    def shutdown(self) -> None:
        self.stop_speaking()
        self._stop_event.set()
        self._queue.put(None)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            item = self._queue.get()
            if item is None:
                break
            self._interrupt_event.clear()
            text = str(item["text"])
            force_hindi = bool(item["force_hindi"])
            voice = self.select_voice(text, force_hindi=force_hindi)
            rate = str(self.config.get("voice", "rate", default="+0%"))
            pitch = str(self.config.get("voice", "pitch", default="+0Hz"))
            volume = float(self.config.get("voice", "volume", default=1.0))

            chunks = self._split_sentences(text)
            for chunk in chunks:
                if self._interrupt_event.is_set() or self._stop_event.is_set():
                    break
                ok = self._speak_edge_in_memory(chunk, voice, rate, pitch, volume)
                if not ok:
                    self._speak_offline_sapi5(chunk, force_hindi or ("hi-IN" in voice), volume)

    @staticmethod
    def _split_sentences(text: str, max_len: int = 260) -> List[str]:
        parts = re.split(r"(?<=[.!?।])\s+", text)
        out: List[str] = []
        buf = ""
        for p in parts:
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
