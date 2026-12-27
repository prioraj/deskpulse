"""DeskPulse application entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from deskpulse.hud import DeskPulseHUD
from deskpulse.monitor import SystemMonitor


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DeskPulse — Voidborn HUD hardware overlay")
    parser.add_argument(
        "--screenshot-dir",
        type=str,
        default=None,
        help="Capture expanded & compact PNG screenshots and exit",
    )
    args = parser.parse_args(argv)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    monitor = SystemMonitor()
    hud = DeskPulseHUD(monitor)
    hud.show()

    if args.screenshot_dir:
        out_dir = Path(args.screenshot_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        hud.set_compact_mode(False)
        ticks = {"n": 0}

        def step() -> None:
            ticks["n"] += 1
            hud.refresh()
            if ticks["n"] == 5:
                hud.grab().save(str(out_dir / "deskpulse-expanded.png"), "PNG")
                hud.set_compact_mode(True)
            elif ticks["n"] == 7:
                hud.grab().save(str(out_dir / "deskpulse-compact.png"), "PNG")
                hud._save_settings = lambda: None  # Don't persist screenshot mode
                hud.quit_app()

        shot_timer = QTimer(hud)
        shot_timer.setInterval(750)
        shot_timer.timeout.connect(step)
        shot_timer.start()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
