"""Pure functions shared by the Modal trainer and the laptop engine (no Modal imports here).

Feature order, normalisation, network, prediction and scoring live in one place so training and
inference can never drift apart.
"""
from __future__ import annotations

import numpy as np

FEATURES = ["mf", "mf_snr", "albedo", "log_r", "log_g", "log_b", "log_nir", "log_swir1", "cloud", "water"]
FEATURE_VERSION = "ch4feat-2"
MIN_PLUME_PX = 6


def norm(x: np.ndarray) -> np.ndarray:
    """Fixed per-scene normalisation; identical at train and inference time."""
    x = x.astype(np.float32).copy()
    x[0] = x[0] / 1000.0                       # matched filter, ppm*m -> thousands
    x[1] = np.clip(x[1], -20, 20) / 5.0        # matched filter / column noise
    x[2] = np.log(np.clip(x[2], 1e-3, None))   # SWIR albedo relative to the scene median
    for i in range(3, 8):                      # log radiances minus the scene median
        v = x[i][np.isfinite(x[i])]
        x[i] = x[i] - (np.median(v) if v.size else 0)
    return np.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)


def unet(cin: int, base: int = 24):
    import torch
    import torch.nn as nn

    def blk(a, b):
        return nn.Sequential(nn.Conv2d(a, b, 3, padding=1), nn.BatchNorm2d(b), nn.ReLU(inplace=True),
                             nn.Conv2d(b, b, 3, padding=1), nn.BatchNorm2d(b), nn.ReLU(inplace=True))

    class UNet(nn.Module):
        def __init__(self):
            super().__init__()
            c = [base, base * 2, base * 4, base * 8]
            self.e = nn.ModuleList([blk(cin, c[0]), blk(c[0], c[1]), blk(c[1], c[2]), blk(c[2], c[3])])
            self.up = nn.ModuleList([nn.ConvTranspose2d(c[i + 1], c[i], 2, 2) for i in range(3)])
            self.d = nn.ModuleList([blk(c[i] * 2, c[i]) for i in range(3)])
            self.head = nn.Conv2d(c[0], 1, 1)

        def forward(self, x):
            s = []
            for i, e in enumerate(self.e):
                x = e(x)
                if i < 3:
                    s.append(x)
                    x = torch.nn.functional.max_pool2d(x, 2)
            for i in (2, 1, 0):
                x = self.up[i](x)
                x = self.d[i](torch.cat([x, s[i]], 1))
            return self.head(x)

    return UNet()


def scene(name: str, z) -> dict:
    return {"g": name, "x": norm(z["x"]), "raw_mf": z["x"][0].astype(np.float32), "y": z["label"].astype(np.float32),
            "valid": z["valid"].astype(bool), "cloud": z["x"][8].astype(np.float32) > 0.5,
            "water": z["x"][9].astype(np.float32) > 0.5}


def train(scenes: list[dict], steps: int, seed: int, tile: int = 128, bs: int = 24, lr: float = 2e-3, cin: int | None = None):
    import torch

    torch.manual_seed(seed)
    np.random.seed(seed)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    net = unet(cin or len(FEATURES)).to(dev)
    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=lr, total_steps=steps)
    rng = np.random.default_rng(seed)
    pos = [s for s in scenes if s["y"].sum() > 0]
    pos_px = [np.argwhere(s["y"] > 0) for s in pos]
    # hard negatives: strongest matched-filter pixels that NASA did not mark as plume
    hard = []
    for s in scenes:
        snr = np.where(s["valid"] & (s["y"] == 0), s["x"][1], -np.inf)
        flat = snr.ravel()
        n = min(2000, int(np.isfinite(flat).sum()))
        if n:
            idx = np.argpartition(flat, -n)[-n:]
            hard.append((s, np.column_stack(np.unravel_index(idx, snr.shape))))

    def sample():
        X, Y, M = [], [], []
        for _ in range(bs):
            u = rng.random()
            if pos and u < 0.4:
                j = int(rng.integers(len(pos)))
                s = pos[j]
                cy, cx = pos_px[j][rng.integers(len(pos_px[j]))]
                y0 = int(np.clip(cy - rng.integers(16, tile - 16), 0, max(0, s["y"].shape[0] - tile)))
                x0 = int(np.clip(cx - rng.integers(16, tile - 16), 0, max(0, s["y"].shape[1] - tile)))
            elif hard and u < 0.7:
                s, px = hard[int(rng.integers(len(hard)))]
                cy, cx = px[rng.integers(len(px))]
                y0 = int(np.clip(cy - rng.integers(16, tile - 16), 0, max(0, s["y"].shape[0] - tile)))
                x0 = int(np.clip(cx - rng.integers(16, tile - 16), 0, max(0, s["y"].shape[1] - tile)))
            else:
                s = scenes[int(rng.integers(len(scenes)))]
                y0 = int(rng.integers(0, max(1, s["y"].shape[0] - tile + 1)))
                x0 = int(rng.integers(0, max(1, s["y"].shape[1] - tile + 1)))
            x = s["x"][:, y0:y0 + tile, x0:x0 + tile]
            y = s["y"][y0:y0 + tile, x0:x0 + tile]
            m = s["valid"][y0:y0 + tile, x0:x0 + tile].astype(np.float32)
            ph, pw = tile - y.shape[0], tile - y.shape[1]
            if ph or pw:
                x = np.pad(x, ((0, 0), (0, ph), (0, pw)))
                y = np.pad(y, ((0, ph), (0, pw)))
                m = np.pad(m, ((0, ph), (0, pw)))
            k = int(rng.integers(4))
            x, y, m = np.rot90(x, k, (1, 2)), np.rot90(y, k), np.rot90(m, k)
            if rng.random() < 0.5:
                x, y, m = x[:, :, ::-1], y[:, ::-1], m[:, ::-1]
            X.append(x.copy()); Y.append(y.copy()); M.append(m.copy())
        t = lambda a: torch.from_numpy(np.stack(a)).to(dev)
        return t(X), t(Y)[:, None], t(M)[:, None]

    bce = torch.nn.BCEWithLogitsLoss(reduction="none", pos_weight=torch.tensor(3.0, device=dev))
    net.train()
    for _ in range(steps):
        x, y, m = sample()
        lo = net(x)
        p = torch.sigmoid(lo)
        l_bce = (bce(lo, y) * m).sum() / m.sum().clamp(min=1)
        inter = (p * y * m).sum()
        dice = 1 - (2 * inter + 1) / ((p * m).sum() + (y * m).sum() + 1)
        loss = l_bce + dice
        opt.zero_grad()
        loss.backward()
        opt.step()
        sched.step()
    net.eval()
    return net


def predict(net, x: np.ndarray) -> np.ndarray:
    import torch

    dev = next(net.parameters()).device
    h, w = x.shape[1:]
    H, W = int(np.ceil(h / 8) * 8), int(np.ceil(w / 8) * 8)
    xp = np.pad(x, ((0, 0), (0, H - h), (0, W - w)))
    with torch.no_grad():
        p = torch.sigmoid(net(torch.from_numpy(np.ascontiguousarray(xp[None])).to(dev)))[0, 0].cpu().numpy()
    return p[:h, :w]


def components(mask: np.ndarray, min_px: int = MIN_PLUME_PX):
    from scipy import ndimage

    lab, n = ndimage.label(mask, structure=np.ones((3, 3)))
    if n == 0:
        return lab, 0
    sizes = ndimage.sum(np.ones_like(lab), lab, index=np.arange(1, n + 1))
    keep = np.zeros(n + 1, bool)
    keep[1:] = sizes >= min_px
    lab = np.where(keep[lab], lab, 0)
    return lab, int(keep.sum())


def score(pred: np.ndarray, s: dict, min_px: int = MIN_PLUME_PX) -> dict:
    """Pixel TP/FP/FN inside valid AOI pixels, plus NASA plumes hit and false patches."""
    from scipy import ndimage

    lab, _ = components(pred & s["valid"], min_px)
    pm = lab > 0
    y = s["y"] > 0
    tp = int((pm & y).sum()); fp = int((pm & ~y).sum()); fn = int((~pm & y).sum())
    ylab, ny = ndimage.label(y, structure=np.ones((3, 3)))
    hits = sum(1 for i in range(1, ny + 1) if (pm & (ylab == i)).any())
    ids = np.unique(lab[lab > 0])
    false_patches = sum(1 for i in ids if not (y & (lab == i)).any())
    return {"tp": tp, "fp": fp, "fn": fn, "nasa_plumes": int(ny), "hits": int(hits), "false_patches": int(false_patches),
            "patches": int(len(ids))}


def summarise(rows: list[dict]) -> dict:
    tp = sum(r["tp"] for r in rows); fp = sum(r["fp"] for r in rows); fn = sum(r["fn"] for r in rows)
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    hits = sum(r["hits"] for r in rows); ny = sum(r["nasa_plumes"] for r in rows)
    patches = sum(r.get("patches", 0) for r in rows); fpat = sum(r["false_patches"] for r in rows)
    p_prec = (patches - fpat) / patches if patches else 0.0
    p_rec = hits / ny if ny else 0.0
    return {"plume_recall": p_rec, "plume_precision": p_prec,
            "plume_f1": 2 * p_prec * p_rec / (p_prec + p_rec) if p_prec + p_rec else 0.0,"pixel_iou": tp / (tp + fp + fn) if tp + fp + fn else 0.0, "pixel_precision": prec, "pixel_recall": rec,
            "pixel_f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0,
            "plumes_hit": sum(r["hits"] for r in rows), "nasa_plumes": sum(r["nasa_plumes"] for r in rows),
            "false_patches": sum(r["false_patches"] for r in rows),
            "false_patches_in_no_plume_scenes": sum(r["false_patches"] for r in rows if r["nasa_plumes"] == 0),
            "scenes": len(rows)}


def mf_mask(s: dict, k: float) -> np.ndarray:
    """Baseline: matched filter above scene median + k * MAD, no learning (clouds and water removed)."""
    mf = s["raw_mf"]
    v = s["valid"] & ~s["cloud"] & np.isfinite(mf)
    if v.sum() < 100:
        return np.zeros_like(v)
    med = np.median(mf[v])
    mad = np.median(np.abs(mf[v] - med)) * 1.4826
    return v & ~s["water"] & (np.nan_to_num(mf, nan=-1e9) > med + k * mad)


def fit_mf_sigma(val: list[dict]) -> tuple[float, int]:
    """Pick the baseline's (sigma, minimum patch size) on validation scenes by plume-level F1, same grid as the model."""
    best = None
    for k in (3, 4, 5, 6, 8, 10, 12, 15):
        for mp in (6, 12, 20, 40):
            f1 = summarise([score(mf_mask(s, k), s, mp) for s in val])["plume_f1"]
            if best is None or f1 > best[2]:
                best = (k, mp, f1)
    return best[0], best[1]


def fit_threshold(probs: list[np.ndarray], val: list[dict]) -> tuple[float, int]:
    """Pick (probability threshold, minimum patch size) on validation scenes by plume-level F1."""
    best = None
    for t in (0.5, 0.7, 0.8, 0.9, 0.95, 0.97, 0.98, 0.99, 0.995):
        for mp in (6, 12, 20, 40):
            f1 = summarise([score((p > t) & ~s["cloud"], s, mp) for p, s in zip(probs, val)])["plume_f1"]
            if best is None or f1 > best[2]:
                best = (t, mp, f1)
    return best[0], best[1]
