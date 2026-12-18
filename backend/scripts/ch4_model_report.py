"""Write the methane-model section of the evaluation report from a cross-validation result.

    python -m scripts.ch4_model_report data/ch4/cv_s0_steps1500_india.json [more cv json ...]

Every number comes from the JSON written by `modal run services/ch4/modal_app.py::cv`; nothing is
hand-entered. Output: data/ch4/MODEL_REPORT.md
"""
import json
import sys
from pathlib import Path


def pct(v):
    return f"{100 * v:.1f}%"


def row(name, m):
    return (f"| {name} | {m['plumes_hit']} / {m['nasa_plumes']} ({pct(m['plume_recall'])}) | {m['false_patches']} | "
            f"{m['false_patches_in_no_plume_scenes']} | {pct(m['plume_precision'])} | {m['plume_f1']:.3f} | "
            f"{m['pixel_iou']:.3f} | {m['pixel_f1']:.3f} |")


def section(path: Path) -> str:
    r = json.loads(path.read_text())
    m, b = r["overall_model"], r["overall_mf_baseline"]
    out = [f"### Run `{path.stem}`", "",
           f"Features ({r['feature_version']}): {', '.join(r['features'])}. Training steps {r['steps']}, seed {r['seed']}. "
           f"India scenes added to training: {'yes' if r.get('extra_india') else 'no'}. Wall time {r['wall_seconds']} s on Modal.",
           "",
           f"Test protocol: leave one Mumbai plume date out ({len(r['folds'])} folds). Each fold's test set is that date's scenes "
           f"plus a share of the Mumbai scenes with no NASA plume. The model threshold and the baseline sigma are chosen on scenes "
           f"outside the test fold, never on it. {m['scenes']} test scenes in total.",
           "",
           "| detector | NASA plumes hit | false patches | of which in no-plume scenes | patch precision | plume F1 | pixel IoU | pixel F1 |",
           "|---|---|---|---|---|---|---|---|",
           row("matched filter + robust threshold (baseline)", b),
           row("matched filter + SPECTRA U-Net", m),
           "", "| test date | model threshold | baseline sigma | model hits / plumes | model false patches | baseline hits / plumes | baseline false patches |",
           "|---|---|---|---|---|---|---|"]
    for f in r["folds"]:
        fm, fb = f["model"], f["mf_baseline"]
        out.append(f"| {f['test_day']} | {f['model_threshold']} | {f['mf_sigma']} | {fm['plumes_hit']} / {fm['nasa_plumes']} | "
                   f"{fm['false_patches']} | {fb['plumes_hit']} / {fb['nasa_plumes']} | {fb['false_patches']} |")
    return "\n".join(out) + "\n"


def main():
    paths = [Path(p) for p in sys.argv[1:]]
    text = ["# Methane plume model: Mumbai evaluation", "",
            "Truth = NASA EMIT L2B CH4PLM v002 plume complexes (every pixel inside NASA's outline). A NASA plume counts as hit "
            "when any detected patch (>= 6 connected pixels at 60 m) overlaps it. A false patch is a detected patch that touches "
            "no NASA plume. NASA's own enhancement is never a model input.", ""]
    text += [section(p) for p in paths]
    out = Path("data/ch4/MODEL_REPORT.md")
    out.write_text("\n".join(text), encoding="utf-8")
    print(out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
