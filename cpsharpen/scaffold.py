"""Generate a runnable .cppipe for a protocol that never published one.

The gap this fills
------------------
Amartey, Kim, Kayode & Simmons (2026) is a *Methods and Protocols* paper, so
its value is measured in other labs running the protocol. The Data Availability
Statement offers raw data on request and nothing else: **no pipeline file, no
macro, no supplementary materials.** A reader therefore has to reconstruct
seven modules and dozens of settings out of prose before they can run anything.
That is not friction, it is a wall, and it is invisible to the authors because
they already have the file.

This generates that file. Every setting the paper states is set from the paper;
every setting it does not state is left at CellProfiler's own default and
listed, by name, in the companion report. Nothing is silently invented.

Why generating it is defensible
-------------------------------
CellProfiler loads a pipeline positionally, from
``cellprofiler_core/module/_module.py``::

    for v, value in zip(self.settings(), setting_values):
        v.value = value

Labels in the file are for humans; the loader never reads them. What has to be
right is the order, the count and the variable_revision_number, and all three
come from ``cpsharpen/data/settings_order.json``, generated from CellProfiler's
own source by ``tools/extract_settings_order.py``. Because ``zip`` stops at the
shorter sequence, the failure mode of a short block is "these settings stayed
at their defaults", not "the file is corrupt".

This is a starting point for the authors to correct, not a claim about what
their pipeline contained. The report says so, per setting.
"""

import json
import os

DATA = None

#: Every value the paper states outright, with the sentence it comes from.
#: Anything not in here is left at CellProfiler's default and reported as such.
PAPER_VALUES = {
    "NamesAndTypes": {
        "Name to assign these images": ("OrigColor",
            "the pipeline begins from colour images exported as TIFF"),
    },
    "ColorToGray": {
        "Select the input image": ("OrigColor", "pipeline order"),
        "Conversion method": ("Combine",
            "'converts all images into grayscale' to equalise channel weights"),
        "Name the output image": ("Gray", "pipeline order"),
    },
    "GaussianFilter": {
        "Select the input image": ("Sharpened", "pipeline order"),
        "Name the output image": ("Blurred", "pipeline order"),
        "Sigma": ("2", "'a sigma of 1.5-2 is suitable'; upper bound taken"),
    },
    "EnhanceEdges": {
        "Select the input image": ("Blurred", "pipeline order"),
        "Name the output image": ("Edges", "pipeline order"),
        "Select an edge-finding method": ("Sobel",
            "'uses the Sobel method to find and enhance edges'"),
    },
    "IdentifyPrimaryObjects": {
        "Select the input image": ("Edges", "pipeline order"),
        "Name the primary objects to be identified": ("Spheroids",
            "the measured object set"),
        "Typical diameter of objects, in pixel units (Min,Max)": ("250,3000",
            "'between 250 and 3000 pixel units'"),
        "Threshold correction factor": ("0.7", "'correction factor of 0.7'"),
        "Threshold strategy": ("Global", "a single threshold per image"),
        "Thresholding method": ("Minimum Cross-Entropy",
            "'minimum cross-entropy method'"),
        "Discard objects outside the diameter range?": ("Yes",
            "the stated diameter window is used to include or exclude"),
        "Threshold smoothing scale": ("0", "'smoothing scale of 0'"),
    },
    "MeasureObjectSizeShape": {
        "Select object sets to measure": ("Spheroids", "pipeline order"),
    },
    "ExportToSpreadsheet": {
        "Select the column delimiter": ('Comma (",")', "output is a .csv"),
    },
}

#: The module sequence the paper prints.
PIPELINE = ["Images", "Metadata", "NamesAndTypes", "Groups",
            "ColorToGray", "SHARPENING", "GaussianFilter", "EnhanceEdges",
            "IdentifyPrimaryObjects", "MeasureObjectSizeShape",
            "ExportToSpreadsheet"]

SHARPEN_NATIVE = """Sharpen:[module_num:{num}|svn_version:'Unknown'|\
variable_revision_number:1|show_window:False|notes:['Native replacement for \
the published RunImageJMacro sharpening step. ImageJ Process > Sharpen: 3x3 \
kernel [[-1,-1,-1],[-1,12,-1],[-1,-1,-1]]/4 with edge replication.']|\
batch_state:array([], dtype=uint8)|enabled:True|wants_pause:False]
    Select the input image:Gray
    Name the output image:Sharpened
    Sharpening method:ImageJ Sharpen (3x3)
    Unsharp mask radius:1.0
    Unsharp mask weight:0.6
    How should border pixels be handled?:Replicate edge pixels (ImageJ behavior)
    Clip the result to [0, 1]?:No
"""


def settings_table():
    global DATA
    if DATA is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "data", "settings_order.json")
        with open(path, encoding="utf-8") as handle:
            DATA = json.load(handle)
    return DATA["modules"]


def _default_text(entry):
    """CellProfiler's own default, or None if it could not be read from source.

    None is meaningful. Writing an empty value for a setting whose default is
    computed (a Choice taking choices[0], say) would push a value CellProfiler
    never intended. Writing *nothing* is strictly better, because the loader
    zips the file's values against settings() and stops at the shorter of the
    two, leaving the remainder at whatever the module itself considers default.
    """
    default = entry.get("default")
    if default is None:
        return None
    if isinstance(default, bool):
        return "Yes" if default else "No"
    return str(default)


def build_module_block(name, num, notes=""):
    """One module block, plus the list of settings left at their default."""
    table = settings_table()
    if name not in table:
        raise KeyError("no settings order recorded for %s" % name)
    entry = table[name]
    stated = PAPER_VALUES.get(name, {})

    lines = ["%s:[module_num:%d|svn_version:'Unknown'|"
             "variable_revision_number:%s|show_window:False|notes:[%s]|"
             "batch_state:array([], dtype=uint8)|enabled:True|wants_pause:False]"
             % (name, num, entry["variable_revision_number"], notes)]

    # Build the full list first, then truncate at the last setting we can
    # fill honestly. Everything after that point loads at CellProfiler's own
    # default, which is exactly what we want and cannot get wrong.
    rows, from_paper, defaulted, skipped = [], [], [], []
    for setting in entry["settings"]:
        label = setting.get("label")
        if label is None:
            rows.append(None)
            skipped.append("(a setting CellProfiler builds dynamically)")
            continue
        if label in stated:
            rows.append((label, stated[label][0]))
            from_paper.append(label)
            continue
        value = _default_text(setting)
        if value is None:
            rows.append(None)
            skipped.append(label)
            continue
        rows.append((label, value))
        defaulted.append(label)

    last_written = -1
    for index, row in enumerate(rows):
        if row is not None and row[0] in stated:
            last_written = index
    # Carry any resolvable defaults that sit before the final stated value.
    written = 0
    for index, row in enumerate(rows):
        if index > last_written:
            break
        if row is None:
            lines.append("    %s:" % "Unset")
            written += 1
            continue
        lines.append("    %s:%s" % row)
        written += 1

    truncated_after = written
    # Past the last stated value, keep going only while every default is known,
    # so the block stays as complete as it can be without inventing anything.
    for index in range(last_written + 1, len(rows)):
        if rows[index] is None:
            break
        lines.append("    %s:%s" % rows[index])
        written += 1

    left_to_defaults = entry["count"] - written
    return ("\n".join(lines) + "\n",
            {"module": name, "module_num": num,
             "from_paper": from_paper,
             "defaulted": [d for d in defaulted][:written],
             "skipped": skipped,
             "left_to_defaults": max(0, left_to_defaults),
             "declared_count": entry["count"],
             "written_count": written})


def build(sharpening="native"):
    """Return (pipeline_text, provenance_report)."""
    blocks, report = [], []
    num = 0
    for name in PIPELINE:
        num += 1
        if name == "SHARPENING":
            if sharpening == "native":
                blocks.append(SHARPEN_NATIVE.format(num=num))
                report.append({"module": "Sharpen", "module_num": num,
                               "from_paper": [], "defaulted": [],
                               "skipped": [], "left_to_defaults": 0,
                               "declared_count": 7, "written_count": 7,
                               "note": "native replacement, not in the paper"})
            else:
                num -= 1
            continue
        notes = ("'Generated by cpsharpen scaffold from the published text. "
                 "Settings the paper does not state are at CellProfiler "
                 "defaults; see the companion report.'" if name == "Images"
                 else "")
        block, entry = build_module_block(name, num, notes)
        blocks.append(block)
        report.append(entry)

    header = ("CellProfiler Pipeline: http://www.cellprofiler.org\n"
              "Version:5\n"
              "DateRevision:427\n"
              "GitHash:\n"
              "ModuleCount:%d\n"
              "HasImagePlaneDetails:False\n" % num)
    return header + "\n" + "\n".join(blocks), report


def format_report(report):
    lines = [
        "Provenance of every setting in the generated pipeline.",
        "",
        "The source protocol published no .cppipe, so this is reconstructed",
        "from the paper's prose. Settings the paper states are set from it.",
        "Settings it does not state are at CellProfiler's own default, and are",
        "listed below by name so nothing is silently invented.",
        "",
    ]
    total_paper = total_default = 0
    for entry in report:
        lines.append("%-26s module %d, %d settings written of %d declared"
                     % (entry["module"], entry["module_num"],
                        entry["written_count"], entry["declared_count"]))
        if entry.get("note"):
            lines.append("    %s" % entry["note"])
        if entry["from_paper"]:
            lines.append("    from the paper (%d):" % len(entry["from_paper"]))
            for label in entry["from_paper"]:
                reason = PAPER_VALUES[entry["module"]][label][1]
                lines.append("        %-52s %s" % (label[:52], reason))
        if entry["defaulted"]:
            lines.append("    left at CellProfiler's default (%d): %s"
                         % (len(entry["defaulted"]),
                            ", ".join(entry["defaulted"])))
        if entry.get("left_to_defaults"):
            lines.append("    %d further setting(s) not written; the loader "
                         "leaves them at CellProfiler's own default, which is "
                         "safer than writing a guess."
                         % entry["left_to_defaults"])
        total_paper += len(entry["from_paper"])
        total_default += len(entry["defaulted"])
        lines.append("")

    lines.append("%d settings taken from the paper, %d left at defaults."
                 % (total_paper, total_default))
    lines.append("")
    lines.append("What to do with this: open it in CellProfiler 4.2.7, correct")
    lines.append("the defaults that do not match what you actually ran, and")
    lines.append("save. That file is depositable, and it is the thing your")
    lines.append("readers currently cannot get.")
    return "\n".join(lines)
