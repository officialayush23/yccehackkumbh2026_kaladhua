"""Band resampling for the PROSAIL retrieval (no trained models needed)."""
import numpy as np
import pytest

from ml import srf


def test_gaussian_matrix_shape_and_normalisation():
    m = srf.gaussian_matrix([560.0, 865.0, 1610.0], [36.0, 21.0, 91.0])
    assert m.shape == (2101, 3)
    np.testing.assert_allclose(m.sum(0), 1.0, atol=1e-9)
    centre = srf.PROSAIL_WL @ m
    np.testing.assert_allclose(centre, [560.0, 865.0, 1610.0], atol=0.1)


def test_resample_flat_and_linear_spectrum():
    m = srf.gaussian_matrix([500.0, 700.0], [20.0, 20.0])
    flat = np.full((4, 2101), 0.3)
    np.testing.assert_allclose(srf.resample(flat, m), 0.3, atol=1e-9)
    ramp = (srf.PROSAIL_WL / 1000.0)[None, :]
    np.testing.assert_allclose(srf.resample(ramp, m)[0], [0.5, 0.7], atol=1e-4)


def test_emit_band_selection_respects_good_bands_and_range():
    wl = np.array([381.0, 410.0, 1400.0, 2200.0, 2490.0])
    good = np.array([True, True, False, True, True])
    keep = srf.emit_band_selection(wl, good)
    assert keep.tolist() == [False, True, False, True, False]
    assert srf.emit_matrix(wl, [8.5] * 5, keep).shape == (2101, 2)


def test_official_s2_srf_equivalent_wavelengths():
    if not (srf.SRF_NPZ.exists() or srf.SRF_XLSX.exists()):
        pytest.skip("official Sentinel-2 SRF workbook not downloaded")
    mats, src = srf.load_s2_srf()
    assert "ESA" in src
    for plat in ("S2A", "S2B", "S2C"):
        assert mats[plat].shape == (2101, 12)
        np.testing.assert_allclose(mats[plat].sum(0), 1.0, atol=1e-6)
    eq = srf.PROSAIL_WL @ mats["S2A"]
    # ESA equivalent wavelengths for S2A B03, B04, B8A
    np.testing.assert_allclose(eq[[2, 3, 8]], [559.8, 664.6, 864.7], atol=0.3)
