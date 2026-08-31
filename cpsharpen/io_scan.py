"""Read a CellProfiler module's image/object I/O out of its source.

Used two ways:

- offline, by ``tools/extract_module_io.py``, to generate the shipped map of
  the 95 stock modules;
- at run time, by ``cpsharpen lint``, to read the same information out of a
  *plugin* directory.

The second one matters more than it looks. Without it the linter cannot see
what a plugin produces, so it reports every module downstream of one as reading
a name nothing makes. That is a false blocker on any pipeline using a plugin,
including the pipeline this project exists to produce.

CellProfiler encodes I/O in the setting *types*, so the mapping is derivable
rather than guessable::

    ImageSubscriber / ImageListSubscriber   consumes an image
    ImageName / FileImageName               produces an image
    LabelSubscriber / LabelListSubscriber   consumes an object set
    LabelName                               produces an object set

Most modules never call those constructors: they subclass a base in
cellprofiler_core that does. Those bases are stable across the 4.2.x line and
are declared below so a plugin can be read without a CellProfiler checkout.
"""

import ast
import os

CONSUMES_IMAGE = {"ImageSubscriber", "ImageListSubscriber"}
PRODUCES_IMAGE = {"ImageName", "FileImageName", "ExternalImageName"}
CONSUMES_OBJECTS = {"LabelSubscriber", "LabelListSubscriber"}
PRODUCES_OBJECTS = {"LabelName"}
ALL_IO = CONSUMES_IMAGE | PRODUCES_IMAGE | CONSUMES_OBJECTS | PRODUCES_OBJECTS

ROLE = {}
for _name in CONSUMES_IMAGE:
    ROLE[_name] = ("consumes", "image")
for _name in PRODUCES_IMAGE:
    ROLE[_name] = ("produces", "image")
for _name in CONSUMES_OBJECTS:
    ROLE[_name] = ("consumes", "objects")
for _name in PRODUCES_OBJECTS:
    ROLE[_name] = ("produces", "objects")

#: What the cellprofiler_core base classes bind, verbatim from
#: cellprofiler_core/module/_image_processing.py and
#: cellprofiler_core/module/image_segmentation/*.py in 4.2.7.
BASE_CLASS_IO = {
    "ImageProcessing": {
        "x_name": ("consumes", "image", "Select the input image"),
        "y_name": ("produces", "image", "Name the output image"),
    },
    "ImageSegmentation": {
        "x_name": ("consumes", "image", "Select the input image"),
        "y_name": ("produces", "objects", "Name the output object"),
    },
    "ObjectProcessing": {
        "x_name": ("consumes", "objects", "Select the input object"),
        "y_name": ("produces", "objects", "Name the output object"),
    },
}

IO_ATTRIBUTES = ("x_name", "y_name")


def blank():
    return {"consumes_image": [], "produces_image": [],
            "consumes_objects": [], "produces_objects": [], "dynamic_labels": 0}


def _literal_text(node):
    for arg in node.args[:1]:
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            return arg.value
    for keyword in node.keywords:
        if keyword.arg in ("text", "prompt_text") and isinstance(
                keyword.value, ast.Constant) and isinstance(keyword.value.value, str):
            return keyword.value.value
    return None


def scan_source(source):
    """Return ``{module_name: io_dict}`` for every module class in one file."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}

    found = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue

        bases = ([b.id for b in node.bases if isinstance(b, ast.Name)]
                 + [b.attr for b in node.bases if isinstance(b, ast.Attribute)])
        io = blank()
        attrs = {}
        module_name = None

        for base in bases:
            for attr, (verb, kind, label) in BASE_CLASS_IO.get(base, {}).items():
                attrs[attr] = (verb, kind, label)
                bucket = "%s_%s" % (verb, kind)
                if label not in io[bucket]:
                    io[bucket].append(label)

        overrides = {}
        for sub in ast.walk(node):
            if isinstance(sub, ast.Assign):
                for target in sub.targets:
                    if (isinstance(target, ast.Name) and target.id == "module_name"
                            and isinstance(sub.value, ast.Constant)):
                        module_name = sub.value.value
                    if (isinstance(target, ast.Attribute) and target.attr == "text"
                            and isinstance(target.value, ast.Attribute)
                            and target.value.attr in IO_ATTRIBUTES
                            and isinstance(sub.value, ast.Constant)):
                        overrides[target.value.attr] = sub.value.value

            if isinstance(sub, ast.Call):
                func = sub.func
                called = (func.id if isinstance(func, ast.Name)
                          else func.attr if isinstance(func, ast.Attribute) else None)
                if called not in ALL_IO:
                    continue
                label = _literal_text(sub)
                verb, kind = ROLE[called]
                if label is None:
                    io["dynamic_labels"] += 1
                    continue
                bucket = "%s_%s" % (verb, kind)
                if label not in io[bucket]:
                    io[bucket].append(label)
                if isinstance(sub, ast.Call):
                    for parent in ast.walk(node):
                        if (isinstance(parent, ast.Assign)
                                and parent.value is sub):
                            for target in parent.targets:
                                if (isinstance(target, ast.Attribute)
                                        and target.attr in IO_ATTRIBUTES):
                                    attrs[target.attr] = (verb, kind, label)

        for attr, new_label in overrides.items():
            if attr not in attrs:
                continue
            verb, kind, old_label = attrs[attr]
            bucket = "%s_%s" % (verb, kind)
            if old_label in io[bucket]:
                io[bucket].remove(old_label)
            if new_label not in io[bucket]:
                io[bucket].append(new_label)

        name = module_name or node.name
        if any(io[k] for k in io if k != "dynamic_labels") or io["dynamic_labels"]:
            found[name] = io
    return found


def scan_plugin_dir(directory):
    """Every module a plugins directory defines, keyed by module_name.

    Mirrors CellProfiler's own discovery: ``[!_]*.py`` only.
    """
    found = {}
    if not directory or not os.path.isdir(directory):
        return found
    for filename in sorted(os.listdir(directory)):
        if not filename.endswith(".py") or filename.startswith("_"):
            continue
        path = os.path.join(directory, filename)
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                source = handle.read()
        except OSError:
            continue
        found.update(scan_source(source))
    return found
