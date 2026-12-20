import base64
import importlib.util
import json
import struct
import unittest
import os
from dataclasses import replace
from pathlib import Path
import tempfile

from devre_atolyesi import project as project_file
from devre_atolyesi.pcb.autorouter import autoroute
from devre_atolyesi.pcb.example import hc00_pcb_example, sensor_pcb_example, uno_pcb_example
from devre_atolyesi.pcb.cam_reader import read_layers
from devre_atolyesi.pcb.fabrication import fabrication_files, write_fabrication
from devre_atolyesi.pcb.model import NetRule, check_board, load_board, net_rule, ratsnest, validate_board
from devre_atolyesi.preview3d.mesh import load_model
from devre_atolyesi.preview3d.view import BoardPreview
from devre_atolyesi.project import PRIMARY_SHEET, Project, erc_issues
from devre_atolyesi.schematic.demo import (
    firmware_button_pwm_example, mosfet_relay_example, pwm_example, rc_example, rectifier_example,
)
from devre_atolyesi.schematic.model import Endpoint, Schematic, Wire, WireTap, simplify_route, wire_points
from devre_atolyesi.schematic.network import build_network
from devre_atolyesi.schematic.simulation import simulate
from devre_atolyesi.preview3d.mesh import ModelInstance, decode_preview, encode_preview
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication


class SchematicRegressionTests(unittest.TestCase):
    def test_wire_route_simplifies_collinear_corners(self):
        sheet = Schematic()
        first = sheet.place("resistor", (0, 0))
        second = sheet.place("led", (160, 0))
        wire = Wire(Endpoint(first.ref, "1"), Endpoint(second.ref, "1"), ((32, 0), (64, 0)))
        self.assertEqual(simplify_route(wire_points((0, 0), (160, 0), wire.corners)), [(0, 0), (160, 0)])

    def test_project_save_load_preserves_all_pages(self):
        project = Project(pwm_example())
        project.sheets["Kontrol"] = Schematic()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.devre"
            project_file.save(path, project)
            loaded = project_file.load(path)
        self.assertEqual(list(loaded.pages()), [PRIMARY_SHEET, "Kontrol"])
        self.assertEqual(loaded.schematic.wires, project.schematic.wires)

    def test_demo_network_and_erc_are_buildable(self):
        pages = {"Ana Şema": pwm_example()}
        network = build_network(pages, {})
        self.assertTrue(network.nets)
        self.assertTrue(all(erc.rule for erc in erc_issues(pages, network)))

    def test_wire_tap_splits_the_wire_and_keeps_the_branch_connected(self):
        sheet = Schematic()
        first = sheet.place("resistor", (0, 0))
        second = sheet.place("resistor", (160, 0))
        third = sheet.place("led", (80, 80))
        original = Wire(Endpoint(first.ref, "1"), Endpoint(second.ref, "1"))
        sheet.connect(original)
        sheet.connect_route(WireTap(original, 0, (80, 0)), Endpoint(third.ref, "1"), ())
        self.assertEqual(len(sheet.junctions), 1)
        self.assertEqual(len(sheet.wires), 3)
        net = sheet.net_at(Endpoint(first.ref, "1"))
        self.assertIn(Endpoint(third.ref, "1"), net)

    def test_global_net_labels_join_two_pages_and_erc_reports_open_junction(self):
        first, second = Schematic(), Schematic()
        one = first.place("resistor", (0, 0))
        label_one = first.place("net_label", (64, 0), "DATA")
        first.connect(Wire(Endpoint(one.ref, "1"), Endpoint(label_one.ref, "1")))
        two = second.place("led", (0, 0))
        label_two = second.place("net_label", (64, 0), "DATA")
        second.connect(Wire(Endpoint(two.ref, "1"), Endpoint(label_two.ref, "1")))
        network = build_network({"Ana": first, "Alt": second}, {})
        self.assertIn(("Alt", Endpoint(two.ref, "1")), network.at("Ana", Endpoint(one.ref, "1")))
        first.junctions["#J9"] = (96, 0)
        first.wires.append(Wire(Endpoint("#J9", ""), Endpoint(one.ref, "2")))
        rules = {item.rule for item in erc_issues({"Ana": first, "Alt": second}, build_network({"Ana": first, "Alt": second}, {}))}
        self.assertIn("open_wire", rules)

    def test_erc_reports_an_unjoined_t_branch(self):
        sheet = Schematic()
        sheet.junctions.update({"#J1": (0, 0), "#J2": (160, 0), "#J3": (80, -80), "#J4": (80, 0)})
        sheet.wires.extend((
            Wire(Endpoint("#J1", ""), Endpoint("#J2", "")),
            Wire(Endpoint("#J3", ""), Endpoint("#J4", "")),
        ))
        rules = {item.rule for item in erc_issues({"Ana": sheet})}
        self.assertIn("unjoined_branch", rules)

    def test_scene_undo_redo_restores_component_edits(self):
        from devre_atolyesi.schematic.editor import SchematicScene
        scene = SchematicScene()
        sheet = Schematic()
        part = sheet.place("resistor", (0, 0))
        original_value = part.value
        scene.set_schematic(sheet)
        scene.change_value(scene.parts[part.ref], "4.7 kΩ")
        self.assertEqual(scene.schematic.components[part.ref].value, "4.7 kΩ")
        scene.history.undo()
        self.assertEqual(scene.schematic.components[part.ref].value, original_value)
        scene.history.redo()
        self.assertEqual(scene.schematic.components[part.ref].value, "4.7 kΩ")


class SimulationRegressionTests(unittest.TestCase):
    def test_reference_rc_circuit_has_expected_dc_and_settling(self):
        network = build_network(Project(rc_example()).pages(), {})
        times, traces, _ = simulate(network, .01, 100)
        output = next(trace for trace in traces if trace.name == "RC_OUT")
        self.assertAlmostEqual(output.samples[0], 0., delta=.1)
        self.assertGreater(output.samples[-1], 4.8)
        self.assertEqual(len(times), 101)
        self.assertTrue(all(-.01 <= value <= 5.01 for value in output.samples))

    def test_analog_examples_remain_finite_and_produce_expected_traces(self):
        for factory, duration in ((rectifier_example, .012), (mosfet_relay_example, .01)):
            with self.subTest(example=factory.__name__):
                network = build_network(Project(factory()).pages(), {})
                times, traces, _ = simulate(network, duration, 24)
                self.assertGreater(len(traces), 3)
                self.assertTrue(all(value == value and abs(value) < 1e12
                                    for trace in traces for value in trace.samples))
                self.assertEqual(len(times), 25)

    def test_firmware_and_display_fixture_runs(self):
        network = build_network(Project(firmware_button_pwm_example()).pages(), {})
        times, traces, displays = simulate(network, .012, 24)
        self.assertTrue(traces)
        self.assertTrue(displays)
        self.assertEqual(len(times), 25)

    def test_unsupported_unprogrammed_uno_explains_how_to_load_firmware(self):
        network = build_network(Project(pwm_example()).pages(), {})
        with self.assertRaisesRegex(ValueError, "FW A1.*FWHEX A1"):
            simulate(network, .01, 10)


class PcbRegressionTests(unittest.TestCase):
    def test_shipped_complete_pcb_examples_pass_drc(self):
        for factory in (uno_pcb_example, hc00_pcb_example, sensor_pcb_example):
            with self.subTest(example=factory.__name__):
                board = load_board(factory().sections["pcb"])
                self.assertEqual(check_board(board), [])

    def test_sensor_example_passes_board_checks_and_generates_fabrication_files(self):
        project = sensor_pcb_example()
        board = load_board(project.sections["pcb"])
        self.assertEqual(check_board(board), [])
        files = fabrication_files(board, network=build_network(project.pages(), {}))
        self.assertIn("kart-siniri.gko", files)
        self.assertTrue(any(name.endswith(".drl") for name in files))
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / "board.zip"
            write_fabrication(archive, board, network=build_network(project.pages(), {}))
            layers = read_layers([archive])
            self.assertGreaterEqual(len(layers), 4)
            self.assertTrue(any(layer.name.endswith("kart-siniri.gko") for layer in layers))

    def test_net_rule_prefix_classes_and_exact_override(self):
        board = load_board(sensor_pcb_example().sections["pcb"])
        board = replace(board, net_rules=(NetRule("*", .35, .25), NetRule("3V*", .6, .4), NetRule("3V3", .8, .5)))
        validate_board(board)
        self.assertEqual((net_rule(board, "GPIO4").width, net_rule(board, "GPIO4").clearance), (.35, .25))
        self.assertEqual((net_rule(board, "3V9").width, net_rule(board, "3V9").clearance), (.6, .4))
        self.assertEqual((net_rule(board, "3V3").width, net_rule(board, "3V3").clearance), (.8, .5))

    def test_autorouter_reports_consistent_connection_counts(self):
        project = hc00_pcb_example(routed=False)
        board = load_board(project.sections["pcb"])
        result = autoroute(board, seconds=.15, max_wires=2)
        self.assertGreaterEqual(result.completed, 0)
        self.assertGreaterEqual(result.remaining, 0)
        self.assertGreaterEqual(result.automatic_length_mm, 0)
        self.assertGreaterEqual(result.automatic_via_count, 0)
        self.assertEqual(result.remaining, len(ratsnest(result.board)))


class MeshImportRegressionTests(unittest.TestCase):
    def test_obj_ascii_stl_and_embedded_gltf(self):
        obj = b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n"
        stl = b"solid triangle\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid triangle\n"
        gltf = self._triangle_gltf()
        for name, payload in (("x.obj", obj), ("x.stl", stl), ("x.gltf", gltf)):
            with self.subTest(name=name):
                model = load_model(name, payload)
                self.assertEqual(len(model.faces), 1)
        points = load_model("x.gltf", gltf).faces[0]
        self.assertEqual(points, ((0., 0., 0.), (1., 0., 0.), (0., 0., 1.)))

    def test_gltf_node_translation_is_applied(self):
        document, binary = self._triangle_document()
        document["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(binary).decode("ascii")
        document["nodes"] = [{"mesh": 0, "translation": [2, 0, 0]}]
        document["scenes"] = [{"nodes": [0]}]
        document["scene"] = 0
        face = load_model("translated.gltf", json.dumps(document).encode()).faces[0]
        self.assertEqual(face[0], (2., 0., 0.))

    def test_glb_triangle(self):
        gltf, binary = self._triangle_document()
        json_chunk = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
        json_chunk += b" " * ((-len(json_chunk)) % 4)
        binary += b"\0" * ((-len(binary)) % 4)
        chunks = struct.pack("<II", len(json_chunk), 0x4E4F534A) + json_chunk
        chunks += struct.pack("<II", len(binary), 0x004E4942) + binary
        payload = struct.pack("<4sII", b"glTF", 2, 12 + len(chunks)) + chunks
        self.assertEqual(len(load_model("triangle.glb", payload).faces), 1)

    def test_external_gltf_buffer_is_embedded_for_project_portability(self):
        document, binary = self._triangle_document()
        document["buffers"][0]["uri"] = "mesh.bin"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "mesh.bin").write_bytes(binary)
            payload = json.dumps(document).encode("utf-8")
            asset = load_model("mesh.gltf", payload, source_dir=root)
        self.assertNotIn(b"mesh.bin", asset.source)
        restored = decode_preview(encode_preview({"U1": ModelInstance(asset)}))["U1"].asset
        self.assertEqual(len(restored.faces), 1)

    def test_gltf_external_buffer_cannot_escape_its_folder(self):
        document, _ = self._triangle_document()
        document["buffers"][0]["uri"] = "../outside.bin"
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "dışına çıkamaz"):
                load_model("unsafe.gltf", json.dumps(document).encode(), source_dir=folder)

    @unittest.skipUnless(importlib.util.find_spec("OCP"), "Optional OpenCascade dependency is not installed")
    def test_step_box_is_tessellated_and_serializes_without_cad_dependency(self):
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "box.step"
            writer = STEPControl_Writer()
            self.assertEqual(writer.Transfer(BRepPrimAPI_MakeBox(1., 2., 3.).Shape(), STEPControl_AsIs), IFSelect_RetDone)
            self.assertEqual(writer.Write(str(path)), IFSelect_RetDone)
            asset = load_model(path.name, path.read_bytes())
        self.assertGreater(len(asset.faces), 10)
        project_payload = encode_preview({"U1": ModelInstance(asset)})
        restored = decode_preview(project_payload)["U1"].asset
        self.assertEqual(restored.faces, asset.faces)

    @staticmethod
    def _triangle_document():
        binary = struct.pack("<9f3H", 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1, 2)
        document = {
            "asset": {"version": "2.0"},
            "buffers": [{"byteLength": len(binary)}],
            "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 36},
                            {"buffer": 0, "byteOffset": 36, "byteLength": 6}],
            "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
                          {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        }
        return document, binary

    @classmethod
    def _triangle_gltf(cls):
        document, binary = cls._triangle_document()
        document["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(binary).decode("ascii")
        return json.dumps(document).encode("utf-8")


class PreviewInteractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def test_clicking_a_3d_component_selects_its_model_slot(self):
        board = load_board(uno_pcb_example().sections["pcb"])
        preview = BoardPreview()
        preview.resize(950, 700)
        preview.set_board(board)
        preview.show()
        self.app.processEvents()
        part = board.parts[0]
        position = preview.canvas.projection().point((part.x, part.y, part.footprint.body_height))
        QTest.mouseClick(preview.canvas, Qt.MouseButton.LeftButton, pos=position.toPoint())
        self.app.processEvents()
        self.assertEqual(preview.part_picker.currentData(), part.id)
        preview.close()

    def test_zoom_keeps_the_point_under_the_cursor_in_place(self):
        board = load_board(uno_pcb_example().sections["pcb"])
        preview = BoardPreview()
        preview.resize(950, 700)
        preview.set_board(board)
        preview.show()
        self.app.processEvents()
        part = board.parts[0]
        point = (part.x, part.y, part.footprint.body_height)
        before = preview.canvas.projection().point(point)
        preview.canvas.zoom_at(1.5, before)
        after = preview.canvas.projection().point(point)
        self.assertLess((after - before).manhattanLength(), .01)
        preview.close()


if __name__ == "__main__":
    unittest.main()
