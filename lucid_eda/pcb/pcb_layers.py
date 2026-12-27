from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QGridLayout, QLabel, QVBoxLayout, QWidget


DEFAULT_LAYER_VIS = {
    "F.Cu": True,
    "B.Cu": True,
    "F.SilkS": True,
    "B.SilkS": True,
    "pours": True,
    "keepouts": True,
    "pad_numbers": True,
    "airwires": True,
}

LAYER_LABELS = (
    ("F.Cu", "Üst bakır (F.Cu)"),
    ("B.Cu", "Alt bakır (B.Cu)"),
    ("F.SilkS", "Üst baskı (F.SilkS)"),
    ("B.SilkS", "Alt baskı (B.SilkS)"),
    ("pours", "Bakır dolgular"),
    ("keepouts", "Yasak bölgeler"),
    ("pad_numbers", "Pad numaraları"),
    ("airwires", "Bağlantı hatları"),
)


class LayerVisibilityPanel(QWidget):
    changed = Signal()

    def __init__(self, state: dict[str, bool], parent=None):
        super().__init__(parent)
        self.state = state
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 4, 2, 4)
        layout.addWidget(QLabel("Görünür katmanlar"))
        grid = QGridLayout()
        grid.setSpacing(4)
        self.checks = {}
        for idx, (key, title) in enumerate(LAYER_LABELS):
            cb = QCheckBox(title)
            cb.setChecked(self.state.get(key, True))
            cb.toggled.connect(lambda checked, k=key: self._toggle(k, checked))
            grid.addWidget(cb, idx // 2, idx % 2)
            self.checks[key] = cb
        layout.addLayout(grid)

    def _toggle(self, key: str, checked: bool):
        self.state[key] = checked
        self.changed.emit()
