"""Patching must replace exactly one module and touch nothing else."""

import pytest

from cpsharpen.patch_pipeline import (PipelineParseError, patch, split_blocks,
                                      find_imagej_macro_blocks)

PIPELINE = """CellProfiler Pipeline: http://www.cellprofiler.org
Version:5
DateRevision:426
GitHash:
ModuleCount:6
HasImagePlaneDetails:False

Images:[module_num:1|svn_version:'Unknown'|variable_revision_number:2|show_window:False|notes:[]|batch_state:array([], dtype=uint8)|enabled:True|wants_pause:False]
    :
    Filter images?:Images only
    Select the rule criteria:and (extension does isimage)

ColorToGray:[module_num:2|svn_version:'Unknown'|variable_revision_number:4|show_window:False|notes:[]|batch_state:array([], dtype=uint8)|enabled:True|wants_pause:False]
    Select the input image:OrigColor
    Conversion method:Combine
    Name the output image:OrigGray

RunImageJMacro:[module_num:3|svn_version:'Unknown'|variable_revision_number:1|show_window:False|notes:[]|batch_state:array([], dtype=uint8)|enabled:True|wants_pause:False]
    Hidden:1
    Hidden:1
    Hidden:0
    Executable directory:Elsewhere...|C:\\\\Fiji.app
    Executable:ImageJ-win64.exe
    Macro directory:Elsewhere...|C:\\\\macros
    Macro:sharpen.ijm
    Debug mode: Prevent deletion of temporary files:No
    What variable in your macro defines the folder ImageJ should use?:Directory
    Select an image to send to your macro:OrigGray
    What should this image temporarily saved as?:input.tiff
    What is the image filename CellProfiler should load?:output.tiff
    What should CellProfiler call the loaded image?:Sharpened

GaussianFilter:[module_num:4|svn_version:'Unknown'|variable_revision_number:1|show_window:False|notes:[]|batch_state:array([], dtype=uint8)|enabled:True|wants_pause:False]
    Select the input image:Sharpened
    Name the output image:Smoothed
    Sigma:2

MeasureObjectSizeShape:[module_num:5|svn_version:'Unknown'|variable_revision_number:3|show_window:False|notes:[]|batch_state:array([], dtype=uint8)|enabled:True|wants_pause:False]
    Select object sets to measure:Spheroids
    Calculate the Zernike features?:No
    Calculate the advanced features?:No

ExportToSpreadsheet:[module_num:6|svn_version:'Unknown'|variable_revision_number:13|show_window:False|notes:[]|batch_state:array([], dtype=uint8)|enabled:True|wants_pause:False]
    Select the column delimiter:Comma (",")
    Output file location:Default Output Folder|
"""


def test_split_finds_every_module():
    header, blocks = split_blocks(PIPELINE)
    assert [b["name"] for b in blocks] == [
        "Images", "ColorToGray", "RunImageJMacro", "GaussianFilter",
        "MeasureObjectSizeShape", "ExportToSpreadsheet"]
    assert "ModuleCount:6" in "\n".join(header)


def test_patch_preserves_image_names_so_downstream_is_untouched():
    patched, info = patch(PIPELINE)
    assert info["input_image"] == "OrigGray"
    assert info["output_image"] == "Sharpened"
    assert "    Select the input image:OrigGray" in patched
    assert "    Name the output image:Sharpened" in patched
    # GaussianFilter still consumes 'Sharpened' -> nothing downstream changed.
    assert "    Select the input image:Sharpened" in patched


def test_patch_changes_exactly_one_module():
    patched, info = patch(PIPELINE)
    _, before = split_blocks(PIPELINE)
    _, after = split_blocks(patched)
    assert len(before) == len(after) == 6
    assert info["modules_changed"] == 1
    changed = [(b["name"], a["name"]) for b, a in zip(before, after)
               if b["header"] != a["header"] or b["settings"] != a["settings"]]
    assert changed == [("RunImageJMacro", "Sharpen")]


def test_module_numbering_is_preserved():
    patched, _ = patch(PIPELINE)
    _, blocks = split_blocks(patched)
    assert [b["num"] for b in blocks] == [1, 2, 3, 4, 5, 6]
    assert next(b for b in blocks if b["name"] == "Sharpen")["num"] == 3


def test_no_imagej_macro_module_left_behind():
    patched, _ = patch(PIPELINE)
    _, blocks = split_blocks(patched)
    assert find_imagej_macro_blocks(blocks) == []


def test_header_is_preserved_byte_for_byte():
    patched, _ = patch(PIPELINE)
    assert patched.split("\n\n")[0] == PIPELINE.split("\n\n")[0]


def test_refuses_a_pipeline_with_no_macro_module():
    stripped = PIPELINE.replace("RunImageJMacro:", "SomeOtherModule:")
    with pytest.raises(PipelineParseError, match="No RunImageJMacro"):
        patch(stripped)


def test_unsharp_mask_settings_are_written():
    patched, _ = patch(PIPELINE, method="ImageJ Unsharp Mask (Gaussian)",
                       radius=2.5, weight=0.75)
    assert "    Sharpening method:ImageJ Unsharp Mask (Gaussian)" in patched
    assert "    Unsharp mask radius:2.5" in patched
    assert "    Unsharp mask weight:0.75" in patched
