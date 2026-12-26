import re

from ..reports import named_net
from .model import SCHEMATIC_MARKERS, Endpoint
from .sim_extra import OPAMP_PINS, POT_KINDS, pot_ratio
from .sim_models import CAPACITORS, collect_power_rails, number, parameters


def _spice_node(name: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_]", "_", name.strip())
    return clean or "N"


def export_spice_netlist(network, title: str = "Lucid EDA", variant: str = "", tran_stop: str = "10m") -> str:
    """Export the schematic network as a standard SPICE (.cir) netlist."""
    indices = {ep: i for i, grp in enumerate(network.nets) for ep in grp}
    grounds = {
        indices[(path, Endpoint(part.ref, "1"))]
        for path, sheet in network.pages.items()
        for part in sheet.components.values() if part.kind == "ground"
    }
    if not grounds:
        raise ValueError("SPICE netlist için devreye en az bir GND sembolü yerleştirin.")

    node_names: dict[int, str] = {g: "0" for g in grounds}
    used = {"0"}
    for idx, grp in enumerate(network.nets):
        if idx in node_names:
            continue
        raw = named_net(network, grp) or f"N{idx + 1}"
        cand = _spice_node(raw)
        base, n = cand, 2
        while cand in used:
            cand = f"{base}_{n}"
            n += 1
        used.add(cand)
        node_names[idx] = cand

    lines = [f"* {title} - Lucid EDA SPICE Netlist", ""]
    models = set()
    driven_nodes = set()
    rail_idx = 1

    def nd(path, ref, key):
        return node_names[indices[(path, Endpoint(ref, key))]]

    for path, sheet in network.pages.items():
        wired_refs = {ep.ref for w in sheet.wires for ep in w.endpoints}
        for part in sheet.components.values():
            if part.kind in SCHEMATIC_MARKERS or part.kind in {"test_point", "logic_probe", "voltmeter", "ammeter"} or part.options.source or variant in part.options.exclusions or part.ref not in wired_refs:
                continue
            ref = _spice_node(part.ref)
            if part.kind == "resistor":
                lines.append(f"R{ref} {nd(path, part.ref, '1')} {nd(path, part.ref, '2')} {parameters(part)[0]:g}")
            elif part.kind in POT_KINDS:
                r_tot = max(10.0, number(part.value.split()[0], 10_000.0))
                ratio = pot_ratio(part.value)
                n1, n2, n3 = nd(path, part.ref, "1"), nd(path, part.ref, "2"), nd(path, part.ref, "3")
                lines.append(f"R{ref}_TOP {n1} {n3} {max(1.0, r_tot * ratio):g}")
                lines.append(f"R{ref}_BOT {n3} {n2} {max(1.0, r_tot * (1.0 - ratio)):g}")
            elif part.kind in CAPACITORS:
                lines.append(f"C{ref} {nd(path, part.ref, '1')} {nd(path, part.ref, '2')} {parameters(part)[0]:g}")
            elif part.kind == "inductor":
                lines.append(f"L{ref} {nd(path, part.ref, '1')} {nd(path, part.ref, '2')} {parameters(part)[0]:g}")
            elif part.kind in {"diode", "zener", "led"}:
                m = "DLED" if part.kind == "led" else ("DZENER" if part.kind == "zener" else "D1N4148")
                models.add(m)
                lines.append(f"D{ref} {nd(path, part.ref, '1')} {nd(path, part.ref, '2')} {m}")
            elif part.kind in {"npn", "pnp"}:
                m = "Q2N2222" if part.kind == "npn" else "Q2N2907"
                models.add(m)
                lines.append(f"Q{ref} {nd(path, part.ref, 'C')} {nd(path, part.ref, 'B')} {nd(path, part.ref, 'E')} {m}")
            elif part.kind in {"nmos", "pmos"}:
                m = "NMOS_STD" if part.kind == "nmos" else "PMOS_STD"
                models.add(m)
                ns = nd(path, part.ref, "S")
                lines.append(f"M{ref} {nd(path, part.ref, 'D')} {nd(path, part.ref, 'G')} {ns} {ns} {m}")
            elif part.kind == "battery":
                n1, n2 = indices[(path, Endpoint(part.ref, "1"))], indices[(path, Endpoint(part.ref, "2"))]
                if n2 in grounds:
                    driven_nodes.add(n1)
                lines.append(f"V{ref} {node_names[n1]} {node_names[n2]} DC {parameters(part)[0]:g}")
            elif part.kind == "sine_source":
                off, amp, freq = parameters(part)
                lines.append(f"V{ref} {nd(path, part.ref, '1')} {nd(path, part.ref, '2')} SIN({off:g} {amp:g} {freq:g})")
            elif part.kind == "func_gen":
                _mode, lo, hi, freq, duty = parameters(part)
                per = 1.0 / freq
                lines.append(f"V{ref} {nd(path, part.ref, '1')} {nd(path, part.ref, '2')} PULSE({lo:g} {hi:g} 0 1u 1u {per * duty:g} {per:g})")
            elif part.kind == "pulse_source":
                p = parameters(part)
                if isinstance(p, tuple) and len(p) >= 3:
                    lo, hi, td = p[0], p[1], p[2]
                    pw = p[3] if len(p) > 3 else 1e-3
                    lines.append(f"V{ref} {nd(path, part.ref, '1')} {nd(path, part.ref, '2')} PULSE({lo:g} {hi:g} {td:g} 1u 1u {pw:g} {pw * 2:g})")
            elif part.kind in OPAMP_PINS:
                in_m, in_p, out, _, _ = OPAMP_PINS[part.kind]
                driven_nodes.add(indices[(path, Endpoint(part.ref, out))])
                lines.append(f"E{ref} {nd(path, part.ref, out)} 0 {nd(path, part.ref, in_p)} {nd(path, part.ref, in_m)} 1e5")

    for node, rail_v, label in collect_power_rails(network, indices, grounds, driven_nodes, variant):
        lines.append(f"VRAIL{rail_idx} {node_names[node]} 0 DC {rail_v:g} ; {label}")
        rail_idx += 1

    model_defs = {
        "D1N4148": ".model D1N4148 D(IS=2.52n RS=0.568 N=1.752 BV=100)",
        "DLED": ".model DLED D(IS=1e-18 N=2.2 RS=5)",
        "DZENER": ".model DZENER D(IS=1e-12 BV=5.1 IBV=5m)",
        "Q2N2222": ".model Q2N2222 NPN(BF=200 IS=1e-14)",
        "Q2N2907": ".model Q2N2907 PNP(BF=200 IS=1e-14)",
        "NMOS_STD": ".model NMOS_STD NMOS(VTO=2.0 KP=0.5)",
        "PMOS_STD": ".model PMOS_STD PMOS(VTO=-2.0 KP=0.5)",
    }
    if models:
        lines.append("")
        lines.extend(model_defs[m] for m in sorted(models))

    lines.extend(["", ".op", f".tran 0.1m {tran_stop}", ".end", ""])
    return "\n".join(lines)
