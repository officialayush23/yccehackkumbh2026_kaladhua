"""Masks, unit conversion, lake lookup and sun angle used by the model scripts."""
import datetime as dt

import numpy as np

from ml import mdn, scenes


def test_s2_land_mask_keeps_only_vegetation_and_bare_soil():
    scl = np.array([[3, 4, 5, 6], [8, 9, 4, 5]], np.uint8)
    blk = np.full((2, 4, 8), 0.1, np.float32)
    blk[1, 2, 0] = np.nan  # SCL 4 but missing reflectance
    blk[1, 3, 3] = -0.01   # SCL 5 but negative reflectance
    keep = scenes.s2_land_mask(scl, blk)
    assert keep.tolist() == [[False, True, True, False], [False, False, False, False]]


def test_emit_land_mask_drops_water_cloud_and_nodata():
    wl = np.array([470.0, 560.0, 1610.0])
    blk = np.array([[[0.05, 0.08, 0.25],    # vegetation / soil: kept
                     [0.05, 0.06, 0.01],    # water (MNDWI > 0)
                     [0.40, 0.45, 0.30],    # bright cloud
                     [np.nan, 0.1, 0.2]]],  # no data
                   np.float32)
    assert scenes.emit_land_mask(blk, wl).tolist() == [[True, False, False, False]]


def test_rho_to_rrs():
    np.testing.assert_allclose(mdn.rho_to_rrs(np.array([np.pi * 0.01])), [0.01], rtol=1e-6)
    assert mdn.MSI_WAVELENGTHS == [443, 490, 560, 665, 705, 740, 783]


def test_lake_component_picks_nearest_water_body():
    from scripts.ml_mdn_apply import lake_component

    water = np.zeros((60, 60), bool)
    water[5:10, 5:10] = True      # small pond
    water[30:50, 30:50] = True    # the lake
    comp = lake_component(water, 25, 25)  # point on the shore, nearer the lake
    assert comp is not None and comp.sum() == 400 and comp[40, 40]
    assert lake_component(np.zeros((60, 60), bool), 25, 25) is None


def test_solar_zenith_reasonable():
    # March equinox, local solar noon on the equator: sun close to overhead
    z = scenes.solar_zenith_deg(dt.datetime(2026, 3, 20, 12, 7, tzinfo=dt.timezone.utc), 0.0, 0.0)
    assert z < 2.0
    # Nagpur, mid-December, Sentinel-2 overpass (05:12 UTC): about 49 degrees
    z = scenes.solar_zenith_deg(dt.datetime(2026, 12, 15, 5, 12, tzinfo=dt.timezone.utc), 79.06, 21.11)
    assert 46 < z < 52
