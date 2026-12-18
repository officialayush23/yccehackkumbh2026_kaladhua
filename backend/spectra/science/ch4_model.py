"""Local inference for the SPECTRA methane plume model (trained by services/ch4/modal_app.py).

Deterministic: CPU, eval mode, fixed normalisation shared with training. The model scores
features already computed by the physics stage (our matched filter + context bands); it never
reads NASA's enhancement.
"""
from __future__ import annotations

import importlib.util
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
_SPEC = importlib.util.spec_from_file_location("ch4_service", ROOT / "services" / "ch4" / "core.py")


def _core():
    mod = importlib.util.module_from_spec(_SPEC)
    _SPEC.loader.exec_module(mod)
    return mod


@lru_cache(maxsize=2)
def load(weights: str):
    import torch

    core = _core()
    torch.use_deterministic_algorithms(True)
    net = core.unet(len(core.FEATURES))
    net.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True))
    net.eval()
    return net, core


def predict_npz(npz_path: str | Path, weights: str | Path, threshold: float, min_px: int = 6) -> dict:
    net, core = load(str(weights))
    z = np.load(npz_path)
    prob = core.predict(net, core.norm(z["x"]))
    cloud = z["x"][8].astype(np.float32) > 0.5
    mask = (prob > threshold) & z["valid"] & ~cloud
    lab, n = core.components(mask, min_px)
    return {"prob": prob, "labels": lab, "n_plumes": n}


def read_cv(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())
