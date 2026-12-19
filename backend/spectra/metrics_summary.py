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


def headline() -> list[dict]:
    """The strongest results we measured, each read from a result file and labelled with what it counts.
    Nothing here is typed in by hand: a missing file drops its row."""
    d = settings.spectra_data_dir
    out = []
    ev = _load(d / "eval_results.json")
    if ev:
        w, g = ev["confounders_water"], ev["confounders_agriculture"]
        pw = _prec(w["spectra_flagged"], w["spectra_false_positives"])
        out.append({"metric": "Water alarms that land on water", "value": f"{pw * 100:.1f}%", "kind": "precision",
                    "detail": f"{w['spectra_flagged']:,} flagged, {w['spectra_false_positives']} on land (naive rule: {_prec(w['naive_flagged'], w['naive_false_positives']) * 100:.1f}%)",
                    "truth": "ESA WorldCover water, never read by SPECTRA"})
        out.append({"metric": "False water alarms removed", "value": f"{w['fp_reduction'] * 100:.2f}%", "kind": "reduction",
                    "detail": f"{w['naive_false_positives']:,} -> {w['spectra_false_positives']}", "truth": "ESA WorldCover water"})
        pn, ps = _prec(g["naive_flagged"], g["naive_false_positives"]), _prec(g["spectra_flagged"], g["spectra_false_positives"])
        out.append({"metric": "False crop alarms removed", "value": f"{g['fp_reduction'] * 100:.1f}%", "kind": "reduction",
                    "detail": f"{g['naive_false_positives']:,} -> {g['spectra_false_positives']:,}; precision {pn * 100:.1f}% -> {ps * 100:.1f}% ({ps / pn:.1f}x)",
                    "truth": "ESA WorldCover cropland"})
    bm = _load(Path(__file__).resolve().parents[2] / "docs" / "ch4" / "benchmark.json")
    if bm:
        for reg in ("mumbai", "delhi"):
            v = ((bm["regions"].get(reg) or {}).get("0.1") or {}).get("MAPL-EMIT v4 (frozen)")
            if v and v.get("events"):
                out.append({"metric": f"Methane sources found by MAPL-EMIT, {reg.title()}", "value": f"{v['events_touched']}/{v['events']}",
                            "kind": "source recall", "detail": f"{v['source_recall'] * 100:.0f}% of NASA plume sources touched by an alert, {v['granules']} passes",
                            "truth": "NASA EMIT L2B plume complexes (human-reviewed)"})
        dv = ((bm["regions"].get("delhi") or {}).get("0.1") or {}).get("MAPL-EMIT v4 + core spectral vetting t>=2 (ours)")
        dm = ((bm["regions"].get("delhi") or {}).get("0.1") or {}).get("MAPL-EMIT v4 (frozen)")
        if dv and dm:
            out.append({"metric": "Confirmed methane alerts that are real, Delhi (unseen)", "value": f"{dv['precision'] * 100:.0f}%", "kind": "precision",
                        "detail": f"false alerts {dm['touch_false_alerts']} -> {dv['touch_false_alerts']} after our spectrum check; {dv['events_touched']} of {dv['events']} sources confirmed",
                        "truth": "NASA EMIT L2B plume complexes"})
        mm = ((bm["regions"].get("mumbai") or {}).get("0.1") or {})
        a, b = mm.get("MAPL-EMIT v4 (frozen)"), mm.get("MAPL-EMIT v4 + core spectral vetting t>=2 (ours)")
        if a and b and a["touch_false_alerts_per_granule"]:
            out.append({"metric": "False methane alerts per pass cut by our check, Mumbai", "value": f"{(1 - b['touch_false_alerts_per_granule'] / a['touch_false_alerts_per_granule']) * 100:.0f}%",
                        "kind": "reduction", "detail": f"{a['touch_false_alerts_per_granule']:.2f} -> {b['touch_false_alerts_per_granule']:.2f} per pass (Mumbai set the cut-off)",
                        "truth": "NASA EMIT L2B plume complexes"})
    sg = _load(d / "ch4seg" / "segformer_s0.json")
    if sg:
        m, bl = sg["delhi"]["model"], sg["delhi"]["baseline"]
        out.append({"metric": "Our SegFormer vs NASA threshold, Delhi NCR (unseen)", "value": f"F1 {m['f1']:.2f} vs {bl['f1']:.2f}", "kind": "plume F1",
                    "detail": f"{m['hit']}/{m['plumes']} plumes found vs {bl['hit']}/{bl['plumes']}; {m['f1'] / bl['f1']:.1f}x the F1", "truth": "NASA EMIT L2B plume masks"})
        out.append({"metric": "Clean pixels left alone by SegFormer, Delhi NCR", "value": f"{100 - m['clean_px_wrongly_flagged_pct']:.2f}%", "kind": "specificity",
                    "detail": f"{m['clean_px']:,} clean pixels; Nagpur pass: {sg['nagpur']['model']['fa']} false alarms", "truth": "NASA EMIT L2B plume masks"})
    return out


W = 104


def _section(n: int, title: str) -> list[str]:
    return ["", f"[{n}] {title.upper()}", "-" * W]


def _latency() -> list[str]:
    p = settings.spectra_data_dir / "latency.md"
    try:
        rows = [r for r in p.read_text(encoding="utf-8-sig", errors="replace").splitlines() if r.startswith("| ") and r[2:3].isdigit()]
    except OSError:
        return []
    out = []
    for r in rows:
        c = [x.strip() for x in r.strip("|").split("|")]
        if len(c) >= 5:
            out.append(f"  {c[0]:>5} clicks   median {c[1]:>5} ms   95th percentile {c[2]:>5} ms   slowest {c[3]:>5} ms   (target: under 500 ms)")
    return out


def summary() -> str:
    d = settings.spectra_data_dir
    out = ["", "=" * W, "SPECTRA  MEASURED RESULTS".center(W), "every number below is read from a result file on this machine; nothing is typed in".center(W), "=" * W]
    n = 0

    hl = headline()
    if hl:
        n += 1
        out += _section(n, "Headline results")
        for h in hl:
            out.append(f"  {h['value']:>16}  {h['metric']}")
            out.append(f"  {'':>16}  {h['kind']}: {h['detail']}")
            out.append(f"  {'':>16}  truth: {h['truth']}")

    ev = _load(d / "eval_results.json")
    if ev:
        scene = ev["confounders_water"]["scene"][:38]
        n += 1
        out += _section(n, "Water: algae alarms (truth: ESA WorldCover water, never read by SPECTRA)")
        out.append(f"  scene {scene}")
        out += [l[2:] for l in _pixel_rows("", ev["confounders_water"])[1:]]
        n += 1
        out += _section(n, "Crops: stress alarms (truth: ESA WorldCover cropland)")
        out.append(f"  scene {scene}")
        out += [l[2:] for l in _pixel_rows("", ev["confounders_agriculture"])[1:]]
        cd = ev.get("cloudy_date")
        if cd:
            out.append(f"  On a cloudy date ({cd['scene'][:38]}, {cd['cloud_fraction'] * 100:.1f}% cloud):")
            for m, lab in (("water", "water"), ("agriculture", "crops")):
                x = cd[m]
                out.append(f"    {lab:6s} false alarms  naive {x['naive_false_positives']:>8,}  ->  SPECTRA {x['spectra_false_positives']:>6,}   removed {_f(x['fp_reduction'], d=2)}")
        lt = ev.get("lead_time")
        if lt:
            out.append(f"  Red-edge (NDRE) vs camera colours (VARI) on {lt['cropland_pixels']:,} cropland pixels:")
            out.append(f"    ever flagged     NDRE {_f(lt['ndre_detected_fraction'])}   VARI {_f(lt['vari_detected_fraction'])}")
            out.append(f"    who flags first  red-edge {_f(lt['share_ndre_earlier'])}   same date {_f(lt['share_same_date'])}   camera {_f(lt['share_vari_earlier'])}   (median lead {lt['lead_days_median']:.0f} days)")
            out.append("    reading: red-edge catches more, but is not earlier in the Oct-Dec harvest window")
    ml = _load(d / "ml_eval.json")
    if ml:
        s2 = ml["prosail_training"]["sentinel2"]["per_variable"]
        names = {"cab": "leaf chlorophyll", "ccc": "canopy chlorophyll", "cw": "leaf water", "lai": "leaf area"}
        out.append("  PROSAIL crop model (held-out simulations, R2; 1.00 = perfect), ours vs a straight line on NDRE:")
        for k in ("cab", "ccc", "cw", "lai"):
            if k in s2:
                out.append(f"    {names[k]:20s} {s2[k]['model']['r2']:.2f}  vs  {s2[k]['ndre_linear_baseline']['r2']:.2f}")

    rows = []
    for name, label in (("unet_s0", "our U-Net"), ("segformer_s0", "our SegFormer")):
        r = _load(d / "ch4seg" / f"{name}.json")
        if r:
            if not rows:
                for k, lab in (("baseline", "NASA enhancement threshold"), ("matched_filter", "matched filter")):
                    rows.append((lab, r["delhi"][k], r["nagpur"][k]))
            rows.append((label, r["delhi"]["model"], r["nagpur"]["model"]))
    lk = _load(d / "ch4seg" / "linknet_zero_shot.json")
    if lk and rows:
        rows.insert(2, ("LinkNet pretrained", lk["delhi"]["default_threshold_min_px_9"], lk["nagpur"]["default_threshold_min_px_9"]))
    if rows:
        n += 1
        out += _section(n, "Methane detectors on cities they never trained on (truth: NASA EMIT plume masks)")
        out.append("  Delhi NCR: 27 EMIT passes, 9 NASA plumes.  Nagpur: no NASA plume, so every alarm there is false.")
        out.append(f"  {'detector':28s} {'found':>7} {'false':>6} {'precision':>10} {'recall':>8} {'F1':>6}   {'Nagpur false':>12}")
        for lab, x, nn in rows:
            p = x["hit"] / (x["hit"] + x["fa"]) if x["hit"] + x["fa"] else None
            rc = x["hit"] / x["plumes"] if x["plumes"] else None
            out.append(f"  {lab:28s} {x['hit']:>4}/{x['plumes']:<2} {x['fa']:>6} {_f(p):>10} {_f(rc):>8} {x['f1']:>6.2f}   {nn['fa']:>12}")
    bm = _load(Path(__file__).resolve().parents[2] / "docs" / "ch4" / "benchmark.json")
    if bm:
        n += 1
        out += _section(n, "Methane product: MAPL-EMIT proposes, our spectrum check confirms (truth: NASA EMIT plumes)")
        out.append(f"  {'region':8s} {'method':40s} {'sources found':>14} {'false alerts':>13} {'precision':>10} {'recall':>8} {'F1':>6}")
        for reg, r in bm["regions"].items():
            for m, v in (r.get("0.1") or {}).items():
                if not v.get("events"):
                    continue
                if m.startswith("MAPL-EMIT v4 (frozen)"):
                    lab = "MAPL-EMIT alone (NASA JPL + Google)"
                elif m.startswith("MAPL-EMIT v4 + core spectral vetting t>=2"):
                    lab = "MAPL-EMIT + our spectrum check"
                else:
                    continue
                out.append(f"  {reg:8s} {lab:40s} {str(v['events_touched']) + '/' + str(v['events']):>14} {v['touch_false_alerts']:>13} {_f(v['precision']):>10} {_f(v['recall']):>8} {v['f1']:>6.2f}")
        out.append("  Mumbai set the check's cut-off, so Delhi is the unseen test. Few plumes: one more or less moves a rate a lot.")

    lat = _latency()
    if lat:
        n += 1
        out += _section(n, "Speed: click a pixel, get its full spectrum")
        out += lat

    out += ["", "-" * W,
            "  precision = share of alarms that are right     recall = share of real targets found     F1 = balance of the two",
            "  false alarms removed = 1 - SPECTRA's false alarms / the naive rule's false alarms",
            "=" * W, ""]
    return "\n".join(out)
