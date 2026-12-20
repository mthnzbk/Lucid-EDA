import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .window import MainWindow


def main() -> int:
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Devre Atölyesi")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("assets") / "app.png")))
    window = MainWindow()
    if len(sys.argv) == 2:
        window.open_path(Path(sys.argv[1]))
    else:
        QTimer.singleShot(0, lambda: window.recovery.offer(quiet=True))
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
