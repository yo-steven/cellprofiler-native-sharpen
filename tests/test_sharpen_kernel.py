"""The kernel and its border behaviour must match ImageJ exactly."""

import numpy
import pytest

from cpsharpen.imagej_reference import sharpen as reference_sharpen, SHARPEN_KERNEL9
from cpsharpen.sharpen_ops import IMAGEJ_SHARPEN_KERNEL, imagej_sharpen


def test_kernel_matches_imagej_source():
    """ImageProcessor.sharpen(): {-1,-1,-1,-1,12,-1,-1,-1,-1}."""
    assert list(IMAGEJ_SHARPEN_KERNEL.flatten()) == [float(k) for k in SHARPEN_KERNEL9]
    assert IMAGEJ_SHARPEN_KERNEL.sum() == 4.0  # the normalisation divisor


@pytest.mark.parametrize("shape", [(1, 1), (1, 9), (9, 1), (3, 3), (16, 21), (40, 40)])
def test_bit_identical_to_java_transliteration(shape):
    rng = numpy.random.default_rng(abs(hash(shape)) % (2 ** 32))
    image = rng.random(shape)
    assert numpy.array_equal(imagej_sharpen(image), reference_sharpen(image))


def test_flat_image_is_unchanged():
    """A constant image convolved with a sum-4 kernel scaled by 1/4 is itself."""
    image = numpy.full((12, 15), 0.37)
    numpy.testing.assert_allclose(imagej_sharpen(image), image, rtol=0, atol=1e-12)


def test_border_uses_edge_replication_not_zero_padding():
    """Zero padding would darken the border of a constant image; ImageJ does not."""
    image = numpy.full((7, 7), 0.8)
    replicated = imagej_sharpen(image, mode="nearest")
    zero_padded = imagej_sharpen(image, mode="constant")
    numpy.testing.assert_allclose(replicated, image, rtol=0, atol=1e-12)
    assert not numpy.allclose(zero_padded[0, 0], image[0, 0])


def test_result_is_not_clipped_by_default():
    """ImageJ's float Sharpen does no clamping; an impulse must overshoot."""
    image = numpy.zeros((9, 9))
    image[4, 4] = 1.0
    out = imagej_sharpen(image)
    assert out[4, 4] == pytest.approx(3.0)     # 12/4
    assert out[4, 3] == pytest.approx(-0.25)   # -1/4, i.e. negative, unclipped


def test_clip_option_bounds_the_result():
    image = numpy.zeros((9, 9))
    image[4, 4] = 1.0
    out = imagej_sharpen(image, clip=True)
    assert out.min() >= 0.0 and out.max() <= 1.0


def test_sharpening_increases_local_contrast():
    """Sanity: an edge should get steeper, which is the point of the step."""
    image = numpy.zeros((20, 20))
    image[:, 10:] = 1.0
    out = imagej_sharpen(image)
    original_jump = image[10, 10] - image[10, 9]
    sharpened_jump = out[10, 10] - out[10, 9]
    assert sharpened_jump > original_jump
