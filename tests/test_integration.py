"""End to end over the shipped example: lint finds it, patch fixes it.

These run the real commands over the real example file, so they catch the
class of bug unit tests miss: a fixture, a setting label, or a command's
plumbing drifting away from CellProfiler's actual .cppipe format.
"""

import os
import unittest

from cpsharpen import lint
from cpsharpen.patch_pipeline import patch, PipelineParseError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLE = os.path.join(ROOT, "examples", "demo_pipeline_with_hazards.cppipe")


def read_example():
    with open(EXAMPLE) as handle:
        return handle.read()


class TestExampleIsRealistic(unittest.TestCase):
    """The example must use CellProfiler's actual setting labels, not invented ones."""

    def test_example_file_exists(self):
        self.assertTrue(os.path.exists(EXAMPLE))

    def test_runimagejmacro_block_uses_real_setting_labels(self):
        text = read_example()
        for label in ("Executable directory", "Executable", "Macro directory",
                      "Macro", "Select an image to send to your macro",
                      "What should this image temporarily saved as?",
                      "What is the image filename CellProfiler should load?",
                      "What should CellProfiler call the loaded image?"):
            self.assertIn("    %s:" % label, text,
                          "example is missing the real label %r" % label)

    def test_example_is_labelled_as_synthetic(self):
        """It must never be mistaken for the lab's own pipeline."""
        self.assertIn("NOT the Simmons lab pipeline", read_example())


class TestLintThenPatch(unittest.TestCase):
    def test_lint_finds_every_hardcoded_fiji_path(self):
        """Both the executable and the macro directory are machine-specific."""
        blockers = [f for f in lint.lint(read_example())
                    if f.severity == lint.BLOCKER]
        self.assertEqual(len(blockers), 2)
        settings = sorted(f.message.split("in ")[1].split(":")[0] for f in blockers)
        self.assertEqual(settings, ["'Executable directory'", "'Macro directory'"])
        for finding in blockers:
            self.assertIn("Fiji.app", finding.message)

    def test_patch_removes_every_blocker(self):
        patched, info = patch(read_example())
        self.assertEqual(info["modules_changed"], 1)
        plugins = os.path.join(ROOT, "plugins")
        blockers = [f for f in lint.lint(patched, plugins_dir=plugins)
                    if f.severity == lint.BLOCKER]
        self.assertEqual(blockers, [],
                         "patching should remove the hardcoded path hazard")

    def test_the_patched_pipeline_is_fully_connected(self):
        """With the plugin's I/O readable, the dataflow has no gaps."""
        from cpsharpen import pipeline_graph
        patched, _info = patch(read_example())
        nodes = pipeline_graph.build(patched,
                                     plugins_dir=os.path.join(ROOT, "plugins"))
        result = pipeline_graph.analyse(nodes)
        self.assertEqual(result["undefined_inputs"], [])
        self.assertEqual(result["shadowed_outputs"], [])

    def test_without_plugins_dir_the_gap_is_a_hazard_not_a_blocker(self):
        """An unreadable module upstream makes a missing name unproven, not wrong."""
        patched, _info = patch(read_example())
        findings = lint.lint(patched)
        undefined = [f for f in findings if f.rule == "undefined-input"]
        self.assertTrue(undefined)
        self.assertEqual(undefined[0].severity, lint.HAZARD)

    def test_patch_carries_the_image_names_across(self):
        _patched, info = patch(read_example())
        self.assertEqual(info["input_image"], "Gray")
        self.assertEqual(info["output_image"], "Sharpened")

    def test_patch_leaves_every_other_module_byte_identical(self):
        patched, _info = patch(read_example())
        original = read_example()
        for module in ("ColorToGray", "GaussianFilter", "EnhanceEdges",
                       "IdentifyPrimaryObjects", "MeasureObjectSizeShape",
                       "ExportToSpreadsheet"):
            before = _block(original, module)
            after = _block(patched, module)
            self.assertEqual(before, after, "%s changed" % module)

    def test_patch_preserves_the_header(self):
        patched, _info = patch(read_example())
        self.assertEqual(read_example().split("\n\n")[0],
                         patched.split("\n\n")[0])

    def test_patch_refuses_a_pipeline_with_no_macro_step(self):
        patched, _info = patch(read_example())
        with self.assertRaises(PipelineParseError):
            patch(patched)


def _block(text, module_name):
    """Return the lines of one module block, header included."""
    out, collecting = [], False
    for line in text.splitlines():
        if line.startswith(module_name + ":[module_num:"):
            collecting = True
            out.append(line)
            continue
        if collecting:
            if line and not line.startswith(" ") and ":[module_num:" in line:
                break
            out.append(line)
    return out


if __name__ == "__main__":
    unittest.main()
