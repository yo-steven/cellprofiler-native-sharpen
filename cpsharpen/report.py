"""Render the equivalence result as plain text and as a standalone HTML page."""

import html

BANNER_PASS = "PASS - the native pipeline reproduces the ImageJ pipeline"
BANNER_FAIL = "FAIL - the two pipelines disagree beyond the configured tolerance"


def text_report(summary, diff, meta, top_n=15):
    lines = []
    add = lines.append
    add("=" * 78)
    add(BANNER_PASS if summary["passed"] else BANNER_FAIL)
    add("=" * 78)
    add("")
    add("What was compared")
    add("-----------------")
    add("  Images analysed          : %s" % meta.get("n_images", "?"))
    add("  Image folder             : %s" % meta.get("input_dir", "?"))
    add("  Pipeline A (ImageJ)      : %s" % meta.get("pipeline_a", "?"))
    add("  Pipeline B (native)      : %s" % meta.get("pipeline_b", "?"))
    add("  Tolerance (relative)     : %g" % meta.get("rel_tolerance", 0))
    add("  Tolerance (absolute)     : %g" % meta.get("abs_tolerance", 0))
    add("")
    add("Objects")
    add("-------")
    add("  Detected by ImageJ run   : %d" % summary["n_objects_imagej"])
    add("  Detected by native run   : %d" % summary["n_objects_native"])
    add("  Matched by centroid      : %d" % summary["n_matched"])
    add("  Unmatched (ImageJ only)  : %d" % summary["n_unmatched_imagej"])
    add("  Unmatched (native only)  : %d" % summary["n_unmatched_native"])
    add("  Largest centroid shift   : %.6g px" % summary["max_centroid_shift_px"])
    add("")
    add("Measurements")
    add("------------")
    add("  Columns compared         : %d" % summary["n_columns_compared"])
    add("  Columns outside tolerance: %d" % summary["n_columns_failing"])
    if summary["worst_column"]:
        add("  Largest relative diff    : %.6g  (%s)"
            % (summary["worst_max_rel_diff"], summary["worst_column"]))
    add("")
    if summary["n_columns_failing"]:
        add("  Columns that failed:")
        for column in summary["failing_columns"]:
            row = diff[diff["column"] == column].iloc[0]
            add("    %-44s max_abs=%.6g  max_rel=%.6g  n_bad=%d"
                % (column, row["max_abs_diff"], row["max_rel_diff"],
                   row["n_exceeding"]))
        add("")
    add("  Largest differences, all columns (top %d by relative difference):" % top_n)
    top = diff.sort_values("max_rel_diff", ascending=False).head(top_n)
    add("    %-44s %14s %14s" % ("column", "max_abs_diff", "max_rel_diff"))
    for _, row in top.iterrows():
        add("    %-44s %14.6g %14.6g"
            % (row["column"], row["max_abs_diff"], row["max_rel_diff"]))
    add("")
    add("How to read this")
    add("----------------")
    add("  A column passes when, for every matched object,")
    add("    |imagej - native| <= abs_tolerance + rel_tolerance * |native|.")
    add("  PASS means: same number of objects, every object matched to one in")
    add("  the other run, and every measurement within tolerance. Nothing")
    add("  downstream of this pipeline - your CSV, Excel or Prism workflow -")
    add("  needs to change.")
    add("")
    add("  Full per-object differences: diff_per_object.csv")
    add("  Per-column summary:          diff_per_column.csv")
    add("=" * 78)
    return "\n".join(lines)


def html_report(summary, diff, meta):
    ok = summary["passed"]
    colour = "#137a4b" if ok else "#a3232a"
    rows = "".join(
        "<tr class='{cls}'><td>{c}</td><td>{n}</td><td>{a:.6g}</td>"
        "<td>{r:.6g}</td><td>{x}</td></tr>".format(
            cls="bad" if not row["passed"] else "",
            c=html.escape(str(row["column"])), n=int(row["n"]),
            a=row["max_abs_diff"], r=row["max_rel_diff"],
            x=int(row["n_exceeding"]))
        for _, row in diff.sort_values("max_rel_diff", ascending=False).iterrows()
    )
    return """<!doctype html>
<html><head><meta charset="utf-8"><title>Pipeline equivalence report</title>
<style>
 body{{font:15px/1.55 -apple-system,Segoe UI,Roboto,sans-serif;margin:0;
      background:#fbfaf9;color:#1c1b19}}
 .wrap{{max-width:1000px;margin:0 auto;padding:40px 24px 80px}}
 .verdict{{background:{colour};color:#fff;padding:22px 26px;border-radius:10px;
      font-size:22px;font-weight:650;letter-spacing:-.01em}}
 h2{{font-size:15px;text-transform:uppercase;letter-spacing:.07em;
      color:#6c665e;margin:36px 0 10px}}
 table{{border-collapse:collapse;width:100%;font-size:13.5px}}
 th,td{{text-align:left;padding:7px 10px;border-bottom:1px solid #e7e3dd}}
 th{{color:#6c665e;font-weight:600}}
 td:nth-child(n+2){{font-variant-numeric:tabular-nums;text-align:right}}
 tr.bad td{{background:#fdf1f1;color:#a3232a}}
 .kv{{display:grid;grid-template-columns:280px 1fr;gap:4px 16px}}
 .kv div:nth-child(odd){{color:#6c665e}}
 .scroll{{overflow-x:auto}}
 code{{background:#f0ece7;padding:1px 5px;border-radius:4px}}
</style></head><body><div class="wrap">
<div class="verdict">{banner}</div>
<h2>What was compared</h2>
<div class="kv">
 <div>Images analysed</div><div>{n_images}</div>
 <div>Image folder</div><div><code>{input_dir}</code></div>
 <div>Pipeline A (ImageJ / RunImageJMacro)</div><div><code>{pa}</code></div>
 <div>Pipeline B (native Sharpen plugin)</div><div><code>{pb}</code></div>
 <div>Relative tolerance</div><div>{rt:g}</div>
 <div>Absolute tolerance</div><div>{at:g}</div>
</div>
<h2>Objects</h2>
<div class="kv">
 <div>Detected by ImageJ run</div><div>{na}</div>
 <div>Detected by native run</div><div>{nb}</div>
 <div>Matched by centroid</div><div>{nm}</div>
 <div>Unmatched (ImageJ only)</div><div>{ua}</div>
 <div>Unmatched (native only)</div><div>{ub}</div>
 <div>Largest centroid shift</div><div>{shift:.6g} px</div>
</div>
<h2>Per-measurement differences ({nfail} of {ncol} outside tolerance)</h2>
<div class="scroll"><table>
<thead><tr><th>Measurement</th><th>n</th><th>max |diff|</th>
<th>max rel diff</th><th># over tol</th></tr></thead>
<tbody>{rows}</tbody></table></div>
<h2>How to read this</h2>
<p>A measurement passes when, for every matched object,
<code>|imagej &minus; native| &le; abs_tol + rel_tol &times; |native|</code>.
A pass means the two pipelines found the same objects in the same places and
measured them the same way, so nothing downstream &mdash; the exported CSV, and
any Excel or Prism workflow built on it &mdash; needs to change.</p>
</div></body></html>""".format(
        colour=colour,
        banner=html.escape(BANNER_PASS if ok else BANNER_FAIL),
        n_images=meta.get("n_images", "?"),
        input_dir=html.escape(str(meta.get("input_dir", "?"))),
        pa=html.escape(str(meta.get("pipeline_a", "?"))),
        pb=html.escape(str(meta.get("pipeline_b", "?"))),
        rt=meta.get("rel_tolerance", 0), at=meta.get("abs_tolerance", 0),
        na=summary["n_objects_imagej"], nb=summary["n_objects_native"],
        nm=summary["n_matched"], ua=summary["n_unmatched_imagej"],
        ub=summary["n_unmatched_native"],
        shift=summary["max_centroid_shift_px"],
        nfail=summary["n_columns_failing"], ncol=summary["n_columns_compared"],
        rows=rows)
