import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

import lucid_eda
from lucid_eda.i18n import install_language, retranslate_widget_tree, set_display_unit
from lucid_eda.ui_preferences import default_preferences_folder, load_preferences
from lucid_eda.window import MainWindow


def _resolve_app_icon() -> Path:
    assets_dir = Path(lucid_eda.__file__).resolve().parent / "assets"
    ico = assets_dir / "app.ico"
    return ico if ico.is_file() else assets_dir / "app.png"


def main() -> int:
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Lucid EDA")
    prefs = load_preferences(default_preferences_folder())
    install_language(app, prefs.get("language", "en"))
    set_display_unit(prefs.get("unit", "mm"))
    icon = QIcon(str(_resolve_app_icon()))
    app.setWindowIcon(icon)
    window = MainWindow()
    retranslate_widget_tree(window, prefs.get("language", "en"))
    window.setWindowIcon(icon)
    if len(sys.argv) == 2:
        window.open_path(Path(sys.argv[1]))
    else:
        QTimer.singleShot(0, lambda: window.recovery.offer(quiet=True))
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
