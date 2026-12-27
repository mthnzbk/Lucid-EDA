from dataclasses import dataclass
from math import hypot, isfinite, sin, tau
import re

from ..reports import named_net
from .avr_hex import AVR_PINS, UnoCpu, read_hex
from .digital_display import CHARACTER_LCDS, DIGITAL_DISPLAYS, Pattern, connection_pins, display_frames
from .display_simulation import DisplayTrace, led_connections
from .firmware import GpioDrive, compile_firmware, firmware_notes
from .library import BOARD_TITLES, DISPLAY_ART
from .logic_simulation import LOGIC_KINDS, compile_logic
from .model import SCHEMATIC_MARKERS, Endpoint
from .network import Network, readable_path
from .sim_extra import (
    EXTRA_KINDS, build_extra_elements, next_ne555_states, stamp_extra_linear, stamp_extra_nonlinear,
)
from .sim_models import (
    BIPOLAR, BRANCH_VARIABLES, CAPACITORS, CONTROLLED, DIODES, DISPLAY_TEST_MODULES, ENG, INLINE,
    MOSFETS, SCALES, SUPPORTED, SWITCHES, VOLTAGE_SOURCES, Element, Trace, collect_power_rails,
    conductance_curve, controlled_current, eval_func_gen, junction, junction_branches, knee, number,
    parameters, relay_parameters, solve, switch_conductance,
)

def transient(network: Network, duration: float, steps: int, variant="") -> tuple[tuple[float, ...], list[Trace]]:
    times, traces, _ = simulate(network, duration, steps, variant)
    return times, traces


def simulate(network: Network, duration: float, steps: int, variant="", avr_images=None):
    if not isfinite(duration) or duration <= 0 or not 1 <= steps <= 500:
        raise ValueError("Geçerli süre ve adım sayısı gir.")
    indices = {endpoint: i for i, group in enumerate(network.nets) for endpoint in group}
    grounds = {
        indices[(path, Endpoint(part.ref, "1"))] for path, sheet in network.pages.items()
        for part in sheet.components.values() if part.kind == "ground"
    }
    if not grounds:
        raise ValueError("Simülasyon için devreye bir GND sembolü yerleştir.")

    logic = compile_logic(network, indices, variant)
    logic_nodes = logic.reactive_nodes() - grounds
    elements, displays, digital_displays = [], {}, {}
    opamps, regs, timers = [], [], []
    display_elements = set()
    gpio_drives, gpio_history, firmware_actions, avr_programs = {}, {}, [], []
    avr_images = avr_images or {}
    for path, sheet in network.pages.items():
        wired = {endpoint for wire in sheet.wires for endpoint in wire.endpoints}
        wired_refs = {endpoint.ref for endpoint in wired}
        scripts = firmware_notes(sheet)
        bundled_avr = {}
        for note in sheet.notes.values():
            header, _, payload = note.text.strip().partition("\n")
            if match := re.fullmatch(r"FWHEX\s+([A-Za-z][A-Za-z0-9_]*)", header.strip(), re.IGNORECASE):
                ref = match[1].upper()
                if ref in bundled_avr:
                    raise ValueError(f"{ref} için birden fazla FWHEX notu var.")
                if ref not in sheet.components or sheet.components[ref].kind != "uno":
                    raise ValueError(f"FWHEX {ref} için bu sayfada Uno R3 bulunamadı.")
                bundled_avr[ref] = payload
        for part in sheet.components.values():
            if (
                part.kind in SCHEMATIC_MARKERS or part.kind in LOGIC_KINDS
                or part.kind in {"test_point", "logic_probe"} or part.options.source
                or variant in part.options.exclusions or part.ref not in wired_refs
            ):
                continue
            name = f"{readable_path(path)} · {part.ref}"
            flash = avr_images.get((path, part.ref))
            if flash is None and part.ref in bundled_avr:
                flash = read_hex(bundled_avr[part.ref])
            if flash is not None or part.ref in scripts:
                symbol = sheet.symbol(part.kind)
                program = compile_firmware(part.ref, scripts[part.ref], symbol=symbol) if flash is None else None
                ground_keys = ("GND_POWER_1", "GND_POWER_2", "GND_DIGITAL", "GND", "GND1", "VSS", "VSS1", "EP/GND")
                ground = next((Endpoint(part.ref, key) for key in ground_keys if Endpoint(part.ref, key) in wired), None)
                if ground is None:
                    ground = next(
                        (Endpoint(part.ref, p.key) for p in symbol.pins
                         if Endpoint(part.ref, p.key) in wired and ("GND" in p.label.upper() or "VSS" in p.label.upper())),
                        None,
                    )
                if ground is None:
                    raise ValueError(f"{part.ref} yazılımı için GND/VSS pinini bağlayın.")
                read_pins = {action.when[0] for action in program.actions if action.when is not None} if program else set()
                ports = {}
                for pin in program.pins if program else AVR_PINS:
                    terminal = Endpoint(part.ref, pin)
                    if terminal in wired or pin in read_pins:
                        nodes = indices[(path, terminal)], indices[(path, ground)]
                        port = Element(f"{name} · {pin}", "firmware_gpio", nodes, ())
                        elements.append(port)
                        ports[pin] = port
                        gpio_drives[port] = GpioDrive("INPUT"), 0.
                        gpio_history[port] = []
                if program is not None:
                    firmware_actions.extend((action, ports) for action in program.actions if action.pin in ports)
                else:
                    avr_programs.append((UnoCpu(flash), ports))
                continue
            if part.kind == "relay_spdt":
                nominal, resistance = relay_parameters(part)
                terminals = tuple(Endpoint(part.ref, key) for key in ("A1", "A2"))
                coil = ()
                if all(terminal in wired for terminal in terminals):
                    coil = tuple(indices[(path, terminal)] for terminal in terminals)
                    elements.append(Element(f"{name} · Bobin", "resistor", coil, (resistance,)))
                common = Endpoint(part.ref, "COM")
                for key in ("NC", "NO"):
                    contact = Endpoint(part.ref, key)
                    if common in wired and contact in wired:
                        output = indices[(path, common)], indices[(path, contact)]
                        nodes = output + (coil or (output[0], output[0]))
                        elements.append(Element(f"{name} · {key}", "relay_contact", nodes, (nominal * .65, key == "NC")))
                continue
            if part.kind in DIGITAL_DISPLAYS:
                supply, ground, signal_keys = connection_pins(part.kind)
                low_keys = ("7", "8", "9", "10")
                wide = part.kind in CHARACTER_LCDS and not part.kind.endswith("_i2c") and all(
                    Endpoint(part.ref, key) in wired for key in low_keys
                )
                if wide:
                    signal_keys = signal_keys[:3] + low_keys + signal_keys[3:]
                terminals = tuple(Endpoint(part.ref, key) for key in (supply, ground, *signal_keys))
                if all(pin in wired for pin in terminals):
                    digital_displays[name] = (part.kind, part.value, tuple(indices[(path, pin)] for pin in terminals), wide)
                continue
            if part.kind.startswith("sevenseg_") or part.kind.startswith("matrix_"):
                lights = {}
                for light, anode, cathode in led_connections(part.kind):
                    terminals = (Endpoint(part.ref, anode), Endpoint(part.ref, cathode))
                    if all(pin in wired for pin in terminals):
                        nodes = tuple(indices[(path, pin)] for pin in terminals)
                        component = Element(f"{name} · {light}", "led", nodes, ())
                        elements.append(component)
                        lights[light] = component
                displays[name] = (part.kind, lights)
                display_elements.update(lights.values())
                continue
            if part.kind in EXTRA_KINDS:
                build_extra_elements(part, path, name, wired, indices, elements, opamps, regs, timers)
                continue
            if part.kind not in SUPPORTED:
                label = sheet.symbol(part.kind).name
                if part.kind == "uno":
                    detail = ("Uno kartını çalıştırmak için nota `FW A1` biçiminde yazılım ekleyin veya "
                              "Intel HEX dosyanızı `FWHEX A1` notuyla ya da HEX yükleme düğmesiyle bağlayın.")
                elif part.kind in BOARD_TITLES:
                    detail = "Bu kartın işlemci modeli henüz simülasyona dahil değil."
                else:
                    detail = "Bu bileşen türü henüz simülasyona dahil değil."
                raise ValueError(f"Simülasyon modeli bulunamadı · {readable_path(path)} / {part.ref} ({label}). {detail}")
            if part.kind in MOSFETS:
                keys = ("D", "S", "G")
            elif part.kind in BIPOLAR:
                keys = ("B", "C", "E")
            else:
                keys = ("1", "2")
            nodes = tuple(indices[(path, Endpoint(part.ref, key))] for key in keys)
            elements.append(Element(name, part.kind, nodes, parameters(part)))
    driven_nodes = {el.nodes[0] for el in (*regs, *opamps)}
    for el in elements:
        if el.kind in VOLTAGE_SOURCES:
            if el.nodes[1] in grounds:
                driven_nodes.add(el.nodes[0])
            elif el.nodes[0] in grounds:
                driven_nodes.add(el.nodes[1])
    gnd_node = min(grounds)
    for node, rail_v, label in collect_power_rails(network, indices, grounds, driven_nodes, variant):
        elements.append(Element(f"Besleme · {label}", "battery", (node, gnd_node), (rail_v,)))
    if not elements:
        raise ValueError("Simüle edilecek bağlı bileşen bulunamadı.")

    active = sorted(({node for element in elements for node in element.nodes} | logic_nodes) - grounds)
    row_of = {node: index for index, node in enumerate(active)}
    branch_rows = {
        element: index for index, element in enumerate(
            (element for element in elements if element.kind in BRANCH_VARIABLES), len(active),
        )
    }
    size = len(active) + len(branch_rows)
    if size > 80:
        raise ValueError("Temel simülasyon en fazla 80 düğüm ve kaynak değişkenini destekler.")
    dt = duration / steps
    if not dt:
        raise ValueError("Zaman adımı çok küçük.")
    nonlinear = {
        element: tuple(junction_branches(element)) for element in elements if element.kind in DIODES | BIPOLAR
    }
    controlled = [element for element in elements if element.kind in CONTROLLED]

    def control_nodes(element):
        return (element.nodes[2], element.nodes[1]) if element.kind in MOSFETS else element.nodes[2:]

    def voltage(solution, node):
        return solution[row_of[node]] if node in row_of else 0.0

    def difference(solution, nodes):
        a, b = nodes
        return voltage(solution, a) - voltage(solution, b)

    def linear_system(time, previous):
        matrix = [[0.0] * size for _ in range(size)]
        rhs = [0.0] * size
        for element in elements:
            if element.kind in CONTROLLED:
                if element.kind in MOSFETS:
                    gate = control_nodes(element)
                    stamp(matrix, rhs, gate, gate, 1e-9, 0.)
                continue
            if element in nonlinear or element.kind in EXTRA_KINDS:
                continue
            a, b = element.nodes
            kind, data = element.kind, element.data
            if element in branch_rows:
                row = branch_rows[element]
                for node, sign in ((a, 1), (b, -1)):
                    if node in row_of:
                        i = row_of[node]
                        matrix[i][row] += sign
                        matrix[row][i] += sign
                if kind == "inductor":
                    if previous is not None:
                        matrix[row][row] -= data[0] / dt
                        rhs[row] = -data[0] / dt * previous[row]
                elif kind == "sine_source":
                    rhs[row] = data[0] + data[1] * sin(tau * data[2] * time)
                elif kind == "func_gen":
                    rhs[row] = eval_func_gen(data, time)
                elif isinstance(data, Pattern):
                    rhs[row] = data.at(time)
                elif kind == "pulse_source" and previous is not None:
                    delay = data[2]
                    stop = delay + data[3] if len(data) == 4 else float("inf")
                    rhs[row] = data[1] if delay <= time < stop else data[0]
                else:
                    rhs[row] = data[0]
            elif kind == "resistor":
                stamp(matrix, rhs, (a, b), (a, b), 1 / data[0], 0.)
            elif kind in SWITCHES:
                stamp(matrix, rhs, (a, b), (a, b), switch_conductance(time, data), 0.)
            elif kind == "firmware_gpio":
                drive, started = gpio_drives[element]
                target, conductance = drive.at(time, started)
                stamp(matrix, rhs, (a, b), (a, b), conductance, -target * conductance)
            elif previous is not None:
                conductance = data[0] / dt
                stamp(matrix, rhs, (a, b), (a, b), conductance, -conductance * difference(previous, (a, b)))
        return matrix, rhs

    def stamp(matrix, rhs, output, control, conductance, offset):
        for node, sign in zip(output, (1, -1)):
            if node not in row_of:
                continue
            i = row_of[node]
            rhs[i] -= sign * offset
            for source, direction in zip(control, (1, -1)):
                if source in row_of:
                    matrix[i][row_of[source]] += sign * direction * conductance

    def sample(time, previous, drives=(), starting=None):
        base, rhs = linear_system(time, previous)
        # The weak shunt leaves an undriven output measurable without a singular matrix.
        for node in logic_nodes:
            index = row_of[node]
            base[index][index] += 1e-9
        for output, rail in drives:
            stamp(base, rhs, (output, rail), (output, rail), 1 / 50., 0.)
        stamp_extra_linear(opamps, timers, base, rhs, row_of, timer_states, lambda node: voltage(previous or [0.] * size, node))
        if not nonlinear and not controlled and not opamps and not regs:
            return solve(base, rhs)

        def tangent(at):
            matrix, vector = [row.copy() for row in base], rhs.copy()
            stamp_extra_nonlinear(opamps, regs, matrix, vector, row_of, at, voltage)
            for branches in nonlinear.values():
                for output, control, gain, forward, resistance, reverse in branches:
                    drop = difference(at, control)
                    current, slope = junction(drop, forward, resistance, reverse)
                    stamp(matrix, vector, output, control, gain * slope, gain * (current - slope * drop))
            for element in controlled:
                output, control = element.nodes[:2], control_nodes(element)
                drop, control_drop = difference(at, output), difference(at, control)
                current, output_slope, control_slope = controlled_current(element, drop, control_drop)
                stamp(matrix, vector, output, output, output_slope,
                      current - output_slope * drop - control_slope * control_drop)
                stamp(matrix, vector, output, control, control_slope, 0.)
            return matrix, vector

        def residual(at, matrix, vector):
            return hypot(
                *(sum(value * sample for value, sample in zip(row, at)) - wanted
                  for row, wanted in zip(matrix, vector)),
            )

        def converge(guess):
            matrix, vector = tangent(guess)
            error = residual(guess, matrix, vector)
            for _ in range(80):
                if error < 1e-9:
                    return guess
                target = solve(matrix, vector)
                step = 1.
                while step >= 1 / 1048576:
                    trial = [old + step * (new - old) for old, new in zip(guess, target)]
                    matrix, vector = tangent(trial)
                    trial_error = residual(trial, matrix, vector)
                    if trial_error < error:
                        guess, error = trial, trial_error
                        break
                    step /= 2
                else:
                    return None
            return None

        guess = starting if starting is not None else previous
        solution = converge([0.] * size if guess is None else guess)
        # A contact opening can move the solution far from the previous switch state.
        if solution is None and guess is not None:
            solution = converge([0.] * size)
        if solution is not None:
            return solution
        raise ValueError(f"Devre {time * 1000:.4g} ms anında yakınsamadı. Daha küçük zaman adımıyla deneyin.")

    def settle_logic(time, previous, state, starting=None):
        guess = starting if starting is not None else previous if previous is not None else [0.] * size
        seen = set()
        drives = logic.drives(lambda node: voltage(guess, node), state)
        for _ in range(80):
            if drives in seen:
                break
            seen.add(drives)
            solution = sample(time, previous, drives, guess)
            next_drives = logic.drives(lambda node: voltage(solution, node), state)
            if next_drives == drives:
                return solution, drives
            guess, drives = solution, next_drives
        raise ValueError(f"Mantık çıkışları {time * 1000:.4g} ms anında yerleşemedi. Geri besleme döngüsünü kontrol edin.")

    times = tuple(index * dt for index in range(steps + 1))
    result = []
    state = logic.initial()
    timer_states = (False,) * len(timers)
    has_logic = bool(logic.gates or logic.registers)
    pending = iter(sorted(firmware_actions, key=lambda item: item[0].time))
    next_action = next(pending, None)
    for time in times:
        previous = result[-1] if result else None
        while next_action is not None and next_action[0].time <= time + 1e-12:
            action, ports = next_action
            next_action = next(pending, None)
            if action.when is not None:
                pin, high = action.when
                if has_logic:
                    inputs, _ = settle_logic(action.time, previous, state)
                else:
                    inputs = sample(action.time, previous)
                if (difference(inputs, ports[pin].nodes) >= 2.5) != high:
                    continue
            gpio_drives[ports[action.pin]] = action.drive, action.time
        if avr_programs and time:
            inputs, _ = settle_logic(time, previous, state) if has_logic else (sample(time, previous), None)
            for cpu, ports in avr_programs:
                levels = {pin: difference(inputs, port.nodes) >= 2.5 for pin, port in ports.items()}
                for pin, drive in cpu.advance(time, levels):
                    if pin in ports:
                        gpio_drives[ports[pin]] = drive, time
        if has_logic:
            values, drives = settle_logic(time, previous, state)
            before_edge = lambda node: voltage(values, node)
            state = logic.remember_gates(before_edge, state)
            state = logic.advance_registers(before_edge, state)
            # Edge-triggered registers commit once per sample, after all have read the old outputs.
            if logic.drives(before_edge, state) != drives:
                values, _ = settle_logic(time, previous, state, values)
            state = logic.remember_gates(lambda node: voltage(values, node), state)
        else:
            values = sample(time, previous)
        if not all(isfinite(value) for value in values):
            raise ValueError("Simülasyon sayısal sınırları aştı.")
        result.append(values)
        if timers:
            timer_states = next_ne555_states(timers, timer_states, values, voltage)
        for port, (drive, started) in gpio_drives.items():
            gpio_history[port].append(drive.at(time, started))
    traces = []
    for node in active:
        group = network.nets[node]
        name = named_net(network, group)
        if not name:
            path, pin = min((path, pin) for path, pin in group if pin.pin)
            name = f"{readable_path(path)} · {pin.ref}.{pin.pin}"
        traces.append(Trace(name, tuple(solution[row_of[node]] for solution in result)))
    for element in elements:
        if element in display_elements or element.kind in EXTRA_KINDS:
            continue
        a, b, *_ = element.nodes
        if element in nonlinear:
            terminals = ((a, "Baz"), (b, "Kolektör"), (element.nodes[2], "Emiter")) if element.kind in BIPOLAR else ((a, "Anot"),)
            for node, label in terminals:
                currents = []
                for solution in result:
                    current = 0.
                    for output, control, gain, forward, resistance, reverse in nonlinear[element]:
                        drop = difference(solution, control)
                        direction = (output[0] == node) - (output[1] == node)
                        current += direction * gain * junction(drop, forward, resistance, reverse)[0]
                    currents.append(current)
                traces.append(Trace(f"{element.name} · {label} akımı", tuple(currents), "A"))
        else:
            current = []
            for index, solution in enumerate(result):
                if element in branch_rows:
                    value = solution[branch_rows[element]]
                elif element.kind == "resistor":
                    value = difference(solution, (a, b)) / element.data[0]
                elif element.kind in SWITCHES:
                    value = difference(solution, (a, b)) * switch_conductance(times[index], element.data)
                elif element.kind in CONTROLLED:
                    value = controlled_current(element, difference(solution, (a, b)), difference(solution, control_nodes(element)))[0]
                elif element.kind == "firmware_gpio":
                    target, conductance = gpio_history[element][index]
                    value = (difference(solution, (a, b)) - target) * conductance
                elif index:
                    change = difference(solution, (a, b)) - difference(result[index - 1], (a, b))
                    value = element.data[0] / dt * change
                else:
                    value = 0.
                current.append(value)
            traces.append(Trace(f"{element.name} · Akım", tuple(current), "A"))
    frames = []
    for name, (kind, lights) in displays.items():
        snapshots = tuple(
            frozenset(light for light, element in lights.items()
                      if junction(difference(solution, element.nodes), 1.8, 8.)[0] >= 0.0002)
            for solution in result
        )
        frames.append(DisplayTrace(name, DISPLAY_ART[kind], snapshots))
    for name, (kind, value, nodes, wide) in digital_displays.items():
        if not all(node in row_of or node in grounds for node in nodes):
            continue
        supply, ground, *signals = nodes
        states, previous = [], [0] * len(signals)
        for solution in result:
            origin = voltage(solution, ground)
            rail = voltage(solution, supply) - origin
            if rail < 1.8:
                previous = [0] * len(signals)
                states.append(None)
                continue
            for index, node in enumerate(signals):
                relative = voltage(solution, node) - origin
                if relative <= rail * .30:
                    previous[index] = 0
                elif relative >= rail * .70:
                    previous[index] = 1
            states.append(tuple(previous))
        snapshots = display_frames(kind, value, states, wide)
        frames.append(DisplayTrace(name, DISPLAY_ART[kind], snapshots))
    return times, traces, frames
