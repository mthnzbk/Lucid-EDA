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


class PinItem(QGraphicsItem):
    def __init__(self, ref: str, pin: Pin, parent):
        super().__init__(parent)
        self.endpoint = Endpoint(ref, pin.key)
        self.setPos(pin.x, pin.y)
        self.setZValue(2)
        self.setAcceptHoverEvents(True)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setToolTip(f"{ref} · {pin.label or pin.key} · {PIN_ROLES[pin.role]}")
        self.hovered = False
        self.highlighted = False
        self.no_connect = False
        self.compact = parent.component.kind in {"net_label", "sheet_port", "bus_tap"} or parent.component.kind in DISPLAY_ART

    def boundingRect(self):
        return QRectF(-8, -8, 16, 16)

    def paint(self, painter, option, widget=None):
        if self.no_connect:
            painter.setPen(QPen(NET_HIGHLIGHT if self.highlighted else SELECTION, 1.6))
            line(painter, -4, -4, 4, 4)
            line(painter, -4, 4, 4, -4)
            return
        if self.highlighted:
            painter.setPen(QPen(PAPER, 1.0 if self.compact else 1.2))
            painter.setBrush(NET_HIGHLIGHT)
            dot(painter, 0, 0, 2.8 if self.compact else 5.0)
            return
        painter.setPen(QPen(ACCENT if self.hovered else PIN, 1.0 if self.compact else 1.4))
        painter.setBrush(PAPER)
        radius = (2.3 if self.hovered else 1.6) if self.compact else (4.1 if self.hovered else 3.0)
        dot(painter, 0, 0, radius)

    def hoverEnterEvent(self, event):
        self.hovered = True
        self.update()

    def hoverLeaveEvent(self, event):
        self.hovered = False
        self.update()


class JunctionItem(QGraphicsItem):
    def __init__(self, ref: str, position: Point):
        super().__init__()
        self.endpoint = Endpoint(ref, "")
        self.setPos(*position)
        self.setZValue(2)
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setToolTip("Bağlantı noktası")
        self.highlighted = False

    def boundingRect(self):
        return QRectF(-8, -8, 16, 16)

    def paint(self, painter, option, widget=None):
        painter.setPen(QPen(SELECTION if self.isSelected() else PAPER, 1.6))
        painter.setBrush(NET_HIGHLIGHT if self.highlighted else ACCENT)
        dot(painter, 0, 0, 4.6)

    def itemChange(self, change, value):
        scene = self.scene()
        if scene is not None:
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
                return QPointF(*snap(value.x(), value.y()))
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
                scene.schematic.junctions[self.endpoint.ref] = round(value.x()), round(value.y())
                scene.update_component_wires(self.endpoint.ref)
        return super().itemChange(change, value)


class NoteItem(QGraphicsSimpleTextItem):
    def __init__(self, key: str, note: Note):
        super().__init__(note.text)
        self.key = key
        self.setPos(*note.position)
        self.setBrush(TEXT)
        self.setFont(QFont("Segoe UI", 11))
        self.setZValue(1)
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )

    def itemChange(self, change, value):
        scene = self.scene()
        if scene is not None:
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
                return QPointF(*snap(value.x(), value.y()))
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
                scene.schematic.notes[self.key] = Note((round(value.x()), round(value.y())), self.text())
        return super().itemChange(change, value)


class ComponentItem(QGraphicsItem):
    def __init__(self, component: Component, symbol: Symbol | None = None):
        super().__init__()
        self.component = component
        self.symbol = symbol if symbol is not None else SYMBOLS[component.kind]
        self.setZValue(1)
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setPos(*component.position)
        self.orient()
        if component.kind == "net_label":
            self.setToolTip(component.value)
        self.pins = {pin.key: PinItem(component.ref, pin, self) for pin in self.symbol.pins}

    def orient(self):
        component = self.component
        self.prepareGeometryChange()
        self.setTransform(QTransform().scale(-1 if component.mirror_x else 1, -1 if component.mirror_y else 1).rotate(component.rotation))

    def boundingRect(self):
        body = self.body_bounds()
        if self.quarter_turned():
            # The text is laid out in the page axes even when the symbol body is vertical.
            body = body.adjusted(-22, -22, 22, 22)
            if self.component.kind not in BOARD_TITLES:
                body = body.united(self.transform().inverted()[0].mapRect(self.side_label_box()))
        return body

    def quarter_turned(self):
        return abs(self.transform().m11()) < 0.5

    def side_label_box(self):
        visual = self.transform().mapRect(self.body_bounds())
        return QRectF(visual.right() + 5, -17, 120, 34)

    def body_bounds(self):
        if self.component.kind == "uno":
            return QRectF(-114, -159, 228, 310)
        if self.component.kind in BOARD_TITLES:
            top = min(pin.y for pin in self.symbol.pins)
            low = max(pin.y for pin in self.symbol.pins)
            side = max(abs(pin.x) for pin in self.symbol.pins) + 5
            return QRectF(-side, top - 16, 2 * side, low - top + 32)
        if self.component.kind in CATALOG_PANELS:
            body = self.panel_body()
            return body.adjusted(-24, -17, 24, 18)
        if self.component.kind == "net_label":
            return QRectF(NET_LABEL_BOUNDS)
        if self.component.kind == "sheet_port":
            return QRectF(-36, -12, 79, 24)
        if self.component.kind == "bus":
            return QRectF(-69, -21, 138, 25)
        if self.component.kind == "bus_tap":
            return QRectF(-18, -13, 56, 49)
        if self.component.kind in BJT_KINDS:
            return QRectF(-52, -49, 105, 98)
        if self.component.kind == "power_flag":
            return QRectF(-32, -29, 64, 48)
        if self.component.kind in {"ground", "vcc"}:
            return QRectF(-34, -40, 68, 80)
        if self.component.kind not in SYMBOLS:
            xs = [-64, 64, *(pin.x for pin in self.symbol.pins)]
            ys = [-32, 32, *(pin.y for pin in self.symbol.pins)]
            for x1, y1, x2, y2 in self.symbol.strokes:
                xs.extend((x1, x2))
                ys.extend((y1, y2))
            return QRectF(min(xs) - 8, min(ys) - 26, max(xs) - min(xs) + 16, max(ys) - min(ys) + 52)
        return QRectF(-62, -40, 124, 82)

    def shape(self):
        path = QPainterPath()
        if self.component.kind == "uno":
            path.addRoundedRect(QRectF(-93, -158, 186, 304), 8, 8)
        elif self.component.kind in BOARD_TITLES:
            path.addRoundedRect(self.body_bounds().adjusted(24, 1, -24, -1), 8, 8)
        elif self.component.kind in DISPLAY_ART:
            frame, _ = self.display_layout()
            path.addRoundedRect(frame, 5, 5)
            for block in self.display_pin_blocks():
                path.addRect(block)
        elif self.component.kind in CATALOG_PANELS:
            path.addRect(self.panel_body())
        elif self.component.kind in {"net_label", "power_flag", "sheet_port", "bus", "bus_tap"}:
            path.addRect(self.body_bounds())
        elif self.component.kind in BJT_KINDS:
            path.addRect(QRectF(-13, -35, 66, 70))
        elif self.component.kind in {"ground", "vcc"}:
            path.addRect(QRectF(-24, -24, 48, 52))
        elif self.component.kind not in SYMBOLS:
            path.addRect(self.body_bounds())
        else:
            path.addRect(QRectF(-43, -34, 86, 73))
        return path

    def paint(self, painter, option, widget=None):
        kind = self.component.kind
        if self.isSelected():
            painter.setPen(QPen(ACCENT, 1, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(20, 104, 79, 24))
            painter.drawRoundedRect(self.body_bounds().adjusted(2, 2, -2, -2), 6, 6)
        painter.setPen(QPen(STROKE, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if kind in BOARD_TITLES:
            self.draw_board(painter)
            return
        if kind in CATALOG_PANELS:
            self.draw_panel(painter)
            return
        if kind not in SYMBOLS:
            for stroke in self.symbol.strokes:
                line(painter, *stroke)
            bounds = self.body_bounds()
            self.draw_fields(painter, QRectF(bounds.left(), bounds.top(), bounds.width(), 18),
                             QRectF(bounds.left(), bounds.bottom() - 18, bounds.width(), 18))
            for pin in self.symbol.pins:
                self.label(painter, pin.label, QRectF(pin.x - 30, pin.y - 14, 60, 11), TEXT, 9)
            return
        if kind in {"net_label", "sheet_port"} and self.component.options.scope == "local":
            painter.setPen(QPen(STROKE, 1.6, Qt.PenStyle.DashLine))
        symbol_body(painter, kind)
        value = self.component.value
        if kind in {"ground", "vcc"}:
            self.marker_label(painter, "GND" if kind == "ground" else value, QRectF(-32, 10 if kind == "ground" else -22, 64, 14))
        elif kind == "net_label":
            self.marker_label(painter, value, QRectF(-24, -6.5, 52, 13), ACCENT, 10)
        elif kind == "sheet_port":
            arrow = {"input": "→", "output": "←", "bidirectional": "↔"}[self.component.options.direction]
            self.marker_label(painter, f"{arrow} {value}", QRectF(-23, -7, 52, 14), ACCENT, 10)
        elif kind == "bus":
            self.marker_label(painter, value, QRectF(-64, -20, 128, 18), NET_HIGHLIGHT, 12)
        elif kind == "bus_tap":
            self.marker_label(painter, value, QRectF(4, 1, 32, 16), NET_HIGHLIGHT, 9)
        elif kind == "power_flag":
            self.marker_label(painter, value, QRectF(-32, -29, 64, 14), ACCENT, 10)
        elif kind in BJT_KINDS:
            self.label(painter, "B", QRectF(-42, -18, 18, 15), STROKE, 12)
            self.label(painter, "C", QRectF(35, -34, 18, 15), STROKE, 12)
            self.label(painter, "E", QRectF(35, 19, 18, 15), STROKE, 12)
            self.draw_fields(painter, QRectF(-47, -49, 100, 15), QRectF(-47, 34, 100, 15))
        elif kind in HC00_GATE_KINDS or kind == HC00_UNITS["E"]:
            alignment = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            is_power_unit = kind == HC00_UNITS["E"]
            for pin in self.symbol.pins:
                left = pin.x < 0
                label = f"{pin.key} {pin.label}" if is_power_unit else pin.key
                label_x = -21 if is_power_unit else (-43 if left else 33)
                label_y = pin.y if is_power_unit else pin.y - 8
                self.label(painter, label, QRectF(label_x, label_y - 6, 54 if is_power_unit else 18, 12), PIN, 10, alignment)
            self.draw_fields(painter, QRectF(-55, -40, 110, 12), QRectF(-59, 28, 118, 12))
        else:
            self.draw_fields(painter, QRectF(-55, -38, 110, 14), QRectF(-59, 24, 118, 16))

    def label(self, painter, value, rect, color=TEXT, size=11, alignment=Qt.AlignmentFlag.AlignCenter):
        painter.save()
        painter.translate(rect.center())
        painter.setWorldTransform(self.transform().inverted()[0], True)
        text(painter, value, QRectF(-rect.width() / 2, -rect.height() / 2, rect.width(), rect.height()), color, size, alignment)
        painter.restore()

    def sheet_label(self, painter, value, rect, color=TEXT, size=11, alignment=Qt.AlignmentFlag.AlignCenter):
        painter.save()
        painter.setWorldTransform(self.transform().inverted()[0], True)
        text(painter, value, rect, color, size, alignment)
        painter.restore()

    def marker_label(self, painter, value, rect, color=TEXT, size=11):
        if self.quarter_turned():
            self.sheet_label(painter, value, self.side_label_box(), color, size, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        else:
            self.label(painter, value, rect, color, size)

    def draw_fields(self, painter, ref_box, value_box):
        if self.quarter_turned():
            side = self.side_label_box()
            ref_box = QRectF(side.left(), -16, side.width(), 15)
            value_box = QRectF(side.left(), 0, side.width(), 16)
            align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        else:
            align = Qt.AlignmentFlag.AlignCenter
        self.sheet_label(painter, self.component.ref, ref_box, ACCENT, alignment=align)
        self.sheet_label(painter, self.component.value, value_box, alignment=align)

    def draw_board(self, painter):
        original = self.component.kind == "uno"
        board = QRectF(-93, -157, 186, 303) if original else self.body_bounds().adjusted(23, 2, -23, -2)
        painter.setPen(QPen(QColor("#4f8b87"), 1.4))
        painter.setBrush(QColor("#e7f2e8"))
        painter.drawRoundedRect(board, 10, 10)
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        for pin in self.symbol.pins:
            inside = board.left() if pin.x < 0 else board.right()
            painter.setPen(QPen(PIN, 1.2))
            line(painter, pin.x, pin.y, inside, pin.y)
            if self.quarter_turned():
                lane = round(pin.y / 16) % 4
                inset = 10 + 12 * lane
                center_x = inside + (inset if pin.x < 0 else -inset)
                self.label(painter, pin.label, QRectF(center_x - 30, pin.y - 6, 60, 12), STROKE, 8)
            else:
                mirrored = self.transform().m11() < 0
                on_left = pin.x < 0
                width = 62 if original else 69
                x = inside + 6 if on_left else inside - width - 6
                self.label(painter, pin.label, QRectF(x, pin.y - 7, width, 14), STROKE, 9, left if on_left != mirrored else right)
        name, model = BOARD_TITLES[self.component.kind]
        self.sheet_label(painter, name, QRectF(-50, -36, 100, 24), ACCENT, 17)
        self.sheet_label(painter, model, QRectF(-55, -13, 110, 20), ACCENT, 11)
        self.sheet_label(painter, self.component.ref, QRectF(-28, 9, 56, 20), TEXT, 12)
        self.sheet_label(painter, self.component.value, QRectF(-61, 29, 122, 16), TEXT, 9)

    def panel_body(self):
        pins = self.symbol.pins
        side = max(abs(pin.x) for pin in pins) - 20
        top = min(-32, min(pin.y for pin in pins) - 10)
        bottom = max(32, max(pin.y for pin in pins) + 10)
        body = QRectF(-side, top, 2 * side, bottom - top)
        if self.component.kind in DISPLAY_ART:
            frame, _ = self.display_layout()
            return body.united(frame.adjusted(-2, -2, 2, 2))
        return body

    def display_layout(self):
        art = DISPLAY_ART[self.component.kind]
        frame = display_frame(art)
        height = 110 if art[0] == "matrix" else 92
        scale = min(138 / frame.width(), height / frame.height())
        return QRectF(frame.left() * scale, frame.top() * scale, frame.width() * scale, frame.height() * scale), scale

    def display_pin_blocks(self):
        for sign in (-1, 1):
            pins = [pin for pin in self.symbol.pins if pin.x * sign > 0]
            if pins:
                x = pins[0].x - sign * 15
                top = min(pin.y for pin in pins) - 6
                yield QRectF(x - 4, top, 8, max(pin.y for pin in pins) + 6 - top)

    def draw_display_panel(self, painter, art):
        body = self.panel_body()
        for block in self.display_pin_blocks():
            painter.setPen(QPen(PIN, .8))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(block, 2, 2)
        for pin in self.symbol.pins:
            left = pin.x < 0
            sign = -1 if left else 1
            inner = pin.x - sign * 15
            painter.setPen(QPen(PIN, 1))
            line(painter, pin.x, pin.y, inner, pin.y)
            if self.quarter_turned():
                lane = round(pin.y / 16) % 4
                x = inner - sign * (15 + 11 * lane)
                rect = QRectF(x - 26, pin.y - 6, 52, 12)
                alignment = Qt.AlignmentFlag.AlignCenter
            else:
                rect = QRectF(inner + 7 if left else inner - 59, pin.y - 6, 52, 12)
                left_align = left != (self.transform().m11() < 0)
                alignment = (Qt.AlignmentFlag.AlignLeft if left_align else Qt.AlignmentFlag.AlignRight) | Qt.AlignmentFlag.AlignVCenter
            self.label(painter, pin.label, rect, STROKE, 9, alignment)
        _, scale = self.display_layout()
        painter.save()
        painter.scale(scale, scale)
        display_art(painter, art)
        painter.restore()
        self.draw_fields(painter, QRectF(-60, body.top() - 15, 120, 14), QRectF(-100, body.bottom() + 2, 200, 15))

    def draw_panel(self, painter):
        if art := DISPLAY_ART.get(self.component.kind):
            self.draw_display_panel(painter, art)
            return
        body = self.panel_body()
        painter.drawRoundedRect(body, 4, 4)
        for pin in self.symbol.pins:
            left = pin.x < 0
            edge_x = body.left() if left else body.right()
            painter.setPen(QPen(PIN, 1.2))
            line(painter, pin.x, pin.y, edge_x, pin.y)
            if self.quarter_turned():
                lane = round(pin.y / 16) % 5
                inset = 10 + 11 * lane
                label_x = edge_x + (inset if left else -inset)
                rect = QRectF(label_x - 35, pin.y - 5, 70, 10)
                alignment = Qt.AlignmentFlag.AlignCenter
            else:
                width = 70
                rect = QRectF(edge_x + 5 if left else edge_x - width - 5, pin.y - 6, width, 12)
                left_align = left != (self.transform().m11() < 0)
                alignment = (Qt.AlignmentFlag.AlignLeft if left_align else Qt.AlignmentFlag.AlignRight) | Qt.AlignmentFlag.AlignVCenter
            self.label(painter, pin.label, rect, STROKE, 9, alignment)
        self.draw_fields(painter, QRectF(-60, body.top() - 15, 120, 14), QRectF(-100, body.bottom() + 2, 200, 15))

    def itemChange(self, change, value):
        scene = self.scene()
        if scene is not None:
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
                return QPointF(*snap(value.x(), value.y()))
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
                self.component.position = round(value.x()), round(value.y())
                scene.update_component_wires(self.component.ref)
        return super().itemChange(change, value)


class WireItem(QGraphicsPathItem):
    def __init__(self, wire: Wire):
        super().__init__()
        self.wire = wire
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.highlighted = False

    def shape(self):
        stroker = QPainterPathStroker()
        stroker.setWidth(12)
        return stroker.createStroke(self.path())

    def boundingRect(self):
        return self.path().boundingRect().adjusted(-6, -6, 6, 6)

    def paint(self, painter, option, widget=None):
        pen = QPen(ACCENT, 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        if self.isSelected():
            pen.setColor(SELECTION)
            pen.setWidthF(5.5 if self.highlighted else 2.7)
            if self.highlighted:
                painter.setPen(pen)
                painter.drawPath(self.path())
        if self.highlighted:
            pen.setColor(NET_HIGHLIGHT)
            pen.setWidthF(3.4)
        painter.setPen(pen)
        painter.drawPath(self.path())
