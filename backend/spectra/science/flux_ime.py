"""Methane source rate from a plume mask: integrated mass enhancement (IME).

Method: Varon et al. (2018), "Quantifying methane point sources from fine-scale satellite
observations of atmospheric methane plumes", Atmos. Meas. Tech. 11, 5673-5686,
doi:10.5194/amt-11-5673-2018. Equation numbers below refer to that paper.

  IME = sum_j dOmega_j * A_j                     (Eq. 7)  [kg], dOmega in kg m-2, A in m2
  L   = sqrt(A_M)                                 (Eq. 11) [m], A_M = plume mask area
  Q   = U_eff * IME / L                           (Eq. 8)  [kg s-1]
  U_eff = alpha1 * log(U10) + alpha2              (Eq. 12) [m s-1]

Coefficients (read from the paper, Sect. 5.2): alpha1 = 0.9-1.1, alpha2 = 0.6 m s-1, the range
on alpha1 being for 1 %-5 % instrument precision. They were fitted to WRF-LES plumes at
50 x 50 m2 pixels (GHGSat-like). The calibration in Varon et al. (2018) for the IME method is
LOGARITHMIC; the linear U_eff = a*U10 + b form belongs to the cross-sectional flux method in that
paper (its Fig. 7) and to later instrument-specific calibrations, so it is offered here only as
`ueff_linear` with caller-supplied coefficients. Caveats, all flagged in the outputs:
  * the paper writes "log" without stating the base; natural log is used here (assumption);
  * the fit was made for 50 m pixels and GHGSat noise, not for EMIT (60 m, noisier), so the
    coefficients are parameters, not facts about EMIT;
  * Eq. 12 goes to zero or below for U10 < exp(-alpha2/alpha1) ~ 0.55 m s-1; U_eff is floored.

Unit conversion: EMIT L2B CH4ENH is in ppm*m. 1 ppm*m is 1e-6 m of pure methane per m2 of
ground; at reference temperature T and pressure P that is 1e-6 * P/(R*T) mol m-2, i.e.
1e-6 * M_CH4 * P/(R*T) kg m-2. With T = 273.15 K and P = 101325 Pa this is 7.16e-7 kg m-2
per ppm*m. The reference state NASA uses for ppm*m is assumed, not verified; it is a parameter.

Uncertainty: wind (relative error on U10, default +-50 %, propagated through Eq. 12), the
alpha1 range, per-pixel retrieval noise (CH4UNCERT, assumed independent between pixels),
mask definition (the mask eroded and dilated by one pixel), and optionally the method error of
Varon et al. (2018) Table 1. Components are combined in quadrature as relative errors.

Wind: ERA5 10 m wind (u10, v10) from Microsoft Planetary Computer's `era5-pds` collection,
read straight from the Zarr store over HTTPS (keyless SAS token). That collection ends in
December 2020, so it does not cover EMIT (launched 2022). For later dates the same ERA5
reanalysis is read from the Open-Meteo archive API (keyless). Both are bilinear in space on the
0.25 degree ERA5 grid and linear in time between hourly fields.
"""
from __future__ import annotations

import json
import math
import struct
from datetime import datetime, timedelta, timezone

import numpy as np
from scipy import ndimage

ALGO_VERSION = "ch4-ime-0.1"

M_CH4 = 0.01604        # kg mol-1
R_GAS = 8.314462618    # J mol-1 K-1
T_REF = 273.15         # K
P_REF = 101325.0       # Pa

# Varon et al. (2018) Eq. 12, Sect. 5.2
VARON2018_ALPHA1 = 1.0             # m s-1, middle of the published 0.9-1.1 range
VARON2018_ALPHA1_RANGE = (0.9, 1.1)
VARON2018_ALPHA2 = 0.6             # m s-1
UEFF_FLOOR = 0.1                   # m s-1, guard for U10 below ~0.55 m s-1 where Eq. 12 is <= 0
# Varon et al. (2018) Table 1, IME row, 5 % instrument precision: 0.17 t h-1 + 12 %
VARON2018_METHOD_ERROR_5PCT = (170.0, 0.12)  # (kg h-1, relative)


# ---------------------------------------------------------------- units, IME, effective wind

def ppmm_to_kg_m2(t_k: float = T_REF, p_pa: float = P_REF) -> float:
    """kg m-2 of CH4 per 1 ppm*m of enhancement, at reference temperature and pressure."""
    return 1e-6 * M_CH4 * p_pa / (R_GAS * t_k)


def pixel_area_m2(transform, shape: tuple[int, int], crs=None) -> np.ndarray:
    """Area of every pixel in m2. Geographic grids (EPSG:4326, as EMIT L2B) use the WGS84
    ellipsoid; projected grids use |a*e| of the affine transform."""
    h, w = shape
    geographic = crs is None or getattr(crs, "is_geographic", False) or str(crs).upper() in ("EPSG:4326", "OGC:CRS84")
    if not geographic:
        return np.full(shape, abs(transform.a * transform.e), np.float64)
    from pyproj import Geod

    g = Geod(ellps="WGS84")
    lat = (transform.f + (np.arange(h) + 0.5) * transform.e).tolist()
    z, sx, half = [0.0] * h, [abs(transform.a)] * h, abs(transform.e) / 2
    dx = np.array(g.inv(z, lat, sx, lat)[2], float)
    dy = np.array(g.inv(z, [la - half for la in lat], z, [la + half for la in lat])[2], float)
    return np.repeat((dx * dy)[:, None], w, axis=1)


def ime_kg(enh_ppmm: np.ndarray, mask: np.ndarray, area_m2: np.ndarray | float, kg_per_ppmm: float | None = None) -> float:
    """Integrated mass enhancement (Eq. 7) over the mask. Non-finite pixels count as 0."""
    k = ppmm_to_kg_m2() if kg_per_ppmm is None else kg_per_ppmm
    e = np.where(mask & np.isfinite(enh_ppmm), enh_ppmm, 0.0)
    return float(np.sum(e * np.broadcast_to(area_m2, e.shape)) * k)


def plume_length_m(mask: np.ndarray, area_m2: np.ndarray | float) -> float:
    """L = sqrt(mask area) (Eq. 11)."""
    return float(math.sqrt(np.sum(np.where(mask, np.broadcast_to(area_m2, mask.shape), 0.0))))


def ueff_varon2018(u10, alpha1: float = VARON2018_ALPHA1, alpha2: float = VARON2018_ALPHA2, floor: float = UEFF_FLOOR):
    """Effective wind speed for the IME method, Varon et al. (2018) Eq. 12 (natural log assumed)."""
    u = np.maximum(np.asarray(u10, dtype=float), 1e-6)
    return np.maximum(alpha1 * np.log(u) + alpha2, floor)


def ueff_linear(u10, a: float, b: float, floor: float = UEFF_FLOOR):
    """U_eff = a*U10 + b for instrument-specific linear calibrations. No defaults on purpose:
    the caller must name the calibration and its source."""
    return np.maximum(a * np.asarray(u10, dtype=float) + b, floor)


def ime_flux(enh_ppmm: np.ndarray, mask: np.ndarray, area_m2: np.ndarray | float, u10: float,
             u10_rel_err: float = 0.5, uncert_ppmm: np.ndarray | None = None,
             alpha1: float = VARON2018_ALPHA1, alpha1_range: tuple[float, float] | None = VARON2018_ALPHA1_RANGE,
             alpha2: float = VARON2018_ALPHA2, kg_per_ppmm: float | None = None, mask_px: int = 1,
             method_error: tuple[float, float] | None = VARON2018_METHOD_ERROR_5PCT) -> dict:
    """Source rate Q (kg h-1) of one plume with an uncertainty budget.

    enh_ppmm: enhancement in ppm*m; mask: plume pixels; area_m2: pixel areas (array or scalar);
    u10: 10 m wind speed at the source, m s-1; u10_rel_err: relative 1-sigma error on u10;
    uncert_ppmm: per-pixel 1-sigma retrieval error (EMIT CH4UNCERT), optional.
    """
    mask = np.asarray(mask, bool)
    if not mask.any():
        raise ValueError("empty plume mask")
    if not (u10 > 0):
        raise ValueError(f"u10 must be > 0 m/s, got {u10}")
    k = ppmm_to_kg_m2() if kg_per_ppmm is None else kg_per_ppmm
    area = np.broadcast_to(np.asarray(area_m2, float), mask.shape)

    def q_of(m, a1=alpha1, u=u10):
        ime = ime_kg(enh_ppmm, m, area, k)
        L = plume_length_m(m, area)
        return float(ueff_varon2018(u, a1, alpha2)) * ime / L * 3600.0, ime, L

    q, ime, L = q_of(mask)
    ueff = float(ueff_varon2018(u10, alpha1, alpha2))
    floored = bool(alpha1 * math.log(max(u10, 1e-6)) + alpha2 < UEFF_FLOOR)
    rel = {}
    # wind: dUeff/dU10 = alpha1/U10, so sigma_Ueff = alpha1 * rel_err (when not floored)
    rel["wind"] = 0.0 if floored else alpha1 * u10_rel_err / ueff
    if alpha1_range:
        qs = [q_of(mask, a1)[0] for a1 in alpha1_range]
        rel["alpha1_range"] = (max(qs) - min(qs)) / 2 / abs(q) if q else float("nan")
    if uncert_ppmm is not None:
        s = np.where(mask & np.isfinite(uncert_ppmm), uncert_ppmm, 0.0) * area * k
        rel["retrieval_noise"] = float(np.sqrt(np.sum(s ** 2))) / abs(ime) if ime else float("nan")
    if mask_px:
        ero = ndimage.binary_erosion(mask, iterations=mask_px)
        dil = ndimage.binary_dilation(mask, iterations=mask_px)
        qs = [q_of(m)[0] for m in (ero, dil) if m.any()]
        rel["mask"] = max(abs(x - q) for x in qs) / abs(q) if qs and q else float("nan")
    sigma = abs(q) * math.sqrt(sum(v ** 2 for v in rel.values() if np.isfinite(v)))
    if method_error:
        sigma = math.sqrt(sigma ** 2 + (method_error[0] + method_error[1] * abs(q)) ** 2)
    return {
        "algo_version": ALGO_VERSION,
        "q_kg_h": q, "sigma_kg_h": sigma, "ime_kg": ime, "l_m": L,
        "u10_m_s": float(u10), "ueff_m_s": ueff, "ueff_floored": floored,
        "relative_errors": rel, "method_error_kg_h_plus_rel": method_error,
        "pixels": int(mask.sum()), "kg_m2_per_ppmm": k,
        "calibration": {"form": "Ueff = alpha1*ln(U10) + alpha2", "alpha1": alpha1, "alpha2": alpha2,
                        "source": "Varon et al. 2018 AMT Eq. 12 (50 m pixels, GHGSat-like noise); log base assumed natural"},
    }


# ---------------------------------------------------------------- ERA5 10 m wind

PC_STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
OPEN_METEO = "https://archive-api.open-meteo.com/v1/archive"
ERA5_RES = 0.25  # degrees; grid lat 90 -> -90 (721), lon 0 -> 359.75 (1440), checked on the store


class Era5Unavailable(RuntimeError):
    pass


def _utc(when: datetime) -> datetime:
    return when.replace(tzinfo=timezone.utc) if when.tzinfo is None else when.astimezone(timezone.utc)


def _blosc_decode(buf: bytes) -> bytes:
    """Minimal Blosc-1 decoder (zstd codec, no/byte/bit shuffle), enough for the era5-pds Zarr
    chunks, so the engine needs neither zarr nor numcodecs. Checked against numcodecs."""
    import zstandard

    version, _, flags, typesize = buf[0], buf[1], buf[2], buf[3]
    nbytes, blocksize, _cbytes = struct.unpack_from("<iii", buf, 4)
    if flags & 0x02:                                  # stored without compression
        return bytes(buf[16:16 + nbytes])
    if flags >> 5 != 4:
        raise ValueError(f"blosc codec {flags >> 5} not supported (only zstd)")
    nblocks = -(-nbytes // blocksize)
    leftover = nbytes % blocksize
    bstarts = struct.unpack_from(f"<{nblocks}i", buf, 16)
    dz = zstandard.ZstdDecompressor()
    out = bytearray()
    for j, start in enumerate(bstarts):
        last_short = j == nblocks - 1 and leftover
        bsize = leftover if last_short else blocksize
        nsplits = typesize if (not flags & 0x10 and not last_short and bsize % typesize == 0) else 1
        each = bsize // nsplits
        pos, parts = start, []
        for _ in range(nsplits):
            cs = struct.unpack_from("<i", buf, pos)[0]
            pos += 4
            seg = bytes(buf[pos:pos + cs])
            parts.append(seg if cs == each else dz.decompress(seg, max_output_size=each))
            pos += cs
        block = np.frombuffer(b"".join(parts), np.uint8)
        n = bsize // typesize
        if flags & 0x04 and typesize > 0:              # bit shuffle
            m = n - n % 8
            if version <= 2 and n % 8:
                m = 0                                  # Blosc format 2 leaves such blocks unshuffled
            if m:
                bits = np.unpackbits(block[:m * typesize].reshape(typesize * 8, m // 8), axis=1, bitorder="little")
                body = np.packbits(bits.reshape(typesize, 8, m).transpose(2, 0, 1), axis=2, bitorder="little").ravel()
                block = np.concatenate([body, block[m * typesize:]])
        elif flags & 0x01 and typesize > 1:            # byte shuffle
            body = block[:n * typesize].reshape(typesize, n).T.ravel()
            block = np.concatenate([body, block[n * typesize:]])
        out += block.tobytes()
    return bytes(out)


class _PcEra5:
    """Reads single grid points from the era5-pds Zarr stores, caching chunks per process."""

    VARS = {"u10": "eastward_wind_at_10_metres", "v10": "northward_wind_at_10_metres"}

    def __init__(self, timeout: int = 600):
        self.timeout = timeout
        self.items: dict[str, dict] = {}
        self.chunks: dict[str, np.ndarray] = {}

    def _month(self, t: datetime) -> dict:
        key = t.strftime("%Y-%m")
        if key in self.items:
            return self.items[key]
        import planetary_computer as pc
        import requests

        r = requests.post(f"{PC_STAC}/search", timeout=60, json={
            "collections": ["era5-pds"], "datetime": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "query": {"era5:kind": {"eq": "an"}}, "limit": 5})
        r.raise_for_status()
        feats = r.json().get("features", [])
        if not feats:
            raise Era5Unavailable(f"era5-pds on Planetary Computer has no item for {key} (the collection ends in 2020-12)")
        item = feats[0]
        stores = {}
        for short, var in self.VARS.items():
            a = item["assets"][var]
            account = a["xarray:open_kwargs"]["storage_options"]["account_name"]
            container, path = a["href"].split("://", 1)[1].split("/", 1)
            token = pc.sas.get_token(account, container).token
            url = f"https://{account}.blob.core.windows.net/{container}/{path}"
            meta = requests.get(f"{url}/.zmetadata?{token}", timeout=60)
            meta.raise_for_status()
            za = meta.json()["metadata"][f"{var}/.zarray"]
            month0 = t.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            nxt = (month0 + timedelta(days=32)).replace(day=1)
            hours = int((nxt - month0).total_seconds() // 3600)
            if za["shape"] != [hours, 721, 1440] or za["dtype"] != "<f4" or za["compressor"]["id"] != "blosc":
                raise Era5Unavailable(f"unexpected era5-pds layout for {var} {key}: {za['shape']} {za['dtype']} {za['compressor']}")
            stores[short] = {"url": url, "token": token, "var": var, "chunks": za["chunks"], "month0": month0}
        self.items[key] = {"id": item["id"], "stores": stores}
        return self.items[key]

    def _value(self, short: str, t: datetime, i: int, j: int) -> float:
        import requests

        st = self._month(t)["stores"][short]
        ti = int((t - st["month0"]).total_seconds() // 3600)
        ct, ci, cj = st["chunks"]
        key = f"{st['url']}/{ti // ct}.{i // ci}.{j // cj}"
        if key not in self.chunks:
            r = requests.get(f"{st['url']}/{st['var']}/{ti // ct}.{i // ci}.{j // cj}?{st['token']}", timeout=self.timeout)
            r.raise_for_status()
            self.chunks[key] = np.frombuffer(_blosc_decode(r.content), "<f4").reshape(ct, ci, cj)
        return float(self.chunks[key][ti % ct, i % ci, j % cj])

    def wind(self, lat: float, lon: float, when: datetime) -> dict:
        t = _utc(when)
        t0 = t.replace(minute=0, second=0, microsecond=0)
        wt = (t - t0).total_seconds() / 3600.0
        fi, fj = (90.0 - lat) / ERA5_RES, (lon % 360.0) / ERA5_RES
        i0, j0 = min(int(math.floor(fi)), 719), int(math.floor(fj))
        di, dj = fi - i0, fj - j0
        hours = [t0, t0 + timedelta(hours=1)] if wt > 0 else [t0]
        out = {}
        for short in self.VARS:
            vals = []
            for tt in hours:
                v = 0.0
                for ii, jj, w in ((i0, j0, (1 - di) * (1 - dj)), (i0 + 1, j0, di * (1 - dj)),
                                  (i0, j0 + 1, (1 - di) * dj), (i0 + 1, j0 + 1, di * dj)):
                    if w:
                        v += w * self._value(short, tt, ii, jj % 1440)
                vals.append(v)
            out[short] = vals[0] if len(vals) == 1 else (1 - wt) * vals[0] + wt * vals[1]
        items = sorted({self._month(tt)["id"] for tt in hours})
        return {**out, "speed_m_s": math.hypot(out["u10"], out["v10"]), "source": "planetary_computer:era5-pds",
                "items": items, "interpolation": "bilinear on 0.25 deg grid, linear in time"}


_PC = _PcEra5()


def era5_wind_planetary_computer(lat: float, lon: float, when: datetime) -> dict:
    """ERA5 10 m wind from Planetary Computer era5-pds (analysis fields). Raises Era5Unavailable
    after 2020-12. Each new chunk is ~8 MB per variable."""
    return _PC.wind(lat, lon, when)


def era5_wind_open_meteo(lat: float, lon: float, when: datetime, timeout: int = 60) -> dict:
    """ERA5 10 m wind from the Open-Meteo historical archive (models=era5), the same 0.25 deg
    reanalysis, for dates that Planetary Computer does not hold. Requests the four surrounding
    grid nodes and interpolates like the Planetary Computer path."""
    import requests

    t = _utc(when)
    t0 = t.replace(minute=0, second=0, microsecond=0)
    t1 = t0 + timedelta(hours=1)
    wt = (t - t0).total_seconds() / 3600.0
    la0 = math.floor(lat / ERA5_RES) * ERA5_RES
    lo0 = math.floor(lon / ERA5_RES) * ERA5_RES
    nodes = [(la0, lo0), (la0 + ERA5_RES, lo0), (la0, lo0 + ERA5_RES), (la0 + ERA5_RES, lo0 + ERA5_RES)]
    r = requests.get(OPEN_METEO, timeout=timeout, params={
        "latitude": ",".join(f"{a:.2f}" for a, _ in nodes), "longitude": ",".join(f"{b:.2f}" for _, b in nodes),
        "start_date": t0.strftime("%Y-%m-%d"), "end_date": t1.strftime("%Y-%m-%d"),
        "hourly": "wind_u_component_10m,wind_v_component_10m", "models": "era5",
        "wind_speed_unit": "ms", "timezone": "GMT"})
    r.raise_for_status()
    js = r.json()
    js = js if isinstance(js, list) else [js]
    di, dj = (lat - la0) / ERA5_RES, (lon - lo0) / ERA5_RES
    weights = [(1 - di) * (1 - dj), di * (1 - dj), (1 - di) * dj, di * dj]
    out = {}
    for short, var in (("u10", "wind_u_component_10m"), ("v10", "wind_v_component_10m")):
        acc = 0.0
        for w, node in zip(weights, js):
            times = node["hourly"]["time"]
            vals = node["hourly"][var]
            a = vals[times.index(t0.strftime("%Y-%m-%dT%H:00"))]
            b = vals[times.index(t1.strftime("%Y-%m-%dT%H:00"))] if wt > 0 else a
            if a is None or b is None:
                raise Era5Unavailable(f"Open-Meteo ERA5 has no {var} for {t0:%Y-%m-%d %H}:00 UTC yet")
            acc += w * ((1 - wt) * a + wt * b)
        out[short] = acc
    return {**out, "speed_m_s": math.hypot(out["u10"], out["v10"]), "source": "open-meteo:archive era5",
            "nodes": [(n["latitude"], n["longitude"]) for n in js],
            "interpolation": "bilinear on 0.25 deg grid, linear in time"}


def era5_wind(lat: float, lon: float, when: datetime) -> dict:
    """Planetary Computer first; Open-Meteo's ERA5 archive when PC has no data for the date."""
    try:
        return era5_wind_planetary_computer(lat, lon, when)
    except Era5Unavailable as e:
        out = era5_wind_open_meteo(lat, lon, when)
        out["note"] = str(e)
        return out


if __name__ == "__main__":  # python -m spectra.science.flux_ime LAT LON ISO_TIME
    import sys

    lat_, lon_, iso = float(sys.argv[1]), float(sys.argv[2]), sys.argv[3]
    print(json.dumps(era5_wind(lat_, lon_, datetime.fromisoformat(iso.replace("Z", "+00:00"))), indent=1))
