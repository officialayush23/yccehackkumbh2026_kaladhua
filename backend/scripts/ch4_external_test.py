"""Final methane model: fix the operating point on Mumbai, then test once on regions never used for training.

1. Read data/ch4/cv_ens.json (Mumbai leave-one-date-out, 3-seed ensemble) and pick the operating point with the best
   plume-level F1 for the model and for the matched-filter baseline. Mumbai is the development region.
2. Write that operating point into data/ch4/final/model.json.
3. Score the final ensemble and the baseline on Delhi NCR and Nagpur feature files. No scene from these regions was
   used for training, validation or the operating point. Writes data/ch4/external_test.json.

    python -m scripts.ch4_external_test
"""
import json
from pathlib import Path

import numpy as np

from spectra.science import ch4_model

CH4 = Path("data/ch4")
REGIONS = {"delhi": CH4 / "feat_delhi", "nagpur": CH4 / "feat_nagpur"}
GRID_T = (0.3, 0.5, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99)
GRID_K = (3, 4, 5, 6, 8, 10, 12, 15)
GRID_MP = (6, 12, 20, 40)


def best(curve, knob):
    c = max(curve, key=lambda p: (p["plume_f1"], -p["false_patches"]))
    return c[knob], c["min_px"], c


def main():
    cv = json.loads((CH4 / "cv_ens.json").read_text())
    t, mp, cm = best(cv["curve_model"], "threshold")
    k, kmp, cb = best(cv["curve_mf"], "sigma")
    cfg_p = CH4 / "final" / "model.json"
    cfg = json.loads(cfg_p.read_text())
    cfg.update({"threshold": t, "min_px": mp, "baseline_sigma": k, "baseline_min_px": kmp,
                "operating_point_source": "best plume F1 on the Mumbai leave-one-date-out curve (cv_ens.json)"})
    cfg_p.write_text(json.dumps(cfg, indent=1))
    print(f"operating point: model p>{t}, >= {mp} px (Mumbai CV: {cm['plumes_hit']}/{cm['nasa_plumes']} hit, "
          f"{cm['false_patches']} false); baseline {k} sigma, >= {kmp} px ({cb['plumes_hit']}/{cb['nasa_plumes']}, {cb['false_patches']})")

    weights = [CH4 / "final" / w for w in cfg["weights"]]
    core = ch4_model.load(str(weights[0]))[1]
    out = {"operating_point": {"model": {"threshold": t, "min_px": mp}, "baseline": {"sigma": k, "min_px": kmp}},
           "mumbai_cv_at_operating_point": {"model": cm, "baseline": cb}, "regions": {}}
    for region, fd in REGIONS.items():
        rows_m, rows_b, curve_m, curve_b, n_valid, scenes = [], [], {}, {}, 0, []
        for npz in sorted(fd.glob("*.npz")):
            z = np.load(npz)
            s = core.scene(npz.stem, z)
            prob = np.mean([core.predict(ch4_model.load(str(w))[0], s["x"]) for w in weights], axis=0)
            rows_m.append(core.score((prob > t) & ~s["cloud"], s, mp) | {"g": npz.stem})
            rows_b.append(core.score(core.mf_mask(s, k), s, kmp) | {"g": npz.stem})
            n_valid += int(s["valid"].sum())
            for tt in GRID_T:
                for m_ in GRID_MP:
                    curve_m.setdefault((tt, m_), []).append(core.score((prob > tt) & ~s["cloud"], s, m_))
            for kk in GRID_K:
                for m_ in GRID_MP:
                    curve_b.setdefault((kk, m_), []).append(core.score(core.mf_mask(s, kk), s, m_))
            scenes.append(npz.stem)
        if not scenes:
            continue
        sm, sb = core.summarise(rows_m), core.summarise(rows_b)
        for summ, rows in ((sm, rows_m), (sb, rows_b)):
            fp = sum(r["fp"] for r in rows); plume = sum(r["tp"] + r["fn"] for r in rows)
            summ["clean_pixels"] = n_valid - plume
            summ["clean_pixels_correct_pct"] = round(100 * (1 - fp / max(1, n_valid - plume)), 4)
        out["regions"][region] = {
            "scenes": len(scenes), "valid_pixels": n_valid, "model": sm, "baseline": sb,
            "false_patch_reduction_pct": round(100 * (1 - sm["false_patches"] / sb["false_patches"]), 1) if sb["false_patches"] else None,
            "per_scene_model": rows_m, "per_scene_baseline": rows_b,
            "curve_model": [{"threshold": a, "min_px": b} | core.summarise(v) for (a, b), v in curve_m.items()],
            "curve_baseline": [{"sigma": a, "min_px": b} | core.summarise(v) for (a, b), v in curve_b.items()]}
        print(f"{region}: {len(scenes)} scenes | model {sm['plumes_hit']}/{sm['nasa_plumes']} hit, {sm['false_patches']} false, "
              f"clean px correct {sm['clean_pixels_correct_pct']}% | baseline {sb['plumes_hit']}/{sb['nasa_plumes']} hit, "
              f"{sb['false_patches']} false, clean px correct {sb['clean_pixels_correct_pct']}% | "
              f"false-alarm reduction {out['regions'][region]['false_patch_reduction_pct']}%")
    (CH4 / "external_test.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
