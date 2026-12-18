"""Ensemble of small MLP regressors (scikit-learn) for the hybrid PROSAIL retrieval.

Each member sees its own noise realisation of the simulated reflectance and its own
80% subset of the training simulations. The spread of the members is the
per-pixel uncertainty (*_sd); it reflects model and noise sensitivity on the
simulations, not error against field data.

Inputs: band reflectances plus cos(sun zenith). For EMIT the bands are standardised
and reduced with PCA before the MLP.
"""
from __future__ import annotations

import pickle
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from sklearn.decomposition import PCA
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

TARGETS = ["cab", "ccc", "cw", "lai"]


def features(refl: np.ndarray, tts_deg) -> np.ndarray:
    tts = np.broadcast_to(np.asarray(tts_deg, np.float32), refl.shape[:1])
    return np.column_stack([refl.astype(np.float32), np.cos(np.radians(tts)).astype(np.float32)])


@dataclass
class Ensemble:
    sensor: str
    bands: list
    members: list = field(default_factory=list)
    y_mean: np.ndarray | None = None
    y_std: np.ndarray | None = None
    y_lo: np.ndarray | None = None
    y_hi: np.ndarray | None = None
    info: dict = field(default_factory=dict)

    def fit(self, X_members: list[np.ndarray], Y: np.ndarray, hidden=(64, 64, 32), pca: int | None = None, seed: int = 0):
        self.y_mean, self.y_std = Y.mean(0), Y.std(0)
        self.y_lo, self.y_hi = Y.min(0), Y.max(0)
        Yz = (Y - self.y_mean) / self.y_std
        rng = np.random.default_rng(seed)
        times = []
        for k, X in enumerate(X_members):
            idx = rng.choice(len(X), int(0.8 * len(X)), replace=False)
            steps = [StandardScaler()] + ([PCA(n_components=pca, random_state=seed + k)] if pca else [])
            mlp = MLPRegressor(hidden_layer_sizes=hidden, activation="relu", alpha=1e-4, learning_rate_init=1e-3,
                               batch_size=256, max_iter=400, early_stopping=True, validation_fraction=0.1,
                               n_iter_no_change=20, random_state=seed + k)
            pipe = make_pipeline(*steps, mlp)
            t0 = time.perf_counter()
            pipe.fit(X[idx], Yz[idx])
            times.append(time.perf_counter() - t0)
            print(f"  member {k}: {mlp.n_iter_} epochs, {times[-1]:.1f} s, val R2 {mlp.best_validation_score_:.3f}", flush=True)
            self.members.append(pipe)
        self.info.update({"hidden": list(hidden), "pca_components": pca, "n_members": len(self.members),
                          "fit_seconds_per_member": [round(t, 1) for t in times]})
        return self

    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Ensemble mean and standard deviation, in physical units, clipped to the training range."""
        P = np.stack([m.predict(X) for m in self.members]) * self.y_std + self.y_mean
        P = np.clip(P, self.y_lo, self.y_hi)
        return P.mean(0), P.std(0)

    def save(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump(self, f)

    @staticmethod
    def load(path: Path) -> "Ensemble":
        with open(path, "rb") as f:
            return pickle.load(f)


def r2(y, p):
    y, p = np.asarray(y, float), np.asarray(p, float)
    return float(1 - np.sum((y - p) ** 2) / np.sum((y - y.mean()) ** 2))


def rmse(y, p):
    return float(np.sqrt(np.mean((np.asarray(y, float) - np.asarray(p, float)) ** 2)))
