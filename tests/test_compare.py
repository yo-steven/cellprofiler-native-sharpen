"""The comparison engine must catch real disagreement and forgive reordering."""

import numpy
import pandas
import pytest

from cpsharpen import compare


def frame(n=5, seed=0, area_offset=0.0, jitter=0.0, order=None):
    rng = numpy.random.default_rng(seed)
    x = numpy.linspace(50, 450, n)
    y = numpy.linspace(60, 400, n)
    df = pandas.DataFrame({
        "ImageNumber": 1,
        "ObjectNumber": numpy.arange(1, n + 1),
        "Location_Center_X": x + rng.normal(0, jitter, n),
        "Location_Center_Y": y + rng.normal(0, jitter, n),
        "AreaShape_Area": numpy.linspace(3000, 9000, n) + area_offset,
        "AreaShape_FormFactor": numpy.linspace(0.6, 0.95, n),
        "AreaShape_Solidity": numpy.linspace(0.8, 0.99, n),
    })
    if order is not None:
        df = df.iloc[order].reset_index(drop=True)
        df["ObjectNumber"] = numpy.arange(1, n + 1)
    return df


def test_identical_runs_pass():
    a, b = frame(), frame()
    pairs, ua, ub = compare.match_objects(a, b)
    diff = compare.diff_measurements(a, b, pairs)
    summary = compare.summarize(a, b, diff, pairs, ua, ub)
    assert summary["passed"]
    assert summary["n_matched"] == 5
    assert summary["max_centroid_shift_px"] == 0.0


def test_object_reordering_is_not_reported_as_a_difference():
    """CellProfiler labels by scan order; a reorder must not fail the check."""
    a = frame()
    b = frame(order=[4, 0, 3, 1, 2])
    pairs, ua, ub = compare.match_objects(a, b)
    diff = compare.diff_measurements(a, b, pairs)
    summary = compare.summarize(a, b, diff, pairs, ua, ub)
    assert summary["passed"], summary["failing_columns"]


def test_real_measurement_drift_fails():
    a, b = frame(), frame(area_offset=25.0)
    pairs, ua, ub = compare.match_objects(a, b)
    diff = compare.diff_measurements(a, b, pairs, rel_tolerance=1e-6)
    summary = compare.summarize(a, b, diff, pairs, ua, ub)
    assert not summary["passed"]
    assert "AreaShape_Area" in summary["failing_columns"]


def test_tolerance_is_honoured():
    a, b = frame(), frame(area_offset=1e-7)
    pairs, ua, ub = compare.match_objects(a, b)
    tight = compare.summarize(a, b, compare.diff_measurements(
        a, b, pairs, rel_tolerance=1e-15, abs_tolerance=0.0), pairs, ua, ub)
    loose = compare.summarize(a, b, compare.diff_measurements(
        a, b, pairs, rel_tolerance=1e-3), pairs, ua, ub)
    assert not tight["passed"]
    assert loose["passed"]


def test_missing_object_fails_and_is_counted():
    a = frame(n=5)
    b = frame(n=5).iloc[:4].copy()
    pairs, ua, ub = compare.match_objects(a, b, max_distance=10.0)
    diff = compare.diff_measurements(a, b, pairs)
    summary = compare.summarize(a, b, diff, pairs, ua, ub)
    assert not summary["passed"]
    assert summary["n_unmatched_imagej"] == 1
    assert not summary["object_counts_match"]


def test_mesenchymal_score_matches_the_paper_formula():
    df = frame()
    score = compare.mesenchymal_score(df)
    expected = 1.0 / (df["AreaShape_FormFactor"] * df["AreaShape_Solidity"])
    numpy.testing.assert_allclose(score, expected)


def test_mesenchymal_score_absent_columns_returns_none():
    assert compare.mesenchymal_score(pandas.DataFrame({"a": [1]})) is None


def test_missing_centroid_columns_raises_clearly():
    df = pandas.DataFrame({"ImageNumber": [1], "ObjectNumber": [1]})
    with pytest.raises(ValueError, match="centroid"):
        compare.match_objects(df, df)
