from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QGraphicsView

from .model import snap
from .quick_add import SYMBOL_MIME


class SchematicView(QGraphicsView):
    cursor_moved = Signal(float, float)

    def __init__(self, scene, parent=None):
        super().__init__(scene, parent)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setAcceptDrops(True)
        self.pan_position: QPoint | None = None

    def update_cursor(self, tool):
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor if tool == "select" else Qt.CursorShape.CrossCursor)

    def show_all(self):
        self.resetTransform()
        scene = self.scene()
        if scene.parts or scene.notes or scene.junction_items:
            bounds = QRectF()
            for item in (*scene.parts.values(), *scene.notes.values(), *scene.junction_items.values(), *scene.connections.values()):
                bounds = bounds.united(item.sceneBoundingRect())
            bounds = bounds.adjusted(-48, -56, 48, 56)
            viewport = self.viewport().size()
            scale = min(1.45, viewport.width() / bounds.width(), viewport.height() / bounds.height())
            self.scale(scale, scale)
            self.centerOn(bounds.center())
        else:
            self.centerOn(0, 0)

    def zoom(self, factor: float):
        current = self.transform().m11()
        factor = max(.25, min(4.0, current * factor)) / current
        self.scale(factor, factor)

    def wheelEvent(self, event):
        self.zoom(1.16 ** (event.angleDelta().y() / 120))
        event.accept()

    def leaveEvent(self, event):
        scene = self.scene()
        if scene is not None and scene.placement_preview is not None:
            scene.placement_preview.hide()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self.pan_position = event.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.pan_position is not None:
            point = event.position().toPoint()
            delta = point - self.pan_position
            self.pan_position = point
            horizontal, vertical = self.horizontalScrollBar(), self.verticalScrollBar()
            horizontal.setValue(horizontal.value() - delta.x())
            vertical.setValue(vertical.value() - delta.y())
            event.accept()
            return
        super().mouseMoveEvent(event)
        pt = self.mapToScene(event.position().toPoint())
        self.cursor_moved.emit(pt.x(), pt.y())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self.pan_position = None
            self.update_cursor(self.scene().tool)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(SYMBOL_MIME):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat(SYMBOL_MIME):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasFormat(SYMBOL_MIME):
            kind = bytes(event.mimeData().data(SYMBOL_MIME)).decode("utf-8", errors="ignore")
            point = snap(*self.mapToScene(event.position().toPoint()).toTuple())
            self.scene().place_symbol_at(kind, point)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)
