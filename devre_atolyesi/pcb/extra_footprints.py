from .model import Footprint, PadSpec


def _smd(number: str, x: float, y: float, w: float, h: float) -> PadSpec:
    return PadSpec(str(number), round(x, 3), round(y, 3), round(min(w, h), 3), 0., ("F.Cu",), "rect", round(w, 3), round(h, 3))


def _tht(number: str, x: float, y: float, dia: float = 1.7, drill: float = .9) -> PadSpec:
    return PadSpec(str(number), round(x, 3), round(y, 3), round(dia, 3), round(drill, 3), ("F.Cu", "B.Cu"), "circle")


def _two_tht(name: str, pitch: float, bw: float, bh: float, bz: float, dia: float = 1.7, drill: float = .85) -> Footprint:
    return Footprint(name, (_tht("1", -pitch / 2, 0., dia, drill), _tht("2", pitch / 2, 0., dia, drill)), bw, bh, bz)


def _dual_tht(name: str, left_n: int, right_n: int, row_gap: float, pitch: float, bw: float, bh: float, bz: float) -> Footprint:
    pads = []
    for i in range(left_n):
        pads.append(_tht(str(i + 1), -row_gap / 2, (i - (left_n - 1) / 2) * pitch, 1.65, .9))
    for i in range(right_n):
        pads.append(_tht(str(left_n + i + 1), row_gap / 2, ((right_n - 1) / 2 - i) * pitch, 1.65, .9))
    return Footprint(name, tuple(pads), bw, bh, bz)


def _row_tht(name: str, count: int, pitch: float, bw: float, bh: float, bz: float) -> Footprint:
    pads = tuple(_tht(str(i + 1), (i - (count - 1) / 2) * pitch, 0., 1.65, .9) for i in range(count))
    return Footprint(name, pads, bw, bh, bz)


def _grid_tht(name: str, cols: int, rows: int, pitch: float, bw: float, bh: float, bz: float) -> Footprint:
    pads = []
    idx = 1
    for c in range(cols):
        for r in range(rows):
            pads.append(_tht(str(idx), (c - (cols - 1) / 2) * pitch, (r - (rows - 1) / 2) * pitch, 1.6, .85))
            idx += 1
    return Footprint(name, tuple(pads), bw, bh, bz)


def _board_tht(name: str, count: int, row_gap: float, bw: float, bh: float) -> Footprint:
    left_n = count // 2
    right_n = count - left_n
    if count <= 44:
        return _dual_tht(name, left_n, right_n, row_gap, 2.54, bw, bh, 9.0)
    # Large board (e.g. Mega 85 pins): dual outer rails + bottom dual-row header
    side_n = 34
    bot_n = count - side_n * 2
    pads = []
    for i in range(side_n):
        pads.append(_tht(str(i + 1), -row_gap / 2, (i - (side_n - 1) / 2) * 2.54, 1.65, .9))
    for i in range(side_n):
        pads.append(_tht(str(side_n + i + 1), row_gap / 2, ((side_n - 1) / 2 - i) * 2.54, 1.65, .9))
    for i in range(bot_n):
        c, r = i // 2, i % 2
        pads.append(_tht(str(side_n * 2 + i + 1), (c - (bot_n // 2 - 1) / 2) * 2.54, bh / 2 - 5.0 + r * 2.54, 1.6, .85))
    return Footprint(name, tuple(pads), bw, bh, 11.0)


def _soic(name: str, count: int, span: float, bw: float, bh: float, pw: float = 1.5, ph: float = .6, pitch: float = 1.27, bz: float = 1.75) -> Footprint:
    half = count // 2
    pads = [_smd(str(i + 1), -span / 2, (i - (half - 1) / 2) * pitch, pw, ph) for i in range(half)]
    pads += [_smd(str(half + i + 1), span / 2, ((half - 1) / 2 - i) * pitch, pw, ph) for i in range(half)]
    return Footprint(name, tuple(pads), bw, bh, bz)


def _dpak(name: str, pitch: float, bw: float, bh: float, bz: float, tab_w: float, tab_h: float, tab_y: float) -> Footprint:
    pads = (
        _smd("1", -pitch, bh / 2 + 1.4, 1.1, 2.2),
        _smd("2", 0., tab_y, tab_w, tab_h),
        _smd("3", pitch, bh / 2 + 1.4, 1.1, 2.2),
    )
    return Footprint(name, pads, bw, bh, bz)


EXTRA_FOOTPRINTS: dict[str, Footprint] = {
    # Resistors (THT & SMD)
    "r_axial_1016": _two_tht("Direnç · 1/2 W, 10,16 mm", 10.16, 9.0, 3.2, 3.2),
    "r_axial_1524": _two_tht("Direnç · 2 W, 15,24 mm", 15.24, 12.5, 4.5, 4.5, 2.0, 1.05),
    "r_vertical_254": _two_tht("Direnç · Dikey, 2,54 mm", 2.54, 3.0, 3.0, 7.2),
    "smd_r_2512": Footprint("SMD Direnç 2512", (_smd("1", -2.9, 0., 1.8, 3.2), _smd("2", 2.9, 0., 1.8, 3.2)), 6.3, 3.2, .65),
    # Capacitors (THT & SMD)
    "cap_ceramic_254": _two_tht("Seramik kondansatör · 2,54 mm", 2.54, 4.5, 2.6, 5.2, 1.5, .75),
    "cap_radial_35": _two_tht("Radyal kondansatör Ø8 mm · 3,5 mm", 3.5, 8.0, 8.0, 11.5, 1.8, .9),
    "cap_radial_50": _two_tht("Radyal kondansatör Ø10 mm · 5 mm", 5.0, 10.0, 10.0, 13.0, 1.9, .95),
    "smd_cap_8x10": Footprint("SMD Elektrolitik 8×10,2 mm", (_smd("1", -3.4, 0., 3.1, 2.0), _smd("2", 3.4, 0., 3.1, 2.0)), 8.3, 8.3, 10.2),
    # Inductors (THT & SMD)
    "inductor_axial_762": _two_tht("Bobin · eksenel, 7,62 mm", 7.62, 6.8, 2.8, 2.8),
    "inductor_radial_50": _two_tht("Bobin · radyal, 5 mm", 5.0, 8.0, 8.0, 9.5, 1.9, .95),
    "smd_l_0805": Footprint("SMD Bobin 0805", (_smd("1", -1.0, 0., 1.0, 1.3), _smd("2", 1.0, 0., 1.0, 1.3)), 2.0, 1.25, .95),
    "smd_l_1210": Footprint("SMD Bobin 1210", (_smd("1", -1.5, 0., 1.2, 2.2), _smd("2", 1.5, 0., 1.2, 2.2)), 3.2, 2.5, 1.6),
    "smd_l_cd54": Footprint("SMD Güç Bobini CD54", (_smd("1", -2.2, 0., 1.6, 4.8), _smd("2", 2.2, 0., 1.6, 4.8)), 5.8, 5.2, 4.5),
    "smd_l_1040": Footprint("SMD Güç Bobini 10×10 mm", (_smd("1", -4.2, 0., 2.4, 3.6), _smd("2", 4.2, 0., 2.4, 3.6)), 10.2, 10.2, 4.0),
    # Diodes (THT & SMD)
    "diode_do41_1016": _two_tht("Diyot · DO-41, 10,16 mm", 10.16, 5.2, 2.7, 2.7, 1.85, .95),
    "diode_do201_1524": _two_tht("Diyot · DO-201, 15,24 mm", 15.24, 9.2, 5.0, 5.0, 2.2, 1.25),
    "smc_do214ab": Footprint("SMC (DO-214AB) Diyot", (_smd("1", -3.4, 0., 2.4, 3.1), _smd("2", 3.4, 0., 2.4, 3.1)), 6.8, 5.9, 2.4),
    # Transistors / MOSFETs / ICs
    "to126_3": _row_tht("TO-126-3", 3, 2.28, 7.8, 3.2, 11.0),
    "to247_3": Footprint("TO-247-3", tuple(_tht(str(i + 1), (i - 1) * 5.44, 0., 2.4, 1.3) for i in range(3)), 15.8, 5.2, 20.0),
    "sot89_3": Footprint("SOT-89", (_smd("1", -1.5, 1.7, .9, 1.3), _smd("2", 0., -.4, 1.8, 4.2), _smd("3", 1.5, 1.7, .9, 1.3)), 4.5, 2.5, 1.5),
    "dpak_to252": _dpak("DPAK (TO-252)", 2.28, 6.6, 6.1, 2.3, 5.8, 5.8, -1.6),
    "d2pak_to263": _dpak("D2PAK (TO-263)", 2.54, 10.2, 9.2, 4.5, 10.4, 8.6, -2.5),
    "sot23_5": Footprint("SOT-23-5", (_smd("1", -1.3, -.95, 1.0, .6), _smd("2", -1.3, 0., 1.0, .6), _smd("3", -1.3, .95, 1.0, .6), _smd("4", 1.3, .95, 1.0, .6), _smd("5", 1.3, -.95, 1.0, .6)), 1.6, 2.9, 1.1),
    "soic16": _soic("SOIC-16", 16, 5.4, 3.9, 9.9),
    "tssop14": _soic("TSSOP-14", 14, 5.6, 4.4, 5.0, 1.3, .42, .65, 1.1),
    "tssop16": _soic("TSSOP-16", 16, 5.6, 4.4, 5.0, 1.3, .42, .65, 1.1),
    "tssop20": _soic("TSSOP-20", 20, 5.6, 4.4, 6.5, 1.3, .42, .65, 1.1),
    # Crystals & Oscillators
    "crystal_hc49s": _two_tht("Kristal · HC-49S", 4.88, 11.2, 4.6, 3.6, 1.6, .8),
    "smd_xtal_3225": Footprint("SMD Kristal 3225 (2 pad)", (_smd("1", -1.1, 0., 1.2, 2.0), _smd("2", 1.1, 0., 1.2, 2.0)), 3.2, 2.5, .8),
    "smd_xtal_5032": Footprint("SMD Kristal 5032 (2 pad)", (_smd("1", -1.8, 0., 1.6, 2.4), _smd("2", 1.8, 0., 1.6, 2.4)), 5.0, 3.2, 1.0),
    "oscillator_dip14_4pin": Footprint("Osilatör · DIP-14 (4 bacak)", (_tht("1", -3.81, -7.62), _tht("7", -3.81, 7.62), _tht("8", 3.81, 7.62), _tht("14", 3.81, -7.62)), 12.8, 20.2, 5.0),
    # Pots, Switches, Relay, Fuse, Buzzer, Battery
    "pot_rv09_3pin": _row_tht("Potansiyometre · RV09, 3 pin", 3, 2.54, 9.5, 10.5, 15.0),
    "trimpot_3296": _row_tht("Trimpot · 3296W, 3 pin", 3, 2.54, 9.5, 4.8, 10.0),
    "smd_trimpot_3x3": Footprint("SMD Trimpot 3×3 mm", (_smd("1", -1.1, 1.4, .9, 1.1), _smd("2", 1.1, 1.4, .9, 1.1), _smd("3", 0., -1.4, 1.0, 1.1)), 3.2, 3.4, 2.0),
    "tact_6x6_2pin": _two_tht("Tact Buton · 6×6 mm", 6.5, 6.2, 6.2, 5.0, 1.8, 1.0),
    "smd_tact_6x3": Footprint("SMD Tact Buton 6×3,5 mm", (_smd("1", -2.8, 0., 1.5, 2.2), _smd("2", 2.8, 0., 1.5, 2.2)), 6.0, 3.5, 3.2),
    "switch_spdt_254": _row_tht("Sürgülü anahtar · SPDT, 2,54 mm", 3, 2.54, 8.6, 4.3, 6.2),
    "relay_srd_5pin": Footprint("Röle · SRD 5 pin", (_tht("1", -6.0, -6.1, 1.9, 1.0), _tht("2", -6.0, 6.1, 1.9, 1.0), _tht("3", -8.0, 0., 1.9, 1.0), _tht("4", 6.0, -6.1, 1.9, 1.0), _tht("5", 6.0, 6.1, 1.9, 1.0)), 19.0, 15.5, 15.2),
    "fuse_5x20": _two_tht("Sigorta · 5×20 mm yuva", 22.5, 24.5, 7.2, 9.5, 2.2, 1.2),
    "smd_fuse_1206": Footprint("SMD Sigorta 1206", (_smd("1", -1.55, 0., 1.2, 1.7), _smd("2", 1.55, 0., 1.2, 1.7)), 3.2, 1.6, .8),
    "buzzer_12mm": _two_tht("Buzzer · Ø12 mm, 7,62 mm", 7.62, 12.0, 12.0, 9.5, 1.7, .85),
    "battery_cr2032": _two_tht("Pil yuvası · CR2032", 20.0, 23.0, 21.0, 6.5, 2.4, 1.3),
    # Displays
    "sevenseg_1": _dual_tht("7 Segment (1 hane, 9 pin)", 5, 4, 15.24, 2.54, 12.6, 19.0, 8.0),
    "sevenseg_2": _dual_tht("7 Segment (2 hane, 10 pin)", 5, 5, 15.24, 2.54, 25.0, 19.0, 8.0),
    "sevenseg_3": _dual_tht("7 Segment (3 hane, 11 pin)", 6, 5, 15.24, 2.54, 37.6, 19.0, 8.0),
    "sevenseg_4": _dual_tht("7 Segment (4 hane, 12 pin)", 6, 6, 15.24, 2.54, 50.3, 19.0, 8.0),
    "sevenseg_clock": _dual_tht("7 Segment Saat (14 pin)", 7, 7, 15.24, 2.54, 50.3, 19.0, 8.0),
    "matrix_8x8_16": _dual_tht("LED Matris 8×8 (16 pin)", 8, 8, 22.86, 2.54, 32.0, 32.0, 10.0),
    "matrix_5x7_12": _dual_tht("LED Matris 5×7 (12 pin)", 6, 6, 17.78, 2.54, 22.0, 30.0, 8.5),
    "oled_ssd1306_4": _row_tht("OLED SSD1306 (4 pin)", 4, 2.54, 27.0, 27.0, 4.5),
    "tm1637_4": _row_tht("TM1637 Modül (4 pin)", 4, 2.54, 42.0, 24.0, 10.0),
    "nokia_5110_8": _row_tht("Nokia 5110 LCD (8 pin)", 8, 2.54, 45.0, 45.0, 6.0),
    "lcd_16x2_16": _row_tht("LCD 16×2 (16 pin)", 16, 2.54, 80.0, 36.0, 11.5),
    "lcd_20x4_16": _row_tht("LCD 20×4 (16 pin)", 16, 2.54, 98.0, 60.0, 12.0),
    "lcd_i2c_4": _row_tht("LCD I²C Modül (4 pin)", 4, 2.54, 80.0, 36.0, 14.0),
    # RF / Power Modules
    "esp8266_esp01s_8": _grid_tht("ESP8266 ESP-01S (2×4)", 4, 2, 2.54, 14.3, 24.8, 11.0),
    "esp8266_esp12f_22": _dual_tht("ESP8266 ESP-12F (22 pin)", 11, 11, 14.0, 2.0, 16.0, 24.0, 3.0),
    "nrf24l01_8": _grid_tht("nRF24L01+ (2×4)", 2, 4, 2.54, 15.0, 29.0, 11.0),
    "jdy23_22": _dual_tht("JDY-23 BLE (22 pad)", 11, 11, 11.5, 1.5, 13.0, 19.6, 2.4),
    "lm2596_mod_4": Footprint("LM2596 Modül (4 pin)", (_tht("1", -19.0, -7.5, 2.0, 1.1), _tht("2", -19.0, 7.5, 2.0, 1.1), _tht("3", 19.0, -7.5, 2.0, 1.1), _tht("4", 19.0, 7.5, 2.0, 1.1)), 43.0, 21.0, 14.0),
    "bt_hc05_6": _row_tht("HC-05 / HM-10 (6 pin)", 6, 2.54, 16.0, 36.0, 4.5),
    "bt_hc06_4": _row_tht("HC-06 (4 pin)", 4, 2.54, 16.0, 36.0, 4.5),
    # Dev Boards
    "arduino_nano_30": _board_tht("Arduino Nano (30 pin)", 30, 15.24, 18.0, 45.0),
    "pro_micro_24": _board_tht("Pro Micro (24 pin)", 24, 15.24, 18.0, 33.0),
    "pro_mini_34": _board_tht("Arduino Pro Mini (34 pin)", 34, 15.24, 18.0, 48.0),
    "esp32_devkitc_38": _board_tht("ESP32 DevKitC (38 pin)", 38, 25.4, 27.9, 54.4),
    "esp32s3_devkitc_44": _board_tht("ESP32-S3 DevKitC (44 pin)", 44, 25.4, 27.9, 62.0),
    "esp32c3_devkitm_30": _board_tht("ESP32-C3 DevKitM (30 pin)", 30, 22.86, 25.4, 44.0),
    "rpi_pico_40": _board_tht("Raspberry Pi Pico (40 pin)", 40, 17.78, 21.0, 51.0),
    "arduino_uno_r4_32": _board_tht("Arduino Uno R4 Minima (32 pin)", 32, 48.26, 53.3, 68.6),
    "arduino_leonardo_34": _board_tht("Arduino Leonardo (34 pin)", 34, 48.26, 53.3, 68.6),
    "arduino_mega_85": _board_tht("Arduino Mega 2560 (85 pin)", 85, 48.26, 53.3, 101.6),
}

EXTRA_DEFAULTS: dict[str, str] = {
    "inductor": "inductor_axial_762", "npn": "to92_3", "pnp": "to92_3",
    "nmos": "to220_3", "pmos": "to220_3", "triac": "to220_3", "diac": "diode_do35_762",
    "battery": "hdr_1x2", "pulse_source": "hdr_1x2", "sine_source": "hdr_1x2", "func_gen": "hdr_1x2",
    "opamp": "sot23_5", "crystal": "crystal_hc49s", "oscillator_dip14": "oscillator_dip14_4pin",
    "fuse": "fuse_5x20", "potentiometer": "pot_rv09_3pin", "trimpot": "trimpot_3296",
    "relay_spdt": "relay_srd_5pin", "buzzer_active": "buzzer_12mm", "buzzer_passive": "buzzer_12mm",
    "motor_dc": "hdr_1x2", "motor_vibration": "hdr_1x2", "motor_servo": "hdr_1x3",
    "motor_stepper_4": "hdr_1x4", "motor_stepper_5": "hdr_1x5",
    "sevenseg_1_anode": "sevenseg_1", "sevenseg_1_cathode": "sevenseg_1",
    "sevenseg_2_anode": "sevenseg_2", "sevenseg_2_cathode": "sevenseg_2",
    "sevenseg_3_anode": "sevenseg_3", "sevenseg_3_cathode": "sevenseg_3",
    "sevenseg_4_anode": "sevenseg_4", "sevenseg_4_cathode": "sevenseg_4",
    "sevenseg_clock_anode": "sevenseg_clock", "sevenseg_clock_cathode": "sevenseg_clock",
    "matrix_8x8": "matrix_8x8_16", "matrix_5x7": "matrix_5x7_12",
    "oled_ssd1306": "oled_ssd1306_4", "tm1637": "tm1637_4", "nokia_5110": "nokia_5110_8",
    "lcd_16x2": "lcd_16x2_16", "lcd_20x4": "lcd_20x4_16",
    "lcd_16x2_i2c": "lcd_i2c_4", "lcd_20x4_i2c": "lcd_i2c_4",
    "hm10": "bt_hc05_6", "hc05": "bt_hc05_6", "hc06": "bt_hc06_4",
    "jdy23": "jdy23_22", "esp8266_esp01s": "esp8266_esp01s_8", "esp8266_esp12f": "esp8266_esp12f_22",
    "nrf24l01": "nrf24l01_8", "lm2596_module": "lm2596_mod_4",
    "nano": "arduino_nano_30", "pro_micro": "pro_micro_24", "pro_mini": "pro_mini_34",
    "esp32_devkitc_v4": "esp32_devkitc_38", "esp32s3_devkitc": "esp32s3_devkitc_44",
    "esp32c3_devkitm": "esp32c3_devkitm_30", "raspberry_pico": "rpi_pico_40",
    "raspberry_pico_2": "rpi_pico_40", "uno_r4_minima": "arduino_uno_r4_32",
    "leonardo": "arduino_leonardo_34", "mega_2560": "arduino_mega_85",
}
