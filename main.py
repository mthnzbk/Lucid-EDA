import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from devre_atolyesi.window import MainWindow


def main() -> int:
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Devre Atölyesi")
    icon_path = Path(__file__).resolve().parent / "devre_atolyesi" / "assets" / "app.png"
    app.setWindowIcon(QIcon(str(icon_path)))
    window = MainWindow()
    if len(sys.argv) == 2:
        window.open_path(Path(sys.argv[1]))
    else:
        QTimer.singleShot(0, lambda: window.recovery.offer(quiet=True))
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
