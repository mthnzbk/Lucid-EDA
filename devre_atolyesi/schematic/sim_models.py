from dataclasses import dataclass
from math import hypot, isfinite, sin, tau
import re

from ..reports import named_net
from .avr_hex import AVR_PINS, UnoCpu, read_hex
from .digital_display import CHARACTER_LCDS, DIGITAL_DISPLAYS, Pattern, connection_pins, display_frames, write_waveform
from .display_simulation import DisplayTrace, led_connections
from .firmware import GpioDrive, compile_firmware, firmware_notes
from .library import BOARD_TITLES, DISPLAY_ART
from .logic_simulation import LOGIC_KINDS, compile_logic
from .model import SCHEMATIC_MARKERS, Endpoint
from .network import Network, readable_path

SCALES = {"": 1, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}
ENG = re.compile(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)([pnuµμmkKMG]?)")
INLINE = re.compile(r"(\d+)([pnuµμmkKMG])(\d+)")


def number(value, units=""):
    cleaned = re.sub(r"\s+\d+(?:[.,/]\d+)*\s*m?[Ww]\b", "", value.strip())
    text = cleaned.replace(" ", "").replace(",", ".")
    for unit in units:
        if text.endswith(unit):
            text = text[:-len(unit)]
            break
    shorthand = INLINE.fullmatch(text)
    if shorthand:
        whole, prefix, fraction = shorthand.groups()
        return float(f"{whole}.{fraction}") * SCALES[prefix]
    match = ENG.fullmatch(text)
    if not match:
        raise ValueError(f"Geçersiz sayısal değer · {value}")
    result = float(match[1]) * SCALES[match[2]]
    if not isfinite(result):
        raise ValueError(f"Değer çok büyük · {value}")
    return result


@dataclass(frozen=True)
class Trace:
    name: str
    samples: tuple[float, ...]
    unit: str = "V"


CAPACITORS = {"capacitor", "electrolytic"}
DISPLAY_TEST_MODULES = DIGITAL_DISPLAYS
VOLTAGE_SOURCES = {"battery", "pulse_source", "sine_source", "func_gen"}
DIODES = {"diode", "led", "zener"}
BIPOLAR = {"npn", "pnp"}
MOSFETS = {"nmos", "pmos"}
SWITCHES = {"switch", "button"}
CONTROLLED = MOSFETS | {"relay_contact"}
BRANCH_VARIABLES = VOLTAGE_SOURCES | {"inductor"}
SUPPORTED = DIODES | BIPOLAR | MOSFETS | SWITCHES | BRANCH_VARIABLES | CAPACITORS | {"resistor"}


@dataclass(frozen=True)
class Element:
    name: str
    kind: str
    nodes: tuple[int, ...]
    data: tuple[float, ...] | Pattern


def eval_func_gen(data, time: float) -> float:
    mode, low, high, freq, duty = data
    phase = (time * freq) % 1.0
    if mode == "TRI":
        level = phase / duty if phase < duty else (1.0 - phase) / max(1e-6, 1.0 - duty)
        return low + (high - low) * level
    if mode == "SAW":
        return low + (high - low) * phase
    return high if phase < duty else low


def parameters(part):
    kind, value = part.kind, part.value
    if kind == "func_gen":
        fields = [f.strip() for f in value.split("/")]
        if len(fields) not in (4, 5):
            raise ValueError(f"{part.ref} için fonksiyon üreteci: tür / düşük V / yüksek V / frekans Hz [/ görev %].")
        raw_mode = fields[0].upper()
        if raw_mode in {"KARE", "SQUARE", "PWM"}:
            mode = "PWM"
        elif raw_mode in {"UCGEN", "ÜÇGEN", "TRIANGLE", "TRI"}:
            mode = "TRI"
        elif raw_mode in {"TESTERE", "SAW", "SAWTOOTH"}:
            mode = "SAW"
        else:
            raise ValueError(f"Desteklenmeyen dalga türü: {fields[0]} (PWM / UCGEN / TESTERE)")
        low = number(fields[1], ("V", "v"))
        high = number(fields[2], ("V", "v"))
        freq = number(fields[3], ("Hz", "hz"))
        duty = 0.5
        if len(fields) == 5:
            duty = min(0.99, max(0.01, float(fields[4].rstrip("% ").replace(",", ".")) / 100.0))
        if freq <= 0:
            raise ValueError(f"Frekans pozitif olmalı · {part.ref}")
        return (mode, low, high, freq, duty)
    if kind in {"pulse_source", "sine_source"}:
        fields = value.split("/")
        pulse = kind == "pulse_source"
        pattern = fields[0].strip().upper()
        if pulse and pattern in {"BIT", "I2C CLK", "I2C DATA", "TM1637 CLK", "TM1637 DATA"}:
            if len(fields) != 4:
                raise ValueError(f"{part.ref} için desen biçimi: tür / adım ms / yüksek V / veri.")
            period = number(fields[1], ("ms",)) / 1000
            high = number(fields[2], ("V", "v"))
            if period <= 0 or high <= 0:
                raise ValueError(f"Desen adımı ve yüksek gerilim pozitif olmalı · {part.ref}")
            if pattern == "BIT":
                bits = "".join(fields[3].split())
                if not bits or not set(bits) <= {"0", "1"}:
                    raise ValueError(f"BIT deseni yalnızca 0 ve 1 içermeli · {part.ref}")
                levels = tuple(map(int, bits))
            else:
                try:
                    transfers = tuple(bytes.fromhex(packet) for packet in fields[3].split("|"))
                except ValueError as error:
                    raise ValueError(f"Seri desen verileri onaltılık bayt olmalı · {part.ref}") from error
                if not all(transfers):
                    raise ValueError(f"Seri desen her aktarımda en az bir bayt içermeli · {part.ref}")
                states = write_waveform(transfers, lsb_first=pattern.startswith("TM1637"))
                channel = int(pattern.endswith("DATA"))
                levels = tuple(state[channel] for state in states)
            return Pattern(period, high, levels)
        if len(fields) != 3 and not (pulse and len(fields) == 4):
            pattern = "düşük V / yüksek V / gecikme ms [/ süre ms]" if pulse else "ofset V / tepe V / frekans Hz"
            raise ValueError(f"{part.ref} için değer biçimi: {pattern}.")
        first, second = (number(field, ("V", "v")) for field in fields[:2])
        timing = number(fields[2], ("ms",) if pulse else ("Hz", "hz"))
        if timing < 0 or not pulse and (timing == 0 or second < 0):
            raise ValueError(f"Geçersiz kaynak parametreleri · {part.ref}")
        if len(fields) == 4:
            width = number(fields[3], ("ms",)) / 1000
            if width <= 0:
                raise ValueError(f"Darbe süresi pozitif olmalı · {part.ref}")
            return first, second, timing / 1000, width
        return first, second, timing / 1000 if pulse else timing
    if kind in SWITCHES:
        state, *times = (field.strip() for field in value.split("/"))
        states = {"ON": 1, "OFF": 0, "KAPALI": 1, "AÇIK": 0, "SPST": 0, "ANLIK (NO)": 0}
        if state.upper() not in states or len(times) > 2:
            raise ValueError(f"{part.ref} için kontak: ON veya OFF [/ değişim ms [/ süre ms]].")
        timing = tuple(number(field, ("ms",)) / 1000 for field in times)
        if timing and (timing[0] < 0 or len(timing) == 2 and timing[1] <= 0):
            raise ValueError(f"Geçersiz kontak zamanlaması · {part.ref}")
        return (states[state.upper()], *timing)
    if kind in MOSFETS:
        if value.strip().upper() in {"NMOS", "PMOS"}:
            return 2.0, 0.1
        fields = value.split("/")
        if len(fields) != 2:
            raise ValueError(f"{part.ref} için MOSFET: eşik V / iletim direnci Ω.")
        threshold, resistance = number(fields[0], ("V", "v")), number(fields[1], ("Ω", "ohm", "Ohm"))
        if threshold <= 0 or resistance <= 0:
            raise ValueError(f"MOSFET eşiği ve direnci pozitif olmalı · {part.ref}")
        return threshold, resistance
    if kind in BIPOLAR or kind in {"diode", "led"}:
        return ()
    units = {"resistor": ("Ω", "ohm", "Ohm"), "inductor": ("H", "h"),
             "battery": ("V", "v"), "zener": ("V", "v")}
    parsed = number(value, units.get(kind, ("F", "f")))
    if kind != "battery" and parsed <= 0:
        raise ValueError(f"Bileşen değeri pozitif olmalı · {part.ref}")
    return (parsed,)


def relay_parameters(part):
    if part.value.strip().casefold() == "spdt röle":
        return 5., 70.
    fields = part.value.split("/")
    if len(fields) != 2:
        raise ValueError(f"{part.ref} için röle: bobin gerilimi V / bobin direnci Ω.")
    voltage, resistance = number(fields[0], ("V", "v")), number(fields[1], ("Ω", "ohm", "Ohm"))
    if voltage <= 0 or resistance <= 0:
        raise ValueError(f"Bobin gerilimi ve direnci pozitif olmalı · {part.ref}")
    return voltage, resistance


def switch_conductance(time, data):
    closed, *timing = data
    if timing and timing[0] <= time and (len(timing) == 1 or time < timing[0] + timing[1]):
        closed = not closed
    return 10. if closed else 1e-9


def conductance_curve(voltage, threshold, width, low, high):
    position = (voltage - threshold) / width
    if position <= -1:
        return low, 0.
    if position >= 1:
        return high, 0.
    fraction = .5 + .75 * position - .25 * position ** 3
    return low + (high - low) * fraction, (high - low) * .75 * (1 - position ** 2) / width


def controlled_current(element, drop, control):
    if element.kind == "relay_contact":
        threshold, normally_closed = element.data
        low, high = (10., 1e-9) if normally_closed else (1e-9, 10.)
        transfer = threshold * (.90 if normally_closed else 1.10)
        conductance, slope = conductance_curve(abs(control), transfer, threshold * .05, low, high)
        return conductance * drop, conductance, (-slope if control < 0 else slope) * drop
    threshold, resistance = element.data
    polarity = 1 if element.kind == "nmos" else -1
    conductance, slope = conductance_curve(polarity * control, threshold, threshold * .25, 1e-9, 1 / resistance)
    diode, diode_slope = junction(-polarity * drop, .65, 8.)
    return conductance * drop - polarity * diode, conductance + diode_slope, polarity * slope * drop


def knee(voltage, threshold):
    delta = voltage - threshold
    width = 1e-4
    norm = hypot(delta, width)
    return (delta + norm) / 2, (1 + delta / norm) / 2


def junction(voltage, forward, resistance, breakdown=None):
    current, conductance = knee(voltage, forward)
    current, conductance = current / resistance, conductance / resistance
    if breakdown is not None:
        reverse, slope = knee(-voltage, breakdown)
        current -= reverse / 12
        conductance += slope / 12
    leakage = 1e-9
    return current + voltage * leakage, conductance + leakage


def junction_branches(element):
    a, b, *extra = element.nodes
    kind = element.kind
    if kind in DIODES:
        forward = 1.8 if kind == "led" else 0.65
        breakdown = element.data[0] if kind == "zener" else None
        yield (a, b), (a, b), 1., forward, 8., breakdown
    else:
        base, collector, emitter = a, b, extra[0]
        be, bc, ce = (base, emitter), (base, collector), (collector, emitter)
        if kind == "pnp":
            be, bc, ce = be[::-1], bc[::-1], ce[::-1]
        yield be, be, 0.01, 0.67, 30., None
        yield ce, be, 0.99, 0.67, 30., None
        yield bc, bc, 0.5, 0.67, 30., None
        yield ce[::-1], bc, 0.5, 0.67, 30., None


def solve(matrix, vector):
    size = len(vector)
    for column in range(size):
        pivot = max(range(column, size), key=lambda row: abs(matrix[row][column]))
        if abs(matrix[pivot][column]) < 1e-16:
            raise ValueError("Devre çözülemedi. Toprak referansını, yüzer hatları ve kaynak bağlantılarını kontrol et.")
        matrix[column], matrix[pivot] = matrix[pivot], matrix[column]
        vector[column], vector[pivot] = vector[pivot], vector[column]
        for row in range(column + 1, size):
            factor = matrix[row][column] / matrix[column][column]
            if factor:
                for index in range(column + 1, size):
                    matrix[row][index] -= factor * matrix[column][index]
                vector[row] -= factor * vector[column]
    result = [0.0] * size
    for row in range(size - 1, -1, -1):
        result[row] = (vector[row] - sum(matrix[row][i] * result[i] for i in range(row + 1, size))) / matrix[row][row]
    return result


_RAIL_VDEC = re.compile(r"(?:^|[\s=:])([+-]?\d+)[Vv](\d+)(?:$|[\s_])")
_RAIL_NUM = re.compile(r"(?:^|[\s=:])([+-]?\d+(?:[.,]\d+)?)\s*(m|k)?[Vv](?:$|[\s_])")


def parse_power_rail_voltage(value: str) -> float | None:
    text = value.strip()
    if not text:
        return None
    if match := _RAIL_VDEC.search(text):
        whole, frac = match[1], match[2]
        sign = -1.0 if whole.startswith("-") else 1.0
        parsed = sign * float(f"{abs(int(whole))}.{frac}")
        return parsed if isfinite(parsed) else None
    if match := _RAIL_NUM.search(text):
        scale = {"m": 1e-3, "k": 1e3}.get(match[2] or "", 1.0)
        parsed = float(match[1].replace(",", ".")) * scale
        return parsed if isfinite(parsed) else None
    return None


def collect_power_rails(network, indices, grounds, driven_nodes, variant="") -> list[tuple[int, float, str]]:
    rails: dict[int, tuple[float, str]] = {}
    for path, sheet in network.pages.items():
        wired_refs = {ep.ref for wire in sheet.wires for ep in wire.endpoints}
        for part in sheet.components.values():
            if part.kind != "vcc" or part.options.source or variant in part.options.exclusions or part.ref not in wired_refs:
                continue
            voltage = parse_power_rail_voltage(part.value)
            if voltage is None:
                continue
            node = indices[(path, Endpoint(part.ref, "1"))]
            if node in grounds:
                if abs(voltage) > 1e-9:
                    raise ValueError(f"Besleme hattı ({part.value}) doğrudan GND'ye kısa devre bağlı.")
                continue
            if node in driven_nodes:
                continue
            if node in rails:
                prev_v, _ = rails[node]
                if abs(prev_v - voltage) > 1e-6:
                    raise ValueError(f"Aynı besleme ağında çakışan gerilim değerleri: {prev_v:g} V ve {voltage:g} V.")
                continue
            rails[node] = (voltage, part.value.strip() or f"{voltage:g} V")
    return [(node, v, label) for node, (v, label) in sorted(rails.items())]


