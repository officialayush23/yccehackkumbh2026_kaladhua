"""Methane records builder (pretrained-detector path): schema, determinism and input validation.

The real-granule test reads the Mumbai feature file and detector output in data/ch4 (skipped when the data
is not on this machine). The tiny synthetic scenes below are test fixtures only, never shown in the app.
"""
import json
import math
from pathlib import Path

import numpy as np
import pytest

from scripts import ch4_build, ch4_pipeline
from spectra.science import ch4_records, ch4_records_pre
from spectra.science.ch4_records import InputError

CH4 = Path(__file__).resolve().parents[1] / "data" / "ch4"
G = "20260222T055246_2605304_013"
REAL_FEAT, REAL_PRE = CH4 / "feat", CH4 / "pre" / "feat"
HAVE_REAL = all(p.exists() for p in (REAL_FEAT / f"{G}.npz", REAL_PRE / f"{G}.npz", REAL_PRE / f"{G}.json"))

RECORD_KEYS = {"id", "mission", "status", "date_utc", "geometry", "centroid", "peak", "score", "severity",
               "measurements", "checks", "reasons", "reference", "provenance"}
MEASUREMENT_KEYS = {"area_px", "area_km2", "max_ppm_m", "mean_ppm_m", "spectral_fit_ppm_m", "spectral_fit_r",
                    "max_snr", "max_prob"}
CHECK_NAMES = ["clear_scene", "not_cloud", "not_water", "spectral_fit", "linknet_agrees", "matched_filter_agrees"]


def assert_schema(rec: dict, g: str):
    assert set(rec) == RECORD_KEYS
    assert rec["mission"] == "methane"
    assert rec["status"] in {"confirmed", "candidate"}
    assert rec["id"].startswith(f"ch4-{g}-m")
    assert rec["date_utc"].endswith("Z") and rec["date_utc"][:10].replace("-", "") == g[:8]
    assert rec["geometry"]["type"] in {"Polygon", "MultiPolygon"} and rec["geometry"]["coordinates"]
    for k in ("centroid", "peak"):
        assert len(rec[k]) == 2 and all(isinstance(v, float) for v in rec[k])
    assert rec["severity"] in {"low", "moderate", "high"}
    assert set(rec["measurements"]) == MEASUREMENT_KEYS
    assert [c["name"] for c in rec["checks"]] == CHECK_NAMES
    for c in rec["checks"]:
        assert isinstance(c["passed"], bool) and isinstance(c["rule"], str) and c["rule"]
    assert rec["reasons"] == [c["name"] for c in rec["checks"] if not c["passed"]]
    # confirmed = clear scene, not cloud, not water and the plume's own spectrum shows methane
    assert (rec["status"] == "confirmed") == all(c["passed"] for c in rec["checks"][:4])
    assert rec["reference"]["source"] == "NASA EMIT L2B CH4PLM v002"
    assert isinstance(rec["reference"]["overlaps_nasa_plume"], bool)
    prov = rec["provenance"]
    assert prov["granule"] == f"EMIT_L1B_RAD_001_{g}" and prov["mask_granule"] == f"EMIT_L2A_MASK_001_{g}"
    assert prov["record_version"] == ch4_records_pre.RECORD_VERSION
    assert {"primary", "unit_factor_ppm_m_per_raw", "second_opinion", "vetting"} <= set(prov["model"])
    assert "code_commit" in prov


# ----------------------------------------------------------------------------- real Mumbai granule
@pytest.mark.skipif(not HAVE_REAL, reason="real Mumbai feature/detector files not on this machine")
def test_real_granule_records_are_schema_valid_and_deterministic(tmp_path):
    meta = ch4_build.nasa_meta_by_day().get(G[:8])
    a = ch4_records_pre.build_scene(REAL_FEAT / f"{G}.npz", REAL_PRE, tmp_path / "a", meta)
    b = ch4_records_pre.build_scene(REAL_FEAT / f"{G}.npz", REAL_PRE, tmp_path / "b", meta)
    assert a == b
    recs = json.loads((tmp_path / "a" / f"{G}.records.json").read_text())
    assert recs and len(recs) == a["records"]
    assert a["confirmed"] == sum(r["status"] == "confirmed" for r in recs)
    for r in recs:
        assert_schema(r, G)
    assert len({r["id"] for r in recs}) == len(recs)
    for name in (f"{G}.records.json", f"{G}.prob.png", f"{G}.mf.png"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes(), name
    for d in ("a", "b"):
        assert not list((tmp_path / d).glob("*.tmp")), "temporary files left behind"
    raw = (tmp_path / "a" / f"{G}.records.json").read_text()
    assert "generated" not in raw and "NaN" not in raw and "Infinity" not in raw


def test_feature_order_matches_service():
    assert ch4_records.FEATURES == ch4_records.ch4_model._core().FEATURES


# ----------------------------------------------------------------------------- synthetic scenes
SG = "20250101T050000_2500105_001"
TR = np.array([0.0005, 0.0, 72.9, 0.0, -0.0005, 19.1])
H = W = 40


def make_scene(root: Path, g: str = SG, plume: bool = False, cloud: bool = False, pre_shape=(H, W),
               pre_tr=TR, vet_t: float = 8.0, mapl_nan: bool = False, ln_p: float = 0.9, mf_add: float = 900.0,
               core: dict | None = None) -> tuple[Path, Path]:
    rng = np.random.default_rng(0)
    feat, pre = root / "feat", root / "pre"
    feat.mkdir(parents=True, exist_ok=True)
    pre.mkdir(parents=True, exist_ok=True)
    x = np.zeros((10, H, W), np.float32)
    x[0] = rng.normal(0, 50, (H, W))
    x[1] = x[0] / 50
    x[2] = 1.0
    sl = (slice(10, 20), slice(10, 20))
    if plume:
        x[0][sl] += mf_add
        x[1][sl] = x[0][sl] / 50
    if cloud:
        x[8][sl] = 1.0
    np.savez_compressed(feat / f"{g}.npz", x=x.astype(np.float16), label=np.zeros((H, W), np.uint8),
                        valid=np.ones((H, W), bool), transform=TR, features=np.array(ch4_records.FEATURES))
    ph, pw = pre_shape
    ppm = np.zeros((ph, pw), np.float32)
    lab = np.zeros((ph, pw), np.int16)
    prob = np.zeros((ph, pw), np.float16)
    if plume:
        ppm[sl], lab[sl], prob[sl] = 1500.0, 1, ln_p
    if mapl_nan:
        ppm[:] = np.nan
    np.savez_compressed(pre / f"{g}.npz", mapl_ppm=ppm, mapl_labels=lab, linknet_prob=prob, transform=np.asarray(pre_tr))
    vet = {"1": {"fit_ppm_m": 900.0, "t": vet_t, "r": 0.8}} if plume else {}
    vets = {"mapl": vet, "linknet": {}} | ({"mapl_core": core} if core is not None else {})
    (pre / f"{g}.json").write_text(json.dumps({"granule": g, "vet": vets, "unit_factor": 23.6326,
                                                "mapl_commit": "0" * 40, "linknet": "fixture"}, allow_nan=True))
    return feat / f"{g}.npz", pre


def test_no_detections(tmp_path):
    f, pre = make_scene(tmp_path)
    s = ch4_records_pre.build_scene(f, pre, tmp_path / "out", None)
    assert s["records"] == 0 and s["status"] == "ok" and s["shape"] == [H, W]
    assert json.loads((tmp_path / "out" / f"{SG}.records.json").read_text()) == []
    assert (tmp_path / "out" / f"{SG}.prob.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_clear_detection_is_confirmed(tmp_path):
    """Control for the cloud case: the same plume on clear ground passes every check."""
    f, pre = make_scene(tmp_path, plume=True)
    ch4_records_pre.build_scene(f, pre, tmp_path / "out", None)
    (r,) = json.loads((tmp_path / "out" / f"{SG}.records.json").read_text())
    assert_schema(r, SG)
    assert r["status"] == "confirmed" and r["reasons"] == []


def test_detection_on_cloud_is_not_confirmed(tmp_path):
    f, pre = make_scene(tmp_path, plume=True, cloud=True)
    ch4_records_pre.build_scene(f, pre, tmp_path / "out", None)
    (r,) = json.loads((tmp_path / "out" / f"{SG}.records.json").read_text())
    assert_schema(r, SG)
    assert r["status"] == "candidate"
    assert "not_cloud" in r["reasons"]


def test_nan_fit_gives_null_not_nan(tmp_path):
    f, pre = make_scene(tmp_path, plume=True, vet_t=math.nan)
    ch4_records_pre.build_scene(f, pre, tmp_path / "out", None)
    (r,) = json.loads((tmp_path / "out" / f"{SG}.records.json").read_text())
    assert r["score"] is None and "spectral_fit" in r["reasons"]
    assert r["status"] == "candidate"   # no usable spectral fit: kept as a record, never confirmed


def test_plume_with_no_supporting_check_is_kept_as_candidate(tmp_path):
    f, pre = make_scene(tmp_path, plume=True, vet_t=1.0, ln_p=0.0, mf_add=0.0)
    ch4_records_pre.build_scene(f, pre, tmp_path / "out", None)
    (r,) = json.loads((tmp_path / "out" / f"{SG}.records.json").read_text())
    assert_schema(r, SG)
    assert r["status"] == "candidate"
    assert r["reasons"] == ["spectral_fit", "linknet_agrees", "matched_filter_agrees"]


def test_spectral_fit_prefers_plume_core_and_falls_back(tmp_path):
    f, pre = make_scene(tmp_path / "a", plume=True, vet_t=1.0, ln_p=0.0, mf_add=0.0,
                        core={"1": {"fit_ppm_m": 700.0, "t": 5.5, "r": 0.7}})
    ch4_records_pre.build_scene(f, pre, tmp_path / "a" / "out", None)
    (r,) = json.loads((tmp_path / "a" / "out" / f"{SG}.records.json").read_text())
    fit = r["checks"][3]
    assert fit["passed"] and fit["value"] == 5.5 and "vet.mapl_core" in fit["rule"]
    assert r["measurements"]["spectral_fit_ppm_m"] == 700.0 and r["status"] == "confirmed"
    f, pre = make_scene(tmp_path / "b", plume=True, vet_t=4.0, core={"1": None})
    ch4_records_pre.build_scene(f, pre, tmp_path / "b" / "out", None)
    (r,) = json.loads((tmp_path / "b" / "out" / f"{SG}.records.json").read_text())
    assert r["checks"][3]["value"] == 4.0 and "vet.mapl)" in r["checks"][3]["rule"]


def test_mismatched_grid_raises_clear_error(tmp_path):
    f, pre = make_scene(tmp_path, plume=True, pre_shape=(H, W + 1))
    with pytest.raises(InputError, match="grid mismatch"):
        ch4_records_pre.build_scene(f, pre, tmp_path / "out", None)
    assert not (tmp_path / "out").exists() or not any((tmp_path / "out").iterdir())


def test_shifted_transform_raises(tmp_path):
    shifted = TR.copy()
    shifted[2] += TR[0]   # one pixel east, same shape
    f, pre = make_scene(tmp_path, pre_tr=shifted)
    with pytest.raises(InputError, match="transform"):
        ch4_records_pre.build_scene(f, pre, tmp_path / "out", None)


def test_all_nan_detector_output_raises(tmp_path):
    f, pre = make_scene(tmp_path, plume=True, mapl_nan=True)
    with pytest.raises(InputError, match="NaN"):
        ch4_records_pre.build_scene(f, pre, tmp_path / "out", None)


def test_missing_detector_output_and_bad_granule_name(tmp_path):
    f, pre = make_scene(tmp_path)
    (pre / f"{SG}.json").unlink()
    with pytest.raises(InputError, match="detector output not found"):
        ch4_records_pre.build_scene(f, pre, tmp_path / "out", None)
    bad = f.with_name("scene1.npz")
    f.rename(bad)
    with pytest.raises(InputError, match="granule id"):
        ch4_records.load_features(bad)


def test_empty_scene_raises(tmp_path):
    p = tmp_path / f"{SG}.npz"
    np.savez(p, x=np.zeros((10, 0, 5), np.float16), valid=np.zeros((0, 5), bool), transform=TR)
    with pytest.raises(InputError, match="empty scene"):
        ch4_records.load_features(p)


def test_region_skips_bad_scene_and_keeps_good_one(tmp_path):
    g2 = "20250102T050000_2500205_002"
    make_scene(tmp_path, plume=True)
    make_scene(tmp_path, g=g2, pre_shape=(H - 1, W))
    out = tmp_path / "out"
    idx = ch4_records_pre.build_region("synthetic", tmp_path / "feat", tmp_path / "pre", out, None)
    assert [s["granule"] for s in idx["scenes"]] == [SG]
    assert idx["errors"][0]["granule"] == g2 and "grid mismatch" in idx["errors"][0]["error"]
    first = (out / "synthetic" / f"{SG}.records.json").read_bytes()
    ch4_records_pre.build_region("synthetic", tmp_path / "feat", tmp_path / "pre", out, None)
    assert (out / "synthetic" / f"{SG}.records.json").read_bytes() == first   # idempotent rerun
    assert not list((out / "synthetic").glob("*.tmp"))


def test_region_where_every_scene_fails_leaves_index_untouched(tmp_path):
    make_scene(tmp_path, pre_shape=(H, W + 2))
    out = tmp_path / "out" / "synthetic"
    out.mkdir(parents=True)
    (out / "index.json").write_text('{"keep": true}')
    with pytest.raises(InputError, match="every scene failed"):
        ch4_records_pre.build_region("synthetic", tmp_path / "feat", tmp_path / "pre", tmp_path / "out", None)
    assert json.loads((out / "index.json").read_text()) == {"keep": True}


def test_bad_region_name_rejected(tmp_path):
    with pytest.raises(InputError, match="region"):
        ch4_records_pre.build_region("Mumbai City", tmp_path, tmp_path, tmp_path, None)


def test_pipeline_bbox_and_temporal_validation():
    assert ch4_pipeline.check_bbox([72.75, 18.85, 73.15, 19.30]) == [72.75, 18.85, 73.15, 19.30]
    for bad in ([73.15, 18.85, 72.75, 19.30], [72.75, 19.30, 73.15, 18.85], [72.0, 18.0, 190.0, 19.0]):
        with pytest.raises(SystemExit, match="west south east north"):
            ch4_pipeline.check_bbox(bad)
    with pytest.raises(SystemExit, match="temporal"):
        ch4_pipeline.check_temporal("2024-01-01")
    with pytest.raises(SystemExit, match="before"):
        ch4_pipeline.check_temporal("2025-01-01T00:00:00Z,2024-01-01T00:00:00Z")
