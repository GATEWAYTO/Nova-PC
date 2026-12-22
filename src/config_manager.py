from __future__ import annotations

import copy
import json
import sqlite3
import threading
from datetime import datetime
from typing import Any, Dict, List

from src.paths import CHAT_DB_FILE, SETTINGS_FILE, ensure_portable_dirs

LOCAL_MODEL_CATALOG: List[Dict[str, str]] = [
    {"tag": "qwen3.5:0.8b", "name": "Qwen 3.5 (0.8B) - Ultra Light", "params": "0.8B", "size": "1.2-1.3 GB", "ram": "4-8 GB RAM", "best_for": "Fastest response on low-RAM laptops (text + vision)"},
    {"tag": "gemma3:1b", "name": "Gemma 3 (1B) - Compact Google", "params": "1B", "size": "~0.8-1.0 GB", "ram": "4-8 GB RAM", "best_for": "Lightweight daily chat & quick commands"},
    {"tag": "llama3.2:1b", "name": "Llama 3.2 (1B) - Meta Edge", "params": "1B", "size": "~1.3 GB", "ram": "8 GB RAM", "best_for": "Fast local assistant & rewriting tasks"},
    {"tag": "qwen2.5:1.5b", "name": "Qwen 2.5 (1.5B) - Multilingual", "params": "1.5B", "size": "~1.0 GB", "ram": "8 GB RAM", "best_for": "Good Hindi/Hinglish understanding on low RAM"},
    {"tag": "qwen3.5:2b", "name": "Qwen 3.5 (2B) - Best for 4GB GPU (GTX 1650)", "params": "2B", "size": "1.9-2.7 GB", "ram": "4GB VRAM / 8GB RAM", "best_for": "Fits 100% in GTX 1650 4GB VRAM (~25-32 tok/s)"},
    {"tag": "qwen3:4b", "name": "Qwen 3 (4B) - Fast 4GB GPU Fit", "params": "4B", "size": "~2.5 GB", "ram": "4GB VRAM / 8GB RAM", "best_for": "Fast Q&A + Hindi/Hinglish inside 4GB VRAM"},
    {"tag": "llama3.2:3b", "name": "Llama 3.2 (3B) - Balanced", "params": "3B", "size": "~2.0 GB", "ram": "8 GB RAM", "best_for": "Balanced daily chat, summarization & tools"},
    {"tag": "qwen2.5:3b", "name": "Qwen 2.5 (3B) - Multilingual Pro", "params": "3B", "size": "~1.9 GB", "ram": "8 GB RAM", "best_for": "Strong Hindi, Hinglish & PC tool calling"},
    {"tag": "gemma3:4b", "name": "Gemma 3 (4B) - Vision + Chat", "params": "4B", "size": "~3.3 GB", "ram": "8-12 GB RAM", "best_for": "Screen narration (vision) + general chat"},
    {"tag": "qwen3.5:4b", "name": "Qwen 3.5 (4B) - Best 4B All-Rounder", "params": "4B", "size": "3.3-4.0 GB", "ram": "8-16 GB RAM", "best_for": "Best 4B reasoning, vision, Hindi & PC agent"},
    {"tag": "deepseek-r1:8b", "name": "DeepSeek R1 (8B) - Heavy Reasoning", "params": "8B", "size": "~4.9 GB", "ram": "16 GB+ RAM", "best_for": "Deep reasoning on 16GB+ RAM / GPU systems"},
]

VOICE_PRESETS: Dict[str, Dict[str, str]] = {
    "Hindi Male (Madhur - Natural)": {"id": "hi-IN-MadhurNeural", "lang": "hi"},
    "Hindi Female (Swara - Natural)": {"id": "hi-IN-SwaraNeural", "lang": "hi"},
    "Indian English Male (Prabhat)": {"id": "en-IN-PrabhatNeural", "lang": "en"},
    "Indian English Female (Neerja)": {"id": "en-IN-NeerjaNeural", "lang": "en"},
}

DEFAULT_SETTINGS: Dict[str, Any] = {
    "app": {
        "name": "Nova PC",
        "owner_title_hindi": "नमस्ते मालिक",
        "first_run_completed": False,
        "theme": "amoled_cyan",
        "always_on_top": True,
        "glass_opacity": 0.94,
        "start_minimized": False,
    },
    "ai": {
        # Local server is PRIORITY by default ("local_first": Local -> Cloud fallback)
        "backend_mode": "local_first",  # "local_first", "local_server", "cloud_api", "auto_fallback"
        "active_cloud_provider": "gemini",
        "fallback_order": ["local", "gemini", "groq", "openai", "anthropic", "openrouter", "grok", "cloudflare"],
        "temperature": 0.6,
        "max_tokens": 1024,
        "quick_answer_mode": True,
        "quick_max_tokens": 384,
        "stream_responses": True,
        "system_prompt": (
            "You are Nova PC, a loyal, intelligent 24/7 local-first personal AI desktop assistant running on the owner's Windows PC. "
            "Address the owner respectfully as 'Malik' (मालिक) when speaking Hindi/Hinglish or naturally in English. "
            "Keep spoken replies concise, clear, and natural. You have live access to PC sensors, Wi-Fi speed, disk health, "
            "and PC automation tools. When executing a PC action, emit a single <tool>{...}</tool> JSON block."
        ),
        "providers": {
            "gemini": {"api_key": "", "model": "gemini-3.5-flash", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"},
            "groq": {"api_key": "", "model": "llama-3.3-70b-versatile", "base_url": "https://api.groq.com/openai/v1/chat/completions"},
            "openai": {"api_key": "", "model": "gpt-4o-mini", "base_url": "https://api.openai.com/v1/chat/completions"},
            "anthropic": {"api_key": "", "model": "claude-3-5-haiku-latest", "base_url": "https://api.anthropic.com/v1/messages"},
            "openrouter": {"api_key": "", "model": "openrouter/free", "base_url": "https://openrouter.ai/api/v1/chat/completions"},
            "grok": {"api_key": "", "model": "grok-4.7", "base_url": "https://api.x.ai/v1/chat/completions"},
            "cloudflare": {"api_key": "", "account_id": "", "model": "@cf/meta/llama-3.1-8b-instruct", "base_url": "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/chat/completions"},
        },
        "local": {
            "server_type": "ollama",
            "base_url": "http://127.0.0.1:11434/v1/chat/completions",
            "ollama_api_url": "http://127.0.0.1:11434",
            "model": "qwen3.5:4b",
            "read_timeout_seconds": 300,
            "disable_thinking": True,
            "portable_models_dir": True,
            "isolated_native_install": True,
            "flash_attention": True,
            "kv_cache_type": "q8_0",
        },
    },
    "voice": {
        "tts_enabled": True,
        "voice_mode": "multi_voice",
        "hindi_voice": "hi-IN-MadhurNeural",
        "english_voice": "en-IN-PrabhatNeural",
        "rate": "+0%",
        "pitch": "+0Hz",
        "volume": 1.0,
        "mic_device_index": None,
        "speaker_device_name": "Default",
        "wake_word_enabled": False,
        "wake_words": ["nova", "namaste nova", "hey nova", "सुनो नोवा"],
        "stt_engine": "auto",
        "stt_language": "hi-IN",
        "ptt_hotkey": "ctrl+alt+v",
        "greet_on_startup": True,
        "greet_on_lid_open": True,
        "speak_system_brief_on_wake": False,
    },
    "accessibility": {
        "blind_mode_enabled": True,
        "audio_earcons": True,
        "announce_window_switches": False,
        "auto_read_tool_outputs": True,
        "incoming_call_watcher": True,
        "thinking_audio_pulse": True,
    },
    "system": {
        "auto_optimize_on_startup": True,
        "flush_dns_on_optimize": False,
        "sensor_poll_seconds": 3,
        "run_24_7_watchdog": True,
        "auto_start_with_windows": True,
        "prevent_sleep_on_ac": False,
        "global_hotkeys_enabled": True,
        "require_approval_for_guarded_tools": True,
        "permissions": {
            "terminal": True,
            "files_office": True,
            "web_videos": True,
            "downloads": True,
            "screen_narration": True,
            "gui_navigation": True,
        },
    },
}


def _deep_merge(defaults: Dict[str, Any], user: Dict[str, Any]) -> Dict[str, Any]:
    merged = copy.deepcopy(defaults)
    for k, v in user.items():
        if k in merged and isinstance(merged[k], dict) and isinstance(v, dict):
            merged[k] = _deep_merge(merged[k], v)
        else:
            merged[k] = copy.deepcopy(v)
    return merged


class ConfigManager:
    """Thread-safe manager for NovaPC/config/settings.json and chat_history.db."""

    def __init__(self) -> None:
        ensure_portable_dirs()
        self._lock = threading.RLock()
        self._data: Dict[str, Any] = self._load()
        self._init_db()

    def _load(self) -> Dict[str, Any]:
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
                return _deep_merge(DEFAULT_SETTINGS, raw)
            except Exception:
                pass
        data = copy.deepcopy(DEFAULT_SETTINGS)
        self._write(data)
        return data

    def _write(self, data: Dict[str, Any]) -> None:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(SETTINGS_FILE)

    @property
    def data(self) -> Dict[str, Any]:
        with self._lock:
            return self._data

    def get(self, *keys: str, default: Any = None) -> Any:
        with self._lock:
            cur: Any = self._data
            for k in keys:
                if isinstance(cur, dict) and k in cur:
                    cur = cur[k]
                else:
                    return default
            return cur

    def set(self, *keys_and_value: Any) -> None:
        if len(keys_and_value) < 2:
            raise ValueError("Provide at least one key and a value")
        *keys, value = keys_and_value
        with self._lock:
            cur = self._data
            for k in keys[:-1]:
                cur = cur.setdefault(k, {})
            cur[keys[-1]] = value
            self._write(self._data)

    def save(self) -> None:
        with self._lock:
            self._write(self._data)

    def _init_db(self) -> None:
        with self._lock:
            conn = sqlite3.connect(str(CHAT_DB_FILE))
            try:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        role TEXT NOT NULL,
                        content TEXT NOT NULL,
                        provider TEXT DEFAULT '',
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.commit()
            finally:
                conn.close()

    def add_message(self, role: str, content: str, provider: str = "") -> None:
        with self._lock:
            conn = sqlite3.connect(str(CHAT_DB_FILE))
            try:
                conn.execute(
                    "INSERT INTO messages (role, content, provider, created_at) VALUES (?, ?, ?, ?)",
                    (role, content, provider, datetime.now().isoformat(timespec="seconds")),
                )
                conn.commit()
            finally:
                conn.close()

    def get_recent_messages(self, limit: int = 30) -> List[Dict[str, str]]:
        with self._lock:
            conn = sqlite3.connect(str(CHAT_DB_FILE))
            try:
                cur = conn.execute(
                    "SELECT role, content, provider, created_at FROM messages ORDER BY id DESC LIMIT ?",
                    (limit,),
                )
                rows = cur.fetchall()
            finally:
                conn.close()
        rows.reverse()
        return [
            {"role": r[0], "content": r[1], "provider": r[2], "created_at": r[3]}
            for r in rows
        ]

    def clear_history(self) -> None:
        with self._lock:
            conn = sqlite3.connect(str(CHAT_DB_FILE))
            try:
                conn.execute("DELETE FROM messages")
                conn.commit()
            finally:
                conn.close()
