"""Fair methane benchmark on one grid: every method, same scenes, same valid footprint, same matching rule.

Reference events: NASA EMIT L2B CH4PLM v002 complexes, one event per connected outline per granule.
Matching: one-to-one, greedy by IoU, a detection matches an event when IoU >= 0.10 (0.25 reported as a
sensitivity check). Unmatched detections are "unmatched alerts" (not necessarily false: NASA's catalogue
is incomplete). Rules were fixed before looking at Delhi NCR or Nagpur results for these methods.

    python -m scripts.ch4_benchmark            # writes data/ch4/benchmark.json and prints the tables
"""
import json
from pathlib import Path

import numpy as np
from scipy import ndimage

from spectra.science import ch4_model

CH4 = Path("data/ch4")
REGIONS = {"mumbai": "feat", "delhi": "feat_delhi", "nagpur": "feat_nagpur"}
VET_T = 3.0          # spectral vetting: CH4 fit t-value >= 3 and fitted enhancement > 0 (fixed a priori)
MIN_PX = 6
S8 = np.ones((3, 3))


def comps(mask, min_px=MIN_PX):
    lab, n = ndimage.label(mask, structure=S8)
    if not n:
        return lab, []
    sizes = ndimage.sum(np.ones_like(lab), lab, np.arange(1, n + 1))
    ids = [i + 1 for i, s in enumerate(sizes) if s >= min_px]
    return lab, ids


def match(det_lab, det_ids, ref_lab, ref_ids, iou_min):
    pairs = []
    for d in det_ids:
        dm = det_lab == d
        for r in np.unique(ref_lab[dm]):
            if r == 0 or r not in ref_ids:
                continue
            rm = ref_lab == r
            inter = int((dm & rm).sum()); union = int((dm | rm).sum())
            pairs.append((inter / union, d, r))
    pairs.sort(reverse=True)
    used_d, used_r, tp = set(), set(), 0
    for iou, d, r in pairs:
        if iou < iou_min or d in used_d or r in used_r:
            continue
        used_d.add(d); used_r.add(r); tp += 1
    any_hit = len({r for _, _, r in pairs})
    touching = {d for _, d, _ in pairs}
    return {"touch_false_alerts": len([d for d in det_ids if d not in touching]), "tp": tp, "fp": len(det_ids) - tp, "fn": len(ref_ids) - tp, "events": len(ref_ids),
            "detections": len(det_ids), "events_touched": any_hit}


def summarise(rows):
    tp = sum(r["tp"] for r in rows); fp = sum(r["fp"] for r in rows); fn = sum(r["fn"] for r in rows)
    p = tp / (tp + fp) if tp + fp else 0.0
    rc = tp / (tp + fn) if tp + fn else 0.0
    return {"granules": len(rows), "events": sum(r["events"] for r in rows), "tp": tp, "unmatched_alerts": fp, "fn": fn,
            "precision": round(p, 4), "recall": round(rc, 4), "f1": round(2 * p * rc / (p + rc), 4) if p + rc else 0.0,
            "events_touched": sum(r["events_touched"] for r in rows),
            "source_recall": round(sum(r["events_touched"] for r in rows) / max(1, sum(r["events"] for r in rows)), 4),
            "touch_false_alerts": sum(r["touch_false_alerts"] for r in rows),
            "touch_false_alerts_per_granule": round(sum(r["touch_false_alerts"] for r in rows) / max(1, len(rows)), 2),
            "alerts_per_granule": round(fp / max(1, len(rows)), 2)}


def keep_ids(lab, ids, ok):
    out = np.where(np.isin(lab, [i for i in ids if ok(i)]), lab, 0)
    return out, [i for i in ids if ok(i)]


def vet_ok(v):
    return v is not None and v.get("t") is not None and v["t"] >= VET_T and v["fit_ppm_m"] > 0


def main():
    cfg = json.loads((CH4 / "final" / "model.json").read_text())
    weights = [CH4 / "final" / w for w in cfg["weights"]]
    core = ch4_model.load(str(weights[0]))[1]
    out = {"matching": "one-to-one greedy IoU", "iou": [0.10, 0.25], "vetting_rule": f"t >= {VET_T} and fit > 0",
           "regions": {}}
    for region, sub in REGIONS.items():
        pre = CH4 / "pre" / sub
        grans = sorted(p.stem for p in pre.glob("*.npz"))
        if not grans:
            continue
        res = {}
        for iou in (0.10, 0.25):
            rows = {}
            for g in grans:
                f = np.load(CH4 / sub / f"{g}.npz")
                s = core.scene(g, f)
                valid, cloud = s["valid"], s["cloud"]
                ref_lab, ref_ids = comps(s["y"] > 0, 1)
                pz = np.load(pre / f"{g}.npz")
                info = json.loads((pre / f"{g}.json").read_text())
                foot = valid & ~cloud
                methods = {}
                # frozen MAPL, as released (its own clustering and plume masks)
                ml = np.where(foot, pz["mapl_labels"], 0)
                mids = [int(i) for i in np.unique(ml[ml > 0]) if (ml == i).sum() >= 1]
                methods["MAPL-EMIT v4 (frozen)"] = (ml, mids)
                vm = info["vet"]["mapl"]
                methods["MAPL-EMIT v4 + spectral vetting (ours)"] = keep_ids(ml, mids, lambda i: vet_ok(vm.get(str(i))))
                if "mapl_core" in info["vet"] or not mids:   # no MAPL plumes -> nothing to vet
                    vc = info["vet"].get("mapl_core", {})
                    for tv in (2.0, 3.0):
                        ok_ = lambda i, tv=tv: (v := vc.get(str(i))) is not None and v["t"] >= tv and v["fit_ppm_m"] > 0
                        methods[f"MAPL-EMIT v4 + core spectral vetting t>={tv:g} (ours)"] = keep_ids(ml, mids, ok_)
                for th in ("0.16", "0.3", "0.5"):
                    ll = np.where(foot, pz[f"linknet_labels_{th}"], 0)
                    lids = [int(i) for i in np.unique(ll[ll > 0])]
                    methods[f"Mag1c-SAS + LinkNet p>{th} (frozen)"] = (ll, lids)
                    vl = info["vet"]["linknet"][th]
                    methods[f"Mag1c-SAS + LinkNet p>{th} + spectral vetting (ours)"] = keep_ids(ll, lids, lambda i: vet_ok(vl.get(str(i))))
                bl, bids = comps(core.mf_mask(s, cfg["baseline_sigma"]) & foot, cfg["baseline_min_px"])
                methods[f"our matched filter {cfg['baseline_sigma']} sigma (baseline)"] = (bl, bids)
                prob = np.mean([core.predict(ch4_model.load(str(w))[0], s["x"]) for w in weights], axis=0)
                ul, uids = comps((prob > cfg["threshold"]) & foot, cfg["min_px"])
                methods["our U-Net from scratch (3 seeds)"] = (ul, uids)
                for name, (lab, ids) in methods.items():
                    rows.setdefault(name, []).append(match(lab, ids, ref_lab, ref_ids, iou) | {"g": g})
            res[str(iou)] = {name: summarise(r) for name, r in rows.items()}
            res[str(iou) + "_per_granule"] = rows
        out["regions"][region] = res
        print(f"\n== {region}: {len(grans)} granules, IoU >= 0.10 (0.25 in brackets) ==")
        print(f"{'method':62s} {'TP':>4s} {'alerts':>7s} {'FN':>4s} {'prec':>6s} {'rec':>6s} {'F1':>6s}  F1@0.25  touched  src_recall  false/granule")
        for name, m in res["0.1"].items():
            m25 = res["0.25"][name]
            print(f"{name:62s} {m['tp']:4d} {m['unmatched_alerts']:7d} {m['fn']:4d} {m['precision']:6.3f} {m['recall']:6.3f} "
                  f"{m['f1']:6.3f}  {m25['f1']:6.3f}   {m['events_touched']}/{m['events']}     {m['source_recall']:.2f}       {m['touch_false_alerts_per_granule']}")
    (CH4 / "benchmark.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
