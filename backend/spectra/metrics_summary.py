"""Every measured accuracy number in one plain-text table, for the engine terminal and `python -m scripts.show_metrics`.

Read from the result files (eval_results.json, ch4seg/*.json, ml_eval.json, docs/ch4/benchmark.json); nothing is
recomputed or typed in. Terms:
  flagged         pixels (or plumes) a method marks
  false positive  flagged, but the independent truth says it is not the target
  precision       share of flagged that is right = (flagged - false positives) / flagged
  recall          share of true targets that were flagged (only where a full truth list exists: NASA plumes)
  F1              2 * precision * recall / (precision + recall)
  FP reduction    1 - SPECTRA false positives / naive false positives
"""
from __future__ import annotations

import json
from pathlib import Path

from .config import settings


def _load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _prec(flagged: int, fp: int) -> float | None:
    return (flagged - fp) / flagged if flagged else None


def _f(x, pct=True, d=1):
    if x is None:
        return "-"
    return f"{x * 100:.{d}f}%" if pct else f"{x:.{d}f}"


def _ascii(s: str) -> str:
    """Windows consoles mangle logic symbols: write the rules in words."""
    return s.replace(" \u2227 ", " and ").replace("\u2227", " and ").replace("\u2212", "-").replace("\u2265", ">=").replace("\u2264", "<=")


def _pixel_rows(name: str, x: dict) -> list[str]:
    pn, ps = _prec(x["naive_flagged"], x["naive_false_positives"]), _prec(x["spectra_flagged"], x["spectra_false_positives"])
    nr, sr = _ascii(x["naive_rule"]), _ascii(x["spectra_rule"])
    return [f"  {name}",
            f"    naive   rule: {nr}",
            f"            flagged {x['naive_flagged']:>7,}   false positives {x['naive_false_positives']:>7,}   precision {_f(pn):>6}",
            f"    SPECTRA rule: {sr}",
            f"            flagged {x['spectra_flagged']:>7,}   false positives {x['spectra_false_positives']:>7,}   precision {_f(ps):>6}",
            f"    false positives removed: {_f(x['fp_reduction'], d=2)}"]


def summary() -> str:
    d = settings.spectra_data_dir
    out = ["", "=" * 100, "SPECTRA measured accuracy (from the result files on this machine)", "=" * 100]
    ev = _load(d / "eval_results.json")
    if ev:
        out.append(f"Confounder rejection, graded against ESA WorldCover (no SPECTRA rule reads it). Scene {ev['confounders_water']['scene'][:38]}")
        out += _pixel_rows("Water (truth: WorldCover water)", ev["confounders_water"])
        out += _pixel_rows("Crops (truth: WorldCover cropland)", ev["confounders_agriculture"])
        cd = ev.get("cloudy_date")
        if cd:
            out.append(f"  Cloudy date {cd['scene'][:38]} ({cd['cloud_fraction'] * 100:.1f}% cloud):")
            for m in ("water", "agriculture"):
                x = cd[m]
                out.append(f"    {m:12s} naive false pos {x['naive_false_positives']:>8,}  SPECTRA false pos {x['spectra_false_positives']:>6,}  removed {_f(x['fp_reduction'], d=2)}")
        lt = ev.get("lead_time")
        if lt:
            out.append(f"  Red-edge vs RGB on {lt['cropland_pixels']:,} cropland pixels: ever flagged NDRE {_f(lt['ndre_detected_fraction'])} vs VARI {_f(lt['vari_detected_fraction'])}; "
                       f"red-edge first {_f(lt['share_ndre_earlier'])}, same date {_f(lt['share_same_date'])}, RGB first {_f(lt['share_vari_earlier'])}; median lead {lt['lead_days_median']:.0f} days")
    rows = []
    for name, label in (("unet_s0", "our U-Net"), ("segformer_s0", "our SegFormer")):
        r = _load(d / "ch4seg" / f"{name}.json")
        if r:
            if not rows:
                for k, lab in (("baseline", "NASA enh/unc threshold"), ("matched_filter", "matched filter SNR")):
                    rows.append((lab, r["delhi"][k], r["nagpur"][k]))
            rows.append((label, r["delhi"]["model"], r["nagpur"]["model"]))
    lk = _load(d / "ch4seg" / "linknet_zero_shot.json")
    if lk:
        rows.insert(2, ("LinkNet pretrained", lk["delhi"]["default_threshold_min_px_9"], lk["nagpur"]["default_threshold_min_px_9"]))
    if rows:
        out.append("Methane plume detectors, Delhi NCR (27 EMIT scenes, 9 NASA plumes, never trained on) and Nagpur (no NASA plume)")
        out.append(f"    {'detector':24s} {'found':>6} {'false':>6} {'precision':>10} {'recall':>8} {'F1':>6}   Nagpur false")
        for lab, x, n in rows:
            p = x["hit"] / (x["hit"] + x["fa"]) if x["hit"] + x["fa"] else None
            rc = x["hit"] / x["plumes"] if x["plumes"] else None
            out.append(f"    {lab:24s} {x['hit']:>3}/{x['plumes']:<2} {x['fa']:>6} {_f(p):>10} {_f(rc):>8} {x['f1']:>6.3f}   {n['fa']:>5}")
    bm = _load(Path(__file__).resolve().parents[2] / "docs" / "ch4" / "benchmark.json")
    if bm:
        out.append("Methane product path (MAPL-EMIT proposes, our spectrum check confirms), one-to-one IoU >= 0.1 vs NASA plumes")
        out.append(f"    {'region / method':62s} {'precision':>10} {'recall':>8} {'F1':>6}  {'sources touched':>16}  false alerts")
        for reg, r in bm["regions"].items():
            for m, v in (r.get("0.1") or {}).items():
                if m.startswith(("MAPL-EMIT v4 (frozen)", "MAPL-EMIT v4 + core spectral vetting t>=2")) and v.get("events"):
                    out.append(f"    {reg + ': ' + m:62s} {_f(v['precision']):>10} {_f(v['recall']):>8} {v['f1']:>6.3f}  {v['events_touched']:>7}/{v['events']:<8}  {v['touch_false_alerts']}")
    ml = _load(d / "ml_eval.json")
    if ml:
        s2 = ml["prosail_training"]["sentinel2"]["per_variable"]
        out.append("PROSAIL crop retrieval, held-out simulations, R2 (our model vs NDRE straight-line baseline): " +
                   ", ".join(f"{k} {s2[k]['model']['r2']:.2f} vs {s2[k]['ndre_linear_baseline']['r2']:.2f}" for k in ("cab", "ccc", "cw") if k in s2))
    out.append("Precision = share of flagged that is right. Recall needs a complete truth list, so it is given only for NASA plumes.")
    out.append("=" * 100)
    return "\n".join(out)
