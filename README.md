# DeskPulse — Minimalist Hardware & Network HUD Widget

A lightweight, always-on-top, semi-transparent **Voidborn HUD** desktop overlay built with **Python + PyQt6**. Designed to stay visible over games, PyTorch training runs, or local dev servers without keeping Task Manager open.

## Screenshots

| Expanded HUD | Compact Bar |
| :---: | :---: |
| ![DeskPulse Expanded HUD](docs/screenshots/deskpulse-expanded.png) | ![DeskPulse Compact Bar](docs/screenshots/deskpulse-compact.png) |

## Download & Run (No Install Required)

Grab the latest standalone Windows executable from [**Releases**](https://github.com/prioraj/deskpulse/releases/latest):

1. Download **`DeskPulse-v1.0.0-windows.exe`**
2. Double-click to launch — it sits cleanly in the top-right corner and minimizes to the system tray.

## Features

- **Voidborn HUD overlay:** Frameless dark glass card with glowing cyan corner ticks, monospace tabular readouts, drag-anywhere positioning, and saved window state.
- **Native CPU, RAM, GPU, Disk & Network telemetry:**
  - **CPU:** Total utilization, clock speed, and per-core live vertical mini-strip.
  - **GPU:** Native **AMD Radeon** support via Windows' built-in `atiadlxx.dll` (ADL2) + `winreg` + PDH counters (**utilization, edge temp, power draw, VRAM**), plus **NVIDIA** support via `nvidia-smi`.
  - **RAM:** Live percentage and `used / total GB`.
  - **Network:** Live `↓ / ↑ Mbps` with dual-series anti-aliased sparkline chart and active connection count.
  - **Active Local Ports:** Real-time listening port readout (`:8765`, `:5173`, etc.).
  - **Top Processes:** Grouped by executable with active socket counts, CPU %, and memory usage.
- **Controls:** Compact/Expanded toggle (`▬` / `⊞`), Always-on-Top pin (`▲`), Opacity cycling (`○` — 94% / 82% / 68% / 52%), hide to system tray (`–`), and tray context menu.

## Run From Source

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```
