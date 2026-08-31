"""Run two pipelines over the same images and diff every measurement.

This is the engine underneath three commands:

  verify   one specific swap: ImageJ step out, native module in
  diff     any two pipelines at all
  sweep    one pipeline against itself with one setting changed

The engine never needed to know *why* two pipelines differ. It runs both,
pairs objects by position, and reports which measurements moved. Lifting it out
of the ImageJ-specific command is what turns a one-off patch into a tool the
lab can point at any pipeline change they make, including a CellProfiler
upgrade years from now.

Objects are paired by centroid, not by ObjectNumber. CellProfiler numbers
objects in label order, so a sub-pixel intensity change can renumber them; a
comparison keyed on ObjectNumber would report that renumbering as an enormous
difference and cry wolf on a change that moved nothing.
"""

import glob
import json
import os

DEFAULT_IMAGE_EXTENSIONS = ("*.tif", "*.tiff", "*.TIF", "*.TIFF",
                            "*.png", "*.PNG", "*.jpg", "*.jpeg", "*.JPG")


def count_images(folder, extensions=DEFAULT_IMAGE_EXTENSIONS):
    return sum(len(glob.glob(os.path.join(folder, p))) for p in extensions)


def find_object_csv(folder, csv_name=None):
    """Locate the per-object export, preferring it over Image/Experiment files."""
    if csv_name:
        path = os.path.join(folder, csv_name)
        return path if os.path.exists(path) else None
    candidates = sorted(glob.glob(os.path.join(folder, "*.csv")))
    objects = [c for c in candidates
               if os.path.basename(c) not in ("Image.csv", "Experiment.csv")]
    return (objects or candidates or [None])[0]


class RunFailure(RuntimeError):
    """CellProfiler exited non-zero. Carries the log path for the message."""

    def __init__(self, label, code, command, log_path, tail):
        super().__init__("CellProfiler [%s] exited %d" % (label, code))
        self.label, self.code = label, code
        self.command, self.log_path, self.tail = command, log_path, tail


def run_both(cellprofiler, out_dir, images, specs):
    """Run each (label, pipeline, plugins_dir) spec into its own output folder.

    Returns {label: output_folder}. Raises RunFailure on the first non-zero
    exit, with the log path attached so the caller can point at it.
    """
    from cpsharpen.runner import run_pipeline

    runs = {}
    for label, pipeline, plugins in specs:
        target = os.path.join(out_dir, label)
        log_path = os.path.join(out_dir, "cellprofiler_%s.log" % label)
        code, output, command = run_pipeline(
            cellprofiler, pipeline, images, target,
            plugins_dir=plugins, log_path=log_path)
        if code != 0:
            raise RunFailure(label, code, command, log_path, (output or "")[-2000:])
        runs[label] = target
    return runs


def compare_csvs(csv_a, csv_b, rel_tolerance=1e-6, abs_tolerance=1e-9,
                 max_match_distance=None):
    """Pair objects between two exports and diff every shared numeric column.

    Returns (summary_dict, diff_dataframe, pairs, df_a, df_b).
    """
    import numpy
    import pandas
    from cpsharpen import compare

    df_a = pandas.read_csv(csv_a)
    df_b = pandas.read_csv(csv_b)

    pairs, unmatched_a, unmatched_b = compare.match_objects(
        df_a, df_b, max_distance=max_match_distance)
    diff = compare.diff_measurements(
        df_a, df_b, pairs, rel_tolerance=rel_tolerance,
        abs_tolerance=abs_tolerance)
    summary = compare.summarize(df_a, df_b, diff, pairs, unmatched_a, unmatched_b)

    # The paper's headline readout gets a line of its own, whatever else moved.
    score_a = compare.mesenchymal_score(df_a)
    score_b = compare.mesenchymal_score(df_b)
    if score_a is not None and score_b is not None and pairs:
        a = score_a.loc[[p[0] for p in pairs]].to_numpy(float)
        b = score_b.loc[[p[1] for p in pairs]].to_numpy(float)
        finite = numpy.isfinite(a) & numpy.isfinite(b)
        summary["mesenchymal_score_max_abs_diff"] = (
            float(numpy.abs(a[finite] - b[finite]).max()) if finite.any() else None)
        summary["mesenchymal_score_mean_a"] = (
            float(a[finite].mean()) if finite.any() else None)
        summary["mesenchymal_score_mean_b"] = (
            float(b[finite].mean()) if finite.any() else None)

    return summary, diff, pairs, df_a, df_b


def write_outputs(out_dir, summary, diff, pairs, df_a, df_b, meta):
    """Write the five result files. Returns the plain-text report."""
    import pandas
    from cpsharpen import report

    diff.to_csv(os.path.join(out_dir, "diff_per_column.csv"), index=False)

    per_object = [{"ImageNumber": df_a.loc[ia, "ImageNumber"],
                   "ObjectNumber_a": df_a.loc[ia, "ObjectNumber"],
                   "ObjectNumber_b": df_b.loc[ib, "ObjectNumber"],
                   "centroid_shift_px": distance}
                  for ia, ib, distance in pairs]
    pandas.DataFrame(per_object).to_csv(
        os.path.join(out_dir, "diff_per_object.csv"), index=False)

    text = report.text_report(summary, diff, meta)
    with open(os.path.join(out_dir, "report.txt"), "w") as handle:
        handle.write(text + "\n")
    with open(os.path.join(out_dir, "report.html"), "w") as handle:
        handle.write(report.html_report(summary, diff, meta))
    with open(os.path.join(out_dir, "summary.json"), "w") as handle:
        json.dump({"summary": summary, "meta": meta}, handle, indent=2)
    return text
