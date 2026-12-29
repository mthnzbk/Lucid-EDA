from dataclasses import replace
from math import hypot

from PySide6.QtCore import Qt

from ..i18n import format_length, format_pcb_coords

from .autorouter import ObstacleMap, compact, copper_rules
from .editor_helpers import (
    ACTIVE_LAYER, Attachment, Drag, Route, pad_distance, segment_projection, track_length_axis,
)
from .model import Track, Via, copper_layers, pad_position
from .pcb_router_pro import shove_blocking_tracks, smart_walkaround_route

class PcbInteractionMixin:
    def route_plan(self, end):
        start = self.route.points[-1]
        grid = self.editor.grid.currentData()
        angle = self.editor.route_angle.currentData()
        key = (self.layer, start, end, grid, self.x_first, self.route.width, angle)
        if key != self.preview_key:
            self.preview = smart_walkaround_route(self.route_space, self.layer, start, end, self.route.width, grid,
                                                  x_first=self.x_first, angle=angle)
            self.preview_key = key
        points, allowed = self.preview
        return compact((*self.route.points[:-1], *points)), allowed

    def route_blocker(self, points):
        return next((reason for a, b in zip(points, points[1:])
                     if (reason := self.route_space.blocker(self.layer, a, b, self.route.width / 2))), None)

    def route_click(self, point):
        target = self.copper_at(point)
        if self.route is None:
            if target is None or target.net is None:
                self.editor.hint("Başlamak için etkin katmanda bir nete bağlı pad, via veya bakır yol seçin.")
                return
            width, clearance = copper_rules(self.board, target.net, self.editor.track_width.value())
            self.route = Route(target.net, width, [target.point])
            self.route_space = ObstacleMap(self.board, target.net, clearance)
            self.editor.hint(f"{target.net} · Köşe eklemek için boş alana tıklayın. V katman değiştirir.")
        elif target and target.net != self.route.net:
            obstacle = target.net or "Bağlı olmayan veya başka katmandaki pad"
            self.editor.hint(f"{obstacle} hedefi {self.route.net} netine bağlanamaz.")
        else:
            points, allowed = self.route_plan(target.point if target else self.snap_on_board(point))
            base_board = self.board
            if not allowed and len(points) > 1:
                cand = Track(self.route.net, self.layer, self.route.width, points)
                shoved_board, shoved_n = shove_blocking_tracks(self.board, cand, self.route_space.clearance)
                if shoved_n > 0:
                    base_board = shoved_board
                    allowed = True
            if not allowed:
                reason = self.route_blocker(points)
                self.editor.hint(f"Yolu engelliyor · {reason}." if reason else
                                 "Bu noktaya etkin katmanda kurallara uygun yol bulunamadı.")
                self.viewport().update()
                return
            if target and (len(points) > 1 or self.route.tracks):
                current = (Track(self.route.net, self.layer, self.route.width, points),) if len(points) > 1 else ()
                tracks = (*base_board.tracks, *self.route.tracks, *current)
                vias = (*base_board.vias, *self.route.vias)
                if self.editor.commit_route_edit((replace(base_board, tracks=tracks, vias=vias),), "PCB yolu çiz"):
                    self.editor.hint("Yol eklendi. Bir sonraki yol için bağlı bir pad seçin.")
            else:
                self.route.points[:] = points
        self.viewport().update()

    def put_via(self, point):
        if self.route is not None:
            position = self.snap_on_board(point)
            via = Via(self.route.net, *position, diameter=self.route_space.via_diameter,
                      drill=self.route_space.via_drill)
            if self.via_at(position) or any((via.x, via.y) == position for via in self.route.vias):
                self.editor.hint("Bu konumda zaten via var.")
                return
            if self.drill_at(position, via.drill):
                self.editor.hint("Via konumu mevcut bir delikle çakışıyor.")
                return
            points, allowed = self.route_plan(position)
            hit = self.copper_at(position)
            if hit is not None and hit.net != self.route.net:
                self.editor.hint("Via için bu nete ait bir konum veya boş alan seçin.")
                return
            if not allowed or not self.route_space.can_switch(position):
                reason = self.route_blocker(points) if not allowed else next((reason for side in copper_layers(self.board)
                    if (reason := self.route_space.blocker(side, position, position, via.diameter / 2))), None)
                self.editor.hint(f"Via konumunu engelliyor · {reason}." if reason else
                                 "Via için yol veya mevcut deliklerle gereken açıklık sağlanamadı.")
                return
            if len(points) > 1:
                self.route.tracks.append(Track(self.route.net, self.layer, self.route.width, points))
            self.route.vias.append(via)
            self.route_space.drills.append((position, position, via.drill / 2))
            self.route.points[:] = [position]
            layers = copper_layers(self.board)
            self.editor.change_layer(layers[(layers.index(self.layer) + 1) % len(layers)], keep_route=True)
            self.editor.hint(f"{self.route.net} · Via eklendi. {ACTIVE_LAYER[self.layer]} katmanında devam edin.")
        else:
            hit = self.copper_at(point)
            if hit is None or hit.net is None or self.via_at(hit.point) is not None:
                self.editor.hint("Via eklemek için bir nete ait bakır yol veya pad seçin.")
                return
            _, clearance = copper_rules(self.board, hit.net)
            space = ObstacleMap(self.board, hit.net, clearance)
            via = Via(hit.net, *hit.point, diameter=space.via_diameter, drill=space.via_drill)
            if self.drill_at(hit.point, via.drill):
                self.editor.hint("Via konumu mevcut bir delikle çakışıyor.")
                return
            self.editor.commit_route_edit((replace(self.board, vias=(*self.board.vias, via)),), "Via ekle")
        self.viewport().update()

    def cancel_route(self):
        self.route = None
        self.route_space = None
        self.preview_key = self.preview = None
        self.viewport().setToolTip("")
        self.viewport().update()

    def select_at(self, point, *, shift=False, ctrl=False):
        self.marked_point = None
        hit_pad = self.pad_at(point)
        if hit_pad is not None and (
            ctrl
            or (self.selection == ("part", hit_pad[0].id))
            or (self.selection and self.selection[0] == "pad" and self.selection[1][0] == hit_pad[0].id)
        ):
            part, pad = hit_pad
            self.multi_parts = {part.id}
            self.selection = ("pad", (part.id, pad.number))
            self.drag = None
            self.editor.hint(f"{part.ref}.{pad.number} · {pad.shape} · Çift tıkla veya sağ tıkla düzenle")
            self.editor.part_selected.emit(part)
            self.editor.part_tools.refresh(part, self.multi_parts, selected_pad=pad)
            return
        hole = self.hole_at(point)
        part = self.part_at(point) if hole is None else None
        if shift and part is not None:
            if self.selection and self.selection[0] == "part":
                self.multi_parts.add(self.selection[1])
            if part.id in self.multi_parts:
                self.multi_parts.remove(part.id)
            else:
                self.multi_parts.add(part.id)
            self.selection = ("part", part.id)
            self.drag = None
            self.editor.hint(f"{len(self.multi_parts)} bileşen seçili. Sağ panelden hizalayabilirsiniz.")
            self.editor.part_selected.emit(part)
            self.editor.part_tools.refresh(part, self.multi_parts)
            return
        self.multi_parts = {part.id} if part is not None else set()
        if hole is not None:
            self.selection = ("hole", hole)
            self.drag = Drag("hole", hole, point)
            self.editor.hint(f"Ø{hole.diameter:g} mm montaj deliği · Taşımak için sürükleyin, kaldırmak için Delete.")
        elif part is not None:
            self.selection = ("part", part.id)
            self.drag = Drag("part", part, point)
            self.editor.hint(f"{part.ref} · {part.value} · {part.footprint.name} · {part.x:.2f}, {part.y:.2f} mm")
        elif silk := self.silk_at(point):
            self.selection = ("silk", silk)
            self.drag = Drag("silk", silk, point)
            self.editor.hint(f"Silkscreen: {silk.text} · Taşımak için sürükleyin, R döndürür, Delete siler.")
        elif graphic := self.graphic_at(point):
            self.selection = ("graphic", graphic)
            self.drag = Drag("graphic", graphic, point)
            self.editor.hint(f"Grafik: {graphic.name} · Taşımak için sürükleyin, Delete siler.")
        elif via := self.via_at(point):
            self.selection = ("via", via)
            self.drag = None if via.locked else Drag("via", via, point)
            self.editor.hint(f"{via.net} · Via · ⌀{via.diameter:.2f} mm · Taşımak için sürükleyin.")
        elif hit := self.track_at(point):
            track, _ = hit
            self.selection = ("track", track)
            tolerance = self.pick_tolerance() * 1.4
            corners = [(hypot(x - point[0], y - point[1]), i) for i, (x, y) in enumerate(track.points[1:-1], 1)]
            distance, index = min(corners, default=(float("inf"), -1))
            if distance <= tolerance:
                self.drag = Drag("vertex", track, point, index)
            else:
                segment = min(enumerate(zip(track.points, track.points[1:])),
                              key=lambda entry: segment_projection(point, *entry[1])[1])[0]
                self.drag = Drag("segment", track, point, segment)
            self.editor.hint(f"{track.net} · {ACTIVE_LAYER[track.layer]} · {format_length(track.width)} · Köşe veya yol parçasını sürükleyin.")
            if track.locked:
                self.drag = None
        else:
            self.selection = None
            self.drag = None
            self.editor.hint("Bileşenleri sürükleyin. Yol çizmek için Y tuşuna basın.")
        self.editor.part_selected.emit(part)
        self.editor.part_tools.refresh(part, self.multi_parts)
        if self.selection and self.selection[0] in ("track", "via") and self.selection[1].locked:
            self.editor.hint("Seçili bakır kilitli. Düzenlemek için kilidi açın.")

    def moved_track(self, drag, delta):
        track, index = drag.item, drag.index
        points = track.points
        if drag.kind == "vertex":
            x, y = points[index]
            updated = compact((*points[:index], (x + delta[0], y + delta[1]), *points[index + 1:]))
        else:
            a, b = points[index:index + 2]
            axis = track_length_axis(a, b)
            if axis is not None:
                delta = (0., delta[1]) if axis == 0 else (delta[0], 0.)
            if not any(delta):
                return self.board
            start, end = a if index == 0 else None, b if index + 1 == len(points) - 1 else None
            shifted = tuple((p[0] + delta[0], p[1] + delta[1]) for p in (a, b))
            updated = compact((*points[:index], *((start,) if start else ()), *shifted,
                               *((end,) if end else ()), *points[index + 2:]))
        if len(updated) < 2:
            return self.board
        position = self.board.tracks.index(track)
        tracks = (*self.board.tracks[:position], replace(track, points=updated, automatic=False), *self.board.tracks[position + 1:])
        return replace(self.board, tracks=tracks)

    def drag_candidate(self, drag, delta, orthogonal=True):
        if not any(delta):
            return self.board
        item = drag.item
        if drag.kind == "part":
            updated = replace(item, x=item.x + delta[0], y=item.y + delta[1])
            return self.moved_part(item, updated, orthogonal)
        if drag.kind == "via":
            return self.moved_via(item, (item.x + delta[0], item.y + delta[1]), orthogonal)
        if drag.kind == "hole":
            moved = replace(item, x=item.x + delta[0], y=item.y + delta[1])
            return replace(self.board, holes=tuple(moved if hole == item else hole for hole in self.board.holes))
        if drag.kind == "silk":
            moved = replace(item, x=round(item.x + delta[0], 3), y=round(item.y + delta[1], 3))
            return replace(self.board, silk=tuple(moved if text == item else text for text in self.board.silk))
        if drag.kind == "graphic":
            moved = replace(item, x=round(item.x + delta[0], 3), y=round(item.y + delta[1], 3))
            return replace(self.board, graphics=tuple(moved if g == item else g for g in self.board.graphics))
        return self.moved_track(drag, delta)

    def cancel_drag(self):
        self.drag = self.drag_board = self.drag_point = None
        self.viewport().update()

    def scene_point(self, event):
        point = self.mapToScene(event.position().toPoint())
        return point.x(), point.y()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self.pan_position = event.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
        elif event.button() == Qt.MouseButton.RightButton and self.route is not None:
            self.cancel_route()
            self.editor.hint("Yol çizimi iptal edildi.")
        elif event.button() == Qt.MouseButton.RightButton and self.drag is not None:
            self.cancel_drag()
        elif event.button() == Qt.MouseButton.RightButton and self.editor.mode == "hole":
            self.editor.set_mode("select")
        elif event.button() == Qt.MouseButton.RightButton and self.editor.mode == "outline":
            if len(self.outline_draft) >= 3:
                self._commit_outline_draft()
            else:
                self.outline_draft.clear()
                self.editor.set_mode("select")
        elif event.button() == Qt.MouseButton.RightButton and self.editor.mode == "measure":
            if self.measure_start is not None:
                self.measure_start = self.measure_end = None
            else:
                self.editor.set_mode("select")
        elif event.button() == Qt.MouseButton.LeftButton:
            point = self.scene_point(event)
            self.pointer = point
            if self.editor.mode == "select":
                self.select_at(
                    point,
                    shift=bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier),
                    ctrl=bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier),
                )
            elif self.editor.mode == "hole":
                self.put_hole(point)
            elif self.editor.mode == "outline":
                pt = self.snap(point)
                if len(self.outline_draft) >= 3 and hypot(pt[0] - self.outline_draft[0][0], pt[1] - self.outline_draft[0][1]) <= 1.5:
                    self._commit_outline_draft()
                elif not self.outline_draft or pt != self.outline_draft[-1]:
                    self.outline_draft.append(pt)
                    self.editor.hint(f"Sınır köşesi #{len(self.outline_draft)}: {format_pcb_coords(pt[0], pt[1])} (kapatmak için başlangıca veya sağ tuşa tıkla)")
            elif self.editor.mode == "measure":
                pt = self.snap(point)
                if self.measure_start is None or self.measure_end is not None:
                    self.measure_start, self.measure_end = pt, None
                    self.editor.hint(f"Ölçüm başlangıcı: {format_pcb_coords(pt[0], pt[1])}")
                else:
                    self.measure_end = pt
                    dx, dy = pt[0] - self.measure_start[0], pt[1] - self.measure_start[1]
                    self.editor.hint(f"Ölçüm: {format_length(hypot(dx, dy))} (ΔX={format_length(dx)}, ΔY={format_length(dy)})")
            elif self.inside_board(point):
                if self.editor.mode == "route":
                    self.route_click(point)
                else:
                    self.put_via(point)
        else:
            super().mousePressEvent(event)
            return
        event.accept()
        self.viewport().update()

    def _commit_outline_draft(self):
        from .schema import _valid_polygon
        pts = list(self.outline_draft)
        self.outline_draft.clear()
        if len(pts) < 3:
            self.editor.set_mode("select")
            return
        min_x, min_y = min(x for x, _ in pts), min(y for _, y in pts)
        max_x, max_y = max(x for x, _ in pts), max(y for _, y in pts)
        norm = tuple((round(x - min_x, 3), round(y - min_y, 3)) for x, y in pts)
        w, h = round(max_x - min_x, 3), round(max_y - min_y, 3)
        if w < 1.0 or h < 1.0 or not _valid_polygon(norm):
            self.editor.hint("Geçersiz çokgen sınırı; kendini kesmeyen en az 3 köşe seçin.")
            self.editor.set_mode("select")
            return
        self.editor.commit(replace(self.board, width=w, height=h, outline=norm), "Özel çokgen kart sınırı")
        self.editor.set_mode("select")

    def mouseDoubleClickEvent(self, event):
        if self.editor.mode == "select" and event.button() == Qt.MouseButton.LeftButton:
            if hit := self.pad_at(self.scene_point(event)):
                part, pad = hit
                self.selection = ("pad", (part.id, pad.number))
                self.editor.edit_selected_pad(part, pad.number)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        if self.editor.mode == "select" and self.route is None and self.drag is None:
            if hit := self.pad_at(self.scene_point(event)):
                from PySide6.QtWidgets import QMenu
                from .pad_dialog import update_part_pad
                part, pad = hit
                self.selection = ("pad", (part.id, pad.number))
                self.editor.part_tools.refresh(part, {part.id}, selected_pad=pad)
                menu = QMenu(self)
                menu.addAction(f"Pad {pad.number} Düzenle…", lambda: self.editor.edit_selected_pad(part, pad.number))
                menu.addSeparator()
                for label, shape in (("Daire", "circle"), ("Kare", "square"), ("Altıgen", "hexagon"), ("Dikdörtgen", "rect"), ("Oval", "oval")):
                    def _apply_shape(_checked=False, s=shape):
                        w = max(pad.width, pad.diameter, 0.4)
                        h = w if s in {"circle", "square", "hexagon"} else max(pad.height, pad.diameter, 0.4)
                        new_pad = replace(pad, shape=s, width=w, height=h, diameter=min(w, h), radius=0.0)
                        updated = update_part_pad(self.board, part.id, pad.number, new_pad, apply_all=False)
                        if updated is not None:
                            self.editor.commit(updated, f"Pad {part.ref}.{pad.number} biçimi: {s}")
                    menu.addAction(label, _apply_shape)
                menu.exec(event.globalPos())
                event.accept()
                return
        super().contextMenuEvent(event)

    def mouseMoveEvent(self, event):
        if self.pan_position is not None:
            position = event.position().toPoint()
            delta = position - self.pan_position
            self.pan_position = position
            horizontal, vertical = self.horizontalScrollBar(), self.verticalScrollBar()
            horizontal.setValue(horizontal.value() - delta.x())
            vertical.setValue(vertical.value() - delta.y())
        else:
            self.pointer = self.scene_point(event)
            if self.drag is not None:
                delta = self.snap(tuple(a - b for a, b in zip(self.pointer, self.drag.origin)))
                if delta != self.drag_point:
                    self.drag_point = delta
                    self.drag_board = self.drag_candidate(self.drag, delta)
            elif self.route is not None and self.inside_board(self.pointer):
                target = self.copper_at(self.pointer)
                points, allowed = self.route_plan(target.point if target else self.snap_on_board(self.pointer))
                if target is not None and target.net != self.route.net:
                    reason = f"{target.net} farklı bir net." if target.net else "Hedef pad bu katmana bağlı değil."
                else:
                    reason = "" if allowed else (self.route_blocker(points) or "Kurallara uygun yol bulunamadı.")
                if self.viewport().toolTip() != reason:
                    self.viewport().setToolTip(reason)
            elif self.route is not None:
                self.viewport().setToolTip("İmleç kart sınırının dışında.")
            self.viewport().update()
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self.pan_position = None
            self.cursor_style()
        elif event.button() == Qt.MouseButton.LeftButton and self.drag is not None:
            drag, board, delta = self.drag, self.drag_board, self.drag_point
            self.cancel_drag()
            if board is not None and board != self.board and delta is not None:
                label = {"part": "PCB bileşenini taşı", "via": "Via taşı", "vertex": "Yol köşesini taşı",
                         "segment": "Yol parçasını taşı", "hole": "Montaj deliğini taşı",
                         "silk": "Silkscreen metnini taşı", "graphic": "Grafiği taşı"}[drag.kind]
                choices = (board, self.drag_candidate(drag, delta, False)) if drag.kind in {"part", "via"} else (board,)
                if drag.kind == "part":
                    updated = next(part for part in board.parts if part.id == drag.item.id)
                    self.editor.commit_part_move(choices, updated, label)
                else:
                    category = drag.kind if drag.kind in {"via", "hole", "silk", "graphic"} else "track"
                    collection = {"via": "vias", "hole": "holes", "silk": "silk", "graphic": "graphics", "track": "tracks"}[category]
                    index = getattr(self.board, collection).index(drag.item)
                    if self.editor.commit_route_edit(choices, label):
                        self.selection = (category, getattr(self.board, collection)[index])
        else:
            super().mouseReleaseEvent(event)
            return
        event.accept()
        self.viewport().update()

    def leaveEvent(self, event):
        self.pointer = None
        self.viewport().update()
        super().leaveEvent(event)

    def _commit_outline_draft(self):
        from .schema import _valid_polygon
        pts = list(self.outline_draft)
        self.outline_draft.clear()
        if len(pts) < 3:
            self.editor.set_mode("select")
            return
        min_x, min_y = min(x for x, _ in pts), min(y for _, y in pts)
        max_x, max_y = max(x for x, _ in pts), max(y for _, y in pts)
        norm = tuple((round(x - min_x, 3), round(y - min_y, 3)) for x, y in pts)
        w, h = round(max_x - min_x, 3), round(max_y - min_y, 3)
        if w < 1.0 or h < 1.0 or not _valid_polygon(norm):
            self.editor.hint("Geçersiz çokgen sınırı; kendini kesmeyen en az 3 köşe seçin.")
            self.editor.set_mode("select")
            return
        self.editor.commit(replace(self.board, width=w, height=h, outline=norm), "Özel çokgen kart sınırı")
        self.editor.set_mode("select")

    def mouseDoubleClickEvent(self, event):
        if self.editor.mode == "select" and event.button() == Qt.MouseButton.LeftButton:
            pt = self.scene_point(event)
            if (part := self.part_at(pt)) is not None:
                pad = min(part.footprint.pads, key=lambda p: pad_distance(part, p, pt), default=None)
                if pad is not None and pad_distance(part, pad, pt) <= 0.6:
                    self.selection = ("part", part.id)
                    self.editor.edit_selected_pad(part, pad)
                    event.accept()
                    return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):
        if not event.angleDelta().y():
            event.ignore()
            return
        scale = self.transform().m11()
        target = min(65, max(0.35, scale * 1.2 ** (event.angleDelta().y() / 120)))
        self.scale(target / scale, target / scale)
        event.accept()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space and self.route:
            self.x_first = not self.x_first
            self.viewport().update()
        elif event.key() == Qt.Key.Key_V and self.route:
            if self.pointer and self.inside_board(self.pointer):
                self.put_via(self.pointer)
            else:
                self.editor.hint("Via eklemek için imleci kart üzerinde bir konuma getirin.")
        else:
            action = {
                Qt.Key.Key_Escape: lambda: self.editor.set_mode("select"),
                Qt.Key.Key_Y: lambda: self.editor.set_mode("route"),
                Qt.Key.Key_V: lambda: self.editor.set_mode("via"),
                Qt.Key.Key_H: lambda: self.editor.set_mode("hole"),
                Qt.Key.Key_M: lambda: self.editor.set_mode("measure"),
                Qt.Key.Key_T: self.editor.add_silk_text,
                Qt.Key.Key_F: self.fit,
                Qt.Key.Key_R: self.rotate_selected,
                Qt.Key.Key_Delete: self.delete_selected,
            }.get(event.key())
            if action is None or event.modifiers() != Qt.KeyboardModifier.NoModifier:
                super().keyPressEvent(event)
                return
            action()
        event.accept()


