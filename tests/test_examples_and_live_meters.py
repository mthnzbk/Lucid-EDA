import os
import unittest

from PySide6.QtWidgets import QApplication

from devre_atolyesi.pcb.connectivity import board_from_schematic
from devre_atolyesi.pcb.examples_extra import EXTRA_PCB_EXAMPLES
from devre_atolyesi.pcb.model import Board, check_board, load_board, validate_board
from devre_atolyesi.project import PRIMARY_SHEET
from devre_atolyesi.schematic.examples_extra import (
    live_pot_meter_example, ne555_example, opamp_example, power_supply_example,
)
from devre_atolyesi.schematic.live_sim import LiveSimController
from devre_atolyesi.schematic.network import build_network
from devre_atolyesi.schematic.simulation import simulate
from devre_atolyesi.sim_plot import LiveScopeDialog


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


class VirtualInstrumentsAndLiveControlTests(unittest.TestCase):
    def test_meters_live_pot_control_and_mini_scope(self):
        _app()
        sheet = live_pot_meter_example()
        vm_ref = next(r for r, c in sheet.components.items() if c.kind == "voltmeter")
        am_ref = next(r for r, c in sheet.components.items() if c.kind == "ammeter")
        lp_ref = next(r for r, c in sheet.components.items() if c.kind == "logic_probe")
        pot_ref = next(r for r, c in sheet.components.items() if c.kind == "potentiometer")

        # Virtual instruments are skipped cleanly during PCB conversion
        net = build_network({PRIMARY_SHEET: sheet}, {})
        board, missing = board_from_schematic(net, Board())
        for ref in (vm_ref, am_ref, lp_ref):
            self.assertFalse(any(ref in msg for msg in missing))
        refs_on_pcb = {p.ref for p in board.parts}
        self.assertNotIn(vm_ref, refs_on_pcb)
        self.assertNotIn(am_ref, refs_on_pcb)
        self.assertNotIn(lp_ref, refs_on_pcb)

        ctrl = LiveSimController()
        ctrl.set_source(lambda: ({PRIMARY_SHEET: sheet}, {}, PRIMARY_SHEET, ""))
        frames = []
        scope = LiveScopeDialog()
        ctrl.frame_ready.connect(frames.append)
        ctrl.traces_updated.connect(scope.update_traces)

        self.assertTrue(ctrl.start())
        ctrl.pause()
        f1 = frames[-1]
        self.assertIn("V", f1.meter_readings[vm_ref])
        self.assertIn("A", f1.meter_readings[am_ref])
        self.assertIn(f1.meter_readings[lp_ref], {"0", "1"})
        self.assertGreater(len(scope.plot.series), 0)

        # Adjust potentiometer wiper live and verify voltmeter reading changes
        v_before = float(f1.meter_readings[vm_ref].split()[0])
        ctrl.adjust_potentiometer(pot_ref, -20)
        f2 = frames[-1]
        self.assertEqual(f2.pot_pcts[pot_ref], 30)
        v_after = float(f2.meter_readings[vm_ref].split()[0])
        self.assertNotAlmostEqual(v_before, v_after, delta=0.2)

        # Probe a specific wire
        ctrl.probe_wire(sheet.wires[0])
        self.assertEqual(len(scope.plot.series), 1)
        ctrl.stop()


class ReadyExamplesTests(unittest.TestCase):
    def test_new_schematic_examples_simulate_cleanly(self):
        for fn in (live_pot_meter_example, ne555_example, opamp_example, power_supply_example):
            sheet = fn()
            times, traces, _ = simulate(build_network({PRIMARY_SHEET: sheet}, {}), 0.006, 40)
            self.assertGreater(len(times), 10)
            self.assertGreater(len(traces), 0)

    def test_new_two_layer_pcb_examples_validate_without_shorts(self):
        for title, fn in EXTRA_PCB_EXAMPLES.items():
            proj = fn()
            board = load_board(proj.sections["pcb"])
            validate_board(board)
            self.assertEqual(board.layer_count, 2, title)
            shorts = [i for i in check_board(board) if i.rule == "short"]
            self.assertEqual(shorts, [], title)


if __name__ == "__main__":
    unittest.main()
