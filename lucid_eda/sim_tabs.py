from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from .schematic.firmware import collect_serial_logs
from .schematic.model import SCHEMATIC_MARKERS
from .schematic.sim_sweep import run_parametric_sweep
from .sim_plot import TracePlot


class SweepTab(QWidget):
    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog
        layout = QVBoxLayout(self)

        row = QHBoxLayout()
        self.comp_combo = QComboBox()
        self.values_edit = QLineEdit("1k, 4.7k, 10k")
        self.values_edit.setPlaceholderText("Değerler (virgülle ayırın, ör. 1k, 4.7k, 10k)")
        self.trace_combo = QComboBox()
        self.run_btn = QPushButton("Taramayı Çalıştır")
        self.run_btn.clicked.connect(self.run_sweep)

        row.addWidget(QLabel("Bileşen:"))
        row.addWidget(self.comp_combo)
        row.addWidget(QLabel("Değerler:"))
        row.addWidget(self.values_edit, 1)
        row.addWidget(QLabel("İz:"))
        row.addWidget(self.trace_combo)
        row.addWidget(self.run_btn)
        layout.addLayout(row)

        self.plot = TracePlot()
        layout.addWidget(self.plot, 1)
        self.refresh_options()

    def refresh_options(self):
        net = self.dialog.selected_network()
        cur = self.comp_combo.currentData()
        self.comp_combo.clear()
        for sheet in net.pages.values():
            for ref, part in sorted(sheet.components.items()):
                if part.kind in SCHEMATIC_MARKERS or part.options.source:
                    continue
                if part.kind in {"resistor", "capacitor", "electrolytic", "inductor", "battery", "potentiometer", "trimpot"}:
                    self.comp_combo.addItem(f"{ref} ({part.value})", ref)
        if cur:
            idx = self.comp_combo.findData(cur)
            if idx >= 0:
                self.comp_combo.setCurrentIndex(idx)

        cur_t = self.trace_combo.currentText()
        self.trace_combo.clear()
        self.trace_combo.addItem("Otomatik", "")
        for tr in getattr(self.dialog, "traces", ()):
            if tr.unit == "V":
                self.trace_combo.addItem(tr.name, tr.name)
        if cur_t:
            idx = self.trace_combo.findText(cur_t)
            if idx >= 0:
                self.trace_combo.setCurrentIndex(idx)

    def run_sweep(self):
        ref = self.comp_combo.currentData()
        if not ref:
            QMessageBox.information(self, "Bileşen yok", "Taranacak pasif veya kaynak bileşeni bulunamadı.")
            return
        values = [v.strip() for v in self.values_edit.text().split(",") if v.strip()]
        duration = self.dialog.duration.value() / 1000.0
        steps = self.dialog.steps.value()
        target = self.trace_combo.currentData() or ""
        try:
            times, swept = run_parametric_sweep(
                self.dialog.selected_network(), ref, values, duration, steps, target, self.dialog.variant,
            )
        except ValueError as error:
            QMessageBox.warning(self, "Parametre taraması hatası", str(error))
            return
        self.plot.set_series(times, [(tr.name, tr.samples, tr.unit) for tr in swept])


class SerialMonitorTab(QWidget):
    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog
        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        self.info = QLabel("UART Seri Monitör (FW notundaki Serial.begin / Serial.println çıktıları)")
        refresh_btn = QPushButton("Yenile")
        refresh_btn.clicked.connect(self.refresh_logs)
        clear_btn = QPushButton("Temizle")
        clear_btn.clicked.connect(lambda: self.output.clear())
        top.addWidget(self.info, 1)
        top.addWidget(refresh_btn)
        top.addWidget(clear_btn)
        layout.addLayout(top)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        font = self.output.font()
        font.setFamily("Consolas")
        self.output.setFont(font)
        layout.addWidget(self.output, 1)
        self.refresh_logs()

    def refresh_logs(self):
        try:
            logs = collect_serial_logs(self.dialog.selected_network(), self.dialog.variant)
        except ValueError as error:
            self.output.setPlainText(f"Hata: {error}")
            return
        if not logs:
            self.output.setPlainText("Seri çıktı yok. Bir MCU notunda `FW U1` altında `Serial.println(\"Merhaba\")` kullanın.")
            return
        lines = [f"[{t_s * 1000:7.3f} ms] {ref}: {text.rstrip()}" for t_s, ref, text in logs]
        self.output.setPlainText("\n".join(lines))
