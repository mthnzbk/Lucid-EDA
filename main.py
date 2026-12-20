import ctypes
import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

import devre_atolyesi
from devre_atolyesi.window import MainWindow


def _resolve_app_icon() -> Path:
    assets_dir = Path(devre_atolyesi.__file__).resolve().parent / "assets"
    ico = assets_dir / "app.ico"
    return ico if ico.is_file() else assets_dir / "app.png"


def main() -> int:
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DevreAtolyesi.App")
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Devre Atölyesi")
    icon = QIcon(str(_resolve_app_icon()))
    app.setWindowIcon(icon)
    window = MainWindow()
    window.setWindowIcon(icon)
    if len(sys.argv) == 2:
        window.open_path(Path(sys.argv[1]))
    else:
        QTimer.singleShot(0, lambda: window.recovery.offer(quiet=True))
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
