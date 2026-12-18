"""Build the CH4 unit-absorption target k (per ppm·m) for the matched filter.

Two routes, both from real data and tools, never a hand-made curve:

1. --from-marshsi   use the absorption tables shipped with marshsi/mag1c
                    (pip install "marshsi[mag1c]"), convolved to EMIT bands.

2. --empirical      fit k from a CALIBRATION EMIT granule that has both L1B radiance
                    and NASA's L2B CH4 enhancement on the same swath:
                        ln L_b(x) = a_b(column) + k_b * ΔXCH4(x)
                    Beer-Lambert in the optically thin limit; per-column intercepts
                    absorb detector-column striping. The calibration granule must NOT
                    be one of the evaluation granules, or the IoU/F1 would be circular.

  python -m scripts.make_ch4_target --empirical --l1b EMIT_L1B_RAD_A.nc --l2b EMIT_L2B_CH4ENH_A.tif
"""
import argparse

import h5netcdf
import numpy as np

from spectra.config import settings


def empirical(l1b: str, l2b: str, min_enh: float = 300.0) -> np.ndarray:
    import rasterio

    with h5netcdf.File(l1b, "r") as f:
        rad = f.variables["radiance"]
        wl = np.asarray(f.groups["sensor_band_parameters"].variables["wavelengths"][:])
        gx = np.asarray(f.groups["location"].variables["glt_x"][:], np.int32)
        gy = np.asarray(f.groups["location"].variables["glt_y"][:], np.int32)
        with rasterio.open(l2b) as src:  # L2B is on the orthorectified GLT grid
            enh_o = src.read(1).astype(np.float32)
            enh_o[enh_o < -9000] = np.nan
        # carry enhancement back to swath geometry via the GLT
        nrow, ncol, nb = rad.shape
        enh = np.full((nrow, ncol), np.nan, np.float32)
        v = (gx > 0) & (gy > 0) & np.isfinite(enh_o[: gx.shape[0], : gx.shape[1]])
        enh[gy[v] - 1, gx[v] - 1] = enh_o[: gx.shape[0], : gx.shape[1]][v]

        win = (wl >= 2100) & (wl <= 2500)
        k = np.zeros(nb, np.float64)
        bidx = np.where(win)[0]
        # use plume pixels plus an equal number of background pixels per column block
        rows, cols = np.where(np.isfinite(enh))
        plume = enh[rows, cols] > min_enh
        rng = np.random.default_rng(0)
        bg = np.where(~plume)[0]
        sel = np.concatenate([np.where(plume)[0], rng.choice(bg, min(bg.size, 20 * max(plume.sum(), 1)), replace=False)])
        rows, cols = rows[sel], cols[sel]
        y = enh[rows, cols].astype(np.float64)
        order = np.argsort(rows)
        rows, cols, y = rows[order], cols[order], y[order]
        L = np.stack([np.asarray(rad[int(r), int(c), bidx[0]:bidx[-1] + 1]) for r, c in zip(rows, cols)]).astype(np.float64)
    logL = np.log(np.clip(L, 1e-6, None))
    # demean per detector column (removes a_b(column)), then slope through origin
    for c in np.unique(cols):
        m = cols == c
        logL[m] -= logL[m].mean(0)
        y_c = y[m] - y[m].mean()
        y[m] = y_c
    k[bidx] = (y @ logL) / (y @ y)
    print(f"fit on {plume.sum()} plume + {len(y) - plume.sum()} background pixels; min k = {k.min():.3e} at {wl[k.argmin()]:.0f} nm")
    return k.astype(np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--empirical", action="store_true")
    ap.add_argument("--from-marshsi", action="store_true")
    ap.add_argument("--l1b")
    ap.add_argument("--l2b")
    a = ap.parse_args()
    if a.empirical:
        k = empirical(a.l1b, a.l2b)
    elif a.from_marshsi:
        raise SystemExit("install marshsi[mag1c] and export its EMIT absorption spectrum to data/ch4_unit_absorption.npy")
    else:
        raise SystemExit("choose --empirical or --from-marshsi")
    out = settings.spectra_data_dir / "ch4_unit_absorption.npy"
    np.save(out, k)
    print("saved", out)


if __name__ == "__main__":
    main()
