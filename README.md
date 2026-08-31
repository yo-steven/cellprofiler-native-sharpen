# cellprofiler-native-sharpen

Removes the ImageJ/Fiji dependency from the CellProfiler spheroid-morphology
pipeline in [Amartey, Kim, Kayode & Simmons (2026), *Methods and Protocols*
9(1):21](https://doi.org/10.3390/mps9010021), and, more importantly, proves
that removing it changes nothing downstream.

The published pipeline uses CellProfiler's `RunImageJMacro` module to shell out
to a separately installed Fiji for one sharpening step. That means every
analysis machine needs a Fiji install at a hard-coded path, and every image
makes two TIFF round-trips through a subprocess. This project replaces that
step with a native CellProfiler plugin module and ships a harness that verifies
the swap on your own images.

**Nothing downstream changes.** Same module sequence, same object identities,
same CSV columns in the same order. Your existing Excel or Prism workflow keeps
working with zero edits.

---

## 5-minute quickstart

```bash
git clone <this repo> && cd cellprofiler-native-sharpen
pip install -e .

# 1. Does the maths check out? No CellProfiler, no Fiji, no images needed.
cpsharpen selftest

# 2. Rewrite your pipeline, replacing the ImageJ step.
cpsharpen patch --pipeline /path/to/your_pipeline.cppipe

# 3. Prove it. Point at a folder of your images.
cpsharpen verify \
    --images   /path/to/your/spheroid/images \
    --pipeline /path/to/your_pipeline.cppipe \
    --out      equivalence_results
```

Step 3 prints a verdict and writes `equivalence_results/report.html`. Exit code
is `0` on PASS and `1` on FAIL, so it drops straight into CI.

```
==============================================================================
PASS - the native pipeline reproduces the ImageJ pipeline
==============================================================================

Objects
-------
  Detected by ImageJ run   : 48
  Detected by native run   : 48
  Matched by centroid      : 48
  Largest centroid shift   : 0 px

Measurements
------------
  Columns compared         : 41
  Columns outside tolerance: 0
```

**Verified loading.** The module has been confirmed to load and render its
settings in **CellProfiler 4.2.8 on Windows**, showing the correct method,
border-handling and clipping defaults, with the Unsharp Mask settings correctly
hidden for the Sharpen method. The plugin's API usage was separately checked
against the CellProfiler **4.2.7** source, which is the version the protocol
used, so it targets 4.2.7 and is known to load on 4.2.8.

To install the plugin permanently, copy `plugins/sharpen.py` into your
CellProfiler plugins folder (**Preferences → CellProfiler plugins directory**),
or pass `--plugins-directory /path/to/plugins` on the command line. Restart
CellProfiler and `Sharpen` appears under **Image Processing**.

---

## The seven commands

| Command | Needs | Does |
|---|---|---|
| `cpsharpen scaffold` | Python only | Generates the pipeline file the published protocol never included, from the paper's own text, with every setting's provenance reported. |
| `cpsharpen install` | Python only | Copies the plugin into CellProfiler's plugins folder and verifies it landed somewhere CellProfiler will actually look. |
| `cpsharpen doctor` | Python only | Diagnoses why the plugin is not appearing in CellProfiler's module list, by reproducing CellProfiler's own discovery rules. |
| `cpsharpen selftest` | Python only | Checks the vectorised sharpening against a line-by-line transliteration of ImageJ's Java source. |
| `cpsharpen lint` | Python only | Reads the pipeline as a dataflow graph and reviews it: broken connections, silently shadowed names, dead steps, absolute paths, external tool dependencies, undeclared plugins. |
| `cpsharpen bench` | Python only | Measures what the ImageJ round trip costs per image and projects the saving across run sizes. |
| `cpsharpen patch` | Python only | Writes a copy of your `.cppipe` with `RunImageJMacro` swapped for `Sharpen`. One module changes; the rest is byte-identical. |
| `cpsharpen verify` | CellProfiler 4.2.7 + your Fiji | Runs **both** pipelines on your images and diffs every measurement of every object. |
| `cpsharpen diff` | CellProfiler 4.2.7 | Generalises `verify` to any two pipelines: did this change move my numbers? Useful the day you upgrade CellProfiler. |

`verify` is the point of this repository. Everything else is in service of it,
or a consequence of having built it.

### The protocol has no pipeline file, and that is the real barrier

The Data Availability Statement offers raw data on request and nothing else.
There is **no `.cppipe`, no macro and no supplementary material**, so a reader
who wants to run this protocol has to reconstruct eleven modules and eighty-one
settings out of prose before anything executes. That is not friction, it is a
wall, and it is invisible to the authors because they already have the file.

```bash
cpsharpen scaffold --out protocol_reconstructed.cppipe
```

That writes a loadable pipeline plus a provenance report naming, per setting,
whether the value came from the paper or from CellProfiler's own default.
Twenty-seven settings are stated in the paper; the rest are defaults, and every
one of them is listed by name. Nothing is invented.

This is defensible because CellProfiler loads pipelines positionally, from
`cellprofiler_core/module/_module.py`:

```python
for v, value in zip(self.settings(), setting_values):
    v.value = value
```

Labels in the file are for humans; the loader never reads them. What must be
right is the order, the count and the `variable_revision_number`, and all three
come from `cpsharpen/data/settings_order.json`, generated from CellProfiler's
source by `tools/extract_settings_order.py`. Because `zip` stops at the shorter
sequence, a block that omits a setting loads it at the module's own default
rather than corrupting the file. That is why the generator writes nothing where
it cannot resolve a value honestly.

**What to do with it:** open it in CellProfiler 4.2.7, correct the defaults that
do not match what was actually run, and save. That file is depositable, and it
is the thing the paper's readers currently cannot get.

### Installing the plugin

```bash
cpsharpen install
```

That locates CellProfiler's plugins folder, copies `sharpen.py` into it, and
re-checks it against CellProfiler's discovery rules. Pass `--plugins-dir` with
the value from **File > Preferences** to be certain it lands in the folder your
install actually scans.

Copying into the folder CellProfiler already scans is deliberately preferred
over repointing the preference at this repository. The preference is easy to set
to a *file* rather than a folder, in which case `os.path.isdir()` is False and
CellProfiler scans nothing without complaining; it is easy to leave unsaved; and
if the repository sits in OneDrive or another sync-on-demand folder, the file may
be a placeholder that Python cannot read. `install` handles all three, including
correcting a file path to its folder and telling you why that mattered.

### If the module does not appear in CellProfiler

CellProfiler scans one directory at startup. If the path is unset or wrong,
`plugin_list` returns an empty list and **says nothing**, so the module is
simply missing with no error to explain it. `doctor` reproduces each of
CellProfiler's own rules and reports which one is not satisfied:

```bash
cpsharpen doctor --plugins-dir "<the path from File > Preferences>"
```

It checks that the directory exists, that `sharpen.py` is in it, that the
filename survives CellProfiler's `[!_]*.py` glob, that the class name
lowercases to the file stem (which is how `find_cpmodule` matches), and that
`module_name` agrees with the filename (which CellProfiler asserts at load).
Every failure prints its remedy.

### Removing Fiji is a throughput change, not housekeeping

Per image, `RunImageJMacro` writes a float TIFF to disk, launches a JVM as a
subprocess, and reads the result back. The convolution itself is microseconds.
Everything around it is overhead, and all of it is serial.

```bash
cpsharpen bench --size 1024 --fiji-launch-s 3.2
```

`--fiji-launch-s` substitutes a launch time you measured for your own Fiji; the
default is the cost of starting a Python interpreter that exits immediately,
which is a strict floor rather than an estimate. Removing the subprocess also
removes the only serial step in the pipeline, so batch runs become
parallelisable. That is not counted in the projection.

### A pipeline is a graph, and it can be broken without being invalid

```bash
cpsharpen lint --pipeline your_pipeline.cppipe --graph
```

Modules consume images and object sets *by name* and produce others by name, so
a pipeline can be perfectly well-formed and still wrong. `lint` builds that graph
and checks it:

| Rule | Catches |
|---|---|
| `undefined-input` | a module reads a name nothing produces, usually a typo. Suggests the nearest real name. |
| `forward-reference` | a module reads a name that a *later* module produces |
| `shadowed-output` | two modules produce the same name, so the second silently replaces the first |
| `unused-output` | a step runs on every image and nothing reads its result |
| `absolute-path` | a path that exists on one machine, which is the usual reason a shared pipeline fails |
| `external-tool` | the reader must install a second program before anything runs |
| `undeclared-plugin` | a module the reader has to obtain separately and is never told about |
| `module-count-mismatch`, `module-numbering` | the file was edited by something other than CellProfiler |

Which settings name inputs and which name outputs is not hand-written. It is
generated from CellProfiler's own source by `tools/extract_module_io.py`, which
resolves class inheritance, so `GaussianFilter` inherits its I/O from
`ImageProcessing` and `IdentifyPrimaryObjects` gets the renamed
`"Name the primary objects to be identified"`. Reading only the module files
finds 65 of 90 modules; resolving inheritance finds 87, plus the full 95-name
roster.

The same scanner reads *your* plugins at run time, so a pipeline that uses one is
analysable rather than reported as broken downstream of it:

```bash
cpsharpen lint --pipeline your_pipeline.cppipe --plugins-dir /path/to/plugins
```

Without that, a name it cannot account for is reported as a hazard rather than a
blocker, because an unreadable module upstream may well be the producer. Unproven
is not the same as wrong.

Two example pipelines ship with the hazards seeded deliberately:

```bash
cpsharpen lint  --pipeline examples/demo_pipeline_with_hazards.cppipe   # 2 blockers
cpsharpen patch --pipeline examples/demo_pipeline_with_hazards.cppipe --out fixed.cppipe
cpsharpen lint  --pipeline fixed.cppipe --plugins-dir plugins           # clean

cpsharpen lint  --pipeline examples/demo_pipeline_broken_graph.cppipe --graph
#   a misspelled image name, a reused output name, a dead step,
#   and a header that disagrees with the body
```

`--strict` exits non-zero on hazards as well as blockers, for CI.

---

## What the original three commands do

| Command | Needs | Does |
|---|---|---|
| `cpsharpen selftest` | Python only | Checks the vectorised sharpening against a line-by-line transliteration of ImageJ's Java source. |
| `cpsharpen patch` | Python only | Writes a copy of your `.cppipe` with `RunImageJMacro` swapped for `Sharpen`. One module changes; the rest is byte-identical. |
| `cpsharpen verify` | CellProfiler 4.2.7 + your Fiji | Runs **both** pipelines on your images and diffs every measurement of every object. |

`verify` is the point of this repository. Everything else is in service of it.

### How `verify` decides PASS or FAIL

1. Runs your original pipeline (via `cellprofiler -c -r`) into one folder.
2. Runs the patched pipeline, with `--plugins-directory`, into another.
3. Reads both exported CSVs.
4. Pairs objects **by centroid position, per image**, not by `ObjectNumber`.
   CellProfiler numbers objects in label order, so a sub-pixel intensity change
   can renumber them; matching by position means a renumbering is correctly
   reported as *no difference* rather than as a large spurious one.
5. For every shared numeric column, checks
   `|imagej − native| ≤ abs_tol + rel_tol × |native|`
   over all matched objects. Defaults: `rel_tol = 1e-6`, `abs_tol = 1e-9`.
6. PASS requires all three: equal object counts, every object matched, every
   column within tolerance.

The paper's headline readout, the mesenchymal morphology score
`1 / (FormFactor × Solidity)`, gets its own line in `summary.json`.

Useful flags:

```
--rel-tolerance 1e-4          loosen the per-measurement tolerance
--max-match-distance 5        refuse to pair objects more than 5 px apart
--csv-name Spheroids.csv      name the per-object CSV explicitly
--cellprofiler /path/to/exe   if `cellprofiler` is not on PATH
--method "ImageJ Unsharp Mask (Gaussian)"   if your macro used Unsharp Mask
```

Outputs, all in `--out`: `report.txt`, `report.html`, `summary.json`,
`diff_per_column.csv`, `diff_per_object.csv`, and the raw CellProfiler logs.

---

## Why this is exact, and not an approximation

ImageJ's `Process > Sharpen` is a fixed 3×3 integer convolution. From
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

`convolve3x3` calls `filter3x3(CONVOLVE, kernel)`, which in `FloatProcessor`
normalises by the kernel sum (here 12 − 8 = **4**), clamps pixel indices at the
border (**edge replication**, not zero padding), and does **no** output
clamping. CellProfiler hands `RunImageJMacro` floating-point TIFFs, so this
float path is the one that actually runs.

That is exactly:

```python
scipy.ndimage.convolve(x, KERNEL / 4.0, mode="nearest")
```

`cpsharpen selftest` confirms this against an independent scalar
transliteration of the Java loop: **bit-identical, max difference 0.0** across
every image shape tested, including the 1×1, 1×N and N×1 border cases.

### Why not just use a built-in CellProfiler module?

This was checked, not assumed. The kernel is algebraically
`I + 2.25 × (I − BoxMean3×3(I))`, an unsharp mask whose blur is a **uniform
3×3 square box mean**. CellProfiler 4.2.7 ships no square box filter:

- **`Smooth` → Circular Average Filter** is a pillbox (`fspecial('disk')`) with
  sub-pixel area weights, and its minimum reachable radius is above 1.
- **`GaussianFilter`** takes an *integer* sigma ≥ 1; a 3×3 box has σ ≈ 0.816.
- **`ImageMath`** has no spatial kernel at all, it can express the arithmetic
  of an unsharp mask but cannot produce the blur.
- **`EnhanceOrSuppressFeatures`** is morphological (top-hat, Hough), nonlinear,
  and clips its negative response.
- **`EnhanceEdges`** returns an edge map; it never adds the high-pass back.

Full module-by-module reasoning: `docs/REPORT.md` §3.

---

## Requirements

- CellProfiler **4.2.7** (the version the paper used) for `verify`
- Python 3.8+, NumPy, SciPy, pandas
- A Fiji install for the ImageJ side of the comparison only

`pip install -r requirements.txt` pins the versions CellProfiler 4.2.7 itself
pins, so installing alongside it moves nothing. `environment.yml` and
`Dockerfile` give reproducible environments.

## Continuous integration

The workflow lives at `ci/tests.yml.example` rather than
`.github/workflows/tests.yml`, because GitHub rejects a push containing a
workflow file unless the pushing credential carries the `workflow` OAuth scope.
Instructions for enabling it are at the top of that file. It runs the suite on
Linux, Windows and macOS against Python 3.8 and 3.11, plus `selftest`,
`doctor`, and regression checks that the linter still catches the seeded bugs
and that the generated pipeline still lints clean.

## Tests

```bash
pytest tests           # 115 tests
python tests/run_tests.py   # same suite, no pytest needed
```

## Honest scope

`docs/REPORT.md` states what was verified from the paper, what was inferred,
what the validation does and does not establish, and what still needs the
lab's own images to settle. Read it before relying on any of this.

## License

BSD 3-Clause, matching CellProfiler's own license.

## Citing

If this is useful, please cite the source protocol:

> Amartey, Kim, Kayode & Simmons. *An Open-Source Automated Pipeline for
> Quantitative Morphological Analysis of 3D-Bioprinted Cancer Cell Spheroids.*
> Methods and Protocols 9(1):21, 2026. doi:10.3390/mps9010021
