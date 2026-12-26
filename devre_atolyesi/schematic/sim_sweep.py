from copy import deepcopy

from .network import build_network
from .sim_models import Trace
from .simulation import simulate


def run_parametric_sweep(
    network,
    ref: str,
    values: list[str],
    duration: float,
    steps: int,
    target_trace: str = "",
    variant: str = "",
) -> tuple[tuple[float, ...], list[Trace]]:
    """Run transient simulation for multiple values of a component and overlay traces."""
    clean_values = [v.strip() for v in values if v.strip()]
    if not clean_values:
        raise ValueError("Parametre taraması için en az bir değer girin (ör. 1k, 4.7k, 10k).")

    target_ref = ref.strip().upper()
    found = any(target_ref in sheet.components for sheet in network.pages.values())
    if not found:
        raise ValueError(f"Devrede '{ref}' referanslı bileşen bulunamadı.")

    times: tuple[float, ...] = ()
    swept: list[Trace] = []
    chosen_name = target_trace

    for val in clean_values:
        cloned = {path: deepcopy(sheet) for path, sheet in network.pages.items()}
        for sheet in cloned.values():
            if target_ref in sheet.components:
                sheet.components[target_ref].value = val
        primary = next(iter(cloned))
        swept_net = build_network(cloned, {}, primary)
        t, traces, _ = simulate(swept_net, duration, steps, variant)
        times = t
        if chosen_name:
            match = next((tr for tr in traces if tr.name == chosen_name), None)
        else:
            match = next((tr for tr in traces if tr.unit == "V" and any(abs(x) > 1e-6 for x in tr.samples)), None)
            if match is None:
                match = next((tr for tr in traces if tr.unit == "V"), traces[0] if traces else None)
            if match is not None:
                chosen_name = match.name
        if match is None:
            raise ValueError(f"Seçilen iz bulunamadı: {chosen_name or 'V'}")
        swept.append(Trace(f"{match.name} [{target_ref}={val}]", match.samples, match.unit))

    return times, swept
