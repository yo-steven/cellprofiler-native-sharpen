"""Derive each module's exact settings() order, labels and defaults from source.

Why this is safe to generate
----------------------------
CellProfiler loads a pipeline positionally. From
``cellprofiler_core/module/_module.py``::

    for v, value in zip(self.settings(), setting_values):
        v.value = value

The labels written into a .cppipe are for humans; the loader never reads them.
What must be right is the **order**, the **count** and the
**variable_revision_number**. And because ``zip`` stops at the shorter
sequence, a block with too few values loads with the remainder left at their
defaults rather than failing. That is what makes generating a scaffold
defensible: the failure mode is "some settings are default", not "the file is
corrupt".

So the job is to recover, for every module, the ordered list its ``settings()``
returns, and for each entry its prompt text and default value.

What this resolves
------------------
- ``return [self.a, self.b]`` and ``result = [...]; return result``
- ``super().settings() + [self.extra]`` across the class hierarchy
- ``settings += [...]`` accumulation
- nested module settings, as in IdentifyPrimaryObjects' embedded Threshold

Usage
-----
    python tools/extract_settings_order.py <cellprofiler/modules> \\
        <cellprofiler_core/module> <cellprofiler_core/modules> \\
        > cpsharpen/data/settings_order.json
"""

import ast
import json
import os
import sys


def _const(node):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _const(node.operand)
        return -inner if isinstance(inner, (int, float)) else None
    return None


def _attr_chain(node):
    """`self.threshold` -> 'threshold'; `self.groups[0].name` -> None."""
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
            and node.value.id == "self":
        return node.attr
    return None


class ClassInfo:
    def __init__(self, name, bases, module_name, settings_body, assignments,
                 source_file):
        self.name = name
        self.bases = bases
        self.module_name = module_name
        self.settings_body = settings_body      # the settings() FunctionDef
        self.assignments = assignments          # attr -> (cls, label, default)
        self.source_file = source_file


def scan(directory, recurse=True):
    """Every module class in a directory tree.

    Recursion matters: ImageSegmentation, which IdentifyPrimaryObjects extends,
    lives in cellprofiler_core/module/image_segmentation/, one level down. A
    flat listing misses it, and every class inheriting from it then resolves to
    an unresolved super().
    """
    classes = {}
    if not os.path.isdir(directory):
        return classes
    paths = []
    if recurse:
        for root, _dirs, files in os.walk(directory):
            paths += [os.path.join(root, f) for f in sorted(files) if f.endswith(".py")]
    else:
        paths = [os.path.join(directory, f) for f in sorted(os.listdir(directory))
                 if f.endswith(".py")]
    for path in paths:
        filename = os.path.basename(path)
        with open(path, encoding="utf-8", errors="replace") as handle:
            source = handle.read()
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue

        constants = _module_constants(tree)

        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            bases = ([b.id for b in node.bases if isinstance(b, ast.Name)]
                     + [b.attr for b in node.bases if isinstance(b, ast.Attribute)])
            module_name, settings_body, assignments = None, None, {}
            text_overrides = {}
            revision = None

            for sub in node.body:
                if isinstance(sub, ast.Assign):
                    for target in sub.targets:
                        if (isinstance(target, ast.Name)
                                and target.id == "module_name"
                                and isinstance(sub.value, ast.Constant)):
                            module_name = sub.value.value
                        if (isinstance(target, ast.Name)
                                and target.id == "variable_revision_number"
                                and isinstance(sub.value, ast.Constant)):
                            revision = sub.value.value
                if isinstance(sub, ast.FunctionDef) and sub.name == "settings":
                    settings_body = sub
                if isinstance(sub, ast.FunctionDef) and sub.name in (
                        "create_settings", "__init__"):
                    assignments.update(_scan_create_settings(sub, constants))
                    # A subclass can rename an inherited setting after creating
                    # it: IdentifyPrimaryObjects does
                    #   self.y_name.text = "Name the primary objects ..."
                    # The renamed text is what gets written into the .cppipe.
                    text_overrides.update(_scan_text_overrides(sub))

            info = ClassInfo(node.name, bases, module_name,
                             settings_body, assignments, filename)
            info.revision = revision
            info.text_overrides = text_overrides
            classes[node.name] = info
    return classes


def _scan_text_overrides(func):
    """attr -> new label, for `self.<attr>.text = "..."`."""
    found = {}
    for node in ast.walk(func):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if (isinstance(target, ast.Attribute) and target.attr == "text"
                    and isinstance(target.value, ast.Attribute)
                    and isinstance(target.value.value, ast.Name)
                    and target.value.value.id == "self"
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)):
                found[target.value.attr] = node.value.value
    return found


def _module_constants(tree):
    """Module-level string constants, so Choice defaults resolve.

    CellProfiler writes ``Choice("Assign a name to", [ASSIGN_ALL, ASSIGN_RULES])``
    and a Choice takes its first option as the default. Without resolving
    ASSIGN_ALL the default is unknown, and an unknown default means a setting
    that cannot be written honestly.
    """
    constants = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            for target in node.targets:
                if isinstance(target, ast.Name) and isinstance(node.value.value, str):
                    constants[target.id] = node.value.value
    return constants


def _scan_create_settings(func, constants=None):
    """attr -> {class, label, default} for every `self.x = Setting(...)`."""
    found = {}
    for node in ast.walk(func):
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
            continue
        call = node.value
        cls = (call.func.id if isinstance(call.func, ast.Name)
               else call.func.attr if isinstance(call.func, ast.Attribute) else None)
        if not cls:
            continue
        for target in node.targets:
            attr = _attr_chain(target)
            if not attr:
                continue
            constants = constants or {}

            def resolve(node):
                """A literal, or a module-level constant referenced by name.

                CellProfiler keeps most prompt strings in module constants,
                e.g. IntegerRange(SIZE_RANGE_SETTING_TEXT, (10, 40)), so a
                literal-only reader loses the label for a large fraction of
                settings, including the diameter range this project cares about.
                """
                value = _const(node)
                if value is not None:
                    return value
                if isinstance(node, ast.Name):
                    return constants.get(node.id)
                return None

            positional = [resolve(a) for a in call.args]
            label = positional[0] if positional and isinstance(positional[0], str) else None
            default = positional[1] if len(positional) > 1 else None

            # A Choice's default is its first option, often a named constant.
            if default is None and cls in ("Choice", "CustomChoice") and len(call.args) > 1:
                options = call.args[1]
                if isinstance(options, ast.List) and options.elts:
                    first = options.elts[0]
                    if isinstance(first, ast.Constant) and isinstance(first.value, str):
                        default = first.value
                    elif isinstance(first, ast.Name):
                        default = constants.get(first.id)
                elif isinstance(options, ast.Name) and options.id in constants:
                    default = constants[options.id]
                elif isinstance(options, ast.Name):
                    default = constants.get(options.id + "_FIRST")
            for keyword in call.keywords:
                if keyword.arg in ("text", "prompt_text") and label is None:
                    label = resolve(keyword.value)
                if keyword.arg in ("value", "default"):
                    explicit = resolve(keyword.value)
                    if explicit is not None:
                        default = explicit
            found[attr] = {"class": cls, "label": label, "default": default}
    return found


def _resolve_list(expr, classes, info, depth=0):
    """Flatten the expression settings() returns into a list of attribute names.

    Returns entries that are either a plain attribute name, or a marker dict
    for something not statically resolvable, so the caller can report a gap
    rather than silently emitting a short list.
    """
    if depth > 6 or expr is None:
        return [{"unresolved": "recursion"}]

    if isinstance(expr, ast.List):
        out = []
        for element in expr.elts:
            attr = _attr_chain(element)
            out.append((attr, info.name) if attr
                       else {"unresolved": ast.dump(element)[:60]})
        return out

    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        return (_resolve_list(expr.left, classes, info, depth + 1)
                + _resolve_list(expr.right, classes, info, depth + 1))

    if isinstance(expr, ast.Call):
        func = expr.func
        # super(...).settings()
        if isinstance(func, ast.Attribute) and func.attr == "settings":
            if isinstance(func.value, ast.Call) and isinstance(func.value.func, ast.Name) \
                    and func.value.func.id == "super":
                for base in info.bases:
                    if base in classes:
                        return settings_order(classes, base, depth + 1)
                return [{"unresolved": "super() base not found"}]
            # self.threshold.settings()[2:] style handled by the Subscript branch
            attr = _attr_chain(func.value)
            if attr and attr in info.assignments:
                nested = info.assignments[attr]["class"]
                if nested in classes:
                    return settings_order(classes, nested, depth + 1)
            return [{"unresolved": "nested settings() call"}]

    if isinstance(expr, ast.Subscript):
        inner = _resolve_list(expr.value, classes, info, depth + 1)
        slice_node = expr.slice
        lower = _const(slice_node.lower) if isinstance(slice_node, ast.Slice) else None
        return inner[lower or 0:]

    if isinstance(expr, ast.Name):
        return [{"unresolved": "variable %s" % expr.id}]

    return [{"unresolved": type(expr).__name__}]


def settings_order(classes, class_name, depth=0):
    """The ordered attribute list settings() returns, resolving inheritance."""
    if class_name not in classes or depth > 6:
        return [{"unresolved": "class %s" % class_name}]
    info = classes[class_name]

    if info.settings_body is None:
        for base in info.bases:
            if base in classes:
                return settings_order(classes, base, depth + 1)
        return [{"unresolved": "no settings() and no known base"}]

    # Track `x = [...]`, `x += [...]`, `return x`.
    local = {}
    result = None
    for node in info.settings_body.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            local[node.targets[0].id] = _resolve_list(node.value, classes, info, depth)
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            local.setdefault(node.target.id, [])
            local[node.target.id] += _resolve_list(node.value, classes, info, depth)
        elif isinstance(node, ast.Return):
            if isinstance(node.value, ast.Name) and node.value.id in local:
                result = local[node.value.id]
            elif isinstance(node.value, ast.BinOp):
                result = _resolve_binop_with_locals(node.value, local, classes,
                                                    info, depth)
            else:
                result = _resolve_list(node.value, classes, info, depth)
            break
    return result if result is not None else [{"unresolved": "no return"}]


def _resolve_binop_with_locals(expr, local, classes, info, depth):
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        return (_resolve_binop_with_locals(expr.left, local, classes, info, depth)
                + _resolve_binop_with_locals(expr.right, local, classes, info, depth))
    if isinstance(expr, ast.Name) and expr.id in local:
        return local[expr.id]
    return _resolve_list(expr, classes, info, depth)


def collect_assignments(classes, class_name, depth=0):
    """Attribute metadata for a class and everything it inherits from."""
    if class_name not in classes or depth > 6:
        return {}
    info = classes[class_name]
    merged = {}
    for base in info.bases:
        merged.update(collect_assignments(classes, base, depth + 1))
    merged.update(info.assignments)
    for attr, new_label in getattr(info, "text_overrides", {}).items():
        if attr in merged:
            merged[attr] = dict(merged[attr], label=new_label)
    for attr, meta in list(merged.items()):
        nested = meta.get("class")
        if nested in classes and nested not in ("Setting",):
            merged.setdefault("__nested__", {})[attr] = nested
    return merged


def _mro(classes, name, depth=0, seen=None):
    """Class then bases, outermost first, so a subclass rename wins."""
    seen = seen if seen is not None else []
    if name not in classes or depth > 6 or name in seen:
        return seen
    seen.append(name)
    for base in classes[name].bases:
        _mro(classes, base, depth + 1, seen)
    return seen


def build(directories):
    classes = {}
    owned = set()
    for index, directory in enumerate(directories):
        found = scan(directory)
        for name, info in found.items():
            classes.setdefault(name, info) if index == 1 else classes.update({name: info})
        if index != 1:  # index 1 is the base-class tree, not pipeline modules
            owned.update(info.source_file for info in found.values())

    out = {}
    for name, info in classes.items():
        if info.source_file not in owned or not info.module_name:
            continue
        order = settings_order(classes, name)
        assignments = collect_assignments(classes, name)
        # A setting inherited from a base is owned by that base, so the base's
        # label is what resolution returns. The subclass's rename has to be
        # applied here, from the outermost class inward.
        renames = {}
        for cls in _mro(classes, name):
            renames.update(getattr(classes[cls], "text_overrides", {}))
        entries, unresolved = [], 0
        for item in order:
            if isinstance(item, dict):
                unresolved += 1
                entries.append({"attr": None, "label": None, "default": None,
                                "unresolved": item.get("unresolved")})
                continue
            attr, owner = item
            # Look the setting up in the class that declared it. A nested
            # module's settings (IdentifyPrimaryObjects embeds a Threshold)
            # are not in the outer class's assignments at all.
            meta = collect_assignments(classes, owner).get(attr, {})
            if not meta:
                meta = assignments.get(attr, {})
            label = renames.get(attr, meta.get("label"))
            entries.append({"attr": attr,
                            "owner": owner,
                            "label": label,
                            "default": meta.get("default"),
                            "class": meta.get("class")})
        out[info.module_name] = {"settings": entries,
                                 "unresolved": unresolved,
                                 "count": len(entries),
                                 "variable_revision_number": getattr(
                                     info, "revision", None)}
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    payload = {
        "_comment": "Generated by tools/extract_settings_order.py from "
                    "CellProfiler source. CellProfiler loads pipelines "
                    "positionally, so order and count are what matter.",
        "_cellprofiler_version": "4.2.7",
        "modules": build(sys.argv[1:]),
    }
    json.dump(payload, sys.stdout, indent=1, sort_keys=True)
    print()
