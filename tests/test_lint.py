"""The linter's job is to catch what stops a stranger reproducing a pipeline."""

import unittest

from cpsharpen import lint


HEADER = """CellProfiler Pipeline: http://www.cellprofiler.org
Version:5
DateRevision:427
ModuleCount:2
HasImagePlaneDetails:False

"""

# A clean pipeline needs a source for its first image, or the dataflow checks
# correctly report it as reading a name nothing produces.
NAMES = """NamesAndTypes:[module_num:1|svn_version:'Unknown'|variable_revision_number:8]
    Name to assign these images:OrigColor

"""

CLEAN = HEADER.replace("ModuleCount:2", "ModuleCount:3") + NAMES + """ColorToGray:[module_num:2|svn_version:'Unknown'|variable_revision_number:4]
    Select the input image:OrigColor
    Name the output image:Gray

ExportToSpreadsheet:[module_num:3|svn_version:'Unknown'|variable_revision_number:13]
    Select the image to use as the identifier:Gray
"""

WINDOWS_PATH = HEADER.replace("ModuleCount:2", "ModuleCount:3") + NAMES + """RunImageJMacro:[module_num:2|svn_version:'Unknown'|variable_revision_number:1]
    Executable directory:C:\\Users\\amartey\\Desktop\\Fiji.app
    Macro:run("Sharpen");

ExportToSpreadsheet:[module_num:3|svn_version:'Unknown'|variable_revision_number:13]
    Output file location:Default Output Folder
"""

POSIX_PATH = HEADER.replace("ModuleCount:2", "ModuleCount:3") + NAMES + """LoadData:[module_num:2|svn_version:'Unknown'|variable_revision_number:6]
    Input file location:/home/mkim/experiments/run3/list.csv

ExportToSpreadsheet:[module_num:3|svn_version:'Unknown'|variable_revision_number:13]
    Output file location:Default Output Folder
"""

PLUGIN_USED = HEADER.replace("ModuleCount:2", "ModuleCount:3") + NAMES + """Sharpen:[module_num:2|svn_version:'Unknown'|variable_revision_number:1]
    Select the input image:Gray

ExportToSpreadsheet:[module_num:3|svn_version:'Unknown'|variable_revision_number:13]
    Output file location:Default Output Folder
"""


def severities(findings):
    return [f.severity for f in findings]


class TestLint(unittest.TestCase):
    def test_clean_pipeline_has_no_findings(self):
        findings = lint.lint(CLEAN, expect_version="4.2.7")
        self.assertEqual(findings, [],
                         "unexpected: %s" % [f.message for f in findings])

    def test_windows_absolute_path_is_a_blocker(self):
        findings = lint.lint(WINDOWS_PATH)
        blockers = [f for f in findings if f.severity == lint.BLOCKER]
        self.assertEqual(len(blockers), 1)
        self.assertIn("Fiji.app", blockers[0].message)
        self.assertEqual(blockers[0].module, "RunImageJMacro")

    def test_posix_home_path_is_a_blocker(self):
        blockers = [f for f in lint.lint(POSIX_PATH) if f.severity == lint.BLOCKER]
        self.assertEqual(len(blockers), 1)
        self.assertIn("/home/mkim", blockers[0].message)

    def test_external_tool_dependency_is_flagged(self):
        messages = [f.message for f in lint.lint(WINDOWS_PATH)]
        self.assertTrue(any("Fiji or ImageJ installation" in m for m in messages))

    def test_non_stock_module_is_flagged_as_an_undeclared_plugin(self):
        messages = [f.message for f in lint.lint(PLUGIN_USED)]
        self.assertTrue(any("not a stock CellProfiler" in m for m in messages))

    def test_stock_modules_are_not_flagged_as_plugins(self):
        messages = [f.message for f in lint.lint(CLEAN)]
        self.assertFalse(any("not a stock" in m for m in messages))

    def test_missing_export_is_a_note(self):
        text = HEADER + NAMES + ("ColorToGray:[module_num:2|svn_version:'Unknown'|"
                                 "variable_revision_number:4]\n"
                                 "    Select the input image:OrigColor\n")
        messages = [f.message for f in lint.lint(text)]
        self.assertTrue(any("ExportToSpreadsheet" in m for m in messages))

    def test_findings_are_sorted_most_severe_first(self):
        order = severities(lint.lint(WINDOWS_PATH))
        self.assertEqual(order, sorted(order, key=lambda s:
                                       {lint.BLOCKER: 0, lint.HAZARD: 1,
                                        lint.NOTE: 2}[s]))

    def test_every_finding_carries_a_fix(self):
        for finding in lint.lint(WINDOWS_PATH) + lint.lint(POSIX_PATH):
            self.assertTrue(finding.fix, "%r has no fix" % finding)
            self.assertTrue(finding.why, "%r has no rationale" % finding)

    def test_report_mentions_blockers_when_present(self):
        text = lint.format_report(lint.lint(WINDOWS_PATH), "p.cppipe")
        self.assertIn("BLOCKER", text)

    def test_report_is_positive_when_clean(self):
        text = lint.format_report(lint.lint(CLEAN), "p.cppipe")
        self.assertIn("Nothing found", text)


if __name__ == "__main__":
    unittest.main()
