"""Read-modify-write of backend/data/ml_eval.json, one section per script."""
from __future__ import annotations

import datetime as dt
import json
import math

import numpy as np

from . import ML_VERSION
from .scenes import DATA

EVAL_PATH = DATA / "ml_eval.json"


def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, np.ndarray):
        return _clean(o.tolist())
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if not math.isfinite(f) else round(f, 6)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def update(section: str, payload: dict) -> None:
    doc = json.loads(EVAL_PATH.read_text()) if EVAL_PATH.exists() else {}
    doc["ml_version"] = ML_VERSION
    doc["updated"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    doc[section] = _clean(payload)
    EVAL_PATH.write_text(json.dumps(doc, indent=1))


def read() -> dict:
    return json.loads(EVAL_PATH.read_text()) if EVAL_PATH.exists() else {}
