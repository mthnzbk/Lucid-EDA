from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QTimer
from PySide6.QtWidgets import QFileDialog, QMessageBox

from . import project as project_file
from .pcb.example import uno_pcb_example
from .pcb.footprint_library import load_footprints
from .pcb.model import Board, load_board
from .project import PRIMARY_SHEET, Project
from .schematic.demo import pwm_example

class WindowProjectMixin:
    def install_project(self, project: Project, title: str, path: Path | None = None):
        self.clear_recovery()
        old_scenes = list(self.sheet_scenes.values()) or [self.scene]
        for scene in old_scenes:
            self.undo_group.removeStack(scene.history)
            if scene in self.sheet_scenes.values():
                scene.history.indexChanged.disconnect(self.refresh)
        self.sheet_scenes.clear()
        self.path, self.title = path, title
        self.project = project
        self.pcb_error = ""
        self.footprints_error = ""
        try:
            self.custom_footprints = load_footprints(project.sections.get("pcb_footprints", b""))
        except ValueError as error:
            self.custom_footprints = {}
            self.footprints_error = str(error)
        try:
            board = load_board(project.sections.get("pcb", b""))
        except ValueError as error:
            board = Board()
            self.pcb_error = str(error)
        with QSignalBlocker(self.pcb.history):
            self.pcb.custom_footprints = self.custom_footprints
            self.pcb.set_board(board)
        self.preview3d.set_board(board)
        preview_error = ""
        try:
            self.preview3d.load_preview_state(project.sections.get("preview3d", b""))
        except ValueError as error:
            self.preview3d.load_preview_state(b"")
            preview_error = str(error)
        self.tabs.setTabEnabled(1, not self.pcb_error)
        self.tabs.setTabEnabled(2, not self.pcb_error)
        renumbered = project_file.normalize_references(project.pages())
        self.structure_dirty = bool(renumbered)
        for name, schematic in project.pages().items():
            self.add_sheet_scene(name, schematic)
        self.sheet_name = PRIMARY_SHEET
        self.refresh_sheet_picker()
        self.show_sheet(PRIMARY_SHEET)
        if renumbered:
            self.statusBar().showMessage(f"{renumbered} yinelenen bileşen referansı yeniden numaralandırıldı.", 7000)
        if self.pcb_error:
            self.statusBar().showMessage(f"PCB bölümü açılamadı · {self.pcb_error}", 8000)
        elif self.footprints_error:
            self.statusBar().showMessage(f"Kılıf kütüphanesi açılamadı · {self.footprints_error}", 8000)
        elif preview_error:
            self.statusBar().showMessage(f"3B model verileri açılamadı · {preview_error}", 8000)
        if not self.isVisible():
            QTimer.singleShot(0, self.view.show_all)
        for scene in old_scenes:
            scene.deleteLater()

    def confirm_discard(self):
        self.apply_value()
        self.scene.commit_edit("Taşıma")
        if not self.is_dirty():
            return True
        options = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self, "Kaydedilmemiş değişiklikler", "Projedeki değişiklikler kaydedilsin mi?",
            options.Save | options.Discard | options.Cancel, options.Save,
        )
        return answer == options.Discard or (answer == options.Save and self.save())

    def new(self):
        if self.confirm_discard():
            self.install_project(Project(), "Adsız proje")

    def open_example(self, title, build):
        if self.confirm_discard():
            self.install_project(Project(build()), title)

    def open_pcb_example(self, title="Uno R3 · hazır PCB yerleşimi", build=uno_pcb_example):
        if self.confirm_discard():
            self.install_project(build(), title)
            self.tabs.setCurrentWidget(self.pcb)

    def open_dialog(self):
        if self.confirm_discard():
            name, _ = QFileDialog.getOpenFileName(
                self, "Proje aç", "", "Devre Atölyesi Projesi (*.devre);;Tüm dosyalar (*)",
            )
            if name:
                self.open_path(Path(name))

    def open_path(self, path: Path):
        try:
            project = project_file.load(path)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Proje açılamadı", str(error))
            return False
        self.install_project(project, project_file.native_path(path).stem, path)
        return True

    def save(self):
        if self.path is None or self.path.suffix.lower() != project_file.EXTENSION:
            return self.save_as()
        return self.write_project(self.path)

    def save_as(self):
        suggested = str(project_file.native_path(self.path)) if self.path else ""
        name, _ = QFileDialog.getSaveFileName(self, "Projeyi kaydet", suggested, "Devre Atölyesi Projesi (*.devre)")
        if not name:
            return False
        path = project_file.native_path(Path(name))
        if path != Path(name) and path.exists() and QMessageBox.question(
            self, "Dosyayı değiştir", f"{path.name} zaten var. Üzerine yazılsın mı?",
        ) != QMessageBox.StandardButton.Yes:
            return False
        return self.write_project(path)

    def write_project(self, path: Path):
        self.apply_value()
        self.scene.commit_edit("Taşıma")
        self.refresh_module_interfaces()
        try:
            project_file.save(path, self.project)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Proje kaydedilemedi", str(error))
            return False
        self.path, self.title = path, path.stem
        self.structure_dirty = False
        self.pcb.history.setClean()
        for scene in self.sheet_scenes.values():
            scene.history.setClean()
        self.clear_recovery()
        self.refresh()
        self.statusBar().showMessage("Proje kaydedildi.", 3500)
        return True

    def closeEvent(self, event):
        accepted = self.confirm_discard()
        if accepted:
            self.clear_recovery()
            self.release_clipboard()
        event.setAccepted(accepted)
