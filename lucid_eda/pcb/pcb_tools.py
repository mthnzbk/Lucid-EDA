from dataclasses import replace

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from .footprint_families import recommended_footprints
from .footprints import FOOTPRINTS
from .model import CopperPour, PadRef


def align_pcb_parts(board, part_ids, mode):
    selected = [p for p in board.parts if p.id in part_ids]
    if len(selected) < 2:
        return board
    coords = {}
    if mode == "left":
        target = min(p.x for p in selected)
        coords = {p.id: (target, p.y) for p in selected}
    elif mode == "right":
        target = max(p.x for p in selected)
        coords = {p.id: (target, p.y) for p in selected}
    elif mode == "top":
        target = min(p.y for p in selected)
        coords = {p.id: (p.x, target) for p in selected}
    elif mode == "bottom":
        target = max(p.y for p in selected)
        coords = {p.id: (p.x, target) for p in selected}
    elif mode == "h_dist" and len(selected) >= 3:
        ordered = sorted(selected, key=lambda p: p.x)
        x0, x1 = ordered[0].x, ordered[-1].x
        step = (x1 - x0) / (len(ordered) - 1)
        coords = {p.id: (round(x0 + i * step, 2), p.y) for i, p in enumerate(ordered)}
    elif mode == "v_dist" and len(selected) >= 3:
        ordered = sorted(selected, key=lambda p: p.y)
        y0, y1 = ordered[0].y, ordered[-1].y
        step = (y1 - y0) / (len(ordered) - 1)
        coords = {p.id: (p.x, round(y0 + i * step, 2)) for i, p in enumerate(ordered)}
    if not coords:
        return board
    parts = tuple(replace(p, x=coords[p.id][0], y=coords[p.id][1]) if p.id in coords else p for p in board.parts)
    return replace(board, parts=parts)


def toggle_gnd_pour(board, layer):
    margin = max(0.5, board.manufacturing.edge)
    pts = (
        (margin, margin),
        (board.width - margin, margin),
        (board.width - margin, board.height - margin),
        (margin, board.height - margin),
    )
    existing = [p for p in board.pours if p.net == "GND" and p.layer == layer]
    if existing:
        pours = tuple(p for p in board.pours if not (p.net == "GND" and p.layer == layer))
        return replace(board, pours=pours), False
    pour = CopperPour("GND", layer, pts, thermal_gap=0.35, spoke_width=0.3)
    return replace(board, pours=(*board.pours, pour)), True


def swap_part_footprint(board, part_id, fp_key, custom_footprints):
    fp = custom_footprints.get(fp_key) or FOOTPRINTS.get(fp_key)
    part = next((p for p in board.parts if p.id == part_id), None)
    if fp is None or part is None:
        return None
    old_pads = part.footprint.pads
    new_nums = {p.number for p in fp.pads}
    remap = {}
    if len(old_pads) == len(fp.pads):
        remap = {op.number: np.number for op, np in zip(old_pads, fp.pads)}
    mapping = dict(part.pin_mapping)
    if mapping and not all(v in new_nums for v in mapping.values()):
        if remap:
            mapping = {k: remap.get(v, v) for k, v in mapping.items()}
        elif len(mapping) <= len(fp.pads):
            mapping = {k: np.number for k, np in zip(mapping, fp.pads)}
    parts = tuple(
        replace(p, footprint=fp, pin_mapping=tuple(mapping.items())) if p.id == part_id else p
        for p in board.parts
    )
    nets = board.nets
    if remap and any(k != v for k, v in remap.items()):
        nets = tuple(
            replace(
                net,
                pads=tuple(
                    PadRef(ref.part, remap.get(ref.number, ref.number)) if ref.part == part_id else ref
                    for ref in net.pads
                ),
            )
            for net in board.nets
        )
    return replace(board, parts=parts, nets=nets)


class PcbPartToolsPanel(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(4)

        self.part_label = QLabel("Kılıf değiştir (bileşen seçin)")
        self.part_label.setWordWrap(True)
        layout.addWidget(self.part_label)

        self.fp_search = QLineEdit()
        self.fp_search.setPlaceholderText("Kılıf ara…")
        self.fp_search.textChanged.connect(self._populate_combo)
        layout.addWidget(self.fp_search)

        self.family_only = QCheckBox("Bileşene uygun kılıfları öncelikle göster")
        self.family_only.setChecked(True)
        self.family_only.toggled.connect(self._populate_combo)
        layout.addWidget(self.family_only)

        fp_row = QHBoxLayout()
        self.footprint_combo = QComboBox()
        self.footprint_combo.setMinimumContentsLength(10)
        self.apply_fp = QPushButton("Uygula")
        self.apply_fp.clicked.connect(lambda: self.editor.change_selected_footprint(self.footprint_combo.currentData()))
        fp_row.addWidget(self.footprint_combo, 1)
        fp_row.addWidget(self.apply_fp)
        layout.addLayout(fp_row)

        self.pad_edit_btn = QPushButton("Pad şekli / kalınlığı düzenle…")
        self.pad_edit_btn.clicked.connect(lambda: self.editor.edit_selected_pad(None, getattr(self, "_selected_pad_number", None)))
        layout.addWidget(self.pad_edit_btn)

        pad_shape_row = QHBoxLayout()
        self.pad_shape_buttons = []
        for label, shape_key in (("Daire", "circle"), ("Kare", "square"), ("Altıgen", "hexagon"), ("Dikdörtgen", "rect"), ("Oval", "oval")):
            btn = QPushButton(label)
            btn.clicked.connect(lambda _c=False, s=shape_key: self.apply_single_pad_shape(s))
            pad_shape_row.addWidget(btn)
            self.pad_shape_buttons.append(btn)
        layout.addLayout(pad_shape_row)

        align_row = QHBoxLayout()
        self.align_buttons = []
        for label, mode in (("Sol", "left"), ("Sağ", "right"), ("Üst", "top"), ("Alt", "bottom"), ("Yatay", "h_dist"), ("Dikey", "v_dist")):
            btn = QPushButton(label)
            btn.setMaximumWidth(46)
            btn.clicked.connect(lambda _=False, m=mode: self.editor.align_selected_parts(m))
            align_row.addWidget(btn)
            self.align_buttons.append(btn)
        layout.addLayout(align_row)

        self.gnd_pour_btn = QPushButton("Hızlı GND bakır dökümü (F.Cu/B.Cu)")
        self.gnd_pour_btn.clicked.connect(self.editor.toggle_quick_gnd_pour)
        layout.addWidget(self.gnd_pour_btn)

        self.teardrop_btn = QPushButton("Pad-yol gözyaşı (Teardrop) ekle")
        self.teardrop_btn.clicked.connect(self._apply_teardrops)
        layout.addWidget(self.teardrop_btn)

        silk_row = QHBoxLayout()
        text_btn = QPushButton("Yazı [T]")
        text_btn.clicked.connect(self.editor.add_silk_text)
        img_btn = QPushButton("SVG/PNG…")
        img_btn.clicked.connect(self.editor.import_silk_image)
        silk_row.addWidget(text_btn)
        silk_row.addWidget(img_btn)
        layout.addLayout(silk_row)
        self.refresh(None, ())

    def refresh(self, part, multi_ids, selected_pad=None):
        self._current_part = part
        self._selected_pad_number = selected_pad.number if selected_pad is not None else None
        count = len(multi_ids)
        for btn in self.align_buttons:
            btn.setEnabled(count >= 2)
        self.footprint_combo.setEnabled(part is not None)
        self.fp_search.setEnabled(part is not None)
        self.family_only.setEnabled(part is not None)
        self.apply_fp.setEnabled(part is not None)
        self.pad_edit_btn.setEnabled(part is not None)
        for btn in self.pad_shape_buttons:
            btn.setEnabled(selected_pad is not None)
        if part is None:
            self.part_label.setText("Kılıf değiştir (Shift+tık: çoklu seçim)")
            self.footprint_combo.clear()
            return
        if selected_pad is not None:
            self.part_label.setText(f"Seçili Pad: {part.ref}.{selected_pad.number} ({selected_pad.shape})")
        else:
            self.part_label.setText(f"{part.ref} · {part.footprint.name}" + (f" (+{count - 1})" if count > 1 else ""))
        self._populate_combo()

    def apply_single_pad_shape(self, shape: str):
        part = getattr(self, "_current_part", None)
        pad_num = getattr(self, "_selected_pad_number", None)
        if part is None or pad_num is None:
            return
        pad = next((p for p in part.footprint.pads if p.number == pad_num), None)
        if pad is None:
            return
        from .pad_dialog import update_part_pad
        w = max(pad.width, pad.diameter, 0.4)
        h = w if shape in {"circle", "square", "hexagon"} else max(pad.height, pad.diameter, 0.4)
        new_pad = replace(pad, shape=shape, width=w, height=h, diameter=min(w, h), radius=0.0)
        updated = update_part_pad(self.editor.board, part.id, pad.number, new_pad, apply_all=False)
        if updated is not None and self.editor.commit(updated, f"Pad {part.ref}.{pad.number} biçimi: {shape}"):
            self.editor.view.selection = ("pad", (part.id, pad.number))
            updated_part = next((p for p in self.editor.board.parts if p.id == part.id), part)
            updated_pad = next((p for p in updated_part.footprint.pads if p.number == pad.number), new_pad)
            self.refresh(updated_part, {part.id}, selected_pad=updated_pad)
            self.editor.view.viewport().update()

    def _populate_combo(self):
        part = getattr(self, "_current_part", None)
        if part is None:
            return
        query = self.fp_search.text().casefold().strip()
        all_fps = {**FOOTPRINTS, **self.editor.custom_footprints}
        pad_n = len(part.footprint.pads)
        rec, others = recommended_footprints(
            getattr(part, "kind", ""), pad_n, all_fps, ref=part.ref, current_name=part.footprint.name,
        )
        show_others = (not self.family_only.isChecked()) or bool(query) or (not rec)
        self.footprint_combo.blockSignals(True)
        self.footprint_combo.clear()
        current_idx = -1
        for key in rec:
            fp = all_fps[key]
            if query and query not in fp.name.casefold() and query not in key.casefold():
                continue
            self.footprint_combo.addItem(f"★ {fp.name} ({len(fp.pads)} pad)", key)
            if fp.name == part.footprint.name:
                current_idx = self.footprint_combo.count() - 1
        if show_others:
            rec_set = set(rec)
            rest = sorted(
                (k for k in all_fps if k not in rec_set),
                key=lambda k: (len(all_fps[k].pads) != pad_n, all_fps[k].name),
            )
            for key in rest:
                fp = all_fps[key]
                if query and query not in fp.name.casefold() and query not in key.casefold():
                    continue
                self.footprint_combo.addItem(f"{fp.name} ({len(fp.pads)} pad)", key)
                if fp.name == part.footprint.name:
                    current_idx = self.footprint_combo.count() - 1
        elif current_idx < 0:
            for key, fp in all_fps.items():
                if fp.name == part.footprint.name:
                    self.footprint_combo.insertItem(0, f"{fp.name} ({len(fp.pads)} pad)", key)
                    current_idx = 0
                    break
        if current_idx >= 0:
            self.footprint_combo.setCurrentIndex(current_idx)
        self.footprint_combo.blockSignals(False)

    def _apply_teardrops(self):
        from .pcb.pcb_pro_ops import apply_teardrops

        updated, added = apply_teardrops(self.editor.board)
        if added and self.editor.commit(updated, "Pad-yol gözyaşı (Teardrop) ekle"):
            self.editor.hint(f"{added} pad-yol birleşimine teardrop eklendi.")
        else:
            self.editor.hint("Eklenecek yeni teardrop bulunamadı.")
