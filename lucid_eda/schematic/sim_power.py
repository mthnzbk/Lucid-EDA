import re

from ..reports import named_net
from .model import Endpoint
from .network import readable_path
from .sim_extra import POT_KINDS
from .sim_models import BIPOLAR, DIODES, MOSFETS, number, parameters

_WATT_RE = re.compile(r"(\d+(?:[.,]\d+)?(?:/\d+)?)\s*(m)?[Ww]\b")


def parse_power_rating_mw(value: str, default_mw: float = 250.0) -> float:
    """Parse explicit resistor/zener power rating (e.g. 1/4W, 0.5W, 500mW) in mW."""
    match = _WATT_RE.search(value)
    if not match:
        return default_mw
    raw, milli = match[1].replace(",", "."), match[2]
    if "/" in raw:
        num, den = raw.split("/", 1)
        watts = float(num) / max(1e-6, float(den))
    else:
        watts = float(raw)
    return max(10.0, watts if milli else watts * 1000.0)


def evaluate_component_power(network, active_path, traces) -> tuple[dict[str, float], dict[str, str]]:
    """Compute peak dissipation (mW) and overload alerts for wired components."""
    if active_path not in network.pages and network.pages:
        active_path = next(iter(network.pages))
    sheet = network.pages.get(active_path)
    if sheet is None:
        return {}, {}
    v_traces = {t.name: t.samples for t in traces if t.unit == "V"}
    i_traces = {t.name: t.samples for t in traces if t.unit == "A"}

    ep_to_v = {}
    for group in network.nets:
        name = named_net(network, group)
        if not name:
            p0, ep0 = min((p, ep) for p, ep in group if ep.pin)
            name = f"{readable_path(p0)} · {ep0.ref}.{ep0.pin}"
        samples = v_traces.get(name)
        if samples is None:
            continue
        for path, ep in group:
            if path == active_path and ep.pin:
                ep_to_v[ep] = samples

    prefix = readable_path(active_path)
    power_mw: dict[str, float] = {}
    alerts: dict[str, str] = {}
    wired_refs = {ep.ref for w in sheet.wires for ep in w.endpoints}

    for ref, part in sheet.components.items():
        if ref not in wired_refs:
            continue
        if part.kind == "resistor":
            try:
                res = parameters(part)[0]
            except ValueError:
                continue
            i_samp = i_traces.get(f"{prefix} · {ref} · Akım")
            if i_samp:
                p_mw = max(i * i * res for i in i_samp) * 1000.0
            else:
                va = ep_to_v.get(Endpoint(ref, "1"), (0.0,))
                vb = ep_to_v.get(Endpoint(ref, "2"), (0.0,))
                p_mw = max(((a - b) ** 2) / res for a, b in zip(va, vb)) * 1000.0
            power_mw[ref] = p_mw
            limit = parse_power_rating_mw(part.value, 250.0)
            if p_mw > limit:
                alerts[ref] = f"{ref}: {p_mw:.0f} mW > {limit:.0f} mW"
        elif part.kind in POT_KINDS:
            i_top = i_traces.get(f"{prefix} · {ref} · Üst · Akım", ())
            i_bot = i_traces.get(f"{prefix} · {ref} · Alt · Akım", ())
            peak_i = max([0.0, *(abs(v) for v in i_top), *(abs(v) for v in i_bot)])
            va = ep_to_v.get(Endpoint(ref, "1"), (0.0,))
            vb = ep_to_v.get(Endpoint(ref, "2"), (0.0,))
            p_mw = max(abs(a - b) for a, b in zip(va, vb)) * peak_i * 1000.0
            power_mw[ref] = p_mw
            if p_mw > 250.0:
                alerts[ref] = f"{ref}: {p_mw:.0f} mW > 250 mW"
        elif part.kind == "led":
            i_samp = max((abs(v) for k, s in i_traces.items() if k.startswith(f"{prefix} · {ref} · ") for v in s), default=0.0)
            i_ma = i_samp * 1000.0
            power_mw[ref] = i_ma * 2.0
            if i_ma > 25.0:
                alerts[ref] = f"{ref}: {i_ma:.1f} mA (>25 mA)"
        elif part.kind in DIODES:
            i_samp = max((abs(v) for k, s in i_traces.items() if k.startswith(f"{prefix} · {ref} · ") for v in s), default=0.0)
            p_mw = i_samp * 0.7 * 1000.0
            power_mw[ref] = p_mw
            limit = parse_power_rating_mw(part.value, 500.0)
            if p_mw > limit:
                alerts[ref] = f"{ref}: {p_mw:.0f} mW > {limit:.0f} mW"
        elif part.kind in BIPOLAR | MOSFETS:
            i_samp = max((abs(v) for k, s in i_traces.items() if k.startswith(f"{prefix} · {ref} · ") for v in s), default=0.0)
            power_mw[ref] = i_samp * 1000.0
            if i_samp > 0.5:
                alerts[ref] = f"{ref}: {i_samp * 1000:.0f} mA (>500 mA)"
    return power_mw, alerts
