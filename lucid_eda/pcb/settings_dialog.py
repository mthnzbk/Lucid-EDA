from dataclasses import replace
from math import isfinite

from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHeaderView, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
    QPlainTextEdit, QPushButton, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .board_shapes import BOARD_SHAPES, make_board_outline
from .model import LAYERS, CopperPour, DifferentialPair, Keepout, ManufacturingRules, MechanicalHole, NetRule, SilkText, net_track_lengths, validate_board


def decimal(text):
    value = float(text.replace(",", "."))
    if not isfinite(value):
        raise ValueError("Ölçü sonlu bir sayı olmalı.")
    return value


def points_from_text(text):
    result = []
    for line in text.replace("|", "\n").splitlines():
        if line.strip():
            coordinates = line.split()
            if len(coordinates) != 2:
                raise ValueError("Her köşe için X ve Y değerlerini boşlukla ayırın.")
            result.append(tuple(map(decimal, coordinates)))
    if len(result) > 1 and result[0] == result[-1]:
        result.pop()
    return tuple(result)


def point_text(points, separator="\n"):
    return separator.join(f"{x:g} {y:g}" for x, y in points)


class Rows(QWidget):
    def __init__(self, labels, rows, defaults=None):
        super().__init__()
        self.defaults = defaults
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, len(labels))
        self.table.setHorizontalHeaderLabels(labels)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        if defaults is not None:
            add = QPushButton("Ekle")
            add.clicked.connect(self.add_default)
            buttons.addWidget(add)
        remove = QPushButton("Seçili satırları kaldır")
        remove.clicked.connect(self.remove_rows)
        buttons.addWidget(remove)
        buttons.addStretch()
        layout.addLayout(buttons)
        for row in rows:
            self.append(row)

    def append(self, values):
        row = self.table.rowCount()
        self.table.insertRow(row)
        for column, value in enumerate(values):
            item = QTableWidgetItem(f"{value:g}" if isinstance(value, (int, float)) else str(value))
            self.table.setItem(row, column, item)

    def add_default(self):
        row = self.defaults()
        if row is not None:
            self.append(row)

    def remove_rows(self):
        selected = {item.row() for item in self.table.selectedItems()}
        for row in sorted(selected, reverse=True):
            self.table.removeRow(row)

    def values(self):
        for row in range(self.table.rowCount()):
            yield tuple(self.table.item(row, column).text().strip() for column in range(self.table.columnCount()))


class BoardSettingsDialog(QDialog):
    def __init__(self, parent, board):
        super().__init__(parent)
        self.board = board
        self.result_board = board
        self.setWindowTitle("Kart sınırı, bakır ve üretim ayarları")
        self.resize(690, 480)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        outline_tab = QWidget()
        outline_layout = QVBoxLayout(outline_tab)
        stack = QFormLayout()
        stack.addRow("Bakır katmanları", QLabel("2 katman · F.Cu, B.Cu"))
        outline_layout.addLayout(stack)
        caption = QLabel(f"Kart sınırı köşeleri, X Y (mm). Boş bırakıldığında {board.width:g} × {board.height:g} mm dikdörtgen kullanılır.")
        caption.setWordWrap(True)
        outline_layout.addWidget(caption)
        preset_row = QHBoxLayout()
        from PySide6.QtWidgets import QMenu
        shape_btn = QPushButton("Hazır şekil seç…")
        shape_menu = QMenu(shape_btn)
        for key, label in BOARD_SHAPES:
            shape_menu.addAction(
                label,
                lambda _c=False, k=key: self.outline.setPlainText(point_text(make_board_outline(k, board.width, board.height, 5))),
            )
        shape_btn.setMenu(shape_menu)
        preset_row.addWidget(QLabel("Hazır şekil:"))
        preset_row.addWidget(shape_btn)
        preset_row.addStretch()
        outline_layout.addLayout(preset_row)
        self.outline = QPlainTextEdit(point_text(board.outline))
        self.outline.setAccessibleName("Kart sınırı köşeleri")
        self.outline.setPlaceholderText(f"0 0\n{board.width:g} 0\n{board.width:g} {board.height:g}\n0 {board.height:g}")
        outline_layout.addWidget(self.outline)
        tabs.addTab(outline_tab, "Kart sınırı")
        self.holes = Rows(("X (mm)", "Y (mm)", "Çap (mm)", "Slot boyu", "Açı"),
                          ((item.x, item.y, item.diameter, item.length, item.angle) for item in board.holes),
                          lambda: (5., 5., 3.2, 0., 0))
        tabs.addTab(self.holes, "Kaplamasız delikler")
        self.pours = Rows(("Net adı", "Katman", "Köşeler (X Y | X Y)", "Termal açıklık (mm)", "Köprü (mm)"),
                          ((item.net, item.layer, point_text(item.points, " | "), item.thermal_gap, item.spoke_width)
                           for item in board.pours), self.new_pour)
        pour_help = QLabel("Termal açıklığı 0 mm girerseniz pad doğrudan dolguya bağlanır.")
        self.pours.layout().insertWidget(0, pour_help)
        tabs.addTab(self.pours, "Bakır dolgular")
        self.silk = Rows(("Yazı", "X (mm)", "Y (mm)", "Yükseklik", "Açı", "Katman"),
                         ((item.text, item.x, item.y, item.size, item.rotation, item.layer) for item in board.silk),
                         lambda: ("PCB", 8., 8., 1.2, 0, "F.SilkS"))
        tabs.addTab(self.silk, "Baskı yazıları")
        self.rules = Rows(("Net adı / kalıp", "En az yol genişliği (mm)", "Açıklık (mm)"),
                          ((item.net, item.width, item.clearance) for item in board.net_rules), self.new_rule)
        rule_help = QLabel("Tam ad tek nete uygulanır. SPI_* gibi sonu yıldızlı kalıplar net grubuna uygulanır; daha uzun önek ve tam ad önceliklidir.")
        rule_help.setWordWrap(True)
        self.rules.layout().insertWidget(0, rule_help)
        tabs.addTab(self.rules, "Net kuralları")
        self.pairs = Rows(("Net +", "Net −", "En az aralık (mm)", "Uzunluk toleransı (mm)", "Hedef uzunluk (mm)"),
                         ((pair.positive, pair.negative, pair.spacing, pair.skew, pair.target) for pair in board.differential_pairs),
                         self.new_pair)
        lengths = net_track_lengths(board)
        pair_help = QLabel("Yol uzunluğu kart düzlemindeki bakır yolun toplamıdır. Hedefi 0 girerseniz çiftin uzunluk farkı denetlenir.")
        pair_help.setWordWrap(True)
        self.pairs.layout().insertWidget(0, pair_help)
        summary = QComboBox()
        summary.setAccessibleName("Net yol uzunlukları")
        for name in sorted(lengths):
            summary.addItem(f"{name} · {lengths[name]:.3f} mm")
        if summary.count():
            self.pairs.layout().insertWidget(1, summary)
        tabs.addTab(self.pairs, "Diferansiyel çiftler")
        self.keepouts = Rows(("Bakır katmanları", "Bileşen", "Köşeler (X Y | X Y)"),
                             ((", ".join(item.layers), "Evet" if item.components else "Hayır",
                               point_text(item.points, " | ")) for item in board.keepouts), self.new_keepout)
        keepout_help = QLabel("Katmanları virgülle ayırın (F.Cu, B.Cu). Yalnız bileşenleri engellemek için "
                              "bakır katmanlarını boş bırakıp Bileşen sütununa Evet yazın.")
        keepout_help.setWordWrap(True)
        self.keepouts.layout().insertWidget(0, keepout_help)
        tabs.addTab(self.keepouts, "Yasak bölgeler")
        fab_tab = QWidget()
        fab_layout = QFormLayout(fab_tab)
        self.limits = {}
        for name, label in (
            ("track_width", "En az yol genişliği"),
            ("clearance", "En az bakır açıklığı"),
            ("drill", "En küçük delik çapı"),
            ("annular", "En az pad ve via halka genişliği"),
            ("edge", "En az kart kenarı ve bakır açıklığı"),
        ):
            field = QDoubleSpinBox()
            field.setDecimals(6)
            field.setRange(0., 9999.)
            field.setSingleStep(.05)
            field.setSuffix(" mm")
            field.setValue(getattr(board.manufacturing, name))
            self.limits[name] = field
            fab_layout.addRow(label, field)
        tabs.addTab(fab_tab, "Üretim sınırları")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def choose_net(self, title):
        if not self.board.nets:
            QMessageBox.information(self, title, "Netleri almak için PCB’yi şemadan güncelleyin.")
            return None
        names = [net.name for net in self.board.nets]
        name, ok = QInputDialog.getItem(self, title, "Net", names, names.index("GND") if "GND" in names else 0, False)
        return name if ok else None

    def new_pour(self):
        if name := self.choose_net("Bakır dolgu ekle"):
            layer, ok = QInputDialog.getItem(self, "Dolgu katmanı", "Bakır katmanı", list(LAYERS), len(LAYERS) - 1, False)
            if ok:
                return name, layer, "", 0., .3
        return None

    def new_rule(self):
        name, ok = QInputDialog.getText(self, "Net kuralı ekle", "Net adı veya kalıp (örn. SPI_*):")
        name = name.strip()
        return (name, .3, .2) if ok and name else None

    def new_keepout(self):
        width, height = self.board.width, self.board.height
        points = ((width / 4, height / 4), (width / 2, height / 4),
                  (width / 2, height / 2), (width / 4, height / 2))
        return ", ".join(LAYERS), "Hayır", point_text(points, " | ")

    def new_pair(self):
        if positive := self.choose_net("Pozitif neti seç"):
            names = [net.name for net in self.board.nets if net.name != positive]
            if names:
                negative, ok = QInputDialog.getItem(self, "Negatif neti seç", "Net", names, 0, False)
                if ok:
                    return positive, negative, .2, .5, 0.
        return None

    def accept(self):
        try:
            outline = points_from_text(self.outline.toPlainText())
            width = max((x for x, _ in outline), default=self.board.width)
            height = max((y for _, y in outline), default=self.board.height)
            rectangle = ((0., 0.), (width, 0.), (width, height), (0., height))
            holes = tuple(MechanicalHole(decimal(x), decimal(y), decimal(diameter), decimal(length), int(angle))
                          for x, y, diameter, length, angle in self.holes.values())
            pours = tuple(CopperPour(net, layer, points_from_text(vertices) or outline or rectangle,
                                     decimal(gap), decimal(spoke))
                          for net, layer, vertices, gap, spoke in self.pours.values())
            silk = tuple(SilkText(value, decimal(x), decimal(y), decimal(size), int(rotation), layer)
                         for value, x, y, size, rotation, layer in self.silk.values())
            rules = tuple(NetRule(net, decimal(width), decimal(clearance)) for net, width, clearance in self.rules.values())
            pairs = tuple(DifferentialPair(positive, negative, decimal(spacing), decimal(skew), decimal(target))
                          for positive, negative, spacing, skew, target in self.pairs.values())
            keepouts = []
            for layers, components, vertices in self.keepouts.values():
                if components.lower() not in ("evet", "hayır"):
                    raise ValueError("Yasak bölgede Bileşen sütunu için Evet veya Hayır girin.")
                keepouts.append(Keepout(points_from_text(vertices), tuple(part.strip() for part in layers.split(",") if part.strip()),
                                        components.lower() == "evet"))
            limits = ManufacturingRules(**{name: field.value() for name, field in self.limits.items()})
            candidate = replace(self.board, outline=outline, width=width, height=height,
                                holes=holes, pours=pours, silk=silk, net_rules=rules,
                                keepouts=tuple(keepouts), manufacturing=limits,
                                layer_count=2, differential_pairs=pairs)
            validate_board(candidate)
        except ValueError as error:
            QMessageBox.warning(self, "Kart ayarları geçersiz", str(error))
            return
        self.result_board = candidate
        super().accept()
