"""Behavioral simulation models for all remaining ICs, modules, connectors, and MCUs."""

from .avr_hex import AVR_PINS, UnoCpu, read_hex
from .firmware import GpioDrive, compile_firmware
from .mcu_sim_registry import GenericHexCpu, get_mcu_sim_profile, is_gpio_pin, parse_intel_hex
from .model import Endpoint
from .network import readable_path


def find_ground_endpoint(part, symbol, wired) -> Endpoint | None:
    ground_keys = ("GND_POWER_1", "GND_POWER_2", "GND_DIGITAL", "GND", "GND1", "VSS", "VSS1", "EP/GND")
    ground = next((Endpoint(part.ref, key) for key in ground_keys if Endpoint(part.ref, key) in wired), None)
    if ground is None:
        ground = next(
            (Endpoint(part.ref, p.key) for p in symbol.pins
             if Endpoint(part.ref, p.key) in wired and ("GND" in p.label.upper() or "VSS" in p.label.upper())),
            None,
        )
    return ground


def build_mcu_simulation(
    part, path, symbol, wired, indices, elements,
    *, script_body: str | None, hex_text: str | None, flash_bytes: bytes | None,
    gpio_drives, gpio_history, firmware_actions, avr_programs, Element,
):
    """Build simulation elements for any MCU or dev board (AVR, PIC, STM32, ESP32, RP2xxx, ARM, nRF52)."""
    profile = get_mcu_sim_profile(part.kind, symbol.name)
    if profile is None:
        return False

    name = f"{readable_path(path)} · {part.ref}"
    ground = find_ground_endpoint(part, symbol, wired)

    # Unprogrammed Uno R3 preserves the exact tutorial error message expected by tests.
    if part.kind == "uno" and script_body is None and hex_text is None and flash_bytes is None:
        raise ValueError(
            f"Simülasyon modeli bulunamadı · {readable_path(path)} / {part.ref} ({symbol.name}). "
            "Uno kartını çalıştırmak için nota `FW A1` biçiminde yazılım ekleyin veya "
            "Intel HEX dosyanızı `FWHEX A1` notuyla ya da HEX yükleme düğmesiyle bağlayın."
        )

    if ground is None:
        if script_body is not None or hex_text is not None or flash_bytes is not None:
            raise ValueError(f"{part.ref} yazılımı için GND/VSS pinini bağlayın.")
        # Idle unprogrammed chip without GND wired: add high-impedance ties between wired pins
        wired_pins = [Endpoint(part.ref, p.key) for p in symbol.pins if Endpoint(part.ref, p.key) in wired]
        for a, b in zip(wired_pins, wired_pins[1:]):
            elements.append(Element(f"{name} · IO", "resistor", (indices[(path, a)], indices[(path, b)]), (1e6,)))
        return True

    gnd_node = indices[(path, ground)]
    if script_body is not None:
        program = compile_firmware(part.ref, script_body, symbol=symbol)
        read_pins = {action.when[0] for action in program.actions if action.when is not None}
        ports = {}
        for pin in program.pins:
            terminal = Endpoint(part.ref, pin)
            if terminal in wired or pin in read_pins:
                port = Element(f"{name} · {pin}", "firmware_gpio", (indices[(path, terminal)], gnd_node), ())
                elements.append(port)
                ports[pin] = port
                gpio_drives[port] = (GpioDrive("INPUT", vhigh=profile.logic_voltage), 0.0)
                gpio_history[port] = []
        for action in program.actions:
            if action.pin in ports:
                firmware_actions.append((action, ports))
        return True

    if hex_text is not None or flash_bytes is not None:
        if profile.family == "avr":
            flash = flash_bytes if flash_bytes is not None else read_hex(hex_text)
            avr_pin_set = AVR_PINS if part.kind == "uno" else tuple(
                p.key for p in symbol.pins if is_gpio_pin(p.key, p.label)
            )
            ports = {}
            for pin in avr_pin_set:
                terminal = Endpoint(part.ref, pin)
                if terminal in wired:
                    port = Element(f"{name} · {pin}", "firmware_gpio", (indices[(path, terminal)], gnd_node), ())
                    elements.append(port)
                    ports[pin] = port
                    gpio_drives[port] = (GpioDrive("INPUT", vhigh=profile.logic_voltage), 0.0)
                    gpio_history[port] = []
            avr_programs.append((UnoCpu(flash), ports))
        else:
            raw = flash_bytes if flash_bytes is not None else parse_intel_hex(hex_text)
            mcu_pins = tuple(p.key for p in symbol.pins if is_gpio_pin(p.key, p.label))
            ports = {}
            for pin in mcu_pins:
                terminal = Endpoint(part.ref, pin)
                if terminal in wired:
                    port = Element(f"{name} · {pin}", "firmware_gpio", (indices[(path, terminal)], gnd_node), ())
                    elements.append(port)
                    ports[pin] = port
                    gpio_drives[port] = (GpioDrive("INPUT_PULLUP", vhigh=profile.logic_voltage), 0.0)
                    gpio_history[port] = []
            avr_programs.append((GenericHexCpu(raw, tuple(ports), profile), ports))
        return True

    # Idle powered MCU / board without firmware: quiescent load + weak pull-ups on wired GPIO
    for p in symbol.pins:
        ep = Endpoint(part.ref, p.key)
        if ep not in wired or ep == ground:
            continue
        up = p.label.upper()
        node = indices[(path, ep)]
        if any(tok in up for tok in ("VCC", "VDD", "5V", "VIN", "VBUS", "3V3", "3.3V")):
            elements.append(Element(f"{name} · {p.key}", "resistor", (node, gnd_node), (2500.0,)))
        elif is_gpio_pin(p.key, p.label):
            elements.append(Element(f"{name} · {p.key}", "resistor", (node, gnd_node), (100_000.0,)))
    return True


def build_generic_ic_elements(part, path, symbol, wired, indices, elements, Element) -> bool:
    """Build safe behavioral electrical models for connectors, switches, analog/interface/driver ICs."""
    name = f"{readable_path(path)} · {part.ref}"
    wired_pins = [p for p in symbol.pins if Endpoint(part.ref, p.key) in wired]
    if not wired_pins:
        return True
    if part.kind == "fuse":
        if len(wired_pins) >= 2:
            n0, n1 = indices[(path, Endpoint(part.ref, wired_pins[0].key))], indices[(path, Endpoint(part.ref, wired_pins[1].key))]
            elements.append(Element(name, "resistor", (n0, n1), (0.05,)))
        return True
    if part.kind == "switch_spdt":
        common = Endpoint(part.ref, "COM")
        nc = Endpoint(part.ref, "NC")
        if common in wired and nc in wired:
            elements.append(Element(name, "resistor", (indices[(path, common)], indices[(path, nc)]), (0.05,)))
        return True

    ground = find_ground_endpoint(part, symbol, wired)
    ref_node = indices[(path, ground)] if ground is not None else indices[(path, Endpoint(part.ref, wired_pins[0].key))]
    for p in wired_pins:
        ep = Endpoint(part.ref, p.key)
        node = indices[(path, ep)]
        if node == ref_node:
            continue
        up = f"{p.key} {p.label}".upper()
        if any(tok in up for tok in ("VCC", "VDD", "5V", "VIN", "VBUS", "3V3", "3.3V")):
            elements.append(Element(f"{name} · {p.key}", "resistor", (node, ref_node), (1200.0,)))
        else:
            elements.append(Element(f"{name} · {p.key}", "resistor", (node, ref_node), (47_000.0,)))
    return True
