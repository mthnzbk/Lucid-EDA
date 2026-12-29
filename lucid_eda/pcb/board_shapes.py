"""Parametric PCB board outline generators, shape detector, and selection dialog."""

from dataclasses import replace
from math import cos, pi, sin

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QSpinBox, QVBoxLayout, QWidget,
)

from ..i18n import current_unit, mm_to_unit, unit_suffix, unit_to_mm
from .model import Board, validate_board

BOARD_SHAPES = (
    ("rectangle", "Dikdörtgen"),
    ("circle", "Daire"),
    ("hexagon", "Altıgen"),
    ("octagon", "Sekizgen"),
    ("triangle", "Üçgen"),
    ("l_shape", "L Şekli"),
    ("t_shape", "T Şekli"),
    ("u_shape", "U Şekli"),
    ("polygon", "Çokgen (Özel)"),
)


def regular_polygon_outline(
    width: float, height: float, sides: int, start_angle_deg: float = -90.0,
) -> tuple[tuple[float, float], ...]:
    """Return a closed polygon outline inscribed in [0, width] x [0, height]."""
    if sides < 3:
        raise ValueError("Çokgen en az 3 kenarlı olmalıdır.")
    if width <= 0 or height <= 0:
        raise ValueError("Kart boyutları pozitif olmalıdır.")
    cx, cy = width / 2.0, height / 2.0
    rx, ry = width / 2.0, height / 2.0
    start = start_angle_deg * pi / 180.0
    return tuple(
        (round(cx + rx * cos(start + 2.0 * pi * i / sides), 3),
         round(cy + ry * sin(start + 2.0 * pi * i / sides), 3))
        for i in range(sides)
    )


def make_board_outline(
    shape: str, width: float, height: float, sides: int = 5, angle_deg: float = 0.0,
) -> tuple[tuple[float, float], ...]:
    """Generate outline points for rectangle, circle, hexagon, octagon, triangle, L/T/U, or polygon."""
    w, h = round(width, 3), round(height, 3)
    if shape == "rectangle":
        return ((0.0, 0.0), (w, 0.0), (w, h), (0.0, h))
    if shape == "circle":
        d = min(width, height)
        cx, cy = width / 2.0, height / 2.0
        r = d / 2.0
        start = angle_deg * pi / 180.0
        return tuple(
            (round(cx + r * cos(start + 2.0 * pi * i / 48), 3),
             round(cy + r * sin(start + 2.0 * pi * i / 48), 3))
            for i in range(48)
        )
    if shape == "hexagon":
        return regular_polygon_outline(width, height, 6, angle_deg)
    if shape == "octagon":
        return regular_polygon_outline(width, height, 8, 22.5 + angle_deg)
    if shape == "triangle":
        return regular_polygon_outline(width, height, 3, -90.0 + angle_deg)
    if shape == "l_shape":
        return (
            (0.0, 0.0), (round(w * 0.45, 3), 0.0), (round(w * 0.45, 3), round(h * 0.55, 3)),
            (w, round(h * 0.55, 3)), (w, h), (0.0, h),
        )
    if shape == "t_shape":
        return (
            (0.0, 0.0), (w, 0.0), (w, round(h * 0.38, 3)), (round(w * 0.68, 3), round(h * 0.38, 3)),
            (round(w * 0.68, 3), h), (round(w * 0.32, 3), h), (round(w * 0.32, 3), round(h * 0.38, 3)), (0.0, round(h * 0.38, 3)),
        )
    if shape == "u_shape":
        return (
            (0.0, 0.0), (round(w * 0.3, 3), 0.0), (round(w * 0.3, 3), round(h * 0.6, 3)),
            (round(w * 0.7, 3), round(h * 0.6, 3)), (round(w * 0.7, 3), 0.0), (w, 0.0), (w, h), (0.0, h),
        )
    if shape == "polygon":
        return regular_polygon_outline(width, height, max(3, int(sides)), -90.0 + angle_deg)
    raise ValueError(f"Bilinmeyen kart şekli: {shape}")


def detect_board_shape(board: Board) -> str:
    """Infer the preset shape key from a Board's current outline polygon."""
    pts = board.outline
    if not pts:
        return "rectangle"
    n = len(pts)
    orthogonal = all(abs(a[0] - b[0]) < 1e-3 or abs(a[1] - b[1]) < 1e-3 for a, b in zip(pts, (*pts[1:], pts[0])))
    if n == 4 and orthogonal:
        return "rectangle"
    if n >= 24:
        return "circle"
    if n == 3:
        return "triangle"
    if n == 6:
        return "l_shape" if orthogonal else "hexagon"
    if n == 8:
        if orthogonal:
            min_y = min(y for _, y in pts)
            top_pts = [p for p in pts if abs(p[1] - min_y) < 1e-3]
            return "u_shape" if len(top_pts) >= 4 else "t_shape"
        return "octagon"
    return "polygon"


def apply_board_shape(
    board: Board, shape: str, sides: int = 5, width: float | None = None, height: float | None = None, angle_deg: float = 0.0,
) -> Board:
    """Apply a parametric outline shape (and optional dimensions) to an existing Board."""
    w = round(float(width if width is not None else board.width), 3)
    h = round(float(height if height is not None else board.height), 3)
    if shape == "circle":
        if width is None and height is None:
            d = round(min(board.width, board.height), 3)
        elif abs(w - board.width) > 1e-3 and abs(h - board.height) <= 1e-3:
            d = w
        elif abs(h - board.height) > 1e-3 and abs(w - board.width) <= 1e-3:
            d = h
        else:
            d = round(min(w, h), 3)
        w = h = d
    outline = make_board_outline(shape, w, h, sides=sides, angle_deg=angle_deg)
    updated = replace(board, width=w, height=h, outline=outline)
    validate_board(updated)
    return updated


class _ShapePreview(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(150)
        self.points: tuple[tuple[float, float], ...] = ()

    def set_points(self, points: tuple[tuple[float, float], ...]):
        self.points = points
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#182026"))
        if len(self.points) < 3:
            return
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        bw = max(1e-3, max(xs) - min(xs))
        bh = max(1e-3, max(ys) - min(ys))
        scale = min((self.width() - 32) / bw, (self.height() - 24) / bh)
        ox = (self.width() - bw * scale) / 2.0 - min(xs) * scale
        oy = (self.height() - bh * scale) / 2.0 - min(ys) * scale
        poly = QPolygonF([QPointF(ox + x * scale, oy + y * scale) for x, y in self.points])
        painter.setPen(QPen(QColor("#e8c547"), 2))
        painter.setBrush(QColor("#1e5b3a"))
        painter.drawPolygon(poly)


class BoardShapeDialog(QDialog):
    """Dialog for picking a parametric PCB board outline shape."""

    def __init__(self, parent, board: Board):
        super().__init__(parent)
        self.board = board
        self.unit = current_unit()
        self.setWindowTitle("Kart şekli seç (Dikdörtgen / Daire / Çokgen)")
        self.resize(400, 380)
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.shape = QComboBox()
        for key, label in BOARD_SHAPES:
            self.shape.addItem(label, key)
        detected = detect_board_shape(board)
        idx = self.shape.findData(detected)
        if idx >= 0:
            self.shape.setCurrentIndex(idx)

        suf = unit_suffix(self.unit)
        decimals = 4 if self.unit == "in" else 2
        self.width_box = QDoubleSpinBox()
        self.width_box.setDecimals(decimals)
        self.width_box.setRange(mm_to_unit(5.0, self.unit), mm_to_unit(1000.0, self.unit))
        self.width_box.setSuffix(suf)
        self.width_box.setValue(mm_to_unit(board.width, self.unit))

        self.height_box = QDoubleSpinBox()
        self.height_box.setDecimals(decimals)
        self.height_box.setRange(mm_to_unit(5.0, self.unit), mm_to_unit(1000.0, self.unit))
        self.height_box.setSuffix(suf)
        self.height_box.setValue(mm_to_unit(board.height, self.unit))

        self.sides = QSpinBox()
        self.sides.setRange(3, 64)
        self.sides.setValue(max(3, len(board.outline)) if detected == "polygon" else 5)

        self.angle = QDoubleSpinBox()
        self.angle.setDecimals(1)
        self.angle.setRange(-180.0, 180.0)
        self.angle.setSuffix("°")

        form.addRow("Kart şekli", self.shape)
        form.addRow("Genişlik", self.width_box)
        form.addRow("Yükseklik", self.height_box)
        form.addRow("Kenar sayısı", self.sides)
        form.addRow("Açı", self.angle)
        layout.addLayout(form)

        self.preview = _ShapePreview()
        layout.addWidget(self.preview, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        for w in (self.shape, self.width_box, self.height_box, self.sides, self.angle):
            sig = w.currentIndexChanged if isinstance(w, QComboBox) else w.valueChanged
            sig.connect(self._refresh)
        self._refresh()

    def _refresh(self):
        key = self.shape.currentData()
        self.sides.setEnabled(key == "polygon")
        self.angle.setEnabled(key not in {"rectangle", "l_shape", "t_shape", "u_shape"})
        w_mm = unit_to_mm(self.width_box.value(), self.unit)
        h_mm = unit_to_mm(self.height_box.value(), self.unit)
        if key == "polygon" and detect_board_shape(self.board) == "polygon" and self.board.outline:
            self.preview.set_points(self.board.outline)
        else:
            self.preview.set_points(make_board_outline(key, w_mm, h_mm, self.sides.value(), self.angle.value()))

    def result_board(self) -> Board:
        key = self.shape.currentData()
        w_mm = unit_to_mm(self.width_box.value(), self.unit)
        h_mm = unit_to_mm(self.height_box.value(), self.unit)
        return apply_board_shape(
            self.board, key, sides=self.sides.value(), width=w_mm, height=h_mm, angle_deg=self.angle.value(),
        )
