"""The generated pipeline must be loadable, connected, and honestly labelled.

CellProfiler loads a pipeline positionally:

    for v, value in zip(self.settings(), setting_values): v.value = value

so what has to be right is order, count and variable_revision_number, and a
short block is safe because zip stops at the shorter sequence. These tests
check exactly those properties, plus that nothing was invented.
"""

import os
import unittest

from cpsharpen import lint, pipeline_graph, scaffold

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGINS = os.path.join(ROOT, "plugins")


class TestGeneratedSettingsTable(unittest.TestCase):
    """The table is derived from CellProfiler source; check what it claims."""

    def test_every_module_in_the_protocol_is_present(self):
        table = scaffold.settings_table()
        for name in scaffold.PIPELINE:
            if name == "SHARPENING":
                continue
            self.assertIn(name, table)

    def test_revision_numbers_match_cellprofiler_4_2_7(self):
        table = scaffold.settings_table()
        expected = {"Images": 2, "Metadata": 6, "NamesAndTypes": 8, "Groups": 2,
                    "ColorToGray": 4, "GaussianFilter": 1, "EnhanceEdges": 2,
                    "IdentifyPrimaryObjects": 15, "MeasureObjectSizeShape": 3,
                    "ExportToSpreadsheet": 13}
        for name, revision in expected.items():
            self.assertEqual(table[name]["variable_revision_number"], revision,
                             "%s revision drifted" % name)

    def test_identifyprimaryobjects_includes_its_embedded_threshold(self):
        """settings() is super() + 14 own + 1 + Threshold.settings()[2:]."""
        entry = scaffold.settings_table()["IdentifyPrimaryObjects"]
        self.assertEqual(entry["count"], 34)
        labels = [s["label"] for s in entry["settings"]]
        self.assertIn("Threshold correction factor", labels)
        self.assertIn("Thresholding method", labels)

    def test_renamed_inherited_labels_win(self):
        entry = scaffold.settings_table()["IdentifyPrimaryObjects"]
        self.assertEqual(entry["settings"][1]["label"],
                         "Name the primary objects to be identified")


class TestGeneratedPipeline(unittest.TestCase):
    def setUp(self):
        self.text, self.report = scaffold.build()

    def test_header_module_count_matches_the_body(self):
        _header, blocks = pipeline_graph.parse(self.text)
        declared = [line for line in self.text.splitlines()
                    if line.startswith("ModuleCount:")][0]
        self.assertEqual(int(declared.split(":")[1]), len(blocks))

    def test_module_numbers_are_consecutive_from_one(self):
        _header, blocks = pipeline_graph.parse(self.text)
        self.assertEqual([b.num for b in blocks],
                         list(range(1, len(blocks) + 1)))

    def test_the_module_sequence_matches_the_paper(self):
        _header, blocks = pipeline_graph.parse(self.text)
        self.assertEqual([b.name for b in blocks],
                         ["Images", "Metadata", "NamesAndTypes", "Groups",
                          "ColorToGray", "Sharpen", "GaussianFilter",
                          "EnhanceEdges", "IdentifyPrimaryObjects",
                          "MeasureObjectSizeShape", "ExportToSpreadsheet"])

    def test_no_block_declares_more_settings_than_the_module_has(self):
        """Extra values would be assigned to settings that do not exist."""
        table = scaffold.settings_table()
        _header, blocks = pipeline_graph.parse(self.text)
        for block in blocks:
            if block.name == "Sharpen":
                continue
            self.assertLessEqual(len(block.settings),
                                 table[block.name]["count"],
                                 "%s writes more settings than it has"
                                 % block.name)

    def test_the_dataflow_is_fully_connected(self):
        nodes = pipeline_graph.build(self.text, plugins_dir=PLUGINS)
        result = pipeline_graph.analyse(nodes)
        self.assertEqual(result["undefined_inputs"], [])
        self.assertEqual(result["forward_references"], [])
        self.assertEqual(result["shadowed_outputs"], [])

    def test_it_lints_without_blockers(self):
        blockers = [f for f in lint.lint(self.text, plugins_dir=PLUGINS)
                    if f.severity == lint.BLOCKER]
        self.assertEqual(blockers, [], [f.message for f in blockers])

    def test_every_value_the_paper_states_is_present(self):
        for fragment in ("Name to assign these images:OrigColor",
                         "Conversion method:Combine",
                         "Sigma:2",
                         "Select an edge-finding method:Sobel",
                         "Typical diameter of objects, in pixel units (Min,Max):250,3000",
                         "Threshold correction factor:0.7",
                         "Thresholding method:Minimum Cross-Entropy",
                         "Threshold smoothing scale:0",
                         "Name the primary objects to be identified:Spheroids"):
            self.assertIn(fragment, self.text, "missing: %s" % fragment)

    def test_the_imagej_variant_omits_the_native_module(self):
        text, _report = scaffold.build(sharpening="imagej")
        self.assertNotIn("Sharpen:[module_num", text)


class TestProvenance(unittest.TestCase):
    """Nothing may be invented. Every setting is either stated or defaulted."""

    def setUp(self):
        self.text, self.report = scaffold.build()

    def test_every_paper_value_carries_its_justification(self):
        for module, values in scaffold.PAPER_VALUES.items():
            for label, (value, reason) in values.items():
                self.assertTrue(reason, "%s / %s has no stated source"
                                % (module, label))

    def test_the_report_names_every_defaulted_setting(self):
        text = scaffold.format_report(self.report)
        for entry in self.report:
            for label in entry["defaulted"]:
                self.assertIn(label[:40], text)

    def test_the_report_says_it_is_a_reconstruction(self):
        text = scaffold.format_report(self.report)
        self.assertIn("reconstructed", text)
        self.assertIn("published no .cppipe", text)

    def test_the_file_itself_says_it_is_generated(self):
        self.assertIn("Generated by cpsharpen scaffold", self.text)


if __name__ == "__main__":
    unittest.main()
