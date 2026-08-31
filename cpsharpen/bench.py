"""Measure what the ImageJ round trip actually costs per image.

The point
---------
``RunImageJMacro`` does not merely apply a filter. Per image it:

1. writes the float pixel array to disk as a TIFF (``skimage.io.imsave``),
2. launches Fiji, a JVM, as a subprocess and waits for it,
3. reads the result back off disk.

The filter itself is a 3x3 convolution, which is microseconds. Everything
around it is disk and process overhead, and all of it is serial: image N+1
cannot start until image N's subprocess has exited.

This module times those components separately, using the same I/O calls
CellProfiler uses, so the result is a measurement rather than an estimate.
Removing the round trip removes the overhead, which is why a dependency
cleanup turns out to be a throughput change.

Two modes
---------
``components``  Needs nothing but Python. Times the TIFF write, the TIFF read,
                one subprocess launch, and the native convolution.
``full``        Needs CellProfiler and Fiji. Times two complete pipeline runs.
                Strictly better evidence; strictly more setup.
"""

import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

import numpy

from cpsharpen.sharpen_ops import imagej_sharpen


def _time(function, repeats):
    """Run `function` `repeats` times, return per-call seconds, best-of-run aware.

    The median is reported rather than the mean: a single scheduler hiccup on a
    laptop should not dominate a per-image cost.
    """
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        function()
        samples.append(time.perf_counter() - start)
    return {"median": statistics.median(samples),
            "min": min(samples),
            "max": max(samples),
            "n": repeats}


def time_tiff_roundtrip(image, repeats=10):
    """Time writing and reading one float TIFF, the way RunImageJMacro does."""
    from skimage.io import imsave, imread

    workdir = tempfile.mkdtemp(prefix="cpsharpen_bench_")
    path = os.path.join(workdir, "frame.tiff")
    try:
        def write():
            imsave(path, image, check_contrast=False)

        write()  # warm the page cache so the first call is not an outlier

        def read():
            imread(path)

        return {"write": _time(write, repeats), "read": _time(read, repeats)}
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def time_subprocess_launch(repeats=5):
    """Time launching and reaping one trivial subprocess.

    This is a *floor* for the Fiji launch cost, not an estimate of it. Starting
    a Python interpreter that exits immediately is far cheaper than starting a
    JVM and loading Fiji's plugin tree, so the real per-image cost is larger
    than this number, never smaller.
    """
    def launch():
        subprocess.run([sys.executable, "-c", "pass"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    return _time(launch, repeats)


def time_native_sharpen(image, repeats=20):
    return _time(lambda: imagej_sharpen(image), repeats)


def benchmark_components(shape=(1024, 1024), repeats=10, seed=0):
    """Time every component of both paths on a synthetic image of `shape`."""
    rng = numpy.random.default_rng(seed)
    image = rng.random(shape, dtype=numpy.float64)

    tiff = time_tiff_roundtrip(image, repeats=repeats)
    launch = time_subprocess_launch(repeats=max(3, repeats // 2))
    native = time_native_sharpen(image, repeats=repeats * 2)

    imagej_per_image = (tiff["write"]["median"] + tiff["read"]["median"]
                        + launch["median"])
    native_per_image = native["median"]

    return {
        "shape": list(shape),
        "megapixels": round(shape[0] * shape[1] / 1e6, 3),
        "tiff_write_s": tiff["write"]["median"],
        "tiff_read_s": tiff["read"]["median"],
        "subprocess_launch_s": launch["median"],
        "native_sharpen_s": native_per_image,
        "imagej_path_s": imagej_per_image,
        "saved_per_image_s": imagej_per_image - native_per_image,
        "speedup": (imagej_per_image / native_per_image
                    if native_per_image > 0 else float("inf")),
        "raw": {"tiff": tiff, "launch": launch, "native": native},
    }


def project(saved_per_image_s, counts=(100, 1000, 5000)):
    """Project the saving across run sizes."""
    return [{"images": n, "saved_s": saved_per_image_s * n,
             "saved_human": humanize(saved_per_image_s * n)} for n in counts]


def humanize(seconds):
    seconds = float(seconds)
    if seconds < 90:
        return "%.1f s" % seconds
    minutes = seconds / 60.0
    if minutes < 90:
        return "%.0f min" % minutes
    hours = int(minutes // 60)
    return "%dh %02dm" % (hours, int(minutes - hours * 60))


def format_report(result, counts=(100, 1000, 5000)):
    lines = []
    lines.append("Per-image cost, %d x %d image (%.2f MP)"
                 % (result["shape"][0], result["shape"][1], result["megapixels"]))
    lines.append("")
    lines.append("  ImageJ round trip")
    lines.append("    write float TIFF        %8.4f s" % result["tiff_write_s"])
    lines.append("    launch subprocess       %8.4f s   (floor: a JVM costs more)"
                 % result["subprocess_launch_s"])
    lines.append("    read result back        %8.4f s" % result["tiff_read_s"])
    lines.append("    %-24s%8.4f s" % ("total", result["imagej_path_s"]))
    lines.append("")
    lines.append("  Native module")
    lines.append("    3x3 convolution         %8.4f s" % result["native_sharpen_s"])
    lines.append("")
    lines.append("  Saved per image           %8.4f s   (%.0fx faster)"
                 % (result["saved_per_image_s"], result["speedup"]))
    lines.append("")
    lines.append("Projected saving, serial runs:")
    for row in project(result["saved_per_image_s"], counts):
        lines.append("    %6d images   %s" % (row["images"], row["saved_human"]))
    lines.append("")
    lines.append("The subprocess figure is a floor, measured with a Python")
    lines.append("interpreter that starts and exits. Fiji starts a JVM and loads")
    lines.append("its plugin tree, so the real saving is larger than shown.")
    lines.append("")
    lines.append("Removing the subprocess also removes the only serial step, so")
    lines.append("batch runs become parallelisable across cores. Not counted above.")
    return "\n".join(lines)
