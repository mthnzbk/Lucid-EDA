"""Qt localization (i18n), widget-tree retranslation, and display unit helpers."""

from pathlib import Path

from PySide6.QtCore import QEvent, QLocale, QObject, QTranslator, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QComboBox, QDialog, QGroupBox, QLabel, QLineEdit, QMenu, QMenuBar, QTabWidget,
    QTableWidget, QTreeWidget, QWidget,
)

from .i18n_catalog import EN_TO_TR, TR_TO_EN

SUPPORTED_LANGUAGES = (
    ("en", "English"),
    ("tr", "Türkçe"),
)
DEFAULT_LANGUAGE = "en"

SUPPORTED_UNITS = (
    ("mm", "Millimeter (mm)"),
    ("in", "Inch (in)"),
)
DEFAULT_UNIT = "mm"
MM_PER_INCH = 25.4
SCHEMATIC_GRID_PX = 16.0
SCHEMATIC_GRID_MM = 2.54  # 100 mil standard schematic grid

_ACTIVE_TRANSLATOR: QTranslator | None = None
_ACTIVE_FILTER: QObject | None = None
_ACTIVE_LANGUAGE: str = DEFAULT_LANGUAGE
_ACTIVE_UNIT: str = DEFAULT_UNIT
_SRC_ROLE = Qt.ItemDataRole.UserRole + 77


class LucidTranslator(QTranslator):
    """QTranslator subclass backed by project translation tables and optional .qm files."""

    def __init__(self, lang: str = DEFAULT_LANGUAGE, parent=None):
        super().__init__(parent)
        self.lang = lang if lang in ("en", "tr") else DEFAULT_LANGUAGE

    def translate(self, context, sourceText, disambiguation=None, n=-1):
        if not sourceText:
            return ""
        return translate_text(sourceText, self.lang)


class _LanguageEventFilter(QObject):
    """Automatically retranslates dialogs and popup menus when shown."""

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Show and isinstance(watched, (QDialog, QMenu)):
            retranslate_widget_tree(watched, _ACTIVE_LANGUAGE)
        return super().eventFilter(watched, event)


def translations_dir() -> Path:
    return Path(__file__).resolve().parent / "translations"


def translate_text(text: str, lang: str | None = None) -> str:
    """Translate text into 'en' or 'tr', preserving whitespace and dynamic suffixes."""
    if not text:
        return text
    active = lang or _ACTIVE_LANGUAGE
    table = EN_TO_TR if active == "tr" else TR_TO_EN
    if text in table:
        return table[text]
    stripped = text.strip()
    if stripped in table:
        lead = text[:len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()):]
        return f"{lead}{table[stripped]}{trail}"
    for prefix_tr, prefix_en in (
        ("Pad Düzenle — ", "Edit Pad — "),
        ("Kılıf: ", "Footprint: "),
        ("Kılıf (varsayılan): ", "Footprint (default): "),
        ("Maske: ", "Mask: "),
        ("Adsız proje", "Untitled project"),
    ):
        if active == "en" and text.startswith(prefix_tr):
            return prefix_en + text[len(prefix_tr):]
        if active == "tr" and text.startswith(prefix_en):
            return prefix_tr + text[len(prefix_en):]
    return text


def tr(text: str, lang: str | None = None) -> str:
    return translate_text(text, lang)


def _prop_src(obj: QObject, prop: str, current: str) -> str:
    key = f"_i18n_{prop}"
    src = obj.property(key)
    if src is None:
        obj.setProperty(key, current)
        return current
    return str(src)


def retranslate_widget_tree(root: QObject | None, lang: str | None = None) -> None:
    """Retranslate a widget/menu hierarchy losslessly using stored canonical source strings."""
    if root is None:
        return
    active = lang or _ACTIVE_LANGUAGE

    if isinstance(root, QWidget) and root.windowTitle():
        root.setWindowTitle(translate_text(_prop_src(root, "wtitle", root.windowTitle()), active))

    if isinstance(root, QMenu):
        root.setTitle(translate_text(_prop_src(root, "mtitle", root.title()), active))

    if isinstance(root, QAction):
        if root.text():
            root.setText(translate_text(_prop_src(root, "atext", root.text()), active))
        if root.toolTip():
            root.setToolTip(translate_text(_prop_src(root, "atip", root.toolTip()), active))
        return

    if isinstance(root, (QAbstractButton, QLabel)):
        if root.text():
            root.setText(translate_text(_prop_src(root, "text", root.text()), active))
    elif isinstance(root, QLineEdit):
        if root.placeholderText():
            root.setPlaceholderText(translate_text(_prop_src(root, "ph", root.placeholderText()), active))
    elif isinstance(root, QGroupBox):
        if root.title():
            root.setTitle(translate_text(_prop_src(root, "title", root.title()), active))
    elif isinstance(root, QTabWidget):
        for i in range(root.count()):
            src = _prop_src(root, f"tab_{i}", root.tabText(i))
            root.setTabText(i, translate_text(src, active))
    elif isinstance(root, QComboBox):
        for i in range(root.count()):
            src = _prop_src(root, f"item_{i}", root.itemText(i))
            root.setItemText(i, translate_text(src, active))
    elif isinstance(root, QTableWidget):
        for col in range(root.columnCount()):
            hdr = root.horizontalHeaderItem(col)
            if hdr and hdr.text():
                src = hdr.data(_SRC_ROLE)
                if src is None:
                    src = hdr.text()
                    hdr.setData(_SRC_ROLE, src)
                hdr.setText(translate_text(str(src), active))
    elif isinstance(root, QTreeWidget):
        hdr = root.headerItem()
        if hdr and hdr.text(0):
            src = hdr.data(0, _SRC_ROLE)
            if src is None:
                src = hdr.text(0)
                hdr.setData(0, _SRC_ROLE, src)
            hdr.setText(0, translate_text(str(src), active))
        def _retranslate_tree_item(item):
            if item and item.text(0):
                src = item.data(0, _SRC_ROLE)
                if src is None:
                    src = item.text(0)
                    item.setData(0, _SRC_ROLE, src)
                item.setText(0, translate_text(str(src), active))
            for c_idx in range(item.childCount()):
                _retranslate_tree_item(item.child(c_idx))
        for i in range(root.topLevelItemCount()):
            _retranslate_tree_item(root.topLevelItem(i))

    if isinstance(root, (QMenu, QMenuBar, QWidget)):
        for act in root.actions():
            retranslate_widget_tree(act, active)
            if act.menu() is not None:
                retranslate_widget_tree(act.menu(), active)

    for child in root.children():
        if isinstance(child, (QWidget, QAction, QMenu)):
            retranslate_widget_tree(child, active)


def install_language(app: QApplication | None, lang: str = DEFAULT_LANGUAGE) -> str:
    """Install Qt translator and auto-retranslation filter on app for 'en' (default) or 'tr'."""
    global _ACTIVE_TRANSLATOR, _ACTIVE_FILTER, _ACTIVE_LANGUAGE
    chosen = lang if lang in ("en", "tr") else DEFAULT_LANGUAGE
    _ACTIVE_LANGUAGE = chosen
    if app is None:
        return chosen
    if _ACTIVE_TRANSLATOR is not None:
        app.removeTranslator(_ACTIVE_TRANSLATOR)
        _ACTIVE_TRANSLATOR = None
    locale_name = "tr_TR" if chosen == "tr" else "en_US"
    QLocale.setDefault(QLocale(locale_name))
    qm_path = translations_dir() / f"lucid_eda_{chosen}.qm"
    translator = QTranslator(app)
    if qm_path.is_file() and translator.load(str(qm_path)):
        _ACTIVE_TRANSLATOR = translator
    else:
        _ACTIVE_TRANSLATOR = LucidTranslator(chosen, app)
    app.installTranslator(_ACTIVE_TRANSLATOR)
    if _ACTIVE_FILTER is None:
        _ACTIVE_FILTER = _LanguageEventFilter(app)
        app.installEventFilter(_ACTIVE_FILTER)
    return chosen


def current_language() -> str:
    return _ACTIVE_LANGUAGE


def set_display_unit(unit: str) -> str:
    global _ACTIVE_UNIT
    _ACTIVE_UNIT = "in" if unit == "in" else "mm"
    return _ACTIVE_UNIT


def current_unit() -> str:
    return _ACTIVE_UNIT


def mm_to_unit(value_mm: float, unit: str | None = None) -> float:
    u = unit or _ACTIVE_UNIT
    return value_mm / MM_PER_INCH if u == "in" else value_mm


def unit_to_mm(value: float, unit: str | None = None) -> float:
    u = unit or _ACTIVE_UNIT
    return value * MM_PER_INCH if u == "in" else value


def unit_suffix(unit: str | None = None) -> str:
    return " in" if (unit or _ACTIVE_UNIT) == "in" else " mm"


def format_length(value_mm: float, unit: str | None = None) -> str:
    u = unit or _ACTIVE_UNIT
    if u == "in":
        return f"{value_mm / MM_PER_INCH:.4f} in"
    return f"{value_mm:.2f} mm"


def schematic_px_to_mm(px: float) -> float:
    return (px / SCHEMATIC_GRID_PX) * SCHEMATIC_GRID_MM


def format_schematic_coords(x_px: float, y_px: float, unit: str | None = None) -> str:
    return format_pcb_coords(schematic_px_to_mm(x_px), schematic_px_to_mm(y_px), unit)


def format_pcb_coords(x_mm: float, y_mm: float, unit: str | None = None) -> str:
    u = unit or _ACTIVE_UNIT
    if u == "in":
        return f"X: {x_mm / MM_PER_INCH:.3f} in, Y: {y_mm / MM_PER_INCH:.3f} in"
    return f"X: {x_mm:.2f} mm, Y: {y_mm:.2f} mm"
