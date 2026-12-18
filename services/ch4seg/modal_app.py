"""Methane plume segmentation trained on NASA's human-reviewed EMIT plume complexes, on Modal.

What it learns: NASA publishes a matched-filter methane enhancement (L2B CH4ENH, with uncertainty and
sensitivity) for every EMIT scene, and its scientists then review the scenes by hand and outline the
real plumes (L2B CH4PLM). This model learns that review step: given the enhancement fields, which
patches are plumes and which are false enhancement from bright or dark surfaces.

Data: every plume complex in CMR (EMITL2BCH4PLM v002) maps to its source enhancement scene through
the SOURCE_SCENES attribute; plume-free scenes sampled from EMITL2BCH4ENH are added as negatives.
Everything inside the India box (68-98 E, 6-37 N) is excluded from training and validation, so the
Mumbai, Delhi NCR and Nagpur scenes in the spectra-ch4 volume are an out-of-region test.

Protocol (same as the earlier U-Net study): detection threshold and minimum plume size are chosen on
Mumbai, then frozen and applied once to Delhi NCR and Nagpur. The baseline is NASA's enhancement
thresholded at k x uncertainty, with k and the minimum size chosen on Mumbai the same way.

Run:
  modal run services/ch4seg/modal_app.py::prep                      # CPU: index + download + chips
  modal run services/ch4seg/modal_app.py::train                     # 2 GPUs in parallel: U-Net and SegFormer
Spend guard: each GPU job stops training after TRAIN_MINUTES and has a hard timeout.
"""
from __future__ import annotations

import json
import os
import random
import time
import zlib
from pathlib import Path

import modal

app = modal.App("spectra-ch4seg")
vol = modal.Volume.from_name("spectra-ch4seg", create_if_missing=True)
src = modal.Volume.from_name("spectra-ch4")  # earlier study: Mumbai / Delhi NCR / Nagpur test scenes
V, S = Path("/data"), Path("/src")

cpu_image = modal.Image.debian_slim(python_version="3.11").apt_install("libexpat1").pip_install(
    "numpy==2.1.3", "rasterio==1.4.3", "requests==2.32.3", "scipy==1.14.1")
gpu_image = modal.Image.debian_slim(python_version="3.11").pip_install(
    "numpy==2.1.3", "scipy==1.14.1", "torch==2.5.1", "transformers==4.46.3",
    "segmentation-models-pytorch==0.3.4", "timm==0.9.7")

CMR = "https://cmr.earthdata.nasa.gov/search/granules.umm_json"
LP = "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected"
INDIA = (68.0, 6.0, 98.0, 37.0)
CHIP = 256
TRAIN_MINUTES = 15


def _in_india(lon, lat):
    return INDIA[0] <= lon <= INDIA[2] and INDIA[1] <= lat <= INDIA[3]


def _cmr_all(params):
    import requests

    out, after = [], None
    while True:
        h = {"CMR-Search-After": after} if after else {}
        r = requests.get(CMR, params={**params, "page_size": 2000}, headers=h, timeout=120)
        r.raise_for_status()
        out += r.json()["items"]
        after = r.headers.get("CMR-Search-After")
        if not after or not r.json()["items"]:
            return out


def _attr(u, name):
    for a in u.get("AdditionalAttributes", []):
        if a["Name"] == name:
            return a["Values"]
    return None


def _centroid(u):
    pts = u["SpatialExtent"]["HorizontalSpatialDomain"]["Geometry"]
    if "GPolygons" in pts:
        p = pts["GPolygons"][0]["Boundary"]["Points"]
        return sum(x["Longitude"] for x in p) / len(p), sum(x["Latitude"] for x in p) / len(p)
    b = pts["BoundingRectangles"][0]
    return (b["WestBoundingCoordinate"] + b["EastBoundingCoordinate"]) / 2, (b["NorthBoundingCoordinate"] + b["SouthBoundingCoordinate"]) / 2


@app.function(image=cpu_image, volumes={"/data": vol}, timeout=1800, cpu=1.0, memory=2048)
def index(n_negative: int = 700, seed: int = 0) -> dict:
    """All plume complexes grouped by source scene (outside India), plus plume-free negative scenes."""
    import re

    plm = _cmr_all({"short_name": "EMITL2BCH4PLM", "version": "002"})
    scenes: dict[str, dict] = {}
    india_skipped = 0
    for it in plm:
        u = it["umm"]
        srcs = _attr(u, "SOURCE_SCENES") or []
        m = re.search(r"(\d{8}T\d{6}_\d{7}_\d{3})", " ".join(srcs))
        if not m:
            continue
        sid = m[1]
        lon, lat = _centroid(u)
        if _in_india(lon, lat):
            india_skipped += 1
            continue
        tif = next((x["URL"] for x in u.get("RelatedUrls", []) if x["URL"].endswith(".tif") and x["URL"].startswith("https")), None)
        if tif:
            scenes.setdefault(sid, {"scene": sid, "plumes": [], "lon": lon, "lat": lat})["plumes"].append(tif)
    # negatives: random ENH scenes with no reviewed plume, outside India
    import requests

    rng = random.Random(seed)
    neg: dict[str, dict] = {}
    tries = 0
    while len(neg) < n_negative and tries < 400:
        tries += 1
        r = requests.get(CMR, params={"short_name": "EMITL2BCH4ENH", "version": "002", "page_size": 100, "page_num": rng.randint(1, 2400)}, timeout=120)
        if r.status_code != 200:
            continue
        for it in r.json()["items"]:
            u = it["umm"]
            m = re.search(r"(\d{8}T\d{6}_\d{7}_\d{3})", u["GranuleUR"])
            if not m or m[1] in scenes:
                continue
            lon, lat = _centroid(u)
            if _in_india(lon, lat) or rng.random() > 0.08:
                continue
            neg[m[1]] = {"scene": m[1], "plumes": [], "lon": lon, "lat": lat}
    allsc = list(scenes.values()) + list(neg.values())[:n_negative]
    # validation: 10% of scenes by orbit, so passes from one orbit never sit on both sides
    for s in allsc:
        s["split"] = "val" if (zlib.crc32(s["scene"].split("_")[1].encode()) % 10 == 0) else "train"
    (V / "index.json").write_text(json.dumps(allsc))
    vol.commit()
    return {"plume_complexes": len(plm), "india_complexes_excluded": india_skipped, "positive_scenes": len(scenes),
            "negative_scenes": min(len(neg), n_negative), "val_scenes": sum(s["split"] == "val" for s in allsc)}


def _get(url, token):
    import requests

    for k in range(4):
        try:
            r = requests.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=180)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.content
        except Exception:
            if k == 3:
                raise
            time.sleep(3 * (k + 1))


@app.function(image=cpu_image, volumes={"/data": vol}, secrets=[modal.Secret.from_name("earthdata")],
              timeout=900, cpu=1.0, memory=4096, retries=1, max_containers=100)
def chips(s: dict) -> dict:
    """One scene -> chips of [enh/1000, unc/1000, sens] + plume mask, every plume chip plus hard and random negatives."""
    import io

    import numpy as np
    import rasterio
    from rasterio.warp import Resampling, reproject

    out = V / "chips" / f"{s['scene']}.npz"
    if out.exists():
        return {"scene": s["scene"], "cached": True}
    tok = os.environ["EARTHDATA_TOKEN"]
    base = f"{LP}/EMITL2BCH4ENH.002/EMIT_L2B_CH4ENH_002_{s['scene']}"
    arrs = {}
    for k in ("CH4ENH", "CH4UNCERT", "CH4SENS"):
        b = _get(f"{base}/EMIT_L2B_{k}_002_{s['scene']}.tif", tok)
        if b is None:
            return {"scene": s["scene"], "error": f"missing {k}"}
        with rasterio.open(io.BytesIO(b)) as d:
            a = d.read(1).astype(np.float32)
            nd = d.nodata
            if k == "CH4ENH":
                tr, crs, shape = d.transform, d.crs, a.shape
        if nd is not None:
            a[a == nd] = np.nan
        arrs[k] = a
    lab = np.zeros(shape, np.uint8)
    for url in s["plumes"]:
        b = _get(url, tok)
        if b is None:
            continue
        with rasterio.open(io.BytesIO(b)) as d:
            p = d.read(1).astype(np.float32)
            ok = np.isfinite(p) & (p > 0) & ((p != d.nodata) if d.nodata is not None else True)
            dst = np.zeros(shape, np.uint8)
            reproject(ok.astype(np.uint8), dst, src_transform=d.transform, src_crs=d.crs, dst_transform=tr, dst_crs=crs, resampling=Resampling.nearest)
        lab |= dst
    enh, unc, sens = arrs["CH4ENH"], arrs["CH4UNCERT"], arrs["CH4SENS"]
    valid = np.isfinite(enh) & np.isfinite(unc) & (unc > 0)
    snr = np.where(valid, enh / np.where(unc > 0, unc, 1), 0)
    H, W = shape
    rng = np.random.default_rng(zlib.crc32(s["scene"].encode()))
    cand = []
    for y in range(0, max(1, H - CHIP + 1), CHIP // 2):
        for x in range(0, max(1, W - CHIP + 1), CHIP // 2):
            v = valid[y:y + CHIP, x:x + CHIP]
            if v.shape != (CHIP, CHIP) or v.mean() < 0.5:
                continue
            cand.append((y, x, int(lab[y:y + CHIP, x:x + CHIP].sum()), float(np.percentile(snr[y:y + CHIP, x:x + CHIP][v], 99.5))))
    pos = [c for c in cand if c[2] > 0]
    negs = [c for c in cand if c[2] == 0]
    hard = sorted(negs, key=lambda c: -c[3])[:3]
    rest = [c for c in negs if c not in hard]
    rnd = [rest[i] for i in rng.choice(len(rest), size=min(2, len(rest)), replace=False)] if rest else []
    keep = pos + hard + rnd
    if not keep:
        return {"scene": s["scene"], "error": "no valid chips"}
    X = np.zeros((len(keep), 3, CHIP, CHIP), np.float16)
    Y = np.zeros((len(keep), CHIP, CHIP), np.uint8)
    for i, (y, x, _, _) in enumerate(keep):
        sl = (slice(y, y + CHIP), slice(x, x + CHIP))
        X[i, 0] = np.nan_to_num(np.clip(enh[sl] / 1000, -5, 8))
        X[i, 1] = np.nan_to_num(np.clip(unc[sl] / 1000, 0, 5))
        X[i, 2] = np.nan_to_num(np.clip(sens[sl], 0, 5))
        Y[i] = lab[sl] * valid[sl]
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, X=X, Y=Y, split=s["split"])
    vol.commit()
    return {"scene": s["scene"], "chips": len(keep), "plume_chips": len(pos), "plume_px": int(lab.sum())}


@app.local_entrypoint()
def prep(n_negative: int = 700, limit: int = 0):
    t = time.time()
    info = index.remote(n_negative)
    print("index:", info)
    idx = json.loads(b"".join(vol.read_file("index.json")))
    if limit:  # smoke test: a few scenes only
        idx = [s for s in idx if s["plumes"]][:limit] + [s for s in idx if not s["plumes"]][: max(1, limit // 3)]
    stats = {"ok": 0, "chips": 0, "plume_chips": 0, "errors": 0}
    for r in chips.map(idx, return_exceptions=True, order_outputs=False):
        if isinstance(r, Exception) or "error" in r:
            stats["errors"] += 1
            continue
        stats["ok"] += 1
        stats["chips"] += r.get("chips", 0)
        stats["plume_chips"] += r.get("plume_chips", 0)
    print("chips:", stats, f"{time.time() - t:.0f} s")


# ------------------------------------------------------------------ training


def _features(x):
    """[enh, unc, sens] (scaled) -> 4 channels: enh, enh/unc, sens, valid."""
    import torch

    enh, unc, sens = x[:, 0:1], x[:, 1:2], x[:, 2:3]
    valid = (unc > 0).float()
    snr = torch.where(unc > 0, enh / unc.clamp(min=1e-3), torch.zeros_like(enh)).clamp(-5, 12) / 3
    return torch.cat([enh / 2, snr, sens / 2, valid], 1)


def _model(arch: str):
    import torch
    import torch.nn as nn

    if arch == "unet":
        import segmentation_models_pytorch as smp

        return smp.Unet("resnet34", encoder_weights="imagenet", in_channels=4, classes=1)

    from transformers import SegformerForSemanticSegmentation

    class SegFormer(nn.Module):
        """ImageNet-pretrained SegFormer (Mix Transformer encoder); a learned 1x1 stem maps our 4 channels to its 3."""

        def __init__(self):
            super().__init__()
            self.stem = nn.Conv2d(4, 3, 1)
            self.net = SegformerForSemanticSegmentation.from_pretrained("nvidia/mit-b2", num_labels=1, ignore_mismatched_sizes=True)

        def forward(self, x):
            y = self.net(pixel_values=self.stem(x)).logits
            return nn.functional.interpolate(y, size=x.shape[-2:], mode="bilinear", align_corners=False)

    return SegFormer()


def _load_chips(limit: int = 0):
    import numpy as np
    from concurrent.futures import ThreadPoolExecutor

    files = sorted((V / "chips").glob("*.npz"))
    if limit:
        files = files[:: max(1, len(files) // limit)][:limit]

    def one(p):
        z = np.load(p)
        return z["X"], z["Y"], str(z["split"])

    Xs, Ys, sp = [], [], []
    with ThreadPoolExecutor(16) as ex:  # the volume is network storage: read files in parallel
        for x, y, s in ex.map(one, files):
            Xs.append(x); Ys.append(y); sp += [s] * len(x)
    return np.concatenate(Xs), np.concatenate(Ys), np.array(sp)


def _load_chips_serial():
    import numpy as np

    Xs, Ys, sp = [], [], []
    for p in sorted((V / "chips").glob("*.npz")):
        z = np.load(p)
        Xs.append(z["X"]); Ys.append(z["Y"]); sp += [str(z["split"])] * len(z["X"])
    return np.concatenate(Xs), np.concatenate(Ys), np.array(sp)


def _objects(pred, label, min_px):
    """Plume-level scoring: NASA plumes hit, and predicted patches that touch no NASA plume (false alarms)."""
    import numpy as np
    from scipy import ndimage

    st = np.ones((3, 3), bool)
    pl, npred = ndimage.label(pred, structure=st)
    if npred:
        sizes = ndimage.sum(np.ones_like(pl), pl, index=np.arange(1, npred + 1))
        keep = np.zeros(npred + 1, bool); keep[1:] = sizes >= min_px
        pred = keep[pl]
        pl, npred = ndimage.label(pred, structure=st)
    ll, nl = ndimage.label(label > 0, structure=st)
    hit = len(set(np.unique(ll[pred & (ll > 0)])) - {0})
    touching = set(np.unique(pl[(ll > 0) & (pl > 0)])) - {0}
    return hit, nl, npred - len(touching), int(pred.sum()), int((pred & (label == 0)).sum())


def _predict_scene(model, enh, unc, sens, dev):
    """Fully convolutional inference over a whole scene in 512 px tiles with overlap."""
    import numpy as np
    import torch

    H, W = enh.shape
    x = np.stack([np.nan_to_num(np.clip(enh / 1000, -5, 8)), np.nan_to_num(np.clip(unc / 1000, 0, 5)), np.nan_to_num(np.clip(sens, 0, 5))]).astype(np.float32)
    out = np.zeros((H, W), np.float32); cnt = np.zeros((H, W), np.float32)
    T, st = 512, 448
    with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16):
        for y in list(range(0, max(1, H - T), st)) + [max(0, H - T)]:
            for xx in list(range(0, max(1, W - T), st)) + [max(0, W - T)]:
                t = torch.from_numpy(x[:, y:y + T, xx:xx + T]).to(dev)[None]
                ph, pw = (-t.shape[-2]) % 32, (-t.shape[-1]) % 32
                t = torch.nn.functional.pad(t, (0, pw, 0, ph))
                p = torch.sigmoid(model(_features(t)).float())[0, 0, : T - ph if ph else None, : T - pw if pw else None]
                p = p[: min(T, H - y), : min(T, W - xx)].cpu().numpy()
                out[y:y + p.shape[0], xx:xx + p.shape[1]] += p
                cnt[y:y + p.shape[0], xx:xx + p.shape[1]] += 1
    return out / np.maximum(cnt, 1)


def _region(name):
    import numpy as np

    d = {"mumbai": "feat", "delhi": "feat_delhi", "nagpur": "feat_nagpur"}[name]
    for p in sorted((S / d).glob("*.npz")):
        z = np.load(p)
        enh = z["nasa_enh"].astype(np.float32); unc = z["nasa_unc"].astype(np.float32); sens = z["nasa_sens"].astype(np.float32)
        valid = z["valid"] & np.isfinite(enh) & np.isfinite(unc)
        enh[~valid] = np.nan; unc[~valid] = np.nan
        mf_snr = z["x"][list(z["features"]).index("mf_snr")].astype(np.float32)  # the earlier study's own matched filter
        yield p.stem, enh, unc, sens, z["label"], valid, mf_snr


def _score(maps, labels, th, min_px):
    tot = {"hit": 0, "plumes": 0, "fa": 0, "fp_px": 0, "clean_px": 0}
    for (m, v), lab in zip(maps, labels):
        h, n, fa, _, fp = _objects((m >= th) & v, lab, min_px)
        tot["hit"] += h; tot["plumes"] += n; tot["fa"] += fa; tot["fp_px"] += fp; tot["clean_px"] += int(((lab == 0) & v).sum())
    p = tot["hit"] / max(1, tot["hit"] + tot["fa"]); r = tot["hit"] / max(1, tot["plumes"])
    tot["f1"] = round(2 * p * r / max(1e-9, p + r), 4)
    tot["clean_px_wrongly_flagged_pct"] = round(100 * tot["fp_px"] / max(1, tot["clean_px"]), 3)
    return tot


def _choose(maps, labels, grid, sizes):
    best = None
    for th in grid:
        for mp in sizes:
            s = _score(maps, labels, th, mp)
            key = (s["f1"], s["hit"], -s["fa"])
            if best is None or key > best[0]:
                best = (key, th, mp, s)
    return best[1], best[2], best[3]


def _curve(maps, labels, grid, min_px):
    """False alarms needed for each number of plumes found (equal-plumes comparison)."""
    c = {}
    for th in grid:
        s = _score(maps, labels, th, min_px)
        if s["hit"] not in c or s["fa"] < c[s["hit"]]:
            c[s["hit"]] = s["fa"]
    return dict(sorted(c.items()))


def _evaluate(model, dev):
    """Mumbai picks the settings; Delhi NCR and Nagpur are scored once. Same for the NASA-threshold baseline."""
    import numpy as np

    res = {}
    regions = {r: list(_region(r)) for r in ("mumbai", "delhi", "nagpur")}
    model_maps = {r: [(_predict_scene(model, e, u, s, dev), v) for _, e, u, s, _, v, _ in rows] for r, rows in regions.items()}
    base_maps = {r: [(np.nan_to_num(e / np.where(u > 0, u, np.nan), nan=-9), v) for _, e, u, s, _, v, _ in rows] for r, rows in regions.items()}
    mf_maps = {r: [(np.nan_to_num(m, nan=-9), v) for _, _, _, _, _, v, m in rows] for r, rows in regions.items()}
    labels = {r: [row[4] for row in rows] for r, rows in regions.items()}
    sizes = [4, 9, 16, 25, 40]
    mth, mmp, mcal = _choose(model_maps["mumbai"], labels["mumbai"], [round(x, 2) for x in np.arange(0.2, 0.96, 0.05)], sizes)
    bth, bmp, bcal = _choose(base_maps["mumbai"], labels["mumbai"], [round(x, 1) for x in np.arange(1.5, 8.01, 0.5)], sizes)
    fth, fmp, fcal = _choose(mf_maps["mumbai"], labels["mumbai"], [round(x, 1) for x in np.arange(1.5, 8.01, 0.5)], sizes)
    res["settings"] = {"model": {"threshold": mth, "min_px": mmp, "mumbai": mcal}, "baseline_nasa_enh_over_unc": {"k": bth, "min_px": bmp, "mumbai": bcal},
                       "baseline_matched_filter_snr": {"k": fth, "min_px": fmp, "mumbai": fcal}}
    for r in ("delhi", "nagpur"):
        res[r] = {"scenes": len(labels[r]), "model": _score(model_maps[r], labels[r], mth, mmp), "baseline": _score(base_maps[r], labels[r], bth, bmp), "matched_filter": _score(mf_maps[r], labels[r], fth, fmp),
                  "equal_plumes_false_alarms": {"model": _curve(model_maps[r], labels[r], [round(x, 2) for x in np.arange(0.05, 0.99, 0.02)], mmp),
                                                "baseline": _curve(base_maps[r], labels[r], [round(x, 2) for x in np.arange(1.0, 10.01, 0.25)], bmp),
                                                "matched_filter": _curve(mf_maps[r], labels[r], [round(x, 2) for x in np.arange(1.0, 10.01, 0.25)], fmp)}}
    res["mumbai_scenes"] = len(labels["mumbai"])
    return res, model_maps


@app.function(image=gpu_image, gpu="H100", cpu=4.0, memory=49152, timeout=60 * 40,
              volumes={"/data": vol, "/src": src})
def train(arch: str, seed: int = 0, minutes: float = TRAIN_MINUTES, smoke: bool = False) -> dict:
    import numpy as np
    import torch
    import torch.nn.functional as F

    t0 = time.time()
    torch.manual_seed(seed); np.random.seed(seed)
    X, Y, sp = _load_chips(limit=300 if smoke else 0)
    tr, va = np.where(sp == "train")[0], np.where(sp == "val")[0]
    dev = "cuda"
    Xt = torch.from_numpy(X).pin_memory(); Yt = torch.from_numpy(Y).pin_memory()
    pos_frac = float(Y[tr].mean())
    model = _model(arch).to(dev).to(memory_format=torch.channels_last)
    lr = 3e-4 if arch == "unet" else 1e-4
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    bs = 48
    steps_total = int(minutes * 60 * (9 if arch == "unet" else 6))  # rough steps/s on an H100, for the LR schedule
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=lr, total_steps=max(steps_total, 100), pct_start=0.05)
    pw = torch.tensor(min(20.0, (1 - pos_frac) / max(pos_frac, 1e-4) ** 0.5), device=dev)

    def batch(ix, aug):
        x = Xt[ix].to(dev, non_blocking=True).float(); y = Yt[ix].to(dev, non_blocking=True).float()[:, None]
        if aug:
            if random.random() < 0.5: x, y = x.flip(-1), y.flip(-1)
            if random.random() < 0.5: x, y = x.flip(-2), y.flip(-2)
            k = random.randint(0, 3); x, y = torch.rot90(x, k, (-2, -1)), torch.rot90(y, k, (-2, -1))
            x = x * torch.empty(x.shape[0], 1, 1, 1, device=dev).uniform_(0.85, 1.15).expand(-1, 3, -1, -1).clone()  # gain jitter
        return _features(x).contiguous(memory_format=torch.channels_last), y

    def val_f1():
        model.eval(); tp = fp = fn = 0
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16):
            for i in range(0, len(va), 96):
                x, y = batch(va[i:i + 96], False)
                p = torch.sigmoid(model(x).float()) > 0.5
                tp += int((p & (y > 0)).sum()); fp += int((p & (y == 0)).sum()); fn += int((~p & (y > 0)).sum())
        model.train()
        return 2 * tp / max(1, 2 * tp + fp + fn)

    step, best, hist = 0, -1.0, []
    best_state = None
    deadline = t0 + minutes * 60
    while time.time() < deadline and step < steps_total:
        ix = np.random.choice(tr, bs)
        x, y = batch(ix, True)
        with torch.autocast("cuda", dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16):
            logit = model(x).float()
        prob = torch.sigmoid(logit)
        dice = 1 - (2 * (prob * y).sum() + 1) / (prob.sum() + y.sum() + 1)
        loss = F.binary_cross_entropy_with_logits(logit, y, pos_weight=pw) + dice
        opt.zero_grad(set_to_none=True); loss.backward(); opt.step(); sched.step(); step += 1
        if step % 500 == 0:
            f = val_f1(); hist.append({"step": step, "loss": round(float(loss), 4), "val_pixel_f1": round(f, 4), "min": round((time.time() - t0) / 60, 1)})
            if f > best:
                best, best_state = f, {k: v.detach().clone() for k, v in model.state_dict().items()}
    if best_state is None or val_f1() > best:
        best, best_state = val_f1(), {k: v.detach().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state); model.eval()
    t_train = time.time() - t0
    res, maps = _evaluate(model, dev)
    tag = f"{arch}_s{seed}" + ("_smoke" if smoke else "")
    (V / "models").mkdir(exist_ok=True)
    torch.save(best_state, V / "models" / f"{tag}.pt")
    for r in ("mumbai", "delhi", "nagpur"):
        np.savez_compressed(V / "models" / f"{tag}_{r}_prob.npz", *[m.astype(np.float16) for m, _ in maps[r]])
    out = {"arch": arch, "seed": seed, "gpu": torch.cuda.get_device_name(0), "train_chips": int(len(tr)), "val_chips": int(len(va)),
           "train_minutes": round(t_train / 60, 1), "steps": step, "best_val_pixel_f1": round(best, 4), "history": hist,
           "total_minutes": round((time.time() - t0) / 60, 1), **res}
    (V / "models" / f"{tag}.json").write_text(json.dumps(out, indent=1))
    vol.commit()
    return out


@app.local_entrypoint()
def smoke():
    """One minute of each architecture on two L4s at once, to catch bugs before paying for H100s."""
    calls = [train.with_options(gpu="L4").spawn(a, 0, 1.0, True) for a in ("unet", "segformer")]
    for c in calls:
        r = c.get()
        print(r["arch"], "steps", r["steps"], "val", r["best_val_pixel_f1"], "delhi", r["delhi"]["model"], "minutes", r["total_minutes"])


@app.local_entrypoint()
def train_all(minutes: float = TRAIN_MINUTES):
    """U-Net and SegFormer at the same time, one H100 each."""
    calls = [train.spawn("unet", 0, minutes), train.spawn("segformer", 0, minutes)]
    Path("backend/data/ch4seg").mkdir(parents=True, exist_ok=True)
    for c in calls:
        r = c.get()
        Path(f"backend/data/ch4seg/{r['arch']}_s{r['seed']}.json").write_text(json.dumps(r, indent=1))
        print(r["arch"], "delhi model", r["delhi"]["model"], "baseline", r["delhi"]["baseline"])


# ------------------------------------------------------------------ pretrained Mag1c-SAS + LinkNet, zero-shot

lk_image = (modal.Image.debian_slim(python_version="3.11").apt_install("libexpat1", "libgomp1")
            .pip_install("numpy==2.1.3", "scipy==1.14.1", "netCDF4==1.7.2", "onnxruntime==1.20.1", "onboard-methane-detection"))


@app.function(image=lk_image, volumes={"/src": src, "/data": vol}, cpu=4.0, memory=24576, timeout=1800, max_containers=31)
def linknet_scene(region: str, scene: str, threshold: float = 0.5) -> dict:
    """Herec, Ruzicka et al. 2026: Mag1c-SAS + LinkNet (pretrained, CC BY 4.0), run as in their EMIT deployment script.
    Runs on the raw swath, then the EMIT GLT puts the probability on the same map grid as NASA's L2B plume masks."""
    import inspect

    import netCDF4
    import numpy as np
    import onboard_methane_detection as omd
    from onboard_methane_detection.inference.utils import initialize_model, normalize_image, pad_to_32, postprocess_result, reverse_32_padding, run_sole_inference
    from onboard_methane_detection.mag1c_sas_base import compute_base_mag1c_SAS
    from onboard_methane_detection.processing.utils import compute_sampling_indices, compute_valid_mask, postprocess_result as post_sas, preprocess_image

    t0 = time.time()
    np.random.seed(0)
    random.seed(0)
    ds = netCDF4.Dataset(f"/src/raw/{scene}/rad.nc")
    wl = np.array(ds.groups["sensor_band_parameters"]["wavelengths"][:]); fw = np.array(ds.groups["sensor_band_parameters"]["fwhm"][:])
    rad = ds["radiance"]  # (downtrack, crosstrack, bands)
    spec = omd.generate_methane_spectrum(wl, fw)
    sel_w, sel_t = omd.select_the_bands_by_transmittance(wl, spec, 50, "highest-transmittance")
    order = np.argsort(sel_w); sel_w, sel_t = np.asarray(sel_w)[order], np.asarray(sel_t)[order]
    idx = [int(np.where(wl == w)[0][0]) for w in sel_w]
    rgb_i = [int(np.argmin(abs(wl - x))) for x in (640, 550, 460)]
    img = np.clip(np.stack([np.asarray(rad[:, :, i], np.float32) for i in idx]), 0, None)
    rgb = np.clip(np.stack([np.asarray(rad[:, :, i], np.float32) for i in rgb_i]), 0, None)
    glt_x = np.asarray(ds.groups["location"]["glt_x"][:]).astype(np.int64); glt_y = np.asarray(ds.groups["location"]["glt_y"][:]).astype(np.int64)
    gt = [float(v) for v in ds.getncattr("geotransform")]  # GDAL order: x0, dx, 0, y0, 0, dy
    ds.close()
    _, h, w = img.shape
    vm = compute_valid_mask(img)
    b = preprocess_image(img, vm)
    ind = compute_sampling_indices(b.shape[1], 0.01)
    sas = post_sas(compute_base_mag1c_SAS(b, np.asarray(sel_t), ind), vm, (1, h, w))
    x = normalize_image(np.concatenate([rgb, sas], 0, dtype=np.float32), sensor_or_factors="emit")
    model, name = initialize_model(dynamic_output_size=True)
    xp, pad = pad_to_32(x)
    prob = reverse_32_padding(postprocess_result(run_sole_inference(model, name, xp), logits_to_probs=True), pad)[0]
    # swath -> map grid (GLT is 1-based, 0 = no data)
    z = np.load(f"/src/{ {'delhi': 'feat_delhi', 'nagpur': 'feat_nagpur', 'mumbai': 'feat'}[region] }/{scene}.npz")
    lab, valid = z["label"], z["valid"]
    ok = (glt_x > 0) & (glt_y > 0)
    pm = np.zeros(glt_x.shape, np.float32)
    pm[ok] = prob[glt_y[ok] - 1, glt_x[ok] - 1]
    # the earlier study saved a window of the map grid around each site: cut the same window
    a_, b_, c_, d_, e_, f_ = [float(v) for v in z["transform"]]  # affine order a, b, c, d, e, f
    ct = [c_, a_, b_, f_, d_, e_]  # to GDAL order
    if abs(ct[1] - gt[1]) > 1e-9 or abs(ct[5] - gt[5]) > 1e-9:
        return {"scene": scene, "error": f"pixel size differs {ct} vs {gt}"}
    c0, r0 = round((ct[0] - gt[0]) / gt[1]), round((ct[3] - gt[3]) / gt[5])
    if r0 < 0 or c0 < 0 or r0 + lab.shape[0] > pm.shape[0] or c0 + lab.shape[1] > pm.shape[1]:
        return {"scene": scene, "error": f"window outside grid r0={r0} c0={c0} {lab.shape} in {pm.shape}"}
    pm = pm[r0:r0 + lab.shape[0], c0:c0 + lab.shape[1]]
    np.savez_compressed(V / "linknet" / f"{region}_{scene}.npz", prob=pm.astype(np.float16)) if (V / "linknet").mkdir(exist_ok=True) is None else None
    vol.commit()
    return {"scene": scene, "region": region, "seconds": round(time.time() - t0, 1),
            "selector_signature": str(inspect.signature(omd.select_the_bands_by_transmittance))}


@app.function(image=gpu_image, volumes={"/src": src, "/data": vol}, cpu=2.0, memory=16384, timeout=1800)
def linknet_score(threshold: float = 0.5) -> dict:
    """Score the saved LinkNet maps with the same plume-level rules, at the authors' default 0.5, plus the equal-plumes curve."""
    import numpy as np

    vol.reload()  # maps were written by other containers
    out = {}
    for r in ("delhi", "nagpur"):
        maps, labels = [], []
        for name, enh, unc, sens, lab, valid, mf in _region(r):
            p = V / "linknet" / f"{r}_{name}.npz"
            if not p.exists():
                continue
            maps.append((np.load(p)["prob"].astype(np.float32), valid)); labels.append(lab)
        res = {"scenes": len(maps)}
        for mp in (1, 4, 9, 16):
            res[f"default_threshold_min_px_{mp}"] = _score(maps, labels, threshold, mp)
        res["equal_plumes_false_alarms_min_px_9"] = _curve(maps, labels, [round(x, 2) for x in np.arange(0.05, 0.99, 0.02)], 9)
        out[r] = res
    (V / "linknet" / "score.json").write_text(json.dumps(out, indent=1))
    vol.commit()
    return out


@app.local_entrypoint()
def linknet():
    """modal run services/ch4seg/modal_app.py::linknet"""
    jobs = [("delhi", s) for s in Path("../../backend/data/ch4probe/feat_delhi.txt").read_text().split()] + \
           [("nagpur", s) for s in Path("../../backend/data/ch4probe/feat_nagpur.txt").read_text().split()]
    errs = 0
    for r in linknet_scene.starmap(jobs, return_exceptions=True, order_outputs=False):
        if isinstance(r, Exception) or "error" in r:
            errs += 1; print("ERR", r if not isinstance(r, Exception) else repr(r)[:300])
        else:
            print(r["region"], r["scene"], r["seconds"], "s")
    print("errors", errs)
    res = linknet_score.remote()
    Path("../../backend/data/ch4seg").mkdir(parents=True, exist_ok=True)
    Path("../../backend/data/ch4seg/linknet_zero_shot.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1)[:3000])


@app.local_entrypoint()
def lk1(region: str = "nagpur", scene: str = "20251218T072339_2535205_001"):
    print(linknet_scene.remote(region, scene))


@app.local_entrypoint()
def lkscore():
    res = linknet_score.remote()
    Path("../../backend/data/ch4seg").mkdir(parents=True, exist_ok=True)
    Path("../../backend/data/ch4seg/linknet_zero_shot.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1)[:4000])


# ------------------------------------------------------------------ map overlays for the app


@app.function(image=gpu_image.pip_install("pillow==11.0.0"), volumes={"/src": src, "/data": vol}, cpu=2.0, memory=16384, timeout=1800)
def examples(arch: str = "segformer") -> dict:
    """For every Delhi NCR and Nagpur test scene: NASA enhancement, NASA plume outline and the model's detections as
    transparent PNGs on the scene's own grid, with bounds, so the app can lay them on the map."""
    import io

    import numpy as np
    from PIL import Image
    from scipy import ndimage

    r = json.loads((V / "models" / f"{arch}_s0.json").read_text())
    th, mp = r["settings"]["model"]["threshold"], r["settings"]["model"]["min_px"]
    out, index = {}, []
    for region in ("delhi", "nagpur"):
        probs = np.load(V / "models" / f"{arch}_s0_{region}_prob.npz")
        for i, (name, enh, unc, sens, lab, valid, mf) in enumerate(_region(region)):
            p = probs[f"arr_{i}"].astype(np.float32)
            det = (p >= th) & valid
            dl, n = ndimage.label(det, structure=np.ones((3, 3), bool))
            if n:
                sz = ndimage.sum(np.ones_like(dl), dl, index=np.arange(1, n + 1))
                keep = np.zeros(n + 1, bool); keep[1:] = sz >= mp
                det = keep[dl]
            nl, nn = ndimage.label(lab > 0, structure=np.ones((3, 3), bool))
            pl, npred = ndimage.label(det, structure=np.ones((3, 3), bool))
            hits = sorted(set(np.unique(nl[det & (nl > 0)])) - {0})
            fa = npred - len(set(np.unique(pl[(nl > 0) & (pl > 0)])) - {0})
            if nn == 0 and npred == 0 and region == "delhi":
                continue
            z = np.load(S / {"delhi": "feat_delhi", "nagpur": "feat_nagpur"}[region] / f"{name}.npz")
            a_, b_, c_, d_, e_, f_ = [float(v) for v in z["transform"]]
            H, W = enh.shape
            bounds = [c_, f_ + e_ * H, c_ + a_ * W, f_]  # west, south, east, north
            # enhancement: transparent below 300 ppm m, yellow to red up to 1500
            e = np.nan_to_num(enh, nan=0)
            t = np.clip((e - 300) / 1200, 0, 1)
            rgba = np.zeros((H, W, 4), np.uint8)
            rgba[..., 0] = 255; rgba[..., 1] = (230 * (1 - t)).astype(np.uint8); rgba[..., 2] = 0
            # only around NASA plumes and our detections: the rest of the swath is retrieval noise (about +-900 ppm m)
            near = ndimage.binary_dilation((lab > 0) | det, iterations=12)
            rgba[..., 3] = np.where((e > 500) & valid & near, (110 + 140 * t), 0).astype(np.uint8)
            ring = lambda m: m & ~ndimage.binary_erosion(m, iterations=1)  # noqa: E731
            nasa = np.zeros((H, W, 4), np.uint8); nasa[ring(ndimage.binary_dilation(lab > 0, iterations=1))] = (255, 255, 255, 255)
            ours = np.zeros((H, W, 4), np.uint8); ours[det] = (0, 229, 255, 150); ours[ring(ndimage.binary_dilation(det, iterations=1))] = (0, 229, 255, 255)
            files = {}
            for k, arr in (("enh", rgba), ("nasa", nasa), ("ours", ours)):
                buf = io.BytesIO(); Image.fromarray(arr, "RGBA").save(buf, "PNG", optimize=True)
                files[k] = f"{region}_{name}_{k}.png"; out[files[k]] = buf.getvalue()
            # centre on the largest NASA plume (or the largest detection), not the midpoint between several
            if nn:
                big = 1 + int(np.argmax(ndimage.sum(np.ones_like(nl), nl, index=np.arange(1, nn + 1))))
                ys, xs = np.nonzero(nl == big)
            elif npred:
                big = 1 + int(np.argmax(ndimage.sum(np.ones_like(pl), pl, index=np.arange(1, npred + 1))))
                ys, xs = np.nonzero(pl == big)
            else:
                ys, xs = np.array([H // 2]), np.array([W // 2])
            index.append({"region": region, "scene": name, "date": f"{name[:4]}-{name[4:6]}-{name[6:8]}", "bounds": bounds, "files": files,
                          "nasa_plumes": int(nn), "found": len(hits), "false_alarms": int(fa),
                          "center": [c_ + a_ * float(xs.mean()), f_ + e_ * float(ys.mean())],
                          "max_enh_ppm_m": float(np.nanmax(np.where(lab > 0, enh, np.nan))) if nn else None})
    index.sort(key=lambda x: (x["region"] != "delhi", -x["nasa_plumes"], -x["found"]))
    out["index.json"] = json.dumps({"model": f"{arch} trained on NASA EMIT plume masks (India held out)", "threshold": th, "min_px": mp, "scenes": index}, indent=1).encode()
    return out


@app.local_entrypoint()
def build_examples(arch: str = "segformer"):
    files = examples.remote(arch)
    d = Path("../../backend/data/methane_examples"); d.mkdir(parents=True, exist_ok=True)
    for k, v in files.items():
        (d / k).write_bytes(v)
    print(len(files), "files,", sum(len(v) for v in files.values()) // 1024, "KB")
