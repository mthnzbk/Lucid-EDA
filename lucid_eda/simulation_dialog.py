import csv
from math import ceil
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel,
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSlider, QSpinBox, QTabWidget,
    QVBoxLayout, QWidget,
)

from .schematic.digital_display import Pattern, lcd_test_frame
from .schematic.avr_hex import read_hex
from .schematic.display_simulation import SSD1306_EXAMPLE, TM1637_EXAMPLE, oled_pixels, tm1637_segments
from .schematic.graphics import display_art
from .schematic.library import DISPLAY_ART
from .schematic.network import readable_path
from .schematic.sim_analysis import ac_frequency_sweep
from .schematic.simulation import DISPLAY_TEST_MODULES, parameters, simulate
from .schematic.spice_export import export_spice_netlist
from .sim_plot import BodePlot, TracePlot
from .sim_pro_tabs import LogicAnalyzerTab, MonteCarloTab
from .sim_tabs import SerialMonitorTab, SweepTab


LCD_TEST = "00 01 0C 80\n40 4C 75 63 69 64 20 45 44 41\n00 C0\n40 4D 65 72 68 61 62 61 21"
NOKIA_TEST = "00 21 B1 04 14 20 0C 92 42\n40 7F 09 09 06 00 3E 41 41 3E 00 41 7F 41 00 7F 08 14 22 41"
TEST_INPUTS = {
    "oled_ssd1306": (SSD1306_EXAMPLE, "SSD1306 test aktarımı. Komut satırı 00, piksel verisi satırı 40 ile başlar."),
    "tm1637": (TM1637_EXAMPLE, "TM1637 test aktarımı. Her komutu ve verisini ayrı satıra yazın."),
    "nokia_5110": (NOKIA_TEST, "Nokia 5110 test aktarımı. Komut satırı 00, piksel verisi satırı 40 ile başlar."),
}


class DisplayView(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(480, 185)
        self.art = None
        self.lit = frozenset()

    def set_frame(self, art=None, lit=frozenset()):
        self.art, self.lit = art, lit
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().base())
        if self.art:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.translate(self.width() / 2, self.height() / 2)
            scale = min(self.width() / 104, self.height() / 62)
            painter.scale(scale, scale)
            display_art(painter, self.art, self.lit)
            if self.art[0] == "lcd":
                _, columns, rows = self.art
                font = QFont("Consolas")
                font.setStyleHint(QFont.StyleHint.Monospace)
                font.setPixelSize(min(7, int(118 / columns)))
                painter.setFont(font)
                painter.setPen(QColor("#234923"))
                for row, content in enumerate(self.lit):
                    painter.drawText(QRectF(-38, -18 + row * 36 / rows, 76, 36 / rows),
                                     Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, content)


class SimulationDialog(QDialog):
    def __init__(self, parent, network, variant, whole_project=None):
        super().__init__(parent)
        self.network, self.variant = network, variant
        self.whole_project = whole_project
        self.traces, self.times = [], ()
        self.displays = []
        self.test_displays = []
        self.test_payloads = {}
        self.active_test = None
        self.avr_images = {}
        self.avr_files = {}
        self.setWindowTitle("Temel devre simülasyonu")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.duration = QDoubleSpinBox()
        self.duration.setDecimals(3)
        self.duration.setRange(0.001, 100_000)
        self.duration.setValue(10)
        self.duration.setSuffix(" ms")
        self.steps = QSpinBox()
        self.steps.setRange(1, 500)
        self.steps.setValue(120)
        self.suggest_pattern_timing()
        self.node = QComboBox()
        self.node.currentIndexChanged.connect(self.choose_trace)
        self.scope = QComboBox()
        self.scope.addItem("Etkin sayfa ve bağlı alt devreler")
        if whole_project is not None:
            self.scope.addItem("Tüm proje")
        self.scope.currentIndexChanged.connect(self.reset_displays)
        form.addRow("Kapsam", self.scope)
        form.addRow("Süre", self.duration)
        form.addRow("Adım", self.steps)
        form.addRow("Ölçüm", self.node)
        layout.addLayout(form)
        run = QPushButton("Çalıştır")
        run.clicked.connect(self.run)
        row = QHBoxLayout()
        row.addWidget(run)
        hex_button = QPushButton("Uno HEX yükle…")
        hex_button.clicked.connect(self.load_avr_hex)
        row.addWidget(hex_button)
        clear_hex = QPushButton("Yüklenen HEX'i kaldır")
        clear_hex.clicked.connect(self.clear_avr_hex)
        row.addWidget(clear_hex)
        csv_button = QPushButton("CSV dışa aktar…")
        csv_button.clicked.connect(lambda: self.export_csv())
        row.addWidget(csv_button)
        spice_button = QPushButton("SPICE (.cir)…")
        spice_button.clicked.connect(lambda: self.export_spice())
        row.addWidget(spice_button)
        layout.addLayout(row)
        self.avr_status = QLabel()
        self.avr_status.setWordWrap(True)
        self.avr_status.hide()
        layout.addWidget(self.avr_status)
        self.plot = TracePlot()
        self.cursor_label = QLabel("")
        self.cursor_label.setWordWrap(True)
        self.plot.cursor_changed.connect(self.cursor_label.setText)
        self.trace_list = QListWidget()
        self.trace_list.setMaximumHeight(92)
        self.trace_list.itemChanged.connect(self.refresh_multi_traces)
        plot_tab = QWidget()
        plot_layout = QVBoxLayout(plot_tab)
        plot_layout.setContentsMargins(0, 0, 0, 0)
        plot_layout.addWidget(self.plot, 1)
        plot_layout.addWidget(self.cursor_label)
        plot_layout.addWidget(self.trace_list)
        self.tabs = QTabWidget()
        self.tabs.addTab(plot_tab, "Grafikler")
        layout.addWidget(self.tabs)
        self.screens = QWidget()
        screen_layout = QVBoxLayout(self.screens)
        self.screen_picker = QComboBox()
        self.screen_picker.currentIndexChanged.connect(self.choose_display)
        screen_layout.addWidget(self.screen_picker)
        self.screen = DisplayView()
        screen_layout.addWidget(self.screen)
        self.frame_picker = QSlider(Qt.Orientation.Horizontal)
        self.frame_picker.valueChanged.connect(self.show_led_frame)
        screen_layout.addWidget(self.frame_picker)
        self.frame_time = QLabel()
        screen_layout.addWidget(self.frame_time)
        self.test_controls = QWidget()
        controls = QVBoxLayout(self.test_controls)
        controls.setContentsMargins(0, 0, 0, 0)
        self.test_hint = QLabel()
        self.test_hint.setWordWrap(True)
        controls.addWidget(self.test_hint)
        self.test_data = QPlainTextEdit()
        self.test_data.setMaximumHeight(76)
        self.test_data.setAccessibleName("Ekran test verisi")
        self.test_data.textChanged.connect(self.remember_test_data)
        controls.addWidget(self.test_data)
        send = QPushButton("Test verisini göster")
        send.clicked.connect(self.show_test_frame)
        controls.addWidget(send)
        screen_layout.addWidget(self.test_controls)
        self.tabs.addTab(self.screens, "Ekranlar")
        self.ac_traces = {}
        self.ac_freqs = ()
        ac_tab = QWidget()
        ac_layout = QVBoxLayout(ac_tab)
        ac_row = QHBoxLayout()
        self.ac_start = QDoubleSpinBox()
        self.ac_start.setRange(0.1, 1e7)
        self.ac_start.setValue(10.0)
        self.ac_start.setSuffix(" Hz")
        self.ac_stop = QDoubleSpinBox()
        self.ac_stop.setRange(1.0, 1e8)
        self.ac_stop.setValue(100_000.0)
        self.ac_stop.setSuffix(" Hz")
        self.ac_node = QComboBox()
        self.ac_node.currentTextChanged.connect(self.choose_ac_trace)
        ac_run = QPushButton("AC Çalıştır")
        ac_run.clicked.connect(self.run_ac)
        for w in (QLabel("Başlangıç:"), self.ac_start, QLabel("Bitiş:"), self.ac_stop, ac_run, self.ac_node):
            ac_row.addWidget(w)
        ac_layout.addLayout(ac_row)
        self.bode_plot = BodePlot()
        ac_layout.addWidget(self.bode_plot, 1)
        self.tabs.addTab(ac_tab, "AC / Bode")
        self.sweep_tab = SweepTab(self)
        self.tabs.addTab(self.sweep_tab, "Parametre Tarama")
        self.serial_tab = SerialMonitorTab(self)
        self.tabs.addTab(self.serial_tab, "Seri Monitör (UART)")
        self.logic_tab = LogicAnalyzerTab(self)
        self.tabs.addTab(self.logic_tab, "Mantık Analizörü")
        self.mc_tab = MonteCarloTab(self)
        self.tabs.addTab(self.mc_tab, "Monte Carlo")
        simulation_help = QLabel(
            "Diyot ve transistör akımları yaklaşık hesaplanır. 74HC00, 74HC14 ve 74HC595 girişleri ile "
            "sayısal ekranlar besleme gerilimine göre örneklenir. Darbe kaynağı BIT, I2C ve TM1637 desenleri üretir."
        )
        simulation_help.setWordWrap(True)
        layout.addWidget(simulation_help)
        self.reading = QLabel("")
        self.reading.setWordWrap(True)
        layout.addWidget(self.reading)
        self.reset_displays()
        if self.test_displays:
            self.tabs.setCurrentWidget(self.screens)

    def selected_network(self):
        return self.whole_project if self.scope.currentIndex() == 1 else self.network

    def suggest_pattern_timing(self):
        patterns = []
        for sheet in self.network.pages.values():
            for part in sheet.components.values():
                if part.kind == "pulse_source" and self.variant not in part.options.exclusions:
                    try:
                        value = parameters(part)
                    except ValueError:
                        continue
                    if isinstance(value, Pattern):
                        patterns.append(value)
        if patterns:
            total = max(len(pattern.levels) * pattern.period for pattern in patterns)
            self.duration.setValue(ceil(total * 1_000_000) / 1000)
            step = min(pattern.period for pattern in patterns)
            self.steps.setValue(max(120, ceil(self.duration.value() / (1000 * step))))

    def reset_displays(self):
        self.displays = []
        self.test_displays = [
            (f"{readable_path(path)} · {part.ref} ({part.value}) · Test verisi", part.kind)
            for path, sheet in self.selected_network().pages.items() for part in sheet.components.values()
            if part.kind in DISPLAY_TEST_MODULES and self.variant not in part.options.exclusions
        ]
        self.populate_displays()
        self.sweep_tab.refresh_options()
        self.serial_tab.refresh_logs()
        self.logic_tab.refresh_channels()
        self.mc_tab.refresh_options()

    def populate_displays(self):
        self.screen_picker.blockSignals(True)
        self.screen_picker.clear()
        self.screen_picker.addItems([display.name for display in self.displays] + [name for name, _ in self.test_displays])
        self.screen_picker.blockSignals(False)
        self.choose_display(self.screen_picker.currentIndex())

    def choose_display(self, index):
        numeric = 0 <= index < len(self.displays)
        self.active_test = None
        self.frame_picker.setVisible(numeric)
        self.test_controls.setVisible(index >= len(self.displays))
        if index < 0:
            self.screen.set_frame()
            self.frame_time.setText("Bağlı LED ekranı görmek için devreyi çalıştırın.")
        elif numeric:
            self.frame_picker.setMaximum(len(self.times) - 1)
            self.frame_picker.setValue(len(self.times) - 1)
            self.show_led_frame(self.frame_picker.value())
        else:
            self.active_test = self.test_displays[index - len(self.displays)]
            _, kind = self.active_test
            source, hint = TEST_INPUTS.get(kind, (
                LCD_TEST, "HD44780 test aktarımı. Komut satırı 00, karakter verisi satırı 40 ile başlar.",
            ))
            self.test_data.setPlainText(self.test_payloads.get(self.active_test, source))
            self.test_hint.setText(hint)
            self.show_test_frame()

    def remember_test_data(self):
        if self.active_test is not None:
            self.test_payloads[self.active_test] = self.test_data.toPlainText()

    def show_led_frame(self, step):
        index = self.screen_picker.currentIndex()
        if 0 <= index < len(self.displays) and 0 <= step < len(self.times):
            trace = self.displays[index]
            self.screen.set_frame(trace.art, trace.frames[step])
            self.frame_time.setText(f"{self.times[step] * 1000:.4g} ms")

    def show_test_frame(self):
        index = self.screen_picker.currentIndex() - len(self.displays)
        if not 0 <= index < len(self.test_displays):
            return
        kind = self.test_displays[index][1]
        source = self.test_data.toPlainText()
        try:
            if kind == "oled_ssd1306":
                points = oled_pixels(source)
            elif kind == "tm1637":
                points = tm1637_segments(source)
            else:
                points = lcd_test_frame(kind, source)
        except ValueError as error:
            self.frame_time.setText(str(error))
            return
        self.screen.set_frame(DISPLAY_ART[kind], points)
        self.frame_time.setText("Test verisinden üretilen görüntü")

    def load_avr_hex(self):
        from .schematic.mcu_sim_registry import get_mcu_sim_profile, parse_intel_hex
        targets = {f"{readable_path(path)} · {part.ref}": (path, part.ref, part.kind)
                   for path, sheet in self.selected_network().pages.items() for part in sheet.components.values()
                   if get_mcu_sim_profile(part.kind, sheet.symbol(part.kind).name) is not None
                   and self.variant not in part.options.exclusions}
        if not targets:
            QMessageBox.information(self, "HEX yükle", "Seçili simülasyon kapsamında programlanabilir bir çip/kart bulunamadı.")
            return
        name = next(iter(targets))
        if len(targets) > 1:
            name, ok = QInputDialog.getItem(self, "Çip / Kart seç", "Mikrodenetleyici", list(targets), 0, False)
            if not ok:
                return
        filename, _ = QFileDialog.getOpenFileName(self, "Intel HEX programı", "", "Intel HEX (*.hex);;Tüm dosyalar (*)")
        if not filename:
            return
        try:
            path = Path(filename)
            text = path.read_bytes()[:200_001].decode("ascii", errors="replace")
            target_path, target_ref, target_kind = targets[name]
            profile = get_mcu_sim_profile(target_kind)
            flash = read_hex(text) if (profile and profile.family == "avr") else parse_intel_hex(text)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, "HEX yüklenemedi", str(error))
            return
        self.avr_images[(target_path, target_ref)] = flash
        self.avr_files[(target_path, target_ref)] = f"{name} · {path.name}"
        self.avr_status.setText("\n".join(self.avr_files.values()))
        self.avr_status.show()

    def clear_avr_hex(self):
        self.avr_images.clear()
        self.avr_files.clear()
        self.avr_status.hide()

    def run(self):
        try:
            self.times, self.traces, self.displays = simulate(
                self.selected_network(), self.duration.value() / 1000, self.steps.value(), self.variant,
                avr_images=self.avr_images,
            )
        except (ArithmeticError, ValueError) as error:
            self.times, self.traces = (), []
            self.node.clear()
            self.reset_displays()
            self.plot.set_trace((), ())
            self.reading.setText(str(error))
            return
        self.node.clear()
        self.trace_list.blockSignals(True)
        self.trace_list.clear()
        for idx, trace in enumerate(self.traces):
            label = f"{trace.name} ({trace.unit})"
            self.node.addItem(label)
            item = QListWidgetItem(label, self.trace_list)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if idx == 0 else Qt.CheckState.Unchecked)
        self.trace_list.blockSignals(False)
        self.populate_displays()
        self.sweep_tab.refresh_options()
        self.serial_tab.refresh_logs()
        self.logic_tab.refresh_channels()
        self.mc_tab.refresh_options()
        if self.displays:
            self.tabs.setCurrentWidget(self.screens)
        if not self.traces:
            self.reading.setText("Toprak dışında ölçülecek düğüm bulunamadı.")

    def _scaled_trace(self, trace):
        scale, unit = (1000, "mA") if trace.unit == "A" else (1, trace.unit)
        return trace.name, tuple(value * scale for value in trace.samples), unit

    def refresh_multi_traces(self, *_):
        selected = []
        for idx in range(self.trace_list.count()):
            if self.trace_list.item(idx).checkState() == Qt.CheckState.Checked and idx < len(self.traces):
                selected.append(self._scaled_trace(self.traces[idx]))
        if selected:
            self.plot.set_traces(self.times, selected)
            first_name, samples, unit = selected[0]
            self.reading.setText(f"{first_name}: İlk {samples[0]:.5g} {unit}   Son {samples[-1]:.5g} {unit}")
        else:
            self.plot.set_traces((), ())

    def choose_trace(self, index):
        if 0 <= index < len(self.traces):
            self.trace_list.blockSignals(True)
            for idx in range(self.trace_list.count()):
                self.trace_list.item(idx).setCheckState(Qt.CheckState.Checked if idx == index else Qt.CheckState.Unchecked)
            self.trace_list.blockSignals(False)
            self.refresh_multi_traces()

    def export_csv(self, filename=None):
        if not self.times or not self.traces:
            QMessageBox.information(self, "CSV dışa aktar", "Önce simülasyonu çalıştırın.")
            return False
        if filename is None:
            filename, _ = QFileDialog.getSaveFileName(self, "Simülasyon CSV", "simulasyon.csv", "CSV (*.csv)")
        if not filename:
            return False
        with open(filename, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["time_ms", *[f"{t.name} ({t.unit})" for t in self.traces]])
            for idx, time in enumerate(self.times):
                writer.writerow([f"{time * 1000:.6g}", *[f"{t.samples[idx]:.8g}" for t in self.traces]])
        return True

    def export_spice(self, filename=None):
        try:
            text = export_spice_netlist(self.selected_network(), variant=self.variant, tran_stop=f"{self.duration.value():g}m")
        except ValueError as error:
            QMessageBox.warning(self, "SPICE dışa aktarılamadı", str(error))
            return False
        if filename is None:
            filename, _ = QFileDialog.getSaveFileName(self, "SPICE netlist kaydet", "devre.cir", "SPICE Netlist (*.cir *.sp)")
        if not filename:
            return False
        Path(filename).write_text(text, encoding="utf-8")
        return True

    def run_ac(self):
        try:
            self.ac_freqs, self.ac_traces = ac_frequency_sweep(
                self.selected_network(), self.ac_start.value(), self.ac_stop.value(), 28, self.variant,
            )
        except (ArithmeticError, ValueError) as error:
            self.ac_freqs, self.ac_traces = (), {}
            self.ac_node.clear()
            self.bode_plot.set_bode((), (), ())
            self.reading.setText(str(error))
            return
        self.ac_node.clear()
        self.ac_node.addItems(list(self.ac_traces))

    def choose_ac_trace(self, name):
        if name in self.ac_traces:
            mags, phases = self.ac_traces[name]
            self.bode_plot.set_bode(self.ac_freqs, mags, phases)
