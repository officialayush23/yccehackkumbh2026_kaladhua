import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from fastapi.concurrency import run_in_threadpool

from .. import evaluation
from ..agent.tools import jsonable
from ..config import settings

router = APIRouter(prefix="/api/eval", tags=["eval"])
RESULTS = lambda: settings.spectra_data_dir / "eval_results.json"  # noqa: E731


@router.get("")
def latest():
    p: Path = RESULTS()
    if not p.exists():
        raise HTTPException(404, "evaluation not run yet")
    return json.loads(p.read_text())


@router.get("/summary.txt", response_class=PlainTextResponse)
def summary_text():
    """Every measured result as an organised plain-text report (the start script prints it)."""
    from ..metrics_summary import summary
    return summary()


@router.get("/headline")
def headline():
    """The strongest measured results, each read from a result file (see metrics_summary.headline)."""
    from ..metrics_summary import headline as h
    return h()


@router.get("/methane")
def methane():
    """Methane validation vs NASA L2B (scripts/eval_methane.py), incl. MAPL-EMIT when it has run."""
    p: Path = settings.spectra_data_dir / "methane_eval.json"
    if not p.exists():
        raise HTTPException(404, "methane validation not run yet")
    return json.loads(p.read_text())


@router.get("/models")
def models():
    """Results of the trained or pretrained models (PROSAIL retrieval, MDN, methane segmentation), when they exist."""
    d = settings.spectra_data_dir
    out = {}
    for k, name in (("retrievals", "ml_eval.json"), ("methane_model", "methane_model_eval.json")):
        p = d / name
        if p.exists():
            out[k] = json.loads(p.read_text())
    # methane detectors scored on Delhi NCR and Nagpur (services/ch4seg): one row per detector
    rows = []
    cs = d / "ch4seg"
    lk = cs / "linknet_zero_shot.json"
    if lk.exists():
        z = json.loads(lk.read_text())
        rows.append({"detector": "Mag1c-SAS + LinkNet (Herec, Ruzicka et al. 2026), pretrained, not retrained", "setting": "authors' default 0.5, min 9 px",
                     "delhi": z["delhi"]["default_threshold_min_px_9"], "nagpur": z["nagpur"]["default_threshold_min_px_9"]})
    for arch, label in (("unet", "U-Net trained on NASA plume masks (ours)"), ("segformer", "SegFormer vision transformer trained on NASA plume masks (ours)")):
        p = cs / f"{arch}_s0.json"
        if p.exists():
            r = json.loads(p.read_text())
            if not rows or not any(x["detector"].startswith("NASA enhancement") for x in rows):
                rows.insert(0, {"detector": "NASA enhancement / uncertainty threshold", "setting": f"k={r['settings']['baseline_nasa_enh_over_unc']['k']}, min {r['settings']['baseline_nasa_enh_over_unc']['min_px']} px, chosen on Mumbai",
                                "delhi": r["delhi"]["baseline"], "nagpur": r["nagpur"]["baseline"]})
                rows.insert(1, {"detector": "Matched filter SNR (earlier SPECTRA study)", "setting": f"k={r['settings']['baseline_matched_filter_snr']['k']}, min {r['settings']['baseline_matched_filter_snr']['min_px']} px, chosen on Mumbai",
                                "delhi": r["delhi"]["matched_filter"], "nagpur": r["nagpur"]["matched_filter"]})
            rows.append({"detector": label, "setting": f"threshold {r['settings']['model']['threshold']}, min {r['settings']['model']['min_px']} px, chosen on Mumbai",
                         "delhi": r["delhi"]["model"], "nagpur": r["nagpur"]["model"], "train_chips": r["train_chips"], "gpu": r["gpu"],
                         "train_minutes": r["train_minutes"], "equal_plumes": r["delhi"]["equal_plumes_false_alarms"]})
    if rows:
        out["methane_detectors"] = {"test": "Delhi NCR (27 EMIT scenes, 9 NASA plumes) and Nagpur (4 scenes, no NASA plumes); no India scene used in training",
                                    "rows": rows}
    return out


@router.post("/run")
async def run():
    r = await run_in_threadpool(evaluation.run, str(RESULTS()))
    return jsonable(r)
