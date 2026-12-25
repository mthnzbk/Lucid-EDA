import unittest

from PySide6.QtCore import QPointF

from devre_atolyesi.pcb.footprints import FOOTPRINTS, default_footprint
from devre_atolyesi.pcb.model import PlacedPart, validate_footprint
from devre_atolyesi.preview3d.geometry import Projection, part_faces
from devre_atolyesi.schematic.library import SYMBOLS
from devre_atolyesi.schematic.model import SCHEMATIC_MARKERS, VIRTUAL_INSTRUMENTS


class CompleteFootprintsAnd3DTests(unittest.TestCase):
    def test_all_footprints_validate_and_cover_all_physical_symbols(self):
        self.assertGreaterEqual(len(FOOTPRINTS), 160)
        for name, fp in FOOTPRINTS.items():
            validate_footprint(fp)

        missing = []
        for kind, symbol in SYMBOLS.items():
            if kind in SCHEMATIC_MARKERS or kind in VIRTUAL_INSTRUMENTS or kind.startswith(("gate_", "logic_")):
                continue
            mapped = default_footprint(kind, symbol)
            if mapped is None:
                missing.append(kind)
        self.assertEqual(missing, [])

    def test_realistic_3d_procedural_models_generate_detailed_geometry(self):
        proj = Projection((30.0, 20.0), (1.0, 0.0), (0.5, 0.866), 5.0, QPointF(200.0, 150.0))
        sample_keys = (
            "r_axial_762", "r_vertical_254", "smd_r_0805", "smd_r_2512",
            "diode_do41_1016", "smc_do214ab", "capacitor_radial_25", "cap_ceramic_254",
            "inductor_axial_762", "smd_l_cd54", "to220_3", "to92_3", "dpak_to252",
            "tact_6x6_2pin", "switch_spdt_254", "relay_srd_5pin",
            "pot_rv09_3pin", "trimpot_3296", "crystal_hc49s", "buzzer_12mm",
            "battery_cr2032", "fuse_5x20", "terminal_3",
            "sevenseg_1", "oled_ssd1306_4", "lcd_16x2_16",
            "esp32_devkitc_38", "rpi_pico_40",
        )
        for i, key in enumerate(sample_keys):
            part = PlacedPart(f"p{i}", f"U{i}", key, FOOTPRINTS[key], 20.0, 20.0)
            faces = list(part_faces(proj, part))
            self.assertGreaterEqual(len(faces), 6, f"Expected detailed 3D faces for {key}, got {len(faces)}")


if __name__ == "__main__":
    unittest.main()
