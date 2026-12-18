"""Build methane records and overlays for every region from local feature files.

    python -m scripts.ch4_build                       # pretrained detectors, every known region
    python -m scripts.ch4_build --detector unet --bundle data/ch4/final --regions mumbai delhi nagpur

Default paths are relative to backend/, so the command works from any folder. Re-running is safe: the
output for the same inputs is byte-identical (index.json keeps a generated_utc stamp). Scenes whose inputs
fail validation are listed under "errors" in index.json and make the command exit with status 1.
"""
import argparse
import glob
import json
import os
import sys
import time
from pathlib import Path

from spectra.science import ch4_records, ch4_records_pre
from spectra.science.ch4_records import InputError

BACKEND = Path(__file__).resolve().parents[1]
CH4 = BACKEND / "data" / "ch4"
FEAT = {"mumbai": "feat", "delhi": "feat_delhi", "nagpur": "feat_nagpur"}
PLM_META = os.environ.get("CH4_PLM_META", str(Path(__file__).resolve().parents[1] / "data" / "ch4" / "plm_meta"))


def feat_subdir(region: str) -> str:
    """Feature folder name under data/ch4 (new regions use feat_<region>, as the pipeline writes them)."""
    return FEAT.get(region, f"feat_{region}")


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None  # NASA writes "NA" when it has no estimate


def nasa_meta_by_day(root: str = PLM_META) -> dict:
    """NASA's own plume metadata (max concentration, wind, emission estimate), keyed by date, for reference only."""
    out = {}
    if not Path(root).is_dir():
        print(f"warning: NASA plume metadata folder {root} not found; records get no reference.nasa block "
              f"(set CH4_PLM_META or --plume-meta)")
        return out
    for f in sorted(glob.glob(str(Path(root) / "*" / "*META*.json"))):
        try:
            p = json.loads(Path(f).read_text())["features"][0]["properties"]
            day = p["UTC Time Observed"][:10].replace("-", "")
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise InputError(f"{f}: not a NASA CH4PLM metadata file ({type(e).__name__}: {e})") from e
        out.setdefault(day, {"plumes": []})["plumes"].append({
            "plume_id": p.get("Plume ID"), "max_ppm_m": _num(p.get("Max Plume Concentration (ppm m)")),
            "emission_kg_h": _num(p.get("Emissions Rate Estimate (kg/hr)")),
            "emission_uncertainty_kg_h": _num(p.get("Emissions Rate Estimate Uncertainty (kg/hr)")),
            "wind_m_s": _num(p.get("Wind Speed (m/s)")),
            "lat": _num(p.get("Latitude of max concentration")), "lon": _num(p.get("Longitude of max concentration"))})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default=str(CH4 / "final"))
    ap.add_argument("--regions", nargs="*", default=list(FEAT))
    ap.add_argument("--out", default=str(CH4 / "out"))
    ap.add_argument("--feat-root", default=str(CH4), help="folder holding <feat subdir>/ and pre/<feat subdir>/")
    ap.add_argument("--plume-meta", default=PLM_META, help="folder of NASA CH4PLM v002 metadata (reference only)")
    ap.add_argument("--detector", choices=["pretrained", "unet"], default="pretrained",
                    help="pretrained = frozen MAPL-EMIT v4 + spectral vetting (default); unet = our from-scratch model")
    a = ap.parse_args(argv)
    meta = nasa_meta_by_day(a.plume_meta)
    root = Path(a.feat_root)
    bad = 0
    for r in a.regions:
        try:
            ch4_records.check_region(r)
        except InputError as e:
            print(e)
            bad += 1
            continue
        fd = root / feat_subdir(r)
        if not any(fd.glob("*.npz")):
            print(r, "no feature files in", fd)
            continue
        t = time.time()
        try:
            if a.detector == "pretrained":
                pre = root / "pre" / feat_subdir(r)
                if not any(pre.glob("*.npz")):
                    print(r, "no pretrained-detector outputs in", pre)
                    continue
                idx = ch4_records_pre.build_region(r, fd, pre, Path(a.out), meta)
            else:
                idx = ch4_records.build_region(r, fd, Path(a.bundle), Path(a.out), meta)
        except InputError as e:
            print(f"{r}: FAILED, {e}")
            bad += 1
            continue
        n = sum(s["records"] for s in idx["scenes"]); c = sum(s["confirmed"] for s in idx["scenes"])
        err = idx.get("errors", [])
        print(f"{r}: {len(idx['scenes'])} scenes, {n} records ({c} confirmed) in {time.time() - t:.1f} s"
              + (f"; {len(err)} scenes skipped, see errors in index.json" if err else ""))
        bad += bool(err)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
