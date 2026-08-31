"""install exists because repointing the plugins preference is fragile.

The failure that motivated it: pasting the path of sharpen.py into a setting
that wants the folder. CellProfiler's plugin_list() calls os.path.isdir(), which
is False for a file, so it scans nothing and reports nothing.
"""

import os
import shutil
import tempfile
import unittest

from cpsharpen import doctor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "plugins", "sharpen.py")


class TestInstall(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="cpsharpen_install_")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_installs_into_a_real_directory(self):
        ok, checks = doctor.install_plugin(self.dir)
        self.assertTrue(ok, [c.detail for c in checks if c.status == doctor.FAIL])
        self.assertTrue(os.path.exists(os.path.join(self.dir, "sharpen.py")))

    def test_a_file_path_is_corrected_to_its_folder(self):
        target = os.path.join(self.dir, "sharpen.py")
        ok, checks = doctor.install_plugin(target)
        self.assertTrue(ok)
        self.assertTrue(os.path.exists(target))
        warnings = [c for c in checks if c.status == doctor.WARN]
        self.assertTrue(any("is a file" in c.detail for c in warnings))

    def test_the_correction_explains_why_it_matters(self):
        _ok, checks = doctor.install_plugin(os.path.join(self.dir, "sharpen.py"))
        remedies = " ".join(c.remedy or "" for c in checks)
        self.assertIn("isdir", remedies)

    def test_installed_copy_is_byte_identical(self):
        doctor.install_plugin(self.dir)
        with open(SOURCE, "rb") as handle:
            expected = handle.read()
        with open(os.path.join(self.dir, "sharpen.py"), "rb") as handle:
            self.assertEqual(handle.read(), expected)

    def test_installed_copy_passes_every_discovery_rule(self):
        _ok, checks = doctor.install_plugin(self.dir)
        failures = [c.name for c in checks if c.status == doctor.FAIL]
        self.assertEqual(failures, [])

    def test_it_says_to_restart(self):
        _ok, checks = doctor.install_plugin(self.dir)
        details = " ".join(c.detail for c in checks)
        self.assertIn("reopen CellProfiler", details)

    def test_dry_run_writes_nothing(self):
        ok, _checks = doctor.install_plugin(self.dir, dry_run=True)
        self.assertTrue(ok)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "sharpen.py")))

    def test_a_missing_directory_fails_rather_than_creating_it(self):
        ok, checks = doctor.install_plugin(os.path.join(self.dir, "nope"))
        self.assertFalse(ok)
        self.assertTrue(any(c.status == doctor.FAIL for c in checks))

    def test_a_missing_source_fails_with_a_remedy(self):
        ok, checks = doctor.install_plugin(self.dir, source="/no/such/file.py")
        self.assertFalse(ok)
        self.assertTrue(checks[0].remedy)


if __name__ == "__main__":
    unittest.main()
