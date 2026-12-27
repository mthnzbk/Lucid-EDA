from .symbol_types import Pin, Symbol


HC00_UNITS = {
    "A": "74hc00_a",
    "B": "74hc00_b",
    "C": "74hc00_c",
    "D": "74hc00_d",
    "E": "74hc00_power",
}
HC00_UNIT_KINDS = frozenset(HC00_UNITS.values())
HC00_GATE_KINDS = HC00_UNIT_KINDS - {HC00_UNITS["E"]}

# SN74HC00 14-pin package, TI datasheet SCLS181H section 5.
HC00_GATE_PINS = {"A": ("1", "2", "3"), "B": ("4", "5", "6"), "C": ("9", "10", "8"), "D": ("12", "13", "11")}
HC00_SYMBOLS = {
    HC00_UNITS[letter]: Symbol(f"74HC00 NAND {letter}", "Entegreler · Sayısal mantık", "U", "74HC00", (
        Pin(first, "A", -48, -16, role="input"),
        Pin(second, "B", -48, 16, role="input"),
        Pin(output, "Y", 48, 0, role="output"),
    ))
    for letter, (first, second, output) in HC00_GATE_PINS.items()
}
HC00_SYMBOLS[HC00_UNITS["E"]] = Symbol("74HC00 besleme birimi", "Entegreler · Sayısal mantık", "U", "74HC00", (
    Pin("14", "VCC", -48, -16, role="power_in"),
    Pin("7", "GND", -48, 16),
))
