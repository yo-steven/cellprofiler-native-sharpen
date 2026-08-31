"""Swap a ``RunImageJMacro`` block in a .cppipe for a native ``Sharpen`` block.

Design note
-----------
This operates on *your* pipeline file rather than shipping a reconstructed one.
The source paper (Amartey et al. 2026, doi:10.3390/mps9010021) does not deposit
its ``.cppipe``, so any pipeline written from the prose would be a guess at
dozens of setting lines that the paper never prints. Patching the real file is
both safer and provably minimal: every module other than the sharpening step is
copied byte-for-byte, which is what makes the equivalence claim credible.

The .cppipe format (Version:5 serializer, cellprofiler_core/pipeline/io/_v5.py)
is a header block followed by module blocks of the form::

    ModuleName:[module_num:N|svn_version:'Unknown'|variable_revision_number:N|...]
        Setting text:value
        Setting text:value

Settings are indented with four spaces; blocks are separated by blank lines.
"""

import re

MODULE_HEADER_RE = re.compile(
    r"^(?P<name>[A-Za-z0-9_]+):\[module_num:(?P<num>\d+)\|(?P<rest>.*)\]\s*$"
)

SHARPEN_BLOCK_TEMPLATE = """\
Sharpen:[module_num:{num}|svn_version:'Unknown'|variable_revision_number:1|\
show_window:False|notes:['Native replacement for the RunImageJMacro sharpening \
step. Applies ImageJ Process > Sharpen: 3x3 kernel [[-1,-1,-1],[-1,12,-1],\
[-1,-1,-1]]/4 with edge replication.']|batch_state:array([], dtype=uint8)|\
enabled:True|wants_pause:False]
    Select the input image:{input_image}
    Name the output image:{output_image}
    Sharpening method:{method}
    Unsharp mask radius:{radius}
    Unsharp mask weight:{weight}
    How should border pixels be handled?:Replicate edge pixels (ImageJ behavior)
    Clip the result to [0, 1]?:{clip}
"""


class PipelineParseError(RuntimeError):
    pass


def split_blocks(text):
    """Return ``(header_lines, [(name, header_line, [setting_lines]), ...])``."""
    lines = text.splitlines()
    header, blocks = [], []
    current = None
    for line in lines:
        m = MODULE_HEADER_RE.match(line)
        if m:
            if current is not None:
                blocks.append(current)
            current = {"name": m.group("name"), "num": int(m.group("num")),
                       "header": line, "settings": []}
        elif current is None:
            header.append(line)
        else:
            current["settings"].append(line)
    if current is not None:
        blocks.append(current)
    if not blocks:
        raise PipelineParseError("No CellProfiler module blocks found.")
    return header, blocks


def _setting(block, key):
    """Read a setting value by its exact label text."""
    prefix = "    " + key + ":"
    for line in block["settings"]:
        if line.startswith(prefix):
            return line[len(prefix):]
    return None


def find_imagej_macro_blocks(blocks):
    return [b for b in blocks if b["name"] == "RunImageJMacro"]


def describe_macro_block(block):
    """Pull the image in/out names out of a RunImageJMacro block.

    RunImageJMacro's settings() order is: three HiddenCounts, then
    executable/macro settings, then repeated image-in groups
    ('Select an image to send to your macro',
     'What should this image temporarily saved as?'), then image-out groups
    ('What is the image filename CellProfiler should load?',
     'What should CellProfiler call the loaded image?').
    """
    return {
        "input_image": _setting(block, "Select an image to send to your macro"),
        "output_image": _setting(block, "What should CellProfiler call the loaded image?"),
        "macro_file": _setting(block, "Macro"),
        "executable": _setting(block, "Executable"),
    }


def patch(text, method="ImageJ Sharpen (3x3)", radius=1.0, weight=0.6, clip="No",
          input_image=None, output_image=None):
    """Return ``(patched_text, info)``.

    Replaces the single ``RunImageJMacro`` block with a ``Sharpen`` block that
    consumes and produces the same image names, so every downstream module is
    untouched. All other bytes of the file are preserved.
    """
    header, blocks = split_blocks(text)
    targets = find_imagej_macro_blocks(blocks)

    if len(targets) == 0:
        raise PipelineParseError(
            "No RunImageJMacro module found in this pipeline. Nothing to replace."
        )
    if len(targets) > 1:
        raise PipelineParseError(
            "Found %d RunImageJMacro modules. This tool replaces exactly one; "
            "please split the pipeline or patch by hand." % len(targets)
        )

    target = targets[0]
    info = describe_macro_block(target)
    in_name = input_image or info["input_image"]
    out_name = output_image or info["output_image"]

    if not in_name or not out_name:
        raise PipelineParseError(
            "Could not read the image-in/image-out names from the "
            "RunImageJMacro block. Pass --input-image and --output-image "
            "explicitly. Read: in=%r out=%r" % (in_name, out_name)
        )

    new_block = SHARPEN_BLOCK_TEMPLATE.format(
        num=target["num"], input_image=in_name, output_image=out_name,
        method=method, radius=radius, weight=weight, clip=clip,
    )

    out_lines = list(header)
    for block in blocks:
        if block is target:
            out_lines.extend(new_block.rstrip("\n").split("\n"))
            # Preserve the blank line(s) that separated this block from the
            # next one, so the patched file keeps the original's layout.
            trailing = 0
            for line in reversed(block["settings"]):
                if line.strip():
                    break
                trailing += 1
            out_lines.extend([""] * trailing)
        else:
            out_lines.append(block["header"])
            out_lines.extend(block["settings"])
    patched = "\n".join(out_lines)
    if not patched.endswith("\n"):
        patched += "\n"

    info.update({"module_num": target["num"], "input_image": in_name,
                 "output_image": out_name,
                 "modules_total": len(blocks),
                 "modules_changed": 1})
    return patched, info
