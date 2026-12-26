import os
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from devre_atolyesi.outputs import write_supplier_bom_csv
from devre_atolyesi.pcb.footprints import FOOTPRINTS
from devre_atolyesi.pcb.model import Board, DifferentialPair, Net, PadRef, PlacedPart, Track, board_bytes, load_board
from devre_atolyesi.pcb.panelize import panelize_board, write_manufacturer_pack
from devre_atolyesi.pcb.pcb_pro_ops import apply_teardrops, live_drag_issues
from devre_atolyesi.pcb.length_tuning import tune_pair
from devre_atolyesi.project import Project
from devre_atolyesi.schematic.favorites import load_favorites, toggle_favorite
from devre_atolyesi.schematic.firmware import collect_serial_logs
from devre_atolyesi.schematic.library import SYMBOLS
from devre_atolyesi.schematic.model import Endpoint, Note, Schematic
from devre_atolyesi.schematic.network import build_network
from devre_atolyesi.schematic.quick_add import QuickAddDialog
from devre_atolyesi.schematic.sim_power import evaluate_component_power
from devre_atolyesi.schematic.sim_sweep import run_parametric_sweep
from devre_atolyesi.schematic.simulation import simulate
from devre_atolyesi.schematic.spice_export import export_spice_netlist


class TestProRoadmapFeatures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_power_overload_parametric_sweep_and_spice_export(self):
        sheet = Schematic()
        vcc = sheet.place("vcc", (0, -80))
        vcc.value = "12V"
        r1 = sheet.place("resistor", (0, 0))
        r1.value = "100 Ω 1/4W"
        led = sheet.place("led", (0, 80))
        gnd = sheet.place("ground", (0, 160))
        sheet.connect_route(Endpoint(vcc.ref, "1"), Endpoint(r1.ref, "1"), ())
        sheet.connect_route(Endpoint(r1.ref, "2"), Endpoint(led.ref, "1"), ())
        sheet.connect_route(Endpoint(led.ref, "2"), Endpoint(gnd.ref, "1"), ())

        network = build_network(Project(sheet).pages(), {})
        _, traces, _ = simulate(network, 0.005, 5)
        power_mw, alerts = evaluate_component_power(network, (), traces)
        self.assertGreater(power_mw[r1.ref], 250.0)
        self.assertIn(r1.ref, alerts)
        self.assertIn(led.ref, alerts)

        times, swept = run_parametric_sweep(network, r1.ref, ["1k", "4.7k", "10k"], 0.005, 5)
        self.assertEqual(len(times), 6)
        self.assertEqual(len(swept), 3)
        self.assertIn("[R1=1k]", swept[0].name)

        cir = export_spice_netlist(network, title="LED Test")
        self.assertIn("VRAIL1", cir)
        self.assertIn("RR1", cir)
        self.assertIn(".tran", cir)
        self.assertIn(".end", cir)

    def test_multi_mcu_fw_and_virtual_serial_monitor(self):
        sheet = Schematic()
        mcu = sheet.place("stm32f401ccu6", (0, 0))
        gnd = sheet.place("ground", (-200, 120))
        r = sheet.place("resistor", (200, 0))
        r.value = "1 kΩ"
        sheet.connect_route(Endpoint(mcu.ref, "2"), Endpoint(gnd.ref, "1"), ())
        sheet.connect_route(Endpoint(mcu.ref, "49"), Endpoint(gnd.ref, "1"), ())
        sheet.connect_route(Endpoint(mcu.ref, "14"), Endpoint(r.ref, "1"), ())
        sheet.connect_route(Endpoint(r.ref, "2"), Endpoint(gnd.ref, "1"), ())
        sheet.notes["#N1"] = Note((0, 260), (
            f"FW {mcu.ref}\n"
            "Serial.begin(115200)\n"
            "pinMode(PA5, OUTPUT)\n"
            "digitalWrite(PA5, HIGH)\n"
            'Serial.println("STM32 OK")\n'
        ))
        network = build_network(Project(sheet).pages(), {})
        _, traces, _ = simulate(network, 0.005, 10)
        self.assertTrue(any(t.unit == "V" and max(t.samples) > 4.0 for t in traces))
        logs = collect_serial_logs(network)
        self.assertEqual(len(logs), 1)
        self.assertIn("STM32 OK", logs[0][2])

    def test_pcb_teardrops_live_drc_meander_panelize_and_jlcpcb_pack(self):
        r1 = PlacedPart("r1", "R1", "1k", FOOTPRINTS["smd_r_0805"], 10.0, 10.0)
        r2 = PlacedPart("r2", "R2", "1k", FOOTPRINTS["smd_r_0805"], 30.0, 10.0)
        board = Board(
            width=45.0, height=25.0, layer_count=2,
            parts=(r1, r2),
            nets=(Net("SIG", (PadRef("r1", "2"), PadRef("r2", "1"))),),
            tracks=(Track("SIG", "F.Cu", 0.25, ((11.0, 10.0), (29.0, 10.0))),),
        )
        with_td, added = apply_teardrops(board)
        self.assertGreater(added, 0)
        _, added_again = apply_teardrops(with_td)
        self.assertEqual(added_again, 0)

        # Live drag overlap detection
        bad = Board(
            width=45.0, height=25.0, layer_count=2,
            parts=(r1, PlacedPart("r2", "R2", "1k", FOOTPRINTS["smd_r_0805"], 10.2, 10.0)),
        )
        self.assertGreater(len(live_drag_issues(bad)), 0)

        # Multi-wave serpentine tuning
        from devre_atolyesi.pcb.model import pad_position
        p1 = PlacedPart("j1", "J1", "2x1", FOOTPRINTS["hdr_1x2"], 8.0, 10.0)
        p2 = PlacedPart("j2", "J2", "2x1", FOOTPRINTS["hdr_1x2"], 38.0, 10.0)
        a1, a2 = pad_position(p1, p1.footprint.pads[0]), pad_position(p2, p2.footprint.pads[0])
        b1, b2 = pad_position(p1, p1.footprint.pads[1]), pad_position(p2, p2.footprint.pads[1])
        diff_board = Board(
            width=48.0, height=25.0, layer_count=2, parts=(p1, p2),
            nets=(
                Net("USB_DP", (PadRef("j1", "1"), PadRef("j2", "1"))),
                Net("USB_DN", (PadRef("j1", "2"), PadRef("j2", "2"))),
            ),
            tracks=(
                Track("USB_DP", "F.Cu", 0.25, (a1, a2)),
                Track("USB_DN", "F.Cu", 0.25, (b1, (23.0, b1[1] + 3.0), b2)),
            ),
            differential_pairs=(DifferentialPair("USB_DP", "USB_DN", 0.2, 0.2, 0.0),),
        )
        tuned = tune_pair(diff_board, diff_board.differential_pairs[0])
        self.assertGreater(len(tuned.tracks[0].points), 2)

        # Panelize V-Cut & Mouse-Bites + JLCPCB Pack
        panel_v = panelize_board(board, cols=2, rows=2, spacing=2.0, method="vcut")
        self.assertEqual(panel_v.layer_count, 2)
        self.assertEqual(len(panel_v.parts), 8)
        loaded = load_board(board_bytes(panel_v))
        self.assertEqual(len(loaded.parts), 8)

        panel_mb = panelize_board(board, cols=2, rows=1, spacing=2.0, method="mousebites")
        self.assertEqual(len(panel_mb.holes), 5)

        with tempfile.TemporaryDirectory() as tmp:
            zpath = Path(tmp) / "jlc-panel.zip"
            info = write_manufacturer_pack(zpath, board, vendor="jlcpcb", cols=2, rows=2)
            self.assertEqual(info["parts"], 8)
            with ZipFile(zpath) as zf:
                names = set(zf.namelist())
                self.assertIn("jlcpcb-bom.csv", names)
                self.assertIn("jlcpcb-cpl.csv", names)
                self.assertIn("ust-bakir.gtl", names)
                self.assertIn("alt-bakir.gbl", names)

    def test_favorites_quick_add_and_supplier_bom(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            favs = toggle_favorite(folder, "resistor")
            self.assertEqual(favs, ["resistor"])
            self.assertEqual(load_favorites(folder), ["resistor"])

            class _Parent:
                data_folder = folder
            dlg = QuickAddDialog(None, SYMBOLS)
            dlg.data_folder = folder
            dlg.favorites = load_favorites(folder)
            dlg._populate()
            self.assertTrue(dlg.listing.item(0).text().startswith("★ "))
            dlg.fav_only.setChecked(True)
            self.assertEqual(dlg.listing.count(), 1)
            dlg.close()

            sheet = Schematic()
            r1 = sheet.place("resistor", (0, 0))
            r1.part_number = "C25804"
            bom_path = folder / "supplier.csv"
            write_supplier_bom_csv(bom_path, {"Ana Sayfa": sheet}, footprints={r1.ref: "SMD Direnç 0805"})
            content = bom_path.read_text(encoding="utf-8-sig")
            self.assertIn("C25804", content)
            self.assertIn("SMD Direnç 0805", content)


if __name__ == "__main__":
    unittest.main()
