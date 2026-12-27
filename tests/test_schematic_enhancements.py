import os
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication

from lucid_eda.schematic.annotate import annotate_pages
from lucid_eda.schematic.library import SYMBOLS
from lucid_eda.schematic.model import Endpoint, Schematic, Wire
from lucid_eda.schematic.quick_add import QuickAddDialog
from lucid_eda.schematic.wire_assist import (
    auto_connect_touching_pins, elbow_corners, insert_component_on_wire, split_wire_to_labels, wire_crossings,
)
from lucid_eda.window import MainWindow


class PackagingAndDocsTests(unittest.TestCase):
    def test_main_has_no_ctypes_and_installer_iss_has_lcde_association(self):
        main_text = Path("main.py").read_text(encoding="utf-8")
        self.assertNotIn("ctypes", main_text)
        iss_text = Path("installer.iss").read_text(encoding="utf-8")
        self.assertIn(".lcde", iss_text)
        self.assertIn("LucidEDA.Project", iss_text)
        self.assertIn(r"lucid_eda\assets\project.ico", iss_text)
        self.assertIn("ArchitecturesInstallIn64BitMode=x64compatible", iss_text)
        self.assertIn("Lucid EDA.exe", iss_text)

    def test_docs_tutorials_exist(self):
        for name in (
            "README.md",
            "01-baslangic.md",
            "02-devre-tasarimi.md",
            "03-simulasyon.md",
            "04-pcb-ve-3b.md",
            "05-paketleme-ve-kurulum.md",
        ):
            self.assertTrue((Path("docs") / name).is_file(), name)


class SchematicEnhancementsTests(unittest.TestCase):
    def test_elbow_corners_toggles_vertical_first(self):
        self.assertEqual(elbow_corners((0, 0), (64, 32), (), False), ())
        self.assertEqual(elbow_corners((0, 0), (64, 32), (), True), ((0, 32),))

    def test_insert_component_on_wire_splits_wire(self):
        sheet = Schematic()
        j1, j2 = "#J1", "#J2"
        sheet.junctions[j1] = (-160, 0)
        sheet.junctions[j2] = (160, 0)
        sheet.connect(Wire(Endpoint(j1, ""), Endpoint(j2, "")))
        res = sheet.place("resistor", (0, 0))
        self.assertTrue(insert_component_on_wire(sheet, res))
        self.assertEqual(len(sheet.wires), 2)
        self.assertIn(Endpoint(res.ref, "1"), sheet.net_at(Endpoint(j1, "")))
        self.assertIn(Endpoint(res.ref, "2"), sheet.net_at(Endpoint(j2, "")))

    def test_auto_connect_touching_pins_connects_adjacent_parts(self):
        sheet = Schematic()
        r1 = sheet.place("resistor", (0, 0))
        r2 = sheet.place("resistor", (96, 0))  # R1.2=(48,0), R2.1=(48,0)
        self.assertEqual(auto_connect_touching_pins(sheet, r2.ref), 1)
        self.assertIn(Endpoint(r2.ref, "1"), sheet.net_at(Endpoint(r1.ref, "2")))

    def test_wire_crossings_and_split_to_labels(self):
        sheet = Schematic()
        sheet.junctions.update({"#J1": (-64, 0), "#J2": (64, 0), "#J3": (0, -64), "#J4": (0, 64)})
        w1 = Wire(Endpoint("#J1", ""), Endpoint("#J2", ""))
        w2 = Wire(Endpoint("#J3", ""), Endpoint("#J4", ""))
        sheet.connect(w1)
        sheet.connect(w2)
        self.assertEqual(wire_crossings(sheet, w1), [(0, 0)])
        l1, l2 = split_wire_to_labels(sheet, w1, "SIG_A")
        self.assertEqual((l1.value, l2.value), ("SIG_A", "SIG_A"))
        self.assertIn(Endpoint("#J2", ""), sheet.net_at(Endpoint("#J1", "")))

    def test_annotate_pages_renumbers_preserving_uids(self):
        sheet = Schematic()
        r_right = sheet.place("resistor", (160, 0))
        r_left = sheet.place("resistor", (0, 0))
        uid_left = r_left.uid
        sheet.rename_component(r_left.ref, "R9")
        sheet.rename_component(r_right.ref, "R5")
        changes = annotate_pages({"Ana": sheet}, order="lr_tb")
        self.assertEqual(changes["Ana"], 2)
        self.assertEqual(sheet.components["R1"].uid, uid_left)
        self.assertIn("R2", sheet.components)

    def test_new_catalog_symbols_place_cleanly(self):
        sheet = Schematic()
        for kind in ("usb_c", "usb_micro", "switch_spdt", "ams1117_50", "tc4427", "ir2110",
                     "ina219", "acs712", "ds18b20", "bme280", "ws2812b"):
            self.assertIn(kind, SYMBOLS)
            part = sheet.place(kind, (0, 0))
            self.assertTrue(sheet.symbol(part.kind).pins)


class SchematicUiEnhancementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def test_quick_add_and_properties_panel(self):
        window = MainWindow()
        try:
            dialog = QuickAddDialog(window, window.palette_symbols())
            dialog.search.setText("USB-C")
            self.app.processEvents()
            dialog.accept()
            self.assertEqual(dialog.selected_kind, "usb_c")

            window.scene.place_symbol_at("resistor", (0, 0))
            self.app.processEvents()
            panel = window.properties_panel_widget
            panel.ref_field.setText("R42")
            panel.value.setText("4.7 kΩ")
            panel.tolerance_field.setText("1%")
            panel.part_number_field.setText("RC0603FR-074K7L")
            panel.apply_fields()
            self.assertIn("R42", window.scene.schematic.components)
            self.assertEqual(window.scene.schematic.components["R42"].tolerance, "1%")
            self.assertIn("Son kullanılanlar", [
                window.palette.topLevelItem(i).text(0) for i in range(window.palette.topLevelItemCount())
            ])

            window.set_grid_style("lines")
            window.toggle_wire_labels(True)
            window.toggle_title_block(True)
            self.assertEqual(window.scene.grid_style, "lines")
            self.assertTrue(window.scene.show_wire_labels)
            self.assertTrue(window.scene.show_title_block)
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
