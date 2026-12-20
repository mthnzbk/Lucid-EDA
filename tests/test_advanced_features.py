import os
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication

from devre_atolyesi.help_dialog import HelpDialog, load_help_topics
from devre_atolyesi.pcb.autorouter import ObstacleMap, autoroute
from devre_atolyesi.pcb.editor import PcbEditor
from devre_atolyesi.pcb.footprint_wizard import FootprintWizardDialog
from devre_atolyesi.pcb.footprints import FOOTPRINTS
from devre_atolyesi.pcb.model import Board, Net, PadRef, PlacedPart, Track, validate_footprint
from devre_atolyesi.pcb.pcb_tools import align_pcb_parts, toggle_gnd_pour
from devre_atolyesi.preview3d.geometry import Projection, part_faces
from devre_atolyesi.schematic.model import Endpoint, Schematic, Wire
from devre_atolyesi.schematic.network import build_network
from devre_atolyesi.schematic.sim_analysis import ac_frequency_sweep, dc_operating_point
from devre_atolyesi.schematic.simulation import simulate


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def _place(sheet, kind, pos, value=None):
    comp = sheet.place(kind, pos)
    if value is not None:
        comp.value = value
    return comp


def _wire_all(sheet, edges):
    for (r1, p1), (r2, p2) in edges:
        sheet.connect(Wire(Endpoint(r1, p1), Endpoint(r2, p2)))


def _net(sheet):
    return build_network({"Ana sayfa": sheet}, {})


class AutorouterViaAndSmdTests(unittest.TestCase):
    def test_autorouter_never_places_via_under_pads_or_compact_bodies(self):
        p1 = PlacedPart("u1", "U1", "SOIC-8", FOOTPRINTS["soic8"], 20.0, 20.0)
        p2 = PlacedPart("u2", "R1", "1k", FOOTPRINTS["smd_r_0805"], 35.0, 20.0)
        p3 = PlacedPart("u3", "U2", "DIP-8", FOOTPRINTS["dip8"], 20.0, 34.0)
        p4 = PlacedPart("u4", "J1", "BLK", FOOTPRINTS["hdr_1x2"], 27.0, 5.0)
        board = Board(
            width=60.0, height=55.0, parts=(p1, p2, p3, p4),
            nets=(
                Net("N1", (PadRef("u1", "1"), PadRef("u2", "2"))),
                Net("N2", (PadRef("u1", "5"), PadRef("u3", "1"))),
                Net("BLOCK", (PadRef("u4", "1"), PadRef("u4", "2"))),
            ),
            tracks=(Track("BLOCK", "F.Cu", 0.4, ((27.0, 5.0), (27.0, 50.0))),),
        )
        space = ObstacleMap(board, "N1", 0.25)
        self.assertFalse(space.can_switch((20.0, 20.0), avoid_parts=True))
        self.assertFalse(space.can_switch((35.0, 20.0), avoid_parts=True))
        self.assertFalse(space.can_switch((20.0, 34.0), avoid_parts=True))

        res = autoroute(board, seconds=2.5)
        self.assertEqual(res.remaining, 0)
        for via in res.board.vias:
            self.assertTrue(space.can_switch((via.x, via.y), avoid_parts=True))

    def test_smd_rc_diode_led_footprints_validate_and_render_3d(self):
        keys = (
            "smd_r_0402", "smd_r_0603", "smd_r_0805", "smd_r_1206",
            "smd_c_0402", "smd_c_0603", "smd_c_0805", "smd_c_1206",
            "smd_cap_6x5", "smd_tant_b", "sod323", "sma_do214ac", "smb_do214aa",
            "smd_led_0603", "smd_led_0805", "smd_led_1206",
        )
        proj = Projection((25.0, 15.0), (1.0, 0.0), (0.5, 0.866), 5.0, QPointF(200.0, 150.0))
        for i, key in enumerate(keys):
            fp = FOOTPRINTS[key]
            validate_footprint(fp)
            part = PlacedPart(f"p{i}", f"D{i}", key, fp, 10.0 + i * 2.0, 15.0)
            self.assertGreater(len(list(part_faces(proj, part))), 0, key)


class PcbToolsAndWizardTests(unittest.TestCase):
    def test_right_panel_footprint_swap_align_and_gnd_pour(self):
        _app()
        editor = PcbEditor()
        p1 = PlacedPart("r1", "R1", "10k", FOOTPRINTS["smd_r_0805"], 15.0, 15.0, pin_mapping=(("1", "1"), ("2", "2")))
        p2 = PlacedPart("r2", "R2", "10k", FOOTPRINTS["smd_r_0805"], 30.0, 25.0, pin_mapping=(("1", "1"), ("2", "2")))
        editor.set_board(Board(width=60.0, height=50.0, parts=(p1, p2)))
        editor.focus_part("r1")
        editor.change_selected_footprint("smd_r_0603")
        self.assertEqual(editor.board.parts[0].footprint.name, FOOTPRINTS["smd_r_0603"].name)

        aligned = align_pcb_parts(editor.board, {"r1", "r2"}, "left")
        self.assertEqual(aligned.parts[0].x, aligned.parts[1].x)

        poured, added = toggle_gnd_pour(aligned, "F.Cu")
        self.assertTrue(added)
        self.assertEqual(len(poured.pours), 1)
        removed, added2 = toggle_gnd_pour(poured, "F.Cu")
        self.assertFalse(added2)
        self.assertEqual(len(removed.pours), 0)

    def test_footprint_wizard_builds_valid_footprints(self):
        _app()
        wiz = FootprintWizardDialog()
        for idx in range(wiz.kind.count()):
            wiz.kind.setCurrentIndex(idx)
            fp = wiz.build_footprint()
            validate_footprint(fp)
            self.assertGreater(len(fp.pads), 0)


class AdvancedSimulationAndHelpTests(unittest.TestCase):
    def test_74hc_gates_and_extra_analog_models(self):
        # 74HC08 AND gate: high + high -> high
        s1 = Schematic()
        vcc = _place(s1, "battery", (0, 0), "5 V")
        ic = _place(s1, "74hc08", (160, 0))
        r_out = _place(s1, "resistor", (320, 0), "10 kΩ")
        gnd = _place(s1, "ground", (0, 160))
        _wire_all(s1, [
            ((vcc.ref, "1"), (ic.ref, "14")),
            ((vcc.ref, "1"), (ic.ref, "1")),
            ((vcc.ref, "1"), (ic.ref, "2")),
            ((ic.ref, "7"), (gnd.ref, "1")),
            ((vcc.ref, "2"), (gnd.ref, "1")),
            ((ic.ref, "3"), (r_out.ref, "1")),
            ((r_out.ref, "2"), (gnd.ref, "1")),
        ])
        _, traces, _ = simulate(_net(s1), 0.002, 10)
        v_out = next(t for t in traces if f"{r_out.ref}.1" in t.name).samples[-1]
        self.assertGreater(v_out, 4.5)

        # LM2596 module: 12V -> ~5.0V
        s2 = Schematic()
        vin = _place(s2, "battery", (0, 0), "12 V")
        buck = _place(s2, "lm2596_module", (160, 0), "5 V")
        rl = _place(s2, "resistor", (320, 0), "100 Ω")
        gnd2 = _place(s2, "ground", (0, 160))
        _wire_all(s2, [
            ((vin.ref, "1"), (buck.ref, "VIN_P")),
            ((vin.ref, "2"), (gnd2.ref, "1")),
            ((buck.ref, "VIN_N"), (gnd2.ref, "1")),
            ((buck.ref, "VOUT_N"), (gnd2.ref, "1")),
            ((buck.ref, "VOUT_P"), (rl.ref, "1")),
            ((rl.ref, "2"), (gnd2.ref, "1")),
        ])
        _, traces2, _ = simulate(_net(s2), 0.002, 10)
        v_buck = next(t for t in traces2 if f"{rl.ref}.1" in t.name).samples[-1]
        self.assertAlmostEqual(v_buck, 5.0, delta=0.25)

    def test_dc_operating_point_and_ac_bode_rc_lowpass(self):
        # RC low-pass: R=1k, C=159.15nF -> fc ≈ 1000 Hz (-3 dB)
        sheet = Schematic()
        vin = _place(sheet, "sine_source", (0, 0), "0 V / 1 V / 1000 Hz")
        r1 = _place(sheet, "resistor", (140, 0), "1 kΩ")
        c1 = _place(sheet, "capacitor", (280, 0), "159.15 nF")
        gnd = _place(sheet, "ground", (0, 140))
        _wire_all(sheet, [
            ((vin.ref, "1"), (r1.ref, "1")),
            ((r1.ref, "2"), (c1.ref, "1")),
            ((c1.ref, "2"), (gnd.ref, "1")),
            ((vin.ref, "2"), (gnd.ref, "1")),
        ])
        net = _net(sheet)
        voltages, badges = dc_operating_point(net)
        self.assertGreater(len(voltages), 0)
        self.assertTrue(any(badges.values()))

        freqs, bode = ac_frequency_sweep(net, 100.0, 10_000.0, points=3)
        self.assertEqual(len(freqs), 3)
        mags, phases = next(v for k, v in bode.items() if f"{c1.ref}.1" in k)
        self.assertAlmostEqual(mags[1], -3.01, delta=0.25)
        self.assertAlmostEqual(phases[1], -45.0, delta=2.0)

    def test_help_dialog_loads_docs_and_shortcuts(self):
        _app()
        topics = load_help_topics()
        self.assertGreaterEqual(len(topics), 5)
        dlg = HelpDialog(initial_topic="Klavye Kısayolları")
        self.assertIn("Klavye Kısayolları", [t[0] for t in dlg.topics])


if __name__ == "__main__":
    unittest.main()
