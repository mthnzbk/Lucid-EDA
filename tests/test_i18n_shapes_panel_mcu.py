import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from PySide6.QtWidgets import QApplication

from lucid_eda.i18n import (
    DEFAULT_LANGUAGE, DEFAULT_UNIT, format_length, format_schematic_coords, install_language,
    mm_to_unit, retranslate_widget_tree, set_display_unit, tr, unit_to_mm,
)
from lucid_eda.pcb.board_shapes import BoardShapeDialog, apply_board_shape, detect_board_shape, make_board_outline
from lucid_eda.pcb.cam_reader import read_layers
from lucid_eda.pcb.drc import check_board
from lucid_eda.pcb.fabrication import fabrication_files
from lucid_eda.pcb.model import Board, Footprint, PadSpec, PlacedPart, board_bytes, load_board, validate_footprint
from lucid_eda.pcb.pad_dialog import update_part_pad
from lucid_eda.pcb.panelize import panelize_board, panelize_multi_design, write_manufacturer_pack, write_multi_design_pack
from lucid_eda.preview3d.geometry import pad_geometry
from lucid_eda.project import Project
from lucid_eda.schematic import document
from lucid_eda.schematic.context_menu import is_programmable_chip
from lucid_eda.schematic.library import SYMBOLS
from lucid_eda.schematic.mcu_sim_registry import default_pin_drives, get_mcu_sim_profile
from lucid_eda.schematic.model import SCHEMATIC_MARKERS, VIRTUAL_INSTRUMENTS, Component, Endpoint, PartOptions, Schematic, Wire
from lucid_eda.schematic.network import build_network
from lucid_eda.schematic.simulation import simulate

APP = QApplication.instance() or QApplication([])


class _DummyComp:
    def __init__(self, ref, kind, value=""):
        self.ref = ref
        self.kind = kind
        self.value = value
        self.options = PartOptions()


class TestI18nShapesPanelMcu(unittest.TestCase):
    def test_i18n_defaults_and_roundtrip(self):
        self.assertEqual(DEFAULT_LANGUAGE, "en")
        self.assertEqual(DEFAULT_UNIT, "mm")
        self.assertEqual(tr("Dosya", "en"), "File")
        self.assertEqual(tr("File", "tr"), "Dosya")
        self.assertEqual(tr("Kart Şekli", "tr"), "Kart Şekli")
        self.assertEqual(tr("Board Shape", "tr"), "Kart Şekli")

        from lucid_eda.window import MainWindow
        install_language(APP, "en")
        win = MainWindow()
        retranslate_widget_tree(win, "en")
        self.assertEqual(win.tabs.tabText(0), "Schematic Design")
        retranslate_widget_tree(win, "tr")
        self.assertEqual(win.tabs.tabText(0), "Devre Tasarımı")
        retranslate_widget_tree(win, "en")
        self.assertEqual(win.tabs.tabText(0), "Schematic Design")
        win.close()

    def test_unit_conversion(self):
        self.assertAlmostEqual(mm_to_unit(25.4, "in"), 1.0, places=5)
        self.assertAlmostEqual(unit_to_mm(1.0, "in"), 25.4, places=5)
        self.assertEqual(format_length(10.0, "mm"), "10.00 mm")
        self.assertEqual(format_length(25.4, "in"), "1.0000 in")
        self.assertIn("2.54 mm", format_schematic_coords(16.0, 16.0, "mm"))
        self.assertIn("0.100 in", format_schematic_coords(16.0, 16.0, "in"))
        set_display_unit("mm")

    def test_board_shapes(self):
        expected = {
            "rectangle": 4, "circle": 48, "hexagon": 6, "octagon": 8,
            "triangle": 3, "l_shape": 6, "t_shape": 8, "u_shape": 8, "polygon": 7,
        }
        for shape, count in expected.items():
            pts = make_board_outline(shape, 40.0, 30.0, sides=7)
            self.assertEqual(len(pts), count)
        fp = Footprint("R_0603", (PadSpec("1", 0.0, 0.0, 1.0, 0.0, layers=("F.Cu",)),), 2.0, 1.0)
        hex_board = Board(width=40.0, height=30.0, parts=(PlacedPart("R1", "R1", "1k", fp, 20.0, 15.0),))
        hex_board = apply_board_shape(hex_board, "hexagon")
        self.assertEqual(len(hex_board.outline), 6)
        self.assertEqual(detect_board_shape(hex_board), "hexagon")
        circle_board = apply_board_shape(hex_board, "circle")
        self.assertEqual(detect_board_shape(circle_board), "circle")
        # True circle: 100x65 board becomes 65x65 with equal X & Y span (never oval)
        rect100 = Board(width=100.0, height=65.0)
        true_circle = apply_board_shape(rect100, "circle")
        self.assertEqual(true_circle.width, 65.0)
        self.assertEqual(true_circle.height, 65.0)
        xs = [p[0] for p in true_circle.outline]
        ys = [p[1] for p in true_circle.outline]
        self.assertAlmostEqual(max(xs) - min(xs), max(ys) - min(ys), places=2)
        dlg = BoardShapeDialog(None, circle_board)
        self.assertEqual(dlg.shape.currentData(), "circle")
        l_board = apply_board_shape(hex_board, "l_shape")
        self.assertEqual(detect_board_shape(l_board), "l_shape")
        files = fabrication_files(hex_board)
        self.assertIn("kart-siniri.gko", files)

    def test_direct_one_click_pad_selection_and_inline_shape_and_circle_resize(self):
        from lucid_eda.pcb.editor import PcbEditor
        fp = Footprint(
            "DIP2",
            (PadSpec("1", -1.27, 0.0, 1.5, 0.7, shape="circle", width=1.5, height=1.5),
             PadSpec("2", 1.27, 0.0, 1.5, 0.7, shape="circle", width=1.5, height=1.5)),
            5.0, 3.0,
        )
        part = PlacedPart("U1", "U1", "IC", fp, 15.0, 15.0)
        ed = PcbEditor()
        ed.set_board(Board(width=100.0, height=65.0, parts=(part,)))
        ed.board_shape.setCurrentIndex(ed.board_shape.findData("circle"))
        self.assertEqual(ed.board.width, 65.0)
        self.assertEqual(ed.board.height, 65.0)
        self.assertTrue(ed.width.isEnabled())
        self.assertTrue(ed.apply_outline.isEnabled())
        ed.set_mode("outline")
        self.assertEqual(ed.mode, "outline")
        ed.set_mode("select")

        # Direct 1-click on pad 1 without clicking component first
        ed.view.select_at((15.0 - 1.27, 15.0))
        self.assertEqual(ed.view.selection, ("pad", ("U1", "1")))
        ed.part_tools.apply_single_pad_shape("square")
        self.assertEqual(ed.board.parts[0].footprint.pads[0].shape, "square")
        self.assertEqual(ed.board.parts[0].footprint.pads[1].shape, "circle")

    def test_single_pad_edit_leaves_siblings_unchanged(self):
        fp = Footprint(
            "DIP2",
            (PadSpec("1", -1.27, 0.0, 1.5, 0.7, shape="circle", width=1.5, height=1.5),
             PadSpec("2", 1.27, 0.0, 1.5, 0.7, shape="circle", width=1.5, height=1.5)),
            5.0, 3.0,
        )
        part = PlacedPart("U1", "U1", "IC", fp, 10.0, 10.0)
        board = Board(width=30.0, height=20.0, parts=(part,))
        new_pad1 = PadSpec("1", -1.27, 0.0, 1.5, 0.7, shape="square", width=1.5, height=1.5)
        updated = update_part_pad(board, "U1", "1", new_pad1, apply_all=False)
        self.assertEqual(updated.parts[0].footprint.pads[0].shape, "square")
        self.assertEqual(updated.parts[0].footprint.pads[1].shape, "circle")

    def test_pad_shapes_gerber_cam_drc_and_3d(self):
        parts = []
        for idx, shape in enumerate(("square", "circle", "hexagon")):
            fp = Footprint(
                name=f"TEST_{shape}",
                pads=(PadSpec("1", 0.0, 0.0, 1.5, 0.7, shape=shape, width=1.5, height=1.5),),
                width=4.0,
                height=4.0,
            )
            validate_footprint(fp)
            part = PlacedPart(f"U{idx + 1}", f"U{idx + 1}", shape, fp, 10.0 + idx * 8.0, 10.0)
            parts.append(part)
            copper, _ = pad_geometry(part, fp.pads[0])
            self.assertEqual(len(copper), 6 if shape == "hexagon" else len(copper))

        board = Board(width=40.0, height=20.0, parts=tuple(parts))
        self.assertEqual(check_board(board), [])
        files = fabrication_files(board)
        self.assertIn("%ADD", files["ust-bakir.gtl"])
        self.assertIn("X6*%", files["ust-bakir.gtl"])
        with tempfile.TemporaryDirectory() as tmp:
            zpath = Path(tmp) / "pads.zip"
            write_manufacturer_pack(zpath, board)
            layers = read_layers([zpath])
            self.assertGreaterEqual(len(layers), 4)

    def test_panelize_vcut_mousebites_and_multi_design(self):
        fp = Footprint("R_0603", (PadSpec("1", 0.0, 0.0, 1.0, 0.0, layers=("F.Cu",)),), 2.0, 1.0)
        b1 = Board(width=20.0, height=15.0, parts=(PlacedPart("R1", "R1", "1k", fp, 10.0, 7.5),))
        b2 = Board(width=30.0, height=20.0, parts=(PlacedPart("R2", "R2", "1k", fp, 15.0, 10.0),))
        p_vcut = panelize_board(b1, cols=2, rows=1, spacing=2.0, method="vcut", rail_width=4.0)
        self.assertAlmostEqual(p_vcut.width, 42.0)
        self.assertAlmostEqual(p_vcut.height, 23.0)
        self.assertTrue(any(s.text == "V-CUT" for s in p_vcut.silk))

        p_mb = panelize_board(b1, cols=2, rows=1, spacing=2.0, method="mousebites")
        self.assertEqual(len(p_mb.holes), 5)

        multi = panelize_multi_design([apply_board_shape(b1, "circle"), apply_board_shape(b2, "l_shape")], spacing=2.0, method="vcut")
        self.assertAlmostEqual(multi.width, 47.0)
        self.assertAlmostEqual(multi.height, 20.0)
        self.assertEqual(len(multi.sub_outlines), 2)
        self.assertEqual(len(multi.sub_outlines[0]), 48)
        self.assertEqual(len(multi.sub_outlines[1]), 6)
        self.assertEqual(len(multi.cut_lines), 1)
        reloaded = load_board(board_bytes(multi))
        self.assertEqual(len(reloaded.sub_outlines), 2)
        self.assertEqual(len(reloaded.cut_lines), 1)
        with tempfile.TemporaryDirectory() as tmp:
            zpath = Path(tmp) / "multi.zip"
            info = write_multi_design_pack(zpath, [b1, b2], method="vcut", rail_width=3.0)
            self.assertEqual(info["designs"], 2)
            with ZipFile(zpath) as zf:
                self.assertIn("vscore-kesim.gko", zf.namelist())

    def test_firmware_options_persistence_and_mcu_sim(self):
        import json
        sample_hex = ":020000040800F2\n:0400000000000000FC\n:00000001FF\n"
        sch = Schematic()
        sch.components["U1"] = Component(
            "U1", "stm32f401ccu6", "STM32F401CCU6", (0, 0),
            options=PartOptions(firmware_path="blink.hex", firmware_hex=sample_hex),
        )
        decoded = document.decode(json.loads(json.dumps(document.encode(sch))))
        self.assertEqual(decoded.components["U1"].options.firmware_path, "blink.hex")
        self.assertEqual(decoded.components["U1"].options.firmware_hex, sample_hex)

        # Simulate 3.3V STM32 with attached HEX and verify voltage <= 3.35 V
        sch2 = Schematic()
        sym = sch2.symbol("stm32f401ccu6")
        gnd_pin = next(p.key for p in sym.pins if "GND" in p.label.upper() or "VSS" in p.label.upper())
        io_pin = next(p.key for p in sym.pins if "PA" in p.label.upper())
        sch2.components["U1"] = Component("U1", "stm32f401ccu6", "STM32F401CCU6", (0, 0), options=PartOptions(firmware_hex=sample_hex))
        sch2.components["R1"] = Component("R1", "resistor", "1k", (160, 0))
        sch2.components["GND1"] = Component("GND1", "ground", "GND", (0, 80))
        sch2.wires.append(Wire(Endpoint("U1", gnd_pin), Endpoint("GND1", "1")))
        sch2.wires.append(Wire(Endpoint("U1", io_pin), Endpoint("R1", "1")))
        sch2.wires.append(Wire(Endpoint("R1", "2"), Endpoint("GND1", "1")))
        net = build_network(Project(sch2).pages(), {})
        times, traces, _ = simulate(net, 0.005, 10)
        self.assertEqual(len(times), 11)
        self.assertTrue(any(tr_item.unit == "V" for tr_item in traces))
        for tr_item in traces:
            if tr_item.unit == "V":
                self.assertLessEqual(max(tr_item.samples), 3.35)

    def test_all_library_chips_simulate(self):
        from lucid_eda.schematic.sim_extra import EXTRA_KINDS
        from lucid_eda.schematic.sim_models import SUPPORTED
        for kind, sym in SYMBOLS.items():
            if (
                kind in SCHEMATIC_MARKERS or kind in VIRTUAL_INSTRUMENTS or kind == "uno"
                or kind in SUPPORTED or kind in EXTRA_KINDS or len(sym.pins) < 2
            ):
                continue
            with self.subTest(kind=kind):
                sch = Schematic()
                sch.components["U1"] = Component("U1", kind, sym.value or kind, (0, 0))
                sch.components["GND1"] = Component("GND1", "ground", "GND", (0, 128))
                sch.components["V1"] = Component("V1", "battery", "5V", (-128, 0))
                sch.components["R1"] = Component("R1", "resistor", "1k", (-64, 0))
                gnd_pin = next(
                    (p.key for p in sym.pins if any(t in p.label.upper() for t in ("GND", "VSS", "V-"))),
                    sym.pins[-1].key,
                )
                other_pin = next((p.key for p in sym.pins if p.key != gnd_pin), sym.pins[0].key)
                sch.wires.append(Wire(Endpoint("U1", gnd_pin), Endpoint("GND1", "1")))
                sch.wires.append(Wire(Endpoint("V1", "2"), Endpoint("GND1", "1")))
                sch.wires.append(Wire(Endpoint("V1", "1"), Endpoint("R1", "1")))
                sch.wires.append(Wire(Endpoint("R1", "2"), Endpoint("U1", other_pin)))
                net = build_network(Project(sch).pages(), {})
                times, _, _ = simulate(net, 0.002, 4)
                self.assertEqual(len(times), 5)

    def test_mcu_context_menu_and_sim_registry(self):
        for kind in ("atmega328p", "pic16f877a", "stm32f103c8", "esp32_devkit", "rp2040", "nrf52840"):
            self.assertTrue(is_programmable_chip(_DummyComp("U1", kind)))
            profile = get_mcu_sim_profile(kind)
            self.assertIsNotNone(profile)
            drives = default_pin_drives(("VCC", "GND", "PA0", "PA1"), profile)
            self.assertIn("PA0", drives)
            self.assertNotIn("VCC", drives)


if __name__ == "__main__":
    unittest.main()
