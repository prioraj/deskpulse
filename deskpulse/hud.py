"""Voidborn-styled frameless translucent always-on-top HUD overlay."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QPoint, QRectF, Qt, QTimer
from PyQt6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap, QPolygon
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QMenu,
    QPushButton,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from deskpulse.monitor import SystemMonitor
from deskpulse.widgets import CoreMiniStrip, MetricBar, NetworkSparkline

OPACITY_STEPS = [0.94, 0.82, 0.68, 0.52]


def _config_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "DeskPulse"
    base.mkdir(parents=True, exist_ok=True)
    return base / "settings.json"


def _make_tray_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(8, 8, 8, 240))
    p.setPen(QPen(QColor("#e5e5e5"), 4))
    p.drawRoundedRect(6, 6, 52, 52, 14, 14)

    poly = QPolygon([QPoint(32, 16), QPoint(48, 32), QPoint(32, 48), QPoint(16, 32)])
    p.setBrush(QColor("#00ff66"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPolygon(poly)
    p.end()
    return QIcon(pix)


class DeskPulseHUD(QWidget):
    """Frameless Voidborn hardware & network overlay widget."""

    def __init__(self, monitor: SystemMonitor) -> None:
        super().__init__()
        self.monitor = monitor
        self._drag_offset: QPoint | None = None
        self._settings = self._load_settings()
        self._compact: bool = bool(self._settings.get("compact", False))
        self._on_top: bool = bool(self._settings.get("on_top", True))
        self._opacity_idx: int = int(self._settings.get("opacity_idx", 0)) % len(OPACITY_STEPS)

        self.setObjectName("DeskPulseHUD")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._apply_window_flags(initial=True)
        self.setWindowOpacity(OPACITY_STEPS[self._opacity_idx])

        self._build_ui()
        self._apply_styles()
        self._setup_tray()
        self._restore_position()
        self._apply_mode_visibility()
        self.adjustSize()

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()

    def _load_settings(self) -> dict[str, Any]:
        try:
            path = _config_path()
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
        return {}

    def _save_settings(self) -> None:
        try:
            pos = self.pos()
            data = {
                "x": pos.x(),
                "y": pos.y(),
                "compact": self._compact,
                "on_top": self._on_top,
                "opacity_idx": self._opacity_idx,
            }
            _config_path().write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _apply_window_flags(self, initial: bool = False) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self._on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        was_visible = self.isVisible()
        self.setWindowFlags(flags)
        if not initial and was_visible:
            self.show()

    def _restore_position(self) -> None:
        if "x" in self._settings and "y" in self._settings:
            self.move(int(self._settings["x"]), int(self._settings["y"]))
        else:
            screen = QApplication.primaryScreen()
            if screen:
                geo = screen.availableGeometry()
                self.move(geo.right() - 320, geo.top() + 24)

    def _build_ui(self) -> None:
        self.setFixedWidth(296)
        root = QVBoxLayout(self)
        root.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        # Header / drag strip
        header = QHBoxLayout()
        header.setSpacing(6)

        dot = QLabel("◆")
        dot.setObjectName("BrandDot")
        header.addWidget(dot)

        title = QLabel("DESKPULSE")
        title.setObjectName("BrandTitle")
        header.addWidget(title)

        self.lbl_host = QLabel("")
        self.lbl_host.setObjectName("HostTag")
        header.addWidget(self.lbl_host)
        header.addStretch(1)

        self.btn_mode = self._icon_btn("▬", "Toggle compact / expanded")
        self.btn_mode.clicked.connect(self.toggle_compact)
        header.addWidget(self.btn_mode)

        self.btn_pin = self._icon_btn("▲", "Toggle always on top")
        self.btn_pin.clicked.connect(self.toggle_on_top)
        header.addWidget(self.btn_pin)

        self.btn_opacity = self._icon_btn("○", "Cycle opacity")
        self.btn_opacity.clicked.connect(self.cycle_opacity)
        header.addWidget(self.btn_opacity)

        self.btn_hide = self._icon_btn("–", "Hide to system tray")
        self.btn_hide.clicked.connect(self.hide)
        header.addWidget(self.btn_hide)

        self.btn_close = self._icon_btn("×", "Quit DeskPulse")
        self.btn_close.setObjectName("CloseBtn")
        self.btn_close.clicked.connect(self.quit_app)
        header.addWidget(self.btn_close)

        root.addLayout(header)

        # Compact strip (shown only in compact mode)
        self.compact_panel = QFrame()
        self.compact_panel.setObjectName("Card")
        cg = QGridLayout(self.compact_panel)
        cg.setContentsMargins(9, 7, 9, 7)
        cg.setHorizontalSpacing(10)
        cg.setVerticalSpacing(2)

        self.c_cpu = self._mini_stat("CPU", "#00ff66")
        self.c_gpu = self._mini_stat("GPU", "#e5e5e5")
        self.c_ram = self._mini_stat("RAM", "#d4d4d4")
        self.c_net = self._mini_stat("NET", "#00ff66")
        cg.addWidget(self.c_cpu[0], 0, 0)
        cg.addWidget(self.c_gpu[0], 0, 1)
        cg.addWidget(self.c_ram[0], 1, 0)
        cg.addWidget(self.c_net[0], 1, 1)
        root.addWidget(self.compact_panel)

        # Expanded sections container
        self.full_panel = QWidget()
        fv = QVBoxLayout(self.full_panel)
        fv.setContentsMargins(0, 0, 0, 0)
        fv.setSpacing(8)

        # CPU Card
        cpu_card = QFrame()
        cpu_card.setObjectName("Card")
        cl = QVBoxLayout(cpu_card)
        cl.setContentsMargins(10, 8, 10, 8)
        cl.setSpacing(5)
        cr = QHBoxLayout()
        cr.addWidget(self._section_label("CPU", "#00ff66"))
        self.lbl_cpu_sub = QLabel("-- GHz")
        self.lbl_cpu_sub.setObjectName("Muted")
        cr.addWidget(self.lbl_cpu_sub)
        cr.addStretch(1)
        self.lbl_cpu_val = QLabel("--%")
        self.lbl_cpu_val.setObjectName("BigVal")
        cr.addWidget(self.lbl_cpu_val)
        cl.addLayout(cr)
        self.bar_cpu = MetricBar("#00ff66", height=5)
        cl.addWidget(self.bar_cpu)
        self.core_strip = CoreMiniStrip()
        cl.addWidget(self.core_strip)
        fv.addWidget(cpu_card)

        # GPU Card
        gpu_card = QFrame()
        gpu_card.setObjectName("Card")
        gl = QVBoxLayout(gpu_card)
        gl.setContentsMargins(10, 8, 10, 8)
        gl.setSpacing(4)
        gr = QHBoxLayout()
        gr.addWidget(self._section_label("GPU", "#e5e5e5"))
        self.lbl_gpu_meta = QLabel("Scanning...")
        self.lbl_gpu_meta.setObjectName("Muted")
        gr.addWidget(self.lbl_gpu_meta)
        gr.addStretch(1)
        self.lbl_gpu_val = QLabel("N/A")
        self.lbl_gpu_val.setObjectName("BigVal")
        gr.addWidget(self.lbl_gpu_val)
        gl.addLayout(gr)
        self.bar_gpu = MetricBar("#e5e5e5", height=5)
        gl.addWidget(self.bar_gpu)
        self.lbl_gpu_name = QLabel("No GPU sensor")
        self.lbl_gpu_name.setObjectName("TinyMuted")
        gl.addWidget(self.lbl_gpu_name)
        fv.addWidget(gpu_card)

        # RAM Card
        ram_card = QFrame()
        ram_card.setObjectName("Card")
        rl = QVBoxLayout(ram_card)
        rl.setContentsMargins(10, 8, 10, 8)
        rl.setSpacing(5)
        rr = QHBoxLayout()
        rr.addWidget(self._section_label("RAM", "#d4d4d4"))
        self.lbl_ram_sub = QLabel("-- / -- GB")
        self.lbl_ram_sub.setObjectName("Muted")
        rr.addWidget(self.lbl_ram_sub)
        rr.addStretch(1)
        self.lbl_ram_val = QLabel("--%")
        self.lbl_ram_val.setObjectName("BigVal")
        rr.addWidget(self.lbl_ram_val)
        rl.addLayout(rr)
        self.bar_ram = MetricBar("#d4d4d4", height=5)
        rl.addWidget(self.bar_ram)
        fv.addWidget(ram_card)

        # Network Card + Sparkline
        net_card = QFrame()
        net_card.setObjectName("Card")
        net_card.setMinimumHeight(100)
        nl = QVBoxLayout(net_card)
        nl.setContentsMargins(10, 8, 10, 8)
        nl.setSpacing(6)
        nr = QHBoxLayout()
        nr.addWidget(self._section_label("NETWORK", "#00ff66"))
        self.lbl_conns = QLabel("0 links")
        self.lbl_conns.setObjectName("Muted")
        nr.addWidget(self.lbl_conns)
        nr.addStretch(1)
        self.lbl_net_val = QLabel("↓0.0  ↑0.0")
        self.lbl_net_val.setObjectName("NetVal")
        nr.addWidget(self.lbl_net_val)
        nl.addLayout(nr)
        self.sparkline = NetworkSparkline()
        nl.addWidget(self.sparkline)
        self.lbl_disk_io = QLabel("DISK I/O  R 0.0 · W 0.0 MB/s")
        self.lbl_disk_io.setObjectName("TinyMuted")
        self.lbl_disk_io.setFixedHeight(14)
        nl.addWidget(self.lbl_disk_io)
        fv.addWidget(net_card)

        # Active Ports Card
        ports_card = QFrame()
        ports_card.setObjectName("Card")
        pl = QVBoxLayout(ports_card)
        pl.setContentsMargins(10, 7, 10, 7)
        pl.setSpacing(4)
        pl.addWidget(self._section_label("ACTIVE LOCAL PORTS", "#e5e5e5"))
        self.lbl_ports = QLabel("Scanning...")
        self.lbl_ports.setObjectName("PortsText")
        self.lbl_ports.setWordWrap(True)
        pl.addWidget(self.lbl_ports)
        fv.addWidget(ports_card)

        # Top Processes Card
        proc_card = QFrame()
        proc_card.setObjectName("Card")
        prl = QVBoxLayout(proc_card)
        prl.setContentsMargins(10, 7, 10, 7)
        prl.setSpacing(3)
        prl.addWidget(self._section_label("TOP PROCESSES", "#a3a3a3"))
        self.proc_rows: list[tuple[QLabel, QLabel]] = []
        for _ in range(4):
            row = QHBoxLayout()
            row.setSpacing(6)
            lbl_n = QLabel("—")
            lbl_n.setObjectName("ProcName")
            lbl_m = QLabel("")
            lbl_m.setObjectName("ProcMetric")
            lbl_m.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(lbl_n, 1)
            row.addWidget(lbl_m)
            prl.addLayout(row)
            self.proc_rows.append((lbl_n, lbl_m))
        fv.addWidget(proc_card)

        root.addWidget(self.full_panel)

    def _icon_btn(self, text: str, tip: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("IconBtn")
        btn.setToolTip(tip)
        btn.setFixedSize(20, 20)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        return btn

    def _section_label(self, text: str, color: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            f"color: {color}; font-size: 9px; font-weight: 700; letter-spacing: 1px;"
            " font-family: 'Consolas', 'Cascadia Mono', monospace;"
        )
        return lbl

    def _mini_stat(self, label: str, color: str) -> tuple[QWidget, QLabel]:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        k = QLabel(label)
        k.setStyleSheet(
            f"color: {color}; font-size: 9px; font-weight: 700; font-family: 'Consolas', monospace;"
        )
        v = QLabel("--")
        v.setStyleSheet(
            "color: #f5f5f5; font-size: 11px; font-weight: 700; font-family: 'Consolas', monospace;"
        )
        lay.addWidget(k)
        lay.addStretch(1)
        lay.addWidget(v)
        return w, v

    def _apply_styles(self) -> None:
        self.setStyleSheet("""
            #BrandDot {
                color: #00ff66;
                font-size: 12px;
            }
            #BrandTitle {
                color: #f5f5f5;
                font-size: 11px;
                font-weight: 700;
                letter-spacing: 2px;
                font-family: 'Consolas', 'Cascadia Mono', monospace;
            }
            #HostTag {
                color: #8f8f8f;
                font-size: 9px;
                font-family: 'Consolas', 'Cascadia Mono', monospace;
            }
            #IconBtn {
                background: rgba(24, 24, 24, 190);
                color: #a3a3a3;
                border: 1px solid rgba(115, 115, 115, 75);
                border-radius: 4px;
                font-size: 11px;
                font-weight: 700;
                padding: 0px;
            }
            #IconBtn:hover {
                color: #00ff66;
                border-color: #00ff66;
                background: rgba(0, 255, 102, 24);
            }
            #CloseBtn {
                background: rgba(24, 24, 24, 190);
                color: #a3a3a3;
                border: 1px solid rgba(115, 115, 115, 75);
                border-radius: 4px;
                font-size: 12px;
                font-weight: 700;
                padding: 0px;
            }
            #CloseBtn:hover {
                color: #ff2a6d;
                border-color: #ff2a6d;
                background: rgba(255, 42, 109, 32);
            }
            #Card {
                background: rgba(16, 16, 16, 200);
                border: 1px solid rgba(255, 255, 255, 28);
                border-radius: 8px;
            }
            #BigVal {
                color: #f5f5f5;
                font-size: 14px;
                font-weight: 700;
                font-family: 'Consolas', 'Cascadia Mono', monospace;
            }
            #NetVal {
                color: #e5e5e5;
                font-size: 10px;
                font-weight: 700;
                font-family: 'Consolas', 'Cascadia Mono', monospace;
            }
            #Muted {
                color: #a3a3a3;
                font-size: 10px;
                font-family: 'Consolas', 'Cascadia Mono', monospace;
            }
            #TinyMuted {
                color: #8f8f8f;
                font-size: 9px;
                font-family: 'Consolas', 'Cascadia Mono', monospace;
            }
            #PortsText {
                color: #d4d4d4;
                font-size: 10px;
                font-family: 'Consolas', 'Cascadia Mono', monospace;
            }
            #ProcName {
                color: #e5e5e5;
                font-size: 10px;
                font-family: 'Consolas', 'Cascadia Mono', monospace;
            }
            #ProcMetric {
                color: #00ff66;
                font-size: 10px;
                font-family: 'Consolas', 'Cascadia Mono', monospace;
            }
        """)

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(_make_tray_icon(), self)
        self.tray.setToolTip("DeskPulse — Hardware HUD")
        menu = QMenu()

        act_show = QAction("Show / Hide", self)
        act_show.triggered.connect(self._toggle_visible)
        menu.addAction(act_show)

        act_compact = QAction("Toggle Compact Mode", self)
        act_compact.triggered.connect(self.toggle_compact)
        menu.addAction(act_compact)

        act_top = QAction("Toggle Always on Top", self)
        act_top.triggered.connect(self.toggle_on_top)
        menu.addAction(act_top)

        act_op = QAction("Cycle Opacity", self)
        act_op.triggered.connect(self.cycle_opacity)
        menu.addAction(act_op)

        menu.addSeparator()
        act_quit = QAction("Quit", self)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._toggle_visible()

    def _toggle_visible(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()

    def _apply_mode_visibility(self) -> None:
        self.compact_panel.setVisible(self._compact)
        self.full_panel.setVisible(not self._compact)
        self.btn_mode.setText("⊞" if self._compact else "▬")
        self.btn_pin.setStyleSheet(
            "color: #00ff66; border-color: #00ff66; background: rgba(0, 255, 102, 24);"
            if self._on_top
            else ""
        )
        self.layout().activate()
        self.adjustSize()

    def toggle_compact(self) -> None:
        self._compact = not self._compact
        self._apply_mode_visibility()
        self.adjustSize()
        self._save_settings()

    def toggle_on_top(self) -> None:
        self._on_top = not self._on_top
        self._apply_window_flags()
        self._apply_mode_visibility()
        self.adjustSize()
        self._save_settings()

    def cycle_opacity(self) -> None:
        self._opacity_idx = (self._opacity_idx + 1) % len(OPACITY_STEPS)
        self.setWindowOpacity(OPACITY_STEPS[self._opacity_idx])
        self._save_settings()

    def set_compact_mode(self, compact: bool) -> None:
        self._compact = compact
        self._apply_mode_visibility()
        self.adjustSize()

    def refresh(self) -> None:
        data = self.monitor.sample()
        self.lbl_host.setText(data["hostname"])

        cpu = data["cpu_total"]
        self.lbl_cpu_val.setText(f"{cpu:.0f}%")
        self.lbl_cpu_sub.setText(f"{data['cpu_ghz']:.2f} GHz" if data["cpu_ghz"] else "")
        self.bar_cpu.set_value(cpu, "#00ff66")
        self.core_strip.set_cores(data["cpu_per_core"])

        gpu = data["gpu"]
        if gpu.get("available"):
            gu = gpu.get("util_percent", 0.0)
            temp_s = f"{gpu['temp_c']:.0f}°C" if gpu.get("temp_c") is not None else ""
            pwr_s = f"{gpu['power_w']:.0f}W" if gpu.get("power_w") is not None else ""
            vram_s = f"VRAM {gpu['mem_used_gb']:.1f}/{gpu['mem_total_gb']:.1f}G" if gpu.get("mem_total_gb") else ""
            self.lbl_gpu_val.setText(f"{gu:.0f}%")
            self.lbl_gpu_meta.setText(" · ".join(x for x in (temp_s, pwr_s) if x))
            self.lbl_gpu_name.setText(" · ".join(x for x in (gpu.get("name", "GPU"), vram_s) if x))
            self.bar_gpu.set_value(gu, "#e5e5e5")
            self.c_gpu[1].setText(f"{gu:.0f}% {temp_s}".strip())
        else:
            self.lbl_gpu_val.setText("N/A")
            self.lbl_gpu_meta.setText("")
            self.lbl_gpu_name.setText("No GPU sensor detected")
            self.bar_gpu.set_value(0.0, "#e5e5e5")
            self.c_gpu[1].setText("N/A")

        ram = data["ram_pct"]
        self.lbl_ram_val.setText(f"{ram:.0f}%")
        self.lbl_ram_sub.setText(f"{data['ram_used_gb']:.1f} / {data['ram_total_gb']:.0f} GB")
        self.bar_ram.set_value(ram, "#d4d4d4")

        down = data["down_mbps"]
        up = data["up_mbps"]
        self.lbl_net_val.setText(f"↓{down:.1f}  ↑{up:.1f} Mb")
        self.lbl_conns.setText(f"{data['active_conns']} links")
        self.sparkline.set_series(data["down_history"], data["up_history"])
        self.lbl_disk_io.setText(
            f"DISK I/O   R {data['disk_read_mbps']:.1f} · W {data['disk_write_mbps']:.1f} MB/s"
        )

        # Compact labels
        self.c_cpu[1].setText(f"{cpu:.0f}%")
        self.c_ram[1].setText(f"{ram:.0f}%")
        self.c_net[1].setText(f"↓{down:.1f}M")

        # Active listening ports
        ports = data["ports"]
        self.lbl_ports.setText("  ".join(f":{p}" for p in ports) if ports else "None detected")

        # Top processes
        procs = data["procs"]
        for i, (lbl_n, lbl_m) in enumerate(self.proc_rows):
            if i < len(procs):
                p = procs[i]
                name = p["name"]
                if len(name) > 19:
                    name = name[:18] + "…"
                badge = f"{p['conns']}ℓ " if p["conns"] > 0 else ""
                lbl_n.setText(name)
                lbl_m.setText(f"{badge}{p['cpu']:.1f}% · {p['mem_mb']:.0f}M")
            else:
                lbl_n.setText("—")
                lbl_m.setText("")

    # Custom translucent Voidborn background with subtle corner accent brackets
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        p.setBrush(QColor(8, 8, 8, 232))
        p.setPen(QPen(QColor(115, 115, 115, 110), 1.2))
        p.drawRoundedRect(r, 11.0, 11.0)

        # Stealth monochrome corner ticks with surgical green touch
        p.setPen(QPen(QColor("#00ff66"), 2.0))
        ln = 12.0
        # Top-left
        p.drawLine(QPoint(2, 10), QPoint(2, 2))
        p.drawLine(QPoint(2, 2), QPoint(int(ln), 2))
        # Top-right
        rx = self.width() - 3
        p.drawLine(QPoint(rx - int(ln) + 2, 2), QPoint(rx, 2))
        p.drawLine(QPoint(rx, 2), QPoint(rx, 10))
        # Bottom-left
        by = self.height() - 3
        p.drawLine(QPoint(2, by - 8), QPoint(2, by))
        p.drawLine(QPoint(2, by), QPoint(int(ln), by))
        # Bottom-right
        p.drawLine(QPoint(rx - int(ln) + 2, by), QPoint(rx, by))
        p.drawLine(QPoint(rx, by), QPoint(rx, by - 8))

    # Drag anywhere to reposition
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_offset is not None:
            self._drag_offset = None
            self._save_settings()
            event.accept()

    def quit_app(self) -> None:
        self._timer.stop()
        self._save_settings()
        self.tray.hide()
        self.monitor.close()
        QApplication.quit()
