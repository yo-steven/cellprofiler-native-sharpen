"""cpsharpen - command line entry point.

Seven commands. Each one exists because building this exposed a problem that
had no tool.

  patch     Take your existing .cppipe and write a copy with the
            RunImageJMacro sharpening step replaced by the native Sharpen
            plugin. Every other module is copied byte for byte.

  verify    THE MAIN COMMAND. Point it at a folder of your images and your
            original pipeline. It runs both pipelines through CellProfiler,
            matches every object between the two runs, diffs every
            measurement, and prints PASS or FAIL.

  diff      The same engine, generalised: compare ANY two pipelines over the
            same images. Answers "did this change move my numbers?" for a
            setting tweak, a module swap, or a CellProfiler upgrade.

  bench     Measure what the ImageJ round trip costs per image, and project
            the saving across run sizes.

  lint      Find the things in a .cppipe that stop somebody else reproducing
            it: absolute paths, external tool dependencies, undeclared plugins.

  doctor    Diagnose why the plugin is not appearing in CellProfiler's module
            list, by reproducing CellProfiler's own discovery rules.

  selftest  Check the native sharpening maths without needing CellProfiler,
            Fiji, or any images.
"""

import argparse
import glob
import json
import os
import sys

IMAGE_EXTENSIONS = ("*.tif", "*.tiff", "*.TIF", "*.TIFF",
                    "*.png", "*.PNG", "*.jpg", "*.jpeg", "*.JPG")

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
DEFAULT_PLUGINS_DIR = os.path.join(REPO_ROOT, "plugins")


def _count_images(folder):
    total = 0
    for pattern in IMAGE_EXTENSIONS:
        total += len(glob.glob(os.path.join(folder, pattern)))
    return total


# --------------------------------------------------------------------------
def cmd_patch(args):
    from cpsharpen.patch_pipeline import patch, PipelineParseError

    with open(args.pipeline) as handle:
        text = handle.read()
    try:
        patched, info = patch(
            text, method=args.method, radius=args.radius, weight=args.weight,
            clip="Yes" if args.clip else "No",
            input_image=args.input_image, output_image=args.output_image)
    except PipelineParseError as error:
        print("ERROR: %s" % error, file=sys.stderr)
        return 2

    out = args.out or os.path.splitext(args.pipeline)[0] + "_native.cppipe"
    with open(out, "w") as handle:
        handle.write(patched)

    print("Patched pipeline written to: %s" % out)
    print("  Replaced module #%d (RunImageJMacro) with Sharpen"
          % info["module_num"])
    print("  Input image  : %s" % info["input_image"])
    print("  Output image : %s" % info["output_image"])
    print("  Macro it replaced: %s" % (info.get("macro_file") or "(not recorded)"))
    print("  Modules in pipeline: %d, changed: %d"
          % (info["modules_total"], info["modules_changed"]))
    print("")
    print("Next: cpsharpen verify --images <folder> --pipeline %s"
          % args.pipeline)
    return 0


# --------------------------------------------------------------------------
def cmd_verify(args):
    import pandas
    from cpsharpen import compare, report
    from cpsharpen.patch_pipeline import patch, PipelineParseError
    from cpsharpen.runner import find_cellprofiler, run_pipeline

    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)

    n_images = _count_images(args.images)
    if n_images == 0:
        print("ERROR: no images found in %s (looked for %s)"
              % (args.images, ", ".join(IMAGE_EXTENSIONS)), file=sys.stderr)
        return 2

    cellprofiler = find_cellprofiler(args.cellprofiler)
    if not cellprofiler:
        print("ERROR: could not find the 'cellprofiler' executable. Pass "
              "--cellprofiler /path/to/cellprofiler.", file=sys.stderr)
        return 2

    # 1. Derive the native pipeline from the original, unless one was given.
    native_pipeline = args.native_pipeline
    if not native_pipeline:
        with open(args.pipeline) as handle:
            text = handle.read()
        try:
            patched, _info = patch(text, method=args.method, radius=args.radius,
                                   weight=args.weight,
                                   clip="Yes" if args.clip else "No")
        except PipelineParseError as error:
            print("ERROR: %s" % error, file=sys.stderr)
            return 2
        native_pipeline = os.path.join(out_dir, "pipeline_native.cppipe")
        with open(native_pipeline, "w") as handle:
            handle.write(patched)
        print("Derived native pipeline: %s" % native_pipeline)

    # 2. Run both, compare, report. Shared with `diff`: the engine never
    #    needed to know why two pipelines differ.
    from cpsharpen import compare_runs

    plugins = args.plugins_dir or DEFAULT_PLUGINS_DIR
    print("Running CellProfiler twice on %d images ..." % n_images)
    try:
        runs = compare_runs.run_both(cellprofiler, out_dir, args.images, [
            ("imagej", args.pipeline, None),
            ("native", native_pipeline, plugins)])
    except compare_runs.RunFailure as failure:
        print("ERROR: %s" % failure, file=sys.stderr)
        print("  Command: %s" % " ".join(failure.command), file=sys.stderr)
        print("  Log: %s" % failure.log_path, file=sys.stderr)
        print(failure.tail, file=sys.stderr)
        return 3

    csv_a = compare_runs.find_object_csv(runs["imagej"], args.csv_name)
    csv_b = compare_runs.find_object_csv(runs["native"], args.csv_name)
    if not csv_a or not csv_b:
        print("ERROR: could not find exported CSVs. Pass --csv-name "
              "<Spheroids.csv> to name the per-object file.", file=sys.stderr)
        return 3
    print("Comparing:\n  %s\n  %s" % (csv_a, csv_b))

    summary, diff, pairs, df_a, df_b = compare_runs.compare_csvs(
        csv_a, csv_b, rel_tolerance=args.rel_tolerance,
        abs_tolerance=args.abs_tolerance,
        max_match_distance=args.max_match_distance)

    meta = {"n_images": n_images, "input_dir": os.path.abspath(args.images),
            "pipeline_a": os.path.abspath(args.pipeline),
            "pipeline_b": os.path.abspath(native_pipeline),
            "rel_tolerance": args.rel_tolerance,
            "abs_tolerance": args.abs_tolerance}

    text = compare_runs.write_outputs(out_dir, summary, diff, pairs,
                                      df_a, df_b, meta)
    print("")
    print(text)
    print("")
    print("Written to %s: report.txt, report.html, summary.json, "
          "diff_per_column.csv, diff_per_object.csv" % out_dir)
    return 0 if summary["passed"] else 1


# --------------------------------------------------------------------------
def cmd_selftest(args):
    import numpy
    from cpsharpen.imagej_reference import sharpen as reference_sharpen
    from cpsharpen.sharpen_ops import imagej_sharpen

    rng = numpy.random.default_rng(args.seed)
    shapes = [(1, 1), (1, 8), (8, 1), (3, 3), (17, 23), (64, 64)]
    worst = 0.0
    print("Comparing the vectorised implementation used by the CellProfiler")
    print("plugin against a literal transliteration of ImageJ's Java")
    print("FloatProcessor.filter3x3, on random images:")
    print("")
    print("  %-12s %-18s %s" % ("shape", "max |diff|", "bit-identical"))
    for shape in shapes:
        image = rng.random(shape)
        a = imagej_sharpen(image)
        b = reference_sharpen(image)
        d = float(numpy.abs(a - b).max()) if a.size else 0.0
        worst = max(worst, d)
        print("  %-12s %-18.3g %s" % ("x".join(map(str, shape)), d,
                                      "yes" if d == 0.0 else "NO"))
    print("")
    ok = worst == 0.0
    print("Worst difference over all shapes: %.3g" % worst)
    print("RESULT: %s" % ("PASS - bit-identical" if ok else "FAIL"))
    print("")
    print("Note: this proves the two independent implementations of the")
    print("documented algorithm agree. It does NOT replace running 'cpsharpen")
    print("verify' against a real Fiji install on your own images.")
    return 0 if ok else 1


# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
def cmd_doctor(args):
    from cpsharpen import doctor

    checks = doctor.run_all(plugins_dir=args.plugins_dir,
                            cellprofiler=args.cellprofiler,
                            fiji=args.fiji,
                            probe_version=not args.no_version_probe)
    print(doctor.format_report(checks))
    return 1 if any(c.status == doctor.FAIL for c in checks) else 0


# --------------------------------------------------------------------------
def cmd_scaffold(args):
    from cpsharpen import scaffold as scaffold_module

    text, report = scaffold_module.build(
        sharpening="imagej" if args.imagej else "native")
    out = args.out or "protocol_reconstructed.cppipe"
    with open(out, "w") as handle:
        handle.write(text)

    provenance = scaffold_module.format_report(report)
    report_path = os.path.splitext(out)[0] + "_provenance.txt"
    with open(report_path, "w") as handle:
        handle.write(provenance + "\n")

    print("Wrote %s" % out)
    print("Wrote %s" % report_path)
    print("")
    print(provenance)
    return 0


# --------------------------------------------------------------------------
def cmd_install(args):
    from cpsharpen import doctor

    ok, checks = doctor.install_plugin(args.plugins_dir, source=args.source,
                                       dry_run=args.dry_run)
    print(doctor.format_report(checks))
    return 0 if ok else 1


# --------------------------------------------------------------------------
def cmd_lint(args):
    from cpsharpen import lint as lint_module, pipeline_graph

    with open(args.pipeline) as handle:
        text = handle.read()
    plugins = args.plugins_dir or DEFAULT_PLUGINS_DIR
    findings = lint_module.lint(text, expect_version=args.expect_version,
                                plugins_dir=plugins)
    graph = (pipeline_graph.describe(
        pipeline_graph.build(text, plugins_dir=plugins)) if args.graph else None)
    print(lint_module.format_report(findings, args.pipeline, graph=graph))
    if args.json:
        with open(args.json, "w") as handle:
            json.dump([f.as_dict() for f in findings], handle, indent=2)
        print("\nJSON written to %s" % args.json)
    blockers = [f for f in findings if f.severity == lint_module.BLOCKER]
    hazards = [f for f in findings if f.severity == lint_module.HAZARD]
    if args.strict:
        return 1 if (blockers or hazards) else 0
    return 1 if blockers else 0


# --------------------------------------------------------------------------
def cmd_bench(args):
    from cpsharpen import bench

    result = bench.benchmark_components(
        shape=(args.size, args.size), repeats=args.repeats, seed=args.seed)

    if args.fiji_launch_s is not None:
        # Substitute a launch cost the user actually measured for their Fiji.
        measured = args.fiji_launch_s
        result["subprocess_launch_s"] = measured
        result["imagej_path_s"] = (result["tiff_write_s"] + result["tiff_read_s"]
                                   + measured)
        result["saved_per_image_s"] = (result["imagej_path_s"]
                                       - result["native_sharpen_s"])
        result["speedup"] = (result["imagej_path_s"] / result["native_sharpen_s"]
                             if result["native_sharpen_s"] else float("inf"))

    print(bench.format_report(result, counts=tuple(args.project)))
    if args.fiji_launch_s is not None:
        print("")
        print("Launch cost supplied by --fiji-launch-s (%.3f s), replacing the"
              % args.fiji_launch_s)
        print("measured Python-process floor.")
    if args.json:
        with open(args.json, "w") as handle:
            json.dump(result, handle, indent=2)
        print("\nJSON written to %s" % args.json)
    return 0


# --------------------------------------------------------------------------
def cmd_diff(args):
    """Compare any two pipelines. verify is the special case where B is derived."""
    from cpsharpen import compare_runs
    from cpsharpen.runner import find_cellprofiler

    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)

    n_images = _count_images(args.images)
    if n_images == 0:
        print("ERROR: no images found in %s" % args.images, file=sys.stderr)
        return 2

    cellprofiler = find_cellprofiler(args.cellprofiler)
    if not cellprofiler:
        print("ERROR: could not find the 'cellprofiler' executable. Pass "
              "--cellprofiler /path/to/cellprofiler. Run 'cpsharpen doctor' "
              "for a full environment check.", file=sys.stderr)
        return 2

    plugins = args.plugins_dir or DEFAULT_PLUGINS_DIR
    print("Running CellProfiler twice on %d images ..." % n_images)
    try:
        runs = compare_runs.run_both(cellprofiler, out_dir, args.images, [
            ("before", args.before, plugins),
            ("after", args.after, plugins)])
    except compare_runs.RunFailure as failure:
        print("ERROR: %s" % failure, file=sys.stderr)
        print("  Command: %s" % " ".join(failure.command), file=sys.stderr)
        print("  Log: %s" % failure.log_path, file=sys.stderr)
        print(failure.tail, file=sys.stderr)
        return 3

    csv_a = compare_runs.find_object_csv(runs["before"], args.csv_name)
    csv_b = compare_runs.find_object_csv(runs["after"], args.csv_name)
    if not csv_a or not csv_b:
        print("ERROR: could not find exported CSVs. Pass --csv-name.",
              file=sys.stderr)
        return 3

    summary, diff, pairs, df_a, df_b = compare_runs.compare_csvs(
        csv_a, csv_b, rel_tolerance=args.rel_tolerance,
        abs_tolerance=args.abs_tolerance,
        max_match_distance=args.max_match_distance)

    meta = {"n_images": n_images, "input_dir": os.path.abspath(args.images),
            "pipeline_a": os.path.abspath(args.before),
            "pipeline_b": os.path.abspath(args.after),
            "rel_tolerance": args.rel_tolerance,
            "abs_tolerance": args.abs_tolerance}
    text = compare_runs.write_outputs(out_dir, summary, diff, pairs,
                                      df_a, df_b, meta)
    print("")
    print(text)
    print("")
    print("Written to %s" % out_dir)
    return 0 if summary["passed"] else 1


def build_parser():
    parser = argparse.ArgumentParser(
        prog="cpsharpen",
        description="Remove the ImageJ dependency from a CellProfiler spheroid "
                    "pipeline, and prove the results are unchanged.")
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--method", default="ImageJ Sharpen (3x3)",
                        choices=["ImageJ Sharpen (3x3)",
                                 "ImageJ Unsharp Mask (Gaussian)"],
                        help="Which ImageJ sharpening operation to reproduce.")
    common.add_argument("--radius", type=float, default=1.0,
                        help="Unsharp Mask radius (sigma), if that method is used.")
    common.add_argument("--weight", type=float, default=0.6,
                        help="Unsharp Mask weight, if that method is used.")
    common.add_argument("--clip", action="store_true",
                        help="Clip the sharpened image to [0,1]. Off by "
                             "default, matching ImageJ's float behaviour.")

    p = sub.add_parser("patch", parents=[common],
                       help="Write a copy of your pipeline with the ImageJ step replaced.")
    p.add_argument("--pipeline", required=True, help="Your original .cppipe file.")
    p.add_argument("--out", help="Where to write the patched pipeline.")
    p.add_argument("--input-image", help="Override the detected input image name.")
    p.add_argument("--output-image", help="Override the detected output image name.")
    p.set_defaults(func=cmd_patch)

    v = sub.add_parser("verify", parents=[common],
                       help="Run both pipelines on your images and diff every measurement.")
    v.add_argument("--images", required=True, help="Folder of images to analyse.")
    v.add_argument("--pipeline", required=True,
                   help="Your original .cppipe (the one containing RunImageJMacro).")
    v.add_argument("--native-pipeline",
                   help="Optional: a pre-patched pipeline. Derived automatically if omitted.")
    v.add_argument("--out", default="equivalence_results", help="Output folder.")
    v.add_argument("--cellprofiler", help="Path to the cellprofiler executable.")
    v.add_argument("--plugins-dir", help="Folder containing sharpen.py.")
    v.add_argument("--csv-name", help="Name of the per-object CSV, e.g. Spheroids.csv.")
    v.add_argument("--rel-tolerance", type=float, default=1e-6,
                   help="Relative tolerance per measurement (default 1e-6).")
    v.add_argument("--abs-tolerance", type=float, default=1e-9,
                   help="Absolute tolerance per measurement (default 1e-9).")
    v.add_argument("--max-match-distance", type=float, default=None,
                   help="Max centroid distance, in pixels, for two objects to "
                        "be considered the same. Default: unlimited.")
    v.set_defaults(func=cmd_verify)

    d = sub.add_parser("diff",
                       help="Compare ANY two pipelines over the same images.")
    d.add_argument("--before", required=True, help="Baseline .cppipe.")
    d.add_argument("--after", required=True, help="Changed .cppipe.")
    d.add_argument("--images", required=True, help="Folder of images.")
    d.add_argument("--out", default="diff_results", help="Output folder.")
    d.add_argument("--cellprofiler", help="Path to the cellprofiler executable.")
    d.add_argument("--plugins-dir", help="Folder containing any plugin modules used.")
    d.add_argument("--csv-name", help="Name of the per-object CSV.")
    d.add_argument("--rel-tolerance", type=float, default=1e-6)
    d.add_argument("--abs-tolerance", type=float, default=1e-9)
    d.add_argument("--max-match-distance", type=float, default=None)
    d.set_defaults(func=cmd_diff)

    b = sub.add_parser("bench",
                       help="Measure what the ImageJ round trip costs per image.")
    b.add_argument("--size", type=int, default=1024,
                   help="Side length of the synthetic test image (default 1024).")
    b.add_argument("--repeats", type=int, default=10)
    b.add_argument("--seed", type=int, default=0)
    b.add_argument("--fiji-launch-s", type=float, default=None,
                   help="Substitute a launch time you measured for your own "
                        "Fiji, replacing the Python-process floor.")
    b.add_argument("--project", type=int, nargs="+", default=[100, 1000, 5000],
                   help="Run sizes to project the saving across.")
    b.add_argument("--json", help="Also write the raw numbers here.")
    b.set_defaults(func=cmd_bench)

    l = sub.add_parser("lint",
                       help="Find what stops somebody else reproducing a pipeline.")
    l.add_argument("--pipeline", required=True, help="The .cppipe to review.")
    l.add_argument("--plugins-dir",
                   help="Plugin folder to read module inputs/outputs from, so "
                        "a pipeline using a plugin is analysable. Defaults to "
                        "this repository's plugins folder.")
    l.add_argument("--graph", action="store_true",
                   help="Also print the pipeline's image/object dataflow.")
    l.add_argument("--strict", action="store_true",
                   help="Exit non-zero on hazards as well as blockers.")
    l.add_argument("--expect-version", default="4.2.7",
                   help="CellProfiler version the pipeline should have been saved by.")
    l.add_argument("--json", help="Also write the findings here.")
    l.set_defaults(func=cmd_lint)

    sc = sub.add_parser("scaffold",
                        help="Generate the pipeline file the published protocol never included.")
    sc.add_argument("--out", help="Where to write the .cppipe.")
    sc.add_argument("--imagej", action="store_true",
                    help="Keep the RunImageJMacro step instead of the native "
                         "module. Off by default: the native one needs no Fiji.")
    sc.set_defaults(func=cmd_scaffold)

    ins = sub.add_parser("install",
                         help="Copy the plugin into CellProfiler's plugins folder and verify it.")
    ins.add_argument("--plugins-dir",
                     help="The path from CellProfiler > File > Preferences. "
                          "Located automatically if omitted.")
    ins.add_argument("--source", help="Path to sharpen.py, if not this repo's.")
    ins.add_argument("--dry-run", action="store_true",
                     help="Say where it would go without copying.")
    ins.set_defaults(func=cmd_install)

    doc = sub.add_parser("doctor",
                         help="Diagnose why the plugin is not showing up in CellProfiler.")
    doc.add_argument("--plugins-dir",
                     help="The path from CellProfiler > File > Preferences.")
    doc.add_argument("--cellprofiler", help="Path to the cellprofiler executable.")
    doc.add_argument("--fiji", help="Path to the Fiji/ImageJ executable.")
    doc.add_argument("--no-version-probe", action="store_true",
                     help="Skip launching CellProfiler to read its version.")
    doc.set_defaults(func=cmd_doctor)

    s = sub.add_parser("selftest",
                       help="Check the sharpening maths offline. No CellProfiler needed.")
    s.add_argument("--seed", type=int, default=0)
    s.set_defaults(func=cmd_selftest)

    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
