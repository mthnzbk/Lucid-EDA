import json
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
                self, "Proje aç", "", "Lucid EDA Projesi (*.lcde);;Tüm dosyalar (*)",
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
        self.record_recent_project(path)
        return True

    def _recent_file(self):
        return self.data_folder / "son_projeler.json"

    def load_recent_projects(self):
        try:
            data = json.loads(self._recent_file().read_text(encoding="utf-8"))
            return [str(p) for p in data if isinstance(p, str)][:8]
        except (OSError, ValueError, TypeError):
            return []

    def record_recent_project(self, path: Path):
        target = str(project_file.native_path(path))
        items = [p for p in self.load_recent_projects() if p != target]
        items.insert(0, target)
        try:
            self._recent_file().parent.mkdir(parents=True, exist_ok=True)
            self._recent_file().write_text(json.dumps(items[:8], ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass
        self.refresh_recent_menu()

    def refresh_recent_menu(self):
        if not hasattr(self, "recent_menu"):
            return
        self.recent_menu.clear()
        items = [p for p in self.load_recent_projects() if Path(p).is_file()]
        if not items:
            empty = self.recent_menu.addAction("(Henüz proje yok)")
            empty.setEnabled(False)
            return
        for item in items:
            p = Path(item)
            self.recent_menu.addAction(p.name, lambda _=False, target=p: self.open_recent_project(target))

    def open_recent_project(self, path: Path):
        if self.confirm_discard():
            self.open_path(path)

    def open_help(self, topic: str = ""):
        from .help_dialog import HelpDialog
        HelpDialog(self, initial_topic=topic).exec()

    def open_template_dialog(self):
        from PySide6.QtWidgets import QInputDialog
        from .schematic.templates import PROJECT_TEMPLATES

        if not self.confirm_discard():
            return
        names = list(PROJECT_TEMPLATES)
        choice, ok = QInputDialog.getItem(self, "Şablondan yeni proje", "Başlangıç şablonu", names, 0, False)
        if not ok:
            return
        self.install_project(PROJECT_TEMPLATES[choice](), choice)

    def apply_saved_preferences(self):
        from PySide6.QtWidgets import QApplication
        from .i18n import install_language, retranslate_widget_tree, set_display_unit
        from .ui_preferences import apply_shortcut_map, apply_theme, load_preferences

        prefs = load_preferences(self.data_folder)
        apply_theme(self, prefs["theme"])
        apply_shortcut_map(self, prefs["shortcuts"])
        lang = install_language(QApplication.instance(), prefs.get("language", "en"))
        unit = set_display_unit(prefs.get("unit", "mm"))
        retranslate_widget_tree(self, lang)
        if hasattr(self, "apply_unit_preference"):
            self.apply_unit_preference(unit)
        self._sync_status_toggles()

    def open_preferences_dialog(self):
        from PySide6.QtWidgets import QApplication
        from .i18n import install_language, retranslate_widget_tree, set_display_unit
        from .ui_preferences import (
            PreferencesDialog, apply_shortcut_map, apply_theme, load_preferences, save_preferences,
        )

        prefs = load_preferences(self.data_folder)
        dlg = PreferencesDialog(self, prefs)
        if not dlg.exec():
            return
        updated = dlg.result_preferences()
        save_preferences(self.data_folder, updated)
        apply_theme(self, updated["theme"])
        apply_shortcut_map(self, updated["shortcuts"])
        lang = install_language(QApplication.instance(), updated.get("language", "en"))
        unit = set_display_unit(updated.get("unit", "mm"))
        retranslate_widget_tree(self, lang)
        if hasattr(self, "apply_unit_preference"):
            self.apply_unit_preference(unit)
        self._sync_status_toggles()

    def build_view_language_unit_menus(self, view_menu):
        from PySide6.QtGui import QActionGroup
        from .i18n import SUPPORTED_LANGUAGES, SUPPORTED_UNITS, current_language, current_unit

        view_menu.addSeparator()
        lang_menu = view_menu.addMenu("Dil / Language")
        lang_group = QActionGroup(lang_menu)
        for code, title in SUPPORTED_LANGUAGES:
            act = lang_menu.addAction(title, lambda _c=False, c=code: self.switch_language(c))
            act.setCheckable(True)
            act.setChecked(code == current_language())
            lang_group.addAction(act)
        unit_menu = view_menu.addMenu("Ölçü birimi / Unit")
        unit_group = QActionGroup(unit_menu)
        for code, title in SUPPORTED_UNITS:
            act = unit_menu.addAction(title, lambda _c=False, u=code: self.switch_unit(u))
            act.setCheckable(True)
            act.setChecked(code == current_unit())
            unit_group.addAction(act)

    def switch_language(self, lang: str):
        from PySide6.QtWidgets import QApplication
        from .i18n import install_language, retranslate_widget_tree
        from .ui_preferences import load_preferences, save_preferences

        prefs = load_preferences(self.data_folder)
        prefs["language"] = install_language(QApplication.instance(), lang)
        save_preferences(self.data_folder, prefs)
        retranslate_widget_tree(self, prefs["language"])
        self._sync_status_toggles()

    def switch_unit(self, unit: str):
        from .i18n import set_display_unit
        from .ui_preferences import load_preferences, save_preferences

        prefs = load_preferences(self.data_folder)
        prefs["unit"] = set_display_unit(unit)
        save_preferences(self.data_folder, prefs)
        self.apply_unit_preference(prefs["unit"])
        self._sync_status_toggles()

    def _sync_status_toggles(self):
        from .i18n import current_language, current_unit

        if hasattr(self, "lang_toggle_btn"):
            self.lang_toggle_btn.setText("TR" if current_language() == "tr" else "EN")
        if hasattr(self, "unit_toggle_btn"):
            self.unit_toggle_btn.setText(current_unit())

    def setup_status_toggles(self):
        from PySide6.QtWidgets import QPushButton
        from .i18n import current_language, current_unit

        self.lang_toggle_btn = QPushButton("TR" if current_language() == "tr" else "EN")
        self.lang_toggle_btn.setFlat(True)
        self.lang_toggle_btn.setToolTip("Dil / Language (EN / TR)")
        self.lang_toggle_btn.clicked.connect(lambda: self.switch_language("en" if current_language() == "tr" else "tr"))
        self.unit_toggle_btn = QPushButton(current_unit())
        self.unit_toggle_btn.setFlat(True)
        self.unit_toggle_btn.setToolTip("Ölçü birimi / Unit (mm / in)")
        self.unit_toggle_btn.clicked.connect(lambda: self.switch_unit("in" if current_unit() == "mm" else "mm"))
        self.statusBar().addPermanentWidget(self.lang_toggle_btn)
        self.statusBar().addPermanentWidget(self.unit_toggle_btn)

    def build_top_view_menu(self):
        view_menu = self.menuBar().addMenu("Görünüm")
        self.build_view_language_unit_menus(view_menu)
        view_menu.addSeparator()
        view_menu.addAction("Görünüm ve Kısayollar…", self.open_preferences_dialog)

    def apply_unit_preference(self, unit: str):
        from .pcb.unit_helpers import refresh_pcb_units

        refresh_pcb_units(self.pcb, unit)
        if hasattr(self, "refresh_counts"):
            self.refresh_counts()

    def update_schematic_coords(self, x_px: float, y_px: float):
        from .i18n import format_schematic_coords

        if hasattr(self, "coord_label"):
            self.coord_label.setText(format_schematic_coords(x_px, y_px))

    def save(self):
        if self.path is None or self.path.suffix.lower() != project_file.EXTENSION:
            return self.save_as()
        return self.write_project(self.path)

    def save_as(self):
        suggested = str(project_file.native_path(self.path)) if self.path else ""
        name, _ = QFileDialog.getSaveFileName(self, "Projeyi kaydet", suggested, "Lucid EDA Projesi (*.lcde)")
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
        self.record_recent_project(path)
        self.refresh()
        self.statusBar().showMessage("Proje kaydedildi.", 3500)
        return True

    def closeEvent(self, event):
        accepted = self.confirm_discard()
        if accepted:
            self.clear_recovery()
            self.release_clipboard()
        event.setAccepted(accepted)
