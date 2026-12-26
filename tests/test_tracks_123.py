import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from devre_atolyesi.pcb.autorouter import ObstacleMap
from devre_atolyesi.pcb.connectivity import board_from_schematic
from devre_atolyesi.pcb.footprints import FOOTPRINTS
from devre_atolyesi.pcb.model import Board, DifferentialPair, Net, PadRef, PlacedPart, Track, validate_board
from devre_atolyesi.pcb.outline_import import apply_imported_outline, import_outline_dxf, import_outline_svg
from devre_atolyesi.pcb.pcb_router_pro import (
    interactive_diff_pair_paths, shove_blocking_tracks, smart_walkaround_route,
)
from devre_atolyesi.project import Project
from devre_atolyesi.schematic.library import SYMBOLS
from devre_atolyesi.schematic.logic_analyzer import decode_i2c, decode_spi, decode_uart
from devre_atolyesi.schematic.model import Endpoint, Schematic
from devre_atolyesi.schematic.network import build_network
from devre_atolyesi.schematic.sim_montecarlo import run_monte_carlo
from devre_atolyesi.schematic.simulation import simulate
from devre_atolyesi.schematic.spice_export import export_spice_netlist
from devre_atolyesi.schematic.templates import PROJECT_TEMPLATES
from devre_atolyesi.sim_pro_tabs import LogicAnalyzerTab, MonteCarloTab
from devre_atolyesi.simulation_dialog import SimulationDialog
from devre_atolyesi.ui_preferences import (
    DEFAULT_SHORTCUTS, PreferencesDialog, apply_theme, load_preferences, save_preferences,
)


class TestTracks123(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_track1_walkaround_shove_diff_pair_and_dxf_svg_outline(self):
        # Walkaround around an obstacle pad/track
        p1 = PlacedPart("r1", "R1", "1k", FOOTPRINTS["smd_r_0805"], 10.0, 10.0)
        p2 = PlacedPart("r2", "R2", "1k", FOOTPRINTS["smd_r_0805"], 20.0, 10.0)
        p3 = PlacedPart("r3", "R3", "1k", FOOTPRINTS["smd_r_0805"], 30.0, 10.0)
        board = Board(
            width=40.0, height=25.0, layer_count=2,
            parts=(p1, p2, p3),
            nets=(
                Net("A", (PadRef("r1", "1"), PadRef("r3", "2"))),
                Net("B", (PadRef("r2", "1"), PadRef("r2", "2"))),
            ),
            tracks=(Track("B", "F.Cu", 0.3, ((20.0, 8.0), (20.0, 12.0))),),
        )
        space = ObstacleMap(board, "A", 0.25)
        pts, ok = smart_walkaround_route(space, "F.Cu", (9.0, 10.0), (31.0, 10.0), 0.25, 0.5)
        self.assertTrue(ok)
        self.assertGreaterEqual(len(pts), 3)

        # Shove blocking track (horizontal segment at y=10 between j1 and j2)
        h_left = PlacedPart("j1", "J1", "2x1", FOOTPRINTS["hdr_1x2"], 15.0, 5.0)
        h_right = PlacedPart("j2", "J2", "2x1", FOOTPRINTS["hdr_1x2"], 25.0, 5.0)
        board_shove = Board(
            width=40.0, height=25.0, layer_count=2,
            parts=(p1, p3, h_left, h_right),
            nets=(
                Net("A", (PadRef("r1", "2"), PadRef("r3", "1"))),
                Net("B", (PadRef("j1", "2"), PadRef("j2", "2"))),
            ),
            tracks=(Track("B", "F.Cu", 0.3, ((15.0, 6.27), (15.0, 10.0), (25.0, 10.0), (25.0, 6.27))),),
        )
        shoved_board, count = shove_blocking_tracks(
            board_shove, Track("A", "F.Cu", 0.25, ((11.0, 10.0), (29.0, 10.0))), 0.2,
        )
        self.assertGreaterEqual(count, 1)
        validate_board(shoved_board)

        # Interactive diff pair path helper
        pp, pn, delta = interactive_diff_pair_paths((5.0, 9.5), (5.0, 10.5), (20.0, 15.0), 0.5)
        self.assertGreaterEqual(len(pp), 2)
        self.assertGreaterEqual(len(pn), 2)
        self.assertLess(delta, 2.0)

        # DXF and SVG outline import
        with tempfile.TemporaryDirectory() as tmp:
            dxf = Path(tmp) / "outline.dxf"
            dxf.write_text(
                "0\nSECTION\n2\nENTITIES\n0\nLWPOLYLINE\n"
                "10\n0\n20\n0\n10\n50\n20\n0\n10\n50\n20\n-30\n10\n0\n20\n-30\n0\nENDSEC\n0\nEOF\n",
                encoding="utf-8",
            )
            poly_dxf = import_outline_dxf(dxf)
            self.assertEqual(len(poly_dxf), 4)
            b_dxf = apply_imported_outline(board, poly_dxf)
            self.assertEqual(b_dxf.outline, poly_dxf)

            svg = Path(tmp) / "outline.svg"
            svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg"><rect x="0" y="0" width="60" height="40" rx="4"/></svg>',
                encoding="utf-8",
            )
            poly_svg = import_outline_svg(svg)
            self.assertGreaterEqual(len(poly_svg), 12)
            b_svg = apply_imported_outline(board, poly_svg)
            self.assertEqual(b_svg.layer_count, 2)

    def test_track2_func_gen_logic_analyzer_and_monte_carlo(self):
        self.assertIn("func_gen", SYMBOLS)
        for wave in ("PWM / 0 V / 5 V / 1 kHz / 25%", "UCGEN / 0 V / 5 V / 1 kHz", "TESTERE / 0 V / 5 V / 1 kHz"):
            sheet = Schematic()
            fg = sheet.place("func_gen", (0, 0))
            fg.value = wave
            r1 = sheet.place("resistor", (128, 0))
            r1.value = "1 kΩ"
            r1.tolerance = "5%"
            r2 = sheet.place("resistor", (128, 96))
            r2.value = "1 kΩ"
            r2.tolerance = "5%"
            gnd = sheet.place("ground", (0, 144))
            sheet.connect_route(Endpoint(fg.ref, "1"), Endpoint(r1.ref, "1"), ())
            sheet.connect_route(Endpoint(r1.ref, "2"), Endpoint(r2.ref, "1"), ())
            sheet.connect_route(Endpoint(fg.ref, "2"), Endpoint(gnd.ref, "1"), ())
            sheet.connect_route(Endpoint(r2.ref, "2"), Endpoint(gnd.ref, "1"), ())
            net = build_network(Project(sheet).pages(), {})
            times, traces, _ = simulate(net, 0.002, 40)
            self.assertEqual(len(times), 41)
            self.assertTrue(any(t.unit == "V" and max(t.samples) >= 4.0 for t in traces))
            cir = export_spice_netlist(net)
            self.assertIn("PULSE(", cir)

        # Monte Carlo on divider
        mc = run_monte_carlo(net, 0.002, 20, runs=10, seed=7)
        self.assertEqual(mc.runs, 10)
        self.assertLessEqual(mc.worst_low, mc.worst_high)
        for lo, nom, hi in zip(mc.lower, mc.nominal, mc.upper):
            self.assertLessEqual(lo, nom + 1e-9)
            self.assertGreaterEqual(hi, nom - 1e-9)

        # Logic Analyzer decoders
        # I2C: START -> 0xA5 (ACK) -> STOP
        t_i2c = [i * 0.001 for i in range(25)]
        scl = [v * 5.0 for v in ([1, 1, 1] + [0, 1] * 9 + [0, 1, 1, 1])]
        sda = [v * 5.0 for v in ([1, 1, 0] + [1, 1, 0, 0, 1, 1, 0, 0, 0, 0, 1, 1, 0, 0, 1, 1, 0, 0] + [0, 0, 0, 1])]
        ev_i2c = decode_i2c(t_i2c, scl, sda)
        self.assertEqual([e[1] for e in ev_i2c], ["START", "0xA5 (ACK)", "STOP"])

        # SPI: 0x5A
        t_spi = [i * 0.001 for i in range(18)]
        sclk = [v * 5.0 for v in ([0, 1] * 9)]
        mosi = [v * 5.0 for v in [0, 0, 1, 1, 0, 0, 1, 1, 1, 1, 0, 0, 1, 1, 0, 0, 0, 0]]
        self.assertEqual([e[1] for e in decode_spi(t_spi, sclk, mosi)], ["0x5A"])

        # UART: 'A' (0x41 = 0b01000001 LSB first -> 1,0,0,0,0,0,1,0)
        baud = 1000
        t_uart = [i * 0.0001 for i in range(120)]
        tx = [5.0] * 10 + [0.0] * 10 + [5.0] * 10 + [0.0] * 50 + [5.0] * 10 + [0.0] * 10 + [5.0] * 20
        ev_uart = decode_uart(t_uart, tx, baud=baud)
        self.assertTrue(any("0x41 ('A')" in msg for _, msg in ev_uart))

        # UI tabs smoke
        dlg = SimulationDialog(None, net, "")
        self.assertIsInstance(dlg.logic_tab, LogicAnalyzerTab)
        self.assertIsInstance(dlg.mc_tab, MonteCarloTab)
        dlg.close()

    def test_track3_project_templates_and_preferences(self):
        self.assertEqual(len(PROJECT_TEMPLATES), 4)
        for name, build in PROJECT_TEMPLATES.items():
            with self.subTest(template=name):
                proj = build()
                net = build_network(proj.pages(), proj.module_pages)
                board, missing = board_from_schematic(net)
                self.assertEqual(missing, ())
                self.assertEqual(board.layer_count, 2)
                self.assertGreaterEqual(len(board.parts), 4)

        # Simulate USB-C 5V -> 3.3V power template
        pwr_net = build_network(PROJECT_TEMPLATES["USB-C 5V → 3.3V Güç Katı (AMS1117 + LED)"]().pages(), {})
        _, traces, _ = simulate(pwr_net, 0.005, 10)
        self.assertTrue(any(t.unit == "V" and 3.0 <= t.samples[-1] <= 3.6 for t in traces))

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            prefs = {"theme": "koyu", "shortcuts": {**DEFAULT_SHORTCUTS, "wire": "Q"}}
            save_preferences(folder, prefs)
            loaded = load_preferences(folder)
            self.assertEqual(loaded["theme"], "koyu")
            self.assertEqual(loaded["shortcuts"]["wire"], "Q")

            dlg = PreferencesDialog(None, loaded)
            apply_theme(dlg, "varsayilan")
            self.assertEqual(dlg.styleSheet(), "")
            apply_theme(dlg, "koyu")
            self.assertIn("#1e2228", dlg.styleSheet())
            dlg.close()


if __name__ == "__main__":
    unittest.main()
