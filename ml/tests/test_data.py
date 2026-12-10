import numpy as np
import pytest

from ml.data import CLASSES, IMAGE_SIZE, generate_image, make_samples, stratified_split


def test_generate_image_shape_and_mode():
    for label in CLASSES:
        img = generate_image(label, seed=123)
        assert img.size == (IMAGE_SIZE, IMAGE_SIZE)
        assert img.mode == "RGB"


def test_generate_image_is_deterministic():
    a = np.asarray(generate_image("crack", seed=7))
    b = np.asarray(generate_image("crack", seed=7))
    c = np.asarray(generate_image("crack", seed=8))
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_generate_image_rejects_unknown_label():
    with pytest.raises(ValueError):
        generate_image("dent", seed=1)


def test_classes_produce_visibly_different_images():
    means = {label: np.asarray(generate_image(label, seed=99)).mean() for label in CLASSES}
    assert len({round(v, 1) for v in means.values()}) >= 3


def test_stratified_split_is_balanced_and_disjoint():
    samples = make_samples(per_class=100, seed=42)
    train, val, test = stratified_split(samples, seed=42)
    assert (len(train), len(val), len(test)) == (280, 60, 60)
    for part in (train, val, test):
        counts = [sum(1 for s in part if s.label_idx == i) for i in range(len(CLASSES))]
        assert len(set(counts)) == 1  # perfectly stratified
    seeds = [s.seed for s in train + val + test]
    assert len(seeds) == len(set(seeds))  # no sample in two splits
