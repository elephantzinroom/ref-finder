"""R9: a baked-in grey / white checkerboard (fake transparency) is recognised; photos and plain backgrounds are not."""

import numpy as np

from wrf import checkerboard


def checker(h=400, w=600, square=10, a=255, b=204):
    yy, xx = np.indices((h, w))
    return np.where(((yy // square) + (xx // square)) % 2 == 0, a, b).astype(np.uint8)


def with_gun(img):
    img = img.copy()
    img[120:280, 100:500] = 40  # a dark cut-out gun in the middle
    return img


def test_a_cut_out_on_a_checkerboard_is_fake_transparency():
    assert checkerboard.has_fake_transparency(with_gun(checker()))
    for square in (8, 16, 24):
        assert checkerboard.has_fake_transparency(with_gun(checker(square=square))), square
    assert checkerboard.has_fake_transparency(with_gun(checker(a=238, b=192)))  # another grey pair


def test_jpeg_noise_does_not_hide_it():
    rng = np.random.default_rng(1)
    noisy = np.clip(with_gun(checker()).astype(float) + rng.normal(0, 3, (400, 600)), 0, 255).astype(np.uint8)
    assert checkerboard.has_fake_transparency(noisy)


def test_plain_backgrounds_and_photos_are_not():
    assert not checkerboard.has_fake_transparency(np.full((400, 600), 255, np.uint8))  # a white studio background
    assert not checkerboard.has_fake_transparency(with_gun(np.full((400, 600), 230, np.uint8)))
    rng = np.random.default_rng(2)
    assert not checkerboard.has_fake_transparency(rng.integers(0, 255, (400, 600)).astype(np.uint8))  # noise
    gradient = np.tile(np.linspace(60, 220, 600), (400, 1)).astype(np.uint8)
    assert not checkerboard.has_fake_transparency(gradient)
    stripes = np.tile(((np.arange(600) // 10) % 2 * 51 + 204).astype(np.uint8), (400, 1))  # stripes are not a chequer
    assert not checkerboard.has_fake_transparency(stripes)
    assert not checkerboard.has_fake_transparency(np.zeros((20, 20), np.uint8))  # too small to judge
