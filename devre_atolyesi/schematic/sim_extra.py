from dataclasses import dataclass
from math import hypot, tanh

from .model import Endpoint
from .sim_models import Element, number


POT_KINDS = {"potentiometer", "trimpot"}
OPAMP_PINS = {
    "opamp": ("IN-", "IN+", "OUT", "V+", "V-"),
    "opamp_a": ("2", "3", "1", "8", "4"),
    "opamp_b": ("6", "5", "7", "8", "4"),
}
REGULATORS = {
    "lm7805": (5.0, 2.0, ("IN", "GND", "OUT")),
    "lm7809": (9.0, 2.0, ("IN", "GND", "OUT")),
    "lm7812": (12.0, 2.0, ("IN", "GND", "OUT")),
    "ams1117_33": (3.3, 1.1, ("IN", "GND", "OUT")),
    "ams1117_50": (5.0, 1.1, ("IN", "GND", "OUT")),
    "lm317": (1.25, 1.5, ("IN", "ADJ", "OUT")),
}
EXTRA_KINDS = POT_KINDS | set(OPAMP_PINS) | set(REGULATORS) | {"ne555"}


@dataclass(frozen=True)
class Ne555Spec:
    name: str
    gnd: int
    vcc: int
    trig: int
    thres: int
    out: int
    disch: int
    ctrl: int | None
    reset: int | None


def pot_ratio(value: str) -> float:
    for token in value.replace(",", ".").split():
        if token.endswith("%"):
            try:
                return min(0.99, max(0.01, float(token[:-1]) / 100.0))
            except ValueError:
                pass
    return 0.5


def build_extra_elements(part, path, name, wired, indices, elements, opamps, regs, timers):
    if part.kind in POT_KINDS:
        try:
            r_total = max(10.0, number(part.value.split()[0], 10_000.0))
        except Exception:
            r_total = 10_000.0
        ratio = pot_ratio(part.value)
        n1, n2, n3 = (indices[(path, Endpoint(part.ref, k))] for k in ("1", "2", "3"))
        elements.append(Element(f"{name} · Üst", "resistor", (n1, n3), (max(1.0, r_total * ratio),)))
        elements.append(Element(f"{name} · Alt", "resistor", (n3, n2), (max(1.0, r_total * (1.0 - ratio)),)))
        return True
    if part.kind in OPAMP_PINS:
        in_m, in_p, out, vp, vm = (Endpoint(part.ref, k) for k in OPAMP_PINS[part.kind])
        n_im, n_ip, n_out = indices[(path, in_m)], indices[(path, in_p)], indices[(path, out)]
        n_vp = indices[(path, vp)] if vp in wired else -1
        n_vm = indices[(path, vm)] if vm in wired else -1
        el = Element(name, part.kind, (n_out, n_ip, n_im, n_vp, n_vm), (5e4,))
        elements.append(el)
        opamps.append(el)
        return True
    if part.kind in REGULATORS:
        v_reg, v_do, (k_in, k_ref, k_out) = REGULATORS[part.kind]
        n_in = indices[(path, Endpoint(part.ref, k_in))]
        n_ref = indices[(path, Endpoint(part.ref, k_ref))]
        n_out = indices[(path, Endpoint(part.ref, k_out))]
        el = Element(name, part.kind, (n_out, n_ref, n_in), (v_reg, v_do, part.kind == "lm317"))
        elements.append(el)
        regs.append(el)
        return True
    if part.kind == "ne555":
        def idx(key, required=True):
            ep = Endpoint(part.ref, key)
            if ep not in wired:
                if required:
                    raise ValueError(f"{name} için {key} pini bağlı değil.")
                return None
            return indices[(path, ep)]

        spec = Ne555Spec(
            name, idx("GND"), idx("VCC"), idx("TRIG"), idx("THRES"),
            idx("OUT"), idx("DISCH"), idx("CTRL", False), idx("RESET", False),
        )
        el = Element(name, "ne555", (spec.out, spec.gnd, spec.vcc, spec.trig, spec.thres, spec.disch), ())
        elements.append(el)
        timers.append(spec)
        return True
    return False


def stamp_extra_linear(opamps, timers, matrix, rhs, row_of, timer_states, voltage):
    for el in opamps:
        for node in el.nodes[1:3]:
            if node in row_of:
                i = row_of[node]
                matrix[i][i] += 1e-9
    for spec, high in zip(timers, timer_states):
        for pin in (spec.trig, spec.thres, spec.ctrl, spec.reset):
            if pin is not None and pin in row_of:
                i = row_of[pin]
                matrix[i][i] += 1e-9
        v_gnd = voltage(spec.gnd)
        v_cc = max(0.0, voltage(spec.vcc) - v_gnd)
        v_out = max(0.0, v_cc - 1.2) if (v_cc >= 3.0 and high) else 0.2
        _stamp_norton(matrix, rhs, row_of, spec.out, spec.gnd, 1 / 20.0, v_out)
        g_disch = 1 / 10.0 if (v_cc >= 3.0 and not high) else 1e-9
        _stamp_norton(matrix, rhs, row_of, spec.disch, spec.gnd, g_disch, 0.0)


def stamp_extra_nonlinear(opamps, regs, matrix, rhs, row_of, at, voltage):
    for el in opamps:
        n_out, n_ip, n_im, n_vp, n_vm = el.nodes
        v_p = voltage(at, n_vp) if n_vp >= 0 else 12.0
        v_m = voltage(at, n_vm) if n_vm >= 0 else 0.0
        v_mid = 0.5 * (v_p + v_m)
        span = max(0.2, 0.5 * (v_p - v_m) - 0.5)
        gain = el.data[0]
        arg = gain * (voltage(at, n_ip) - voltage(at, n_im)) / span
        th = tanh(max(-20.0, min(20.0, arg)))
        v_target = v_mid + span * th
        dv = gain * (1.0 - th * th)
        g_out = 1 / 50.0
        _stamp_norton(matrix, rhs, row_of, n_out, -1, g_out, v_target)
        # Linearized transconductance term: I = g_out * (v_out - (v_target + dv * ((v_ip - v_im) - v_diff0)))
        if dv > 1e-6 and n_out in row_of:
            r = row_of[n_out]
            v_diff0 = voltage(at, n_ip) - voltage(at, n_im)
            rhs[r] -= g_out * dv * v_diff0
            for c_node, s_in in ((n_ip, 1), (n_im, -1)):
                if c_node in row_of:
                    matrix[r][row_of[c_node]] -= s_in * g_out * dv
    for el in regs:
        n_out, n_ref, n_in = el.nodes
        v_reg, v_do, is_adj = el.data
        v_ref = voltage(at, n_ref)
        v_in = voltage(at, n_in)
        v_avail = max(0.0, v_in - v_do - (0.0 if is_adj else v_ref))
        v_want = (v_ref + v_reg) if is_adj else v_reg
        # Smooth min(v_want, v_avail + (v_ref if is_adj else 0))
        cap = v_in - v_do
        target = 0.5 * (v_want + cap - hypot(v_want - cap, 0.2)) if not is_adj else min(v_want, max(0.0, cap))
        if not is_adj:
            target = max(v_ref, target)
            _stamp_norton(matrix, rhs, row_of, n_out, n_ref, 2.0, target - v_ref)
        else:
            if n_ref in row_of:
                r_adj = row_of[n_ref]
                matrix[r_adj][r_adj] += 1e-9
            if cap >= v_want:
                if n_out in row_of:
                    r_out = row_of[n_out]
                    matrix[r_out][r_out] += 2.0
                    if n_ref in row_of:
                        matrix[r_out][row_of[n_ref]] -= 2.0
                    rhs[r_out] += 2.0 * v_reg
            else:
                _stamp_norton(matrix, rhs, row_of, n_out, -1, 2.0, max(0.0, cap))
        _stamp_norton(matrix, rhs, row_of, n_in, n_ref, 1e-3, 0.0)


def next_ne555_states(timers, states, values, voltage):
    updated = []
    for spec, high in zip(timers, states):
        v_gnd = voltage(values, spec.gnd)
        v_cc = voltage(values, spec.vcc) - v_gnd
        if v_cc < 3.0:
            updated.append(False)
            continue
        v_ctrl = (voltage(values, spec.ctrl) - v_gnd) if spec.ctrl is not None else (2.0 / 3.0) * v_cc
        v_reset = (voltage(values, spec.reset) - v_gnd) if spec.reset is not None else v_cc
        v_trig = voltage(values, spec.trig) - v_gnd
        v_thres = voltage(values, spec.thres) - v_gnd
        if v_reset < 0.7:
            updated.append(False)
        elif v_trig < 0.5 * v_ctrl:
            updated.append(True)
        elif v_thres > v_ctrl:
            updated.append(False)
        else:
            updated.append(high)
    return tuple(updated)


def _stamp_norton(matrix, rhs, row_of, pos, neg, conductance, v_target):
    for node, sign in ((pos, 1), (neg, -1)):
        if node in row_of:
            r = row_of[node]
            rhs[r] += sign * conductance * v_target
            for other, o_sign in ((pos, 1), (neg, -1)):
                if other in row_of:
                    matrix[r][row_of[other]] += sign * o_sign * conductance
