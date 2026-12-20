from .model import Footprint, PadSpec


def _smd(number: str, x: float, y: float, w: float, h: float) -> PadSpec:
    return PadSpec(str(number), round(x, 3), round(y, 3), round(min(w, h), 3), 0., ("F.Cu",), "rect", round(w, 3), round(h, 3))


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
