"""
Sharpen, a CellProfiler 4.2.x image-processing plugin module.

Purpose
-------
Reproduces ImageJ / Fiji's ``Process > Sharpen`` command natively inside
CellProfiler, so that a pipeline which previously used ``RunImageJMacro`` to
shell out to a separate Fiji installation can run with no external dependency.

Why this is exact
-----------------
ImageJ's ``Process > Sharpen`` is a fixed 3x3 integer convolution.  Verified
against the ImageJ source at ``ij/plugin/filter/Filters.java`` and
``ij/process/ImageProcessor.java``::

    /** Sharpens the image or ROI using a 3x3 convolution kernel. */
    public void sharpen() {
        if (width>1) {
            int[] kernel = {-1, -1, -1,
                            -1, 12, -1,
                            -1, -1, -1};
            convolve3x3(kernel);
        }
    }

``convolve3x3`` delegates to ``filter3x3(CONVOLVE, kernel)``.  In
``ij/process/FloatProcessor.java`` that method::

  * normalises by the kernel sum: ``scale += kernel[i]; if (scale==0) scale = 1f;
    scale = 1f/scale;``  Here the sum is ``12 - 8 = 4``, so scale = 1/4.
  * handles borders by *edge replication* (index clamping, e.g.
    ``int p6 = p - (roiX>0 ? 1 : 0)``), not zero padding.
  * performs **no** output clamping: ``pixels[p] = sum;``

CellProfiler hands images to ``RunImageJMacro`` as floating-point TIFFs
(``skimage.io.imsave`` of the float64 ``[0, 1]`` pixel array), which ImageJ opens
as a ``FloatProcessor``.  The float path above is therefore the one that
actually executes in the published pipeline, no 8/16-bit integer rounding and
no clamping is involved.

That makes the native equivalent exactly::

    scipy.ndimage.convolve(x, KERNEL / 4.0, mode="nearest")

``mode="nearest"`` is scipy's name for edge replication.

Note that ``scipy.ndimage.convolve`` mirrors the kernel relative to
``correlate``; this kernel is symmetric under 180-degree rotation, so the two
agree and the choice is immaterial.  It is written as ``convolve`` to match the
name of the ImageJ operation.

Why not a native module
-----------------------
The kernel is algebraically ``I + 2.25 * (I - BoxMean3x3(I))``, an unsharp mask
whose blur is a *uniform 3x3 square box mean*.  CellProfiler 4.2.7 ships no
square box filter.  ``Smooth``'s "Circular Average Filter" is a pillbox
(``fspecial('disk')``) with sub-pixel area weights and a minimum radius above 1;
``GaussianFilter``'s sigma is an integer >= 1; ``ImageMath`` has no spatial
kernel; ``EnhanceOrSuppressFeatures`` is morphological; ``EnhanceEdges`` returns
an edge map rather than adding a high-pass back. See docs/REPORT.md section 3.

Installation
------------
Copy this file into your CellProfiler plugins directory, or pass
``--plugins-directory /path/to/plugins`` on the CellProfiler command line.
CellProfiler discovers plugins by matching the lowercased class name to the
file stem, so this file must stay named ``sharpen.py``.

License: BSD 3-Clause, matching CellProfiler.
"""

import numpy
import scipy.ndimage

from cellprofiler_core.image import Image
from cellprofiler_core.module import ImageProcessing
from cellprofiler_core.setting import Binary
from cellprofiler_core.setting.choice import Choice
from cellprofiler_core.setting.text import Float

__version__ = "1.0.0"

#: ImageJ's Process > Sharpen kernel, verbatim from ImageProcessor.sharpen().
IMAGEJ_SHARPEN_KERNEL = numpy.array(
    [[-1.0, -1.0, -1.0],
     [-1.0, 12.0, -1.0],
     [-1.0, -1.0, -1.0]],
    dtype=numpy.float64,
)

M_IMAGEJ_SHARPEN = "ImageJ Sharpen (3x3)"
M_UNSHARP_MASK = "ImageJ Unsharp Mask (Gaussian)"

BORDER_MODES = {
    # ImageJ filter3x3 clamps indices at the border -> replicate.
    "Replicate edge pixels (ImageJ behavior)": "nearest",
    "Reflect": "reflect",
    "Zero padding": "constant",
}


def imagej_sharpen(pixels, clip=False):
    """Apply ImageJ's ``Process > Sharpen`` to a float array.

    Parameters
    ----------
    pixels : numpy.ndarray
        2-D (or 3-D, applied plane-wise by scipy) float image.
    clip : bool
        If True, clamp the result into ``[0, 1]``.  ImageJ's float path does
        *not* clamp; leave this False to match it.  Set True only if a
        downstream module requires a strictly ``[0, 1]`` image.

    Returns
    -------
    numpy.ndarray
        Same shape and dtype-family as the input.
    """
    result = scipy.ndimage.convolve(
        pixels.astype(numpy.float64),
        IMAGEJ_SHARPEN_KERNEL / IMAGEJ_SHARPEN_KERNEL.sum(),
        mode="nearest",
    )
    if clip:
        result = numpy.clip(result, 0.0, 1.0)
    return result


def imagej_unsharp_mask(pixels, radius=1.0, weight=0.6, clip=False):
    """Apply ImageJ's ``Process > Filters > Unsharp Mask``.

    ImageJ's UnsharpMask computes ``(I - weight * G(I)) / (1 - weight)`` where
    ``G`` is a Gaussian blur of the given radius (sigma).  Provided because the
    source paper says only "sharpening" and does not print the macro text; if
    the lab's macro used Unsharp Mask rather than Sharpen, select this.
    """
    blurred = scipy.ndimage.gaussian_filter(
        pixels.astype(numpy.float64), sigma=radius, mode="nearest"
    )
    result = (pixels - weight * blurred) / (1.0 - weight)
    if clip:
        result = numpy.clip(result, 0.0, 1.0)
    return result


class Sharpen(ImageProcessing):
    """Native replacement for a RunImageJMacro sharpening step."""

    category = "Image Processing"

    module_name = "Sharpen"

    variable_revision_number = 1

    def create_settings(self):
        super(Sharpen, self).create_settings()

        self.method = Choice(
            text="Sharpening method",
            choices=[M_IMAGEJ_SHARPEN, M_UNSHARP_MASK],
            value=M_IMAGEJ_SHARPEN,
            doc="""\
*{ij}* applies ImageJ's fixed 3x3 convolution kernel
``[[-1,-1,-1],[-1,12,-1],[-1,-1,-1]] / 4`` with edge-pixel replication. This is
bit-comparable with ``Process > Sharpen`` in ImageJ/Fiji and is the correct
choice when replacing a ``RunImageJMacro`` step whose macro contains
``run("Sharpen")``.

*{um}* applies ImageJ's Unsharp Mask, ``(I - weight * Gaussian(I)) / (1 - weight)``.
Choose this only if the macro being replaced used ``run("Unsharp Mask...")``.
""".format(ij=M_IMAGEJ_SHARPEN, um=M_UNSHARP_MASK),
        )

        self.radius = Float(
            text="Unsharp mask radius",
            value=1.0,
            minval=0.1,
            doc="Gaussian sigma, in pixels. Used only by the Unsharp Mask method.",
        )

        self.weight = Float(
            text="Unsharp mask weight",
            value=0.6,
            minval=0.01,
            maxval=0.99,
            doc="Mask weight in [0.01, 0.99]. Used only by the Unsharp Mask method.",
        )

        self.border_mode = Choice(
            text="How should border pixels be handled?",
            choices=list(BORDER_MODES.keys()),
            value="Replicate edge pixels (ImageJ behavior)",
            doc="""\
ImageJ's ``filter3x3`` clamps pixel indices at the image border, which
replicates the edge pixels. Keep the default to match ImageJ. The other options
exist for experimentation and will produce a one-pixel-wide difference around
the image border.""",
        )

        self.clip = Binary(
            text="Clip the result to [0, 1]?",
            value=False,
            doc="""\
ImageJ's floating-point ``Sharpen`` does **not** clamp its output, and
CellProfiler passes floating-point images to ``RunImageJMacro``, so leave this
**No** to reproduce the original pipeline exactly. Setting it to **Yes** will
introduce differences wherever the sharpened value falls outside [0, 1].""",
        )

    def settings(self):
        # Order here IS the .cppipe serialization order. Do not reorder without
        # bumping variable_revision_number and writing upgrade_settings().
        return super(Sharpen, self).settings() + [
            self.method,
            self.radius,
            self.weight,
            self.border_mode,
            self.clip,
        ]

    def visible_settings(self):
        result = super(Sharpen, self).visible_settings() + [self.method]
        if self.method.value == M_UNSHARP_MASK:
            result += [self.radius, self.weight]
        result += [self.border_mode, self.clip]
        return result

    def volumetric(self):
        # The published pipeline is 2-D. scipy.ndimage.convolve with a 2-D
        # kernel cannot be applied to a 3-D array, so refuse 3-D explicitly
        # rather than failing at run time with a shape error.
        return False

    def run(self, workspace):
        x_name = self.x_name.value
        y_name = self.y_name.value
        images = workspace.image_set
        x = images.get_image(x_name)
        dimensions = x.dimensions
        x_data = x.pixel_data

        mode = BORDER_MODES[self.border_mode.value]

        if self.method.value == M_IMAGEJ_SHARPEN:
            y_data = scipy.ndimage.convolve(
                x_data.astype(numpy.float64),
                IMAGEJ_SHARPEN_KERNEL / IMAGEJ_SHARPEN_KERNEL.sum(),
                mode=mode,
            )
        else:
            blurred = scipy.ndimage.gaussian_filter(
                x_data.astype(numpy.float64), sigma=self.radius.value, mode=mode
            )
            w = self.weight.value
            y_data = (x_data - w * blurred) / (1.0 - w)

        if self.clip.value:
            y_data = numpy.clip(y_data, 0.0, 1.0)

        # convert=False: preserve the float range, including values outside
        # [0, 1], exactly as the ImageJ round-trip did.
        y = Image(dimensions=dimensions, image=y_data, parent_image=x, convert=False)
        images.add(y_name, y)

        if self.show_window:
            workspace.display_data.x_data = x_data
            workspace.display_data.y_data = y_data
            workspace.display_data.dimensions = dimensions
