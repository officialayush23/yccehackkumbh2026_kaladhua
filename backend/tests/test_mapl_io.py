"""Checks for how MAPL-EMIT outputs are read and compared with NASA L2B.
Synthetic arrays are test fixtures only; real outputs live in data/mapl."""
import numpy as np
import pytest
from rasterio.transform import Affine

from spectra.science import mapl_io

A = Affine(0.000542232520256, 0.0, 71.5, 0.0, -0.000542232520256, 24.3)


def test_same_grid_passes_for_identical_shape_and_affine():
    r = mapl_io.check_same_grid((10, 12), A, (10, 12), A)
    assert r["max_affine_diff"] == 0


def test_equal_shape_is_not_enough_when_georeferencing_differs():
    shifted = A * Affine.translation(1, 0)  # one pixel east, same shape
    with pytest.raises(ValueError):
        mapl_io.check_same_grid((10, 12), A, (10, 12), shifted)


def test_shape_mismatch_is_rejected_not_cropped():
    with pytest.raises(ValueError):
        mapl_io.check_same_grid((10, 12), A, (10, 13), A)


def test_load_mapl_rejects_wrong_shape_and_bad_labels(tmp_path):
    p = str(tmp_path / "MAPL_x")
    np.save(f"{p}_enhancement.npy", np.zeros((4, 5), np.float32))
    np.save(f"{p}_plumes.npy", np.zeros((4, 5), np.int16))
    assert mapl_io.load_mapl(p, (4, 5))["labels"].max() == 0
    with pytest.raises(ValueError):
        mapl_io.load_mapl(p, (4, 6))
    np.save(f"{p}_plumes.npy", np.full((4, 5), 0.5, np.float32))  # probabilities are not labels
    with pytest.raises(ValueError):
        mapl_io.load_mapl(p, (4, 5))


def test_load_mapl_does_not_rescale_values(tmp_path):
    p = str(tmp_path / "MAPL_x")
    raw = np.array([[0.0, 0.25], [3.4, 88.1]], np.float32)
    np.save(f"{p}_enhancement.npy", raw)
    np.save(f"{p}_plumes.npy", np.array([[0, 0], [1, 1]], np.int16))
    np.testing.assert_array_equal(mapl_io.load_mapl(p, (2, 2))["enhancement"], raw)


def test_raw_stats_ignore_nodata_outside_swath():
    enh = np.zeros((6, 6), np.float32)
    enh[2:4, 2:4] = 5.0
    swath = np.ones((6, 6), bool)
    swath[0] = False
    enh[0] = 1e6  # would dominate if outside-swath pixels leaked in
    plume = np.zeros((6, 6), bool)
    plume[2:4, 2:4] = True
    s = mapl_io.raw_stats(enh, swath, plume)
    assert s["in_swath"]["p100"] == 5.0
    assert s["inside_nasa_plumes"]["p50"] == 5.0
    assert s["outside_nasa_plumes"]["p100"] == 0.0


def test_pearson_is_unit_free_and_handles_constant_input():
    rng = np.random.default_rng(0)
    a = rng.normal(size=(20, 20))
    m = np.ones_like(a, bool)
    assert mapl_io.pearson(a, 300 * a + 7, m) == pytest.approx(1.0)  # a linear unit change does not lower r
    assert mapl_io.pearson(np.zeros_like(a), a, m) is None


def test_sparse_output_vs_noisy_field_gives_low_r_even_when_plume_is_right():
    """Why whole-swath r is a poor skill measure for MAPL: correct plume, near-zero elsewhere."""
    rng = np.random.default_rng(1)
    nasa = rng.normal(0, 600, (200, 200))
    plume = np.zeros((200, 200), bool)
    plume[90:110, 90:110] = True
    nasa[plume] += 400
    mapl = np.where(plume, 2.0, 0.0)
    m = np.ones_like(plume)
    assert mapl_io.pearson(mapl, nasa, m) < 0.1
    win = np.zeros_like(plume)
    win[70:130, 70:130] = True
    assert mapl_io.pearson(mapl, nasa, win) > mapl_io.pearson(mapl, nasa, m)
