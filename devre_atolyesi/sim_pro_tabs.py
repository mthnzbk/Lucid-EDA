from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
    QVBoxLayout, QWidget,
)

from .schematic.logic_analyzer import decode_i2c, decode_spi, decode_uart, digitize_trace
from .schematic.sim_montecarlo import run_monte_carlo
from .sim_plot import TracePlot


class LogicWaveformWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(180)
        self.channels: list[tuple[str, list[int]]] = []

    def set_channels(self, channels: list[tuple[str, list[int]]]):
        self.channels = channels
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#181c22"))
        if not self.channels:
            painter.setPen(QColor("#9aa4b2"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Mantık analizi için önce simülasyonu çalıştırın.")
            return
        w, h = self.width(), self.height()
        row_h = h / max(1, len(self.channels))
        colors = (QColor("#4cc9f0"), QColor("#80ed99"), QColor("#ffd166"), QColor("#f77f00"))
        font = QFont("Consolas")
        font.setPixelSize(11)
        painter.setFont(font)
        label_w = 135
        plot_w = max(40, w - label_w - 16)
        for idx, (name, bits) in enumerate(self.channels):
            top = idx * row_h + 8
            bot = (idx + 1) * row_h - 10
            col = colors[idx % len(colors)]
            painter.setPen(QColor("#d8dee9"))
            painter.drawText(8, int(top + (bot - top) / 2 + 4), name[:18])
            if len(bits) < 2:
                continue
            painter.setPen(QPen(col, 1.8))
            dx = plot_w / (len(bits) - 1)
            for j in range(len(bits) - 1):
                x0 = label_w + j * dx
                x1 = label_w + (j + 1) * dx
                y0 = top if bits[j] else bot
                y1 = top if bits[j + 1] else bot
                painter.drawLine(int(x0), int(y0), int(x1), int(y0))
                if y0 != y1:
                    painter.drawLine(int(x1), int(y0), int(x1), int(y1))


class LogicAnalyzerTab(QWidget):
    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog
        layout = QVBoxLayout(self)

        row = QHBoxLayout()
        self.proto = QComboBox()
        self.proto.addItems(["I²C", "SPI", "UART"])
        self.ch1 = QComboBox()
        self.ch2 = QComboBox()
        self.ch3 = QComboBox()
        self.baud = QSpinBox()
        self.baud.setRange(300, 1_000_000)
        self.baud.setValue(9600)
        self.baud.setSuffix(" bps")
        decode_btn = QPushButton("Çözümle")
        decode_btn.clicked.connect(self.decode)

        for w in (QLabel("Protokol:"), self.proto, QLabel("CH1 (CLK/TX):"), self.ch1,
                  QLabel("CH2 (DATA):"), self.ch2, QLabel("CH3 (CS):"), self.ch3, self.baud, decode_btn):
            row.addWidget(w)
        layout.addLayout(row)

        self.wave = LogicWaveformWidget()
        layout.addWidget(self.wave, 2)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(110)
        layout.addWidget(self.log, 1)
        self.refresh_channels()

    def refresh_channels(self):
        v_names = [t.name for t in getattr(self.dialog, "traces", ()) if t.unit == "V"]
        for idx, combo in enumerate((self.ch1, self.ch2, self.ch3)):
            cur = combo.currentText()
            combo.clear()
            if idx == 2:
                combo.addItem("(Yok)", "")
            for name in v_names:
                combo.addItem(name, name)
            if cur and combo.findText(cur) >= 0:
                combo.setCurrentText(cur)
            elif idx == 1 and len(v_names) > 1:
                combo.setCurrentIndex(1)
        self._update_wave()

    def _trace_by_name(self, name: str):
        return next((t for t in getattr(self.dialog, "traces", ()) if t.name == name), None)

    def _update_wave(self):
        channels = []
        for combo in (self.ch1, self.ch2, self.ch3):
            name = combo.currentData()
            tr = self._trace_by_name(name) if name else None
            if tr is not None:
                channels.append((tr.name, digitize_trace(tr.samples)))
        self.wave.set_channels(channels)

    def decode(self):
        self._update_wave()
        times = getattr(self.dialog, "times", ())
        t1 = self._trace_by_name(self.ch1.currentData() or "")
        t2 = self._trace_by_name(self.ch2.currentData() or "")
        t3 = self._trace_by_name(self.ch3.currentData() or "")
        if not times or t1 is None:
            self.log.setPlainText("Önce simülasyonu çalıştırın.")
            return
        proto = self.proto.currentText()
        if proto == "I²C" and t2 is not None:
            events = decode_i2c(times, t1.samples, t2.samples)
        elif proto == "SPI" and t2 is not None:
            events = decode_spi(times, t1.samples, t2.samples, t3.samples if t3 else None)
        elif proto == "UART":
            events = decode_uart(times, t1.samples, baud=self.baud.value())
        else:
            events = []
        if not events:
            self.log.setPlainText(f"{proto}: Çözümlenen paket bulunamadı.")
        else:
            self.log.setPlainText("\n".join(f"[{t * 1000:7.3f} ms] {msg}" for t, msg in events))


class MonteCarloTab(QWidget):
    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog
        layout = QVBoxLayout(self)

        row = QHBoxLayout()
        self.runs = QSpinBox()
        self.runs.setRange(2, 100)
        self.runs.setValue(20)
        self.tol = QDoubleSpinBox()
        self.tol.setRange(0.5, 25.0)
        self.tol.setValue(5.0)
        self.tol.setSuffix(" %")
        self.trace_combo = QComboBox()
        run_btn = QPushButton("Monte Carlo Çalıştır")
        run_btn.clicked.connect(self.run_mc)
        for w in (QLabel("Deneme:"), self.runs, QLabel("Varsayılan tolerans:"), self.tol,
                  QLabel("İz:"), self.trace_combo, run_btn):
            row.addWidget(w)
        layout.addLayout(row)

        self.plot = TracePlot()
        layout.addWidget(self.plot, 1)
        self.summary = QLabel("")
        layout.addWidget(self.summary)
        self.refresh_options()

    def refresh_options(self):
        cur = self.trace_combo.currentText()
        self.trace_combo.clear()
        self.trace_combo.addItem("Otomatik", "")
        for tr in getattr(self.dialog, "traces", ()):
            if tr.unit == "V":
                self.trace_combo.addItem(tr.name, tr.name)
        if cur and self.trace_combo.findText(cur) >= 0:
            self.trace_combo.setCurrentText(cur)

    def run_mc(self):
        duration = self.dialog.duration.value() / 1000.0
        steps = self.dialog.steps.value()
        try:
            res = run_monte_carlo(
                self.dialog.selected_network(), duration, steps,
                runs=self.runs.value(), target_trace=self.trace_combo.currentData() or "",
                default_tol=self.tol.value() / 100.0, variant=self.dialog.variant,
            )
        except (ArithmeticError, ValueError) as error:
            QMessageBox.warning(self, "Monte Carlo hatası", str(error))
            return
        self.plot.set_traces(res.times, [
            (f"{res.trace_name} (Nominal)", res.nominal, res.unit),
            (f"{res.trace_name} (En düşük)", res.lower, res.unit),
            (f"{res.trace_name} (En yüksek)", res.upper, res.unit),
        ])
        self.summary.setText(
            f"{res.runs} deneme · En kötü aralık: {res.worst_low:.4g} .. {res.worst_high:.4g} {res.unit}"
        )
