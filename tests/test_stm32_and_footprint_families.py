import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication, QWidget

from devre_atolyesi.pcb.assignment_dialog import FootprintDialog
from devre_atolyesi.pcb.connectivity import PhysicalPart, board_from_schematic
from devre_atolyesi.pcb.footprint_families import recommended_footprints
from devre_atolyesi.pcb.footprints import FOOTPRINTS, default_footprint
from devre_atolyesi.pcb.model import validate_footprint
from devre_atolyesi.pcb.pcb_tools import PcbPartToolsPanel, swap_part_footprint
from devre_atolyesi.preview3d.geometry import Projection, part_faces
from devre_atolyesi.schematic.catalog_stm32 import STM32_CHIPS
from devre_atolyesi.schematic.catalog_stm32_boards import STM32_BOARD_SPECS
from devre_atolyesi.project import Project
from devre_atolyesi.schematic.library import SYMBOLS
from devre_atolyesi.schematic.model import Endpoint, Schematic
from devre_atolyesi.schematic.network import build_network


class TestStm32AndFootprintFamilies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_all_40_stm32_chips_and_21_boards_registered_and_valid(self):
        self.assertEqual(len(STM32_CHIPS), 40)
        self.assertEqual(len(STM32_BOARD_SPECS), 21)

        all_kinds = [row[0] for row in STM32_CHIPS] + [row[0] for row in STM32_BOARD_SPECS]
        view3d = Projection((30.0, 20.0), (1.0, 0.0), (0.5, 0.866), 5.0, QPointF(200.0, 150.0))
        for kind in all_kinds:
            with self.subTest(kind=kind):
                self.assertIn(kind, SYMBOLS)
                sym = SYMBOLS[kind]
                choice = default_footprint(kind, sym)
                self.assertIsNotNone(choice, f"{kind} has no default footprint")
                fp_name, mapping = choice
                fp = FOOTPRINTS[fp_name]
                validate_footprint(fp)
                self.assertEqual(len(sym.pins), len(fp.pads), f"{kind}: pin/pad count mismatch")
                self.assertEqual(set(mapping.keys()), {p.key for p in sym.pins})

                doc = Schematic()
                doc.place(kind, (0, 0))
                board, missing = board_from_schematic(build_network(Project(doc).pages(), {}))
                self.assertEqual(missing, ())
                self.assertEqual(len(board.parts), 1)
                self.assertEqual(board.parts[0].kind, kind)
                faces = list(part_faces(view3d, board.parts[0]))
                self.assertGreater(len(faces), 0, f"{kind} produced no 3D faces")

    def test_component_footprint_families_and_legacy_fallback(self):
        rec_r, _ = recommended_footprints("resistor", 2, FOOTPRINTS)
        self.assertIn("r_axial_762", rec_r)
        self.assertIn("smd_r_0805", rec_r)
        self.assertNotIn("capacitor_5mm", rec_r)
        self.assertNotIn("diode_do35_762", rec_r)

        rec_c, _ = recommended_footprints("capacitor", 2, FOOTPRINTS)
        self.assertIn("capacitor_5mm", rec_c)
        self.assertIn("smd_c_0805", rec_c)
        self.assertNotIn("r_axial_762", rec_c)

        rec_e, _ = recommended_footprints("electrolytic", 2, FOOTPRINTS)
        self.assertIn("capacitor_radial_25", rec_e)
        self.assertIn("smd_cap_6x5", rec_e)

        rec_q, _ = recommended_footprints("nmos", 3, FOOTPRINTS)
        self.assertIn("to220_3", rec_q)
        self.assertIn("dpak_to252", rec_q)
        self.assertIn("sot23", rec_q)

        rec_stm, _ = recommended_footprints("stm32f401ccu6", 49, FOOTPRINTS, default_key="qfn48_7x7")
        self.assertEqual(rec_stm[0], "qfn48_7x7")

        # Legacy board fallback (kind == "") using ref prefix
        rec_legacy_r, _ = recommended_footprints("", 2, FOOTPRINTS, ref="R12", current_name="Direnç aksiyel · 7,62 mm")
        self.assertIn("smd_r_0805", rec_legacy_r)
        self.assertNotIn("led_5mm", rec_legacy_r)

    def test_footprint_dialog_and_pcb_tools_prioritize_component_family(self):
        doc = Schematic()
        r1 = doc.place("resistor", (0, 0))
        r2 = doc.place("resistor", (160, 0))
        doc.connect_route(Endpoint(r1.ref, "2"), Endpoint(r2.ref, "1"), ())
        board, _ = board_from_schematic(build_network(Project(doc).pages(), {}))

        # 1) Schematic FootprintDialog
        phys = PhysicalPart("p1", "p1", "R1", "10k", {"1": "1", "2": "2"}, (("", "R1"),), ("r_axial_762", {"1": "1", "2": "2"}), kind="resistor")
        dlg = FootprintDialog(None, phys, None)
        items = [dlg.footprint.itemData(i) for i in range(dlg.footprint.count())]
        self.assertIn("r_axial_762", items)
        self.assertIn("smd_r_0805", items)
        self.assertNotIn("diode_do35_762", items)
        self.assertTrue(dlg.footprint.itemText(1).startswith("★ "))

        dlg.family_only.setChecked(False)
        all_items = [dlg.footprint.itemData(i) for i in range(dlg.footprint.count())]
        self.assertIn("diode_do35_762", all_items)
        dlg.close()

        # 2) PCB Right-Panel PcbPartToolsPanel + swap_part_footprint
        class _DummyEditor(QWidget):
            custom_footprints = {}
            def toggle_quick_gnd_pour(self): pass
            def add_silk_text(self): pass
            def import_silk_image(self): pass
        editor_w = _DummyEditor()
        panel = PcbPartToolsPanel(editor_w)
        panel.refresh(board.parts[0], (board.parts[0].id,))
        pcb_items = [panel.footprint_combo.itemData(i) for i in range(panel.footprint_combo.count())]
        self.assertIn("smd_r_0805", pcb_items)
        self.assertNotIn("led_5mm", pcb_items)

        updated = swap_part_footprint(board, board.parts[0].id, "smd_r_0805", {})
        self.assertIsNotNone(updated)
        swapped = next(p for p in updated.parts if p.id == board.parts[0].id)
        self.assertEqual(swapped.footprint.name, "SMD Direnç 0805")
        panel.close()


if __name__ == "__main__":
    unittest.main()
