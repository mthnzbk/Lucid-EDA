import plistlib
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtWidgets import QInputDialog, QMessageBox

from . import project

METADATA = "__recovery__"


class Recovery:
    def __init__(self, folder: Path, window):
        self.folder = folder
        self.window = window
        self.path = folder / f"{uuid4().hex}.devre"
        self.lock = None
        self.timer = QTimer(window)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.flush)

    def queue(self):
        if not self.timer.isActive():
            self.timer.start(850)

    @staticmethod
    def lock_for(path):
        lock = QLockFile(str(path.with_suffix(".lock")))
        lock.setStaleLockTime(0)
        return lock

    def flush(self):
        self.timer.stop()
        window = self.window
        if not window.is_dirty():
            return False
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            if self.lock is None:
                lock = self.lock_for(self.path)
                if not lock.tryLock(0):
                    raise OSError("Kurtarma dosyası kilitlenemedi.")
                self.lock = lock
            metadata = plistlib.dumps(
                {"title": window.title, "path": str(window.path or "")}, fmt=plistlib.FMT_BINARY,
            )
            current = window.project
            project.save(self.path, replace(current, sections={**current.sections, METADATA: metadata}))
            return True
        except (OSError, ValueError):
            window.statusBar().showMessage("Otomatik kurtarma kopyası yazılamadı.", 5000)
            return False

    def clear(self):
        self.timer.stop()
        if self.lock is not None:
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                self.window.statusBar().showMessage("Kurtarma kopyası kaldırılamadı.", 5000)
                return
            self.lock.unlock()
            self.lock = None

    def offer(self, quiet=False):
        candidates = {}
        for path in self.folder.glob("*.devre"):
            if path == self.path:
                continue
            lock = self.lock_for(path)
            if not lock.tryLock(0):
                continue
            try:
                restored = project.load(path)
                metadata = plistlib.loads(restored.sections.pop(METADATA), fmt=plistlib.FMT_BINARY)
                title, source = metadata["title"], metadata["path"]
                if not isinstance(title, str) or not isinstance(source, str):
                    continue
                label = f"{title} · {path.stem[:8]}"
                candidates[label] = path, restored, title, Path(source) if source else None
            except (OSError, ValueError, KeyError, TypeError, plistlib.InvalidFileException):
                continue
            finally:
                lock.unlock()
        if not candidates:
            if not quiet:
                self.window.statusBar().showMessage("Kurtarılacak proje bulunamadı.", 3500)
            return
        selected, ok = QInputDialog.getItem(
            self.window, "Projeyi kurtar", "Kurtarılacak çalışma", list(candidates), editable=False,
        )
        if not ok or not self.window.confirm_discard():
            return
        path, restored, title, source = candidates[selected]
        lock = self.lock_for(path)
        if not lock.tryLock(0):
            QMessageBox.warning(self.window, "Proje kurtarılamadı", "Kurtarma dosyası kullanımda.")
            return
        try:
            if not path.exists():
                return
            self.window.install_project(restored, title, source)
            self.window.structure_dirty = True
            self.window.refresh()
            if self.flush():
                path.unlink(missing_ok=True)
        except OSError:
            self.window.statusBar().showMessage("Önceki kurtarma kopyası kaldırılamadı.", 5000)
        finally:
            lock.unlock()
