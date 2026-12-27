"""Custom anti-aliased PyQt6 Voidborn HUD painting widgets."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget


def heat_color(pct: float, default_hex: str = "#00ff66") -> QColor:
    if pct >= 85:
        return QColor("#ff2a6d")
    if pct >= 65:
        return QColor("#f59e0b")
    return QColor(default_hex)


class MetricBar(QWidget):
    """Thin glowing horizontal progress bar."""

    def __init__(self, accent: str = "#00ff66", height: int = 5, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._value = 0.0
        self._accent = accent
        self._dynamic_heat = True
        self.setFixedHeight(height)

    def set_value(self, pct: float, accent: str | None = None, dynamic_heat: bool = True) -> None:
        self._value = max(0.0, min(100.0, pct))
        if accent:
            self._accent = accent
        self._dynamic_heat = dynamic_heat
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 22))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)

        if self._value > 0.4:
            fill_w = max(r.height(), r.width() * (self._value / 100.0))
            col = heat_color(self._value, self._accent) if self._dynamic_heat else QColor(self._accent)
            grad = QLinearGradient(0, 0, fill_w, 0)
            lighter = QColor(col)
            lighter.setAlpha(190)
            grad.setColorAt(0.0, lighter)
            grad.setColorAt(1.0, col)
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(0, 0, fill_w, r.height()), r.height() / 2, r.height() / 2)


class CoreMiniStrip(QWidget):
    """Mini vertical bar graph showing live utilization of each logical CPU core."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cores: list[float] = []
        self.setFixedHeight(18)

    def set_cores(self, values: list[float]) -> None:
        self._cores = list(values)
        self.update()

    def paintEvent(self, _event) -> None:
        if not self._cores:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        h = self.height()
        n = len(self._cores)
        gap = 2.0
        bw = max(2.0, (w - gap * (n - 1)) / n)
        p.setPen(Qt.PenStyle.NoPen)
        for i, val in enumerate(self._cores):
            x = i * (bw + gap)
            # Track
            p.setBrush(QColor(255, 255, 255, 18))
            p.drawRoundedRect(QRectF(x, 0, bw, h), 1.5, 1.5)
            # Bar
            bh = max(2.0, h * (min(100.0, max(0.0, val)) / 100.0))
            p.setBrush(heat_color(val, "#00ff66"))
            p.drawRoundedRect(QRectF(x, h - bh, bw, bh), 1.5, 1.5)


class NetworkSparkline(QWidget):
    """Dual-series anti-aliased sparkline for live download (green) and upload (white) Mbps."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._down: list[float] = [0.0] * 30
        self._up: list[float] = [0.0] * 30
        self.setMinimumHeight(42)
        self.setMaximumHeight(42)

    def sizeHint(self) -> QSize:
        return QSize(240, 42)

    def set_series(self, down: list[float], up: list[float]) -> None:
        self._down = down or [0.0]
        self._up = up or [0.0]
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setClipRect(self.rect())
        w = float(self.width())
        h = float(self.height())
        if w <= 2 or h <= 2:
            return

        # Subtle background grid
        p.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
        p.drawLine(QPointF(0, h * 0.5), QPointF(w, h * 0.5))
        p.drawLine(QPointF(0, h - 1.0), QPointF(w, h - 1.0))

        peak = max(1.0, max(self._down, default=0.0), max(self._up, default=0.0)) * 1.15

        def draw_line(data: list[float], stroke_hex: str, fill_alpha: int) -> None:
            if len(data) < 2:
                return
            step = w / (len(data) - 1)
            path = QPainterPath()
            fill_path = QPainterPath()
            for i, val in enumerate(data):
                x = i * step
                y = h - 2.0 - ((val / peak) * (h - 6.0))
                if i == 0:
                    path.moveTo(x, y)
                    fill_path.moveTo(x, h - 1.0)
                    fill_path.lineTo(x, y)
                else:
                    path.lineTo(x, y)
                    fill_path.lineTo(x, y)
            fill_path.lineTo((len(data) - 1) * step, h - 1.0)
            fill_path.closeSubpath()

            fill_col = QColor(stroke_hex)
            fill_col.setAlpha(fill_alpha)
            grad = QLinearGradient(0, 0, 0, h)
            grad.setColorAt(0.0, fill_col)
            grad.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(grad)
            p.drawPath(fill_path)

            pen = QPen(QColor(stroke_hex), 1.6)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)

        draw_line(self._up, "#d4d4d4", 34)
        draw_line(self._down, "#00ff66", 58)
