"""Code-path tests for the pixel endpoint. The tiny cube here is a test fixture
only; it is never shown in the app, which serves ingested NASA/ESA scenes."""
import os
import tempfile

import numpy as np

os.environ["SPECTRA_DATA_DIR"] = tempfile.mkdtemp()

from fastapi.testclient import TestClient  # noqa: E402

from spectra.api.main import app  # noqa: E402
from spectra.store import SceneMeta, cache, write_scene  # noqa: E402

WL = np.linspace(381, 2493, 285)


def _veg_spectrum():
    s = np.full(285, 0.05)
    s[(WL > 520) & (WL < 600)] = 0.09
    s[WL > 720] = 0.45
    s[WL > 1400] = 0.25
    return s


def setup_module():
    meta = SceneMeta(
        scene_id="fixture", product="EMITL2ARFL", instrument="EMIT", granule_id="fixture",
        acquired="2026-01-01T05:00:00Z", units="unitless reflectance", wavelengths=WL.tolist(),
        fwhm=[8.5] * 285, good_bands=[True] * 285, geotransform=[79.0, 0.0005, 0, 21.2, 0, -0.0005],
        crs="EPSG:4326", shape=[0, 0, 0],
    )
    meta.nodata = float("nan")  # as Sentinel-2 ingest writes it
    _, cube = write_scene("fixture", meta, 40, 40)
    cube[:] = _veg_spectrum().astype(np.float16)
    cube[0, 0] = np.nan
    cube.flush()


def test_pixel_vegetation_and_latency():
    c = TestClient(app)
    r = c.get("/api/spectra/pixel", params={"scene_id": "fixture", "lon": 79.01, "lat": 21.19})
    assert r.status_code == 200
    j = r.json()
    assert len(j["values"]) == 285
    assert j["classification"]["class"] == "vegetation"
    assert "agriculture" in j
    assert j["latency_ms"]["total_server"] < 500


def test_outside_and_nodata():
    c = TestClient(app)
    assert c.get("/api/spectra/pixel", params={"scene_id": "fixture", "lon": 10, "lat": 10}).status_code == 422
    j = c.get("/api/spectra/pixel", params={"scene_id": "fixture", "lon": 79.0001, "lat": 21.1999}).json()
    assert j["classification"]["class"] == "nodata"


def test_repeated_clicks_bounded_memory():
    c = TestClient(app)
    for i in range(500):
        c.get("/api/spectra/pixel", params={"scene_id": "fixture", "lon": 79.0 + (i % 40) * 0.0005, "lat": 21.19})
    assert len(cache._items) <= cache.capacity


def test_scene_meta_with_nan_nodata_is_valid_json():
    c = TestClient(app)
    r = c.get("/api/scenes/fixture")
    assert r.status_code == 200 and r.json()["nodata"] is None
    assert c.get("/api/scenes").status_code == 200


def test_series_and_brief_need_sentinel2():
    c = TestClient(app)
    r = c.get("/api/spectra/series", params={"lon": 79.01, "lat": 21.19})
    assert r.status_code == 200 and isinstance(r.json()["series"], list)
    assert c.get("/api/brief/fixture.md").status_code == 422  # EMIT fixture: briefs are built from Sentinel-2 dates
    assert c.get("/api/brief/nope.md").status_code == 404
