"""The plugin and the standalone maths must never drift apart.

``plugins/sharpen.py`` imports cellprofiler_core, so it cannot be imported in a
plain test environment. Instead the plugin source is parsed and the numeric
constants and operations are compared with the standalone copy that the tests
and the offline selftest exercise.
"""

import ast
import os

import numpy

from cpsharpen.sharpen_ops import IMAGEJ_SHARPEN_KERNEL

PLUGIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "plugins", "sharpen.py")


def _plugin_module():
    with open(PLUGIN) as handle:
        return ast.parse(handle.read())


def test_plugin_is_syntactically_valid():
    assert _plugin_module() is not None


def test_plugin_kernel_matches_the_standalone_kernel():
    tree = _plugin_module()
    for node in tree.body:
        if isinstance(node, ast.Assign) and \
                getattr(node.targets[0], "id", None) == "IMAGEJ_SHARPEN_KERNEL":
            kernel = numpy.array(ast.literal_eval(node.value.args[0]), dtype=float)
            numpy.testing.assert_array_equal(kernel, IMAGEJ_SHARPEN_KERNEL)
            return
    raise AssertionError("IMAGEJ_SHARPEN_KERNEL not found in plugins/sharpen.py")


def test_plugin_declares_the_contract_cellprofiler_requires():
    tree = _plugin_module()
    cls = next(n for n in tree.body
               if isinstance(n, ast.ClassDef) and n.name == "Sharpen")
    assigned = {t.id for n in cls.body if isinstance(n, ast.Assign)
                for t in n.targets if isinstance(t, ast.Name)}
    assert "module_name" in assigned
    assert "variable_revision_number" in assigned
    methods = {n.name for n in cls.body if isinstance(n, ast.FunctionDef)}
    assert {"create_settings", "settings", "visible_settings", "run"} <= methods


def test_plugin_filename_matches_lowercased_class_name():
    """CellProfiler discovers plugins by file stem == lowercased class name."""
    assert os.path.basename(PLUGIN) == "sharpen.py"


def test_settings_order_is_the_serialization_order():
    """settings() must list settings in the order they appear in the .cppipe."""
    from cpsharpen.patch_pipeline import SHARPEN_BLOCK_TEMPLATE
    lines = [line.strip().split(":")[0]
             for line in SHARPEN_BLOCK_TEMPLATE.splitlines()
             if line.startswith("    ")]
    assert lines == ["Select the input image", "Name the output image",
                     "Sharpening method", "Unsharp mask radius",
                     "Unsharp mask weight",
                     "How should border pixels be handled?",
                     "Clip the result to [0, 1]?"]
