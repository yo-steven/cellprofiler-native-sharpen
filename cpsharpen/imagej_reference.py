"""A deliberately literal transliteration of ImageJ's ``FloatProcessor.filter3x3``.

This module exists for one reason: to give the vectorised implementation in
``plugins/sharpen.py`` something independent to be checked against.

It is written as an explicit scalar double loop with hand-clamped indices,
mirroring the Java control flow line for line, rather than in idiomatic NumPy.
Two implementations that share no code but implement the same published
specification agreeing to machine precision is real evidence; it is *not* a
substitute for running against an actual Fiji install, which is what
``cpsharpen.verify`` does on the lab's machine.

Java source transliterated (ij/process/FloatProcessor.java)::

    void filter3x3(int type, int[] kernel) {
        ...
        if (type==CONVOLVE) {
            k1=kernel[0]; ... k9=kernel[8];
            for (int i=0; i<kernel.length; i++) scale += kernel[i];
            if (scale==0) scale = 1f;
            scale = 1f/scale;
        }
        ...
        int p6 = p - (roiX>0 ? 1 : 0);      // clamp left
        int p3 = p6 - (y>0 ? width : 0);    // clamp top
        int p9 = p6 + (y<height-1 ? width : 0);  // clamp bottom
        ...
        pixels[p] = sum;                    // no clamping of output
    }
"""

import numpy


def filter3x3_convolve(pixels, kernel9, dtype=numpy.float64):
    """Transliteration of ``FloatProcessor.filter3x3(CONVOLVE, kernel)``.

    Parameters
    ----------
    pixels : 2-D numpy.ndarray
    kernel9 : sequence of 9 numbers, row-major (k1..k9)
    dtype : accumulator dtype. Use ``numpy.float32`` to emulate Java ``float``.

    Returns
    -------
    numpy.ndarray of ``dtype``, same shape as ``pixels``.
    """
    src = numpy.asarray(pixels, dtype=dtype)
    height, width = src.shape

    k1, k2, k3, k4, k5, k6, k7, k8, k9 = [dtype(k) for k in kernel9]

    scale = dtype(0)
    for k in (k1, k2, k3, k4, k5, k6, k7, k8, k9):
        scale = scale + k
    if scale == 0:
        scale = dtype(1)
    scale = dtype(1) / scale

    out = numpy.empty_like(src)

    for y in range(height):
        # Row indices with ImageJ's edge clamping.
        y_up = y - 1 if y > 0 else 0
        y_dn = y + 1 if y < height - 1 else height - 1
        for x in range(width):
            x_lt = x - 1 if x > 0 else 0
            x_rt = x + 1 if x < width - 1 else width - 1

            v1 = src[y_up, x_lt]; v2 = src[y_up, x]; v3 = src[y_up, x_rt]
            v4 = src[y,    x_lt]; v5 = src[y,    x]; v6 = src[y,    x_rt]
            v7 = src[y_dn, x_lt]; v8 = src[y_dn, x]; v9 = src[y_dn, x_rt]

            total = (k1 * v1 + k2 * v2 + k3 * v3
                     + k4 * v4 + k5 * v5 + k6 * v6
                     + k7 * v7 + k8 * v8 + k9 * v9)
            out[y, x] = total * scale   # no clamping, matching the Java

    return out


#: ImageProcessor.sharpen()'s kernel, row-major, verbatim.
SHARPEN_KERNEL9 = (-1, -1, -1, -1, 12, -1, -1, -1, -1)


def sharpen(pixels, dtype=numpy.float64):
    """Transliteration of ``ImageProcessor.sharpen()`` on a FloatProcessor."""
    return filter3x3_convolve(pixels, SHARPEN_KERNEL9, dtype=dtype)
