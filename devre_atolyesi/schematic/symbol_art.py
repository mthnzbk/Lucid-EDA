from math import sqrt

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainterPath, QPainterPathStroker, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPathItem, QGraphicsSimpleTextItem

from .library import BOARD_TITLES, CATALOG_PANELS, DISPLAY_ART, PIN_ROLES, POWERED_GATE_KINDS, SYMBOLS, Pin, Symbol
from .model import Component, Endpoint, Note, Point, Wire, snap
from .packages import HC00_GATE_KINDS, HC00_UNITS

PAPER = QColor("#fff6d9")
STROKE = QColor("#263835")
TEXT = QColor("#4a5b53")
ACCENT = QColor("#14684f")
PIN = QColor("#506b62")
NET_HIGHLIGHT = QColor("#145db3")
SELECTION = QColor("#9b520c")
NET_LABEL_BOUNDS = QRectF(-36, -11, 70, 22)
BJT_KINDS = {"npn", "pnp"}


def line(painter, x1, y1, x2, y2):
    painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))


def edge(painter, *points):
    painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))


def dot(painter, x, y, radius):
    painter.drawEllipse(QPointF(x, y), radius, radius)


def transistor_body(painter, kind):
    base_x, center_x, radius = 10, 17, 30
    terminal_x = 32
    rim_y = sqrt(radius ** 2 - (terminal_x - center_x) ** 2)
    painter.save()
    line_color = painter.pen().color()
    painter.setBrush(Qt.BrushStyle.NoBrush)
    dot(painter, center_x, 0, radius)
    edge(painter, (base_x, -8), (terminal_x, -rim_y), (terminal_x, -32))
    edge(painter, (base_x, 8), (terminal_x, rim_y), (terminal_x, 32))
    line(painter, -48, 0, base_x, 0)
    line(painter, base_x, -16, base_x, 16)

    emitter = QPointF(terminal_x - base_x, rim_y - 8)
    unit = emitter / (emitter.x() ** 2 + emitter.y() ** 2) ** 0.5
    outward = kind == "npn"
    tip = QPointF(base_x, 8) + emitter * (0.96 if outward else 0.12)
    tail = tip - unit * (11 if outward else -11)
    wing = QPointF(-unit.y(), unit.x()) * 4.3
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(line_color)
    painter.drawPolygon(QPolygonF([tip, tail + wing, tail - wing]))
    painter.restore()


def net_label_outline(painter):
    edge(painter, (-32, 0), (-24, -7), (30, -7), (30, 7), (-24, 7), (-32, 0))


def logic_gate(painter, kind, powered):
    inverted = kind in {"not", "nand", "nor", "xnor"}
    if kind == "not":
        line(painter, -48, 0, -24, 0)
        edge(painter, (-24, -20), (23, 0), (-24, 20), (-24, -20))
    else:
        lead = -19 if kind in {"and", "nand"} else -15
        for y in (-16, 16):
            line(painter, -48, y, lead, y)
        path = QPainterPath(QPointF(-19, -23))
        if kind in {"and", "nand"}:
            path.lineTo(0, -23)
            path.arcTo(QRectF(-23, -23, 46, 46), 90, -180)
            path.lineTo(-19, 23)
        else:
            path.cubicTo(0, -23, 12, -20, 23, 0)
            path.cubicTo(12, 20, 0, 23, -19, 23)
            path.quadTo(-5, 0, -19, -23)
        path.closeSubpath()
        painter.drawPath(path)
        if kind in {"xor", "xnor"}:
            separator = QPainterPath(QPointF(-26, -23))
            separator.quadTo(-12, 0, -26, 23)
            painter.drawPath(separator)
    if inverted:
        dot(painter, 27, 0, 4)
    line(painter, 31 if inverted else 23, 0, 48, 0)
    if powered:
        body_y = {"not": 10, "and": 23, "nand": 23}.get(kind, 20)
        line(painter, 0, -32, 0, -body_y)
        line(painter, 0, body_y, 0, 32)


def text(painter, value, rect, color=TEXT, size=11, alignment=Qt.AlignmentFlag.AlignCenter):
    font = QFont("Segoe UI")
    font.setPixelSize(size)
    painter.setFont(font)
    painter.setPen(color)
    value = painter.fontMetrics().elidedText(value, Qt.TextElideMode.ElideRight, int(rect.width()))
    painter.drawText(rect, alignment, value)


SEGMENT_LINES = {
    "A": (-5, -11, 5, -11), "B": (6, -10, 6, -1), "C": (6, 1, 6, 10),
    "D": (-5, 11, 5, 11), "E": (-6, 1, -6, 10), "F": (-6, -10, -6, -1), "G": (-5, 0, 5, 0),
}


def display_frame(art):
    mode, width, height = art
    if mode == "sevenseg":
        frame_width, frame_height = (width - 1) * 19 + 24, 34
    elif mode == "matrix":
        frame_width, frame_height = (width - 1) * 6 + 10, (height - 1) * 6 + 10
    else:
        frame_width = 88
        frame_height = 46 if mode == "lcd" else (frame_width - 10) * height / width + 10
    return QRectF(-frame_width / 2, -frame_height / 2, frame_width, frame_height)


def display_art(painter, art, lit=frozenset()):
    mode, width, height = art
    painter.save()
    painter.setPen(QPen(QColor("#7d9987"), .85))
    painter.setBrush(QColor("#213933"))
    frame = display_frame(art)
    painter.drawRoundedRect(frame, 3, 3)
    if mode == "sevenseg":
        step = 19
        left = -(width - 1) * step / 2
        for digit in range(width):
            x = left + digit * step
            for key, (x1, y1, x2, y2) in SEGMENT_LINES.items():
                color = "#ff7f63" if (digit, key) in lit else "#6c5952"
                painter.setPen(QPen(QColor(color), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                line(painter, x + x1, y1, x + x2, y2)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#ff7f63" if (digit, "DP") in lit else "#6c5952"))
            if not height:
                dot(painter, x + 8, 11, 1.1)
        if height:
            painter.setBrush(QColor("#ff7f63" if "colon" in lit else "#6c5952"))
            for y in (-4, 4):
                dot(painter, 0, y, 1.25)
    elif mode == "matrix":
        step = 6
        left, top = -(width - 1) * step / 2, -(height - 1) * step / 2
        painter.setPen(Qt.PenStyle.NoPen)
        for row in range(height):
            for col in range(width):
                painter.setBrush(QColor("#ff7f63" if (row, col) in lit else "#587060"))
                dot(painter, left + col * step, top + row * step, 1.65)
    else:
        screen = frame.adjusted(5, 5, -5, -5)
        painter.fillRect(screen, QColor("#9abd87") if mode == "lcd" else QColor("#132a2e"))
        if mode == "lcd":
            painter.setPen(QPen(QColor("#759464"), 0.8))
            for row in range(1, height):
                y = screen.top() + row * screen.height() / height
                line(painter, screen.left() + 3, y, screen.right() - 3, y)
        else:
            step = min(screen.width() / width, screen.height() / height)
            left = screen.center().x() - width * step / 2
            top = screen.center().y() - height * step / 2
            painter.setRenderHint(painter.RenderHint.Antialiasing, False)
            for row, col in lit:
                painter.fillRect(QRectF(left + col * step, top + row * step, step, step), QColor("#88e8ff"))
    painter.restore()


def symbol_body(painter, kind):
    if kind == "resistor":
        painter.drawRect(QRectF(-24, -8, 48, 16))
        line(painter, -48, 0, -24, 0)
        line(painter, 24, 0, 48, 0)
    elif kind in {"capacitor", "electrolytic", "battery"}:
        line(painter, -48, 0, -6, 0)
        line(painter, 6, 0, 48, 0)
        line(painter, -6, -13, -6, 13)
        if kind == "electrolytic":
            path = QPainterPath(QPointF(10, -13))
            path.quadTo(2, 0, 10, 13)
            painter.drawPath(path)
        else:
            height = 8 if kind == "battery" else 13
            line(painter, 6, -height, 6, height)
        if kind != "capacitor":
            line(painter, -19, -10, -11, -10)
            line(painter, -15, -14, -15, -6)
    elif kind == "inductor":
        line(painter, -48, 0, -24, 0)
        line(painter, 24, 0, 48, 0)
        path = QPainterPath(QPointF(-24, 0))
        for x in range(-24, 24, 12):
            path.cubicTo(x, -13, x + 12, -13, x + 12, 0)
        painter.drawPath(path)
    elif kind in {"diode", "led", "zener"}:
        line(painter, -48, 0, -12, 0)
        edge(painter, (-12, -11), (-12, 11), (9, 0), (-12, -11))
        if kind == "zener":
            edge(painter, (4, -15), (9, -11), (9, 11), (14, 15))
        else:
            line(painter, 9, -12, 9, 12)
        line(painter, 9, 0, 48, 0)
        if kind == "led":
            for x in (1, 11):
                line(painter, x, -13, x + 9, -22)
                edge(painter, (x + 4, -21), (x + 9, -22), (x + 8, -17))
    elif kind in {"switch", "button"}:
        line(painter, -48, 0, -16, 0)
        line(painter, 16, 0, 48, 0)
        dot(painter, -13, 0, 3)
        dot(painter, 13, 0, 3)
        line(painter, -10, -2, 13, -12)
        if kind == "button":
            line(painter, 0, -16, 0, -21)
            line(painter, -9, -21, 9, -21)
    elif kind == "ground":
        line(painter, 0, -32, 0, -8)
        for y, half in ((-8, 12), (-3, 8), (2, 4)):
            line(painter, -half, y, half, y)
    elif kind == "vcc":
        line(painter, 0, 32, 0, 0)
        edge(painter, (-8, 8), (0, 0), (8, 8))
    elif kind == "power_flag":
        line(painter, 0, 16, 0, 0)
        edge(painter, (0, 0), (-9, -6), (0, -12), (9, -6), (0, 0))
    elif kind == "connector":
        painter.drawRect(QRectF(-16, -27, 30, 54))
        for y in (-16, 16):
            line(painter, -48, y, -5, y)
            dot(painter, 0, y, 5)
    elif kind in BJT_KINDS:
        transistor_body(painter, kind)
    elif kind == "net_label":
        net_label_outline(painter)
    elif kind == "sheet_port":
        edge(painter, (-32, 0), (-23, -9), (30, -9), (39, 0), (30, 9), (-23, 9), (-32, 0))
    elif kind == "bus":
        pen = QPen(NET_HIGHLIGHT, 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        line(painter, -64, 0, 64, 0)
    elif kind == "bus_tap":
        edge(painter, (-12, 0), (0, 12), (0, 32))
    elif kind == "test_point":
        dot(painter, 0, 0, 5)
        line(painter, 0, 5, 0, 16)
    elif kind in {"pulse_source", "sine_source"}:
        dot(painter, 0, 0, 19)
        line(painter, -48, 0, -19, 0)
        line(painter, 19, 0, 48, 0)
        if kind == "pulse_source":
            edge(painter, (-10, 6), (-6, 6), (-6, -6), (6, -6), (6, 6), (11, 6))
        else:
            wave = QPainterPath(QPointF(-12, 0))
            wave.cubicTo(-8, -14, -4, -14, 0, 0)
            wave.cubicTo(4, 14, 8, 14, 12, 0)
            painter.drawPath(wave)
        line(painter, -33, -9, -25, -9)
        line(painter, -29, -13, -29, -5)
    elif kind in HC00_GATE_KINDS:
        logic_gate(painter, "nand", powered=False)
    elif kind == HC00_UNITS["E"]:
        painter.drawRoundedRect(QRectF(-26, -27, 66, 54), 4, 4)
        for y in (-16, 16):
            line(painter, -48, y, -26, y)
    elif kind in POWERED_GATE_KINDS or kind.startswith("logic_"):
        logic_gate(painter, kind.split("_", 1)[1], powered=kind in POWERED_GATE_KINDS)
    elif kind in {"opamp", "opamp_a", "opamp_b"}:
        edge(painter, (-23, -25), (30, 0), (-23, 25), (-23, -25))
        line(painter, -48, -16, -23, -16)
        line(painter, -48, 16, -23, 16)
        line(painter, 30, 0, 48, 0)
        line(painter, 0, -32, 0, -14)
        line(painter, 0, 14, 0, 32)
        line(painter, -18, -12, -11, -12)
        line(painter, -18, 12, -11, 12)
        line(painter, -14.5, 8.5, -14.5, 15.5)
    elif kind in {"nmos", "pmos"}:
        edge(painter, (-48, 0), (-9, 0), (-9, -13))
        line(painter, -9, 0, -9, 13)
        for y in (-10, 0, 10):
            line(painter, -2, y - 3, -2, y + 3)
        edge(painter, (-2, -10), (32, -10), (32, -32))
        edge(painter, (-2, 10), (32, 10), (32, 32))
        edge(painter, (-2, 0), (23, 0), (23, 10))
        if kind == "nmos":
            edge(painter, (8, -3), (3, 0), (8, 3))
        else:
            edge(painter, (14, -3), (19, 0), (14, 3))
    elif kind in {"motor_dc", "motor_vibration", "buzzer_active", "buzzer_passive"}:
        line(painter, -48, 0, -17, 0)
        line(painter, 17, 0, 48, 0)
        dot(painter, 0, 0, 17)
        if kind.startswith("motor_"):
            edge(painter, (-7, 7), (-7, -7), (0, 2), (7, -7), (7, 7))
            if kind == "motor_vibration":
                edge(painter, (-15, -18), (-11, -22), (-7, -18), (-3, -22), (1, -18))
        else:
            edge(painter, (-9, 5), (-9, -5), (-4, -5), (2, -10), (2, 10), (-4, 5), (-9, 5))
            painter.drawArc(QRectF(-2, -7, 14, 14), -60 * 16, 120 * 16)
    elif kind == "fuse":
        painter.drawRect(QRectF(-23, -7, 46, 14))
        line(painter, -48, 0, 48, 0)
    elif kind in {"voltmeter", "ammeter"}:
        dot(painter, 0, 0, 18)
        line(painter, -48, 0, -18, 0)
        line(painter, 18, 0, 48, 0)
        line(painter, -32, -8, -24, -8)
        line(painter, -28, -12, -28, -4)
    elif kind == "logic_probe":
        line(painter, -32, 0, -14, 0)
        painter.drawRoundedRect(QRectF(-14, -14, 28, 28), 4, 4)
    elif kind == "crystal":
        painter.drawRect(QRectF(-6, -13, 12, 26))
        for side in (-1, 1):
            line(painter, side * 12, -14, side * 12, 14)
            line(painter, side * 12, 0, side * 48, 0)
    elif kind in {"potentiometer", "trimpot"}:
        painter.drawRect(QRectF(-24, -8, 48, 16))
        line(painter, -48, 0, -24, 0)
        line(painter, 24, 0, 48, 0)
        line(painter, 0, 8, 0, 32)
        if kind == "potentiometer":
            edge(painter, (-5, 15), (0, 8), (5, 15))
        else:
            line(painter, -5, 12, 5, 12)
    elif kind in {"diac", "triac"}:
        line(painter, -48, 0, -21, 0)
        line(painter, 21, 0, 48, 0)
        for direction in (-1, 1):
            y = -6 * direction
            edge(painter, (-21 * direction, y + 5), (-21 * direction, y - 5), (15 * direction, y), (-21 * direction, y + 5))
            line(painter, 15 * direction, y - 5, 15 * direction, y + 5)
            line(painter, 15 * direction, y, 21 * direction, y)
            line(painter, 21 * direction, -6, 21 * direction, 6)
        if kind == "triac":
            edge(painter, (0, 32), (0, 24), (14, 12))
    elif kind == "relay_spdt":
        painter.drawRect(QRectF(-34, -25, 68, 50))
        for y in (-16, 16):
            line(painter, -48, y, -22, y)
        painter.drawRect(QRectF(-22, -16, 12, 32))
        line(painter, -10, 0, 5, 0)
        dot(painter, 9, 0, 2)
        line(painter, 9, 0, 24, -16)
        for y in (-16, 0, 16):
            line(painter, 25, y, 48, y)
        line(painter, 9, 0, 25, 0)


