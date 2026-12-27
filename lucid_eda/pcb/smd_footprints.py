from .model import Footprint, PadSpec


def _smd(number: str, x: float, y: float, w: float, h: float) -> PadSpec:
    return PadSpec(str(number), round(x, 3), round(y, 3), round(min(w, h), 3), 0., ("F.Cu",), "rect", round(w, 3), round(h, 3))


def _tht(number: str, x: float, y: float, dia: float = 1.7, drill: float = .9) -> PadSpec:
    return PadSpec(str(number), round(x, 3), round(y, 3), round(dia, 3), round(drill, 3), ("F.Cu", "B.Cu"), "circle")


def smd_chip(name: str, pitch: float, pad_w: float, pad_h: float, body_w: float, body_h: float, body_z: float = .6) -> Footprint:
    return Footprint(name, (_smd("1", -pitch / 2, 0., pad_w, pad_h), _smd("2", pitch / 2, 0., pad_w, pad_h)), body_w, body_h, body_z)


def sot23() -> Footprint:
    pads = (_smd("1", -.95, 1., .65, .8), _smd("2", .95, 1., .65, .8), _smd("3", 0., -1., .65, .8))
    return Footprint("SOT-23", pads, 2.9, 1.3, 1.1)


def sot223() -> Footprint:
    pads = (_smd("1", -2.3, 3.1, 1.1, 1.6), _smd("2", 0., 3.1, 1.1, 1.6), _smd("3", 2.3, 3.1, 1.1, 1.6), _smd("4", 0., -3.1, 3.2, 1.8))
    return Footprint("SOT-223", pads, 6.5, 3.5, 1.6)


def to220_3() -> Footprint:
    pads = tuple(_tht(str(i + 1), (i - 1) * 2.54, 0., 1.9, 1.0) for i in range(3))
    return Footprint("TO-220-3", pads, 10.2, 4.5, 9.5)


def to92_3() -> Footprint:
    pads = tuple(_tht(str(i + 1), (i - 1) * 1.27, 0., 1.4, .75) for i in range(3))
    return Footprint("TO-92-3", pads, 4.6, 3.6, 4.8)


def ws2812b_5050() -> Footprint:
    pads = (
        _smd("1", -2.45, -1.6, 1.5, 1.1), _smd("2", -2.45, 1.6, 1.5, 1.1),
        _smd("3", 2.45, 1.6, 1.5, 1.1), _smd("4", 2.45, -1.6, 1.5, 1.1),
    )
    return Footprint("WS2812B 5050", pads, 5.0, 5.0, 1.6)


def usb_micro_6() -> Footprint:
    pads = tuple(_smd(str(i + 1), (i - 2) * .65, -2.65, .4, 1.35) for i in range(5)) + (_smd("6", 0., 1.2, 7.6, 1.8),)
    return Footprint("USB Micro-B (SMD)", pads, 7.5, 5.0, 2.6)


def usb_c_11() -> Footprint:
    pads = (
        tuple(_smd(str(i + 1), (i - 2) * .8, -3.2, .45, 1.1) for i in range(5))
        + tuple(_smd(str(i + 6), (i - 2) * .8, -1.8, .45, 1.1) for i in range(5))
        + (_smd("11", 0., 1.8, 8.9, 1.8),)
    )
    return Footprint("USB Type-C (SMD)", pads, 8.9, 7.3, 3.2)


def soic(count: int, span: float, body_w: float, body_h: float, pad_w: float = 1.5, pad_h: float = .6) -> Footprint:
    half = count // 2
    pads = []
    for i in range(half):
        y = (i - (half - 1) / 2) * 1.27
        pads.append(_smd(str(i + 1), -span / 2, y, pad_w, pad_h))
    for i in range(half):
        y = ((half - 1) / 2 - i) * 1.27
        pads.append(_smd(str(half + i + 1), span / 2, y, pad_w, pad_h))
    return Footprint(f"SOIC-{count}", tuple(pads), body_w, body_h, 1.75)


def quad_flat(
    name: str, counts: tuple[int, int, int, int], pitch: float, span_x: float, span_y: float,
    body_w: float, body_h: float, pad_len: float, pad_w: float, ep: float = 0., body_h_z: float = 1.0,
) -> Footprint:
    """Build 4-sided TQFP/QFN/VQFN/LGA footprint (left, bottom, right, top counter-clockwise)."""
    left_n, bot_n, right_n, top_n = counts
    pads = []
    idx = 1
    for i in range(left_n):
        pads.append(_smd(str(idx), -span_x / 2, (i - (left_n - 1) / 2) * pitch, pad_len, pad_w))
        idx += 1
    for i in range(bot_n):
        pads.append(_smd(str(idx), (i - (bot_n - 1) / 2) * pitch, span_y / 2, pad_w, pad_len))
        idx += 1
    for i in range(right_n):
        pads.append(_smd(str(idx), span_x / 2, ((right_n - 1) / 2 - i) * pitch, pad_len, pad_w))
        idx += 1
    for i in range(top_n):
        pads.append(_smd(str(idx), ((top_n - 1) / 2 - i) * pitch, -span_y / 2, pad_w, pad_len))
        idx += 1
    if ep > 0:
        pads.append(_smd(str(idx), 0., 0., ep, ep))
    return Footprint(name, tuple(pads), body_w, body_h, body_h_z)


def qfn(name: str, count: int, pitch: float, body: float, ep: float, pad_len: float, pad_w: float) -> Footprint:
    side = count // 4
    span = body - .1
    return quad_flat(name, (side, side, side, side), pitch, span, span, body, body, pad_len, pad_w, ep=ep, body_h_z=.9)


def tqfp(count: int, pitch: float, body: float, pad_len: float, pad_w: float) -> Footprint:
    side = count // 4
    span = body + 1.6
    return quad_flat(f"TQFP-{count}", (side, side, side, side), pitch, span, span, body, body, pad_len, pad_w, body_h_z=1.2)


def wroom(
    name: str, left_n: int, bot_n: int, right_n: int, pitch: float, body_w: float, body_h: float,
    ep_w: float = 3.5, ep_h: float = 3.5,
) -> Footprint:
    pads = []
    idx = 1
    y0 = -body_h / 2 + 6.0 if bot_n else -(left_n - 1) * pitch / 2
    for i in range(left_n):
        pads.append(_smd(str(idx), -body_w / 2 + .2, y0 + i * pitch, 1.5, .85))
        idx += 1
    for i in range(bot_n):
        x = (i - (bot_n - 1) / 2) * pitch
        pads.append(_smd(str(idx), x, body_h / 2 - .2, .85, 1.5))
        idx += 1
    for i in range(right_n):
        y = y0 + (right_n - 1 - i) * pitch
        pads.append(_smd(str(idx), body_w / 2 - .2, y, 1.5, .85))
        idx += 1
    pads.append(_smd(str(idx), 0., 0., ep_w, ep_h))
    return Footprint(name, tuple(pads), body_w, body_h, 3.1)


SMD_FOOTPRINTS: dict[str, Footprint] = {
    "smd_0402": smd_chip("SMD 0402", 1.0, .55, .55, 1.0, .5, .35),
    "smd_0603": smd_chip("SMD 0603", 1.6, .8, .9, 1.6, .8, .45),
    "smd_0805": smd_chip("SMD 0805", 2.0, 1.0, 1.3, 2.0, 1.25, .6),
    "smd_1206": smd_chip("SMD 1206", 3.1, 1.2, 1.7, 3.2, 1.6, .6),
    "smd_r_0402": smd_chip("SMD Direnç 0402", 1.0, .55, .55, 1.0, .5, .35),
    "smd_r_0603": smd_chip("SMD Direnç 0603", 1.6, .8, .9, 1.6, .8, .45),
    "smd_r_0805": smd_chip("SMD Direnç 0805", 2.0, 1.0, 1.3, 2.0, 1.25, .55),
    "smd_r_1206": smd_chip("SMD Direnç 1206", 3.1, 1.2, 1.7, 3.2, 1.6, .6),
    "smd_c_0402": smd_chip("SMD Kondansatör 0402", 1.0, .55, .55, 1.0, .5, .5),
    "smd_c_0603": smd_chip("SMD Kondansatör 0603", 1.6, .8, .9, 1.6, .8, .8),
    "smd_c_0805": smd_chip("SMD Kondansatör 0805", 2.0, 1.0, 1.3, 2.0, 1.25, 1.15),
    "smd_c_1206": smd_chip("SMD Kondansatör 1206", 3.1, 1.2, 1.7, 3.2, 1.6, 1.3),
    "smd_cap_6x5": smd_chip("SMD Elektrolitik 6,3×5,4 mm", 4.6, 2.4, 1.6, 6.6, 6.6, 5.4),
    "smd_tant_b": smd_chip("SMD Tantal B (3528)", 2.9, 1.1, 2.2, 3.5, 2.8, 1.9),
    "sod323": smd_chip("SOD-323 Diyot", 2.2, .85, .8, 1.7, 1.25, .95),
    "sod123": smd_chip("SOD-123", 3.2, 1.1, 1.2, 2.7, 1.6, 1.1),
    "sma_do214ac": smd_chip("SMA (DO-214AC) Diyot", 4.2, 1.6, 1.7, 4.3, 2.6, 2.1),
    "smb_do214aa": smd_chip("SMB (DO-214AA) Diyot", 4.5, 1.8, 2.2, 4.5, 3.6, 2.2),
    "smd_led_0603": smd_chip("SMD LED 0603", 1.6, .8, .9, 1.6, .8, .65),
    "smd_led_0805": smd_chip("SMD LED 0805", 2.0, 1.0, 1.3, 2.0, 1.25, .8),
    "smd_led_1206": smd_chip("SMD LED 1206", 3.1, 1.2, 1.7, 3.2, 1.6, .9),
    "sot23": sot23(),
    "sot223": sot223(),
    "to220_3": to220_3(),
    "to92_3": to92_3(),
    "ws2812b_5050": ws2812b_5050(),
    "usb_micro_6": usb_micro_6(),
    "usb_c_11": usb_c_11(),
    "soic8": soic(8, 5.4, 3.9, 4.9),
    "soic14": soic(14, 5.4, 3.9, 8.65),
    "soic20": soic(20, 9.3, 7.5, 12.8, 1.8, .6),
    "soic28": soic(28, 9.3, 7.5, 17.9, 1.8, .6),
    "tqfp32": tqfp(32, .8, 7., 1.2, .45),
    "tqfp48": tqfp(48, .5, 7., 1.2, .28),
    "tqfp64": tqfp(64, .5, 10., 1.2, .28),
    "vqfn20": qfn("VQFN-20", 20, .4, 3., 1.4, .55, .22),
    "vqfn24": qfn("VQFN-24", 24, .5, 4., 2.2, .65, .25),
    "qfn24_4x4": qfn("QFN-24 (4×4 mm)", 24, .5, 4., 2.2, .65, .25),
    "qfn28_4x4": qfn("QFN-28 (4×4 mm)", 28, .4, 4., 2.2, .6, .22),
    "qfn32_4x4": qfn("QFN-32 (4×4 mm)", 32, .4, 4., 2.2, .55, .20),
    "qfn32_5x5": qfn("QFN-32 (5×5 mm)", 32, .5, 5., 3., .65, .25),
    "qfn40_5x5": qfn("QFN-40 (5×5 mm)", 40, .4, 5., 3., .6, .20),
    "qfn48_5x5": qfn("QFN-48 (5×5 mm)", 48, .35, 5., 3., .55, .18),
    "qfn48_6x6": qfn("QFN-48 (6×6 mm)", 48, .4, 6., 3.8, .65, .22),
    "qfn48_7x7": qfn("QFN-48 / LGA-48 (7×7 mm)", 48, .5, 7., 4.5, .7, .25),
    "qfn56_7x7": qfn("QFN-56 (7×7 mm)", 56, .4, 7., 4.6, .65, .22),
    "qfn60_7x7": qfn("QFN-60 (7×7 mm)", 60, .4, 7., 4.6, .6, .20),
    "qfn64_8x8": qfn("QFN-64 (8×8 mm)", 64, .4, 8., 5.2, .65, .22),
    "esp32_wroom_32e": wroom("ESP32-WROOM-32E", 14, 10, 14, 1.27, 18., 25.5),
    "esp32_wroom_32ue": wroom("ESP32-WROOM-32UE", 14, 10, 14, 1.27, 18., 19.2),
    "esp32_s3_wroom_1": wroom("ESP32-S3-WROOM-1", 14, 12, 14, 1.27, 18., 25.5),
    "esp32_s3_wroom_1u": wroom("ESP32-S3-WROOM-1U", 14, 12, 14, 1.27, 18., 19.2),
    "esp32_c3_wroom_02": wroom("ESP32-C3-WROOM-02", 9, 0, 9, 1.5, 18., 20.),
    "esp32_c5_wroom_1": wroom("ESP32-C5-WROOM-1", 12, 10, 12, 1.27, 18., 25.5),
    "esp32_c6_wroom_1": wroom("ESP32-C6-WROOM-1", 12, 10, 12, 1.27, 18., 25.5),
    "esp32_s3_mini_1": quad_flat("ESP32-S3-MINI-1", (11, 10, 10, 10), .8, 14.2, 19.3, 15.4, 20.5, .8, .4, ep=4.5, body_h_z=2.4),
    "esp8684_mini_1": quad_flat("ESP8684-MINI-1", (9, 9, 9, 8), .8, 12.0, 15.4, 13.2, 16.6, .8, .4, ep=3.8, body_h_z=2.4),
    "esp32_c3_mini_1": quad_flat("ESP32-C3-MINI-1", (9, 9, 9, 9), .8, 12.0, 15.4, 13.2, 16.6, .8, .4, ep=3.8, body_h_z=2.4),
    "esp32_c6_mini_1": quad_flat("ESP32-C6-MINI-1", (9, 9, 9, 9), .8, 12.0, 15.4, 13.2, 16.6, .8, .4, ep=3.8, body_h_z=2.4),
    "esp32_h2_mini_1": quad_flat("ESP32-H2-MINI-1", (9, 9, 9, 9), .8, 12.0, 15.4, 13.2, 16.6, .8, .4, ep=3.8, body_h_z=2.4),
}
