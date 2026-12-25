import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from devre_atolyesi.pcb.editor import PcbEditor
from devre_atolyesi.pcb.fabrication import fabrication_files
from devre_atolyesi.pcb.footprints import FOOTPRINTS
from devre_atolyesi.pcb.model import Board, PlacedPart, board_bytes, load_board
from devre_atolyesi.pcb.pad_dialog import PadEditDialog, update_part_pad
from devre_atolyesi.pcb.silk_import import import_silk_graphic
from devre_atolyesi.preview3d.canvas import SOLDER_MASKS
from devre_atolyesi.preview3d.view import BoardPreview
from devre_atolyesi.project import PRIMARY_SHEET, Project
from devre_atolyesi.schematic.live_sim import LiveSimController
from devre_atolyesi.schematic.model import Endpoint, Schematic, Wire
from devre_atolyesi.schematic.network import build_network
from devre_atolyesi.schematic.sim_analysis import dc_operating_point
from devre_atolyesi.schematic.sim_models import parse_power_rail_voltage
from devre_atolyesi.schematic.simulation import simulate
from devre_atolyesi.window import MainWindow


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def _place(sheet, kind, pos, value=None):
    comp = sheet.place(kind, pos)
    if value is not None:
        comp.value = value
    return comp


class StartupAndLiveSimTests(unittest.TestCase):
    def test_mainwindow_starts_with_empty_untitled_scene(self):
        _app()
        win = MainWindow()
        try:
            self.assertEqual(win.title, "Adsız proje")
            self.assertEqual(len(win.scene.schematic.components), 0)
            self.assertIsNotNone(win.live_sim_bar)
        finally:
            win.live_sim.stop()
            win.close()

    def test_live_sim_steps_and_toggles_switch(self):
        _app()
        sheet = Schematic()
        bat = _place(sheet, "battery", (0, 0), "5 V")
        sw = _place(sheet, "switch", (120, 0), "ON")
        res = _place(sheet, "resistor", (240, 0), "220 Ω")
        led = _place(sheet, "led", (360, 0), "Kırmızı LED")
        gnd = _place(sheet, "ground", (0, 140))
        for (r1, p1), (r2, p2) in (
            ((bat.ref, "1"), (sw.ref, "1")),
            ((sw.ref, "2"), (res.ref, "1")),
            ((res.ref, "2"), (led.ref, "1")),
            ((led.ref, "2"), (gnd.ref, "1")),
            ((bat.ref, "2"), (gnd.ref, "1")),
        ):
            sheet.connect(Wire(Endpoint(r1, p1), Endpoint(r2, p2)))

        ctrl = LiveSimController()
        ctrl.set_source(lambda: ({PRIMARY_SHEET: sheet}, {}, PRIMARY_SHEET, ""))
        frames = []
        ctrl.frame_ready.connect(frames.append)
        self.assertTrue(ctrl.start())
        ctrl.pause()
        self.assertGreaterEqual(len(frames), 1)
        f_on = frames[-1]
        self.assertGreater(f_on.led_currents.get(led.ref, 0.0), 0.005)
        self.assertTrue(any(v >= 2.2 for v in f_on.wire_voltages.values()))

        ctrl.toggle_switch(sw.ref)
        f_off = frames[-1]
        self.assertLess(f_off.led_currents.get(led.ref, 0.0), 0.0005)
        ctrl.stop()


class PcbProFeaturesTests(unittest.TestCase):
    def test_per_pad_editor_and_layer_visibility_and_search(self):
        _app()
        editor = PcbEditor()
        p1 = PlacedPart("u1", "U1", "SOIC-8", FOOTPRINTS["soic8"], 25.0, 25.0)
        editor.set_board(Board(width=60.0, height=50.0, parts=(p1,)))
        editor.focus_part("u1")

        editor.part_tools.fp_search.setText("0805")
        self.assertGreater(editor.part_tools.footprint_combo.count(), 0)
        self.assertLess(editor.part_tools.footprint_combo.count(), len(FOOTPRINTS))

        editor.layer_panel.checks["F.Cu"].setChecked(False)
        self.assertFalse(editor.layer_vis["F.Cu"])

        dlg = PadEditDialog(editor, p1, "1")
        dlg.shape.setCurrentIndex(dlg.shape.findData("oval"))
        dlg.width.setValue(2.1)
        dlg.height.setValue(0.8)
        new_pad = dlg.build_pad()
        b_one = update_part_pad(editor.board, "u1", "1", new_pad, apply_all=False)
        self.assertEqual(b_one.parts[0].footprint.pads[0].shape, "oval")
        self.assertEqual(b_one.parts[0].footprint.pads[1].shape, "rect")

        b_all = update_part_pad(editor.board, "u1", "1", new_pad, apply_all=True)
        self.assertTrue(all(p.shape == "oval" for p in b_all.parts[0].footprint.pads))

    def test_3d_solder_mask_colors_and_svg_png_silk_import_roundtrip_gerber(self):
        _app()
        preview = BoardPreview()
        for color_name in SOLDER_MASKS:
            preview.mask_picker.setCurrentText(color_name)
            self.assertEqual(preview.canvas.mask_color, color_name)

        with tempfile.TemporaryDirectory() as tmp:
            png_path = Path(tmp) / "logo.png"
            img = QImage(16, 16, QImage.Format.Format_ARGB32)
            img.fill(Qt.GlobalColor.white)
            for y in range(4, 12):
                for x in range(4, 12):
                    img.setPixelColor(x, y, Qt.GlobalColor.black)
            self.assertTrue(img.save(str(png_path)))

            svg_path = Path(tmp) / "logo.svg"
            svg_path.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20">'
                '<rect x="2" y="2" width="16" height="16" fill="#000"/></svg>',
                encoding="utf-8",
            )

            g_png = import_silk_graphic(png_path, width_mm=10.0, x=5.0, y=5.0, cols=16)
            g_svg = import_silk_graphic(svg_path, width_mm=10.0, x=20.0, y=5.0, cols=20)
            self.assertGreater(len(g_png.rects), 0)
            self.assertGreater(len(g_svg.rects), 0)

            board = Board(
                width=50.0, height=40.0,
                parts=(PlacedPart("r1", "R1", "1k", FOOTPRINTS["smd_r_0805"], 40.0, 30.0),),
                graphics=(g_png, g_svg),
            )
            loaded = load_board(board_bytes(board))
            self.assertEqual(len(loaded.graphics), 2)

            files = fabrication_files(loaded)
            self.assertIn("ust-baski.gto", files)
            self.assertGreater(len(files["ust-baski.gto"]), 50)


class PowerRailSimulationTests(unittest.TestCase):
    def test_parse_power_rail_voltage_formats(self):
        self.assertAlmostEqual(parse_power_rail_voltage("5V"), 5.0)
        self.assertAlmostEqual(parse_power_rail_voltage("5 V"), 5.0)
        self.assertAlmostEqual(parse_power_rail_voltage("+3.3V"), 3.3)
        self.assertAlmostEqual(parse_power_rail_voltage("3,3 V"), 3.3)
        self.assertAlmostEqual(parse_power_rail_voltage("3V3"), 3.3)
        self.assertAlmostEqual(parse_power_rail_voltage("-12V"), -12.0)
        self.assertAlmostEqual(parse_power_rail_voltage("500mV"), 0.5)
        self.assertAlmostEqual(parse_power_rail_voltage("VCC=5V"), 5.0)
        self.assertAlmostEqual(parse_power_rail_voltage("VDD 3.3V"), 3.3)
        for pure in ("", "VCC", "VDD", "AVCC", "VBUS", "V+", "V1"):
            self.assertIsNone(parse_power_rail_voltage(pure), f"Expected None for {pure!r}")

    def test_vcc_rail_drives_simulation_without_battery_and_handles_conflicts(self):
        sheet = Schematic()
        vcc1 = sheet.place("vcc", (0, -80))
        vcc1.value = "5V"
        vcc2 = sheet.place("vcc", (80, -80))
        vcc2.value = "5V"
        r1 = sheet.place("resistor", (0, 0))
        r1.value = "1 kΩ"
        r2 = sheet.place("resistor", (0, 96))
        r2.value = "1 kΩ"
        gnd = sheet.place("ground", (0, 176))
        sheet.connect_route(Endpoint(vcc1.ref, "1"), Endpoint(r1.ref, "1"), ())
        sheet.connect_route(Endpoint(vcc2.ref, "1"), Endpoint(r1.ref, "1"), ())
        sheet.connect_route(Endpoint(r1.ref, "2"), Endpoint(r2.ref, "1"), ())
        sheet.connect_route(Endpoint(r2.ref, "2"), Endpoint(gnd.ref, "1"), ())

        network = build_network(Project(sheet).pages(), {})
        voltages, _ = dc_operating_point(network)
        self.assertAlmostEqual(voltages["5V"], 5.0, places=2)
        mid = next(v for k, v in voltages.items() if k.endswith(f"{r1.ref}.2") or k.endswith(f"{r2.ref}.1"))
        self.assertAlmostEqual(mid, 2.5, places=2)

        # Explicit battery on the same 5V rail must not conflict
        bat = sheet.place("battery", (-120, 0))
        bat.value = "5 V"
        sheet.connect_route(Endpoint(bat.ref, "1"), Endpoint(r1.ref, "1"), ())
        sheet.connect_route(Endpoint(bat.ref, "2"), Endpoint(gnd.ref, "1"), ())
        _, traces, _ = simulate(build_network(Project(sheet).pages(), {}), 0.005, 5)
        self.assertTrue(any(t.unit == "V" and abs(t.samples[-1] - 2.5) < 0.05 for t in traces))

        # Conflicting vcc voltages on the same net must raise ValueError
        bad = Schematic()
        a = bad.place("vcc", (0, 0))
        a.value = "5V"
        b = bad.place("vcc", (80, 0))
        b.value = "3.3V"
        g = bad.place("ground", (80, 96))
        r = bad.place("resistor", (40, 48))
        bad.connect_route(Endpoint(a.ref, "1"), Endpoint(r.ref, "1"), ())
        bad.connect_route(Endpoint(b.ref, "1"), Endpoint(r.ref, "1"), ())
        bad.connect_route(Endpoint(r.ref, "2"), Endpoint(g.ref, "1"), ())
        with self.assertRaises(ValueError):
            simulate(build_network(Project(bad).pages(), {}), 0.005, 5)


if __name__ == "__main__":
    unittest.main()
