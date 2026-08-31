# Technical report

**Removing the ImageJ dependency from the Amartey et al. spheroid pipeline**

Version 1.0.0 · 24 August 2026

This report is deliberately separate from the code. Its job is to state
precisely what has been established, what has been assumed, and what remains
unproven, so that a reviewer who did the original work can decide in a few
minutes whether any of this is worth their time.

---

## 1. Source and what it actually contains

Amartey, Kim, Kayode & Simmons. *An Open-Source Automated Pipeline for
Quantitative Morphological Analysis of 3D-Bioprinted Cancer Cell Spheroids.*
Methods and Protocols **9**(1):21, 2026. doi:[10.3390/mps9010021](https://doi.org/10.3390/mps9010021).
Open access, CC BY. PMID 41718323. PMC12922002.

Both the MDPI HTML and the PMC record were consulted. **No pipeline file, no
ImageJ macro, no script and no sample images are deposited anywhere.** The Data
Availability Statement reads in full:

> "The raw data supporting the conclusions of this article will be made
> available by the authors on request."

There is no Supplementary Materials section and no code-availability statement.
This is the single most consequential fact in this report: every claim below
that depends on the *exact* configuration of the original pipeline is
necessarily an inference from prose.

### 1.1 Verified from the paper

Each of these appears in the published text.

| # | Item | Value |
|---|---|---|
| V1 | CellProfiler version | **4.2.7** |
| V2 | ImageJ / FIJI version | **2.14.0** |
| V3 | Pipeline shape | 4 input modules (Images, Metadata, NamesAndTypes, Groups) + 7 analysis modules |
| V4 | Module sequence | `ColorToGray` → `RunImageJMacro` → `GaussianFilter` → `EnhanceEdges` → `IdentifyPrimaryObjects` → `MeasureObjectSizeShape` → `ExportToSpreadsheet` |
| V5 | `ColorToGray` purpose | "converts all images into grayscale" to equalise channel weights |
| V6 | `RunImageJMacro` purpose | sharpening, "Sharpening the image enhances contrast in the image and emphasizes object contours"; FIJI must be pre-installed |
| V7 | `GaussianFilter` sigma | **1.5–2** |
| V8 | `EnhanceEdges` method | **Sobel** |
| V9 | `IdentifyPrimaryObjects` diameter | **250–3000** pixel units (min, max) |
| V10 | `IdentifyPrimaryObjects` threshold | **minimum cross-entropy**; smoothing scale **0**; correction factor **0.7** |
| V11 | `MeasureObjectSizeShape` features | "area, perimeter, solidity, and major length axis, among several others" |
| V12 | `ExportToSpreadsheet` output | `.csv` |
| V13 | Microscopy | EVOS M5000 (ThermoFisher), **10×**, exported as **TIFF**; spheroids ≥500 µm from the plate bottom |
| V14 | Headline readout | mesenchymal morphology score = **1 / (FormFactor × Solidity)** |

### 1.2 Inferred, not verified

These are assumptions. Each is flagged in the code at the point where it
matters.

| # | Inference | Basis | Risk if wrong |
|---|---|---|---|
| **I1** | The macro is `run("Sharpen")` | The paper says only "sharpening". `Sharpen` is ImageJ's command of that name and its default sharpening operation. | **This is the largest risk in the project.** If the macro was `Unsharp Mask..`, the pixel maths differs. Mitigated: the plugin implements both, selectable, and `verify` will show the disagreement immediately against the lab's real macro. |
| I2 | Images reach ImageJ as floating-point TIFFs | `RunImageJMacro`'s source calls `skimage.io.imsave(path, image_pixels)` on CellProfiler's float array. ImageJ therefore opens a `FloatProcessor`. | If a `ByteProcessor` were used instead, ImageJ would round and clamp per pixel. The plugin's `--clip` flag covers the clamping half of that case. |
| I3 | The exported per-object CSV is one file per object set | Standard `ExportToSpreadsheet` behaviour. | Only affects file discovery; `--csv-name` overrides it. |
| I4 | Exactly one `RunImageJMacro` module exists | V3/V4 list seven modules with one macro step. | The patcher refuses to run rather than guess if it finds more than one. |
| I5 | The object set is segmented per whole spheroid | V9's 250–3000 px diameter and V14's shape score. | Affects only the centroid-matching defaults. |

Everything in §1.1 was re-derived from the primary text for this report. No
value was carried over from a secondary summary.

---

## 2. What the ImageJ step actually does

Established from the ImageJ source, not from documentation.

`ij/plugin/filter/Filters.java`:

```java
if (arg.equals("sharpen")) {
    ip.setSnapshotCopyMode(true);
    ip.sharpen();
    ip.setSnapshotCopyMode(false);
    return;
}
```

`ij/process/ImageProcessor.java`:

```java
/** Sharpens the image or ROI using a 3x3 convolution kernel. */
public void sharpen() {
    if (width>1) {
        int[] kernel = {-1, -1, -1,
                        -1, 12, -1,
                        -1, -1, -1};
        convolve3x3(kernel);
    }
}
```

`ij/process/FloatProcessor.java`, `convolve3x3` delegates to
`filter3x3(CONVOLVE, kernel)`, which:

- **normalises by the kernel sum**: `for (int i=0; i<kernel.length; i++) scale += kernel[i]; if (scale==0) scale = 1f; scale = 1f/scale;`, here the sum is 12 − 8 = 4, so the divisor is 4;
- **replicates edge pixels** via index clamping (`int p6 = p - (roiX>0 ? 1 : 0);` and equivalents for the top and bottom rows), *not* zero padding;
- **does not clamp the output**: `pixels[p] = sum;`

The native equivalent is therefore exactly

```python
scipy.ndimage.convolve(x, KERNEL / 4.0, mode="nearest")
```

with `mode="nearest"` being SciPy's name for edge replication.

---

## 3. Why a plugin and not a native module

The brief treated this as genuinely open. It was resolved by reading the
CellProfiler 4.2.7 source rather than by assumption, and the answer is: **no
native module or combination of native modules reproduces this operation.**

The kernel is algebraically `I + 2.25 × (I − BoxMean3×3(I))`, an unsharp mask
whose blur is a **uniform 3×3 square box mean** (nine taps of 1/9 each).
CellProfiler 4.2.7's complete module list contains no square box filter.

| Module | Complete option set | Verdict |
|---|---|---|
| `Smooth` | Fit Polynomial, Gaussian Filter, Median Filter, Smooth Keeping Edges, Circular Average Filter, Smooth to Average | "Circular Average Filter" is `centrosome.filter.circular_average_filter`, a MATLAB `fspecial('disk')` pillbox with sub-pixel area weights, corner taps differ from the box by roughly an order of magnitude. Its radius is derived as `object_size/2 + 1`, so the smallest reachable support is larger than 3×3. **No.** |
| `GaussianFilter` | Sigma only, typed `Integer` with `minval=1` | A 3×3 box has variance 2/3, i.e. σ ≈ 0.816, not reachable with an integer sigma ≥ 1. And a Gaussian is not a box regardless. **No.** |
| `ImageMath` | Add, Subtract, Absolute Difference, Multiply, Divide, Average, Minimum, Maximum, Standard Deviation, Invert, Complement, Log transform (×2), None, Combine, Or, And, Not, Equals | Pixelwise only, no spatial kernel of any kind. It can express an unsharp mask's *arithmetic* but cannot produce the blur. **No.** |
| `EnhanceOrSuppressFeatures` | Speckles, Neurites, Dark holes, Circles, Texture, DIC | All morphological (white/black top-hat with disk structuring elements), Hough, or Gaussian-based. Nonlinear; top-hat clips the negative response to zero. **No.** |
| `EnhanceEdges` | Sobel, Prewitt, Roberts, LoG, Canny, Kirsch | All replace the image with an edge map; none adds the high-pass back to the original. **No.** |

The closest achievable native recipe, `Smooth`/Circular Average followed by
`ImageMath` Subtract, fails on four independent counts: kernel shape (pillbox
vs square), kernel size (minimum radius > 1), border handling (CellProfiler
convolves with `mode="constant"`, ImageJ replicates), and clipping
(`ImageMath`'s "set values less than 0 equal to 0" defaults to Yes, which
destroys the negative lobe that sharpening depends on).

A plugin module is therefore the correct architecture, not a convenience.

### 3.1 Version-correct plugin architecture

CellProfiler 4.x's plugin API differs from 3.x. Verified against the `v4.2.7`
tags of `CellProfiler/CellProfiler` and `CellProfiler/core`:

- Base class: `cellprofiler_core.module.ImageProcessing` (backed by
  `_image_processing.py`; **not** in a submodule). It supplies `x_name`
  (`ImageSubscriber`, "Select the input image") and `y_name` (`ImageName`,
  "Name the output image").
- Settings live at `cellprofiler_core.setting.choice.Choice`,
  `cellprofiler_core.setting.text.Float`, `cellprofiler_core.setting.Binary` , 
  these paths changed between CP3 and CP4.
- A subclass must declare `module_name` and `variable_revision_number`, call
  `super().create_settings()`, and return `super().settings() + [..]` in the
  **exact order the settings serialise into the `.cppipe`**. That ordering *is*
  the file format.
- `volumetric()` inherits `True`; this plugin overrides it to `False` because
  the published pipeline is 2-D and a 2-D kernel cannot be applied to a 3-D
  array.
- Discovery matches the lowercased class name to the file stem, so the file
  must remain `sharpen.py`. Loaded via the plugins-directory preference or
  `--plugins-directory` on the CLI.

`RunImageJMacro` itself is `variable_revision_number:1`, category `Advanced`,
and subclasses plain `Module`. Its settings order, three `HiddenCount`s, then
executable/macro settings, then repeated image-in and image-out groups, is
what the patcher reads to recover the input and output image names.

---

## 4. What was built

1. **`plugins/sharpen.py`**, a CP 4.2.x `ImageProcessing` plugin implementing
   ImageJ `Sharpen` exactly, with Unsharp Mask as an alternative (covering
   inference I1), a border-mode setting, and an optional `[0,1]` clip
   (covering I2).
2. **`cpsharpen patch`**, rewrites an existing `.cppipe` in place of shipping
   a reconstructed one. This is a deliberate choice: the paper prints roughly a
   dozen parameter values, while a pipeline of this shape serialises well over
   a hundred setting lines. A hand-written "reproduction" would be mostly
   fabrication wearing the costume of a primary artefact. Patching the lab's
   real file means the two pipelines provably differ in exactly one module , 
   `diff` confirms it.
3. **`cpsharpen verify`**, the equivalence harness, described in §5.
4. **`cpsharpen selftest`**, offline verification of the sharpening maths.

Object matching in `verify` is by **centroid position per image**, not by
`ObjectNumber`. CellProfiler assigns object numbers in label-scan order, so a
sub-pixel intensity change can renumber objects; identity-based matching would
report that renumbering as a large, entirely spurious difference. This detail
is the difference between a harness that is trusted and one that is not.

---

## 5. Validation: what was actually run, and what was not

### 5.1 What ran, with real numbers

**The plugin loads in a real CellProfiler install.** Confirmed on CellProfiler
4.2.8 for Windows: the module appears under Image Processing, its five settings
render, the method defaults to `ImageJ Sharpen (3x3)`, border handling to
`Replicate edge pixels (ImageJ behavior)`, and clipping to `No`, which is the
setting that preserves ImageJ's unclamped float output. The Unsharp Mask
settings are correctly hidden while the Sharpen method is selected, confirming
`visible_settings()` behaves as written.

Note the version. The published protocol used **4.2.7**, and every API claim in
this report was checked against the 4.2.7 source. The loading test above was run
on **4.2.8**, so the plugin is known to load on both. An equivalence run should
still be performed on 4.2.7 to match the protocol exactly; `cpsharpen doctor`
warns when the installed version is not 4.2.7 for that reason.


**Sharpening equivalence, bit-identical.** `cpsharpen selftest` compares the
vectorised SciPy implementation used by the plugin against
`cpsharpen/imagej_reference.py`, a deliberately un-optimised scalar
transliteration of ImageJ's Java `filter3x3` loop with hand-clamped indices.

| Image shape | max abs difference | bit-identical |
|---|---|---|
| 1×1 | 0.0 | yes |
| 1×8 | 0.0 | yes |
| 8×1 | 0.0 | yes |
| 3×3 | 0.0 | yes |
| 17×23 | 0.0 | yes |
| 64×64 | 0.0 | yes |

Worst difference across all shapes: **0.0**. Not "within tolerance", exactly
equal, including the degenerate one-pixel-wide cases where border handling is
the entire computation.

**Unit tests, 33 passing.** Covering the kernel values against the ImageJ
source, edge replication versus zero padding, absence of output clamping
(impulse response 12/4 = 3.0 at the centre and −0.25 adjacent, unclipped),
patch minimality (exactly one module changes, module numbering preserved,
header byte-identical), object matching under deliberate reordering, tolerance
behaviour in both directions, and plugin/standalone constant parity.

### 5.2 What did not run, and why

**The full two-pipeline comparison on real images was not executed.** Two
independent blockers:

1. **No suitable public data exists.** The Broad Bioimage Benchmark Collection
   was searched exhaustively, it contains **no spheroid or organoid dataset at
   all**; every 3-D set there (BBBC024, 027, 029, 031, 035, 046) and BBBC004/005
   are synthetic. The Cell Tracking Challenge 2-D collection is entirely single
   cells. IDR has one organoid study (`idr0092-ostrop-organoid`), confocal
   fluorescence rather than brightfield. The closest real candidates are
   catalogued in `examples/fetch_validation_data.py`: a brain-organoid set
   (Zenodo 10301912, 1400 brightfield images with pixel-level masks, CC BY 4.0)
   and SpheroidJ (Lacalle et al., real tumour spheroids, GPL-3.0). **All of
   them sit at 3–5 µm/px against roughly 0.6 µm/px for a 10× EVOS**, so objects
   run 3–5× smaller in pixels than the pipeline's 250–3000 px range. Run
   unmodified, such a test would measure the threshold, not the segmentation.
   The scientifically closest set (GigaScience 2025, 1,095 manually segmented
   brightfield spheroids) has no resolving public download.
2. **The build environment has allowlisted network egress.** Zenodo, GitHub
   release assets and `data.broadinstitute.org` are all unreachable from it, so
   even the imperfect candidates could not be pulled. This is stated as a fact
   about where this was built, not offered as an excuse.

**No synthetic images were substituted.** Generating plausible-looking blobs and
reporting agreement on them would produce numbers that look like validation and
prove nothing, since both pipelines would be fed the same synthetic input and
the sharpening equivalence is already established analytically.
`examples/fetch_validation_data.py` downloads the real candidates on a machine
with open internet, with each set's licence and known mismatch printed
alongside it.

---

## 6. What this does and does not prove

**Established:**

- The paper's pipeline depends on ImageJ through `RunImageJMacro`, a
  subprocess round-trip plus an install-time dependency on a hard-coded Fiji
  path, not a missing algorithm.
- ImageJ's `Process > Sharpen` is a fully specified 3×3 convolution, read from
  the ImageJ source: kernel `[[-1,-1,-1],[-1,12,-1],[-1,-1,-1]]`, divisor 4,
  edge replication, no output clamping.
- No CellProfiler 4.2.7 native module or combination reproduces it, for four
  independent reasons.
- The plugin's implementation is bit-identical to an independent
  transliteration of ImageJ's Java, across every image shape tested including
  the degenerate border cases.
- Patching a `.cppipe` changes exactly one module and preserves every other
  byte, so the CSV schema, and therefore any Excel or Prism workflow built on
  it, cannot change.

**Not established, and requiring the lab's own images:**

- **That the macro being replaced is `run("Sharpen")`.** This is inference I1.
  If the lab used Unsharp Mask, the plugin has that mode, but the default is
  wrong and `verify` will say so on the first run. *Sending the actual macro
  text settles this in one line.*
- **That the two pipelines agree end to end on real spheroid images.** Exact
  agreement on the sharpening step is necessary but not sufficient:
  `IdentifyPrimaryObjects` thresholds globally, so a float difference of order
  1e-16 could in principle move a boundary pixel and change an object's area by
  one pixel. Whether that ever happens on real data is exactly what `verify`
  measures, and it has not been measured.
- **That segmentation is stable across their acquisition conditions.** Nothing
  here speaks to that; it was not in scope.

**The honest summary:** the algorithmic claim is proven; the end-to-end claim
is built, testable, and untested. `cpsharpen verify --images <their folder>`
is a single command that closes that gap on their machine in one run, and its
output is a PASS/FAIL banner that needs no code reading to interpret. That
command existing, and being trustworthy, is the actual contribution here, the
plugin is comparatively easy.

---

## 7. Reproducing this report's numbers

```bash
pip install -e .
cpsharpen selftest        # §5.1 table
pytest tests -q           # 33 tests
```

Neither needs CellProfiler, Fiji, or any images.
