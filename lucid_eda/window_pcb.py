from pathlib import Path

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QInputDialog, QMessageBox, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from .pcb.assignment_dialog import FootprintDialog
from .pcb.connectivity import board_from_schematic, physical_parts, resolve_footprint, schematic_changes
from .pcb.fabrication import write_fabrication
from .pcb.footprint_editor import FootprintLibraryDialog
from .pcb.footprint_library import footprints_bytes
from .pcb.model import board_bytes
from .schematic.network import build_network

class WindowPcbMixin:
    def build_pcb_menu(self, pcb_menu):
        pcb_menu.addAction("PCB kılıfı ve pad eşlemesi…", self.assign_footprint)
        pcb_menu.addAction("Kılıf kütüphanesi ve KiCad içe aktarma…", self.edit_footprint_library)
        pcb_menu.addAction("Şemadan güncelle", self.sync_pcb)
        pcb_menu.addAction("Seçili parçayı 3B görünümde aç", self.focus_selected_3d)
        pcb_menu.addAction("Kart sınırı, bakır ve üretim ayarları…", self.edit_board_settings)
        pcb_menu.addAction("Kart şekli seç (Dikdörtgen / Daire / Çokgen)…", self.choose_board_shape)
        pcb_menu.addAction("Kart sınırını DXF / SVG'den içe aktar…", self.import_board_outline)
        pcb_menu.addAction("Diferansiyel çift paralel yönlendir…", self.route_differential_pair)
        pcb_menu.addAction("Diferansiyel çift uzunluğunu eşle…", self.tune_differential_pair)
        pcb_menu.addAction("Pad-yol gözyaşı (Teardrop) ekle", self.apply_pcb_teardrops)
        pcb_menu.addAction("Üretim ZIP’i dışa aktar…", self.export_pcb)
        pcb_menu.addAction("Panelize ve Üretici Paketi (JLCPCB / PCBWay)…", lambda: self.export_manufacturer_pack(0))
        pcb_menu.addAction("Çoklu Tasarım Paneli (Multi-Design)…", lambda: self.export_manufacturer_pack(1))
        pcb_menu.addAction("Gerber ve delik önizlemesi…", self.open_cam_viewer)

    def switch_design_tab(self, index):
        self.undo_group.setActiveStack(self.scene.history if index == 0 else self.pcb.history if index == 1 else None)
        self.refresh_counts()

    def assign_footprint(self):
        item = self.selected_component()
        if item is None:
            self.statusBar().showMessage("Şemada PCB kılıfı atanacak bir bileşen seçin.", 5000)
            return
        component = item.component
        pages = self.live_pages()
        network = build_network(pages, self.project.module_pages)
        match = self.find_physical_part(network, component.ref)
        if match is None:
            network = build_network(pages, self.project.module_pages, self.sheet_name)
            match = self.find_physical_part(network, component.ref)
        if match is None:
            self.statusBar().showMessage("Seçilen öğeye PCB kılıfı atanamaz.", 4000)
            return
        assignments = self.project.footprints
        assigned = assignments.get(match.assignment_key)
        dialog = FootprintDialog(self, match, assigned, self.custom_footprints)
        if not dialog.exec() or dialog.assignment == assigned:
            return
        if dialog.assignment is None:
            assignments.pop(match.assignment_key, None)
        else:
            assignments[match.assignment_key] = dialog.assignment
        self.structure_dirty = True
        self.refresh()
        self.statusBar().showMessage("Kılıf eşlemesi kaydedildi. PCB’yi şemadan güncelleyin.", 5000)

    def edit_footprint_library(self):
        if self.footprints_error:
            QMessageBox.warning(self, "Kılıf kütüphanesi açılamadı", self.footprints_error)
            return
        used = {assignment[0] for assignment in self.project.footprints.values()}
        dialog = FootprintLibraryDialog(self, self.custom_footprints, used_ids=used)
        if dialog.exec() and dialog.custom_footprints != self.custom_footprints:
            self.custom_footprints = dialog.custom_footprints
            self.pcb.custom_footprints = self.custom_footprints
            self.project.sections["pcb_footprints"] = footprints_bytes(self.custom_footprints)
            self.structure_dirty = True
            self.refresh()

    def on_pcb_footprint_changed(self, part_id, fp_key):
        part_on_board = next((p for p in self.pcb.board.parts if p.id == part_id), None)
        if part_on_board is None:
            return
        match = next((p for p in physical_parts(self.pcb_network(), self.project.active_variant) if p.key == part_id), None)
        if match is not None:
            self.project.footprints[match.assignment_key] = (fp_key, dict(part_on_board.pin_mapping))
            self.structure_dirty = True
            self.refresh()

    def edit_board_settings(self):
        from .pcb.settings_dialog import BoardSettingsDialog

        if self.pcb_error:
            QMessageBox.warning(self, "PCB bölümü açılamadı", self.pcb_error)
            return
        self.tabs.setCurrentWidget(self.pcb)
        dialog = BoardSettingsDialog(self, self.pcb.board)
        if dialog.exec():
            self.pcb.commit(dialog.result_board, "Kart ve üretim ayarlarını değiştir")

    def import_board_outline(self):
        from .pcb.outline_import import apply_imported_outline, import_outline_dxf, import_outline_svg

        name, _ = QFileDialog.getOpenFileName(
            self, "Kart sınırı içe aktar", "", "DXF / SVG (*.dxf *.svg);;Tüm dosyalar (*)",
        )
        if not name:
            return
        path = Path(name)
        try:
            poly = import_outline_dxf(path) if path.suffix.lower() == ".dxf" else import_outline_svg(path)
            updated = apply_imported_outline(self.pcb.board, poly)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Kart sınırı içe aktarılamadı", str(error))
            return
        self.tabs.setCurrentWidget(self.pcb)
        if self.pcb.commit(updated, "Kart sınırını DXF/SVG'den içe aktar"):
            self.pcb.hint(f"Kart sınırı güncellendi ({len(poly)} köşe).")

    def route_differential_pair(self):
        from .pcb.pcb_pro_ops import route_diff_pair_parallel

        board = self.pcb.board
        pairs = {f"{pair.positive} / {pair.negative}": pair for pair in board.differential_pairs}
        if not pairs:
            self.statusBar().showMessage("Önce kart ayarlarında bir diferansiyel çift tanımlayın.", 5000)
            return
        name, ok = QInputDialog.getItem(self, "Paralel diferansiyel yönlendirme", "Diferansiyel çift", list(pairs), 0, False)
        if not ok:
            return
        try:
            routed = route_diff_pair_parallel(board, pairs[name], layer=self.pcb.view.layer)
        except ValueError as error:
            QMessageBox.warning(self, "Paralel yönlendirme yapılamadı", str(error))
            return
        self.tabs.setCurrentWidget(self.pcb)
        if self.pcb.commit(routed, "Diferansiyel çifti paralel yönlendir"):
            self.pcb.hint("Diferansiyel çift paralel olarak yönlendirildi.")

    def tune_differential_pair(self):
        from .pcb.length_tuning import tune_pair

        board = self.pcb.board
        pairs = {f"{pair.positive} / {pair.negative}": pair for pair in board.differential_pairs}
        if not pairs:
            self.statusBar().showMessage("Önce kart ayarlarında bir diferansiyel çift tanımlayın.", 5000)
            return
        name, ok = QInputDialog.getItem(self, "Yol uzunluğu eşleme", "Diferansiyel çift", list(pairs), 0, False)
        if not ok:
            return
        try:
            tuned = tune_pair(board, pairs[name])
        except ValueError as error:
            QMessageBox.warning(self, "Uzunluk eşlenemedi", str(error))
            return
        self.tabs.setCurrentWidget(self.pcb)
        if self.pcb.commit(tuned, "Diferansiyel yol uzunluğunu eşle"):
            self.pcb.hint("Diferansiyel yol uzunlukları eşlendi.")
        else:
            self.pcb.hint("Yol uzunlukları zaten tolerans içinde.")

    def find_physical_part(self, network, ref):
        return next((part for part in physical_parts(network)
                     if any(network.origins[path] == self.sheet_name and unit == ref for path, unit in part.locations)), None)

    def pcb_network(self):
        self.apply_value()
        self.refresh_module_interfaces()
        return build_network(self.live_pages(), self.project.module_pages)

    def updated_board(self, network=None, *, upgrade_pin_mapping=False):
        if self.pcb_error:
            raise ValueError(self.pcb_error)
        if network is None:
            network = self.pcb_network()
        board, missing = board_from_schematic(network, self.pcb.board, variant=self.project.active_variant,
                                              assignments=self.project.footprints, custom_footprints=self.custom_footprints,
                                              upgrade_pin_mapping=upgrade_pin_mapping)
        if missing:
            details = "\n".join(missing[:10])
            if len(missing) > 10:
                details += f"\n… {len(missing) - 10} bileşen daha"
            raise ValueError(details)
        return board

    def sync_pcb(self):
        try:
            board = self.updated_board(upgrade_pin_mapping=True)
        except ValueError as error:
            QMessageBox.warning(self, "PCB güncellenemedi", str(error))
            return
        previous = self.pcb.board
        changes = schematic_changes(previous, board)
        if any(changes) and not self.confirm_pcb_sync(changes):
            return
        self.pcb.set_board(board, reset_history=False)
        self.tabs.setCurrentWidget(self.pcb)
        removed = len(previous.tracks) + len(previous.vias) - len(board.tracks) - len(board.vias)
        message = f"{len(board.parts)} kılıf ve {len(board.nets)} bağlantı ağı güncel."
        if removed:
            message += f" Değişen netlerdeki {removed} yol/via kaldırıldı."
        self.pcb.hint(message)

    def confirm_pcb_sync(self, changes):
        dialog = QDialog(self)
        dialog.setWindowTitle("Şemadan PCB'ye aktarılacak değişiklikler")
        dialog.resize(700, 440)
        layout = QVBoxLayout(dialog)
        details = QTreeWidget()
        details.setHeaderHidden(True)
        for label, rows in zip(("Bileşenler ve kılıflar", "Pad bağlantıları", "Kaldırılacak yollar ve vialar"), changes):
            group = QTreeWidgetItem(details, [f"{label} ({len(rows)})"])
            for row in rows:
                QTreeWidgetItem(group, [row])
        details.expandAll()
        layout.addWidget(details)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        apply = buttons.button(QDialogButtonBox.StandardButton.Apply)
        apply.setText("PCB'ye uygula")
        apply.clicked.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        return dialog.exec() == QDialog.DialogCode.Accepted

    def probe_pcb_pin(self, endpoint):
        network = self.pcb_network()
        placed = {part.id: part for part in self.pcb.board.parts}
        targets = []
        for part in physical_parts(network, self.project.active_variant):
            if part.key not in placed or not any(network.origins[path] == self.sheet_name and ref == endpoint.ref
                                                 for path, ref in part.locations):
                continue
            on_board = placed[part.key]
            mapping = dict(on_board.pin_mapping)
            if mapping:
                if endpoint.pin in mapping:
                    targets.append((part.ref, part.key, mapping[endpoint.pin]))
                continue
            try:
                footprint, mapping = resolve_footprint(part, self.project.footprints, self.custom_footprints)
            except ValueError:
                continue
            if footprint == on_board.footprint and endpoint.pin in mapping:
                targets.append((part.ref, part.key, mapping[endpoint.pin]))
        if not targets:
            self.statusBar().showMessage("Bu pin için kartta eşleşen pad bulunamadı. Şemadan güncellemeyi deneyin.", 5000)
            return
        index = 0
        if len(targets) > 1:
            labels = [f"{ref} / Pad {pad}" for ref, _, pad in targets]
            chosen, ok = QInputDialog.getItem(self, "PCB'de örnek seç", "Bu şema pininin karttaki karşılığı", labels, 0, False)
            if not ok:
                return
            index = labels.index(chosen)
        _, part_id, pad = targets[index]
        self.tabs.setCurrentWidget(self.pcb)
        self.pcb.focus_pad(part_id, pad)

    def focus_selected_3d(self):
        part = self.pcb.selected_part
        if part is None:
            self.statusBar().showMessage("3B görünümde odaklanmak için PCB'de bir parça seçin.", 5000)
            return
        self.tabs.setCurrentWidget(self.preview3d)
        self.preview3d.focus_part(part.id)

    def open_cam_viewer(self):
        from .pcb.cam_viewer import show_cam_viewer

        show_cam_viewer(self)

    def pcb_changed(self, board):
        self.project.sections["pcb"] = board_bytes(board)
        self.preview3d.set_board(board)
        self.refresh_counts()

    def preview_changed(self, payload):
        self.project.sections["preview3d"] = payload
        self.structure_dirty = True
        self.refresh()

    def export_pcb(self):
        try:
            network = self.pcb_network()
            if self.updated_board(network) != self.pcb.board:
                raise ValueError("Şema veya kılıf eşlemesi değişmiş. Önce PCB’yi şemadan güncelleyin.")
        except ValueError as error:
            QMessageBox.warning(self, "Üretim çıktısı alınamadı", str(error))
            return
        suggested = str(self.path.with_suffix(".zip")) if self.path else "baski-devre.zip"
        name, _ = QFileDialog.getSaveFileName(self, "Üretim dosyalarını kaydet", suggested, "Üretim arşivi (*.zip)")
        if not name:
            return
        path = Path(name)
        if path.suffix.lower() != ".zip":
            path = path.with_suffix(".zip")
            if path.exists() and QMessageBox.question(self, "Arşivi değiştir", f"{path.name} üzerine yazılsın mı?") != QMessageBox.StandardButton.Yes:
                return
        try:
            write_fabrication(path, self.pcb.board, network=network, variant=self.project.active_variant)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Üretim çıktısı alınamadı", str(error))
            return
        self.statusBar().showMessage(f"Üretim arşivi kaydedildi · {path.name}", 5000)

    def apply_pcb_teardrops(self):
        from .pcb.pcb_pro_ops import apply_teardrops

        if self.pcb_error:
            QMessageBox.warning(self, "PCB bölümü açılamadı", self.pcb_error)
            return
        updated, added = apply_teardrops(self.pcb.board)
        self.tabs.setCurrentWidget(self.pcb)
        if added and self.pcb.commit(updated, "Pad-yol gözyaşı (Teardrop) ekle"):
            self.pcb.hint(f"{added} pad-yol birleşimine teardrop eklendi.")
        else:
            self.pcb.hint("Eklenecek yeni teardrop bulunamadı.")

    def choose_board_shape(self):
        from .pcb.board_shapes import BoardShapeDialog

        if self.pcb_error:
            QMessageBox.warning(self, "PCB bölümü açılamadı", self.pcb_error)
            return
        self.tabs.setCurrentWidget(self.pcb)
        dlg = BoardShapeDialog(self, self.pcb.board)
        if dlg.exec():
            if self.pcb.commit(dlg.result_board(), "Kart şeklini değiştir"):
                self.pcb.hint("Kart şekli güncellendi.")

    def export_manufacturer_pack(self, initial_tab: int = 0):
        from .pcb.panel_dialog import ManufacturerPackDialog
        from .pcb.panelize import write_manufacturer_pack, write_multi_design_pack

        try:
            network = self.pcb_network()
            if self.updated_board(network) != self.pcb.board:
                raise ValueError("Şema veya kılıf eşlemesi değişmiş. Önce PCB’yi şemadan güncelleyin.")
        except ValueError as error:
            QMessageBox.warning(self, "Üretici paketi oluşturulamadı", str(error))
            return
        dlg = ManufacturerPackDialog(self, self.pcb.board, initial_tab=initial_tab)
        if not dlg.exec():
            return
        if dlg.preview_requested:
            try:
                panel = dlg.build_preview_board()
            except ValueError as error:
                QMessageBox.warning(self, "Panel oluşturulamadı", str(error))
                return
            self.tabs.setCurrentWidget(self.pcb)
            if self.pcb.commit(panel, "Panel önizlemesi"):
                self.pcb.view.fit()
                self.pcb.hint("Panel PCB görünümüne yüklendi (geri almak için Ctrl+Z).")
            return
        vendor = dlg.vendor.currentData()
        suggested = str(self.path.with_name(f"{self.path.stem}-{vendor}.zip")) if self.path else f"baski-devre-{vendor}.zip"
        name, _ = QFileDialog.getSaveFileName(self, "Üretici Paketi ZIP kaydet", suggested, "Üretim arşivi (*.zip)")
        if not name:
            return
        path = Path(name)
        if path.suffix.lower() != ".zip":
            path = path.with_suffix(".zip")
        try:
            if dlg.is_multi_design():
                info = write_multi_design_pack(
                    path, [b for _, b in dlg.designs], vendor=vendor,
                    spacing=dlg.spacing_mm(), method=dlg.multi_method.currentData(), rail_width=dlg.rail_mm(),
                )
                msg = f"{vendor.upper()} çoklu tasarım paketi kaydedildi ({info['designs']} kart, {info['files']} dosya)."
            else:
                info = write_manufacturer_pack(
                    path, self.pcb.board, network=network, variant=self.project.active_variant,
                    vendor=vendor, cols=dlg.cols.value(), rows=dlg.rows.value(),
                    spacing=dlg.spacing_mm(), method=dlg.method.currentData(), rail_width=dlg.rail_mm(),
                )
                msg = f"{vendor.upper()} paketi kaydedildi ({info['cols']}×{info['rows']} panel, {info['files']} dosya)."
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Üretici paketi oluşturulamadı", str(error))
            return
        self.statusBar().showMessage(msg, 6000)

