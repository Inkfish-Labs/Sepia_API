import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

from sepia import Flowchart, KINDS, Renderer as _Renderer


class FlowchartTests(unittest.TestCase):
    def chart(self):
        chart = Flowchart()
        chart.add_block("start", "start", "Start")
        chart.add_block("decision", "decision", "Is α ≤ 5?")
        chart.add_block("process", "process", "x² = ∑ n\nSecond paragraph")
        chart.add_block("end", "end", "End")
        chart.connect("start", "decision")
        chart.connect("decision", "process", "Yes & continue")
        chart.connect("decision", "end", "No < 0")
        chart.connect("process", "decision", "Repeat")
        chart.connect("process", "end")
        return chart

    def test_round_trip(self):
        chart = self.chart()
        chart.title = "Calculation α & β"
        chart.set_colors("process", "#aabbcc", "#ddeeff")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chart.json"
            chart.save(path)
            self.assertEqual(Flowchart.load(path).to_dict(), chart.to_dict())
            self.assertIn("α", path.read_text(encoding="utf-8"))

    def test_old_projects_and_invalid_titles(self):
        project = self.chart().to_dict()
        del project["title"]
        self.assertEqual(Flowchart.from_dict(project).title, "")
        project["title"] = 42
        with self.assertRaisesRegex(ValueError, "title"):
            Flowchart.from_dict(project)

    def test_title_in_svg_png_and_layout(self):
        chart = self.chart()
        untitled = _Renderer(chart)
        chart.title = "A long overview of α ≤ β & other calculation results"
        renderer = _Renderer(chart)
        self.assertGreater(len(renderer.title_lines), 1)
        self.assertGreater(renderer.row_bounds[0][0], untitled.row_bounds[0][0])
        self.assertTrue(all(renderer.title_font.getlength(line) <= 550
                            for line in renderer.title_lines))
        svg = ET.fromstring(renderer.svg())
        self.assertIn("α ≤ β &", "".join(svg.itertext()))
        image = renderer.image()
        title_area = image.getchannel("A").crop(
            (0, 0, image.width, int(renderer.row_bounds[0][0] - 25))
        )
        self.assertIsNotNone(title_area.getbbox())
        self.assertEqual(image.getpixel((0, 0))[3], 0)

    def test_rounded_shapes_and_horizontal_gradient_match_exports(self):
        chart = Flowchart()
        for kind in ("start", "process", "end"):
            chart.add_block(kind, kind, kind.title())
        chart.connect("start", "process")
        chart.connect("process", "end")
        chart.set_colors("process", "#112233", "#aabbcc")
        renderer = _Renderer(chart)
        svg = ET.fromstring(renderer.svg())
        ns = "{http://www.w3.org/2000/svg}"
        rects = svg.findall(f"{ns}rect")
        self.assertEqual([float(rect.get("rx")) for rect in rects], [40, 16, 40])
        gradient = svg.find(f"{ns}defs/{ns}linearGradient[@id='g1']")
        self.assertEqual((gradient.get("x2"), gradient.get("y2")), ("100%", "0%"))
        self.assertEqual([stop.get("stop-color") for stop in gradient], ["#112233", "#aabbcc"])
        image = renderer.image()
        x, y = renderer.positions["process"]
        x, y = int(x), int(y)
        self.assertEqual(image.getpixel((x, y))[3], 0)
        left = image.getpixel((x + 20, y + 20))
        right = image.getpixel((x + 220, y + 20))
        self.assertLess(left[0], right[0])
        self.assertEqual(left, image.getpixel((x + 20, y + 60)))
        x, y = map(int, renderer.positions["start"])
        self.assertEqual(image.getpixel((x, y))[3], 0)
        self.assertGreater(image.getpixel((x + 80, y + 1))[3], 0)

    def test_exports_are_transparent_and_svg_is_valid_xml(self):
        chart = self.chart()
        with tempfile.TemporaryDirectory() as directory:
            svg = Path(directory) / "chart.svg"
            png = Path(directory) / "chart.png"
            chart.export(svg)
            chart.export(png)
            root = ET.parse(svg).getroot()
            text = "".join(root.itertext())
            self.assertIn("α ≤ 5", text)
            self.assertIn("Yes & continue", text)
            self.assertIn("No < 0", text)
            self.assertEqual(len(root.findall(".//{http://www.w3.org/2000/svg}polyline")), 5)
            with Image.open(png) as image:
                self.assertEqual(image.mode, "RGBA")
                self.assertEqual(image.getpixel((0, 0))[3], 0)
                self.assertGreater(image.getchannel("A").getextrema()[1], 0)

    def test_all_block_types_render(self):
        chart = Flowchart()
        for kind in KINDS:
            chart.add_block(kind, kind, f"{kind}\nα ≤ 5")
        with tempfile.TemporaryDirectory() as directory:
            chart.export(Path(directory) / "all.png")
            chart.export(Path(directory) / "all.svg")
            ET.parse(Path(directory) / "all.svg")

    def test_invalid_inputs(self):
        chart = Flowchart()
        with self.assertRaises(ValueError):
            chart.export("unused.svg")
        chart.add_block("x", "process", "Text")
        for action in (
            lambda: chart.add_block("x", "process", "duplicate"),
            lambda: chart.add_block("y", "unknown", "text"),
            lambda: chart.add_block("y", "process", "  "),
            lambda: chart.connect("x", "missing"),
            lambda: chart.set_colors("process", "#invalid", "#ffffff"),
            lambda: chart.export("unused.jpg"),
            lambda: Flowchart.from_dict({"version": 1, "blocks": [], "connections": [], "colors": {"process": ["#fff"]}}),
        ):
            with self.assertRaises(ValueError):
                action()

    def test_routes_clear_rows_for_unequal_block_heights(self):
        chart = Flowchart()
        chart.add_block("a", "process", "Short")
        chart.add_block("b", "process", "Tall\n" * 10)
        chart.add_block("c", "process", "Next")
        chart.connect("a", "c")
        chart.connect("c", "a")
        renderer = _Renderer(chart)
        self.assertEqual(renderer.levels["a"], renderer.levels["b"])
        forward = renderer.routes[0][1]
        self.assertGreater(forward[1][1], renderer.row_bounds[0][1])
        backward = renderer.routes[1][1]
        self.assertLess(backward[-2][1], renderer.row_bounds[0][0])

    def test_long_connection_labels_wrap_without_clipping(self):
        chart = Flowchart()
        chart.add_block("a", "start", "Start")
        chart.add_block("b", "end", "End")
        chart.connect("a", "b", "A long label " * 20)
        renderer = _Renderer(chart)
        lines = renderer.routes[0][3].split("\n")
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(renderer.label_font.getlength(line) <= 180 for line in lines))
        self.assertGreaterEqual(renderer.gap_y, len(lines) * 18 + 60)
        renderer.image()
        ET.fromstring(renderer.svg())

    def test_simulation_joins_and_return_routes(self):
        chart = Flowchart()
        for id, kind in (
            ("start", "start"), ("diagnostics", "process"),
            ("record_check", "decision"), ("record", "input_output"),
            ("more_steps", "decision"), ("derivatives", "process"),
            ("end", "end"), ("method", "decision"),
            ("euler", "process"), ("rk2", "process"), ("rk4", "process"),
        ):
            chart.add_block(id, kind, id)
        for source, target, label in (
            ("start", "diagnostics", ""), ("diagnostics", "record_check", ""),
            ("record_check", "record", "Yes"), ("record_check", "more_steps", "No"),
            ("record", "more_steps", ""), ("more_steps", "derivatives", "Yes"),
            ("more_steps", "end", "No"), ("derivatives", "method", ""),
            ("method", "euler", "Euler"), ("method", "rk2", "RK2"),
            ("method", "rk4", "RK4"), ("euler", "diagnostics", ""),
            ("rk2", "diagnostics", ""), ("rk4", "diagnostics", ""),
        ):
            chart.connect(source, target, label)
        renderer = _Renderer(chart)
        self.assertLess(renderer.levels["record_check"], renderer.levels["record"])
        self.assertLess(renderer.levels["record"], renderer.levels["more_steps"])
        self.assertLess(renderer.levels["more_steps"], renderer.levels["derivatives"])
        by_edge = {(edge.source, edge.target): (points, label)
                   for edge, points, label, _ in renderer.routes}
        bypass, _ = by_edge["record_check", "more_steps"]
        decision_x, decision_y = renderer.positions["record_check"]
        decision_w, decision_h = renderer.sizes["record_check"]
        self.assertEqual(bypass[0], (decision_x + decision_w, decision_y + decision_h / 2))
        record_x, record_y = renderer.positions["record"]
        record_w, record_h = renderer.sizes["record"]
        for start, end in zip(bypass, bypass[1:]):
            if start[0] == end[0]:
                self.assertFalse(record_x < start[0] < record_x + record_w and
                                 min(start[1], end[1]) < record_y + record_h and
                                 max(start[1], end[1]) > record_y)
            else:
                self.assertFalse(record_y < start[1] < record_y + record_h and
                                 min(start[0], end[0]) < record_x + record_w and
                                 max(start[0], end[0]) > record_x)
        returns = [by_edge[source, "diagnostics"][0] for source in ("euler", "rk2", "rk4")]
        self.assertEqual(len({points[2][0] for points in returns}), 1)
        points, label = by_edge["method", "rk2"]
        self.assertGreater(label[0], points[0][0])

    def test_long_forward_edge_from_input_output_meets_slanted_side(self):
        chart = Flowchart()
        chart.add_block("a", "input_output", "Input")
        chart.add_block("b", "process", "Middle")
        chart.add_block("c", "process", "End")
        chart.connect("a", "b")
        chart.connect("b", "c")
        chart.connect("a", "c", "Skip")
        renderer = _Renderer(chart)
        points = renderer.routes[2][1]
        x, y = renderer.positions["a"]
        width, height = renderer.sizes["a"]
        self.assertEqual(points[0], (x + width - 12.5, y + height / 2))

    def test_connectors_are_compact_join_nodes(self):
        chart = Flowchart()
        chart.add_block("a", "process", "Left")
        chart.add_block("b", "process", "Right")
        chart.add_block("join", "connector", "1")
        chart.add_block("end", "end", "End")
        chart.connect("a", "join")
        chart.connect("b", "join")
        chart.connect("join", "end")
        renderer = _Renderer(chart)
        self.assertEqual(renderer.sizes["join"], (56, 56))
        self.assertLess(renderer.sizes["join"][0], renderer.BLOCK_WIDTH)
        self.assertGreater(renderer.levels["join"], renderer.levels["a"])
        self.assertGreater(renderer.levels["join"], renderer.levels["b"])

    def test_invalid_project_does_not_silently_load(self):
        with self.assertRaises(ValueError):
            Flowchart.from_dict({"version": 1, "blocks": [{"id": "x"}], "connections": []})
        with self.assertRaises(json.JSONDecodeError):
            json.loads("{")


if __name__ == "__main__":
    unittest.main()
