"""Derive each CellProfiler module's image/object inputs and outputs from source.

Why generate this rather than hand-write it
-------------------------------------------
`cpsharpen lint` treats a .cppipe as a dataflow graph: modules consume named
images and objects, and produce named images and objects. To do that it has to
know, for every module, which of its settings name an input and which name an
output. Hand-writing that table for 90 modules would be a guess that rots.

CellProfiler already encodes it in the setting *types*:

    ImageSubscriber / ImageListSubscriber   consumes an image
    ImageName / FileImageName               produces an image
    LabelSubscriber / LabelListSubscriber   consumes an object set
    LabelName                               produces an object set

The prompt text passed to those constructors is exactly the label written into
the .cppipe, so parsing the constructor calls yields the mapping directly.

Inheritance matters
-------------------
Most modules never call those constructors themselves. `GaussianFilter` is
`class GaussianFilter(ImageProcessing)` and inherits `x_name` / `y_name` from
the base class in cellprofiler_core. Others inherit and then rename, as
`IdentifyPrimaryObjects` does with
`self.y_name.text = "Name the primary objects to be identified"`.

So the extractor resolves the class hierarchy across both trees and applies
`.text` overrides afterwards. Reading only the module files finds 65 of 90;
resolving inheritance finds them all.

Usage
-----
    python tools/extract_module_io.py \\
        /path/to/CellProfiler/cellprofiler/modules \\
        /path/to/core/cellprofiler_core/module \\
        > cpsharpen/data/module_io.json

Run against a CellProfiler checkout at the version you care about. The shipped
copy was generated from v4.2.7.
"""

import ast
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from cpsharpen.io_scan import (  # noqa: E402
    ALL_IO, ROLE, _literal_text as _shared_literal_text)


#: Shared with cpsharpen.io_scan so the offline generator and the runtime
#: plugin scanner cannot drift apart.
_literal_text = _shared_literal_text


EMPTY = {"consumes_image": [], "produces_image": [],
         "consumes_objects": [], "produces_objects": [], "dynamic_labels": 0}

#: Which attribute each base class binds its I/O settings to. Overrides in a
#: subclass are written as `self.<attr>.text = "..."`.
IO_ATTRIBUTES = ("x_name", "y_name")


def _merge(into, extra):
    for key in ("consumes_image", "produces_image",
                "consumes_objects", "produces_objects"):
        for label in extra.get(key, ()):
            if label not in into[key]:
                into[key].append(label)
    into["dynamic_labels"] += extra.get("dynamic_labels", 0)
    return into


def _blank():
    return {"consumes_image": [], "produces_image": [],
            "consumes_objects": [], "produces_objects": [], "dynamic_labels": 0}


def scan_classes(directory):
    """Return {class_name: {bases, io, attr_labels, text_overrides, module_name}}."""
    classes = {}
    for filename in sorted(os.listdir(directory)):
        if not filename.endswith(".py"):
            continue
        path = os.path.join(directory, filename)
        with open(path, encoding="utf-8", errors="replace") as handle:
            source = handle.read()
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            record = {
                "bases": [b.id for b in node.bases if isinstance(b, ast.Name)]
                         + [b.attr for b in node.bases if isinstance(b, ast.Attribute)],
                "io": _blank(),
                "attr_labels": {},      # x_name -> (verb, kind, label)
                "text_overrides": {},   # x_name -> new label
                "module_name": None,
                "source_file": filename,
            }

            for sub in ast.walk(node):
                # module_name = "Foo"
                if isinstance(sub, ast.Assign):
                    for target in sub.targets:
                        if (isinstance(target, ast.Name)
                                and target.id == "module_name"
                                and isinstance(sub.value, ast.Constant)):
                            record["module_name"] = sub.value.value
                        # self.x_name.text = "..."
                        if (isinstance(target, ast.Attribute)
                                and target.attr == "text"
                                and isinstance(target.value, ast.Attribute)
                                and target.value.attr in IO_ATTRIBUTES
                                and isinstance(sub.value, ast.Constant)
                                and isinstance(sub.value.value, str)):
                            record["text_overrides"][target.value.attr] = sub.value.value

                    # self.x_name = ImageSubscriber("...")
                    if isinstance(sub.value, ast.Call):
                        call = sub.value
                        func = call.func
                        called = (func.id if isinstance(func, ast.Name)
                                  else func.attr if isinstance(func, ast.Attribute)
                                  else None)
                        if called in ALL_IO:
                            label = _literal_text(call)
                            verb, kind = ROLE[called]
                            for target in sub.targets:
                                attr = (target.attr if isinstance(target, ast.Attribute)
                                        else None)
                                if attr in IO_ATTRIBUTES and label is not None:
                                    record["attr_labels"][attr] = (verb, kind, label)
                            if label is None:
                                record["io"]["dynamic_labels"] += 1
                            else:
                                record["io"]["%s_%s" % (verb, kind)].append(label)

                # Bare constructor calls not assigned to x_name/y_name, e.g.
                # inside an add_image_group() helper.
                elif isinstance(sub, ast.Call):
                    func = sub.func
                    called = (func.id if isinstance(func, ast.Name)
                              else func.attr if isinstance(func, ast.Attribute)
                              else None)
                    if called in ALL_IO:
                        label = _literal_text(sub)
                        verb, kind = ROLE[called]
                        if label is None:
                            record["io"]["dynamic_labels"] += 1
                        elif label not in record["io"]["%s_%s" % (verb, kind)]:
                            record["io"]["%s_%s" % (verb, kind)].append(label)

            classes[node.name] = record
    return classes


def resolve(classes, name, seen=None):
    """Own I/O plus everything inherited, with .text overrides applied."""
    seen = seen or set()
    if name in seen or name not in classes:
        return _blank(), {}
    seen.add(name)
    record = classes[name]

    resolved = _blank()
    attrs = {}
    for base in record["bases"]:
        base_io, base_attrs = resolve(classes, base, seen)
        _merge(resolved, base_io)
        attrs.update(base_attrs)

    _merge(resolved, record["io"])
    attrs.update(record["attr_labels"])

    # A subclass that renames an inherited setting: drop the inherited label
    # and use the new one, under the same verb and kind.
    for attr, new_label in record["text_overrides"].items():
        if attr not in attrs:
            continue
        verb, kind, old_label = attrs[attr]
        bucket = "%s_%s" % (verb, kind)
        if old_label in resolved[bucket]:
            resolved[bucket].remove(old_label)
        if new_label not in resolved[bucket]:
            resolved[bucket].append(new_label)
        attrs[attr] = (verb, kind, new_label)

    return resolved, attrs


def main(modules_dir, core_module_dir=None, core_modules_dir=None):
    classes = scan_classes(modules_dir)
    owned = set(os.listdir(modules_dir))
    if core_modules_dir and os.path.isdir(core_modules_dir):
        for name, record in scan_classes(core_modules_dir).items():
            classes[name] = record
            owned.add(record["source_file"])
    if core_module_dir:
        for extra in (core_module_dir,
                      os.path.join(core_module_dir, "image_segmentation")):
            if os.path.isdir(extra):
                for name, record in scan_classes(extra).items():
                    classes.setdefault(name, record)

    out = {}
    for class_name, record in classes.items():
        if record["source_file"] not in owned:
            continue  # a base class, not a pipeline module
        io, _attrs = resolve(classes, class_name)
        name = record["module_name"] or class_name
        if any(io[k] for k in io if k != "dynamic_labels") or io["dynamic_labels"]:
            out[name] = io
    return out


def _roster(directory):
    """Every module_name declared in a directory, mapped or not.

    The linter needs the full roster to tell a stock module from a plugin the
    reader would have to obtain separately, and a hand-typed list would rot.
    """
    names = []
    if not directory or not os.path.isdir(directory):
        return names
    for record in scan_classes(directory).values():
        if record["module_name"]:
            names.append(record["module_name"])
    return names


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3, 4):
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    payload = {
        "_comment": "Generated by tools/extract_module_io.py from CellProfiler "
                    "source. Do not hand-edit; regenerate against the version "
                    "you target.",
        "_cellprofiler_version": "4.2.7",
        "modules": main(sys.argv[1],
                        sys.argv[2] if len(sys.argv) > 2 else None,
                        sys.argv[3] if len(sys.argv) > 3 else None),
        "all_module_names": sorted(
            set(_roster(sys.argv[1]))
            | set(_roster(sys.argv[3]) if len(sys.argv) > 3 else [])),
    }
    json.dump(payload, sys.stdout, indent=1, sort_keys=True)
    print()
