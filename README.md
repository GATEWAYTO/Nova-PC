<div align="center">

# NOVA PC

### A local-first personal AI assistant for Windows 10 & 11 — with a see-through 4-Pop-Up glass HUD, Custom Widget Studio, 10 built-in fonts, instant phrase-by-phrase voice, and multi-step PC automation.

![Release](https://img.shields.io/badge/release-v1.0.0-00e5ff?style=for-the-badge)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=for-the-badge)
![Offline AI](https://img.shields.io/badge/Offline%20AI-Ollama%20%2B%20GTX%201650-00e676?style=for-the-badge)
![License](https://img.shields.io/badge/license-MIT-blue?style=for-the-badge)

## [⬇️ Download the installer (NovaPC-Setup.exe)](../../releases/latest)

</div>

---

Nova PC v1.0 floats modular glass pop-ups around the edges of your desktop so your real Windows desktop stays visible and clickable in the middle. It responds instantly with phrase-by-phrase voice, plans your day, remembers permanent facts, explains topics with offline visual diagrams, executes multi-step desktop & YouTube tasks, answers incoming calls, and lets you build custom HUD widgets anytime after installing the `.exe`.

## What's Inside Nova PC v1.0
- **Customizable 4-Pop-Up See-Through Desktop HUD:** Choose between **4-Pop-Up Floating HUD** (Top Clock & Timer, Left System Stats, Right Day Planner & Storage, Bottom NOVA Orb & Live Speech), **Minimal Voice Pop-Up Only** (zero background panels), or **Full 3-Column Glass Cockpit**. Anchor any panel to 9 screen positions or drag-and-remember exact `(X, Y)` coordinates.
- **10 Built-In Fonts + Custom `.ttf`/`.otf` Support:** Switch live in **Settings → Fonts & Appearance** across 10 curated Windows fonts (*Bahnschrift, Segoe UI Variable, Cascadia Mono, Nirmala UI, Agency FB, Century Gothic, Calibri, Trebuchet MS, Candara, Georgia*), adjust Font Scale (`Small` to `XL`), or drop custom `.ttf` fonts into `assets/fonts/`.
- **Built-In Custom Widget Studio (Works After Installing `.exe`):** Add, edit, toggle, dock (Left / Right / Standalone Floating Pop-Up), or delete custom widgets stored in `config/widgets.json` — 9 templates including Focus Countdown Timer, Quick App Launcher, One-Click AI Prompts, Glass Sticky Note, Sensor Mini-Card, World Clock, Daily Quote, Quick PC Controls, and Custom HTML/CSS.
- **Instant Phrase-by-Phrase Voice & Barge-In:** Immediate spoken *"Working on it, Malik"* acknowledgment for PC commands, sentence-by-sentence streaming voice (~1–2s first reply), Voice Barge-In interrupt, and Continuous Conversation Mode.
- **Autonomous Multi-Step Agent Loop:** Chains up to 8 steps in one voice command (e.g., Open YouTube → wait → Subscribe → Like → Comment → Type) with self-correcting button rescans + Smart Downloads Organizer (`/organize downloads`).
- **In-Place AI, Routines, Offline PDF Chat & Live Captions:** `Ctrl+Alt+A` Select-Text Quick Action (Explain/Summarize/Translate/Fix Grammar + Paste Back), Voice Routines (*Study Mode / Gaming Mode / Focus Mode / Chill Mode*), Offline `knowledge/` PDF/DOCX/TXT Q&A (`/askdoc`), and Live Offline Speaker Captions (`PyAudioWPatch` WASAPI loopback + Vosk).
- **GTX 1650 (4 GB VRAM) + CPU Ready:** Auto-enables `OLLAMA_FLASH_ATTENTION=1` & `OLLAMA_KV_CACHE_TYPE=q8_0`, recommends `qwen3.5:2b` for 4 GB GPUs, and supports **All 7 Cloud AI Providers** (Gemini, Groq, OpenAI, Anthropic, OpenRouter, xAI Grok, Cloudflare) alongside Local Ollama.
- **Dual-Mode Windows Installer (`NovaPC-Setup.exe`):** Choose **Normal PC Installation** or **Pendrive / Portable USB Plug & Auto-Run Mode** (`NovaUSBWatcher.exe`, `autorun.inf`, `portable.flag`, zero host-PC clutter).

## Publish Release `v1.0.0` (Termux / Git)
```bash
git add -A
git commit -m "Nova PC v1.0.0 Release"
git push origin main
git tag v1.0.0
git push origin v1.0.0
```
GitHub Actions automatically compiles and publishes **`NovaPC-Setup.exe`**, **`NovaPC-v1.0-Portable.zip`**, and **`NovaPC_Complete_Guide.pdf`** under **Releases**.
