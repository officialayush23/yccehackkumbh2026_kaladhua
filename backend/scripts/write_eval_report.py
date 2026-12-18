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
        md.append(f"""## 2. Confounder rejection: agriculture (Mission A)

Scene `{g['scene']}`. Truth for "is this cropland" = ESA WorldCover class 40.

- **Naive:** {g['naive_rule']}, flags {g['naive_flagged']:,} px, **{g['naive_false_positives']:,} off cropland**.
- **SPECTRA:** {g['spectra_rule']}, flags {g['spectra_flagged']:,} px, **{g['spectra_false_positives']:,} off cropland**.
- **False-positive reduction: {g['fp_reduction']*100:.2f}%**

{table(g)}

Disclosure: SPECTRA gates on WorldCover cropland, so its off-cropland count is zero by construction. The table shows what an ungated index gets wrong: built-up roofs and water have low NDRE too.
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
    md.append("## 4. Interactive pixel-query latency\n")
    md.append(open(a.latency).read() if a.latency else "_Run `python -m scripts.bench_latency --scene <id> -n 1000 > latency.md` against the running app and pass `--latency latency.md`._\n")
    md.append("\n## 5. Methane plumes vs NASA EMIT L2B (Mission C)\n")
    if a.methane:
        m = json.load(open(a.methane))
        ag = m["agreement_vs_nasa_enhancement"]
        md.append(f"Evaluation granule `{m['eval_granule']}` (north Gujarat). The CH4 target was calibrated on a different granule. Matched filter ran in {m['matched_filter_seconds']} s on this laptop.\n")
        md.append(f"- NASA reviewed plume complexes detected: **{m['nasa_plumes_detected']} / {m['nasa_plumes']}**")
        md.append(f"- SPECTRA plume components outside NASA plumes (false alarms in the granule): **{m['spectra_components_outside_nasa_plumes']}** of {m['spectra_plume_components']}")
        md.append(f"- Agreement with NASA L2B enhancement over {ag['pixels']:,} px: Pearson r **{ag['pearson_r']:.3f}**, MAE {ag['mae_ppm_m']:.0f} ppm·m, median bias {ag['median_bias_ppm_m']:+.0f} ppm·m\n")
        md.append("| NASA plume | NASA px | detected | window IoU | precision | recall | F1 |\n|---|---|---|---|---|---|---|")
        for p in m["per_plume"]:
            if "window_iou" in p:
                md.append(f"| `{p['plume'][-30:]}` | {p['nasa_pixels']} | {'yes' if p['detected'] else 'no'} | {p['window_iou']:.3f} | {p['window_precision']:.3f} | {p['window_recall']:.3f} | {p['window_f1']:.3f} |")
        md.append("")
    else:
        md.append("_Pending: needs an EMIT L1B granule with an L2B plume complex, plus a separate calibration granule for the CH4 target (see `scripts/make_ch4_target.py`)._\n")
    md.append("\n## Data provenance\n\n" + "\n".join(f"- `{s}`" for s in r["scenes"]) + "\n\nSources: Sentinel-2 L2A via Microsoft Planetary Computer STAC; ESA WorldCover 2021 v200; NASA EMIT via LP DAAC/earthaccess.\n")
    open(a.out, "w").write("\n".join(md))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
