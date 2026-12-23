<div align="center">

# NOVA PC

### A local-first personal AI assistant for Windows 10 & 11 that you talk to, type to, and control your PC with — inside a frameless glass cockpit.

![Release](https://img.shields.io/badge/release-v5.0.0-00e5ff?style=for-the-badge)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=for-the-badge)
![Offline AI](https://img.shields.io/badge/Offline%20AI-Ollama%20%2B%20GTX%201650-00e676?style=for-the-badge)
![License](https://img.shields.io/badge/license-MIT-blue?style=for-the-badge)

## [⬇️ Download the installer (NovaPC-Setup.exe)](../../releases/latest)

</div>

---

Nova PC plans your day, remembers what you tell it, explains topics with visual diagrams, finds and opens files and apps, answers incoming calls, types hands-free in Hindi or English, reads your screen aloud for blind accessibility, and shows everything inside a frameless translucent glass cockpit over your desktop.

## What It Does
- **Frameless 3-Column Glass Cockpit (`pywebview`):** Centered digital clock pill, targeting-reticle neural orb, live CPU/RAM/Temp/Net telemetry, animated activity spectrum, Day Planner, glowing storage drive pillars, and bottom floating icon dock.
- **Explain With Pictures (`/diagram <topic>`):** Renders clean dark-theme offline SVG diagrams and flowcharts directly on the floating Visual Board.
- **Day Planner & Permanent Memory Vault:** SQLite-backed daily tasks with proactive voice reminders + permanent long-term memory recalled automatically across sessions.
- **Offline CPU & GTX 1650 (4 GB VRAM) Optimized:** Auto-enables `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0`, recommends `qwen3.5:2b` for 4 GB GPUs, and keeps offline Vosk STT + RapidOCR + RAM-streamed TTS in system RAM.
- **Quick-Answer Streaming & Thinking Phases:** Streams replies word-by-word with a 4-phase progress bar, elapsed timer, dynamic ETA, live `tok/s`, and a soft Blind-Mode audio pulse.
- **All 7 Cloud AI Providers + Local Ollama:** Gemini, Groq, OpenAI (ChatGPT), Anthropic (Claude), OpenRouter, xAI Grok, and Cloudflare Workers AI.
- **Incoming Call Watcher & Live Dictation:** Detects Phone Link, WhatsApp, Teams, Zoom, and Meet calls (`Ctrl+Alt+Y` Answer / `Ctrl+Alt+N` Decline) and supports continuous Hindi/English voice typing in any app (`Ctrl+Alt+D`).
- **Dual-Mode Windows Installer (`NovaPC-Setup.exe`):** Choose **Normal PC Installation** (Desktop & Start Menu shortcuts, Offline PDF Manual, 24/7 boot auto-start) or **Pendrive / Portable USB Mode** (`NovaUSBWatcher.exe` plug-in auto-launcher, `autorun.inf`, `portable.flag`, zero host-PC clutter).

## Publish a New Release (For Maintainers)
Push a version tag and GitHub Actions will automatically build and publish `NovaPC-Setup.exe`, `NovaPC-v5.0-Portable.zip`, and `NovaPC_Complete_Guide.pdf` under **Releases**:

```bash
git tag v5.0.0
git push origin v5.0.0
```
