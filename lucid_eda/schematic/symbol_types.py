from dataclasses import dataclass

PIN_ROLES = {
    "passive": "Pasif",
    "input": "Giriş",
    "output": "Çıkış (push-pull)",
    "bidirectional": "Çift yönlü",
    "open_drain": "Açık drenaj",
    "power_in": "Besleme girişi",
    "power_out": "Besleme çıkışı",
}


@dataclass(frozen=True)
class Pin:
    key: str
    label: str
    x: int
    y: int
    electrical: str = ""
    role: str = "passive"


@dataclass(frozen=True)
class Symbol:
    name: str
    group: str
    prefix: str
    value: str
    pins: tuple[Pin, ...]
    strokes: tuple[tuple[int, int, int, int], ...] = ()


def terminal_pair(first: str, second: str, role: str = "passive") -> tuple[Pin, Pin]:
    return Pin("1", first, -48, 0, role=role), Pin("2", second, 48, 0, role=role)
