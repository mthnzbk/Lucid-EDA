from copy import deepcopy
from dataclasses import dataclass
import random
import re

from .network import build_network
from .sim_models import CAPACITORS, number
from .simulation import simulate

_TOL_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
_PASSIVE_KINDS = {"resistor", "inductor", *CAPACITORS}


def parse_tolerance_fraction(tolerance: str, default: float = 0.05) -> float:
    match = _TOL_RE.search(tolerance or "")
    if not match:
        return default
    return min(0.5, max(0.001, float(match[1].replace(",", ".")) / 100.0))


@dataclass(frozen=True)
class MonteCarloResult:
    times: tuple[float, ...]
    trace_name: str
    unit: str
    nominal: tuple[float, ...]
    lower: tuple[float, ...]
    upper: tuple[float, ...]
    runs: int
    worst_low: float
    worst_high: float


def _scale_value(value: str, factor: float, kind: str) -> str:
    units = {"resistor": ("Ω", "ohm", "Ohm"), "inductor": ("H", "h")}.get(kind, ("F", "f"))
    try:
        base = number(value, units)
    except ValueError:
        return value
    scaled = max(1e-12, base * factor)
    suffix = "Ω" if kind == "resistor" else ("H" if kind == "inductor" else "F")
    return f"{scaled:.6g} {suffix}"


def run_monte_carlo(
    network,
    duration: float,
    steps: int,
    *,
    runs: int = 20,
    seed: int = 42,
    target_trace: str = "",
    default_tol: float = 0.05,
    variant: str = "",
) -> MonteCarloResult:
    """Run nominal + N random tolerance-perturbed simulations and compute min/max envelopes."""
    if not 2 <= runs <= 100:
        raise ValueError("Monte Carlo deneme sayısı 2 ile 100 arasında olmalıdır.")

    times, nom_traces, _ = simulate(network, duration, steps, variant)
    if target_trace:
        nom = next((t for t in nom_traces if t.name == target_trace), None)
    else:
        nom = next((t for t in nom_traces if t.unit == "V" and any(abs(v) > 1e-6 for v in t.samples)), None)
        if nom is None:
            nom = next((t for t in nom_traces if t.unit == "V"), nom_traces[0] if nom_traces else None)
    if nom is None:
        raise ValueError("Monte Carlo analizi için ölçülecek iz bulunamadı.")

    rng = random.Random(seed)
    lows = list(nom.samples)
    highs = list(nom.samples)

    for _ in range(runs):
        cloned = {p: deepcopy(s) for p, s in network.pages.items()}
        for sheet in cloned.values():
            for part in sheet.components.values():
                if part.kind in _PASSIVE_KINDS and not part.options.source and variant not in part.options.exclusions:
                    tol = parse_tolerance_fraction(part.tolerance, default_tol)
                    factor = 1.0 + rng.uniform(-tol, tol)
                    part.value = _scale_value(part.value, factor, part.kind)
        primary = next(iter(cloned))
        mc_net = build_network(cloned, {}, primary)
        _, trs, _ = simulate(mc_net, duration, steps, variant)
        matched = next((t for t in trs if t.name == nom.name), None)
        if matched is None:
            continue
        for idx, val in enumerate(matched.samples):
            if val < lows[idx]:
                lows[idx] = val
            if val > highs[idx]:
                highs[idx] = val

    return MonteCarloResult(
        times=times,
        trace_name=nom.name,
        unit=nom.unit,
        nominal=nom.samples,
        lower=tuple(lows),
        upper=tuple(highs),
        runs=runs,
        worst_low=min(lows),
        worst_high=max(highs),
    )
