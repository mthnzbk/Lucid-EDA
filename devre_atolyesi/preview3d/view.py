from dataclasses import dataclass, replace
from math import atan2, cos, degrees, hypot, inf, radians, sin, tau
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from ..pcb import model as pcb_model
from .mesh import MAX_ASSET_BYTES, ModelAlignment, ModelInstance, decode_preview, encode_preview, load_model


BOARD_THICKNESS = 1.6
TOP_COPPER = QColor("#d7b478")
BOTTOM_COPPER = QColor("#b1c88d")
PAD_EDGE = QColor("#866943")
DRILL = QColor("#283d3d")
OUTLINE = QColor("#274542")
COMPONENT_EDGE = QColor("#283031")
DEFAULT_ORIENTATION = (-26., 43.)


@dataclass(frozen=True)
class Projection:
    board_center: tuple[float, float]
    azimuth: tuple[float, float]
    elevation: tuple[float, float]
    scale: float
    origin: QPointF
    distance: float = inf

    def coordinates(self, point):
        x, y, z = point
        x -= self.board_center[0]
        y -= self.board_center[1]
        ca, sa = self.azimuth
        ct, st = self.elevation
        across = ca * x - sa * y
        forward = sa * x + ca * y
        return across, ct * forward - st * z, st * forward + ct * z

    def image_coordinates(self, point):
        x, y, depth = self.coordinates(point)
        factor = 1. if self.distance == inf else self.distance / (self.distance - depth)
        return x * factor, y * factor

    def point(self, point):
        x, y = self.image_coordinates(point)
        return self.origin + QPointF(x * self.scale, y * self.scale)

    def polygon(self, points):
        return QPolygonF([self.point(point) for point in points])

    def facing(self, normal):
        x, y, z = normal
        ca, sa = self.azimuth
        ct, st = self.elevation
        return st * (sa * x + ca * y) + ct * z > 1e-8


@dataclass(frozen=True)
class Face:
    points: tuple[tuple[float, float, float], ...]
    color: QColor
    top: bool = False
    edged: bool = True


def rectangle(x, y, width, height, rotation=0):
    angle = radians(rotation)
    cr, sr = cos(angle), sin(angle)
    corners = ((-width / 2, -height / 2), (width / 2, -height / 2),
               (width / 2, height / 2), (-width / 2, height / 2))
    return tuple((x + cr * u - sr * v, y + sr * u + cr * v) for u, v in corners)


def extruded_faces(view, footprint, low, high, top, bottom, side):
    upper = tuple((x, y, high) for x, y in footprint)
    lower = tuple((x, y, low) for x, y in footprint)
    if view.facing((0, 0, 1)):
        yield Face(upper, top, True)
    if view.facing((0, 0, -1)):
        yield Face(lower, bottom)
    for i, (x, y) in enumerate(footprint):
        next_index = (i + 1) % len(footprint)
        dx = footprint[next_index][0] - x
        dy = footprint[next_index][1] - y
        if view.facing((dy, -dx, 0)):
            points = upper[i], upper[next_index], lower[next_index], lower[i]
            yield Face(points, side.darker(100 + 11 * (i % 2)))


def paint_face(painter, view, face, outline):
    painter.setBrush(face.color)
    painter.setPen(QPen(outline, 0.8) if face.edged else Qt.PenStyle.NoPen)
    polygon = view.polygon(face.points)
    painter.drawPolygon(polygon)
    return polygon


def circle_points(x, y, radius, z):
    count = 20
    return ((x + radius * cos(tau * index / count), y + radius * sin(tau * index / count), z)
            for index in range(count))


def board_outline(board):
    points = pcb_model.board_outline(board)
    area = sum(x * ny - nx * y for (x, y), (nx, ny) in zip(points, (*points[1:], points[0])))
    return points if area > 0 else tuple(reversed(points))


def projected_path(view, points, z):
    path = QPainterPath()
    path.addPolygon(view.polygon((x, y, z) for x, y in points))
    path.closeSubpath()
    return path


def capsule(x, y, width, height, angle=0):
    if height > width:
        width, height, angle = height, width, angle + 90
    radius = height / 2
    distance = (width - height) / 2
    angle = radians(angle)
    cr, sr = cos(angle), sin(angle)
    points = []
    for side in (1, -1):
        start = -tau / 4 if side == 1 else tau / 4
        for i in range(13):
            a = start + tau * i / 24
            u, v = side * distance + radius * cos(a), radius * sin(a)
            points.append((x + cr * u - sr * v, y + sr * u + cr * v))
    return tuple(points)


def pad_geometry(part, pad):
    x, y = pcb_model.pad_position(part, pad)
    width, height = pcb_model.pad_dimensions(pad)
    angle = part.rotation + pad.angle
    if pad.shape == "rect":
        copper = rectangle(x, y, width, height, angle)
    elif pad.shape == "roundrect":
        copper = rounded_rectangle(x, y, width, height, pad.radius, angle)
    else:
        copper = capsule(x, y, width, height, angle)
    drill = span_geometry(pcb_model.pad_drill_span(part, pad)) if pad.drill else ()
    return copper, drill


def span_geometry(span):
    (x1, y1), (x2, y2), width = span
    dx, dy = x2 - x1, y2 - y1
    return capsule((x1 + x2) / 2, (y1 + y2) / 2, width + hypot(dx, dy), width, degrees(atan2(dy, dx)))


def rounded_rectangle(x, y, width, height, radius, angle=0):
    radius = min(width / 2, height / 2, radius)
    angle = radians(angle)
    cr, sr = cos(angle), sin(angle)
    west, north = width / 2 - radius, height / 2 - radius
    points = []
    for index, (u, v) in enumerate(((west, north), (-west, north), (-west, -north), (west, -north))):
        for step in range(5):
            corner = tau * (index + step / 4) / 4
            a, b = u + radius * cos(corner), v + radius * sin(corner)
            points.append((x + cr * a - sr * b, y + sr * a + cr * b))
    return tuple(points)


def board_geometry(board):
    copper = {"F.Cu": [], "B.Cu": []}
    holes = []
    for part in board.parts:
        for pad in part.footprint.pads:
            pad_outline, drill = pad_geometry(part, pad)
            for layer in pad.layers:
                copper[layer].append(pad_outline)
            if drill:
                holes.append(drill)
    for via in board.vias:
        outline = capsule(via.x, via.y, via.diameter, via.diameter)
        for layer in copper:
            copper[layer].append(outline)
        holes.append(capsule(via.x, via.y, via.drill, via.drill))
    holes.extend(span_geometry(pcb_model.hole_span(hole)) for hole in pcb_model.board_holes(board))
    return copper, holes


def paint_track(painter, view, track, z, color):
    radius = track.width / 2
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    for (x1, y1), (x2, y2) in zip(track.points, track.points[1:]):
        length = hypot(x2 - x1, y2 - y1)
        if length > 0:
            nx, ny = radius * (y1 - y2) / length, radius * (x2 - x1) / length
            corners = ((x1 + nx, y1 + ny, z), (x2 + nx, y2 + ny, z),
                       (x2 - nx, y2 - ny, z), (x1 - nx, y1 - ny, z))
            painter.drawPolygon(view.polygon(corners))
    for x, y in track.points:
        painter.drawPolygon(view.polygon(circle_points(x, y, radius, z)))


def component_color(part):
    footprint = part.footprint.name.casefold()
    if footprint.startswith(("arduino", "raspberry", "esp")):
        return QColor("#31627a")
    if footprint.startswith(("direnç", "resistor", "r_", "axial")):
        return QColor("#d5b783")
    if footprint.startswith(("led", "d_led")):
        return QColor("#be4f40")
    if footprint.startswith(("pin başlığı", "vidalı klemens", "connector", "header", "pinheader", "terminal", "j_")):
        return QColor("#47505a")
    return QColor("#50535b")


def at_part(part, x, y):
    dx, dy = pcb_model.rotate_point(x, y, part.rotation)
    return part.x + dx, part.y + dy


def chip_outline(part):
    width, height = part.footprint.width, part.footprint.height
    w, h = width / 2, height / 2
    radius = min(.7, w / 5)
    local = [(-w, -h)]
    local.extend((-radius * cos(tau * i / 16), -h + radius * sin(tau * i / 16)) for i in range(9))
    local.extend(((w, -h), (w, h), (-w, h)))
    return tuple(at_part(part, x, y) for x, y in local)


def chip_leads(view, part, high):
    color = QColor("#b4a894")
    for pad in part.footprint.pads:
        if abs(pad.x) < part.footprint.width / 2 or not pad.drill:
            continue
        side = 1 if pad.x > 0 else -1
        x1, x2 = side * part.footprint.width / 2, pad.x
        lead = tuple(at_part(part, x, y) for x, y in ((x1, pad.y - .24), (x2, pad.y - .24),
                                                     (x2, pad.y + .24), (x1, pad.y + .24)))
        if side < 0:
            lead = tuple(reversed(lead))
        yield from extruded_faces(view, lead, .24, max(.33, high * .22), color, color, color.darker(132))
        foot = rectangle(*pcb_model.pad_position(part, pad), .47, .47, part.rotation)
        yield from extruded_faces(view, foot, 0, .35, color, color, color.darker(132))


def part_faces(view, part):
    footprint = part.footprint
    if footprint.body_height <= 0 or min(footprint.width, footprint.height) <= 0:
        return
    x, y, angle = part.x, part.y, part.rotation
    width, height, high = footprint.width, footprint.height, footprint.body_height
    color = component_color(part)
    name = footprint.name.casefold()
    if name.startswith("led"):
        flange = capsule(x, y, width, height)
        yield from extruded_faces(view, flange, 0, high * .15, color, color, color.darker(135))
        shape = capsule(x, y, width * .84, height * .84)
        yield from extruded_faces(view, shape, high * .15, high * .67, color, color, color.darker(145))
        small_ring = capsule(x, y, width * .53, height * .53)
        lower = tuple((px, py, high * .67) for px, py in shape)
        upper = tuple((px, py, high) for px, py in small_ring)
        for index, (a, b) in enumerate(zip(lower, upper)):
            next_index = (index + 1) % len(lower)
            radial = a[0] - x, a[1] - y, high * .15
            if view.facing(radial):
                yield Face((a, lower[next_index], upper[next_index], b), color.lighter(107 + index % 7), edged=False)
        yield Face(upper, color.lighter(125), True, edged=False)
        return
    if name.startswith(("direnç", "resistor", "r_", "axial")):
        outline = capsule(x, y, width, height, angle)
    elif name.startswith(("pdip", "dip")):
        yield from chip_leads(view, part, high)
        yield from extruded_faces(view, chip_outline(part), .24, high, color, color, color.darker(132))
        return
    elif name.startswith(("pin başlığı", "vidalı klemens")):
        outline = rounded_rectangle(x, y, width, height, min(width, height) * .08, angle)
    else:
        outline = rectangle(x, y, width, height, angle)
    yield from extruded_faces(view, outline, 0, high, color, color, color.darker(132))
    if name.startswith("pin başlığı"):
        pin_color = QColor("#bc9860")
        for pad in footprint.pads:
            lead = rectangle(*pcb_model.pad_position(part, pad), .60, .60, angle)
            for face in extruded_faces(view, lead, high, high + 1, pin_color, pin_color, pin_color.darker(126)):
                yield replace(face, top=False)


def paint_silk(painter, view, marks, z, top):
    painter.save()
    color = QColor("#d9e8dc")
    font = QFont()
    font.setPixelSize(100)
    painter.setFont(font)
    painter.setPen(color)
    for mark in marks:
        if mark.layer != ("F.SilkS" if top else "B.SilkS"):
            continue
        angle = radians(mark.rotation)
        cr, sr = cos(angle), sin(angle)
        scale = mark.size / 100
        anchor = view.point((mark.x, mark.y, z))
        across = view.point((mark.x + cr * scale, mark.y + sr * scale, z)) - anchor
        vertical = view.point((mark.x - sr * scale, mark.y + cr * scale, z)) - anchor
        if not top:
            vertical *= -1
        transform = QTransform(across.x(), across.y(), vertical.x(), vertical.y(), anchor.x(), anchor.y())
        painter.save()
        painter.setWorldTransform(transform)
        painter.drawText(QPointF(0, 0), mark.text)
        painter.restore()
    painter.restore()


def model_faces(part, instance):
    angle = radians(part.rotation)
    cr, sr = cos(angle), sin(angle)
    color = component_color(part)
    for face in instance.local_faces:
        points = tuple((part.x + cr * x - sr * y, part.y + sr * x + cr * y, z) for x, y, z in face)
        a, b, c = points[:3]
        ux, uy, uz = (right - left for left, right in zip(a, b))
        vx, vy, vz = (right - left for left, right in zip(a, c))
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        magnitude = hypot(nx, ny, nz)
        light = abs((-.32 * nx - .36 * ny + .85 * nz) / magnitude) if magnitude > 1e-8 else 0
        shaded = color.lighter(round(88 + light * 40))
        yield Face(points, shaded, edged=False)


def mounting_geometry(board, models):
    def region(points):
        path = QPainterPath()
        path.addPolygon(QPolygonF([QPointF(*point) for point in points]))
        path.closeSubpath()
        return path

    def body(part):
        if instance := models.get(part.id):
            left, right, top, bottom, _, _ = instance.local_bounds
            return tuple(at_part(part, x, y) for x, y in ((left, top), (right, top), (right, bottom), (left, bottom)))
        return rectangle(part.x, part.y, part.footprint.width, part.footprint.height, part.rotation)

    board_path = region(board_outline(board))
    footprints = [(part, region(body(part))) for part in board.parts]
    fittings = [(hole, capsule(hole.x, hole.y, max(hole.diameter, hole.length) + 2.4,
                               hole.diameter + 2.4, hole.angle if hole.length else 0)) for hole in board.holes]
    hardware = tuple(region(points) for _, points in fittings)
    marked_parts, marked_holes, issues = set(), set(), []
    for index, (part, path) in enumerate(footprints):
        if not path.subtracted(board_path).isEmpty():
            marked_parts.add(part.id)
            issues.append(f"{part.ref} kart kenarından taşıyor")
        for other, other_path in footprints[index + 1:]:
            if path.boundingRect().intersects(other_path.boundingRect()) and path.intersects(other_path):
                marked_parts.update((part.id, other.id))
                issues.append(f"{part.ref} / {other.ref} gövdeleri çakışıyor")
        for number, hardware_path in enumerate(hardware, 1):
            if path.intersects(hardware_path):
                marked_parts.add(part.id)
                marked_holes.add(number - 1)
                issues.append(f"{part.ref} / montaj deliği {number} çakışıyor")
    for number, hardware_path in enumerate(hardware, 1):
        if not hardware_path.subtracted(board_path).isEmpty():
            marked_holes.add(number - 1)
            issues.append(f"Montaj deliği {number} için vida başı kart kenarından taşıyor")
    return fittings, marked_parts, marked_holes, issues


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
        board_faces = extruded_faces(view, footprint, -BOARD_THICKNESS, 0, QColor("#216755"),
                                     QColor("#245659"), QColor("#b79868"))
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


class BoardPreview(QWidget):
    preview_changed = Signal(bytes)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.board = None
        self.canvas = _BoardCanvas(self)
        self.canvas.part_picked.connect(self.select_part)
        self.summary = QLabel("Kart bekleniyor")
        self.summary.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.models = {}
        self.part_picker = QComboBox()
        self.part_picker.setAccessibleName("3B model atanacak PCB bileşeni")
        self.part_picker.setMinimumContentsLength(8)
        self.part_picker.currentIndexChanged.connect(self.update_model_controls)
        self.model_import = QPushButton("3B model seç…")
        self.model_import.clicked.connect(self.import_model)
        self.model_align = QPushButton("Hizala…")
        self.model_align.clicked.connect(self.align_model)
        self.model_remove = QPushButton("Modeli kaldır")
        self.model_remove.clicked.connect(self.remove_model)
        self.model_status = QLabel()
        self.focus_button = QPushButton("Parçaya odaklan")
        self.focus_button.clicked.connect(lambda: self.focus_part(self.part_picker.currentData()))
        models = QHBoxLayout()
        models.addWidget(QLabel("Parça modeli"))
        for item in (self.part_picker, self.focus_button, self.model_import, self.model_align, self.model_remove):
            models.addWidget(item)
        models.addWidget(self.model_status, 1)
        controls = QHBoxLayout()
        for caption, callback in (
            ("Üst", lambda: self.canvas.orientation(0, 0)),
            ("Alt", lambda: self.canvas.orientation(180, 180)),
            ("Perspektif", lambda: self.canvas.orientation(*DEFAULT_ORIENTATION)),
            ("Sığdır", self.canvas.fit),
        ):
            button = QPushButton(caption)
            button.clicked.connect(callback)
            controls.addWidget(button)
        for caption, attribute in (("Bileşen gövdeleri", "show_parts"), ("Bakır ve padler", "show_copper")):
            check = QCheckBox(caption)
            check.setChecked(True)
            check.toggled.connect(lambda enabled, key=attribute: self.set_visibility(key, enabled))
            controls.addWidget(check)
        controls.addStretch()
        controls.addWidget(self.summary)
        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addLayout(models)
        mounting_row = QHBoxLayout()
        mounting_check = QCheckBox("Montaj kontrolü")
        mounting_check.toggled.connect(self.set_mounting_visible)
        self.mounting_status = QLabel()
        self.mounting_status.setWordWrap(True)
        self.mounting_status.hide()
        mounting_row.addWidget(mounting_check, 0, Qt.AlignmentFlag.AlignLeft)
        mounting_row.addWidget(self.mounting_status, 1)
        layout.addLayout(mounting_row)
        layout.addWidget(self.canvas, 1)
        layout.addWidget(QLabel("Sürükle: döndür · Orta tuşla sürükle: kaydır · Tekerlek: yakınlaştır"))
        self.update_model_controls()

    def set_visibility(self, attribute, enabled):
        setattr(self.canvas, attribute, enabled)
        self.canvas.update()

    def set_mounting_visible(self, enabled):
        self.canvas.show_mounting = enabled
        self.mounting_status.setVisible(enabled)
        self.update_mounting()

    def update_mounting(self):
        if not self.canvas.show_mounting or self.board is None:
            self.canvas.update()
            return
        self.canvas.mounting = mounting_geometry(self.board, self.models)
        warnings = self.canvas.mounting[3]
        self.mounting_status.setText((" · ".join(warnings[:3]) + (f" · +{len(warnings)-3}" if len(warnings)>3 else ""))
                                    if warnings else "Montaj çakışması bulunmadı.")
        self.mounting_status.setToolTip("\n".join(warnings) or "Vida başı payı +2,4 mm, standoff yüksekliği 6 mm")
        self.canvas.update()

    def set_board(self, board):
        self.board = board
        self.canvas.set_board(board)
        selected = self.part_picker.currentData()
        with QSignalBlocker(self.part_picker):
            self.part_picker.clear()
            for part in board.parts if board is not None else ():
                self.part_picker.addItem(f"{part.ref} · {part.value}", part.id)
            self.part_picker.setCurrentIndex(self.part_picker.findData(selected) if selected is not None else -1)
        self.update_model_controls()
        self.update_mounting()
        self.summary.setText(
            f"{board.width:g} × {board.height:g} mm · {len(board.parts)} bileşen" if board is not None else "Kart bekleniyor"
        )

    def select_part(self, part_id):
        self.part_picker.setCurrentIndex(self.part_picker.findData(part_id) if part_id is not None else -1)

    def focus_part(self, part_id):
        if self.board is not None and (part := next((item for item in self.board.parts if item.id == part_id), None)):
            self.select_part(part_id)
            self.canvas.focus_part(part)

    def preview_state(self):
        return encode_preview(self.models)

    def load_preview_state(self, payload):
        self.models = decode_preview(payload)
        self.canvas.models = self.models
        self.canvas.update()
        self.update_model_controls()
        self.update_mounting()

    def update_model_controls(self):
        part = self.part_picker.currentData()
        model = self.models.get(part)
        self.canvas.selected_part_id = part
        self.canvas.update()
        self.part_picker.setEnabled(self.part_picker.count() > 0)
        self.focus_button.setEnabled(part is not None)
        self.model_import.setEnabled(part is not None)
        self.model_align.setEnabled(model is not None)
        self.model_remove.setEnabled(model is not None)
        status = model.asset.name if model else "Kılıf gövdesi gösteriliyor" if part else ""
        self.model_status.setText(status)
        self.model_status.setToolTip(status)

    def set_part_model(self, part, model):
        models = self.models.copy()
        if model is None:
            models.pop(part, None)
        else:
            models[part] = model
        payload = encode_preview(models)
        self.models = models
        self.canvas.models = models
        self.canvas.update()
        self.update_model_controls()
        self.update_mounting()
        self.preview_changed.emit(payload)

    def import_model(self):
        part = self.part_picker.currentData()
        if part is None:
            return
        name, _ = QFileDialog.getOpenFileName(
            self, "3B parça modeli seç", "", "3B modeller (*.stl *.obj *.gltf *.glb *.step *.stp)",
        )
        if not name:
            return
        try:
            path = Path(name)
            with path.open("rb") as stream:
                source = stream.read(MAX_ASSET_BYTES + 1)
            self.set_part_model(part, ModelInstance(load_model(path.name, source, source_dir=path.parent)))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "3B model açılamadı", str(error))

    def align_model(self):
        part = self.part_picker.currentData()
        model = self.models.get(part)
        if model is not None:
            dialog = AlignmentDialog(self, model.alignment)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.set_part_model(part, replace(model, alignment=dialog.value()))

    def remove_model(self):
        part = self.part_picker.currentData()
        if part in self.models:
            self.set_part_model(part, None)
