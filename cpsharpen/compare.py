"""Match objects between two CellProfiler runs and diff every measurement."""

import math
import numpy
import pandas

#: Columns that are bookkeeping rather than measurements.
ID_COLUMNS = ("ImageNumber", "ObjectNumber")

#: Centroid column names CellProfiler writes for MeasureObjectSizeShape.
CENTROID_X = ("Location_Center_X", "AreaShape_Center_X")
CENTROID_Y = ("Location_Center_Y", "AreaShape_Center_Y")


def _pick(df, candidates):
    for c in candidates:
        if c in df.columns:
            return c
    return None


def match_objects(df_a, df_b, max_distance=None):
    """Pair objects between two runs, per image, by nearest centroid.

    Returns ``(pairs, unmatched_a, unmatched_b)`` where ``pairs`` is a list of
    ``(index_in_a, index_in_b, distance)``.

    Matching by centroid rather than by ObjectNumber matters: CellProfiler
    numbers objects by label order, and a sub-pixel intensity change can
    reorder them. Position-based matching means a reordering is reported as
    what it is (identical objects) rather than as a large spurious diff.
    """
    xa, ya = _pick(df_a, CENTROID_X), _pick(df_a, CENTROID_Y)
    xb, yb = _pick(df_b, CENTROID_X), _pick(df_b, CENTROID_Y)
    if not all((xa, ya, xb, yb)):
        raise ValueError(
            "Could not find centroid columns in the exported CSVs. Looked for "
            "%s / %s." % (CENTROID_X, CENTROID_Y)
        )

    pairs, unmatched_a, unmatched_b = [], [], []
    images = sorted(set(df_a["ImageNumber"]).union(set(df_b["ImageNumber"])))

    for image_number in images:
        sub_a = df_a[df_a["ImageNumber"] == image_number]
        sub_b = df_b[df_b["ImageNumber"] == image_number]
        used_b = set()
        for ia, row_a in sub_a.iterrows():
            best_ib, best_d = None, math.inf
            for ib, row_b in sub_b.iterrows():
                if ib in used_b:
                    continue
                d = math.hypot(row_a[xa] - row_b[xb], row_a[ya] - row_b[yb])
                if d < best_d:
                    best_ib, best_d = ib, d
            if best_ib is None or (max_distance is not None and best_d > max_distance):
                unmatched_a.append(ia)
            else:
                used_b.add(best_ib)
                pairs.append((ia, best_ib, best_d))
        unmatched_b.extend(ib for ib in sub_b.index if ib not in used_b)

    return pairs, unmatched_a, unmatched_b


def diff_measurements(df_a, df_b, pairs, rel_tolerance=1e-6, abs_tolerance=1e-9):
    """Per-column diff over matched object pairs.

    A column passes when, for every matched pair,
    ``|a - b| <= abs_tolerance + rel_tolerance * |b|``.
    """
    ia = [p[0] for p in pairs]
    ib = [p[1] for p in pairs]

    numeric_a = df_a.select_dtypes(include=[numpy.number])
    shared = [c for c in numeric_a.columns
              if c in df_b.columns and c not in ID_COLUMNS]

    rows = []
    for column in sorted(shared):
        a = pandas.to_numeric(df_a.loc[ia, column], errors="coerce").to_numpy(float)
        b = pandas.to_numeric(df_b.loc[ib, column], errors="coerce").to_numpy(float)
        finite = numpy.isfinite(a) & numpy.isfinite(b)
        nan_mismatch = int((numpy.isnan(a) != numpy.isnan(b)).sum())
        a_f, b_f = a[finite], b[finite]

        if a_f.size == 0:
            rows.append({"column": column, "n": 0, "max_abs_diff": numpy.nan,
                         "max_rel_diff": numpy.nan, "n_exceeding": 0,
                         "nan_mismatch": nan_mismatch, "passed": nan_mismatch == 0})
            continue

        abs_diff = numpy.abs(a_f - b_f)
        denom = numpy.maximum(numpy.abs(b_f), numpy.finfo(float).tiny)
        rel_diff = abs_diff / denom
        allowed = abs_tolerance + rel_tolerance * numpy.abs(b_f)
        exceeding = int((abs_diff > allowed).sum())

        rows.append({
            "column": column,
            "n": int(a_f.size),
            "max_abs_diff": float(abs_diff.max()),
            "max_rel_diff": float(rel_diff.max()),
            "n_exceeding": exceeding,
            "nan_mismatch": nan_mismatch,
            "passed": exceeding == 0 and nan_mismatch == 0,
        })

    return pandas.DataFrame(rows)


def mesenchymal_score(df):
    """1 / (FormFactor * Solidity), the paper's headline readout.

    Returned as a Series aligned to ``df``'s index, or None if the required
    columns are absent.
    """
    ff = "AreaShape_FormFactor"
    sol = "AreaShape_Solidity"
    if ff not in df.columns or sol not in df.columns:
        return None
    denom = df[ff].astype(float) * df[sol].astype(float)
    return 1.0 / denom.replace(0.0, numpy.nan)


def summarize(df_a, df_b, diff, pairs, unmatched_a, unmatched_b):
    """Overall pass/fail plus the numbers a reviewer will actually look at."""
    failing = diff[~diff["passed"]]
    counts_match = len(df_a) == len(df_b)
    passed = (
        counts_match
        and not unmatched_a
        and not unmatched_b
        and failing.empty
    )
    max_centroid_shift = max((p[2] for p in pairs), default=0.0)
    return {
        "passed": bool(passed),
        "n_objects_imagej": int(len(df_a)),
        "n_objects_native": int(len(df_b)),
        "object_counts_match": bool(counts_match),
        "n_matched": len(pairs),
        "n_unmatched_imagej": len(unmatched_a),
        "n_unmatched_native": len(unmatched_b),
        "max_centroid_shift_px": float(max_centroid_shift),
        "n_columns_compared": int(len(diff)),
        "n_columns_failing": int(len(failing)),
        "failing_columns": failing["column"].tolist(),
        "worst_column": (
            diff.loc[diff["max_rel_diff"].idxmax(), "column"]
            if len(diff) and diff["max_rel_diff"].notna().any() else None
        ),
        "worst_max_rel_diff": (
            float(diff["max_rel_diff"].max())
            if len(diff) and diff["max_rel_diff"].notna().any() else None
        ),
    }
