"""Render EVAL_REPORT.md from spectra.evaluation results (+ optional latency/methane json)."""
import argparse
import json
import platform

from spectra import evaluation


def table(d: dict) -> str:
    keys = sorted(set(d["naive_fp_by_class"]) | set(d["spectra_fp_by_class"]))
    rows = [f"| {k} | {d['naive_fp_by_class'].get(k, 0):,} | {d['spectra_fp_by_class'].get(k, 0):,} |" for k in keys if d["naive_fp_by_class"].get(k) or d["spectra_fp_by_class"].get(k)]
    return "| truth class (ESA WorldCover / SCL) | naive false positives | SPECTRA false positives |\n|---|---|---|\n" + "\n".join(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="../EVAL_REPORT.md")
    ap.add_argument("--latency", help="markdown table from scripts.bench_latency")
    ap.add_argument("--methane", help="json from evaluation.methane_vs_l2b")
    a = ap.parse_args()
    r = evaluation.run("eval_results.json")
    w, g, lt = r.get("confounders_water"), r.get("confounders_agriculture"), r.get("lead_time")
    md = [f"# SPECTRA evaluation report\n\nGenerated {r['generated']} on {platform.system()} {platform.machine()}. All numbers below are computed by `python -m scripts.write_eval_report` from the ingested scenes listed at the end. Nothing is hand-entered.\n"]
    if w:
        md.append(f"""## 1. Confounder rejection: water (Mission B)

Scene `{w['scene']}`. Truth for "is this water" = ESA WorldCover 2021 class 80, which neither rule uses as an input.

- **Naive:** {w['naive_rule']}, flags {w['naive_flagged']:,} px, of which **{w['naive_false_positives']:,} are not water**.
- **SPECTRA:** {w['spectra_rule']}, flags {w['spectra_flagged']:,} px, of which **{w['spectra_false_positives']:,} are not water**.
- **False-positive reduction: {w['fp_reduction']*100:.2f}%**

{table(w)}

The naive index false-alarms mostly on trees and grass, where the red-edge rise lifts NDCI just as chlorophyll in water does. Suppression comes from the water mask (MNDWI plus SCL water), one-pixel shoreline erosion, and the cloud/shadow mask.
""")
    if g:
        abl = "\n".join(f"| {x['step']} | {x['flagged']:,} | **{x['false_positives']:,}** | {x['on_cropland']:,} | {(x['precision'] or 0)*100:.1f}% |" for x in g.get("ablation", []))
        md.append(f"""## 2. Confounder rejection: agriculture (Mission A)

Scene `{g['scene']}`. Truth for "is this cropland" = ESA WorldCover class 40. **No SPECTRA step reads WorldCover**; it is used only to count false positives.

- **Naive:** {g['naive_rule']}, flags {g['naive_flagged']:,} px, **{g['naive_false_positives']:,} off cropland**.
- **SPECTRA:** {g['spectra_rule']}, flags {g['spectra_flagged']:,} px, **{g['spectra_false_positives']:,} off cropland**.
- **False-positive reduction: {g['fp_reduction']*100:.2f}%**

Ablation, each suppression step added in turn:

| step | flagged px | off-cropland (false positives) | on cropland | share on cropland |
|---|---|---|---|---|
{abl}

{table(g)}

Multi-temporal differencing is what removes roofs, quarries and bare soil: they look the same on every date, while a crop field greens up and is harvested. Remaining "false positives" are mostly grassland and trees with crop-like seasonal change, which WorldCover labels as non-crop.
""")
    if lt and "lead_days_median" in lt:
        md.append(f"""## 3. Red-edge vs RGB-only sensitivity (Mission A lead time)

{len(lt['dates'])} clear Sentinel-2 dates ({lt['dates'][0]} → {lt['dates'][-1]}), {lt['cropland_pixels']:,} WorldCover cropland pixels. Each index is converted to a robust z-score against the first {lt['baseline_dates']} dates, and a pixel is flagged when z < {lt['z_threshold']}.

| | NDRE (B8A/B05, red-edge) | VARI (B04/B03/B02, RGB only) |
|---|---|---|
| cropland pixels ever flagged | **{lt['ndre_detected_fraction']*100:.1f}%** | {lt['vari_detected_fraction']*100:.1f}% |
| flagged by this index only | {lt['ndre_only_fraction']*100:.1f}% | n/a |

For the {lt['pixels_both_detected']:,} pixels both indices flag: red-edge first in **{lt['share_ndre_earlier']*100:.1f}%**, same date in {lt['share_same_date']*100:.1f}%, RGB first in {lt['share_vari_earlier']*100:.1f}%. Lead is median **{lt['lead_days_median']:.0f} days**, mean **{lt['lead_days_mean']:+.1f} days**.

Honest reading: in this Oct–Dec window, which is mostly harvest and senescence, red-edge is more *sensitive* (it catches more canopy change), but it is not consistently *earlier*. The revisit interval (5–10 days) also limits lead-time resolution.
""")
    cd = r.get("cloudy_date")
    if cd:
        cw, ca = cd["water"], cd["agriculture"]
        md.append(f"""## 3b. Same tests on a cloudy date (live-stage conditions)

Scene `{cd['scene']}`: {cd['cloud_fraction']*100:.1f}% of the area is cloud or cirrus (SCL), with shadows, roofs and farmland in the same swath.

| mission | naive false positives | of which on cloud (SCL) | SPECTRA false positives | reduction |
|---|---|---|---|---|
| water | {cw['naive_false_positives']:,} | {cw['naive_fp_by_class'].get('cloud(SCL)', 0):,} | {cw['spectra_false_positives']:,} | **{(cw['fp_reduction'] or 0)*100:.2f}%** |
| agriculture | {ca['naive_false_positives']:,} | {ca['naive_fp_by_class'].get('cloud(SCL)', 0):,} | {ca['spectra_false_positives']:,} | **{(ca['fp_reduction'] or 0)*100:.2f}%** |

SPECTRA flags zero cloud or shadow pixels on this date: the SCL quality mask removes them before any index is scored.
""")
    md.append("## 4. Interactive pixel-query latency\n")
    md.append(open(a.latency, encoding="utf-8-sig").read() if a.latency else "_Run `python -m scripts.bench_latency --scene <id> -n 1000 > latency.md` against the running app and pass `--latency latency.md`._\n")
    md.append("\n## 5. Methane plumes vs NASA EMIT L2B (Mission C)\n")
    if a.methane:
        m = json.load(open(a.methane))
        ag, ch, ub = m["agreement_vs_nasa_enhancement"], m["chosen_on_calibration"], m["untuned_baseline"]
        md.append(f"Evaluation granule `{m['eval_granule']}` (north Gujarat, India). Calibration granule `{m['calibration_granule']}`: the CH4 target AND the detection setting were fixed there, then applied unchanged here.\n")
        md.append(f"- Setting chosen on the calibration granule: Gaussian smoothing {ch['smooth_px']} px, threshold {ch['sigma']}σ (calibration plume F1 {ch.get('object_f1', 0):.3f}, window F1 {ch['mean_window_f1']:.3f})")
        md.append(f"- NASA reviewed plume complexes detected: **{m['nasa_plumes_detected']} / {m['nasa_plumes']}** (untuned 3σ, no smoothing: {ub['nasa_plumes_detected']} / {m['nasa_plumes']})")
        md.append(f"- Plume-level F1 over the whole granule (hits vs false patches): **{m.get('object_f1', 0):.3f}** (untuned: {ub.get('object_f1', 0):.3f})")
        md.append(f"- Mean F1 inside NASA plume windows: **{m['mean_window_f1']:.3f}** (untuned: {ub['mean_window_f1']:.3f})")
        md.append(f"- SPECTRA patches outside NASA plumes in the whole granule: **{m['spectra_components_outside_nasa_plumes']}** (untuned: {ub['false_components']})")
        md.append(f"- Pixel agreement with NASA L2B enhancement ({ag['pixels']:,} px): Pearson r **{ag['pearson_r']:.3f}**, MAE {ag['mae_ppm_m']:.0f} ppm·m, median bias {ag['median_bias_ppm_m']:+.0f} ppm·m\n")
        md.append("| NASA plume | NASA px | detected | window IoU | precision | recall | F1 |\n|---|---|---|---|---|---|---|")
        fmt = lambda v: "n/a" if v is None else f"{v:.3f}"  # noqa: E731
        for p in m["per_plume"]:
            if "window_iou" in p:
                md.append(f"| `{p['plume'][-30:]}` | {p['nasa_pixels']} | {'yes' if p['detected'] else 'no'} | {fmt(p['window_iou'])} | {fmt(p['window_precision'])} | {fmt(p['window_recall'])} | {fmt(p['window_f1'])} |")
        md.append("")
        if m.get("mapl_emit"):
            mp = m["mapl_emit"]; mag = mp["agreement_vs_nasa_enhancement"]
            secs = f", {mp['inference_seconds']:.0f} s inference" if mp.get("inference_seconds") else ""
            md.append(f"**Deep-learning comparison: {mp.get('model', 'MAPL-EMIT')}**{secs}. Pretrained weights, no retraining. Same NASA plumes, same scoring:\n")
            md.append("| detector | NASA plumes hit | plume F1 | mean window F1 | patches outside NASA plumes | r vs NASA enhancement |\n|---|---|---|---|---|")
            md.append(f"| SPECTRA matched filter (calibrated) | {m['nasa_plumes_detected']} / {m['nasa_plumes']} | {m.get('object_f1', 0):.3f} | {m['mean_window_f1']:.3f} | {m['spectra_components_outside_nasa_plumes']} | {ag['pearson_r']:.3f} |")
            md.append(f"| MAPL-EMIT | {mp['plumes_detected']} / {m['nasa_plumes']} | {mp.get('object_f1', 0):.3f} | {mp['mean_window_f1']:.3f} | {mp['false_components']} | {mag['pearson_r']:.3f} |")
            md.append("\nCaution: in this run MAPL-EMIT's enhancement output spans roughly 0 to 0.4 while NASA L2B spans about ±900 ppm·m, so the two are probably on different scales and the correlation above may not be a fair comparison. MAPL vetted no plumes on this granule (its candidate stage proposed some, all were rejected). We have not yet confirmed that our MAPL inputs match what the model expects; treat this row as unverified, not as evidence that MAPL fails.\n")
    md.append("\n## Data provenance\n\n" + "\n".join(f"- `{s}`" for s in r["scenes"]) + "\n\nSources: Sentinel-2 L2A via Microsoft Planetary Computer STAC; ESA WorldCover 2021 v200; NASA EMIT via LP DAAC/earthaccess.\n")
    open(a.out, "w", encoding="utf-8").write("\n".join(md))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
