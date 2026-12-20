from dataclasses import replace
from math import atan2, cos, degrees, hypot, radians, sin

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QWidget

from ..pcb import model as pcb_model
from .geometry import (
    BOARD_THICKNESS, BOTTOM_COPPER, COMPONENT_EDGE, DEFAULT_ORIENTATION, DRILL, OUTLINE, PAD_EDGE,
    TOP_COPPER, Face, Projection, board_geometry, board_outline, circle_points, component_color,
    extruded_faces, model_faces, mounting_geometry, pad_geometry, paint_face, paint_silk, paint_silk_graphics, paint_track,
    part_faces, projected_path, rectangle, span_geometry,
)
from .mesh import ModelAlignment

SOLDER_MASKS = {
    "Yeşil": ("#216755", "#245659"),
    "Siyah": ("#1f2328", "#171a1e"),
    "Mavi": ("#1c4b7a", "#173c63"),
    "Kırmızı": ("#7a2222", "#5e1818"),
    "Beyaz": ("#d8dde2", "#b8c0c8"),
}


class _BoardCanvas(QWidget):
    part_picked = Signal(object)

    def __init__(self, parent):
        super().__init__(parent)
        self.board = None
        self.azimuth, self.tilt = DEFAULT_ORIENTATION
        self.fit_angles = DEFAULT_ORIENTATION
        self.orthographic = False
        self.zoom = 1.0
        self.pan = QPointF()
        self.show_parts = True
        self.show_copper = True
        self.show_mounting = False
        self.mask_color = "Yeşil"
        self.mounting = ((), set(), set(), ())
        self.selected_part_id = None
        self.models = {}
        self.geometry = ({}, ())
        self.pours = {}
        self.drag = None
        self.setMinimumSize(400, 280)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Etkileşimli 3B kart önizlemesi")

    def orientation(self, azimuth, tilt):
        self.azimuth, self.tilt = azimuth, tilt
        self.fit_angles = azimuth, tilt
        self.orthographic = tilt in (0, 180)
        self.update()

    def fit(self):
        self.fit_angles = self.azimuth, self.tilt
        self.zoom = 1.0
        self.pan = QPointF()
        self.update()

    def focus_part(self, part):
        self.selected_part_id = part.id
        if self.tilt >= 90:
            self.orientation(*DEFAULT_ORIENTATION)
        self.fit()
        view = self.projection()
        width, height = part.footprint.width, part.footprint.height
        if instance := self.models.get(part.id):
            left, right, top, bottom, _, _ = instance.local_bounds
            width, height = max(width, 2 * max(abs(left), abs(right))), max(height, 2 * max(abs(top), abs(bottom)))
        diameter = max(1., hypot(width, height))
        self.zoom = min(8., max(1., min(self.width(), self.height()) * .4 / (view.scale * diameter)))
        view = self.projection()
        self.pan = QPointF(self.width() / 2, self.height() / 2) - view.point((part.x, part.y, part.footprint.body_height / 2))
        self.update()

    def set_board(self, board):
        self.board = board
        self.geometry = board_geometry(board) if board is not None else ({}, ())
        self.pours = {layer: pcb_model.pour_contours(board, layer) for layer in pcb_model.LAYERS} if board is not None else {}
        self.update()

    def projection(self):
        board = self.board
        center = board.width / 2, board.height / 2

        def camera(angles):
            azimuth, tilt = map(radians, angles)
            return Projection(center, (cos(azimuth), sin(azimuth)), (cos(tilt), sin(tilt)), 1.0, QPointF())

        # Fit against a fixed view so orbiting never changes the framing or camera distance.
        fit_view = camera(self.fit_angles)
        outline = board_outline(board)
        bounds = [(x, y, z) for z in (-BOARD_THICKNESS, 0) for x, y in outline]
        part_bounds = []
        if self.show_parts:
            for part in board.parts:
                if model := self.models.get(part.id):
                    xmin, xmax, ymin, ymax, zmin, zmax = model.local_bounds
                    angle = radians(part.rotation)
                    cr, sr = cos(angle), sin(angle)
                    for u in (xmin, xmax):
                        for v in (ymin, ymax):
                            for z in (zmin, zmax):
                                point = part.x + cr * u - sr * v, part.y + sr * u + cr * v, z
                                part_bounds.append(point)
                else:
                    for x, y in rectangle(part.x, part.y, part.footprint.width, part.footprint.height, part.rotation):
                        part_bounds.append((x, y, part.footprint.body_height))
        top = fit_view.facing((0, 0, 1))
        mounting_bounds = []
        if self.show_mounting:
            for z in (1.25, -BOARD_THICKNESS - 6.):
                mounting_bounds.extend((x, y, z) for _, points in self.mounting[0] for x, y in points)
        if not self.orthographic:
            radius = max(hypot(x - center[0], y - center[1], z)
                         for points in (bounds, part_bounds, mounting_bounds) for x, y, z in points)
            fit_view = replace(fit_view, distance=max(3.8 * radius, 1.))
        if top:
            bounds.extend(part_bounds)
        bounds.extend(point for point in mounting_bounds if (point[2] > 0) == top)
        projected = [fit_view.image_coordinates(point) for point in bounds]
        left, right = min(point[0] for point in projected), max(point[0] for point in projected)
        top, bottom = min(point[1] for point in projected), max(point[1] for point in projected)
        scale = min((self.width() - 72) / max(1, right - left),
                    (self.height() - 72) / max(1, bottom - top)) * self.zoom
        scale = max(1e-7, scale)
        origin = QPointF(self.width() / 2 - scale * (left + right) / 2,
                         self.height() / 2 - scale * (top + bottom) / 2) + self.pan
        return replace(camera((self.azimuth, self.tilt)), scale=scale, origin=origin, distance=fit_view.distance)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().base())
        if self.board is None:
            painter.setPen(self.palette().text().color())
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "3B görünüm için baskı devreyi hazırlayın.")
            return

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        view = self.projection()
        board = self.board
        footprint = board_outline(board)
        top_col, side_col = SOLDER_MASKS.get(self.mask_color, SOLDER_MASKS["Yeşil"])
        board_faces = extruded_faces(view, footprint, -BOARD_THICKNESS, 0, QColor(top_col),
                                     QColor(side_col), QColor("#b79868"))
        face_depth = lambda face: sum(view.coordinates(point)[2] for point in face.points) / len(face.points)
        for face in sorted(board_faces, key=face_depth):
            paint_face(painter, view, face, OUTLINE)

        top = view.facing((0, 0, 1))
        layer = "F.Cu" if top else "B.Cu"
        z = 0 if top else -BOARD_THICKNESS
        pads, holes = self.geometry
        face_path = projected_path(view, footprint, z)
        openings = QPainterPath()
        openings.setFillRule(Qt.FillRule.WindingFill)
        painter.save()
        painter.setClipPath(face_path)
        other_side = -BOARD_THICKNESS if top else 0
        for points in holes:
            bore = projected_path(view, points, z)
            openings.addPath(bore)
            painter.fillPath(bore, DRILL)
            daylight = bore.intersected(projected_path(view, points, other_side))
            painter.fillPath(daylight, self.palette().base())
        painter.restore()
        if self.show_copper:
            copper = TOP_COPPER if top else BOTTOM_COPPER
            painter.save()
            painter.setClipPath(face_path.subtracted(openings))
            fill_path = QPainterPath()
            for points, dark in self.pours.get(layer, ()):
                contour = projected_path(view, points, z)
                fill_path = fill_path.united(contour) if dark else fill_path.subtracted(contour)
            painter.fillPath(fill_path, copper.darker(115))
            for track in board.tracks:
                if track.layer == layer:
                    paint_track(painter, view, track, z, copper)
            painter.setBrush(copper)
            painter.setPen(QPen(PAD_EDGE, .6))
            for points in pads[layer]:
                painter.drawPath(projected_path(view, points, z))
            painter.restore()
        painter.save()
        painter.setClipPath(face_path.subtracted(openings))
        paint_silk(painter, view, board.silk, z, top)
        paint_silk_graphics(painter, view, board.graphics, z, top)
        painter.restore()

        parts = []
        if self.show_parts and top:
            for part in board.parts:
                instance = self.models.get(part.id)
                faces = model_faces(part, instance) if instance is not None else part_faces(view, part)
                parts.extend((face, part) for face in faces)
        if self.show_mounting:
            fittings, _, flagged_holes, _ = self.mounting
            for index, (_, points) in enumerate(fittings):
                tint = QColor("#db6f66" if index in flagged_holes else "#b9c3c5")
                low, high = (0., 1.25) if top else (-BOARD_THICKNESS - 6., -BOARD_THICKNESS)
                faces = extruded_faces(view, points, low, high, tint, tint, tint.darker(135))
                parts.extend((face, None) for face in faces)
        if parts:
            for face, part in sorted(parts, key=lambda entry: face_depth(entry[0])):
                clash = self.show_mounting and part is not None and part.id in self.mounting[1]
                polygon = paint_face(painter, view, face, QColor("#ff7367") if clash else COMPONENT_EDGE)
                if part is not None and face.top:
                    self.paint_reference(painter, view, part, polygon.boundingRect())

        selected = next((part for part in board.parts if part.id == self.selected_part_id), None)
        if selected is not None:
            rim = rectangle(selected.x, selected.y, selected.footprint.width + 1., selected.footprint.height + 1.,
                            selected.rotation)
            elevation = selected.footprint.body_height if top and self.show_parts else z
            painter.setPen(QPen(QColor("#ffd06a"), 2., Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolygon(view.polygon((x, y, elevation) for x, y in rim))

        painter.setPen(self.palette().text().color())
        painter.drawText(QRectF(12, 10, self.width() - 24, 24), Qt.AlignmentFlag.AlignLeft,
                         "Üst yüz · F.Cu" if top else "Alt yüz · B.Cu")

    def paint_reference(self, painter, view, part, bounds):
        if min(bounds.width(), bounds.height()) < 10:
            return
        painter.setPen(Qt.PenStyle.NoPen)
        pad_one = next((pad for pad in part.footprint.pads if pad.number == "1"), None)
        if pad_one is not None:
            x, y = pcb_model.pad_position(part, pad_one)
            # Keep the assembly mark on the body near the physical first pad.
            angle = radians(part.rotation)
            cr, sr = cos(angle), sin(angle)
            x, y = x - part.x, y - part.y
            u, v = cr * x + sr * y, -sr * x + cr * y
            half_width = part.footprint.width * 0.38
            half_height = part.footprint.height * 0.38
            u = min(half_width, max(-half_width, u))
            v = min(half_height, max(-half_height, v))
            mark = part.x + cr * u - sr * v, part.y + sr * u + cr * v, part.footprint.body_height
            painter.setBrush(QColor("#fff5cb"))
            painter.drawEllipse(view.point(mark), 2.4, 2.4)
        font = QFont(self.font())
        font.setPixelSize(10)
        painter.setFont(font)
        painter.setPen(QColor("#fff5e7") if component_color(part).lightness() < 140 else QColor("#342f28"))
        caption = painter.fontMetrics().elidedText(part.ref, Qt.TextElideMode.ElideRight, int(bounds.width() - 4))
        painter.drawText(bounds, Qt.AlignmentFlag.AlignCenter, caption)

    def mousePressEvent(self, event):
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self.drag = event.button(), event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.drag is None:
            super().mouseMoveEvent(event)
            return
        button, position = self.drag
        delta = event.position() - position
        self.drag = button, event.position()
        if button == Qt.MouseButton.MiddleButton:
            self.pan += delta
        else:
            self.azimuth = (self.azimuth - 0.5 * delta.x()) % 360
            self.tilt = min(180, max(0, self.tilt - 0.5 * delta.y()))
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event):
        if self.drag is not None and self.drag[0] == event.button():
            button, origin = self.drag
            self.drag = None
            self.unsetCursor()
            if button == Qt.MouseButton.LeftButton and (event.position() - origin).manhattanLength() < 5:
                point = event.position()
                view = self.projection()
                candidates = []
                if self.board is not None and self.show_parts and view.facing((0, 0, 1)):
                    for part in self.board.parts:
                        model = self.models.get(part.id)
                        faces = model_faces(part, model) if model is not None else part_faces(view, part)
                        for face in faces:
                            polygon = QPolygonF([view.point(vertex) for vertex in face.points])
                            if polygon.containsPoint(point, Qt.FillRule.OddEvenFill):
                                depth = sum(view.coordinates(vertex)[2] for vertex in face.points) / len(face.points)
                                candidates.append((depth, part.id))
                self.part_picked.emit(max(candidates)[1] if candidates else None)
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def zoom_at(self, factor, anchor):
        previous = self.zoom
        following = min(8., max(.25, previous * factor))
        ratio = following / previous
        center = QPointF(self.width() / 2, self.height() / 2)
        self.pan = (anchor - center) * (1 - ratio) + self.pan * ratio
        self.zoom = following
        self.update()

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta == 0:
            super().wheelEvent(event)
            return
        self.zoom_at(1.18 ** (delta / 120), event.position())
        event.accept()


class AlignmentDialog(QDialog):
    def __init__(self, parent, alignment):
        super().__init__(parent)
        self.setWindowTitle("3B modeli hizala")
        layout = QFormLayout(self)
        note = QLabel("Model ortalanır ve tabanı kart üst yüzüne oturur. Buradan ölçeği, eksenleri ve kaydırmayı ayarlayın.")
        note.setWordWrap(True)
        layout.addRow(note)
        self.inputs = {}
        for field, name, suffix, minimum, maximum in (
            ("scale", "Ölçek", "", .001, 1000),
            ("offset_x", "X kaydırma", " mm", -1000, 1000),
            ("offset_y", "Y kaydırma", " mm", -1000, 1000),
            ("offset_z", "Z kaydırma", " mm", -1000, 1000),
            ("rotation_x", "X ekseninde dönme", "°", -360, 360),
            ("rotation_y", "Y ekseninde dönme", "°", -360, 360),
            ("rotation_z", "Z ekseninde dönme", "°", -360, 360),
        ):
            spin = QDoubleSpinBox()
            spin.setDecimals(3)
            spin.setRange(minimum, maximum)
            spin.setSuffix(suffix)
            spin.setValue(getattr(alignment, field))
            layout.addRow(name, spin)
            self.inputs[field] = spin
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def value(self):
        return ModelAlignment(**{field: spin.value() for field, spin in self.inputs.items()})


