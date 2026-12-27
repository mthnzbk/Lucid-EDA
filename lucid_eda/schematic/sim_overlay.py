from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPen

from ..reports import named_net
from .library import CATALOG_PANELS
from .model import SCHEMATIC_MARKERS, VIRTUAL_INSTRUMENTS, Endpoint
from .network import readable_path
from .sim_extra import OPAMP_PINS, POT_KINDS, REGULATORS
from .sim_models import BIPOLAR, CAPACITORS, DIODES, MOSFETS, SWITCHES, VOLTAGE_SOURCES
from .symbol_art import BJT_KINDS

_BADGE_STYLES = {
    "node": (QColor("#0d7398"), QColor("#f4fbfd"), QColor("#0b4c66"), 15.0, 10.0, 42.0),
    "component": (QColor("#14684f"), QColor("#eef8f3"), QColor("#104d3a"), 15.0, 10.0, 44.0),
    "alert": (QColor("#c0392b"), QColor("#fff0ed"), QColor("#9e2418"), 16.0, 12.0, 54.0),
}
_BADGE_ORDER = {"node": 0, "component": 1, "alert": 2}


@dataclass(frozen=True)
class SimBadge:
    x: float
    y: float
    text: str
    kind: str = "node"
    align: str = "center"


def format_voltage(volts: float) -> str:
    if abs(volts) < 1e-4:
        return "0.00 V"
    if abs(volts) < 0.1:
        return f"{volts * 1000:.1f} mV"
    if abs(volts) < 100.0:
        return f"{volts:.2f} V"
    return f"{volts:.1f} V"


def format_current(amps: float) -> str:
    if abs(amps) < 1e-7:
        return "0 mA"
    if abs(amps) < 1e-3:
        ua = amps * 1e6
        return f"{ua:.0f} µA" if abs(ua) >= 100 else f"{ua:.1f} µA"
    if abs(amps) < 1.0:
        return f"{amps * 1000:.1f} mA"
    return f"{amps:.2f} A"


def format_power(watts: float) -> str:
    if abs(watts) < 1e-3:
        return f"{watts * 1e6:.0f} µW"
    if abs(watts) < 1.0:
        mw = watts * 1000.0
        return f"{mw:.0f} mW" if abs(mw) >= 100 else f"{mw:.1f} mW"
    return f"{watts:.2f} W"


def component_badge_anchor(sheet, comp, badge_kind: str = "component") -> tuple[float, float, str]:
    cx, cy = comp.position
    vertical = (comp.rotation % 180) == 90
    if vertical:
        if comp.kind in BJT_KINDS:
            side_x = cx + 54.0
        elif comp.kind in CATALOG_PANELS:
            pins = sheet.symbol(comp.kind).pins
            top = min(-32, min((p.y for p in pins), default=0) - 10)
            bottom = max(32, max((p.y for p in pins), default=0) + 10)
            side_x = cx + max(abs(top), abs(bottom)) + 23.0
        else:
            side_x = cx + 45.0
        return (side_x, cy - 26.0, "left") if badge_kind == "alert" else (side_x, cy + 25.5, "left")
    if comp.kind in BJT_KINDS:
        return (cx, cy - 58.0, "center") if badge_kind == "alert" else (cx, cy + 58.0, "center")
    if comp.kind in CATALOG_PANELS:
        pins = sheet.symbol(comp.kind).pins
        top = min(-32, min((p.y for p in pins), default=0) - 10)
        bottom = max(32, max((p.y for p in pins), default=0) + 10)
        return (cx, cy + top - 24.0, "center") if badge_kind == "alert" else (cx, cy + bottom + 26.0, "center")
    return (cx, cy - 48.0, "center") if badge_kind == "alert" else (cx, cy + 49.0, "center")


def build_endpoint_trace_map(network, active_path, v_traces) -> tuple[dict[Endpoint, str], list[tuple[float, float, str]]]:
    if active_path not in network.pages and network.pages:
        active_path = next(iter(network.pages))
    net_sheet = network.pages.get(active_path)
    if net_sheet is None:
        return {}, []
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
    return endpoint_trace, net_badge_coords


def collect_component_overlay(
    sheet, active_path, endpoint_trace, v_traces, i_traces, step_idx: int, variant: str = "", alerts=None,
) -> tuple[list[SimBadge], dict[str, str], dict[str, str]]:
    wired_refs = {ep.ref for w in sheet.wires for ep in w.endpoints}
    prefix = readable_path(active_path)
    alerts = alerts or {}
    badges: list[SimBadge] = []
    readings: dict[str, str] = {}
    tooltips: dict[str, str] = {}

    def pin_v(ref: str, key: str) -> float:
        t_name = endpoint_trace.get(Endpoint(ref, key))
        return v_traces[t_name][step_idx] if t_name in v_traces else 0.0

    def trace_i(name: str) -> float | None:
        samples = i_traces.get(name)
        return samples[step_idx] if samples is not None else None

    for ref, part in sheet.components.items():
        kind = part.kind
        if (
            ref not in wired_refs
            or kind in SCHEMATIC_MARKERS
            or kind in VIRTUAL_INSTRUMENTS
            or kind == "test_point"
            or part.options.source
            or variant in part.options.exclusions
        ):
            continue
        label = ""
        lines = [f"{ref} ({part.value})"] if part.value else [ref]

        if kind == "resistor":
            dv = abs(pin_v(ref, "1") - pin_v(ref, "2"))
            cur = abs(trace_i(f"{prefix} · {ref} · Akım") or 0.0)
            label = f"{format_voltage(dv)} · {format_current(cur)}"
            lines.extend((f"Gerilim düşümü: {format_voltage(dv)}", f"Akım: {format_current(cur)}", f"Güç: {format_power(dv * cur)}"))
        elif kind in CAPACITORS:
            dv = (pin_v(ref, "1") - pin_v(ref, "2")) if kind == "electrolytic" else abs(pin_v(ref, "1") - pin_v(ref, "2"))
            cur = abs(trace_i(f"{prefix} · {ref} · Akım") or 0.0)
            label = f"{format_voltage(dv)} · {format_current(cur)}"
            lines.extend((f"Gerilim: {format_voltage(dv)}", f"Akım: {format_current(cur)}"))
        elif kind == "inductor":
            dv = abs(pin_v(ref, "1") - pin_v(ref, "2"))
            cur = abs(trace_i(f"{prefix} · {ref} · Akım") or 0.0)
            label = f"{format_voltage(dv)} · {format_current(cur)}"
            lines.extend((f"Gerilim: {format_voltage(dv)}", f"Akım: {format_current(cur)}"))
        elif kind in DIODES:
            dv = pin_v(ref, "1") - pin_v(ref, "2")
            cur = trace_i(f"{prefix} · {ref} · Anot akımı") or 0.0
            label = f"{format_voltage(dv)} · {format_current(cur)}"
            lines.extend((f"İleri gerilim (Vf): {format_voltage(dv)}", f"Akım: {format_current(cur)}", f"Güç: {format_power(abs(dv * cur))}"))
        elif kind in VOLTAGE_SOURCES:
            dv = pin_v(ref, "1") - pin_v(ref, "2")
            cur = abs(trace_i(f"{prefix} · {ref} · Akım") or 0.0)
            label = f"{format_voltage(dv)} · {format_current(cur)}"
            lines.extend((f"Gerilim: {format_voltage(dv)}", f"Akım: {format_current(cur)}", f"Güç: {format_power(abs(dv * cur))}"))
        elif kind in SWITCHES:
            dv = abs(pin_v(ref, "1") - pin_v(ref, "2"))
            cur = abs(trace_i(f"{prefix} · {ref} · Akım") or 0.0)
            label = f"{format_voltage(dv)} · {format_current(cur)}"
            lines.extend((f"Gerilim düşümü: {format_voltage(dv)}", f"Akım: {format_current(cur)}"))
        elif kind in POT_KINDS:
            vw = pin_v(ref, "3")
            v12 = abs(pin_v(ref, "1") - pin_v(ref, "2"))
            i_top = abs(trace_i(f"{prefix} · {ref} · Üst · Akım") or 0.0)
            i_bot = abs(trace_i(f"{prefix} · {ref} · Alt · Akım") or 0.0)
            i_max = max(i_top, i_bot)
            label = f"Vw {format_voltage(vw)} · {format_current(i_max)}"
            lines.extend((f"V1-2: {format_voltage(v12)}", f"Vw (sürgü): {format_voltage(vw)}", f"I_üst: {format_current(i_top)}", f"I_alt: {format_current(i_bot)}", f"Güç: {format_power(v12 * i_max)}"))
        elif kind in BIPOLAR:
            vce = pin_v(ref, "C") - pin_v(ref, "E")
            vbe = pin_v(ref, "B") - pin_v(ref, "E")
            ic = trace_i(f"{prefix} · {ref} · Kolektör akımı") or 0.0
            ib = trace_i(f"{prefix} · {ref} · Baz akımı") or 0.0
            ie = trace_i(f"{prefix} · {ref} · Emiter akımı") or 0.0
            label = f"Vce {format_voltage(vce)} · Ic {format_current(ic)}"
            lines.extend((f"Vbe: {format_voltage(vbe)}", f"Vce: {format_voltage(vce)}", f"Ib: {format_current(ib)}", f"Ic: {format_current(ic)}", f"Ie: {format_current(ie)}"))
        elif kind in MOSFETS:
            vds = pin_v(ref, "D") - pin_v(ref, "S")
            vgs = pin_v(ref, "G") - pin_v(ref, "S")
            id_cur = trace_i(f"{prefix} · {ref} · Akım") or 0.0
            label = f"Vds {format_voltage(vds)} · Id {format_current(id_cur)}"
            lines.extend((f"Vgs: {format_voltage(vgs)}", f"Vds: {format_voltage(vds)}", f"Id: {format_current(id_cur)}"))
        elif kind in OPAMP_PINS:
            vout = pin_v(ref, OPAMP_PINS[kind][2])
            label = f"Vout {format_voltage(vout)}"
            lines.append(f"Çıkış (Vout): {format_voltage(vout)}")
        elif kind in REGULATORS:
            _, _, (k_in, k_ref, k_out) = REGULATORS[kind]
            vin = pin_v(ref, k_in) - pin_v(ref, k_ref)
            vout = pin_v(ref, k_out) - pin_v(ref, k_ref)
            label = f"{format_voltage(vin)} → {format_voltage(vout)}"
            lines.extend((f"Giriş (Vin): {format_voltage(vin)}", f"Çıkış (Vout): {format_voltage(vout)}"))
        elif kind == "lm2596_module":
            vin = pin_v(ref, "VIN_P") - pin_v(ref, "VIN_N")
            vout = pin_v(ref, "VOUT_P") - pin_v(ref, "VOUT_N")
            label = f"{format_voltage(vin)} → {format_voltage(vout)}"
            lines.extend((f"Giriş (Vin): {format_voltage(vin)}", f"Çıkış (Vout): {format_voltage(vout)}"))
        elif kind == "ne555":
            vout = pin_v(ref, "3") - pin_v(ref, "1")
            label = f"Vout {format_voltage(vout)}"
            lines.append(f"Çıkış (Vout): {format_voltage(vout)}")
        elif kind == "ne556":
            vg = pin_v(ref, "7")
            outs = [(idx, pin_v(ref, key) - vg) for idx, key in (("1", "5"), ("2", "9")) if Endpoint(ref, key) in endpoint_trace]
            if outs:
                label = " · ".join(f"Vout{idx} {format_voltage(v)}" for idx, v in outs)
                lines.extend(f"Çıkış {idx}: {format_voltage(v)}" for idx, v in outs)
        elif kind == "pc817":
            vf = pin_v(ref, "1") - pin_v(ref, "2")
            vce = pin_v(ref, "4") - pin_v(ref, "3")
            label = f"Vf {format_voltage(vf)} · Vce {format_voltage(vce)}"
            lines.extend((f"LED Vf: {format_voltage(vf)}", f"Transistör Vce: {format_voltage(vce)}"))
        elif kind == "triac":
            vmt = pin_v(ref, "MT2") - pin_v(ref, "MT1")
            label = f"Vmt {format_voltage(vmt)}"
            lines.append(f"Vmt2-mt1: {format_voltage(vmt)}")
        elif kind == "relay_spdt":
            coil_cur = trace_i(f"{prefix} · {ref} · Bobin · Akım")
            if coil_cur is not None:
                dv = abs(pin_v(ref, "A1") - pin_v(ref, "A2"))
                label = f"{format_voltage(dv)} · {format_current(abs(coil_cur))}"
                lines.extend((f"Bobin gerilimi: {format_voltage(dv)}", f"Bobin akımı: {format_current(abs(coil_cur))}"))

        if label:
            bx, by, align = component_badge_anchor(sheet, part, "component")
            badges.append(SimBadge(bx, by, label, kind="component", align=align))
            readings[ref] = label
            if ref in alerts:
                lines.append(f"🔥 {alerts[ref]}")
            tooltips[ref] = "\n".join(lines)

    return badges, readings, tooltips


def collect_alert_badges(sheet, alerts) -> list[SimBadge]:
    badges: list[SimBadge] = []
    for ref, msg in (alerts or {}).items():
        if ref in sheet.components:
            ax, ay, align = component_badge_anchor(sheet, sheet.components[ref], "alert")
            badges.append(SimBadge(ax, ay, f"🔥 {msg}", kind="alert", align=align))
    return badges


def _normalize_badge(entry) -> SimBadge:
    if isinstance(entry, SimBadge):
        return entry
    x, y, text = entry
    return SimBadge(x, y - 14.5, text, kind="node", align="center")


def draw_sim_badges(painter, badges):
    if not badges:
        return
    normalized = sorted((_normalize_badge(b) for b in badges), key=lambda b: _BADGE_ORDER.get(b.kind, 0))
    painter.save()
    font = QFont("Segoe UI", 7)
    font.setBold(True)
    painter.setFont(font)
    fm = QFontMetricsF(font)
    for badge in normalized:
        border, bg, fg, height, pad, min_w = _BADGE_STYLES.get(badge.kind, _BADGE_STYLES["node"])
        width = max(min_w, fm.horizontalAdvance(badge.text) + pad)
        if badge.align == "left":
            left = badge.x
        elif badge.align == "right":
            left = badge.x - width
        else:
            left = badge.x - width / 2.0
        box = QRectF(left, badge.y - height / 2.0, width, height)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(box, 3.5, 3.5)
        painter.setPen(fg)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, badge.text)
    painter.restore()
