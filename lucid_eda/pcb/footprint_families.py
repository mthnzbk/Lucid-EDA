from .footprints import DEFAULTS

_RESISTOR_FPS = (
    "r_axial_762", "r_axial_1016", "r_axial_1524", "r_vertical_254",
    "smd_r_0402", "smd_r_0603", "smd_r_0805", "smd_r_1206", "smd_r_2512",
    "smd_0402", "smd_0603", "smd_0805", "smd_1206",
)
_CAP_FPS = (
    "capacitor_5mm", "cap_ceramic_254",
    "smd_c_0402", "smd_c_0603", "smd_c_0805", "smd_c_1206",
    "smd_0402", "smd_0603", "smd_0805", "smd_1206",
)
_ELEC_FPS = (
    "capacitor_radial_25", "cap_radial_35", "cap_radial_50",
    "smd_cap_6x5", "smd_cap_8x10", "smd_tant_b",
)
_INDUCTOR_FPS = (
    "inductor_axial_762", "inductor_radial_50",
    "smd_l_0805", "smd_l_1210", "smd_l_cd54", "smd_l_1040",
)
_DIODE_FPS = (
    "diode_do35_762", "diode_do41_1016", "diode_do201_1524",
    "sod323", "sod123", "sma_do214ac", "smb_do214aa", "smc_do214ab",
)
_LED_FPS = ("led_5mm", "smd_led_0603", "smd_led_0805", "smd_led_1206")
_BJT_FPS = ("to92_3", "sot23", "sot89_3", "sot223", "to126_3", "to220_3", "to247_3", "dpak_to252", "d2pak_to263")
_MOSFET_FPS = ("to220_3", "dpak_to252", "d2pak_to263", "sot23", "sot89_3", "sot223", "to92_3", "to126_3", "to247_3")
_REG_THT_FPS = ("to220_3", "sot223", "dpak_to252", "d2pak_to263", "to92_3", "sot89_3")
_REG_SMD_FPS = ("sot223", "dpak_to252", "d2pak_to263", "to220_3", "sot89_3", "to92_3")
_XTAL_FPS = ("crystal_hc49s", "smd_xtal_3225", "smd_xtal_5032")
_POT_FPS = ("pot_rv09_3pin", "trimpot_3296", "smd_trimpot_3x3")
_BTN_FPS = ("switch_2pin_508", "tact_6x6_2pin", "smd_tact_6x3")
_FUSE_FPS = ("fuse_5x20", "smd_fuse_1206")

_IC_BY_PINS: dict[int, tuple[str, ...]] = {
    4: ("dip4",),
    8: ("dip8", "soic8"),
    14: ("dip14", "soic14", "tssop14"),
    16: ("dip16", "soic16", "tssop16"),
    18: ("dip18",),
    20: ("dip20", "soic20", "tssop20", "vqfn20"),
    24: ("vqfn24", "qfn24_4x4"),
    28: ("dip28", "soic28", "qfn28_4x4"),
    32: ("tqfp32", "qfn32_4x4", "qfn32_5x5"),
    33: ("qfn32_5x5", "qfn32_4x4", "tqfp32"),
    40: ("dip40", "qfn40_5x5"),
    48: ("tqfp48", "qfn48_5x5", "qfn48_6x6", "qfn48_7x7"),
    49: ("qfn48_7x7", "qfn48_6x6", "qfn48_5x5", "tqfp48"),
    56: ("qfn56_7x7",),
    60: ("qfn60_7x7",),
    64: ("tqfp64", "qfn64_8x8"),
    100: ("lqfp100",),
    144: ("lqfp144", "bga144"),
}

COMPONENT_FAMILIES: dict[str, tuple[str, ...]] = {
    "resistor": _RESISTOR_FPS,
    "capacitor": _CAP_FPS,
    "electrolytic": _ELEC_FPS,
    "inductor": _INDUCTOR_FPS,
    "diode": _DIODE_FPS,
    "zener": _DIODE_FPS,
    "diac": _DIODE_FPS,
    "led": _LED_FPS,
    "npn": _BJT_FPS,
    "pnp": _BJT_FPS,
    "nmos": _MOSFET_FPS,
    "pmos": _MOSFET_FPS,
    "triac": _MOSFET_FPS,
    "ds18b20": ("to92_3", "sot23"),
    "lm7805": _REG_THT_FPS,
    "lm7809": _REG_THT_FPS,
    "lm7812": _REG_THT_FPS,
    "lm317": _REG_THT_FPS,
    "ams1117_33": _REG_SMD_FPS,
    "ams1117_50": _REG_SMD_FPS,
    "opamp": ("sot23_5", "dip8", "soic8"),
    "opamp_a": ("dip8", "soic8"),
    "opamp_b": ("dip8", "soic8"),
    "crystal": _XTAL_FPS,
    "oscillator_dip14": ("oscillator_dip14_4pin", "dip14", "soic14"),
    "fuse": _FUSE_FPS,
    "potentiometer": _POT_FPS,
    "trimpot": ("trimpot_3296", "smd_trimpot_3x3", "pot_rv09_3pin"),
    "button": _BTN_FPS,
    "switch": _BTN_FPS,
    "switch_spdt": ("switch_spdt_254",),
    "relay_spdt": ("relay_srd_5pin",),
    "buzzer_active": ("buzzer_12mm", "hdr_1x2", "terminal_2"),
    "buzzer_passive": ("buzzer_12mm", "hdr_1x2", "terminal_2"),
    "battery": ("battery_cr2032", "hdr_1x2", "terminal_2"),
    "pulse_source": ("hdr_1x2", "terminal_2"),
    "sine_source": ("hdr_1x2", "terminal_2"),
    "func_gen": ("hdr_1x2", "terminal_2"),
    "connector": ("hdr_1x2", "terminal_2"),
    "test_point": ("hdr_1x2",),
    "motor_dc": ("hdr_1x2", "terminal_2"),
    "motor_vibration": ("hdr_1x2", "terminal_2"),
    "motor_servo": ("hdr_1x3", "terminal_3"),
    "motor_stepper_4": ("hdr_1x4", "terminal_4"),
    "motor_stepper_5": ("hdr_1x5",),
    "usb_c": ("usb_c_11",),
    "usb_micro": ("usb_micro_6",),
    "ws2812b": ("ws2812b_5050",),
}


def _infer_family_from_meta(ref: str, current_name: str) -> tuple[str, ...]:
    low = current_name.casefold()
    if any(w in low for w in ("elektrolitik", "radyal kondansatör", "tantal")):
        return _ELEC_FPS
    if any(w in low for w in ("direnç", "smd 0", "smd 1")):
        return _RESISTOR_FPS
    if "kondansatör" in low:
        return _CAP_FPS
    if "bobin" in low:
        return _INDUCTOR_FPS
    if "led" in low:
        return _LED_FPS
    if any(w in low for w in ("diyot", "do-35", "do-41", "do-201", "sod-", "sma ", "smb ", "smc ")):
        return _DIODE_FPS
    if any(w in low for w in ("to-92", "to-220", "to-126", "to-247", "sot-23", "sot-89", "sot-223", "dpak", "d2pak")):
        return _MOSFET_FPS if "to-220" in low or "dpak" in low else _BJT_FPS
    if "kristal" in low:
        return _XTAL_FPS
    if "sigorta" in low:
        return _FUSE_FPS
    if any(w in low for w in ("potansiyometre", "trimpot")):
        return _POT_FPS
    if any(w in low for w in ("buton", "anahtar")):
        return _BTN_FPS

    prefix = "".join(ch for ch in ref.upper() if ch.isalpha())
    if prefix == "R":
        return _RESISTOR_FPS
    if prefix == "C":
        return _CAP_FPS
    if prefix == "L":
        return _INDUCTOR_FPS
    if prefix == "LED":
        return _LED_FPS
    if prefix == "D":
        return _DIODE_FPS
    if prefix == "Q":
        return _BJT_FPS
    if prefix == "RV":
        return _POT_FPS
    if prefix == "Y":
        return _XTAL_FPS
    if prefix == "F":
        return _FUSE_FPS
    if prefix == "SW":
        return _BTN_FPS
    if prefix == "BZ":
        return ("buzzer_12mm", "hdr_1x2")
    if prefix == "BT":
        return ("battery_cr2032", "hdr_1x2")
    return ()


def recommended_footprints(
    kind: str,
    pad_count: int,
    library: dict,
    *,
    ref: str = "",
    current_name: str = "",
    default_key: str = "",
) -> tuple[list[str], list[str]]:
    """Return `(recommended_keys, other_compatible_keys)` ordered by relevance."""
    candidates: list[str] = []

    def add(key: str | None) -> None:
        if key and key in library and key not in candidates:
            if len(library[key].pads) >= pad_count:
                candidates.append(key)

    add(default_key)
    if kind:
        add(DEFAULTS.get(kind))
        for k in COMPONENT_FAMILIES.get(kind, ()):
            add(k)
        if kind.startswith("header_"):
            add("hdr_" + kind.removeprefix("header_"))
            add("terminal_" + kind.rsplit("_", 1)[-1].split("x")[-1])
        elif kind.startswith("terminal_"):
            add(kind)
            add("hdr_1x" + kind.removeprefix("terminal_"))
    else:
        for k in _infer_family_from_meta(ref, current_name):
            add(k)

    # Also include same-pin-count IC / header / board siblings when appropriate
    if kind.startswith(("stm32", "attiny", "atmega", "avr", "pic", "atsamd", "rp2", "esp32", "74hc", "ne555", "lm", "tl", "mcp", "24lc", "pcf", "max", "ft232", "ch340", "uln", "l29", "cd40")) or not candidates:
        for k in _IC_BY_PINS.get(pad_count, ()):
            add(k)

    # If the component is a connector/header/module with an exact pad count, include matching headers/boards
    if not candidates:
        for k, fp in library.items():
            if len(fp.pads) == pad_count:
                add(k)

    # Put exact pad-count matches before larger-pad-count options within recommended
    rec_exact = [k for k in candidates if len(library[k].pads) == pad_count]
    rec_larger = [k for k in candidates if len(library[k].pads) > pad_count]
    recommended = rec_exact + rec_larger
    rec_set = set(recommended)

    others = sorted(
        (k for k, fp in library.items() if k not in rec_set and len(fp.pads) >= pad_count),
        key=lambda k: (len(library[k].pads) != pad_count, library[k].name),
    )
    return recommended, others
