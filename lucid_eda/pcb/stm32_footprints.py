from .model import Footprint, PadSpec
from .smd_footprints import quad_flat


def _tht(number: str, x: float, y: float, dia: float = 1.65, drill: float = .9) -> PadSpec:
    return PadSpec(str(number), round(x, 3), round(y, 3), round(dia, 3), round(drill, 3), ("F.Cu", "B.Cu"), "circle")


def _bga(name: str, cols: int, rows: int, pitch: float, bw: float, bh: float, bz: float = 1.2) -> Footprint:
    pads = []
    idx = 1
    for r in range(rows):
        y = (r - (rows - 1) / 2) * pitch
        for c in range(cols):
            x = (c - (cols - 1) / 2) * pitch
            pads.append(PadSpec(str(idx), round(x, 3), round(y, 3), .42, 0., ("F.Cu",), "circle", .42, .42))
            idx += 1
    return Footprint(name, tuple(pads), bw, bh, bz)


def _dual_board(name: str, left_n: int, right_n: int, row_gap: float, bw: float, bh: float, bz: float = 9.5) -> Footprint:
    pads = [_tht(str(i + 1), -row_gap / 2, (i - (left_n - 1) / 2) * 2.54) for i in range(left_n)]
    pads += [_tht(str(left_n + i + 1), row_gap / 2, ((right_n - 1) / 2 - i) * 2.54) for i in range(right_n)]
    return Footprint(name, tuple(pads), bw, bh, bz)


def _nucleo_144() -> Footprint:
    pads = []
    idx = 1
    for col_x in (-25.4, -22.86):
        for r in range(18):
            pads.append(_tht(str(idx), col_x, (r - 8.5) * 2.54))
            idx += 1
    for col_x in (22.86, 25.4):
        for r in range(18):
            pads.append(_tht(str(idx), col_x, (8.5 - r) * 2.54))
            idx += 1
    return Footprint("STM32 Nucleo-144 (72 pin)", tuple(pads), 70.0, 133.0, 12.0)


def _btt_octopus() -> Footprint:
    pads = []
    idx = 1
    for i in range(12):
        pads.append(_tht(str(idx), -70.0, (i - 5.5) * 2.54))
        idx += 1
    for i in range(12):
        pads.append(_tht(str(idx), (i - 5.5) * 2.54, 42.0))
        idx += 1
    for i in range(12):
        pads.append(_tht(str(idx), 70.0, (5.5 - i) * 2.54))
        idx += 1
    for i in range(12):
        pads.append(_tht(str(idx), (5.5 - i) * 2.54, -42.0))
        idx += 1
    return Footprint("BTT Octopus (48 pin)", tuple(pads), 160.0, 100.0, 15.0)


STM32_FOOTPRINTS: dict[str, Footprint] = {
    "lqfp100": quad_flat("LQFP-100", (25, 25, 25, 25), .5, 15.6, 15.6, 14.0, 14.0, 1.2, .28, body_h_z=1.4),
    "lqfp144": quad_flat("LQFP-144", (36, 36, 36, 36), .5, 21.6, 21.6, 20.0, 20.0, 1.2, .28, body_h_z=1.4),
    "bga144": _bga("TFBGA-144 (12×12)", 12, 12, .8, 10.0, 10.0, 1.2),
    "weact_40": _dual_board("WeAct Black Pill / STM32 (40 pin)", 20, 20, 15.24, 20.8, 53.0, 9.0),
    "weact_44": _dual_board("WeAct MiniSTM32H7 (44 pin)", 22, 22, 17.78, 23.5, 65.0, 9.5),
    "nucleo_64": _dual_board("STM32 Nucleo-64 (38 pin)", 19, 19, 48.26, 70.0, 82.5, 11.0),
    "nucleo_144": _nucleo_144(),
    "stm32_disc_50": _dual_board("STM32 Discovery (50 pin)", 25, 25, 55.88, 66.0, 97.0, 12.0),
    "stm32_disco_32": _dual_board("STM32 Discovery Arduino V3 (32 pin)", 16, 16, 48.26, 80.0, 130.0, 14.0),
    "portenta_h7_28": _dual_board("Arduino Portenta H7 (28 pin)", 14, 14, 20.32, 25.4, 66.0, 9.5),
    "btt_octopus_48": _btt_octopus(),
    "btt_skr_36": _dual_board("BTT SKR (36 pin)", 18, 18, 76.2, 110.0, 85.0, 14.0),
}
