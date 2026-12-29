"""Display-unit helpers (mm / in) and sidebar board-shape controls for the PCB editor."""

from PySide6.QtWidgets import QComboBox, QPushButton

from ..i18n import current_unit, mm_to_unit, unit_suffix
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
    combo = getattr(editor, "board_shape", None)
    if combo is None:
        return
    shape = detect_board_shape(editor.board)
    idx = combo.findData(shape)
    if idx >= 0:
        combo.blockSignals(True)
        combo.setCurrentIndex(idx)
        combo.blockSignals(False)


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
