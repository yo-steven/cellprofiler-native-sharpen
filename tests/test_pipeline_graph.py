"""The dataflow graph is only useful if it matches CellProfiler's real I/O."""

import os
import unittest

from cpsharpen import pipeline_graph as graph

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOOD = os.path.join(ROOT, "examples", "demo_pipeline_with_hazards.cppipe")
BROKEN = os.path.join(ROOT, "examples", "demo_pipeline_broken_graph.cppipe")


def read(path):
    with open(path) as handle:
        return handle.read()


class TestGeneratedMap(unittest.TestCase):
    """The map is generated from CellProfiler source; spot-check what it says."""

    def test_map_covers_every_module_in_the_published_pipeline(self):
        table = graph.module_io_table()["modules"]
        for name in ("ColorToGray", "RunImageJMacro", "GaussianFilter",
                     "EnhanceEdges", "IdentifyPrimaryObjects",
                     "MeasureObjectSizeShape", "NamesAndTypes"):
            self.assertIn(name, table)

    def test_inherited_io_is_resolved(self):
        """GaussianFilter declares no settings of its own; it extends ImageProcessing."""
        entry = graph.module_io_table()["modules"]["GaussianFilter"]
        self.assertEqual(entry["consumes_image"], ["Select the input image"])
        self.assertEqual(entry["produces_image"], ["Name the output image"])

    def test_renamed_inherited_setting_is_resolved(self):
        """IdentifyPrimaryObjects does self.y_name.text = "Name the primary ..."."""
        entry = graph.module_io_table()["modules"]["IdentifyPrimaryObjects"]
        self.assertEqual(entry["produces_objects"],
                         ["Name the primary objects to be identified"])
        self.assertEqual(entry["produces_image"], [])

    def test_runimagejmacro_io_matches_its_real_labels(self):
        entry = graph.module_io_table()["modules"]["RunImageJMacro"]
        self.assertIn("Select an image to send to your macro",
                      entry["consumes_image"])
        self.assertIn("What should CellProfiler call the loaded image?",
                      entry["produces_image"])

    def test_roster_holds_the_stock_module_names(self):
        roster = graph.known_module_names()
        for name in ("Smooth", "ImageMath", "Threshold", "ExportToSpreadsheet",
                     "Images", "Metadata", "Groups"):
            self.assertIn(name, roster)
        self.assertNotIn("Sharpen", roster,
                         "the plugin must not be mistaken for a stock module")


class TestNameParsing(unittest.TestCase):
    def test_pipe_separated_selections_split(self):
        self.assertEqual(graph.split_names("A|B|C"), ["A", "B", "C"])

    def test_escaped_pipes_split(self):
        self.assertEqual(graph.split_names(r"A\|B"), ["A", "B"])

    def test_directory_settings_yield_no_names(self):
        self.assertEqual(graph.split_names(r"Elsewhere...|C:\Fiji.app"), [])
        self.assertEqual(graph.split_names("Default Output Folder"),
                         ["Default Output Folder"])

    def test_placeholders_are_not_names(self):
        for placeholder in ("None", "", "Do not use", "Leave blank"):
            self.assertEqual(graph.split_names(placeholder), [])


class TestGraphOnGoodPipeline(unittest.TestCase):
    def setUp(self):
        self.nodes = graph.build(read(GOOD))

    def test_every_module_is_recognised(self):
        unknown = [n["module"].name for n in self.nodes if not n["known"]]
        self.assertEqual(unknown, [])

    def test_the_chain_is_connected(self):
        result = graph.analyse(self.nodes)
        self.assertEqual(result["undefined_inputs"], [])
        self.assertEqual(result["forward_references"], [])
        self.assertEqual(result["shadowed_outputs"], [])
        self.assertEqual(result["unused_outputs"], [])

    def test_namesandtypes_is_the_source_of_the_first_image(self):
        first = [n for n in self.nodes if n["module"].name == "NamesAndTypes"][0]
        self.assertIn(("image", "OrigColor"), first["produces"])


class TestGraphOnBrokenPipeline(unittest.TestCase):
    def setUp(self):
        self.result = graph.analyse(graph.build(read(BROKEN)))

    def test_finds_the_misspelled_input(self):
        names = [i["name"] for i in self.result["undefined_inputs"]]
        self.assertEqual(names, ["Blured"])

    def test_finds_the_duplicated_output_name(self):
        shadowed = self.result["shadowed_outputs"]
        self.assertEqual(len(shadowed), 1)
        self.assertEqual(shadowed[0]["name"], "Gray")
        self.assertEqual([m.num for m in shadowed[0]["modules"]], [5, 10])

    def test_finds_the_output_nothing_reads(self):
        unused = [i["name"] for i in self.result["unused_outputs"]]
        self.assertIn("Blurred", unused)


class TestForwardReference(unittest.TestCase):
    def test_consuming_before_producing_is_caught(self):
        text = read(GOOD)
        # Swap GaussianFilter (7) above RunImageJMacro (6): it then reads
        # Sharpened before the module that makes it has run.
        blocks = text.split("\n\n")
        order = {i: b for i, b in enumerate(blocks)}
        gaussian = [i for i, b in order.items()
                    if b.startswith("GaussianFilter:")][0]
        macro = [i for i, b in order.items()
                 if b.startswith("RunImageJMacro:")][0]
        blocks[gaussian], blocks[macro] = blocks[macro], blocks[gaussian]
        result = graph.analyse(graph.build("\n\n".join(blocks)))
        names = [i["name"] for i in result["forward_references"]]
        self.assertIn("Sharpened", names)


if __name__ == "__main__":
    unittest.main()
