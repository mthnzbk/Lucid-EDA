import unittest
from pathlib import Path

from devre_atolyesi.pcb.connectivity import board_from_schematic
from devre_atolyesi.pcb.fabrication import fabrication_files
from devre_atolyesi.pcb.footprints import FOOTPRINTS, default_footprint
from devre_atolyesi.pcb.model import check_board, validate_footprint
from devre_atolyesi.project import Project
from devre_atolyesi.schematic.library import SYMBOLS
from devre_atolyesi.schematic.model import Schematic
from devre_atolyesi.schematic.network import build_network

EXPECTED_GROUPS = {
    "Mikrodenetleyiciler · AVR (UPDI / Modern)": (
        "attiny202", "attiny402", "attiny412", "attiny1614", "attiny1616", "attiny3216", "attiny3217",
        "attiny1624", "attiny3224", "attiny1626", "attiny3226", "attiny1627", "attiny3227", "atmega4809",
        "avr128da28", "avr128da48", "avr128db28", "avr128db48", "avr64dd14", "avr64dd20", "avr64dd28",
        "avr16du14", "avr64du28", "avr64ea28", "avr32eb28",
    ),
    "Mikrodenetleyiciler · PIC": (
        "pic16f18015", "pic16f18446", "pic16f13145", "pic18f16q41", "pic18f27q43", "pic18f26q24", "pic18_q71",
    ),
    "Mikrodenetleyiciler · ARM (SAM / PIC32CM)": (
        "atsamd51", "pic32cm_mc", "pic32cm_jh00", "pic32cm_pl10",
    ),
    "Mikrodenetleyiciler · Raspberry Pi (RP2xxx)": (
        "rp2040", "rp2350", "rp2354",
    ),
    "Mikrodenetleyiciler · ESP32 (Çipler)": (
        "esp32_d0wd_v3", "esp32_s2", "esp32_s3", "esp32_s31", "esp32_c2", "esp8684", "esp32_c3", "esp8685",
        "esp32_c5", "esp32_c6", "esp32_c61", "esp32_h2", "esp32_h4", "esp32_h21", "esp32_p4", "esp32_e22",
        "esp32_pico_d4", "esp32_pico_v3_02",
    ),
    "Kablosuz modüller · ESP32": (
        "esp32_wroom_32e", "esp32_wroom_32ue", "esp32_s3_wroom_1", "esp32_s3_wroom_1u", "esp32_s3_mini_1",
        "esp8684_mini_1", "esp32_c3_wroom_02", "esp32_c3_mini_1", "esp32_c5_wroom_1", "esp32_c6_wroom_1",
        "esp32_c6_mini_1", "esp32_h2_mini_1",
    ),
}


class McuAndEsp32LibraryTests(unittest.TestCase):
    def test_all_69_parts_registered_in_expected_categories_with_valid_footprints(self):
        all_kinds = [kind for kinds in EXPECTED_GROUPS.values() for kind in kinds]
        self.assertEqual(len(all_kinds), 69)

        for group, kinds in EXPECTED_GROUPS.items():
            for kind in kinds:
                with self.subTest(kind=kind):
                    self.assertIn(kind, SYMBOLS)
                    symbol = SYMBOLS[kind]
                    self.assertEqual(symbol.group, group)
                    resolved = default_footprint(kind, symbol)
                    self.assertIsNotNone(resolved)
                    fp_key, mapping = resolved
                    self.assertIn(fp_key, FOOTPRINTS)
                    fp = FOOTPRINTS[fp_key]
                    validate_footprint(fp)
                    self.assertEqual(len(mapping), len(symbol.pins))
                    self.assertEqual(len(mapping), len(fp.pads))

    def test_all_69_parts_convert_to_2_layer_pcb_without_shorts(self):
        for kinds in EXPECTED_GROUPS.values():
            for kind in kinds:
                with self.subTest(kind=kind):
                    sheet = Schematic()
                    sheet.place(kind, (0, 0))
                    network = build_network(Project(sheet).pages(), {})
                    board, missing = board_from_schematic(network)
                    self.assertFalse(missing)
                    self.assertEqual(board.layer_count, 2)
                    issues = [v for v in check_board(board) if v.rule in {"invalid", "short"}]
                    self.assertEqual(issues, [])

    def test_representative_mcus_generate_gerber_and_paste_files(self):
        for kind in ("esp32_wroom_32e", "rp2354", "atmega4809", "atsamd51", "avr64du28"):
            with self.subTest(kind=kind):
                sheet = Schematic()
                sheet.place(kind, (0, 0))
                network = build_network(Project(sheet).pages(), {})
                board, missing = board_from_schematic(network)
                self.assertFalse(missing)
                files = fabrication_files(board, network=network)
                self.assertIn("ust-bakir.gtl", files)
                self.assertIn("ust-pasta.gtp", files)
                self.assertTrue((Path("docs") / "06-mikrodenetleyici-ve-kilif-kutuphanesi.md").is_file())


if __name__ == "__main__":
    unittest.main()
