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


