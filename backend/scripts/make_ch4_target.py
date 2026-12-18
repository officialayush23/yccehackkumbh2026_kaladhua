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


def empirical(l1b: str, l2b: str, min_enh: float = 300.0, bg_ratio: int = 20) -> np.ndarray:
    import rasterio

    with h5netcdf.File(l1b, "r") as f:
        rad = f.variables["radiance"]
        wl = np.asarray(f.groups["sensor_band_parameters"].variables["wavelengths"][:])
        gx = np.asarray(f.groups["location"].variables["glt_x"][:], np.int32)
        gy = np.asarray(f.groups["location"].variables["glt_y"][:], np.int32)
        nrow, ncol, nb = rad.shape
        win = (wl >= 2100) & (wl <= 2500)
        bidx = np.where(win)[0]
        b0, b1 = int(bidx[0]), int(bidx[-1]) + 1
        swir = np.asarray(rad[:, :, b0:b1], dtype=np.float32)  # one read, ~0.5 GB
    with rasterio.open(l2b) as src:  # L2B enhancement lives on the GLT ortho grid
        enh_o = src.read(1).astype(np.float32)
    enh_o[enh_o <= -9000] = np.nan
    h, w = min(gx.shape[0], enh_o.shape[0]), min(gx.shape[1], enh_o.shape[1])
    gx, gy, enh_o = gx[:h, :w], gy[:h, :w], enh_o[:h, :w]
    enh = np.full((nrow, ncol), np.nan, np.float32)  # back to swath geometry
    v = (gx > 0) & (gy > 0) & np.isfinite(enh_o)
    enh[gy[v] - 1, gx[v] - 1] = enh_o[v]

    rows, cols = np.where(np.isfinite(enh) & np.all(swir > 0, axis=2))
    plume = enh[rows, cols] > min_enh
    rng = np.random.default_rng(0)
    bg = np.where(~plume)[0]
    sel = np.concatenate([np.where(plume)[0], rng.choice(bg, min(bg.size, bg_ratio * max(int(plume.sum()), 50)), replace=False)])
    rows, cols, y = rows[sel], cols[sel], enh[rows[sel], cols[sel]].astype(np.float64)
    logL = np.log(swir[rows, cols].astype(np.float64))
    # remove per-detector-column offsets (a_b(column)), then least-squares slope through origin
    for c in np.unique(cols):
        m = cols == c
        logL[m] -= logL[m].mean(0)
        y[m] -= y[m].mean()
    k = np.zeros(nb, np.float32)
    k[b0:b1] = ((y @ logL) / (y @ y)).astype(np.float32)
    print(f"fit on {int(plume.sum())} plume + {len(sel) - int(plume.sum())} background px; "
          f"deepest absorption {k.min():.3e} /ppm·m at {wl[int(np.argmin(k))]:.0f} nm")
    return k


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
