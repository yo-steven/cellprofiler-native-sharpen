"""Doctor reproduces CellProfiler's plugin discovery rules, so test them."""

import os
import tempfile
import shutil
import unittest

from cpsharpen import doctor


PLUGIN_STUB = '''
from cellprofiler_core.module import ImageProcessing

class Sharpen(ImageProcessing):
    module_name = "Sharpen"
    variable_revision_number = 1
'''


class TestPluginDiscovery(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="cpsharpen_doctor_")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _write(self, name, body=PLUGIN_STUB):
        path = os.path.join(self.dir, name)
        with open(path, "w") as handle:
            handle.write(body)
        return path

    def _statuses(self, checks):
        return {c.name: c.status for c in checks}

    def test_all_rules_satisfied_passes(self):
        self._write("sharpen.py")
        checks = doctor.check_plugin_installed(self.dir)
        self.assertNotIn(doctor.FAIL, [c.status for c in checks])

    def test_missing_directory_fails_with_remedy(self):
        checks = doctor.check_plugin_installed(os.path.join(self.dir, "nope"))
        self.assertEqual(checks[0].status, doctor.FAIL)
        self.assertTrue(checks[0].remedy)

    def test_missing_file_fails_and_lists_what_is_there(self):
        self._write("something_else.py")
        checks = doctor.check_plugin_installed(self.dir)
        statuses = self._statuses(checks)
        self.assertEqual(statuses["sharpen.py present"], doctor.FAIL)
        detail = [c.detail for c in checks if c.name == "sharpen.py present"][0]
        self.assertIn("something_else.py", detail)

    def test_underscore_prefix_is_invisible_to_cellprofiler(self):
        """CellProfiler globs [!_]*.py, so _sharpen.py is silently skipped."""
        self._write("_sharpen.py")
        checks = doctor.check_plugin_installed(self.dir, module_file="_sharpen.py")
        statuses = self._statuses(checks)
        self.assertEqual(statuses["filename visible to CellProfiler"], doctor.FAIL)

    def test_class_name_must_lowercase_to_the_file_stem(self):
        """find_cpmodule matches key.lower() == filename stem."""
        self._write("sharpen.py", PLUGIN_STUB.replace("class Sharpen",
                                                      "class SharpenModule"))
        checks = doctor.check_plugin_installed(self.dir)
        statuses = self._statuses(checks)
        self.assertEqual(statuses["class name matches filename"], doctor.FAIL)

    def test_module_name_mismatch_is_caught(self):
        """CellProfiler asserts name == module.module_name at load."""
        self._write("sharpen.py",
                    PLUGIN_STUB.replace('module_name = "Sharpen"',
                                        'module_name = "SomethingElse"'))
        checks = doctor.check_plugin_installed(self.dir)
        statuses = self._statuses(checks)
        self.assertEqual(statuses["module_name attribute"], doctor.FAIL)

    def test_real_repo_plugin_passes_every_rule(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        checks = doctor.check_plugin_installed(os.path.join(here, "plugins"))
        failures = [c.name for c in checks if c.status == doctor.FAIL]
        self.assertEqual(failures, [], "shipped plugin fails discovery: %s" % failures)


class TestReportFormatting(unittest.TestCase):
    def test_failures_print_their_remedy(self):
        checks = [doctor.Check("a", doctor.FAIL, "broken", "do the thing"),
                  doctor.Check("b", doctor.OK, "fine")]
        text = doctor.format_report(checks)
        self.assertIn("do the thing", text)
        self.assertIn("failed", text)

    def test_passes_do_not_print_remedies(self):
        checks = [doctor.Check("a", doctor.OK, "fine", "unused remedy")]
        self.assertNotIn("unused remedy", doctor.format_report(checks))


if __name__ == "__main__":
    unittest.main()
