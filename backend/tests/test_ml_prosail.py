import pytest

pytest.importorskip("sklearn")  # model tests run in backend\.venv-ml

"""PROSAIL sampling, simulation and the ensemble regressor on tiny data (seconds, no saved models)."""
import numpy as np

from ml import prosail_sim
from ml.regress import TARGETS, Ensemble, features, r2


def test_sample_inside_ranges():
    p = prosail_sim.sample(200, seed=1)
    for k, (lo, hi, _) in prosail_sim.RANGES.items():
        assert p[k].shape == (200,)
        assert p[k].min() >= lo and p[k].max() <= hi


def test_targets_ccc_is_cab_times_lai_in_g_per_m2():
    t = prosail_sim.targets({"cab": np.array([40.0]), "lai": np.array([3.0]), "cw": np.array([0.01])})
    np.testing.assert_allclose(t["ccc"], [1.2])
    assert set(t) == set(TARGETS)


def test_noise_is_clipped_and_reproducible():
    r = np.full((10, 5), 0.2, np.float32)
    a, b = prosail_sim.add_noise(r, seed=3), prosail_sim.add_noise(r, seed=3)
    np.testing.assert_array_equal(a, b)
    assert a.min() > 0 and a.max() <= 1 and not np.allclose(a, r)


def test_simulate_shape_and_red_edge():
    p = prosail_sim.sample(3, seed=2)
    s = prosail_sim.simulate(p, log_every=0)
    assert s.shape == (3, 2101) and np.isfinite(s).all()
    assert (s[:, 865 - 400] > s[:, 670 - 400]).all()  # NIR above red for any green canopy


def test_ensemble_fit_predict_and_clip():
    rng = np.random.default_rng(0)
    X = rng.random((600, 3)).astype(np.float32)
    Y = np.column_stack([X[:, 0] * 50, X[:, 1] * 2, X[:, 2] * 0.03, X[:, 0] * 5 + 1])
    Xs = [features(X + rng.normal(0, 0.01, X.shape), 40.0) for _ in range(2)]
    ens = Ensemble("test", ["a", "b", "c"]).fit(Xs, Y, hidden=(16,), seed=0)
    mu, sd = ens.predict(features(X, 40.0))
    assert mu.shape == (600, 4) and sd.shape == (600, 4) and (sd >= 0).all()
    assert (mu >= Y.min(0) - 1e-6).all() and (mu <= Y.max(0) + 1e-6).all()
    assert r2(Y[:, 0], mu[:, 0]) > 0.8
