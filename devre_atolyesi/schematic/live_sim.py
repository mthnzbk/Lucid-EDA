from copy import deepcopy
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from ..reports import named_net
from .model import Endpoint
from .network import build_network, readable_path
from .simulation import simulate


@dataclass(frozen=True)
class LiveSimFrame:
    time_s: float
    wire_voltages: dict
    led_currents: dict[str, float]
    node_badges: list[tuple[float, float, str]]
    display_lit: dict[str, frozenset]
    switch_states: dict[str, bool]


class LiveSimController(QObject):
    frame_ready = Signal(object)
    status_changed = Signal(str)
    stopped = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.timer = QTimer(self)
        self.timer.setInterval(75)
        self.timer.timeout.connect(self.step)
        self.switch_overrides: dict[str, bool] = {}
        self.frames: list[LiveSimFrame] = []
        self.cursor = -1
        self.running = False
        self._source_fn = None

    def set_source(self, source_fn):
        self._source_fn = source_fn

    def compile_frames(self):
        if self._source_fn is None:
            raise ValueError("Simülasyon kaynağı tanımlı değil.")
        pages, module_pages, sheet_name, variant = self._source_fn()
        cloned = {k: deepcopy(v) for k, v in pages.items()}
        active_sheet = cloned[sheet_name]
        switch_states = {}
        for ref, comp in active_sheet.components.items():
            if comp.kind in {"switch", "button"}:
                if ref in self.switch_overrides:
                    closed = self.switch_overrides[ref]
                    comp.value = "ON" if closed else "OFF"
                else:
                    closed = comp.value.strip().upper().startswith("ON")
                switch_states[ref] = closed

        network = build_network(cloned, module_pages, sheet_name)
        times, traces, displays = simulate(network, 0.02, 40, variant)

        v_traces = {t.name: t.samples for t in traces if t.unit == "V"}
        i_traces = {t.name: t.samples for t in traces if t.unit == "A"}

        active_path = () if sheet_name not in network.pages else (sheet_name,)
        if active_path not in network.pages:
            active_path = next(iter(network.pages))
        net_sheet = network.pages[active_path]

        endpoint_trace: dict[Endpoint, str] = {}
        net_badge_coords: list[tuple[float, float, str]] = []
        for group in network.nets:
            name = named_net(network, group)
            if not name:
                p0, ep0 = min((p, ep) for p, ep in group if ep.pin)
                name = f"{readable_path(p0)} · {ep0.ref}.{ep0.pin}"
            if name not in v_traces:
                continue
            placed = False
            for p, ep in group:
                if p == active_path and ep.pin and ep.ref in net_sheet.components:
                    endpoint_trace[ep] = name
                    if not placed:
                        x, y = net_sheet.position_of(ep)
                        net_badge_coords.append((x, y, name))
                        placed = True

        led_trace = {}
        for ref, comp in net_sheet.components.items():
            if comp.kind == "led":
                prefix = f"{readable_path(active_path)} · {ref} · "
                match = next((k for k in i_traces if k.startswith(prefix)), None)
                if match:
                    led_trace[ref] = i_traces[match]

        disp_map = {}
        for d in displays:
            ref = d.name.split(" · ")[-1].strip()
            disp_map[ref] = d.frames

        frames = []
        for step_idx, t_s in enumerate(times):
            wire_v = {}
            for wire in active_sheet.wires:
                t_name = endpoint_trace.get(wire.start) or endpoint_trace.get(wire.end)
                if t_name:
                    wire_v[wire] = v_traces[t_name][step_idx]
            led_c = {ref: abs(samples[step_idx]) for ref, samples in led_trace.items()}
            badges = [(x, y, f"{v_traces[n][step_idx]:.2f} V") for x, y, n in net_badge_coords]
            disp_lit = {ref: f[step_idx] for ref, f in disp_map.items() if step_idx < len(f)}
            frames.append(LiveSimFrame(t_s, wire_v, led_c, badges, disp_lit, dict(switch_states)))
        self.frames = frames
        self.cursor = -1

    def start(self, source_fn=None):
        if source_fn is not None:
            self._source_fn = source_fn
        try:
            if not self.frames:
                self.compile_frames()
        except (ArithmeticError, ValueError) as error:
            self.stop()
            self.status_changed.emit(f"Simülasyon hatası: {error}")
            return False
        self.running = True
        self.timer.start()
        self.step()
        return True

    def pause(self):
        self.running = False
        self.timer.stop()
        self.status_changed.emit("Canlı simülasyon duraklatıldı.")

    def step(self):
        if not self.frames:
            try:
                self.compile_frames()
            except (ArithmeticError, ValueError) as error:
                self.stop()
                self.status_changed.emit(f"Simülasyon hatası: {error}")
                return None
        self.cursor = (self.cursor + 1) % len(self.frames)
        frame = self.frames[self.cursor]
        self.frame_ready.emit(frame)
        self.status_changed.emit(f"Canlı simülasyon · t = {frame.time_s * 1000:.2f} ms")
        return frame

    def stop(self):
        self.running = False
        self.timer.stop()
        self.frames.clear()
        self.switch_overrides.clear()
        self.cursor = -1
        self.stopped.emit()
        self.status_changed.emit("Simülasyon durduruldu.")

    def toggle_switch(self, ref: str):
        if self._source_fn is None:
            return
        pages, _, sheet_name, _ = self._source_fn()
        comp = pages[sheet_name].components.get(ref)
        if comp is None or comp.kind not in {"switch", "button"}:
            return
        current = self.switch_overrides.get(ref, comp.value.strip().upper().startswith("ON"))
        self.switch_overrides[ref] = not current
        was_running = self.running
        try:
            self.compile_frames()
        except (ArithmeticError, ValueError) as error:
            self.stop()
            self.status_changed.emit(f"Simülasyon hatası: {error}")
            return
        if was_running:
            self.running = True
            self.timer.start()
        self.step()


class LiveSimBar(QWidget):
    def __init__(self, controller: LiveSimController, parent=None):
        super().__init__(parent)
        self.controller = controller
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(3)
        self.play_btn = QPushButton("▶ Oynat")
        self.pause_btn = QPushButton("⏸ Duraklat")
        self.step_btn = QPushButton("⏭ Adım")
        self.stop_btn = QPushButton("⏹ Durdur")
        self.status = QLabel("Hazır")
        for btn in (self.play_btn, self.pause_btn, self.step_btn, self.stop_btn):
            layout.addWidget(btn)
        layout.addWidget(self.status)
        self.play_btn.clicked.connect(lambda: self.controller.start())
        self.pause_btn.clicked.connect(self.controller.pause)
        self.step_btn.clicked.connect(self.controller.step)
        self.stop_btn.clicked.connect(self.controller.stop)
        self.controller.status_changed.connect(self.status.setText)


def apply_live_frame_to_scene(scene, frame):
    scene.live_sim_active = True
    for wire, item in scene.connections.items():
        item.live_voltage = frame.wire_voltages.get(wire)
        item.update()
    for item in scene.items():
        if hasattr(item, "live_glow"):
            cur = frame.led_currents.get(item.component.ref, 0.0)
            item.live_glow = min(1.0, cur / 0.015) if cur > 0.0005 else 0.0
            item.live_lit = frame.display_lit.get(item.component.ref)
            item.live_closed = frame.switch_states.get(item.component.ref)
            item.update()
    scene.op_badges = frame.node_badges
    scene.update()


def clear_live_sim_on_scene(scene):
    scene.live_sim_active = False
    for item in scene.connections.values():
        item.live_voltage = None
        item.update()
    for item in scene.items():
        if hasattr(item, "live_glow"):
            item.live_glow = 0.0
            item.live_lit = None
            item.live_closed = None
            item.update()
    scene.op_badges = []
    scene.update()
