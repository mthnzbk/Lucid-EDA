from copy import deepcopy
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from ..sim_plot import LiveScopeDialog
from .graphics import ComponentItem, WireItem
from .model import Endpoint
from .network import build_network, readable_path
from .sim_extra import POT_KINDS, pot_ratio
from .sim_overlay import SimBadge, build_endpoint_trace_map, collect_alert_badges, collect_component_overlay
from .sim_power import evaluate_component_power
from .simulation import simulate


@dataclass(frozen=True)
class LiveSimFrame:
    time_s: float
    wire_voltages: dict
    led_currents: dict[str, float]
    node_badges: list[tuple[float, float, str]]
    display_lit: dict[str, frozenset]
    switch_states: dict[str, bool]
    meter_readings: dict[str, str] = None
    pot_pcts: dict[str, int] = None
    power_mw: dict[str, float] = None
    alerts: dict[str, str] = None
    component_readings: dict[str, str] = None
    component_tooltips: dict[str, str] = None


class LiveSimController(QObject):
    frame_ready = Signal(object)
    status_changed = Signal(str)
    traces_updated = Signal(object, object, object)
    stopped = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.timer = QTimer(self)
        self.timer.setInterval(75)
        self.timer.timeout.connect(self.step)
        self.switch_overrides: dict[str, bool] = {}
        self.pot_overrides: dict[str, int] = {}
        self.probed_trace: str | None = None
        self._last_times = ()
        self._last_v_traces: dict[str, tuple] = {}
        self._endpoint_trace: dict[Endpoint, str] = {}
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
        switch_states, pot_pcts = {}, {}
        for ref, comp in active_sheet.components.items():
            if comp.kind in {"switch", "button"}:
                if ref in self.switch_overrides:
                    closed = self.switch_overrides[ref]
                    comp.value = "ON" if closed else "OFF"
                else:
                    closed = comp.value.strip().upper().startswith("ON")
                switch_states[ref] = closed
            elif comp.kind in POT_KINDS:
                pct = self.pot_overrides.get(ref, round(pot_ratio(comp.value) * 100))
                pot_pcts[ref] = pct
                base = comp.value.split("%")[0].rsplit(None, 1)[0] if "%" in comp.value else (comp.value or "10 kΩ")
                comp.value = f"{base} {pct}%"

        network = build_network(cloned, module_pages, sheet_name)
        times, traces, displays = simulate(network, 0.02, 40, variant)

        v_traces = {t.name: t.samples for t in traces if t.unit == "V"}
        i_traces = {t.name: t.samples for t in traces if t.unit == "A"}

        active_path = () if sheet_name not in network.pages else (sheet_name,)
        if active_path not in network.pages:
            active_path = next(iter(network.pages))
        net_sheet = network.pages[active_path]

        endpoint_trace, net_badge_coords = build_endpoint_trace_map(network, active_path, v_traces)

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

        self._last_times = times
        self._last_v_traces = v_traces
        self._endpoint_trace = endpoint_trace
        meter_refs = {ref: comp.kind for ref, comp in net_sheet.components.items()
                      if comp.kind in {"voltmeter", "ammeter", "logic_probe"}}
        ammeter_traces = {
            ref: next((s for k, s in i_traces.items() if k.startswith(f"{readable_path(active_path)} · {ref} · ")), None)
            for ref, kind in meter_refs.items() if kind == "ammeter"
        }
        power_mw, alerts = evaluate_component_power(network, active_path, traces)
        alert_badges = collect_alert_badges(net_sheet, alerts)

        frames = []
        for step_idx, t_s in enumerate(times):
            wire_v = {}
            for wire in active_sheet.wires:
                t_name = endpoint_trace.get(wire.start) or endpoint_trace.get(wire.end)
                if t_name:
                    wire_v[wire] = v_traces[t_name][step_idx]
            led_c = {ref: abs(samples[step_idx]) for ref, samples in led_trace.items()}
            node_badges = [SimBadge(x, y - 14.5, f"{v_traces[n][step_idx]:.2f} V", kind="node") for x, y, n in net_badge_coords]
            comp_badges, comp_readings, comp_tooltips = collect_component_overlay(
                net_sheet, active_path, endpoint_trace, v_traces, i_traces, step_idx, variant=variant, alerts=alerts,
            )
            badges = node_badges + comp_badges + alert_badges
            disp_lit = {ref: f[step_idx] for ref, f in disp_map.items() if step_idx < len(f)}
            meters = {}
            for ref, kind in meter_refs.items():
                if kind == "voltmeter":
                    v1 = v_traces[endpoint_trace[Endpoint(ref, "1")]][step_idx] if Endpoint(ref, "1") in endpoint_trace else 0.0
                    v2 = v_traces[endpoint_trace[Endpoint(ref, "2")]][step_idx] if Endpoint(ref, "2") in endpoint_trace else 0.0
                    meters[ref] = f"{v1 - v2:.2f} V"
                elif kind == "ammeter":
                    cur_s = ammeter_traces.get(ref)
                    val = cur_s[step_idx] if cur_s else 0.0
                    meters[ref] = f"{val * 1000:.1f} mA" if abs(val) < 1.0 else f"{val:.2f} A"
                elif kind == "logic_probe":
                    ep = Endpoint(ref, "1")
                    if ep not in endpoint_trace:
                        meters[ref] = "?"
                    else:
                        v = v_traces[endpoint_trace[ep]][step_idx]
                        meters[ref] = "1" if v >= 2.2 else "0" if v <= 0.8 else "?"
            frames.append(LiveSimFrame(
                t_s, wire_v, led_c, badges, disp_lit, dict(switch_states), meters,
                dict(pot_pcts), power_mw, alerts, comp_readings, comp_tooltips,
            ))
        self.frames = frames
        self.cursor = -1
        self._emit_scope_traces()

    def _emit_scope_traces(self):
        if not self._last_times or not self._last_v_traces:
            self.traces_updated.emit((), [], None)
            return
        if self.probed_trace and self.probed_trace in self._last_v_traces:
            series = [(self.probed_trace, self._last_v_traces[self.probed_trace], "V")]
            self.traces_updated.emit(self._last_times, series, self.probed_trace)
        else:
            series = [(name, samples, "V") for name, samples in list(self._last_v_traces.items())[:6]]
            self.traces_updated.emit(self._last_times, series, None)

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
        msg = f"Canlı simülasyon · t = {frame.time_s * 1000:.2f} ms"
        if frame.alerts:
            first_alert = next(iter(frame.alerts.values()))
            msg += f"  |  🔥 Aşırı yük: {first_alert}"
        self.status_changed.emit(msg)
        return frame

    def stop(self):
        self.running = False
        self.timer.stop()
        self.frames.clear()
        self.switch_overrides.clear()
        self.pot_overrides.clear()
        self.probed_trace = None
        self.cursor = -1
        self.stopped.emit()
        self.status_changed.emit("Simülasyon durduruldu.")

    def _recompute_live(self):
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

    def adjust_potentiometer(self, ref: str, delta: int = 10):
        if self._source_fn is None:
            return
        pages, _, sheet_name, _ = self._source_fn()
        comp = pages[sheet_name].components.get(ref)
        if comp is None or comp.kind not in POT_KINDS:
            return
        cur = self.pot_overrides.get(ref, round(pot_ratio(comp.value) * 100))
        self.pot_overrides[ref] = max(5, min(95, cur + delta))
        self._recompute_live()

    def probe_wire(self, wire):
        if wire is None:
            self.probed_trace = None
        else:
            self.probed_trace = self._endpoint_trace.get(wire.start) or self._endpoint_trace.get(wire.end)
        self._emit_scope_traces()

    def toggle_switch(self, ref: str):
        if self._source_fn is None:
            return
        pages, _, sheet_name, _ = self._source_fn()
        comp = pages[sheet_name].components.get(ref)
        if comp is None or comp.kind not in {"switch", "button"}:
            return
        current = self.switch_overrides.get(ref, comp.value.strip().upper().startswith("ON"))
        self.switch_overrides[ref] = not current
        self._recompute_live()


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
        self.scope_btn = QPushButton("📈 Prob")
        self.status = QLabel("Hazır")
        for btn in (self.play_btn, self.pause_btn, self.step_btn, self.stop_btn, self.scope_btn):
            layout.addWidget(btn)
        layout.addWidget(self.status)
        self.scope_dialog = None
        self.play_btn.clicked.connect(lambda: self.controller.start())
        self.pause_btn.clicked.connect(self.controller.pause)
        self.step_btn.clicked.connect(self.controller.step)
        self.stop_btn.clicked.connect(self.controller.stop)
        self.scope_btn.clicked.connect(self.open_scope)
        self.controller.status_changed.connect(self.status.setText)
        self.controller.traces_updated.connect(self._sync_scope)

    def open_scope(self):
        if self.scope_dialog is None:
            self.scope_dialog = LiveScopeDialog(self)
            self.scope_dialog.all_btn.clicked.connect(lambda: self.controller.probe_wire(None))
        self.controller._emit_scope_traces()
        self.scope_dialog.show()
        self.scope_dialog.raise_()

    def _sync_scope(self, times, series, probed_name):
        if self.scope_dialog is not None and self.scope_dialog.isVisible():
            self.scope_dialog.update_traces(times, series, probed_name)


def handle_live_scene_click(scene, position, event) -> bool:
    if not scene.live_sim_active:
        return False
    hits = scene.items(position)
    comp = next((i for i in hits if isinstance(i, ComponentItem)), None)
    if comp is not None:
        if comp.component.kind in {"switch", "button"}:
            scene.live_switch_toggled.emit(comp.component.ref)
            return True
        if comp.component.kind in POT_KINDS:
            delta = -10 if (event.modifiers() & Qt.KeyboardModifier.ShiftModifier or event.button() == Qt.MouseButton.RightButton) else 10
            scene.live_pot_adjusted.emit(comp.component.ref, delta)
            return True
    wire_item = next((i for i in hits if isinstance(i, WireItem)), None)
    if wire_item is not None:
        scene.live_wire_probed.emit(wire_item.wire)
        return True
    return False


def apply_live_frame_to_scene(scene, frame):
    scene.live_sim_active = True
    for wire, item in scene.connections.items():
        item.live_voltage = frame.wire_voltages.get(wire)
        item.update()
    meters = frame.meter_readings or {}
    pots = frame.pot_pcts or {}
    tooltips = frame.component_tooltips or {}
    for item in scene.items():
        if hasattr(item, "live_glow"):
            ref = item.component.ref
            cur = frame.led_currents.get(ref, 0.0)
            item.live_glow = min(1.0, cur / 0.015) if cur > 0.0005 else 0.0
            item.live_lit = frame.display_lit.get(ref)
            item.live_closed = frame.switch_states.get(ref)
            item.live_reading = meters.get(ref, "")
            item.live_pot_pct = pots.get(ref)
            if ref in tooltips:
                if not hasattr(item, "_base_tooltip"):
                    item._base_tooltip = item.toolTip()
                item.setToolTip(tooltips[ref])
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
            item.live_reading = ""
            item.live_pot_pct = None
            if hasattr(item, "_base_tooltip"):
                item.setToolTip(item._base_tooltip)
                del item._base_tooltip
            item.update()
    scene.op_badges = []
    scene.update()
