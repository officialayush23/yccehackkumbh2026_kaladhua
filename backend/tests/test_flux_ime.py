"""IME flux (Varon et al. 2018): units, plume size, effective wind, round trip, uncertainty,
and the Blosc decoder used to read ERA5 Zarr chunks. Network tests run only with
SPECTRA_NETWORK_TESTS=1 (they download ~16 MB from Planetary Computer)."""
import math
import os
from datetime import datetime, timezone

import numpy as np
import pytest
from rasterio.crs import CRS
from rasterio.transform import Affine

from spectra.science import flux_ime as f

# Blosc frames written by numcodecs 0.16.6: Blosc(cname="zstd", clevel=3, shuffle=..., blocksize=512)
# of np.linspace(-5, 5, 300, dtype="<f4") (1200 bytes = 2 full blocks + a 176-byte leftover block).
BITSHUFFLE_FRAME = (
    "02019404b004000000020000f503000073020000d00000001c000000b0000000baf56340b0196640a53d68409b616a4091856c40"
    "86a96e407ccd704072f17240681575405d397740535d794049817b403fa57d4034c97f4095f68040900882408b1a8340862c8440"
    "803e85407b50864076628740717488406c86894067988a4062aa8b405cbc8c4057ce8d4052e08e404df28f404804914043169240"
    "3e289340393a9440334c95402e5e964029709740248298401f9499401aa69a4015b89b400fca9c400adc9d4005ee9e400000a040"
    "9f01000028b52ffd600001ad0c00941654be04d2a752359bc94cc2e1f170783c6695f8916a360387c7c3954aa55aad560726f244"
    "060e5f2a956ab1d96c369bcdad476b2d5eab35994c26db92b6a42d69b6d203bcd466a32d694bb649926d9b24121bf1888db4659b"
    "24d972388ee3781ca4b669d95692ec781cc7f1077ee007fc47db0cb32d8e13f8033f0c00fe1f00fcf8e36676fc81ff0700ffffff"
    "010000fc808304121c800f00ffffff037f7cfbede37f000000ff575580ffffff1f00a0aaaa5565665580ff1fa0aa3a3333668687"
    "4c55fca32a33c3c3c387af52ad52ad52bc4cf128d3c3a356a964369b56bc64d2a356399bcd643a1c0e87c7e332299c43c964c2e3"
    "f1783ce00ff807fc0e9b0e970d87f303fe806b55a5aa52557e87951aee07ac5655aab299c9cc6466ab80ff1f50adca646633c3e1"
    "f1f0787899aa035c95c90c8787c303fe01ff807f87190d8b190e0300feff0080808794121ef00f00f8ff03ff807f6ce31f00f000"
    "7f009c03e0ffff03fcffff3f001100381f2d64001b0c1cc0bd009ccedce07ea37830af458cb4006913113b9b182028080a170033"
    "c144037e01000028b52ffd600001a50b0074145aad52a987c3e3e1f07838243399cdaa6c369b8d52a956ab552a953a3c1e0eccda"
    "92b6e464329bcd66b3d968954aa50f6cdb24892d69495bd296b44d2693c95a701cc7f1b64d926d9b24d9266d495b6c801ff8c138"
    "8ee3711cc7e1b449926dda00e0ff013ff0037ee007fe930000003ec0ff0380ff0700c30ffc811c000000c0ffff030000f8ffff0f"
    "00fe1faaaaaa2a0000fcff0f00001f666666a6aafe0f0000e01e1e1e5e66aa5a55550054ab542b1e66c6cccc553299cda654ab1f"
    "3e3c3ccc0e87c3613299cd663299cdaa54a9563cfe803fe0f1783c1e0e87c365329bcda954d5aaca0ff803fe017fc0e3f1783c64"
    "32b3995955adaa5455aa6a1df007fc1c0e8f87c7cc6466323399d954a5aa5603fe807fc0c3e3e1f1f07838cc6c663255fe7f00c0"
    "3fe01ff00ff8073c1c1e0e33011f00f0ff0700fc03fe010f00fcff01003f000003ff122060021558f4b460f698113d11e013403b"
    "742170b0d650a710c6c7eda971fa9d8cfe819a138ab26a90a3"
)
BYTESHUFFLE_FRAME = (
    "02019104b004000000020000f90300001c00000050020000b60100009601000028b52ffd600001650c00241800050a0f151a1f24"
    "292e33393e43484d52575c62676c71767b80868b9095343f49535d68727c86919ba5b0bac4ced9e3edf7020c16212b353f4a545e"
    "68737d87929ca6b0bbc5cfd9e4eef8030d17212c36404a555f69747e8892394e62778ca0b5c9def2071b3044596e8297abc0d4e9"
    "fd12273b5064798d446d96bfe8113a6300eedccab8a69482705e4c3a281604f2e0cebcaa98867462503e2c1a08f6c9a5815d3915"
    "f1cda985613d19f5d1ad8965411dfad6b28e6a4622fedab6926e4a2602deba96724e2a06e2be9a77532f0be7c39f7b57330febc7"
    "a37fb76f27df974f07bf772fe8a05810c88038f0a86018d08841f9b16921d991930373e353c434a4a09e9d9c9b9a999897969594"
    "9392918f8e8d8c8b8a8988878685848382807f7d7b79777572706e6c6a686663615f5d5b59575452504e4c4a484543413f3d3b39"
    "373432302e2c2a282523211f1d1b19161412100e0c0a07050301fefaf6f1ede9e5e0dcd8d3cfcbc7c2bebab5b1ada9a4a09c9793"
    "8f8b86827c746b625a514940c0bf0200c02304da04a69600000028b52ffd20b06d04005408bab0a59b91867c72685d53493f3495"
    "908b86807b76716c67625c57524d48433e39332e29241f1a150f0a0500f5193d6185a9cdf115395d81a5c9f6081a2c3e50627486"
    "98aabccee0f20416283a4c5e708294a6b8cadcee006366686a6c6e70727577797b7d7f8082838485868788898a8b8c8d8e8f9192"
    "939495969798999a9b9c9d9ea0400100054c2005a501000028b52ffd600001dd0c00d4188cb6df08315a8358aafd4fa1f34598d3"
    "781c81ca266e6e26ca811c78d39845f3a14ffdaa58835a3108dfb68c633a11e8bf966d448d7964503b2712fde9d4c0ab97826e59"
    "44301b07f2dec9b5a08c77624e3992887e74695f554a40362c21170d03f8eee4d9cfc5bbb0a69c92877d73685e544a3f352b2116"
    "0c02f7ede3d9cec41484f465d545b54b2b0becccac8d6d9b5c1dbb3c7cfdfd7c3cbb1d5c9b6d8dacccec0b2b4bb545d565f48414"
    "a434c453e373039391d92169b1f94188d01860a8f03880c81058a0e82f77bf074f97df276fb77fa3c7eb0f33577b9fc3e70b2f53"
    "779abee2062a4e7296bade02264a6e92b6dafe22466a8eb2d6fa1d416589add1382f261e150d04f8e7d6c4b3a291805e3c1aefab"
    "4d88884dabef1a3c5e8091a2b3c4d6e7f8040d151e262f384049515a626b747c82868b8f93979ca0a4a9adb1b5babec2c7cbcfd3"
    "d8dce0e5e9edf1f6fafe010305070a0c0e10121416191b1d1f212325282a2c2e30323437393b3d3f414345484a4c4e5052545759"
    "5b5d5f61bfbebdbdbdbc3c3d3d3d3e3f400510009a92b9f0e015884d01"
)


def test_ppmm_conversion_at_stp():
    # 1e-6 m3 of CH4 per m2 at 0 C, 1 atm: 1e-6 * 101325 / (8.314 * 273.15) mol * 16.04 g/mol
    assert f.ppmm_to_kg_m2() == pytest.approx(7.157e-7, rel=1e-3)
    assert f.ppmm_to_kg_m2(t_k=298.15) < f.ppmm_to_kg_m2()


def test_pixel_area_projected_and_geographic():
    a = f.pixel_area_m2(Affine(60, 0, 0, 0, -60, 0), (3, 4), CRS.from_epsg(32643))
    assert a.shape == (3, 4) and np.allclose(a, 3600.0)
    d = 0.000542232520256367  # EMIT L2B pixel size in degrees
    g = f.pixel_area_m2(Affine(d, 0, 72.0, 0, -d, d / 2), (1, 1), CRS.from_epsg(4326))  # centred on the equator
    assert g[0, 0] == pytest.approx(d * 111319.49 * d * 110574.3, rel=5e-3)


def test_ime_and_plume_length():
    enh = np.zeros((20, 20))
    enh[5:15, 5:15] = 1000.0
    mask = enh > 0
    k = f.ppmm_to_kg_m2()
    assert f.ime_kg(enh, mask, 3600.0) == pytest.approx(1000.0 * 3600.0 * 100 * k)
    assert f.plume_length_m(mask, 3600.0) == pytest.approx(600.0)
    enh[6, 6] = np.nan  # a missing pixel adds nothing
    assert f.ime_kg(enh, mask, 3600.0) == pytest.approx(1000.0 * 3600.0 * 99 * k)


def test_ueff_varon2018_log_form():
    assert float(f.ueff_varon2018(1.0)) == pytest.approx(0.6)
    assert float(f.ueff_varon2018(math.e)) == pytest.approx(1.6)
    assert float(f.ueff_varon2018(0.1)) == f.UEFF_FLOOR  # 1.0*ln(0.1) + 0.6 < 0 -> floored
    assert float(f.ueff_linear(4.0, 0.5, 0.2)) == pytest.approx(2.2)


def test_round_trip_recovers_source_rate():
    q_true_kg_h, u10, area = 1500.0, 4.0, 3600.0
    mask = np.zeros((50, 50), bool)
    mask[20:30, 10:40] = True
    L = math.sqrt(mask.sum() * area)
    ime = q_true_kg_h / 3600.0 * L / float(f.ueff_varon2018(u10))
    enh = np.where(mask, ime / (mask.sum() * area * f.ppmm_to_kg_m2()), 0.0)
    r = f.ime_flux(enh, mask, area, u10, method_error=None, mask_px=0, alpha1_range=None)
    assert r["q_kg_h"] == pytest.approx(q_true_kg_h, rel=1e-9)
    assert r["relative_errors"]["wind"] == pytest.approx(1.0 * 0.5 / float(f.ueff_varon2018(u10)))


def test_uncertainty_budget():
    rng = np.random.default_rng(0)
    enh = rng.normal(0, 50, (60, 60))
    mask = np.zeros_like(enh, bool)
    mask[20:40, 20:40] = True
    enh[mask] += 800.0
    unc = np.full_like(enh, 300.0)
    r = f.ime_flux(enh, mask, 3600.0, 3.0, uncert_ppmm=unc)
    assert set(r["relative_errors"]) == {"wind", "alpha1_range", "retrieval_noise", "mask"}
    # 400 independent pixels: noise / signal = sqrt(400) * 300 / (400 * ~800)
    assert r["relative_errors"]["retrieval_noise"] == pytest.approx(math.sqrt(400) * 300 / enh[mask].sum(), rel=1e-6)
    lo = f.ime_flux(enh, mask, 3600.0, 3.0, u10_rel_err=0.1, method_error=None)
    hi = f.ime_flux(enh, mask, 3600.0, 3.0, u10_rel_err=0.5, method_error=None)
    assert hi["sigma_kg_h"] > lo["sigma_kg_h"] and hi["q_kg_h"] == lo["q_kg_h"]
    with_method = f.ime_flux(enh, mask, 3600.0, 3.0, u10_rel_err=0.5)
    assert with_method["sigma_kg_h"] > hi["sigma_kg_h"]
    with pytest.raises(ValueError):
        f.ime_flux(enh, np.zeros_like(mask), 3600.0, 3.0)
    with pytest.raises(ValueError):
        f.ime_flux(enh, mask, 3600.0, 0.0)


@pytest.mark.parametrize("frame", [BITSHUFFLE_FRAME, BYTESHUFFLE_FRAME])
def test_blosc_decoder_matches_numcodecs(frame):
    out = np.frombuffer(f._blosc_decode(bytes.fromhex(frame)), "<f4")
    assert np.array_equal(out, np.linspace(-5, 5, 300, dtype="<f4"))


network = pytest.mark.skipif(os.environ.get("SPECTRA_NETWORK_TESTS") != "1", reason="set SPECTRA_NETWORK_TESTS=1")


@network
def test_planetary_computer_era5_agrees_with_open_meteo():
    t = datetime(2020, 6, 15, 6, 30, tzinfo=timezone.utc)
    pc = f.era5_wind_planetary_computer(23.41463, 72.35767, t)
    om = f.era5_wind_open_meteo(23.41463, 72.35767, t)
    assert pc["items"] == ["era5-pds-2020-06-an"]
    assert abs(pc["u10"] - om["u10"]) < 0.2 and abs(pc["v10"] - om["v10"]) < 0.2


@network
def test_planetary_computer_has_no_emit_era_and_falls_back():
    t = datetime(2026, 4, 2, 4, 52, 51, tzinfo=timezone.utc)
    with pytest.raises(f.Era5Unavailable):
        f.era5_wind_planetary_computer(23.41463, 72.35767, t)
    w = f.era5_wind(23.41463, 72.35767, t)
    assert w["source"].startswith("open-meteo") and 0 <= w["speed_m_s"] < 40
