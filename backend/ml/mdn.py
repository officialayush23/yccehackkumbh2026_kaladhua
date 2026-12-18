"""Pretrained Mixture Density Network (MDN) for water quality from Sentinel-2 MSI.

Package: https://github.com/BrandonSmithJ/MDN (v2.0.1), installed with --no-deps
into backend/.venv-ml because its pinned requirements (TensorFlow 2.5, numpy 1.19)
have no wheels for Python 3.10/3.11 on Windows. It runs on TensorFlow 2.15 with two
compatibility fixes applied here at import time, without editing the package:
  1. the saved config.pkl files reference tensorflow.python.training.tracking, which
     moved to tensorflow.python.trackable in later TensorFlow releases;
  2. the checkpoints were written with the legacy Keras Adam optimizer, so the model
     is built with tf.keras.optimizers.legacy.Adam.

Weights: the two MSI archives that ship with the package are unpacked into
backend/data/models/mdn/Weights/MSI/<uid>/:
  ba787bde...  product "chl"            (Pahlevan et al. 2020, 10 bagged rounds)
  1b79098d...  product "chl,tss,cdom"  (joint chl-a / TSS / a_cdom(440) model)
Inputs: Rrs (1/sr) at 443, 490, 560, 665, 705, 740, 783 nm = Sentinel-2 B01-B07.
"""
from __future__ import annotations

import sys
import types
import zipfile
from pathlib import Path

import numpy as np

from .scenes import DATA

MSI_BANDS = ["B01", "B02", "B03", "B04", "B05", "B06", "B07"]
MSI_WAVELENGTHS = [443, 490, 560, 665, 705, 740, 783]
CHL_UID = "ba787bde5d438867015b2cc5721e2f2a8cb7cf045f558ac13d40c0e78854738a"
MULTI_UID = "1b79098defa9693eb03ac734467c3854cf4fb81ce3d1a96b9bf0f511f1c997b1"
WEIGHTS = DATA / "models" / "mdn" / "Weights"


def rho_to_rrs(rho: np.ndarray) -> np.ndarray:
    """Sentinel-2 L2A surface reflectance to remote-sensing reflectance, Rrs = rho / pi (1/sr).

    Assumes a Lambertian water-leaving signal and skips sun-glint, sky-glint and
    adjacency corrections, which Sen2Cor does not do for water.
    """
    return np.asarray(rho, np.float32) / np.float32(np.pi)


def _patch_tensorflow():
    import tensorflow as tf
    import tensorflow.python.trackable.base as trackable_base

    if "tensorflow.python.training.tracking.base" not in sys.modules:
        pkg = types.ModuleType("tensorflow.python.training.tracking")
        pkg.base = trackable_base
        sys.modules["tensorflow.python.training.tracking"] = pkg
        sys.modules["tensorflow.python.training.tracking.base"] = trackable_base
    tf.keras.optimizers.Adam = tf.keras.optimizers.legacy.Adam


def ensure_weights() -> Path:
    """Unpack the MSI weight archives shipped inside the installed MDN package."""
    import MDN  # noqa: F401  (import only to locate the package)

    src = Path(sys.modules["MDN"].__file__).parent / "Weights" / "MSI"
    for uid in (CHL_UID, MULTI_UID):
        dst = WEIGHTS / "MSI" / uid
        if (dst / "Round_0" / "checkpoint.index").exists():
            continue
        z = zipfile.ZipFile(src / f"{uid}.zip")
        for name in z.namelist():
            rel = name[len(uid) + 1:] if name.startswith(uid + "/") else name  # one archive has no top folder
            if not rel or rel.endswith("/"):
                continue
            p = dst / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(z.read(name))
    return WEIGHTS


_loaded = False


def _setup():
    global _loaded
    if not _loaded:
        import logging
        import os

        os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
        logging.getLogger("tensorflow").setLevel(logging.ERROR)
        _patch_tensorflow()
        ensure_weights()
        _loaded = True


def predict_rounds(rrs: np.ndarray, product: str = "chl") -> tuple[np.ndarray, dict]:
    """rrs (n, 7) in 1/sr -> (rounds, n, k) estimates of every bagged round, and the output slices."""
    _setup()
    from MDN.parameters import get_args
    from MDN.product_estimation import get_estimates

    kw = {"sensor": "MSI", "model_loc": str(WEIGHTS), "silent": True, "verbose": False}
    if product == "chl":
        kw.update(product="chl", model_uid=CHL_UID)
    else:
        kw.update(product="chl,tss,cdom", model_uid=MULTI_UID)
    args = get_args(kw, use_cmdline=False)
    preds, slices = get_estimates(args, x_test=np.asarray(rrs, np.float32))
    return np.asarray(preds, np.float32), slices


def predict(rrs: np.ndarray, product: str = "chl") -> dict:
    """Median over bagged rounds (the package's own estimate) and the log10 spread between rounds."""
    P, slices = predict_rounds(rrs, product)
    out = {}
    for name, sl in slices.items():
        v = P[:, :, sl].squeeze(-1)
        with np.errstate(invalid="ignore", divide="ignore"):
            lg = np.log10(np.clip(v, 1e-6, None))
        out[name] = np.median(v, 0)
        out[f"{name}_log10_sd"] = lg.std(0)
    return out
