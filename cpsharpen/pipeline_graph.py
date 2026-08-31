"""Read a .cppipe as a dataflow graph of named images and object sets.

A CellProfiler pipeline is not really a list of steps. It is a graph: each
module consumes images and object sets *by name* and produces others by name,
and the module order decides what is in scope when. A pipeline can therefore be
syntactically perfect and still broken, because a module reads a name that
nothing produces, or two modules quietly produce the same name and the second
wins.

CellProfiler catches some of this when you open the pipeline in the GUI, as a
red module you have to click on. It catches none of it in a headless run until
the run fails, and it never tells you about a step whose output nothing reads.

Which settings name inputs and which name outputs comes from
``cpsharpen/data/module_io.json``, generated from CellProfiler's own source by
``tools/extract_module_io.py``. See that file for how.
"""

import json
import os
import re

MODULE_HEADER_RE = re.compile(
    r"^(?P<name>[A-Za-z0-9_]+):\[module_num:(?P<num>\d+)\|(?P<rest>.*)\]\s*$")

#: CellProfiler writes multi-selections as `A|B|C` and sometimes escapes the
#: pipe. Also strips the `Elsewhere...|` prefix Directory settings carry.
MULTI_SPLIT_RE = re.compile(r"\\?\|")

#: Placeholders that mean "nothing selected", not a real name.
NULL_NAMES = {"", "None", "Do not use", "Leave blank", "N/A", "None.tiff"}

_DATA = None


def module_io_table():
    """The generated map, loaded once."""
    global _DATA
    if _DATA is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "data", "module_io.json")
        with open(path, encoding="utf-8") as handle:
            _DATA = json.load(handle)
    return _DATA


def known_module_names():
    return set(module_io_table().get("all_module_names", []))


class ModuleBlock:
    def __init__(self, name, num, header, settings):
        self.name = name
        self.num = num
        self.header = header
        self.settings = settings          # [(label, value), ...] in file order
        self.enabled = "enabled:True" in header or "enabled:" not in header

    def get(self, label):
        for setting_label, value in self.settings:
            if setting_label == label:
                return value
        return None

    def get_all(self, label):
        return [v for l, v in self.settings if l == label]

    def __repr__(self):
        return "ModuleBlock(%s, #%d)" % (self.name, self.num)


def parse(text):
    """Split a .cppipe into a header block and a list of ModuleBlock."""
    header_lines, blocks, current = [], [], None
    for line in text.splitlines():
        match = MODULE_HEADER_RE.match(line)
        if match:
            if current:
                blocks.append(current)
            current = {"name": match.group("name"), "num": int(match.group("num")),
                       "header": line, "settings": []}
            continue
        if current is None:
            header_lines.append(line)
            continue
        if line.startswith("    ") and ":" in line:
            label, _, value = line[4:].partition(":")
            current["settings"].append((label, value))
    if current:
        blocks.append(current)
    return ("\n".join(header_lines),
            [ModuleBlock(b["name"], b["num"], b["header"], b["settings"])
             for b in blocks])


def split_names(value):
    """Turn a setting value into the list of names it selects.

    Handles `A|B`, the `Elsewhere...|path` prefix used by Directory settings,
    and the placeholders that mean nothing is selected.
    """
    if value is None:
        return []
    parts = [p.strip() for p in MULTI_SPLIT_RE.split(value)]
    # Directory settings look like `Elsewhere...|C:\path`; neither half is a
    # pipeline name, and the first half always ends in an ellipsis.
    if parts and parts[0].endswith("..."):
        return []
    return [p for p in parts if p and p not in NULL_NAMES]


def build(text, plugins_dir=None, extra_io=None):
    """Return the graph: nodes in order, plus what each produces and consumes.

    `plugins_dir` is scanned with the same rules CellProfiler uses, so a
    pipeline that includes a plugin module is analysable rather than reported
    as broken downstream of it. `extra_io` merges a map directly, for callers
    that already have one.

    Each node is::

        {"module": ModuleBlock,
         "consumes": {("image"|"objects", name), ...},
         "produces": {("image"|"objects", name), ...},
         "known": bool}
    """
    table = dict(module_io_table()["modules"])
    roster = set(known_module_names())

    if plugins_dir:
        from cpsharpen import io_scan
        discovered = io_scan.scan_plugin_dir(plugins_dir)
        table.update(discovered)
        roster.update(discovered)
    if extra_io:
        table.update(extra_io)
        roster.update(extra_io)

    _header, blocks = parse(text)

    nodes = []
    for block in blocks:
        entry = table.get(block.name)
        # Images, Metadata and Groups are real modules that name no images or
        # objects. Being absent from the I/O map is expected for them, so
        # roster membership, not map membership, is what "known" means.
        node = {"module": block, "consumes": set(), "produces": set(),
                "known": entry is not None or block.name in roster,
                "dynamic_labels": (entry or {}).get("dynamic_labels", 0)}
        if entry:
            for label in entry["consumes_image"]:
                for name in _values(block, label):
                    node["consumes"].add(("image", name))
            for label in entry["consumes_objects"]:
                for name in _values(block, label):
                    node["consumes"].add(("objects", name))
            for label in entry["produces_image"]:
                for name in _values(block, label):
                    node["produces"].add(("image", name))
            for label in entry["produces_objects"]:
                for name in _values(block, label):
                    node["produces"].add(("objects", name))
        nodes.append(node)
    return nodes


def _values(block, label):
    names = []
    for value in block.get_all(label):
        names.extend(split_names(value))
    return names


def analyse(nodes):
    """Walk the graph in module order and collect what is wrong with it.

    Returns a dict of lists, each entry naming the module and the name involved:

      undefined_inputs   consumed but never produced by anything
      forward_references consumed before the module that produces it runs
      shadowed_outputs   produced by more than one module
      unused_outputs     produced but never consumed downstream
      unknown_modules    not in the generated map, so unanalysable
    """
    produced_at = {}
    for index, node in enumerate(nodes):
        for item in node["produces"]:
            produced_at.setdefault(item, []).append(index)

    consumed_at = {}
    for index, node in enumerate(nodes):
        for item in node["consumes"]:
            consumed_at.setdefault(item, []).append(index)

    undefined, forward, shadowed, unused, unknown = [], [], [], [], []

    # A module whose I/O could not be read might be the missing producer, so a
    # name that is unaccounted for downstream of one is unproven, not wrong.
    unmapped_before = []
    running = 0
    for node in nodes:
        unmapped_before.append(running)
        if not node["known"] or node["dynamic_labels"]:
            running += 1

    for index, node in enumerate(nodes):
        if not node["known"]:
            unknown.append({"module": node["module"], "reason": "not in the map"})
            continue
        if node["dynamic_labels"]:
            unknown.append({"module": node["module"],
                            "reason": "%d setting(s) with computed labels"
                                      % node["dynamic_labels"]})
        for kind, name in sorted(node["consumes"]):
            sources = produced_at.get((kind, name), [])
            if not sources:
                undefined.append({"module": node["module"], "kind": kind,
                                  "name": name,
                                  "certain": unmapped_before[index] == 0})
            elif all(source > index for source in sources):
                forward.append({"module": node["module"], "kind": kind,
                                "name": name,
                                "produced_by": nodes[min(sources)]["module"]})

    for (kind, name), indices in sorted(produced_at.items()):
        if len(indices) > 1:
            shadowed.append({"kind": kind, "name": name,
                             "modules": [nodes[i]["module"] for i in indices]})
        first = min(indices)
        readers = [i for i in consumed_at.get((kind, name), []) if i > first]
        if not readers and nodes[first]["known"]:
            unused.append({"module": nodes[first]["module"], "kind": kind,
                           "name": name})

    return {"undefined_inputs": undefined, "forward_references": forward,
            "shadowed_outputs": shadowed, "unused_outputs": unused,
            "unknown_modules": unknown}


def describe(nodes):
    """A readable rendering of the graph, for `lint --graph`."""
    lines = []
    for node in nodes:
        block = node["module"]
        consumes = ", ".join("%s:%s" % (k, n) for k, n in sorted(node["consumes"])) or "-"
        produces = ", ".join("%s:%s" % (k, n) for k, n in sorted(node["produces"])) or "-"
        flag = "" if node["known"] else "   (unmapped)"
        lines.append("  %2d  %-26s in: %-28s out: %s%s"
                     % (block.num, block.name, consumes, produces, flag))
    return "\n".join(lines)
