"""Display-unit helpers (mm / in) and sidebar board-shape controls for the PCB editor."""

from dataclasses import replace

from PySide6.QtWidgets import QComboBox, QPushButton

from ..i18n import current_unit, mm_to_unit, unit_suffix, unit_to_mm
from .board_shapes import BOARD_SHAPES, apply_board_shape, detect_board_shape

GRID_STEPS_MM = (0.25, 0.5, 1.0)


def refresh_pcb_units(editor, unit: str | None = None) -> None:
    """Update PCB editor spinboxes and grid labels to display mm or inches."""
    u = unit or current_unit()
    suf = unit_suffix(u)
    decimals = 4 if u == "in" else 2

    if hasattr(editor, "grid"):
        for idx, step_mm in enumerate(GRID_STEPS_MM):
            if idx < editor.grid.count():
                label = f"{mm_to_unit(step_mm, u):.3f} in" if u == "in" else f"{step_mm:g} mm".replace(".", ",")
                editor.grid.setItemText(idx, label)

    for box_name in ("track_width", "width", "height", "hole_diameter", "slot_length"):
        box = getattr(editor, box_name, None)
        if box is None:
            continue
        prev_suffix = box.suffix()
        prev_unit = "in" if "in" in prev_suffix else "mm"
        val_mm = box.value() * 25.4 if prev_unit == "in" else box.value()
        box.blockSignals(True)
        box.setDecimals(decimals)
        box.setSuffix(suf)
        box.setValue(mm_to_unit(val_mm, u))
        box.blockSignals(False)


def setup_board_shape_controls(editor, form, layout) -> None:
    """Add board-shape combo and interactive outline draw button to the PCB inspector."""
    editor.board_shape = QComboBox()
    for key, label in BOARD_SHAPES:
        editor.board_shape.addItem(label, key)
    editor.board_shape.currentIndexChanged.connect(lambda _: _apply_sidebar_shape(editor))
    form.addRow("Kart şekli", editor.board_shape)

    editor.draw_outline_btn = QPushButton("Sınır Çiz [O]")
    editor.draw_outline_btn.setCheckable(True)
    editor.draw_outline_btn.clicked.connect(lambda: editor.set_mode("outline"))
    layout.addWidget(editor.draw_outline_btn)
    if hasattr(editor, "mode_buttons"):
        editor.mode_buttons["outline"] = editor.draw_outline_btn


def sync_board_shape_combo(editor) -> None:
    u = current_unit()
    for box, val in ((editor.width, editor.board.width), (editor.height, editor.board.height)):
        box.blockSignals(True)
        box.setValue(mm_to_unit(val, u))
        box.blockSignals(False)
    for control in (editor.width, editor.height, editor.apply_outline):
        control.setEnabled(not editor.board.sub_outlines)
    combo = getattr(editor, "board_shape", None)
    if combo is None:
        return
    shape = detect_board_shape(editor.board)
    idx = combo.findData(shape)
    if idx >= 0:
        combo.blockSignals(True)
        combo.setCurrentIndex(idx)
        combo.blockSignals(False)


def resize_board_outline(editor) -> None:
    """Resize the board while preserving its active shape (circle stays true circle)."""
    u = current_unit()
    w_mm = round(unit_to_mm(editor.width.value(), u), 3)
    h_mm = round(unit_to_mm(editor.height.value(), u), 3)
    board = editor.board
    shape = detect_board_shape(board)
    if shape == "rectangle":
        updated = replace(board, width=w_mm, height=h_mm, outline=())
    elif shape == "polygon" and board.outline and board.width > 0 and board.height > 0:
        sx, sy = w_mm / board.width, h_mm / board.height
        scaled = tuple((round(x * sx, 3), round(y * sy, 3)) for x, y in board.outline)
        updated = replace(board, width=w_mm, height=h_mm, outline=scaled)
    else:
        updated = apply_board_shape(board, shape, width=w_mm, height=h_mm)
    editor.commit(updated, "PCB kart sınırını düzenle")


def _apply_sidebar_shape(editor) -> None:
    combo = getattr(editor, "board_shape", None)
    if combo is None:
        return
    key = combo.currentData()
    if key == "polygon":
        editor.set_mode("outline")
        editor.hint("Çokgen sınırı için köşelere tıklayın; başlangıç noktasına veya sağ tuşa tıklayınca kapanır.")
        return
    try:
        updated = apply_board_shape(editor.board, key)
    except ValueError as err:
        editor.hint(str(err))
        return
    editor.commit(updated, f"Kart şekli: {combo.currentText()}")
