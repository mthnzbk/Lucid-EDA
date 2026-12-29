import json
from pathlib import Path

from PySide6.QtCore import QLocale, QStandardPaths
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QKeySequenceEdit, QPushButton, QVBoxLayout,
)

SHORTCUT_LABELS = (
    ("wire", "Kablo çiz (W)"),
    ("net", "Net etiketi (N)"),
    ("quick_add", "Hızlı bileşen ekle (A)"),
    ("elbow", "Kablo dirseğini çevir (Space)"),
    ("rotate", "Döndür (R)"),
    ("fit", "Tümünü sığdır (F)"),
    ("delete", "Seçimi sil (Delete)"),
    ("select", "Seçim aracına dön (Esc)"),
)

DEFAULT_SHORTCUTS = {
    "wire": "W",
    "net": "N",
    "quick_add": "A",
    "elbow": "Space",
    "rotate": "R",
    "fit": "F",
    "delete": "Delete",
    "select": "Esc",
}

DARK_QSS = """
QWidget { background-color: #1e2228; color: #e2e6ec; }
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox, QListWidget, QTreeWidget {
    background-color: #262b33; color: #e2e6ec; border: 1px solid #3c434f;
}
QPushButton { background-color: #2d333d; color: #e2e6ec; border: 1px solid #444c5a; padding: 4px 10px; }
QPushButton:hover { background-color: #394250; }
QMenuBar, QMenu { background-color: #23272e; color: #e2e6ec; }
QMenu::item:selected { background-color: #3b6ea5; }
"""

LIGHT_QSS = """
QWidget { background-color: #f7f8fa; color: #1d2228; }
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox, QListWidget, QTreeWidget {
    background-color: #ffffff; color: #1d2228; border: 1px solid #cbd2dc;
}
QPushButton { background-color: #eef1f5; color: #1d2228; border: 1px solid #c2cad6; padding: 4px 10px; }
QPushButton:hover { background-color: #e1e6ee; }
"""


from .i18n import DEFAULT_LANGUAGE, DEFAULT_UNIT, SUPPORTED_LANGUAGES, SUPPORTED_UNITS

def default_preferences_folder() -> Path:
    folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    return Path(folder) if folder else Path.home() / ".lucid_eda"


def _prefs_file(folder: Path | None) -> Path | None:
    return (folder / "tercihler.json") if folder is not None else None


def detect_initial_language() -> str:
    sys_locale = QLocale.system().name().lower()
    return "tr" if sys_locale.startswith("tr") else DEFAULT_LANGUAGE


def load_preferences(folder: Path | None) -> dict:
    base = {
        "theme": "varsayilan",
        "language": detect_initial_language(),
        "unit": DEFAULT_UNIT,
        "shortcuts": dict(DEFAULT_SHORTCUTS),
    }
    path = _prefs_file(folder)
    if path is None or not path.is_file():
        return base
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            if data.get("theme") in {"varsayilan", "koyu", "acik"}:
                base["theme"] = data["theme"]
            if data.get("language") in {"en", "tr"}:
                base["language"] = data["language"]
            if data.get("unit") in {"mm", "in"}:
                base["unit"] = data["unit"]
            if isinstance(data.get("shortcuts"), dict):
                for k in DEFAULT_SHORTCUTS:
                    if isinstance(data["shortcuts"].get(k), str) and data["shortcuts"][k].strip():
                        base["shortcuts"][k] = data["shortcuts"][k].strip()
    except (OSError, ValueError, TypeError):
        pass
    return base


def save_preferences(folder: Path | None, prefs: dict) -> None:
    path = _prefs_file(folder)
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def apply_theme(target, theme: str) -> None:
    if theme == "koyu":
        target.setStyleSheet(DARK_QSS)
    elif theme == "acik":
        target.setStyleSheet(LIGHT_QSS)
    else:
        target.setStyleSheet("")


def apply_shortcut_map(window, shortcuts: dict[str, str]) -> None:
    keys = [k for k, _ in SHORTCUT_LABELS]
    for shortcut, key in zip(getattr(window, "editor_shortcuts", ()), keys):
        seq = shortcuts.get(key, DEFAULT_SHORTCUTS[key])
        if seq:
            shortcut.setKey(QKeySequence(seq))


class PreferencesDialog(QDialog):
    def __init__(self, parent, prefs: dict):
        super().__init__(parent)
        self.setWindowTitle("Görünüm ve Kısayollar")
        self.resize(420, 400)
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.theme = QComboBox()
        self.theme.addItem("Varsayılan (Sistem stili)", "varsayilan")
        self.theme.addItem("Koyu çalışma modu", "koyu")
        self.theme.addItem("Açık çalışma modu", "acik")
        idx = self.theme.findData(prefs.get("theme", "varsayilan"))
        if idx >= 0:
            self.theme.setCurrentIndex(idx)
        form.addRow("Görünüm teması", self.theme)

        self.language = QComboBox()
        for code, label in SUPPORTED_LANGUAGES:
            self.language.addItem(label, code)
        lang_idx = self.language.findData(prefs.get("language", DEFAULT_LANGUAGE))
        if lang_idx >= 0:
            self.language.setCurrentIndex(lang_idx)
        form.addRow("Dil / Language", self.language)

        self.unit = QComboBox()
        for code, label in SUPPORTED_UNITS:
            self.unit.addItem(label, code)
        unit_idx = self.unit.findData(prefs.get("unit", DEFAULT_UNIT))
        if unit_idx >= 0:
            self.unit.setCurrentIndex(unit_idx)
        form.addRow("Ölçü birimi / Unit", self.unit)

        self.edits: dict[str, QKeySequenceEdit] = {}
        cur_sc = prefs.get("shortcuts", DEFAULT_SHORTCUTS)
        for key, label in SHORTCUT_LABELS:
            edit = QKeySequenceEdit(QKeySequence(cur_sc.get(key, DEFAULT_SHORTCUTS[key])))
            self.edits[key] = edit
            form.addRow(label, edit)
        layout.addLayout(form)

        row = QHBoxLayout()
        reset_btn = QPushButton("Varsayılana Sıfırla")
        reset_btn.clicked.connect(self._reset_defaults)
        row.addWidget(reset_btn)
        row.addStretch()
        layout.addLayout(row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _reset_defaults(self):
        self.theme.setCurrentIndex(0)
        for key, edit in self.edits.items():
            edit.setKeySequence(QKeySequence(DEFAULT_SHORTCUTS[key]))

    def result_preferences(self) -> dict:
        return {
            "theme": self.theme.currentData(),
            "language": self.language.currentData() or DEFAULT_LANGUAGE,
            "unit": self.unit.currentData() or DEFAULT_UNIT,
            "shortcuts": {
                key: (edit.keySequence().toString() or DEFAULT_SHORTCUTS[key])
                for key, edit in self.edits.items()
            },
        }
