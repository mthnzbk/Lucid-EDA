from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainterPath, QPainterPathStroker, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPathItem, QGraphicsSimpleTextItem

from .library import BOARD_TITLES, CATALOG_PANELS, DISPLAY_ART, PIN_ROLES, POWERED_GATE_KINDS, SYMBOLS, Pin, Symbol
from .model import Component, Endpoint, Note, Point, Wire, snap
from .packages import HC00_GATE_KINDS, HC00_UNITS
from .symbol_art import (
    ACCENT, BJT_KINDS, NET_HIGHLIGHT, NET_LABEL_BOUNDS, PAPER, PIN, SELECTION, STROKE, TEXT,
    display_art, display_frame, dot, edge, line, logic_gate, net_label_outline, symbol_body, text, transistor_body,
)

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
        scene = self.scene()
        if scene is not None and hasattr(scene, "net_name_resolver"):
            net = scene.net_name_resolver(self.endpoint)
            pin = self.parentItem().symbol.pins[[p.key for p in self.parentItem().symbol.pins].index(self.endpoint.pin)]
            base = f"{self.endpoint.ref} · {pin.label or pin.key} · {PIN_ROLES[pin.role]}"
            info = f"{base} · Net: {net}" if net else base
            self.setToolTip(info)
            scene.hint.emit(info)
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
        self.live_glow: float = 0.0
        self.live_lit = None
        self.live_closed: bool | None = None
        self.live_reading: str = ""
        self.live_pot_pct: int | None = None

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
        if kind == "led" and self.live_glow > 0.05:
            alpha = min(210, int(60 + self.live_glow * 150))
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 90, 50, alpha))
            painter.drawEllipse(QRectF(-16, -16, 32, 32))
            painter.restore()
        elif kind in {"switch", "button"} and self.live_closed is not None:
            badge_col = QColor("#1e8e5a") if self.live_closed else QColor("#9e3d32")
            self.marker_label(painter, "ON" if self.live_closed else "OFF", QRectF(-18, -32, 36, 12), badge_col, 8)
        elif kind in {"potentiometer", "trimpot"} and self.live_pot_pct is not None:
            self.marker_label(painter, f"%{self.live_pot_pct}", QRectF(-20, -34, 40, 12), QColor("#0d7398"), 8)
        elif kind in {"voltmeter", "ammeter"}:
            caption = self.live_reading or ("V" if kind == "voltmeter" else "A")
            col = QColor("#7ef2c8") if self.live_reading else STROKE
            if self.live_reading:
                painter.save()
                painter.setBrush(QColor("#18262e"))
                painter.setPen(QPen(QColor("#0d7398"), 1))
                painter.drawRoundedRect(QRectF(-26, -11, 52, 22), 4, 4)
                painter.restore()
            self.label(painter, caption, QRectF(-26, -11, 52, 22), col, 8 if self.live_reading else 12)
        elif kind == "logic_probe":
            val = self.live_reading or "?"
            bg = QColor("#c9342a") if val == "1" else QColor("#2268b8") if val == "0" else QColor("#555d66")
            painter.save()
            painter.setBrush(bg)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QRectF(-12, -12, 24, 24), 3, 3)
            painter.restore()
            self.label(painter, val, QRectF(-12, -12, 24, 24), QColor("#ffffff"), 12)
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
        display_art(painter, art, self.live_lit or frozenset())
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
        self.net_label = ""
        self.live_voltage: float | None = None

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
        if self.live_voltage is not None:
            v = self.live_voltage
            color = "#d93829" if v >= 2.2 else "#2268b8" if v <= 0.4 and v >= -0.4 else "#7b46a8" if v < -0.4 else "#d4821c"
            pen.setColor(QColor(color))
            pen.setWidthF(2.6)
        if self.highlighted:
            pen.setColor(NET_HIGHLIGHT)
            pen.setWidthF(3.4)
        painter.setPen(pen)
        painter.drawPath(self.path())
        if self.net_label:
            points = self.scene().schematic.route_points(self.wire) if self.scene() else []
            if len(points) >= 2:
                best = max(zip(points, points[1:]), key=lambda s: abs(s[1][0] - s[0][0]) + abs(s[1][1] - s[0][1]))
                mx, my = (best[0][0] + best[1][0]) / 2, (best[0][1] + best[1][1]) / 2
                rect = QRectF(mx - 42, my - 13, 84, 12)
                text(painter, self.net_label, rect, NET_HIGHLIGHT if self.highlighted else TEXT, 9)
