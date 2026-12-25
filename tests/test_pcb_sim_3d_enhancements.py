import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication

from devre_atolyesi.pcb.autorouter import autoroute
from devre_atolyesi.pcb.editor import PcbEditor
from devre_atolyesi.pcb.editor_helpers import filter_drc_issues
from devre_atolyesi.pcb.footprints import FOOTPRINTS, default_footprint
from devre_atolyesi.pcb.model import (
    Board, Net, PadRef, PlacedPart, SilkText, Track, check_board, validate_footprint,
)
from devre_atolyesi.preview3d.geometry import Projection, part_faces
from devre_atolyesi.preview3d.view import BoardPreview
from devre_atolyesi.schematic.library import SYMBOLS
from devre_atolyesi.schematic.model import Endpoint, Schematic, Wire
from devre_atolyesi.schematic.network import build_network
from devre_atolyesi.schematic.simulation import simulate
from devre_atolyesi.sim_plot import TracePlot
from devre_atolyesi.simulation_dialog import SimulationDialog


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def _wire_all(sheet, edges):
    for (r1, p1), (r2, p2) in edges:
        sheet.connect(Wire(Endpoint(r1, p1), Endpoint(r2, p2)))


def _place(sheet, kind, pos, value=None):
    comp = sheet.place(kind, pos)
    if value is not None:
        comp.value = value
    return comp


def _net(sheet):
    return build_network({"Ana sayfa": sheet}, {})


def _trace_by_ref(traces, ref, pin="1"):
    for trace in traces:
        if f"{ref}.{pin}" in trace.name:
            return trace
    raise AssertionError(f"Trace not found for {ref}.{pin}: {[t.name for t in traces]}")


class PcbEnhancementTests(unittest.TestCase):
    def test_new_smd_and_tht_footprints_validate_and_map_defaults(self):
        new_keys = (
            "smd_0402", "smd_0603", "smd_0805", "smd_1206", "sod123",
            "sot23", "sot223", "to220_3", "to92_3", "usb_c_11", "usb_micro_6", "ws2812b_5050",
        )
        for key in new_keys:
            validate_footprint(FOOTPRINTS[key])

        expected = {
            "lm7805": "to220_3", "lm317": "to220_3", "ams1117_33": "sot223",
            "ds18b20": "to92_3", "ws2812b": "ws2812b_5050", "usb_c": "usb_c_11",
            "usb_micro": "usb_micro_6", "switch_spdt": "switch_spdt_254",
            "ina219": "hdr_1x6", "bme280": "hdr_1x6", "acs712": "hdr_1x5",
        }
        for kind, fp_name in expected.items():
            mapped = default_footprint(kind, SYMBOLS[kind])
            self.assertIsNotNone(mapped, kind)
            self.assertEqual(mapped[0], fp_name)
            self.assertEqual(set(mapped[1]), {pin.key for pin in SYMBOLS[kind].pins})

    def test_pcb_measure_silk_edit_and_drc_filter(self):
        _app()
        editor = PcbEditor()
        silk = SilkText("DENEME", 20.0, 20.0, size=1.5)
        board = Board(
            width=60.0, height=40.0,
            parts=(PlacedPart("r1", "R1", "1k", FOOTPRINTS["smd_0805"], 15.0, 15.0),),
            silk=(silk,),
        )
        editor.set_board(board)
        editor.set_mode("measure")
        self.assertEqual(editor.mode, "measure")

        hit = editor.view.silk_at((21.0, 19.5))
        self.assertEqual(hit, silk)
        editor.view.selection = ("silk", silk)
        editor.view.rotate_selected()
        self.assertEqual(editor.board.silk[0].rotation, 90)
        editor.view.delete_selected()
        self.assertEqual(editor.board.silk, ())

        issues = (
            SimpleNamespace(rule="short", message="Kısa devre", point=(10.0, 10.0)),
            SimpleNamespace(rule="clearance", message="Açıklık", point=(20.0, 20.0)),
            SimpleNamespace(rule="unrouted", message="Kopuk net", point=None),
        )
        self.assertEqual(len(filter_drc_issues(issues, "all")), 3)
        self.assertEqual(len(filter_drc_issues(issues, "short")), 1)
        self.assertEqual(len(filter_drc_issues(issues, "clearance")), 1)
        self.assertEqual(len(filter_drc_issues(issues, "unrouted")), 1)

    def test_autorouter_two_layer_routes_cleanly(self):
        p1 = PlacedPart("u1", "R1", "1k", FOOTPRINTS["smd_0805"], 15.0, 20.0)
        p2 = PlacedPart("u2", "R2", "1k", FOOTPRINTS["smd_0805"], 35.0, 20.0)
        p3 = PlacedPart("u3", "R3", "1k", FOOTPRINTS["smd_0805"], 25.0, 10.0)
        p4 = PlacedPart("u4", "R4", "1k", FOOTPRINTS["smd_0805"], 25.0, 30.0)
        nets = (
            Net("NET_A", (PadRef("u1", "1"), PadRef("u2", "1"))),
            Net("NET_B", (PadRef("u3", "1"), PadRef("u4", "1"))),
        )
        board = Board(width=50.0, height=40.0, parts=(p1, p2, p3, p4), nets=nets)
        res = autoroute(board, seconds=2.0)
        self.assertEqual(res.remaining, 0)
        self.assertEqual([i for i in check_board(res.board) if i.rule == "short"], [])


class SimulationAndOscilloscopeTests(unittest.TestCase):
    def test_potentiometer_divider_ratio(self):
        sheet = Schematic()
        v1 = _place(sheet, "battery", (0, 0), "10 V")
        pot = _place(sheet, "potentiometer", (160, 0), "10 kΩ 30%")
        gnd = _place(sheet, "ground", (0, 160))
        tp = _place(sheet, "resistor", (320, 0), "10 MΩ")
        _wire_all(sheet, [
            ((v1.ref, "1"), (pot.ref, "1")),
            ((pot.ref, "2"), (gnd.ref, "1")),
            ((v1.ref, "2"), (gnd.ref, "1")),
            ((pot.ref, "3"), (tp.ref, "1")),
            ((tp.ref, "2"), (gnd.ref, "1")),
        ])
        _, traces, _ = simulate(_net(sheet), 0.002, 10)
        wiper = _trace_by_ref(traces, tp.ref, "1")
        self.assertAlmostEqual(wiper.samples[-1], 7.0, delta=0.15)

    def test_opamp_noninverting_gain(self):
        sheet = Schematic()
        vin = _place(sheet, "battery", (0, 0), "2 V")
        vp = _place(sheet, "battery", (0, -160), "12 V")
        op = _place(sheet, "opamp", (200, 0))
        rf = _place(sheet, "resistor", (200, 160), "10 kΩ")
        rg = _place(sheet, "resistor", (80, 160), "10 kΩ")
        rl = _place(sheet, "resistor", (340, 0), "10 kΩ")
        gnd = _place(sheet, "ground", (0, 260))
        _wire_all(sheet, [
            ((vin.ref, "1"), (op.ref, "IN+")),
            ((vp.ref, "1"), (op.ref, "V+")),
            ((op.ref, "V-"), (gnd.ref, "1")),
            ((vin.ref, "2"), (gnd.ref, "1")),
            ((vp.ref, "2"), (gnd.ref, "1")),
            ((op.ref, "OUT"), (rf.ref, "1")),
            ((rf.ref, "2"), (op.ref, "IN-")),
            ((op.ref, "IN-"), (rg.ref, "1")),
            ((rg.ref, "2"), (gnd.ref, "1")),
            ((op.ref, "OUT"), (rl.ref, "1")),
            ((rl.ref, "2"), (gnd.ref, "1")),
        ])
        _, traces, _ = simulate(_net(sheet), 0.002, 10)
        out = _trace_by_ref(traces, rf.ref, "1")
        self.assertAlmostEqual(out.samples[-1], 4.0, delta=0.1)

    def test_lm7805_and_lm317_regulators(self):
        sheet = Schematic()
        v1 = _place(sheet, "battery", (0, 0), "9 V")
        u1 = _place(sheet, "lm7805", (160, 0))
        r1 = _place(sheet, "resistor", (320, 0), "1 kΩ")
        gnd = _place(sheet, "ground", (0, 160))
        _wire_all(sheet, [
            ((v1.ref, "1"), (u1.ref, "1")),
            ((v1.ref, "2"), (gnd.ref, "1")),
            ((u1.ref, "2"), (gnd.ref, "1")),
            ((u1.ref, "3"), (r1.ref, "1")),
            ((r1.ref, "2"), (gnd.ref, "1")),
        ])
        _, traces, _ = simulate(_net(sheet), 0.002, 10)
        self.assertAlmostEqual(_trace_by_ref(traces, r1.ref, "1").samples[-1], 5.0, delta=0.15)

        sheet2 = Schematic()
        v2 = _place(sheet2, "battery", (0, 0), "9 V")
        u2 = _place(sheet2, "lm317", (160, 0))
        ra = _place(sheet2, "resistor", (160, 140), "240 Ω")
        rb = _place(sheet2, "resistor", (160, 260), "480 Ω")
        rl = _place(sheet2, "resistor", (320, 0), "1 kΩ")
        gnd2 = _place(sheet2, "ground", (0, 320))
        _wire_all(sheet2, [
            ((v2.ref, "1"), (u2.ref, "3")),
            ((v2.ref, "2"), (gnd2.ref, "1")),
            ((u2.ref, "2"), (ra.ref, "1")),
            ((ra.ref, "2"), (u2.ref, "1")),
            ((u2.ref, "1"), (rb.ref, "1")),
            ((rb.ref, "2"), (gnd2.ref, "1")),
            ((u2.ref, "2"), (rl.ref, "1")),
            ((rl.ref, "2"), (gnd2.ref, "1")),
        ])
        _, traces2, _ = simulate(_net(sheet2), 0.002, 10)
        self.assertAlmostEqual(_trace_by_ref(traces2, ra.ref, "1").samples[-1], 3.75, delta=0.15)

    def test_ne555_astable_oscillates(self):
        sheet = Schematic()
        vcc = _place(sheet, "battery", (0, 0), "5 V")
        ic = _place(sheet, "ne555", (200, 0))
        ra = _place(sheet, "resistor", (100, -100), "1 kΩ")
        rb = _place(sheet, "resistor", (100, 0), "1 kΩ")
        cap = _place(sheet, "capacitor", (100, 120), "1 uF")
        rl = _place(sheet, "resistor", (340, 0), "1 kΩ")
        gnd = _place(sheet, "ground", (0, 200))
        _wire_all(sheet, [
            ((vcc.ref, "1"), (ic.ref, "8")),
            ((vcc.ref, "1"), (ic.ref, "4")),
            ((vcc.ref, "1"), (ra.ref, "1")),
            ((ra.ref, "2"), (ic.ref, "7")),
            ((ic.ref, "7"), (rb.ref, "1")),
            ((rb.ref, "2"), (ic.ref, "6")),
            ((ic.ref, "6"), (ic.ref, "2")),
            ((ic.ref, "2"), (cap.ref, "1")),
            ((cap.ref, "2"), (gnd.ref, "1")),
            ((ic.ref, "1"), (gnd.ref, "1")),
            ((vcc.ref, "2"), (gnd.ref, "1")),
            ((ic.ref, "3"), (rl.ref, "1")),
            ((rl.ref, "2"), (gnd.ref, "1")),
        ])
        _, traces, _ = simulate(_net(sheet), 0.008, 160)
        out = _trace_by_ref(traces, rl.ref, "1").samples
        self.assertGreater(max(out), 3.0)
        self.assertLess(min(out), 1.0)

    def test_trace_plot_multitrace_cursors_and_csv_export(self):
        _app()
        plot = TracePlot()
        times = (0.0, 0.001, 0.002, 0.003, 0.004)
        plot.set_traces(times, [("V1", (0.0, 2.5, 5.0, 2.5, 0.0), "V"), ("V2", (1.0, 2.0, 3.0, 2.0, 1.0), "V")])
        self.assertEqual(len(plot.series), 2)
        plot.cursor_a, plot.cursor_b = 0.0, 0.5
        summary = plot.cursor_summary()
        self.assertIn("Δt=", summary)
        self.assertIn("Hz", summary)

        sheet = Schematic()
        v1 = _place(sheet, "battery", (0, 0), "5 V")
        r1 = _place(sheet, "resistor", (120, 0), "1 kΩ")
        gnd = _place(sheet, "ground", (0, 120))
        _wire_all(sheet, [((v1.ref, "1"), (r1.ref, "1")), ((r1.ref, "2"), (gnd.ref, "1")), ((v1.ref, "2"), (gnd.ref, "1"))])
        dlg = SimulationDialog(None, _net(sheet), "")
        dlg.run()
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "out.csv"
            self.assertTrue(dlg.export_csv(str(csv_path)))
            content = csv_path.read_text(encoding="utf-8")
            self.assertIn("time_ms", content)
            self.assertGreaterEqual(len(content.strip().splitlines()), 5)


class Preview3DEnhancementTests(unittest.TestCase):
    def test_procedural_3d_bodies_and_png_export(self):
        _app()
        proj = Projection((25.0, 15.0), (1.0, 0.0), (0.5, 0.866), 5.0, QPointF(200.0, 150.0))
        fp_keys = (
            "esp32_wroom_32e", "esp32_wroom_32ue", "soic8", "qfn32_5x5",
            "smd_0805", "to220_3", "usb_c_11", "ws2812b_5050",
        )
        parts = tuple(
            PlacedPart(f"p{i}", f"U{i}", key, FOOTPRINTS[key], 10.0 + i * 5.0, 15.0)
            for i, key in enumerate(fp_keys)
        )
        for part in parts:
            faces = list(part_faces(proj, part))
            self.assertGreater(len(faces), 0, part.footprint.name)

        preview = BoardPreview()
        preview.resize(400, 300)
        preview.set_board(Board(width=70.0, height=40.0, parts=parts))
        with tempfile.TemporaryDirectory() as tmp:
            png_path = Path(tmp) / "board3d.png"
            self.assertTrue(preview.export_png(str(png_path)))
            self.assertTrue(png_path.exists())
            self.assertGreater(png_path.stat().st_size, 100)


if __name__ == "__main__":
    unittest.main()
