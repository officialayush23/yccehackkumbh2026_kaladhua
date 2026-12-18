"""Run MAPL-EMIT for one or more EMIT granules on the deployed Modal GPU service and save
the outputs where scripts/methane-validation.ps1 and eval_methane.py expect them.

  python -m scripts.mapl_remote 20260402T045251_2609203_002 [more granules] [--out data/mapl]

Needs the service deployed once:  modal deploy services/mapl/modal_app.py
Granules already present in --out are skipped (use --force to rerun).
"""
import argparse
import json
import sys
import time
from pathlib import Path

import modal


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("granules", nargs="+")
    ap.add_argument("--out", default="data/mapl")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    todo = [g for g in a.granules if a.force or not (out / f"MAPL_{g}_plumes.npy").exists()]
    for g in sorted(set(a.granules) - set(todo)):
        print(f"{g}: already have MAPL outputs, skipping")
    if not todo:
        return 0

    fn = modal.Function.from_name("spectra-mapl", "run_granule")
    t0 = time.time()
    results = list(fn.map(todo, return_exceptions=True))  # granules run in parallel containers
    for g, files in zip(todo, results):
        if isinstance(files, Exception):
            print(f"{g}: FAILED on Modal: {files}", file=sys.stderr)
            continue
        for name, data in files.items():
            (out / name).write_bytes(data)
        run = json.loads(files[f"MAPL_{g}_run.json"])
        (out / f"MAPL_{g}_seconds.txt").write_text(str(run["inference_seconds"]), encoding="ascii")
        print(f"{g}: {len(files)} files, inference {run['inference_seconds']} s on {run['gpu'] or 'CPU'}")
    print(f"total wall time {time.time() - t0:.0f} s")
    return 0 if all((out / f"MAPL_{g}_plumes.npy").exists() for g in todo) else 1


if __name__ == "__main__":
    sys.exit(main())
