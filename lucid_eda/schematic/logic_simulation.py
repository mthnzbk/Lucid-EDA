from dataclasses import dataclass

from ..reports import physical_id
from .model import Endpoint
from .network import readable_path
from .packages import HC00_GATE_PINS, HC00_UNIT_KINDS


LOGIC_KINDS = HC00_UNIT_KINDS | {"74hc00", "74hc04", "74hc08", "74hc14", "74hc32", "74hc86", "74hc595"}
QUAD_2IN_PINS = (("1", "2", "3"), ("4", "5", "6"), ("8", "9", "10"), ("11", "12", "13"))
QUAD_OPS = {"74hc08": "and", "74hc32": "or", "74hc86": "xor"}
SCHMITT_PINS = (("1", "2"), ("3", "4"), ("5", "6"), ("9", "8"), ("11", "10"), ("13", "12"))
REGISTER_INPUTS = ("14", "11", "12", "10", "13")  # SER, SRCLK, RCLK, /SRCLR, /OE
REGISTER_OUTPUTS = ("15", "1", "2", "3", "4", "5", "6", "7", "9")  # QA–QH, QH'
Node = int | None
Level = bool | None


@dataclass(frozen=True)
class Power:
    high: Node
    low: Node

    def range(self, voltage):
        if self.high is None or self.low is None:
            return None
        low = voltage(self.low)
        span = voltage(self.high) - low
        return (low, span) if span >= 2. - 1e-6 else None


def read_input(voltage, pin, rails, low=.30, high=.70):
    if pin is None or rails is None:
        return None
    origin, span = rails
    level = (voltage(pin) - origin) / span
    if level >= high:
        return True
    if level <= low:
        return False
    return None


@dataclass(frozen=True)
class Gate:
    power: Power
    inputs: tuple[Node, ...]
    output: int
    schmitt: bool = False
    op: str = "nand"

    def level(self, voltage, previous):
        rails = self.power.range(voltage)
        if rails is None:
            return None
        if self.schmitt or self.op == "not":
            if self.inputs[0] is None:
                return None
            low, high = (.35, .56) if self.schmitt else (.30, .70)
            bit = read_input(voltage, self.inputs[0], rails, low=low, high=high)
            return previous if bit is None else not bit
        bits = tuple(read_input(voltage, pin, rails) for pin in self.inputs)
        if None in bits:
            if self.op == "nand" and False in bits:
                return True
            if self.op == "and" and False in bits:
                return False
            if self.op == "or" and True in bits:
                return True
            return None
        if self.op == "and":
            return all(bits)
        if self.op == "or":
            return any(bits)
        if self.op == "xor":
            return sum(bits) % 2 == 1
        return not all(bits)


@dataclass(frozen=True)
class RegisterState:
    shift: tuple[Level, ...] = (False,) * 8
    latched: tuple[Level, ...] = (False,) * 8
    shift_clk: Level = None
    latch_clk: Level = None


@dataclass(frozen=True)
class Register:
    power: Power
    inputs: tuple[Node, ...]
    outputs: tuple[Node, ...]

    def levels(self, voltage, state):
        rails = self.power.range(voltage)
        if rails is None:
            return (None,) * 9
        enabled = read_input(voltage, self.inputs[4], rails) is False
        serial = False if read_input(voltage, self.inputs[3], rails) is False else state.shift[-1]
        parallel = state.latched if enabled else (None,) * 8
        return (*parallel, serial)

    def advance(self, voltage, old):
        rails = self.power.range(voltage)
        if rails is None:
            return RegisterState()
        data, shift_clk, latch_clk, clear, _ = (read_input(voltage, pin, rails) for pin in self.inputs)
        shift_clk = old.shift_clk if shift_clk is None else shift_clk
        latch_clk = old.latch_clk if latch_clk is None else latch_clk
        before_shift = (False,) * 8 if clear is False else old.shift
        latched = before_shift if old.latch_clk is False and latch_clk is True else old.latched
        shifted = before_shift
        if clear is True and old.shift_clk is False and shift_clk is True:
            shifted = (data, *before_shift[:-1])
        return RegisterState(shifted, latched, shift_clk, latch_clk)


@dataclass(frozen=True)
class LogicCircuit:
    gates: tuple[Gate, ...]
    registers: tuple[Register, ...]

    def initial(self):
        return (None,) * len(self.gates), tuple(RegisterState() for _ in self.registers)

    def reactive_nodes(self):
        nodes = set()
        for gate in self.gates:
            nodes.update((gate.power.high, gate.power.low, *gate.inputs, gate.output))
        for register in self.registers:
            nodes.update((register.power.high, register.power.low, *register.inputs, *register.outputs))
        nodes.discard(None)
        return nodes

    def drives(self, voltage, state):
        gate_states, register_states = state
        drives = []
        for gate, previous in zip(self.gates, gate_states):
            level = gate.level(voltage, previous)
            if level is not None:
                rail = gate.power.high if level else gate.power.low
                drives.append((gate.output, rail))
        for register, memory in zip(self.registers, register_states):
            levels = register.levels(voltage, memory)
            for node, level in zip(register.outputs, levels):
                if node is not None and level is not None:
                    rail = register.power.high if level else register.power.low
                    drives.append((node, rail))
        return tuple(drives)

    def advance_registers(self, voltage, state):
        gates, registers = state
        return gates, tuple(chip.advance(voltage, memory) for chip, memory in zip(self.registers, registers))

    def remember_gates(self, voltage, state):
        gates, registers = state
        return tuple(gate.level(voltage, old) for gate, old in zip(self.gates, gates)), registers


def compile_logic(network, indices, variant):
    packages = {}
    gates = []
    registers = []

    def add_gates(pin_map, power, pin_groups, schmitt=False, op="nand"):
        for *inputs, output in pin_groups:
            if (node := pin_map.get(output)) is not None:
                gates.append(Gate(power, tuple(pin_map.get(key) for key in inputs), node, schmitt, op))

    for path, sheet in network.pages.items():
        for part in sheet.components.values():
            if part.kind not in LOGIC_KINDS or variant in part.options.exclusions:
                continue
            pin_map = {
                pin.key: index
                for pin in sheet.symbol(part.kind).pins
                if (index := indices.get((path, Endpoint(part.ref, pin.key)))) is not None
                and len(network.nets[index]) > 1
                and Endpoint(part.ref, pin.key) not in sheet.no_connect
            }
            if part.kind in HC00_UNIT_KINDS:
                unit_map = packages.setdefault(physical_id(path, part), {})
                letter = part.options.unit
                if letter in unit_map:
                    raise ValueError(f"Yinelenen 74HC00 birimi · {readable_path(path)} / {part.ref}")
                unit_map[letter] = pin_map
            elif part.kind == "74hc00":
                power = Power(pin_map.get("14"), pin_map.get("7"))
                add_gates(pin_map, power, HC00_GATE_PINS.values())
            elif part.kind == "74hc14":
                power = Power(pin_map.get("14"), pin_map.get("7"))
                add_gates(pin_map, power, SCHMITT_PINS, schmitt=True)
            elif part.kind == "74hc04":
                power = Power(pin_map.get("14"), pin_map.get("7"))
                add_gates(pin_map, power, SCHMITT_PINS, op="not")
            elif part.kind in QUAD_OPS:
                power = Power(pin_map.get("14"), pin_map.get("7"))
                add_gates(pin_map, power, QUAD_2IN_PINS, op=QUAD_OPS[part.kind])
            else:
                power = Power(pin_map.get("16"), pin_map.get("8"))
                inputs = tuple(pin_map.get(pin) for pin in REGISTER_INPUTS)
                outputs = tuple(pin_map.get(pin) for pin in REGISTER_OUTPUTS)
                if any(pin is not None for pin in outputs):
                    registers.append(Register(power, inputs, outputs))

    for unit_map in packages.values():
        supply = unit_map.get("E", {})
        power = Power(supply.get("14"), supply.get("7"))
        for letter, pin_group in HC00_GATE_PINS.items():
            add_gates(unit_map.get(letter, {}), power, (pin_group,))

    return LogicCircuit(tuple(gates), tuple(registers))
