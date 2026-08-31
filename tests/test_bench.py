"""The benchmark must measure, not estimate, and must not overclaim."""

import unittest

import numpy

from cpsharpen import bench


class TestTiming(unittest.TestCase):
    def test_time_returns_median_min_max_and_count(self):
        result = bench._time(lambda: sum(range(1000)), repeats=5)
        self.assertEqual(result["n"], 5)
        self.assertLessEqual(result["min"], result["median"])
        self.assertLessEqual(result["median"], result["max"])

    def test_tiff_roundtrip_uses_real_io_and_cleans_up(self):
        image = numpy.random.default_rng(0).random((64, 64))
        result = bench.time_tiff_roundtrip(image, repeats=2)
        self.assertGreater(result["write"]["median"], 0.0)
        self.assertGreater(result["read"]["median"], 0.0)

    def test_native_sharpen_is_timed(self):
        image = numpy.random.default_rng(0).random((64, 64))
        self.assertGreater(bench.time_native_sharpen(image, repeats=3)["median"], 0.0)


class TestComponents(unittest.TestCase):
    def test_components_add_up_to_the_imagej_path(self):
        result = bench.benchmark_components(shape=(64, 64), repeats=2)
        parts = (result["tiff_write_s"] + result["tiff_read_s"]
                 + result["subprocess_launch_s"])
        self.assertAlmostEqual(result["imagej_path_s"], parts, places=9)

    def test_saving_is_the_difference_between_the_two_paths(self):
        result = bench.benchmark_components(shape=(64, 64), repeats=2)
        self.assertAlmostEqual(
            result["saved_per_image_s"],
            result["imagej_path_s"] - result["native_sharpen_s"], places=9)

    def test_reports_megapixels_for_the_shape_used(self):
        result = bench.benchmark_components(shape=(1000, 1000), repeats=1)
        self.assertAlmostEqual(result["megapixels"], 1.0, places=3)


class TestProjection(unittest.TestCase):
    def test_projection_scales_linearly(self):
        rows = bench.project(0.5, counts=(10, 100))
        self.assertEqual(rows[0]["saved_s"], 5.0)
        self.assertEqual(rows[1]["saved_s"], 50.0)

    def test_humanize_picks_sensible_units(self):
        self.assertEqual(bench.humanize(12), "12.0 s")
        self.assertEqual(bench.humanize(600), "10 min")
        self.assertEqual(bench.humanize(7200), "2h 00m")


class TestHonesty(unittest.TestCase):
    def test_report_states_the_launch_figure_is_a_floor(self):
        """The Python-process launch is cheaper than a JVM. Say so, always."""
        result = bench.benchmark_components(shape=(64, 64), repeats=1)
        text = bench.format_report(result)
        self.assertIn("floor", text)
        self.assertIn("JVM", text)

    def test_report_mentions_the_uncounted_parallelism_win(self):
        result = bench.benchmark_components(shape=(64, 64), repeats=1)
        self.assertIn("Not counted", bench.format_report(result))


if __name__ == "__main__":
    unittest.main()
