"""Methane pipeline, one command from an area to dashboard-ready records.

    python -m scripts.ch4_pipeline --region mumbai --bbox 72.75 18.85 73.15 19.30
    python -m scripts.ch4_pipeline --region mumbai --steps records            # rebuild records only
    python -m scripts.ch4_pipeline --region mumbai --dry-run                  # show what would run, run nothing

Steps (each skips work already done, so an interrupted run can simply be started again):
  search   NASA CMR: every EMIT L1B granule over the bbox + NASA CH4PLM plume outlines -> manifest
           (an existing manifest for the same bbox and time range is reused unless --refresh)
  prep     Modal: our matched filter, EMIT cloud/water masks, NASA labels on the AOI grid
           (only granules not yet prepared or skipped according to prep_results_<subdir>.json)
  pull     copy the feature files to the laptop (only prepared granules missing or unreadable locally)
  detect   Modal: frozen MAPL-EMIT v4 (unit-corrected) + frozen Mag1c-SAS/LinkNet + spectral vetting
           (only granules whose detector output is missing or unreadable)
  records  laptop: deterministic plume records, overlays and pixel arrays read by the API and dashboard
Input:  an area (bbox) and a region name.   Output: data/ch4/out/<region>/ served at /api/ch4/<region>/...
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import numpy as np  # noqa: E402
import requests  # noqa: E402

from scripts import ch4_build  # noqa: E402
from spectra.science.ch4_records import (GRANULE_RE, InputError, atomic_write, check_region,  # noqa: E402
                                         json_bytes, load_features)

CH4 = BACKEND / "data" / "ch4"
CMR = "https://cmr.earthdata.nasa.gov/search/granules.json"
STEPS = ("search", "prep", "pull", "detect", "records")


def check_bbox(bbox):
    if bbox is None:
        return None
    w, s, e, n = (float(v) for v in bbox)
    if not all(map(lambda v: v == v and abs(v) != float("inf"), (w, s, e, n))):
        raise SystemExit(f"--bbox must be 4 finite numbers, got {bbox}")
    if not (-180 <= w < e <= 180):
        raise SystemExit(f"--bbox order is west south east north; need -180 <= west < east <= 180, got west={w} east={e}")
    if not (-90 <= s < n <= 90):
        raise SystemExit(f"--bbox order is west south east north; need -90 <= south < north <= 90, got south={s} north={n}")
    return [w, s, e, n]


def check_temporal(t):
    if not t:
        return None
    parts = t.split(",")
    try:
        if len(parts) != 2:
            raise ValueError
        a, b = (datetime.strptime(p.strip(), "%Y-%m-%dT%H:%M:%SZ") for p in parts)
    except ValueError:
        raise SystemExit(f"--temporal must be START,END like 2024-01-01T00:00:00Z,2026-12-31T23:59:59Z, got {t!r}") from None
    if a >= b:
        raise SystemExit(f"--temporal start must be before end, got {t!r}")
    return t


def cmr(short, version, bbox, temporal=None):
    out, page = [], 1
    while True:
        params = {"short_name": short, "version": version, "bounding_box": ",".join(map(str, bbox)),
                  "page_size": 500, "page_num": page, "provider": "LPCLOUD"}
        if temporal:
            params["temporal"] = temporal
        r = requests.get(CMR, params=params, timeout=90)
        if r.status_code != 200:
            raise SystemExit(f"search: NASA CMR returned HTTP {r.status_code} for {short}: {r.text[:300]}")
        try:
            es = r.json()["feed"]["entry"]
        except (ValueError, KeyError) as e:
            raise SystemExit(f"search: unexpected NASA CMR response for {short} ({e})") from e
        out += es
        if len(es) < 500:
            return out
        page += 1


def _read_manifest(p: Path) -> dict:
    try:
        m = json.loads(p.read_text())
    except (OSError, ValueError) as e:
        raise SystemExit(f"{p}: cannot read manifest ({e}); run the search step") from e
    for k in ("aoi", "granules", "plume_urls"):
        if k not in m:
            raise SystemExit(f"{p}: manifest lacks '{k}'")
    bad = [g for g in m["granules"] if not GRANULE_RE.match(str(g))]
    if bad:
        raise SystemExit(f"{p}: granule ids not in YYYYMMDDTHHMMSS_ORBIT7_SCENE3 form: {bad[:5]}")
    return m


def search(region, bbox, temporal, refresh=False):
    p = CH4 / f"{region}_manifest.json"
    if p.exists() and not refresh:
        m = _read_manifest(p)
        if [float(v) for v in m["aoi"]] == bbox and m.get("temporal") == temporal:
            print(f"search: reusing {p} ({len(m['granules'])} EMIT passes); --refresh to search again")
            return p
    l1 = sorted({e["title"].replace("EMIT_L1B_RAD_001_", "") for e in cmr("EMITL1BRAD", "001", bbox, temporal)})
    bad = [g for g in l1 if not GRANULE_RE.match(g)]
    if bad:
        raise SystemExit(f"search: unexpected EMIT granule titles from CMR: {bad[:5]}")
    pl = cmr("EMITL2BCH4PLM", "002", bbox, temporal)
    urls = sorted({l["href"] for e in pl for l in e.get("links", []) if l["href"].startswith("https") and l["href"].endswith(".tif")})
    m = {"aoi": bbox, "granules": l1, "plume_urls": urls, "source": f"CMR EMITL1BRAD.001 + EMITL2BCH4PLM.002 over {region}"}
    if temporal:
        m["temporal"] = temporal
    atomic_write(p, json_bytes(m))
    print(f"search: {len(l1)} EMIT passes, {len(urls)} NASA plume outlines -> {p}")
    return p


def modal(*args, dry=False):
    env = os.environ | {"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    cmd = [sys.executable, "-m", "modal", "run", *args]
    print(">", " ".join(cmd))
    if not dry:
        subprocess.run(cmd, cwd=ROOT, env=env, check=True)


def _prep_results(sub: str) -> dict:
    """granule -> last prep result ('shape' = prepared, 'skipped' = AOI outside swath, 'error')."""
    out = {}
    for name in (["prep_results.json"] if sub == "feat" else []) + [f"prep_results_{sub}.json"]:
        p = CH4 / name
        if p.exists():
            for r in json.loads(p.read_text()):
                out[r["granule"]] = r
    return out


def _readable_features(p: Path) -> bool:
    try:
        load_features(p)
        return True
    except InputError as e:
        print(f"  {e}")
        return False


def _readable_detector(d: Path, g: str) -> bool:
    try:
        with np.load(d / f"{g}.npz") as z:
            z.files
        json.loads((d / f"{g}.json").read_text())
        return True
    except Exception:
        return False


def _todo_manifest(region: str, m: dict, granules: list[str]) -> Path:
    p = CH4 / f"{region}_manifest.todo.json"
    atomic_write(p, json_bytes(m | {"granules": granules}))
    return p


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", required=True)
    ap.add_argument("--bbox", nargs=4, type=float, help="west south east north (degrees)")
    ap.add_argument("--temporal", help="e.g. 2024-01-01T00:00:00Z,2026-12-31T23:59:59Z")
    ap.add_argument("--steps", default=",".join(STEPS))
    ap.add_argument("--refresh", action="store_true", help="search CMR again even if a manifest exists")
    ap.add_argument("--dry-run", action="store_true", help="print the Modal commands instead of running them")
    a = ap.parse_args(argv)
    try:
        check_region(a.region)
    except InputError as e:
        raise SystemExit(str(e)) from None
    steps = [s.strip() for s in a.steps.split(",") if s.strip()]
    unknown = [s for s in steps if s not in STEPS]
    if unknown:
        raise SystemExit(f"unknown steps {unknown}; choose from {list(STEPS)}")
    bbox, temporal = check_bbox(a.bbox), check_temporal(a.temporal)
    sub = ch4_build.feat_subdir(a.region)
    feat_dir, pre_dir = CH4 / sub, CH4 / "pre" / sub
    manifest = CH4 / f"{a.region}_manifest.json"
    if "search" in steps:
        if not bbox:
            raise SystemExit("--bbox is required for the search step")
        manifest = search(a.region, bbox, temporal, a.refresh)
    if any(s in steps for s in ("prep", "pull", "detect")):
        if not manifest.exists():
            raise SystemExit(f"{manifest} not found; run the search step with --bbox first")
        m = _read_manifest(manifest)
    if "prep" in steps:
        done = _prep_results(sub)
        todo = [g for g in m["granules"] if not (feat_dir / f"{g}.npz").exists()
                and not ("shape" in done.get(g, {}) or "skipped" in done.get(g, {}))]
        if not todo:
            print(f"prep: nothing to do ({len(m['granules'])} granules prepared or outside the AOI)")
        else:
            print(f"prep: {len(todo)} of {len(m['granules'])} granules")
            tm = _todo_manifest(a.region, m, todo)
            modal("services/ch4/modal_app.py::prep_all", "--manifest", tm.relative_to(ROOT).as_posix(), "--subdir", sub, dry=a.dry_run)
            if not a.dry_run:   # prep_all rewrote the results file with this batch only: merge with earlier batches
                p = CH4 / f"prep_results_{sub}.json"
                new = {r["granule"]: r for r in json.loads(p.read_text())} if p.exists() else {}
                atomic_write(p, json_bytes([(done | new)[g] for g in m["granules"] if g in (done | new)]))
    if "pull" in steps:
        done = _prep_results(sub)
        ready = [g for g in m["granules"] if "shape" in done.get(g, {})] if done else list(m["granules"])
        todo = [g for g in ready if not (feat_dir / f"{g}.npz").exists() or not _readable_features(feat_dir / f"{g}.npz")]
        if not todo:
            print(f"pull: nothing to do ({len(ready)} feature files present)")
        else:
            print(f"pull: {len(todo)} feature files")
            tm = _todo_manifest(a.region, m, todo)
            modal("services/ch4/modal_app.py::pull", "--manifest", tm.relative_to(ROOT).as_posix(), "--subdir", sub, dry=a.dry_run)
            if not a.dry_run:
                bad = [g for g in todo if (feat_dir / f"{g}.npz").exists() and not _readable_features(feat_dir / f"{g}.npz")]
                if bad:
                    raise SystemExit(f"pull: {len(bad)} feature files failed validation: {bad}")
    if "detect" in steps:
        have = sorted(p.stem for p in feat_dir.glob("*.npz") if p.stem in set(m["granules"]))
        todo = [g for g in have if not _readable_detector(pre_dir, g)]
        if not todo:
            print(f"detect: nothing to do ({len(have)} detector outputs present)")
        else:
            print(f"detect: {len(todo)} of {len(have)} granules")
            modal("services/ch4/pretrained_app.py::run", "--manifest", manifest.relative_to(ROOT).as_posix(), "--subdir", sub,
                  "--only", ",".join(todo), dry=a.dry_run)
    if "records" in steps:
        if not any(pre_dir.glob("*.npz")):
            raise SystemExit(f"records: no detector outputs in {pre_dir}; run the detect step first")
        if a.dry_run:
            print(f"> records: python -m scripts.ch4_build --detector pretrained --regions {a.region}")
        else:
            rc = ch4_build.main(["--detector", "pretrained", "--regions", a.region])
            if rc:
                raise SystemExit(rc)


if __name__ == "__main__":
    main()
