# Nova PC v4.2 — Dual-Mode Installer (Normal PC + Pendrive USB Plug & Auto-Run)

**Nova PC v4.2** lets you choose between **two installation modes** directly inside **`NovaPC-Setup.exe`**:

## Mode 1: Normal PC Installation
- Installs cleanly into `%LocalAppData%\Programs\Nova PC` (no admin UAC prompt needed).
- Creates **Desktop & Start Menu shortcuts** for **Nova PC** and the **Offline PDF Manual (`docs\NovaPC_Complete_Guide.pdf`)**, plus an Uninstaller and optional 24/7 Windows Boot Auto-Start.

## Mode 2: Pendrive / Portable USB Mode (Plug & Auto-Run)
- Auto-detects your plugged-in USB pendrive (e.g., `E:\NovaPC\`) and writes `portable.flag` so Nova PC leaves **zero startup/registry clutter** on borrowed PCs.
- Creates at the root of your pendrive:
  - `autorun.inf` (sets your pendrive's icon to Nova PC's cyan star & label to `Nova PC Portable`)
  - `Launch_NovaPC.bat` (1-click launch on any brand-new PC)
  - `Enable_USB_AutoRun_On_This_PC.bat` & `Disable_USB_AutoRun_On_This_PC.bat` (1-click toggle for the lightweight **`NovaUSBWatcher.exe`** background watcher so plugging in your pendrive **automatically launches `NovaPC.exe`** on Windows 10 & 11!)
- Also includes a checkbox inside the installer to enable automatic plug-in launch on the current PC immediately.

## Build on GitHub Actions
1. Extract `NovaPC-v6.zip` and push the **contents inside `NovaPC/`** to GitHub on branch `main`.
2. Open the **Actions** tab and run **Build Nova PC v4.2 Installer & Portable (Windows 10 & 11)**.
3. Download **`NovaPC-v4.2-DualMode-Setup-Installer`** (`NovaPC-Setup.exe`) or **`NovaPC-v4.2-Win10-11-Portable`**.
