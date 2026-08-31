"""Static review of a .cppipe: will this run, and will it run for anyone else.

Two families of problem, and they fail differently.

**Dataflow.** A pipeline is a graph of named images and object sets. A module
can read a name nothing produces, two modules can quietly produce the same name
so the second silently wins, and a step's output can go unread so it burns time
for nothing. CellProfiler shows some of this as a red module in the GUI. In a
headless run it surfaces as a failure partway through, or not at all. None of
it needs images to detect: it is in the file.

**Portability.** A pipeline that runs perfectly where it was saved can still be
unreproducible, because a .cppipe stores absolute paths, external tool
locations and a build number, and none of those travel. For a *Methods and
Protocols* paper this is the whole ballgame: the paper's value is measured in
other labs running the protocol, so every hazard here is a reader who gets an
error instead of a result.

Everything is text and the generated module map. CellProfiler is never invoked
and no images are needed.
"""

import os
import re

from cpsharpen import pipeline_graph

BLOCKER, HAZARD, NOTE = "blocker", "hazard", "note"
SEVERITY_ORDER = {BLOCKER: 0, HAZARD: 1, NOTE: 2}

#: Absolute paths do not survive being sent to another machine.
ABSOLUTE_PATH_RE = re.compile(
    r"(?:[A-Za-z]:[\\/][^\s|:]{2,})"
    r"|(?:/(?:Users|home|Applications|opt|mnt|media)/[^\s|:]{2,})")

#: Modules that reach outside CellProfiler for something the reader must install.
EXTERNAL_TOOL_MODULES = {
    "RunImageJMacro": "a separate Fiji or ImageJ installation",
    "RunImageJScript": "a separate Fiji or ImageJ installation",
    "RunCellpose": "a Cellpose environment",
    "RunStarDist": "a StarDist environment",
    "RunOmnipose": "an Omnipose environment",
}


class Finding:
    def __init__(self, severity, rule, module, module_num, message, why, fix):
        self.severity = severity
        self.rule = rule
        self.module = module
        self.module_num = module_num
        self.message = message
        self.why = why
        self.fix = fix

    def as_dict(self):
        return {"severity": self.severity, "rule": self.rule,
                "module": self.module, "module_num": self.module_num,
                "message": self.message, "why": self.why, "fix": self.fix}

    def __repr__(self):
        return "Finding(%s, %s, %s)" % (self.severity, self.rule, self.message)


# --------------------------------------------------------------------------
# Dataflow rules
# --------------------------------------------------------------------------
def check_dataflow(nodes):
    """Dataflow findings. An unmapped module upstream softens a verdict."""
    findings = []
    result = pipeline_graph.analyse(nodes)

    for item in result["undefined_inputs"]:
        block = item["module"]
        produced = sorted({n for node in nodes for k, n in node["produces"]
                           if k == item["kind"]})
        near = _closest(item["name"], produced)
        certain = item.get("certain", True)
        findings.append(Finding(
            BLOCKER if certain else HAZARD, "undefined-input",
            block.name, block.num,
            "reads %s %r, which no module produces" % (item["kind"], item["name"]),
            ("CellProfiler has nothing to hand this module. A headless run "
             "fails at this step; in the GUI the module shows red."
             if certain else
             "No module in this file is known to produce that name, but a "
             "module above it could not be read, so it may well be the "
             "producer. Unproven rather than wrong."),
            ("Did you mean %r? " % near if near else "")
            + "Available %ss here: %s. " % (item["kind"],
                                            ", ".join(produced) or "none")
            + ("" if certain else
               "Pass --plugins-dir so the plugin's inputs and outputs can be "
               "read, and this resolves either way.")))

    for item in result["forward_references"]:
        block, source = item["module"], item["produced_by"]
        findings.append(Finding(
            BLOCKER, "forward-reference", block.name, block.num,
            "reads %s %r before module %d (%s) produces it"
            % (item["kind"], item["name"], source.num, source.name),
            "Modules run in order. This one runs before the name it needs "
            "exists, so it fails on the first image.",
            "Move module %d above module %d." % (source.num, block.num)))

    for item in result["shadowed_outputs"]:
        modules = item["modules"]
        findings.append(Finding(
            HAZARD, "shadowed-output", modules[-1].name, modules[-1].num,
            "%s %r is produced by %d modules (%s)"
            % (item["kind"], item["name"], len(modules),
               ", ".join("#%d %s" % (m.num, m.name) for m in modules)),
            "The later one silently replaces the earlier. Anything downstream "
            "gets whichever ran last, which is rarely what was meant and never "
            "obvious from reading the pipeline.",
            "Give each module a distinct output name."))

    for item in result["unused_outputs"]:
        block = item["module"]
        findings.append(Finding(
            NOTE, "unused-output", block.name, block.num,
            "produces %s %r, which nothing downstream reads"
            % (item["kind"], item["name"]),
            "The step runs on every image and its result is discarded. Usually "
            "a leftover from an earlier version of the pipeline.",
            "Remove the module, or connect its output to the module that was "
            "meant to consume it."))

    for item in result["unknown_modules"]:
        block = item["module"]
        findings.append(Finding(
            NOTE, "unanalysable-module", block.name, block.num,
            "%s: %s, so its inputs and outputs were not checked"
            % (block.name, item["reason"]),
            "The dataflow checks above silently skip this module, so a broken "
            "connection through it would not be reported.",
            "If it is a plugin, that is expected. Regenerate "
            "cpsharpen/data/module_io.json against your CellProfiler if it "
            "is a stock module."))

    return findings


def _closest(name, candidates):
    """Cheap nearest-neighbour, so a typo'd name suggests the real one."""
    best, best_score = None, 0.0
    for candidate in candidates:
        score = _similarity(name.lower(), candidate.lower())
        if score > best_score:
            best, best_score = candidate, score
    return best if best_score >= 0.7 else None


def _similarity(a, b):
    if not a or not b:
        return 0.0
    shorter, longer = sorted((a, b), key=len)
    matches, position = 0, 0
    for character in shorter:
        found = longer.find(character, position)
        if found >= 0:
            matches += 1
            position = found + 1
    return 2.0 * matches / (len(a) + len(b))


# --------------------------------------------------------------------------
# Portability rules
# --------------------------------------------------------------------------
def check_portability(nodes, roster=None):
    findings = []
    roster = roster if roster is not None else pipeline_graph.known_module_names()

    for node in nodes:
        block = node["module"]
        for label, value in block.settings:
            for hit in ABSOLUTE_PATH_RE.findall(value):
                findings.append(Finding(
                    BLOCKER, "absolute-path", block.name, block.num,
                    "absolute path in %r: %s" % (label, hit),
                    "The path exists on the machine that saved this pipeline "
                    "and nowhere else. Anyone else gets a file-not-found.",
                    "Use a relative path, or a Default Input/Output Folder "
                    "setting the reader can point at their own copy."))

        if block.name in EXTERNAL_TOOL_MODULES:
            findings.append(Finding(
                HAZARD, "external-tool", block.name, block.num,
                "depends on %s" % EXTERNAL_TOOL_MODULES[block.name],
                "The reader must install a second program, at a matching "
                "version, before the pipeline runs at all. It is also the "
                "slowest step, because every image round-trips through disk "
                "and a subprocess.",
                "If the macro is a sharpening step, 'cpsharpen patch' swaps in "
                "the native module and removes the dependency. 'cpsharpen "
                "bench' measures what that saves."))

        if block.name not in roster:
            findings.append(Finding(
                HAZARD, "undeclared-plugin", block.name, block.num,
                "%s is not a stock CellProfiler 4.2.7 module" % block.name,
                "A reader who loads this pipeline gets an unhelpful error "
                "unless they already have the plugin and know which folder it "
                "belongs in.",
                "Name the plugin in the methods text, say where to get it, and "
                "say it goes in the CellProfiler plugins directory."))

    return findings


# --------------------------------------------------------------------------
# Structural rules
# --------------------------------------------------------------------------
def check_structure(text, nodes, expect_version=None):
    findings = []
    header, blocks = pipeline_graph.parse(text)

    declared = re.search(r"^ModuleCount:(\d+)", header, re.MULTILINE)
    if declared and int(declared.group(1)) != len(blocks):
        findings.append(Finding(
            HAZARD, "module-count-mismatch", "header", 0,
            "header says ModuleCount:%s but the file contains %d module blocks"
            % (declared.group(1), len(blocks)),
            "The header and the body disagree, which means the file was edited "
            "by something other than CellProfiler and may not load cleanly.",
            "Open it in CellProfiler and save it again, or correct the count."))

    numbers = [b.num for b in blocks]
    if numbers != list(range(1, len(numbers) + 1)):
        duplicates = sorted({n for n in numbers if numbers.count(n) > 1})
        findings.append(Finding(
            HAZARD, "module-numbering", "header", 0,
            "module numbers are %s, expected 1..%d"
            % (("duplicated: %s" % duplicates) if duplicates else numbers,
               len(numbers)),
            "CellProfiler numbers modules consecutively from 1. Gaps or "
            "duplicates mean the file was hand-edited.",
            "Re-save the pipeline from CellProfiler."))

    if expect_version:
        revision = re.search(r"^DateRevision:(\d+)", header, re.MULTILINE)
        wanted = expect_version.replace(".", "")
        if revision and not revision.group(1).startswith(wanted):
            findings.append(Finding(
                NOTE, "version-mismatch", "header", 0,
                "saved by CellProfiler build %s, expected %s"
                % (revision.group(1), expect_version),
                "Settings are migrated when a pipeline is opened in a newer "
                "version, and a migration can change behaviour without saying "
                "so. 'cpsharpen diff' will tell you whether it did.",
                "State the CellProfiler version in the methods section, as the "
                "source protocol does."))

    names = [b.name for b in blocks]
    if "ExportToSpreadsheet" not in names and "ExportToDatabase" not in names:
        findings.append(Finding(
            NOTE, "no-export", "pipeline", 0,
            "no ExportToSpreadsheet or ExportToDatabase module",
            "Without an export step the run produces no portable output, so "
            "nobody else can check the results.",
            "Add ExportToSpreadsheet if this pipeline is meant to be shared."))

    disabled = [b for b in blocks if not b.enabled]
    if disabled:
        findings.append(Finding(
            NOTE, "disabled-modules", "pipeline", 0,
            "%d module(s) are present but disabled: %s"
            % (len(disabled), ", ".join("#%d %s" % (b.num, b.name)
                                        for b in disabled)),
            "Disabled modules are invisible in a run but visible in the file, "
            "so a reader cannot tell whether they were meant to be part of the "
            "method.",
            "Delete them, or note in the methods text why they are kept."))

    return findings


# --------------------------------------------------------------------------
def lint(text, expect_version=None, plugins_dir=None):
    """Every check, most severe first, stable within a severity."""
    nodes = pipeline_graph.build(text, plugins_dir=plugins_dir)
    findings = (check_dataflow(nodes)
                + check_portability(nodes)
                + check_structure(text, nodes, expect_version))
    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.module_num, f.rule))
    return findings


def format_report(findings, path=None, graph=None):
    label = {BLOCKER: "BLOCKER", HAZARD: "hazard ", NOTE: "note   "}
    lines = []
    if path:
        lines.append("Static review of %s" % os.path.basename(path))
        lines.append("")
    if graph:
        lines.append("Dataflow")
        lines.append(graph)
        lines.append("")

    if not findings:
        lines.append("Nothing found. The dataflow is fully connected and no "
                     "portability hazards are present.")
        return "\n".join(lines)

    for finding in findings:
        where = ("module %d, %s" % (finding.module_num, finding.module)
                 if finding.module_num else finding.module)
        lines.append("[%s] %-22s %s" % (label[finding.severity],
                                        finding.rule, where))
        lines.append("    %s" % finding.message)
        lines.append("    why: %s" % finding.why)
        lines.append("    fix: %s" % finding.fix)
        lines.append("")

    counts = {s: sum(1 for f in findings if f.severity == s)
              for s in (BLOCKER, HAZARD, NOTE)}
    lines.append("%d blocker(s), %d hazard(s), %d note(s)."
                 % (counts[BLOCKER], counts[HAZARD], counts[NOTE]))
    if counts[BLOCKER]:
        lines.append("Blockers stop this pipeline running, here or elsewhere.")
    return "\n".join(lines)
