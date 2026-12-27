from math import log10

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout, QWidget


TRACE_COLORS = ("#0d7398", "#d95f02", "#1b9e77", "#7570b3", "#e7298a", "#a6761d")


class TracePlot(QWidget):
    cursor_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(490, 265)
        self.times = ()
        self.series = []
        self.unit = "V"
        self.cursor_a = None
        self.cursor_b = None
        self.dragging = None

    def set_trace(self, times, samples, unit="V", name=""):
        items = [(name or "Sinyal", samples, unit)] if samples else []
        self.set_traces(times, items)

    def set_traces(self, times, items):
        self.times = tuple(times)
        self.series = [
            (name, tuple(samples), unit, TRACE_COLORS[i % len(TRACE_COLORS)])
            for i, (name, samples, unit) in enumerate(items) if samples
        ]
        self.unit = self.series[0][2] if self.series else "V"
        if not self.times or not self.series:
            self.cursor_a = self.cursor_b = None
        self.cursor_changed.emit(self.cursor_summary())
        self.update()

    def _plot_rect(self):
        return QRectF(62, 14, max(40.0, self.width() - 82), max(40.0, self.height() - 45))

    def _norm_x(self, pos_x):
        rect = self._plot_rect()
        return min(1.0, max(0.0, (pos_x - rect.left()) / rect.width()))

    def _sample_at(self, norm_x):
        if not self.times:
            return 0, 0.0
        idx = min(len(self.times) - 1, max(0, round(norm_x * (len(self.times) - 1))))
        return idx, self.times[idx]

    def cursor_summary(self):
        if not self.times or not self.series:
            return ""
        if self.cursor_a is None and self.cursor_b is None:
            return "İmleç A: grafikte sol tık · İmleç B: sağ tık (veya Shift+sol tık)"
        _, samples, unit, _ = self.series[0]
        parts = []
        ia = ib = None
        if self.cursor_a is not None:
            ia, ta = self._sample_at(self.cursor_a)
            parts.append(f"A: t={ta * 1000:.3f} ms, {samples[ia]:.4g} {unit}")
        if self.cursor_b is not None:
            ib, tb = self._sample_at(self.cursor_b)
            parts.append(f"B: t={tb * 1000:.3f} ms, {samples[ib]:.4g} {unit}")
        if ia is not None and ib is not None:
            dt = abs(self.times[ib] - self.times[ia])
            dv = samples[ib] - samples[ia]
            freq = f", f={1.0 / dt:.4g} Hz" if dt > 1e-12 else ""
            parts.append(f"Δt={dt * 1000:.3f} ms{freq}, Δ={dv:+.4g} {unit}")
        return "  |  ".join(parts)

    def mousePressEvent(self, event):
        if not self.times or not self.series:
            return super().mousePressEvent(event)
        norm = self._norm_x(event.position().x())
        if event.button() == Qt.MouseButton.RightButton or (
            event.button() == Qt.MouseButton.LeftButton and (event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        ):
            self.cursor_b = norm
            self.dragging = "b"
        elif event.button() == Qt.MouseButton.LeftButton:
            self.cursor_a = norm
            self.dragging = "a"
        else:
            return super().mousePressEvent(event)
        self.cursor_changed.emit(self.cursor_summary())
        self.update()

    def mouseMoveEvent(self, event):
        if self.dragging is None or not self.times:
            return super().mouseMoveEvent(event)
        norm = self._norm_x(event.position().x())
        if self.dragging == "a":
            self.cursor_a = norm
        else:
            self.cursor_b = norm
        self.cursor_changed.emit(self.cursor_summary())
        self.update()

    def mouseReleaseEvent(self, event):
        self.dragging = None
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), self.palette().base())
        frame = self._plot_rect()
        painter.setPen(self.palette().text().color())
        painter.drawLine(frame.bottomLeft(), frame.bottomRight())
        painter.drawLine(frame.bottomLeft(), frame.topLeft())
        painter.drawText(QPointF(10, 22), self.unit)
        painter.drawText(QPointF(frame.right() - 20, frame.bottom() + 22), "ms")
        if not self.series or not self.times:
            return
        all_samples = [v for _, samples, _, _ in self.series for v in samples]
        low, high = min(all_samples), max(all_samples)
        if high == low:
            low -= 0.5
            high += 0.5
        for tick in range(5):
            y = frame.bottom() - tick * frame.height() / 4
            painter.setPen(self.palette().mid().color())
            painter.drawLine(QPointF(frame.left(), y), QPointF(frame.right(), y))
            painter.setPen(self.palette().text().color())
            painter.drawText(QRectF(2, y - 7, 54, 14), Qt.AlignmentFlag.AlignRight, f"{low + (high - low) * tick / 4:.4g}")
        t_end = self.times[-1] or 1.0
        for _, samples, _, color in self.series:
            path = QPainterPath()
            for i, (time, sample) in enumerate(zip(self.times, samples)):
                pt = QPointF(
                    frame.left() + frame.width() * time / t_end,
                    frame.bottom() - frame.height() * (sample - low) / (high - low),
                )
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
            painter.setPen(QPen(QColor(color), 2))
            painter.drawPath(path)
        for cursor, color, tag in ((self.cursor_a, "#d95f02", "A"), (self.cursor_b, "#7570b3", "B")):
            if cursor is None:
                continue
            cx = frame.left() + frame.width() * cursor
            painter.setPen(QPen(QColor(color), 1.4, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(cx, frame.top()), QPointF(cx, frame.bottom()))
            painter.drawText(QPointF(cx + 3, frame.top() + 12), tag)
        if len(self.series) > 1:
            lx, ly = frame.right() - 150, frame.top() + 6
            for name, _, unit, color in self.series[:6]:
                painter.setPen(QPen(QColor(color), 2))
                painter.drawLine(QPointF(lx, ly + 5), QPointF(lx + 14, ly + 5))
                painter.setPen(self.palette().text().color())
                painter.drawText(QPointF(lx + 18, ly + 9), f"{name[:16]} ({unit})")
                ly += 14
        painter.setPen(self.palette().text().color())
        painter.drawText(QPointF(frame.left(), frame.bottom() + 18), "0")
        painter.drawText(QPointF(frame.right() - 55, frame.bottom() + 18), f"{self.times[-1] * 1000:.4g}")


class BodePlot(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(490, 240)
        self.freqs = ()
        self.mags = ()
        self.phases = ()

    def set_bode(self, freqs, mags, phases):
        self.freqs, self.mags, self.phases = tuple(freqs), tuple(mags), tuple(phases)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), self.palette().base())
        frame = QRectF(56, 14, max(40.0, self.width() - 108), max(40.0, self.height() - 42))
        painter.setPen(self.palette().text().color())
        painter.drawRect(frame)
        painter.drawText(QPointF(8, 22), "dB")
        painter.drawText(QPointF(frame.right() + 6, 22), "Faz°")
        if not self.freqs or not self.mags:
            return
        lf0, lf1 = log10(self.freqs[0]), log10(self.freqs[-1])
        lf_span = max(1e-6, lf1 - lf0)
        m_low, m_high = min(self.mags), max(self.mags)
        if m_high - m_low < 1.0:
            m_low -= 1.0
            m_high += 1.0
        p_low, p_high = min(self.phases), max(self.phases)
        if p_high - p_low < 10.0:
            p_low -= 10.0
            p_high += 10.0
        for tick in range(5):
            y = frame.bottom() - tick * frame.height() / 4
            painter.setPen(self.palette().mid().color())
            painter.drawLine(QPointF(frame.left(), y), QPointF(frame.right(), y))
            painter.setPen(QColor("#0d7398"))
            painter.drawText(QRectF(2, y - 7, 50, 14), Qt.AlignmentFlag.AlignRight, f"{m_low + (m_high - m_low) * tick / 4:.3g}")
            painter.setPen(QColor("#d95f02"))
            painter.drawText(QPointF(frame.right() + 4, y + 4), f"{p_low + (p_high - p_low) * tick / 4:.3g}")
        mag_path, ph_path = QPainterPath(), QPainterPath()
        for i, (f, m, ph) in enumerate(zip(self.freqs, self.mags, self.phases)):
            x = frame.left() + frame.width() * (log10(f) - lf0) / lf_span
            ym = frame.bottom() - frame.height() * (m - m_low) / (m_high - m_low)
            yp = frame.bottom() - frame.height() * (ph - p_low) / (p_high - p_low)
            mag_path.moveTo(x, ym) if i == 0 else mag_path.lineTo(x, ym)
            ph_path.moveTo(x, yp) if i == 0 else ph_path.lineTo(x, yp)
        painter.setPen(QPen(QColor("#0d7398"), 2))
        painter.drawPath(mag_path)
        painter.setPen(QPen(QColor("#d95f02"), 1.6, Qt.PenStyle.DashLine))
        painter.drawPath(ph_path)
        painter.setPen(self.palette().text().color())
        painter.drawText(QPointF(frame.left(), frame.bottom() + 16), f"{self.freqs[0]:.4g} Hz")
        painter.drawText(QPointF(frame.right() - 62, frame.bottom() + 16), f"{self.freqs[-1]:.4g} Hz")


class LiveScopeDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Canlı Mini Osiloskop")
        self.resize(560, 340)
        layout = QVBoxLayout(self)
        self.channel_label = QLabel("Bir tel seçmek için canlı simülasyonda kabloya tıklayın.")
        layout.addWidget(self.channel_label)
        self.plot = TracePlot()
        layout.addWidget(self.plot, 1)
        self.cursor_label = QLabel("")
        self.plot.cursor_changed.connect(self.cursor_label.setText)
        layout.addWidget(self.cursor_label)
        self.all_btn = QPushButton("Tüm gerilim izlerini göster")
        layout.addWidget(self.all_btn)

    def update_traces(self, times, series, probed_name=None):
        self.plot.set_traces(times, series)
        if probed_name:
            self.channel_label.setText(f"Prob: {probed_name}")
        elif series:
            self.channel_label.setText(f"{len(series)} iz gösteriliyor (tek tel için kabloya tıklayın)")
