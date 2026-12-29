from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from math import cos, floor, hypot, radians, sin

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF, QUndoCommand, QUndoStack
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFormLayout, QFrame, QGraphicsScene, QGraphicsView, QHBoxLayout,
    QLabel, QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from . import model
from .autorouter import (
    ObstacleMap, autoroute, compact, copper_rules, default_priorities, hard_violations,
    keeps_connections, manual_route, pad_size, point_in_outline, reroute, rip_up_automatic, segment_distance,
)
from .model import (
    Board, MechanicalHole, PadRef, Track, Via, board_holes, board_outline, check_board, copper_layers, hole_span,
    pad_drill_span, pad_position, ratsnest, rotate_point, validate_board,
)


COPPER = {"F.Cu": QColor("#e39858"), "B.Cu": QColor("#749bdc")}
ACTIVE_LAYER = {"F.Cu": "Üst bakır", "B.Cu": "Alt bakır"}
MODE_HINTS = {
    "select": "Bileşen, delik, via ve yol köşelerini sürükleyin. Seçili yolu, via'yı veya deliği Delete ile kaldırabilirsiniz.",
    "route": "Bağlı bir pad ile başlayın. Boş alana tıklamak köşe ekler. Boşluk tuşu köşe yönünü değiştirir.",
    "via": "Via eklemek için mevcut bakır yol veya pad üzerine tıklayın.",
    "hole": "Delik biçimini ve çapını ayarlayıp kartta yerini seçin. Esc seçme aracına döner.",
    "outline": "Çokgen kart sınırı için köşelere tıklayın; başlangıca veya sağ tuşa tıklayarak kapatın.",
    "measure": "Mesafe ölçmek için iki nokta tıklayın. Sağ tık ölçümü temizler, Esc seçme aracına döner.",
}
DRC_FILTERS = (
    ("Tüm kurallar", "all"),
    ("Kısa devre", "short"),
    ("Açıklık", "clearance"),
    ("Eksik bağlantı", "unrouted"),
    ("Kart sınırı / yasak bölge", "edge"),
    ("Delik / halka", "drill"),
)
DRC_RULE_GROUPS = {
    "short": {"short"},
    "clearance": {"clearance", "silk_clearance"},
    "unrouted": {"unrouted"},
    "edge": {"edge_clearance", "keepout", "courtyard"},
    "drill": {"drill", "annular_ring"},
}


def filter_drc_issues(issues, category):
    if not category or category == "all":
        return issues
    rules = DRC_RULE_GROUPS.get(category, {category})
    return tuple(issue for issue in issues if issue.rule in rules)


def suggested_nets_for_selection(board, selection, part):
    nets = {selection[1].net} if selection and selection[0] in {"track", "via"} else set()
    if part:
        nets.update(net.name for net in board.nets if any(pad.part == part.id for pad in net.pads))
    return nets


def toggled_copper_lock(board, selection):
    if selection is None or selection[0] not in ("track", "via"):
        return None
    kind, item = selection
    field = "tracks" if kind == "track" else "vias"
    items = list(getattr(board, field))
    idx = items.index(item)
    items[idx] = replace(item, locked=not item.locked)
    return replace(board, **{field: tuple(items)}), kind, items[idx]
SURROUND = QColor("#232d35")
BOARD = QColor("#2a4844")
DRILL = QColor("#162b29")
SILK = QColor("#e1e5d3")
SELECTED = QColor("#fff09a")
AIRWIRE = QColor("#d3e2ae")
ISSUE = QColor("#ffad76")
BLOCKED = QColor("#ff8080")
ROUTER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pcb-route")


def qpoint(point):
    return QPointF(*point)


def segment_projection(point, start, end):
    dx, dy = end[0] - start[0], end[1] - start[1]
    length_squared = dx * dx + dy * dy
    if length_squared == 0:
        return start, hypot(point[0] - start[0], point[1] - start[1])
    fraction = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length_squared
    fraction = min(1.0, max(0.0, fraction))
    closest = start[0] + dx * fraction, start[1] + dy * fraction
    return closest, hypot(point[0] - closest[0], point[1] - closest[1])


def path_through(points):
    path = QPainterPath(qpoint(points[0]))
    for point in points[1:]:
        path.lineTo(qpoint(point))
    return path


def rotated_local(part, point):
    angle = radians(part.rotation)
    dx, dy = point[0] - part.x, point[1] - part.y
    return dx * cos(angle) + dy * sin(angle), -dx * sin(angle) + dy * cos(angle)


@dataclass(frozen=True)
class CopperHit:
    point: tuple[float, float]
    net: str | None


@dataclass
class Route:
    net: str
    width: float
    points: list[tuple[float, float]]
    tracks: list[Track] = field(default_factory=list)
    vias: list[Via] = field(default_factory=list)


@dataclass(frozen=True)
class Drag:
    kind: str
    item: object
    origin: tuple[float, float]
    index: int = -1


@dataclass(frozen=True)
class Attachment:
    net: str
    layers: tuple[str, ...]
    before: tuple[float, float]
    after: tuple[float, float]
    radius: float


def new_link(start, end, axis=None):
    if axis == 0:
        return compact((start, (start[0], end[1]), end))
    if axis == 1:
        return compact((start, (end[0], start[1]), end))
    return compact((start, end))


def track_length_axis(a, b):
    if abs(a[1] - b[1]) < 1e-8:
        return 0
    if abs(a[0] - b[0]) < 1e-8:
        return 1
    return None


def matches_attachment(track, point, attachment):
    return (track.net == attachment.net and track.layer in attachment.layers
            and hypot(point[0] - attachment.before[0], point[1] - attachment.before[1])
            <= attachment.radius + track.width / 2 + 1e-7)


def pad_distance(part, pad, point):
    center = pad_position(part, pad)
    x, y = rotate_point(point[0] - center[0], point[1] - center[1], -(pad.angle + part.rotation))
    width, height = pad_size(pad)
    if pad.shape == "circle":
        return max(0., hypot(x, y) - width / 2)
    if pad.shape == "hexagon":
        # Exact distance to regular flat-top hexagon of circumradius r = width / 2
        r = width / 2
        ax, ay = abs(x), abs(y)
        return max(0., max(ay - r * 0.8660254, ax * 0.5 + ay * 0.8660254 - r * 0.8660254))
    if pad.shape == "oval":
        radius = min(width, height) / 2
        return max(0., hypot(max(0., abs(x) - max(0., width / 2 - radius)),
                            max(0., abs(y) - max(0., height / 2 - radius))) - radius)
    return hypot(max(0., abs(x) - width / 2), max(0., abs(y) - height / 2))


def move_track_attachments(tracks, anchors, orthogonal):
    changed, branches = [], []
    for track in tracks:
        relevant = [anchor for anchor in anchors if track.net == anchor.net and track.layer in anchor.layers]
        if not relevant or track.locked:
            changed.append(track)
            continue
        first, *middle, last = track.points
        start = min((anchor for anchor in relevant if matches_attachment(track, first, anchor)),
                    key=lambda anchor: hypot(first[0] - anchor.before[0], first[1] - anchor.before[1]), default=None)
        finish = min((anchor for anchor in relevant if matches_attachment(track, last, anchor)),
                     key=lambda anchor: hypot(last[0] - anchor.before[0], last[1] - anchor.before[1]), default=None)
        new_first, new_last = start.after if start else first, finish.after if finish else last
        if not (start or finish):
            points = track.points
        elif middle:
            left = new_link(new_first, middle[0], track_length_axis(first, middle[0]) if orthogonal and start else None)
            right = new_link(new_last, middle[-1], track_length_axis(last, middle[-1]) if orthogonal and finish else None)
            points = compact((*left, *middle[1:-1], *reversed(right)))
        else:
            axis = track_length_axis(first, last) if orthogonal and (start or finish) else None
            points = new_link(new_first, new_last, axis)
        if len(points) > 1:
            changed.append(replace(track, points=points))
        for anchor in relevant:
            if anchor in (start, finish):
                continue
            point, distance = min((segment_projection(anchor.before, a, b) for a, b in zip(track.points, track.points[1:])),
                                  key=lambda result: result[1])
            if distance <= anchor.radius + track.width / 2 + 1e-7 and point != anchor.after:
                branches.append(replace(track, points=(point, anchor.after)))
    return tuple((*changed, *dict.fromkeys(branches)))


class BoardEdit(QUndoCommand):
    def __init__(self, editor, before, after, label):
        super().__init__(label)
        self.editor, self.before, self.after = editor, before, after

    def redo(self):
        self.editor.show_board(self.after, notify=True)

    def undo(self):
        self.editor.show_board(self.before, notify=True)



def edit_route_priorities_dialog(parent, board, current, counts):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Otomatik yol öncelikleri")
    dialog.resize(390, 420)
    layout = QVBoxLayout(dialog)
    instruction = QLabel("Öncelikli netleri işaretleyin ve sıralamak için sürükleyin.")
    instruction.setWordWrap(True)
    layout.addWidget(instruction)
    nets = QListWidget()
    nets.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
    nets.setDefaultDropAction(Qt.DropAction.MoveAction)
    layout.addWidget(nets)
    remaining = sorted(net.name for net in board.nets if net.name not in current)
    for net in (*current, *remaining):
        item = QListWidgetItem(f"{net}  ·  {counts.get(net, 0)} açık bağlantı", nets)
        item.setData(Qt.ItemDataRole.UserRole, net)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked if net in current else Qt.CheckState.Unchecked)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QDialogButtonBox.StandardButton.Save).setText("Uygula")
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Vazgeç")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return tuple(
            nets.item(row).data(Qt.ItemDataRole.UserRole)
            for row in range(nets.count())
            if nets.item(row).checkState() == Qt.CheckState.Checked
        )
    return None


def choose_reroute_nets_dialog(parent, board, suggested):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Netleri yeniden döşe")
    dialog.resize(390, 420)
    layout = QVBoxLayout(dialog)
    description = QLabel("Seçtiğiniz netlerin otomatik yolları yeniden hesaplanır. Elle çizilen yollar korunur.")
    description.setWordWrap(True)
    layout.addWidget(description)
    checklist = QListWidget()
    for net in sorted(item.name for item in board.nets):
        row = QListWidgetItem(net, checklist)
        row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        row.setCheckState(Qt.CheckState.Checked if net in suggested else Qt.CheckState.Unchecked)
    layout.addWidget(checklist, 1)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Yeniden döşe")
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Vazgeç")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return frozenset(
            checklist.item(row).text()
            for row in range(checklist.count())
            if checklist.item(row).checkState() == Qt.CheckState.Checked
        )
    return None
