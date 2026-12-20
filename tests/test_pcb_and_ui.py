import os
import unittest
from dataclasses import replace

from PySide6.QtWidgets import QApplication, QComboBox

from devre_atolyesi.pcb.example import dense_pcb_example, hc00_pcb_example, sensor_pcb_example, uno_pcb_example
from devre_atolyesi.pcb.fabrication import fabrication_files
from devre_atolyesi.pcb.model import (
    Board, CopperPour, Keepout, Track, check_board, copper_layers, load_board, validate_board,
)
from devre_atolyesi.pcb.settings_dialog import BoardSettingsDialog
from devre_atolyesi.schematic.network import build_network
from devre_atolyesi.window import MainWindow


class TwoLayerPcbTests(unittest.TestCase):
    def test_copper_layers_always_two_layers(self):
        self.assertEqual(copper_layers(Board()), ("F.Cu", "B.Cu"))

    def test_four_layer_board_and_inner_layers_rejected(self):
        board = load_board(sensor_pcb_example().sections["pcb"])
        with self.assertRaisesRegex(ValueError, "2 bakır katman"):
            validate_board(replace(board, layer_count=4))
        with self.assertRaises(ValueError):
            validate_board(replace(board, tracks=(*board.tracks, Track("3V3", "In1.Cu", .25, ((1., 1.), (2., 2.))))))
        with self.assertRaises(ValueError):
            validate_board(replace(board, pours=(*board.pours, CopperPour("3V3", "In2.Cu", board.outline))))
        with self.assertRaises(ValueError):
            validate_board(replace(board, keepouts=(Keepout(((1., 1.), (4., 1.), (4., 4.), (1., 4.)), ("In1.Cu",)),)))

    def test_fabrication_outputs_only_two_copper_layers(self):
        project = sensor_pcb_example()
        board = load_board(project.sections["pcb"])
        files = fabrication_files(board, network=build_network(project.pages(), {}))
        self.assertIn("ust-bakir.gtl", files)
        self.assertIn("alt-bakir.gbl", files)
        self.assertFalse(any(name.endswith((".g2", ".g3", ".gt1", ".gt2")) for name in files))

    def test_dense_pcb_example_validates_without_hard_violations(self):
        board = load_board(dense_pcb_example().sections["pcb"])
        hard = [v for v in check_board(board) if v.rule != "unrouted"]
        self.assertEqual(hard, [])
        for factory in (uno_pcb_example, hc00_pcb_example, sensor_pcb_example):
            self.assertEqual(check_board(load_board(factory().sections["pcb"])), [])


class MainWindowSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def test_main_window_tabs_and_board_settings_dialog(self):
        window = MainWindow()
        try:
            self.assertEqual(window.tabs.count(), 3)
            window.open_pcb_example("NTC · SMD sensör kartı", sensor_pcb_example)
            for idx in range(3):
                window.tabs.setCurrentIndex(idx)
                self.app.processEvents()
            dialog = BoardSettingsDialog(window, window.pcb.board)
            self.assertFalse(hasattr(dialog, "layer_count"))
            self.assertEqual(dialog.findChildren(QComboBox, ""), [c for c in dialog.findChildren(QComboBox) if c.accessibleName() == "Net yol uzunlukları"])
            dialog.accept()
            self.assertEqual(dialog.result_board.layer_count, 2)
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
