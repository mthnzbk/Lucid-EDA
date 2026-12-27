from cmath import phase
from math import degrees, log10, tau

from ..reports import named_net
from .model import SCHEMATIC_MARKERS, Endpoint
from .network import readable_path
from .sim_extra import OPAMP_PINS, POT_KINDS, pot_ratio
from .sim_models import CAPACITORS, VOLTAGE_SOURCES, collect_power_rails, number, parameters
from .sim_overlay import SimBadge, build_endpoint_trace_map, collect_alert_badges, collect_component_overlay
from .sim_power import evaluate_component_power
from .simulation import simulate


def dc_operating_point(network, variant=""):
    _, traces, _ = simulate(network, 1e-6, 1, variant)
    v_traces = {t.name: t.samples for t in traces if t.unit == "V"}
    i_traces = {t.name: t.samples for t in traces if t.unit == "A"}
    voltages = {name: samples[-1] for name, samples in v_traces.items()}
    badges = {path: [] for path in network.pages}
    for path, sheet in network.pages.items():
        endpoint_trace, net_coords = build_endpoint_trace_map(network, path, v_traces)
        node_badges = [SimBadge(x, y - 14.5, f"{v_traces[n][-1]:.2f} V", kind="node") for x, y, n in net_coords]
        _, alerts = evaluate_component_power(network, path, traces)
        comp_badges, _, _ = collect_component_overlay(
            sheet, path, endpoint_trace, v_traces, i_traces, -1, variant=variant, alerts=alerts,
        )
        alert_badges = collect_alert_badges(sheet, alerts)
        badges[path] = node_badges + comp_badges + alert_badges
    return voltages, badges


def _solve_complex(matrix, rhs):
    n = len(rhs)
    a = [row[:] + [rhs[i]] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-18:
            raise ValueError("AC analizi için devre matrisi tekil (referans veya kaynak eksik).")
        a[col], a[pivot] = a[pivot], a[col]
        inv = 1.0 / a[col][col]
        for j in range(col, n + 1):
            a[col][j] *= inv
        for r in range(n):
            if r != col and abs(a[r][col]) > 0:
                factor = a[r][col]
                for j in range(col, n + 1):
                    a[r][j] -= factor * a[col][j]
    return [a[i][n] for i in range(n)]


def ac_frequency_sweep(network, f_start=10.0, f_stop=100_000.0, points=24, variant=""):
    if f_start <= 0 or f_stop <= f_start or points < 2:
        raise ValueError("Geçerli AC frekans aralığı ve nokta sayısı girin.")
    indices = {ep: i for i, grp in enumerate(network.nets) for ep in grp}
    grounds = {
        indices[(path, Endpoint(part.ref, "1"))]
        for path, sheet in network.pages.items()
        for part in sheet.components.values() if part.kind == "ground"
    }
    if not grounds:
        raise ValueError("AC analizi için devreye bir GND sembolü yerleştirin.")

    resistors, caps, inductors, sources, opamps = [], [], [], [], []
    for path, sheet in network.pages.items():
        wired_refs = {ep.ref for w in sheet.wires for ep in w.endpoints}
        for part in sheet.components.values():
            if part.kind in SCHEMATIC_MARKERS or part.kind == "test_point" or part.options.source or variant in part.options.exclusions or part.ref not in wired_refs:
                continue
            if part.kind == "resistor":
                n1, n2 = (indices[(path, Endpoint(part.ref, k))] for k in ("1", "2"))
                resistors.append((n1, n2, parameters(part)[0]))
            elif part.kind in POT_KINDS:
                r_tot = max(10.0, number(part.value.split()[0], 10_000.0))
                ratio = pot_ratio(part.value)
                n1, n2, n3 = (indices[(path, Endpoint(part.ref, k))] for k in ("1", "2", "3"))
                resistors.append((n1, n3, max(1.0, r_tot * ratio)))
                resistors.append((n3, n2, max(1.0, r_tot * (1.0 - ratio))))
            elif part.kind in CAPACITORS:
                n1, n2 = (indices[(path, Endpoint(part.ref, k))] for k in ("1", "2"))
                caps.append((n1, n2, parameters(part)[0]))
            elif part.kind == "inductor":
                n1, n2 = (indices[(path, Endpoint(part.ref, k))] for k in ("1", "2"))
                inductors.append((n1, n2, parameters(part)[0]))
            elif part.kind in VOLTAGE_SOURCES:
                n1, n2 = (indices[(path, Endpoint(part.ref, k))] for k in ("1", "2"))
                sources.append((part.kind, n1, n2))
            elif part.kind in OPAMP_PINS:
                in_m, in_p, out, _, _ = (Endpoint(part.ref, k) for k in OPAMP_PINS[part.kind])
                opamps.append((indices[(path, out)], indices[(path, in_p)], indices[(path, in_m)]))

    driven_nodes = {op[0] for op in opamps}
    for _, n1, n2 in sources:
        if n2 in grounds:
            driven_nodes.add(n1)
        elif n1 in grounds:
            driven_nodes.add(n2)
    gnd_node = min(grounds)
    for node, _, _ in collect_power_rails(network, indices, grounds, driven_nodes, variant):
        sources.append(("battery", node, gnd_node))

    if not sources:
        raise ValueError("AC analizi için devreye en az bir gerilim kaynağı ekleyin.")
    has_ac = any(k in {"sine_source", "pulse_source"} for k, _, _ in sources)
    active = sorted(
        ({n for lst in (resistors, caps, inductors) for n1, n2, _ in lst for n in (n1, n2)}
         | {n for _, n1, n2 in sources for n in (n1, n2)}
         | {n for op in opamps for n in op}) - grounds
    )
    row_of = {n: i for i, n in enumerate(active)}
    n_nodes = len(active)
    size = n_nodes + len(sources) + len(inductors)
    freqs = tuple(f_start * (f_stop / f_start) ** (i / (points - 1)) for i in range(points))
    node_traces = {n: ([], []) for n in active}

    def stamp_y(mat, n1, n2, y):
        for a, sa in ((n1, 1), (n2, -1)):
            if a in row_of:
                ra = row_of[a]
                for b, sb in ((n1, 1), (n2, -1)):
                    if b in row_of:
                        mat[ra][row_of[b]] += sa * sb * y

    for f in freqs:
        w = tau * f
        mat = [[0j] * size for _ in range(size)]
        rhs = [0j] * size
        for n1, n2, r in resistors:
            stamp_y(mat, n1, n2, 1.0 / r)
        for n1, n2, c in caps:
            stamp_y(mat, n1, n2, 1j * w * c)
        for n_out, n_ip, n_im in opamps:
            for ni in (n_ip, n_im):
                if ni in row_of:
                    mat[row_of[ni]][row_of[ni]] += 1e-9
            if n_out in row_of:
                ro = row_of[n_out]
                g_out, gain = 1 / 50.0, 1e4
                mat[ro][ro] += g_out
                if n_ip in row_of:
                    mat[ro][row_of[n_ip]] -= g_out * gain
                if n_im in row_of:
                    mat[ro][row_of[n_im]] += g_out * gain
        for idx, (kind, n1, n2) in enumerate(sources):
            r = n_nodes + idx
            for n, s in ((n1, 1), (n2, -1)):
                if n in row_of:
                    mat[row_of[n]][r] += s
                    mat[r][row_of[n]] += s
            is_exc = (kind in {"sine_source", "pulse_source"}) if has_ac else (idx == 0)
            rhs[r] = 1.0 + 0j if is_exc else 0j
        for idx, (n1, n2, l_val) in enumerate(inductors):
            r = n_nodes + len(sources) + idx
            for n, s in ((n1, 1), (n2, -1)):
                if n in row_of:
                    mat[row_of[n]][r] += s
                    mat[r][row_of[n]] += s
            mat[r][r] -= 1j * w * l_val
        sol = _solve_complex(mat, rhs)
        for n in active:
            v = sol[row_of[n]]
            node_traces[n][0].append(20.0 * log10(max(1e-12, abs(v))))
            node_traces[n][1].append(degrees(phase(v)))

    named = {}
    for n, (mags, phases) in node_traces.items():
        group = network.nets[n]
        name = named_net(network, group)
        if not name:
            path, pin = min((p, ep) for p, ep in group if ep.pin)
            name = f"{readable_path(path)} · {pin.ref}.{pin.pin}"
        named[name] = (tuple(mags), tuple(phases))
    return freqs, named
