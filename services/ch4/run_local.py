"""Run the frozen pretrained detectors on this laptop (CPU), one granule at a time. Costs nothing.

Same code as the Modal service (pretrained_core.process); MAPL reads EMIT with the low-memory loader
from backend/scripts/mapl_lowmem.py. Each granule's raw files are deleted after processing.

    backend\\.venv-mapl\\Scripts\\python.exe services\\ch4\\run_local.py --subdir feat_delhi --granules G1 G2 ...
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BE = ROOT / "backend"
LP = "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected/EMITL1BRAD.001"
GRAN = re.compile(r"^\d{8}T\d{6}_\d{7}_\d{3}$")
sys.path.insert(0, str(Path(__file__).parent))


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _token() -> str:
    tok = os.environ.get("EARTHDATA_TOKEN")
    if tok:
        return tok
    for env in (BE / ".env", ROOT / ".env"):
        if env.exists():
            for line in env.read_text(encoding="utf-8").splitlines():
                m = re.match(r"\s*(EARTHDATA_TOKEN|EARTH_DATA_TOKEN)\s*=\s*(.*)", line)
                if m:
                    return m.group(2).strip().strip('"')
    raise SystemExit("no EARTHDATA_TOKEN in the environment or .env")


def _download(url: str, out: Path):
    if Path(str(out) + ".done").exists():  # fast_download writes this marker only after a complete file
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ | {"EARTHDATA_TOKEN": _token()}
    subprocess.run([str(BE / ".venv" / "Scripts" / "python.exe"), "-m", "scripts.fast_download", url, str(out), "--parts", "8"],
                   cwd=BE, env=env, check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--subdir", required=True, help="feature folder under backend/data/ch4, e.g. feat_delhi")
    ap.add_argument("--granules", nargs="+", required=True)
    ap.add_argument("--keep-raw", action="store_true")
    a = ap.parse_args()
    for v in ("PROJ_LIB", "PROJ_DATA", "GDAL_DATA"):
        os.environ.pop(v, None)
    core = _load(Path(__file__).parent / "pretrained_core.py", "pretrained_core")
    lowmem = _load(BE / "scripts" / "mapl_lowmem.py", "mapl_lowmem")
    model_dir = BE / "data" / "models" / "mapl-emit-v4"
    if not (model_dir / "saved_model.pb").exists():
        raise SystemExit(f"MAPL weights missing in {model_dir}")
    out_dir = BE / "data" / "ch4" / "pre" / a.subdir
    raw_root = BE / "data" / "ch4" / "raw_tmp"
    for g in a.granules:
        if not GRAN.match(g):
            raise SystemExit(f"bad granule id {g!r}")
        feat = BE / "data" / "ch4" / a.subdir / f"{g}.npz"
        if not feat.exists():
            print(g, "skipped: no feature file", feat)
            continue
        if (out_dir / f"{g}.npz").exists() and (out_dir / f"{g}.json").exists():
            print(g, "already done")
            continue
        free_gb = shutil.disk_usage(BE).free / 1e9
        if free_gb < 15:
            raise SystemExit(f"only {free_gb:.1f} GB free on the data drive; stopping to keep >= 10 GB")
        t0 = time.time()
        raw = raw_root / g
        rad = raw / f"EMIT_L1B_RAD_001_{g}.nc"
        _download(f"{LP}/EMIT_L1B_RAD_001_{g}/{rad.name}", rad)
        _download(f"{LP}/EMIT_L1B_RAD_001_{g}/EMIT_L1B_OBS_001_{g}.nc", raw / f"EMIT_L1B_OBS_001_{g}.nc")
        t_dl = time.time() - t0
        res = core.process(g, rad, feat, out_dir, model_dir, reader=lowmem.lean_read_emit_netcdf)
        res["seconds"]["download"] = round(t_dl, 1)
        res["where"] = "laptop CPU"
        info_p = out_dir / f"{g}.json"
        info = json.loads(info_p.read_text())
        info["seconds"] = res["seconds"]
        info["where"] = "laptop CPU"
        info_p.write_text(json.dumps(info, indent=1, default=str))
        print(json.dumps(res, default=str))
        if not a.keep_raw:
            shutil.rmtree(raw, ignore_errors=True)


if __name__ == "__main__":
    main()
