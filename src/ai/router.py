from __future__ import annotations

import base64
import json
import logging
import os
import platform
import shutil
import subprocess
import time
import webbrowser
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

from src.config_manager import ConfigManager
from src.paths import OLLAMA_MODELS_DIR, OLLAMA_RUNTIME_DIR

logger = logging.getLogger("NovaPC.AIRouter")

import re as _re


def _is_corrupted_repetition(text: str) -> bool:
    """Detect token-repetition loops like 'AAAAAAA.AAaaAa' or 'aaaa.q se aaaa'."""
    if not text:
        return False
    # 12+ repeated identical letters (case-insensitive)
    if _re.search(r"([A-Za-z\u0900-\u097F])\1{11,}", text, flags=_re.IGNORECASE):
        return True
    # High density of a single character in a long string (>70% 'a' or similar)
    cleaned = _re.sub(r"[\s.,!?;:\-'\"]+", "", text).lower()
    if len(cleaned) >= 24:
        most_common = max(cleaned.count(ch) for ch in set(cleaned))
        if most_common / len(cleaned) >= 0.70:
            return True
    return False



class AIRouter:
    """
    Local-First Streaming AI Router (v1.0):
    - Supports real-time SSE token streaming ('stream': True) so answers appear word-by-word.
    - Reports live thinking phases ('Analyzing', 'Loading Model', 'Generating Tokens') + ETA.
    - Quick-Answer Mode keeps answers concise and fast on local CPU.
    - 300s read timeout + thinking overhead disabled ('think': False, 'reasoning_effort': 'none').
    """

    def __init__(self, config: ConfigManager) -> None:
        self.config = config
        self._last_local_latency = 8.0

    def _build_messages(
        self,
        history: List[Dict[str, str]],
        user_text: str,
        system_prompt: str,
        image_b64: Optional[str] = None,
        quick_mode: bool = False,
    ) -> List[Dict[str, Any]]:
        msgs: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        hist_limit = 6 if quick_mode else 12
        for m in history[-hist_limit:]:
            role = m.get("role", "user")
            content = str(m.get("content", ""))
            if role == "assistant" and _is_corrupted_repetition(content):
                continue
            if role in ("user", "assistant"):
                msgs.append({"role": role, "content": content})

        if image_b64:
            msgs.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{image_b64}"},
                        },
                    ],
                }
            )
        else:
            msgs.append({"role": "user", "content": user_text})
        return msgs

    def is_model_warm_in_ram(self, model_name: str) -> bool:
        """Check Ollama /api/ps to know if model is already loaded in RAM (for accurate ETA)."""
        try:
            r = requests.get(f"{self.get_ollama_base()}/api/ps", timeout=1.5)
            if r.status_code == 200:
                models = r.json().get("models") or []
                for m in models:
                    if model_name in str(m.get("name", "")):
                        return True
        except Exception:
            pass
        return False

    def _call_openai_compat(
        self,
        url: str,
        api_key: str,
        model: str,
        messages: List[Dict[str, Any]],
        extra_headers: Optional[Dict[str, str]] = None,
        extra_payload: Optional[Dict[str, Any]] = None,
        timeout: int = 60,
        max_tokens: Optional[int] = None,
        stream: bool = False,
        on_first_token: Optional[Callable[[], None]] = None,
        on_token: Optional[Callable[[str, str, int, float], None]] = None,
    ) -> str:
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        if extra_headers:
            headers.update(extra_headers)

        tok_limit = max_tokens or int(self.config.get("ai", "max_tokens", default=1024))
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": float(self.config.get("ai", "temperature", default=0.6)),
            "max_tokens": tok_limit,
            "stream": bool(stream),
        }
        if extra_payload:
            payload.update(extra_payload)

        if not stream:
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            resp.encoding = "utf-8"
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:260]}")
            data = resp.json()
            choices = data.get("choices") or []
            if choices:
                msg = choices[0].get("message") or {}
                content = msg.get("content")
                if isinstance(content, str) and content.strip():
                    return content.strip()
            if isinstance(data.get("result"), dict) and data["result"].get("response"):
                return str(data["result"]["response"]).strip()
            raise RuntimeError(f"Unexpected response format: {str(data)[:220]}")

        # Real-time SSE Streaming
        chunks: List[str] = []
        token_count = 0
        gen_start = 0.0
        with requests.post(url, headers=headers, json=payload, timeout=timeout, stream=True) as resp:
            resp.encoding = "utf-8"
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:260]}")
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "application/json" in ctype:
                # Provider returned non-streaming JSON despite stream=True
                data = resp.json()
                choices = data.get("choices") or []
                if choices:
                    content = (choices[0].get("message") or {}).get("content") or ""
                    if content.strip():
                        if on_first_token:
                            on_first_token()
                        if on_token:
                            on_token(content.strip(), content.strip(), max(1, len(content.split())), 0.0)
                        return content.strip()

            for raw_bytes in resp.iter_lines(decode_unicode=False):
                if not raw_bytes:
                    continue
                line = raw_bytes.decode("utf-8", errors="replace").strip()
                if line.startswith("data:"):
                    line = line[5:].strip()
                if not line or line == "[DONE]":
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                choices = obj.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                piece = delta.get("content")
                if isinstance(piece, str) and piece:
                    if token_count == 0:
                        gen_start = time.time()
                        if on_first_token:
                            on_first_token()
                    token_count += 1
                    chunks.append(piece)
                    elapsed_gen = max(0.05, time.time() - gen_start)
                    tps = token_count / elapsed_gen
                    joined = "".join(chunks)
                    if token_count >= 16 and _is_corrupted_repetition(joined[-80:]):
                        logger.warning("Detected token repetition loop from %s; breaking stream early.", model)
                        break
                    if on_token:
                        on_token(piece, joined, token_count, tps)

        full = "".join(chunks).strip()
        if not full:
            raise RuntimeError("Empty streamed response from AI backend.")
        return full


    def _call_anthropic(
        self,
        url: str,
        api_key: str,
        model: str,
        messages: List[Dict[str, Any]],
        max_tokens: Optional[int] = None,
        stream: bool = False,
        on_first_token: Optional[Callable[[], None]] = None,
        on_token: Optional[Callable[[str, str, int, float], None]] = None,
    ) -> str:
        sys_parts: List[str] = []
        anth_msgs: List[Dict[str, Any]] = []
        for m in messages:
            role = m.get("role", "user")
            content = m.get("content", "")
            if role == "system":
                sys_parts.append(str(content))
            elif role in ("user", "assistant"):
                if isinstance(content, list):
                    text_only = " ".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
                    anth_msgs.append({"role": role, "content": text_only})
                else:
                    anth_msgs.append({"role": role, "content": str(content)})

        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }
        payload: Dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens or int(self.config.get("ai", "max_tokens", default=1024)),
            "messages": anth_msgs or [{"role": "user", "content": "Hello"}],
            "stream": bool(stream),
        }
        if sys_parts:
            payload["system"] = "\n".join(sys_parts)

        if not stream:
            resp = requests.post(url, headers=headers, json=payload, timeout=60)
            resp.encoding = "utf-8"
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:260]}")
            data = resp.json()
            blocks = data.get("content") or []
            text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()
            if text:
                return text
            raise RuntimeError(f"Unexpected Anthropic response: {str(data)[:220]}")

        chunks: List[str] = []
        token_count = 0
        gen_start = 0.0
        with requests.post(url, headers=headers, json=payload, timeout=60, stream=True) as resp:
            resp.encoding = "utf-8"
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:260]}")
            for raw_bytes in resp.iter_lines(decode_unicode=False):
                if not raw_bytes:
                    continue
                raw_line = raw_bytes.decode("utf-8", errors="replace")
                if not raw_line.startswith("data:"):
                    continue
                line = raw_line[5:].strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if obj.get("type") == "content_block_delta":
                    piece = (obj.get("delta") or {}).get("text")
                    if isinstance(piece, str) and piece:
                        if token_count == 0:
                            gen_start = time.time()
                            if on_first_token:
                                on_first_token()
                        token_count += 1
                        chunks.append(piece)
                        tps = token_count / max(0.05, time.time() - gen_start)
                        if on_token:
                            on_token(piece, "".join(chunks), token_count, tps)
        full = "".join(chunks).strip()
        if not full:
            raise RuntimeError("Empty streamed response from Anthropic.")
        return full

    def call_provider(
        self,
        provider_name: str,
        messages: List[Dict[str, Any]],
        max_tokens: Optional[int] = None,
        stream: bool = False,
        on_phase: Optional[Callable[[str, str, int, int], None]] = None,
        on_token: Optional[Callable[[str, str, int, float], None]] = None,
    ) -> Tuple[str, str]:
        t0 = time.time()
        if provider_name == "local":
            local_cfg = self.config.get("ai", "local", default={})
            url = local_cfg.get("base_url", "http://127.0.0.1:11434/v1/chat/completions")
            model = local_cfg.get("model", "qwen3.5:4b")
            read_timeout = int(local_cfg.get("read_timeout_seconds", 300))
            disable_thinking = bool(local_cfg.get("disable_thinking", True))
            extra_payload: Dict[str, Any] = {
                "top_p": 0.9,
                "frequency_penalty": 0.35,
                "presence_penalty": 0.25,
            }
            if disable_thinking and ("11434" in url or local_cfg.get("server_type", "ollama") == "ollama"):
                # Only send think=False to qwen3/deepseek thinking models (prevents quirks on qwen2.5/llama)
                ml = model.lower()
                if "qwen3" in ml or "deepseek-r1" in ml:
                    extra_payload["think"] = False

            warm = self.is_model_warm_in_ram(model)
            est_sec = int(max(4, min(25, self._last_local_latency))) if warm else 28
            if on_phase:
                if warm:
                    on_phase("Phase 2/4: Prompting Local AI", f"{model} is warm in RAM — processing prompt...", 35, est_sec)
                else:
                    on_phase("Phase 2/4: Loading Local Model", f"Loading {model} into RAM (first turn takes ~15-35s)...", 28, est_sec)

            def _first():
                if on_phase:
                    on_phase("Phase 3/4: Generating Answer", f"Streaming live tokens from {model}...", 68, 5)

            reply = self._call_openai_compat(
                url=url,
                api_key="ollama",
                model=model,
                messages=messages,
                extra_payload=extra_payload,
                timeout=read_timeout,
                max_tokens=max_tokens,
                stream=stream,
                on_first_token=_first,
                on_token=on_token,
            )
            self._last_local_latency = max(3.0, min(60.0, time.time() - t0))
            return reply, f"Local ({model})"

        pcfg = self.config.get("ai", "providers", provider_name, default={})
        api_key = (pcfg.get("api_key") or "").strip()
        if not api_key:
            raise RuntimeError(f"{provider_name} API key is not configured.")
        model = (pcfg.get("model") or "").strip()
        url = (pcfg.get("base_url") or "").strip()
        extra_headers: Dict[str, str] = {}

        if provider_name == "cloudflare":
            acct = (pcfg.get("account_id") or "").strip()
            if not acct:
                raise RuntimeError("Cloudflare Account ID is not configured.")
            url = url.replace("{account_id}", acct)
        elif provider_name == "openrouter":
            extra_headers["HTTP-Referer"] = "https://github.com/nova-pc"
            extra_headers["X-Title"] = "Nova PC"

        if on_phase:
            on_phase("Phase 2/4: Cloud AI Request", f"Contacting {provider_name.capitalize()} ({model})...", 42, 4)

        def _first_cloud():
            if on_phase:
                on_phase("Phase 3/4: Streaming Answer", f"Receiving live tokens from {provider_name.capitalize()}...", 74, 2)

        if provider_name == "anthropic":
            reply = self._call_anthropic(
                url=url,
                api_key=api_key,
                model=model,
                messages=messages,
                max_tokens=max_tokens,
                stream=stream,
                on_first_token=_first_cloud,
                on_token=on_token,
            )
        else:
            reply = self._call_openai_compat(
                url=url,
                api_key=api_key,
                model=model,
                messages=messages,
                extra_headers=extra_headers,
                timeout=60,
                max_tokens=max_tokens,
                stream=stream,
                on_first_token=_first_cloud,
                on_token=on_token,
            )
        return reply, f"{provider_name.capitalize()} ({model})"

    def chat(
        self,
        user_text: str,
        history: List[Dict[str, str]],
        system_prompt: str,
        image_bytes: Optional[bytes] = None,
        quick_mode: bool = False,
        on_phase: Optional[Callable[[str, str, int, int], None]] = None,
        on_token: Optional[Callable[[str, str, int, float], None]] = None,
    ) -> Tuple[str, str]:
        image_b64 = base64.b64encode(image_bytes).decode("ascii") if image_bytes else None
        messages = self._build_messages(history, user_text, system_prompt, image_b64=image_b64, quick_mode=quick_mode)

        mode = self.config.get("ai", "backend_mode", default="local_first")
        active_cloud = self.config.get("ai", "active_cloud_provider", default="gemini")
        fallback_order = list(
            self.config.get(
                "ai", "fallback_order", default=["local", "gemini", "groq", "openai", "anthropic", "openrouter", "grok", "cloudflare"]
            )
        )
        stream_enabled = bool(self.config.get("ai", "stream_responses", default=True)) and (on_token is not None)
        tok_limit = (
            int(self.config.get("ai", "quick_max_tokens", default=384))
            if quick_mode
            else int(self.config.get("ai", "max_tokens", default=1024))
        )

        if mode == "local_server":
            candidates = ["local"]
        elif mode == "local_first":
            candidates = ["local", active_cloud] + [p for p in fallback_order if p not in ("local", active_cloud)]
        elif mode == "cloud_api":
            candidates = [active_cloud] + [p for p in fallback_order if p not in (active_cloud, "local")]
        else:
            candidates = [active_cloud] + [p for p in fallback_order if p != active_cloud]

        errors: List[str] = []
        for provider in candidates:
            try:
                return self.call_provider(
                    provider,
                    messages,
                    max_tokens=tok_limit,
                    stream=stream_enabled,
                    on_phase=on_phase,
                    on_token=on_token,
                )
            except Exception as exc:
                errors.append(f"{provider}: {exc}")
                logger.debug("Provider %s skipped: %s", provider, exc)

        err_summary = "\n".join(f"- {e}" for e in errors[:5])
        return (
            "मालिक, अभी कोई भी AI backend (Local Server या Cloud API) कनेक्ट नहीं हो पाया।\n"
            "कृपया Setup Guide में 'One-Click Auto-Setup Local AI' चलाएं या Settings में API Key डालें।\n\n"
            f"Details:\n{err_summary}",
            "Offline",
        )

    def test_provider(self, provider_name: str) -> Tuple[bool, str]:
        try:
            reply, label = self.call_provider(
                provider_name,
                [
                    {"role": "system", "content": "Reply with exactly: OK"},
                    {"role": "user", "content": "Ping"},
                ],
                max_tokens=32,
                stream=False,
            )
            return True, f"Connected to {label}! Reply: {reply[:60]}"
        except Exception as exc:
            return False, f"Connection failed: {exc}"

    def get_ollama_executable(self) -> Optional[str]:
        isolated_exe = OLLAMA_RUNTIME_DIR / ("ollama.exe" if platform.system() == "Windows" else "ollama")
        if isolated_exe.exists():
            return str(isolated_exe)
        return shutil.which("ollama")

    def is_ollama_installed(self) -> bool:
        return self.get_ollama_executable() is not None

    def get_ollama_base(self) -> str:
        return str(self.config.get("ai", "local", "ollama_api_url", default="http://127.0.0.1:11434")).rstrip("/")

    def is_ollama_running(self) -> bool:
        try:
            r = requests.get(f"{self.get_ollama_base()}/api/tags", timeout=2)
            return r.status_code == 200
        except Exception:
            return False

    def list_installed_ollama_models(self) -> List[str]:
        try:
            r = requests.get(f"{self.get_ollama_base()}/api/tags", timeout=3)
            if r.status_code == 200:
                models = r.json().get("models") or []
                return [m.get("name", "") for m in models if m.get("name")]
        except Exception:
            pass
        return []

    def start_ollama_server(self) -> Tuple[bool, str]:
        if self.is_ollama_running():
            return True, "Local Ollama server is already running on 127.0.0.1:11434."
        exe = self.get_ollama_executable()
        if not exe:
            return False, "Ollama runtime not found yet. Click 'One-Click Auto-Setup' or 'Install Ollama'."
        try:
            env = os.environ.copy()
            env["OLLAMA_HOST"] = "127.0.0.1:11434"
            # Default Flash Attention OFF & standard f16 KV cache (fixes AAAA gibberish on GTX 1650 & CPU)
            if self.config.get("ai", "local", "flash_attention", default=False):
                env["OLLAMA_FLASH_ATTENTION"] = "1"
            else:
                env["OLLAMA_FLASH_ATTENTION"] = "0"
            kv_type = str(self.config.get("ai", "local", "kv_cache_type", default="") or "").strip()
            if kv_type:
                env["OLLAMA_KV_CACHE_TYPE"] = kv_type
            if self.config.get("ai", "local", "portable_models_dir", default=True):
                OLLAMA_MODELS_DIR.mkdir(parents=True, exist_ok=True)
                env["OLLAMA_MODELS"] = str(OLLAMA_MODELS_DIR)
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
            subprocess.Popen([exe, "serve"], env=env, creationflags=flags)
            return True, f"Started isolated Ollama server on 127.0.0.1:11434 (Models: {env.get('OLLAMA_MODELS', 'Default')})."
        except Exception as exc:
            return False, f"Failed to start Ollama: {exc}"

    def install_ollama_helper(self) -> Tuple[bool, str]:
        if platform.system() == "Windows" and shutil.which("winget"):
            try:
                subprocess.Popen(
                    ["cmd", "/c", "start", "cmd", "/k", "winget install -e --id Ollama.Ollama --accept-source-agreements --accept-package-agreements"],
                    shell=False,
                )
                return True, "Launched winget installer for Ollama."
            except Exception:
                pass
        webbrowser.open("https://ollama.com/download/windows")
        return True, "Opened https://ollama.com/download/windows in your browser."

    def pull_ollama_model(
        self,
        model_tag: str,
        progress_cb: Callable[[str], None],
    ) -> Tuple[bool, str]:
        tag = model_tag.strip()
        if not tag:
            return False, "Model tag cannot be empty."
        if not self.is_ollama_running():
            ok, msg = self.start_ollama_server()
            if not ok:
                return False, msg
        try:
            url = f"{self.get_ollama_base()}/api/pull"
            with requests.post(url, json={"name": tag, "stream": True}, stream=True, timeout=900) as resp:
                if resp.status_code >= 400:
                    return False, f"Pull failed (HTTP {resp.status_code}): {resp.text[:200]}"
                for raw_line in resp.iter_lines(decode_unicode=True):
                    if not raw_line:
                        continue
                    try:
                        obj = json.loads(raw_line)
                    except Exception:
                        continue
                    status = obj.get("status", "")
                    total = obj.get("total") or 0
                    completed = obj.get("completed") or 0
                    if total > 0:
                        pct = int((completed / total) * 100)
                        mb_done = completed / (1024 ** 2)
                        mb_tot = total / (1024 ** 2)
                        progress_cb(f"{status}: {pct}% ({mb_done:.0f}/{mb_tot:.0f} MB)")
                    elif status:
                        progress_cb(status)
                    if obj.get("error"):
                        return False, str(obj["error"])
            return True, f"Model '{tag}' downloaded and ready!"
        except Exception as exc:
            return False, f"Error pulling '{tag}': {exc}"
