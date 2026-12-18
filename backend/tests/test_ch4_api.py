"""Methane API on a region built in a temporary folder from the real Mumbai granule.

spectra.config is imported inside the fixture (not at module import) so test_pixel_api can still point
SPECTRA_DATA_DIR at its own temporary folder during collection.
"""
import json
import time
from pathlib import Path

import numpy as np
import pytest

from spectra.science import ch4_records, ch4_records_pre

CH4 = Path(__file__).resolve().parents[1] / "data" / "ch4"
G = "20260222T055246_2605304_013"
FEAT, PRE = CH4 / "feat" / f"{G}.npz", CH4 / "pre" / "feat"
pytestmark = pytest.mark.skipif(not (FEAT.exists() and (PRE / f"{G}.npz").exists() and (PRE / f"{G}.json").exists()),
                                reason="real Mumbai feature/detector files not on this machine")


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from fastapi.testclient import TestClient

    from spectra.api.main import app
    from spectra.config import settings

    data = tmp_path_factory.mktemp("spectra_data")
    out = data / "ch4" / "out" / "mumbai"
    scene = ch4_records_pre.build_scene(FEAT, PRE, out, None)
    ch4_records.write_index("mumbai", out, ch4_records_pre.MODEL_INFO, [scene], [])
    (data / "ch4" / "out" / "Bad-Name").mkdir()                     # not a valid region name: ignored
    (data / "ch4" / "out" / "Bad-Name" / "index.json").write_text("{}")
    (data / "ch4" / "out" / "broken").mkdir()                       # unreadable index: skipped, not a 500
    (data / "ch4" / "out" / "broken" / "index.json").write_text("{not json")
    old = settings.spectra_data_dir
    settings.spectra_data_dir = data
    try:
        yield TestClient(app)
    finally:
        settings.spectra_data_dir = old


@pytest.fixture(scope="module")
def records(client):
    return client.get("/api/ch4/mumbai/records").json()


def test_regions(client):
    r = client.get("/api/ch4/regions")
    assert r.status_code == 200
    (reg,) = r.json()
    assert reg["region"] == "mumbai" and reg["scenes"] == 1 and reg["records"] >= 1
    w, s, e, n = reg["bounds"]
    assert w < e and s < n


def test_scenes(client):
    j = client.get("/api/ch4/mumbai/scenes").json()
    assert j["region"] == "mumbai" and [s["granule"] for s in j["scenes"]] == [G]
    assert j["model"]["primary"].startswith("MAPL-EMIT v4")


def test_records_and_status_filter(client, records):
    assert records and all(r["status"] in {"confirmed", "candidate"} for r in records)
    conf = client.get("/api/ch4/mumbai/records", params={"status": "confirmed"}).json()
    assert conf == [r for r in records if r["status"] == "confirmed"]
    assert client.get("/api/ch4/mumbai/records", params={"status": "alert"}).status_code == 400
    assert client.get(f"/api/ch4/mumbai/{G}/records").json() == records


def test_overlays(client):
    for kind in ("prob", "mf"):
        r = client.get(f"/api/ch4/mumbai/{G}/overlay/{kind}.png")
        assert r.status_code == 200
        assert r.headers["content-type"] == "image/png"
        assert r.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert client.get(f"/api/ch4/mumbai/{G}/overlay/rgb.png").status_code == 400


def test_pixel_inside_outside_and_edges(client, records):
    lon, lat = records[0]["centroid"]
    r = client.get(f"/api/ch4/mumbai/{G}/pixel", params={"lon": lon, "lat": lat})
    assert r.status_code == 200
    j = r.json()
    assert set(j) == {"row", "col", "valid", "prob", "mf_ppm_m", "snr", "albedo", "cloud", "water", "inside_nasa_plume"}
    assert client.get(f"/api/ch4/mumbai/{G}/pixel", params={"lon": 10.0, "lat": 10.0}).status_code == 404
    with np.load(FEAT) as z:
        a, _, c, _, e, f = z["transform"][:6]
    # a hair west / north of the grid used to round to column / row 0; it is outside
    assert client.get(f"/api/ch4/mumbai/{G}/pixel", params={"lon": c - 0.3 * a, "lat": f + 0.5 * e}).status_code == 404
    assert client.get(f"/api/ch4/mumbai/{G}/pixel", params={"lon": c + 0.5 * a, "lat": f - 0.3 * e}).status_code == 404
    assert client.get(f"/api/ch4/mumbai/{G}/pixel", params={"lon": c + 0.5 * a, "lat": f + 0.5 * e}).status_code == 200
    assert client.get(f"/api/ch4/mumbai/{G}/pixel", params={"lon": "nan", "lat": lat}).status_code in (400, 422)


def test_bad_and_unknown_ids(client):
    assert client.get("/api/ch4/Mumbai!/scenes").status_code == 400
    assert client.get("/api/ch4/MUMBAI/records").status_code == 400
    assert client.get("/api/ch4/nowhere/scenes").status_code == 404
    assert client.get("/api/ch4/broken/scenes").status_code == 500
    for path in ("records", "overlay/prob.png", "pixel?lon=72.9&lat=19.1"):
        assert client.get(f"/api/ch4/mumbai/not-a-granule/{path}").status_code == 400
        assert client.get(f"/api/ch4/mumbai/20990101T000000_0000000_000/{path}").status_code == 404


def test_pixel_latency_p95(client, records):
    with np.load(FEAT) as z:
        a, _, c, _, e, f = z["transform"][:6]
        h, w = z["valid"].shape
    rng = np.random.default_rng(0)
    pts = [(c + (col + 0.5) * a, f + (row + 0.5) * e) for row, col in zip(rng.integers(0, h, 200), rng.integers(0, w, 200))]
    times = []
    for lon, lat in pts:
        t = time.perf_counter()
        r = client.get(f"/api/ch4/mumbai/{G}/pixel", params={"lon": lon, "lat": lat})
        times.append(time.perf_counter() - t)
        assert r.status_code == 200
    p95 = float(np.percentile(times, 95))
    print(f"pixel p95 {p95 * 1000:.1f} ms over {len(times)} calls")
    assert p95 < 0.5


def test_index_written_atomically(client):
    from spectra.config import settings

    d = settings.spectra_data_dir / "ch4" / "out" / "mumbai"
    assert json.loads((d / "index.json").read_text())["scenes"][0]["granule"] == G
    assert not list(d.glob("*.tmp"))
