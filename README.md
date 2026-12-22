# Nova PC v5.0 — Frameless Glass Cockpit, Visual Diagrams, Day Planner, Memory Vault & Dual-Mode Installer

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=for-the-badge)
![Version](https://img.shields.io/badge/Release-v5.0.0-00e5ff?style=for-the-badge)
![Local AI](https://img.shields.io/badge/Offline%20AI-Ollama%20%2B%20GTX%201650%20Ready-00e676?style=for-the-badge)

**Nova PC v5.0** combines an **ITACHI-style frameless 3-column translucent glass cockpit** with **100% offline CPU & GTX 1650 (4 GB VRAM) AI**, **Visual SVG Diagram explanations**, **Day Planner with voice reminders**, **Permanent Long-Term Memory Vault**, **All 7 Cloud AI Providers**, **Blind-Accessible Voice Control**, **Incoming Call Watcher**, **Live Hindi/English Dictation**, and a **Dual-Mode Windows Installer** (Normal PC + Pendrive USB Plug & Auto-Run).

## Key Features
- **Frameless 3-Column Glass Cockpit (`pywebview`):** Centered digital clock pill, targeting-reticle neural orb, live telemetry & activity spectrum, Day Planner, glowing storage bars, and bottom icon dock.
- **Explain With Pictures (`/diagram <topic>`):** Renders crisp offline dark-theme SVG diagrams & flowcharts directly on the floating Visual Board.
- **Day Planner & Permanent Memory Vault:** SQLite-backed daily tasks with proactive voice reminders + permanent memory injected automatically into every session.
- **GTX 1650 (4 GB VRAM) + CPU Optimization:** Auto-enables `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0`, recommending `qwen3.5:2b` for 4 GB VRAM GPUs while keeping Vosk STT & TTS in system RAM.
- **All 7 Cloud AI Providers + Local Ollama:** Gemini, Groq, OpenAI (ChatGPT), Anthropic (Claude), OpenRouter, xAI Grok, and Cloudflare Workers AI.
- **Dual-Mode Installer (`NovaPC-Setup.exe`):** Choose **Normal PC Mode** (shortcuts, offline PDF manual, 24/7 boot auto-start) or **Pendrive USB Plug & Auto-Run Mode** (`NovaUSBWatcher.exe`, `autorun.inf`, `portable.flag`, zero host-PC clutter).

## Build on GitHub Actions
1. Unzip **`NovaPC-v7.zip`** directly inside your GitHub repository root (files are already at the root—no nested folder!).
2. Push to `main` and open the **Actions** tab to download **`NovaPC-v5.0-DualMode-Setup-Installer`** (`NovaPC-Setup.exe`) or **`NovaPC-v5.0-Win10-11-Portable`**.
