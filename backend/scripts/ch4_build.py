"""Build methane records and overlays for every region from local feature files.

    python -m scripts.ch4_build                       # uses data/ch4/final
    python -m scripts.ch4_build --bundle data/ch4/final --regions mumbai delhi nagpur
"""
import argparse
import glob
import json
import time
from pathlib import Path

from spectra.science import ch4_records

FEAT = {"mumbai": "feat", "delhi": "feat_delhi", "nagpur": "feat_nagpur"}
PLM_META = r"D:\nagpur hacks\datasets\SDG-01\emit\ch4plm_v002"


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None  # NASA writes "NA" when it has no estimate


def nasa_meta_by_day() -> dict:
    """NASA's own plume metadata (max concentration, wind, emission estimate), keyed by date, for reference only."""
    out = {}
    for f in glob.glob(str(Path(PLM_META) / "*" / "*META*.json")):
        p = json.loads(Path(f).read_text())["features"][0]["properties"]
        day = p["UTC Time Observed"][:10].replace("-", "")
        out.setdefault(day, {"plumes": []})["plumes"].append({
            "plume_id": p.get("Plume ID"), "max_ppm_m": _num(p.get("Max Plume Concentration (ppm m)")),
            "emission_kg_h": _num(p.get("Emissions Rate Estimate (kg/hr)")),
            "emission_uncertainty_kg_h": _num(p.get("Emissions Rate Estimate Uncertainty (kg/hr)")),
            "wind_m_s": _num(p.get("Wind Speed (m/s)")),
            "lat": _num(p.get("Latitude of max concentration")), "lon": _num(p.get("Longitude of max concentration"))})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default="data/ch4/final")
    ap.add_argument("--regions", nargs="*", default=list(FEAT))
    ap.add_argument("--out", default="data/ch4/out")
    a = ap.parse_args()
    meta = nasa_meta_by_day()
    for r in a.regions:
        fd = Path("data/ch4") / FEAT[r]
        if not any(fd.glob("*.npz")):
            print(r, "no feature files in", fd)
            continue
        t = time.time()
        idx = ch4_records.build_region(r, fd, Path(a.bundle), Path(a.out), meta)
        n = sum(s["records"] for s in idx["scenes"]); c = sum(s["confirmed"] for s in idx["scenes"])
        print(f"{r}: {len(idx['scenes'])} scenes, {n} records ({c} confirmed) in {time.time() - t:.1f} s")


if __name__ == "__main__":
    main()
