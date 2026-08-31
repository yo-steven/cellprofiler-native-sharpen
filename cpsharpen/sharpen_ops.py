"""Standalone copies of the sharpening operations in ``plugins/sharpen.py``.

The plugin file imports ``cellprofiler_core``, which is heavy and awkward to
install outside a CellProfiler environment. Keeping the pure-array maths here
lets the unit tests and the offline check run anywhere NumPy and SciPy are
available. ``plugins/sharpen.py`` is the authoritative copy; ``tests/
test_plugin_parity.py`` asserts the two stay identical by parsing the plugin
source, so they cannot silently drift.
"""

import numpy
import scipy.ndimage

IMAGEJ_SHARPEN_KERNEL = numpy.array(
    [[-1.0, -1.0, -1.0],
     [-1.0, 12.0, -1.0],
     [-1.0, -1.0, -1.0]],
    dtype=numpy.float64,
)


def imagej_sharpen(pixels, mode="nearest", clip=False):
    """Vectorised ImageJ ``Process > Sharpen``."""
    result = scipy.ndimage.convolve(
        numpy.asarray(pixels, dtype=numpy.float64),
        IMAGEJ_SHARPEN_KERNEL / IMAGEJ_SHARPEN_KERNEL.sum(),
        mode=mode,
    )
    if clip:
        result = numpy.clip(result, 0.0, 1.0)
    return result


def imagej_unsharp_mask(pixels, radius=1.0, weight=0.6, mode="nearest", clip=False):
    """Vectorised ImageJ ``Process > Filters > Unsharp Mask``."""
    pixels = numpy.asarray(pixels, dtype=numpy.float64)
    blurred = scipy.ndimage.gaussian_filter(pixels, sigma=radius, mode=mode)
    result = (pixels - weight * blurred) / (1.0 - weight)
    if clip:
        result = numpy.clip(result, 0.0, 1.0)
    return result
